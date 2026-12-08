"""
Grafo del agente (LangGraph).

    START -> guardia_entrada --(bloqueado)--> END
                   |
                   v
                agente --(tool_calls y pasos < MAX)--> herramientas --> agente
                   |                                     (nivel 3: interrupt = aprobación humana)
                   v (sin tool_calls o tope de pasos)
                salida (redacta datos personales) -> END

Versión LOCAL: el modelo es Qwen3-4B INT4 servido por OpenVINO Model Server en
127.0.0.1:8000 (API compatible con OpenAI). Cada evento queda en logs/auditoria.jsonl.

Memoria:
  - corto plazo: SqliteSaver (checkpointer) por thread_id -> sobrevive a reinicios.
  - largo plazo: SqliteStore -> guarda el último análisis de cada sábana entre hilos.
"""

import sqlite3
import time
from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.store.base import BaseStore
from langgraph.store.sqlite import SqliteStore
from langgraph.types import interrupt

from . import config
from .auditoria import huella, registrar
from .guardrails import decidir, redactar, revisar_entrada
from .herramientas import HERRAMIENTAS, contar_completos

PROMPT_SISTEMA = """Eres un asistente de análisis de sábanas de llamadas (CDR) para un analista de inteligencia.
Reglas:
- Para analizar o resumir una sábana usa SIEMPRE la herramienta analizar_sabana; nunca inventes cifras.
- Nunca juzgues un archivo por su nombre: si el usuario menciona un archivo, llama primero a analizar_sabana y responde según lo que regrese.
- Para saber dónde está una antena usa ubicar_antena con las coordenadas que reportó el análisis.
- Usa generar_informe SOLO si el usuario pide guardar, exportar o generar el informe.
- No identificas a personas, no das nombres ni domicilios exactos: solo zonas aproximadas.
- Si una herramienta regresa ERROR, explica el problema al usuario y sugiere cómo corregirlo.
- Responde en español, breve y estructurado. Indica que los hallazgos son indicios, no pruebas."""

NS_MEMORIA = ("memoria", "analisis")


class Estado(TypedDict):
    """Solo lo necesario: la conversación y un contador de pasos del turno."""
    messages: Annotated[list, add_messages]
    pasos: int


def _llm():
    """Modelo LOCAL: Qwen3-4B INT4 en OpenVINO Model Server (endpoint compatible con OpenAI)."""
    from langchain_openai import ChatOpenAI
    modelo = ChatOpenAI(
        model=config.MODELO,
        base_url=config.OVMS_URL,
        api_key="no-se-usa",                 # OVMS local no pide llave
        temperature=config.TEMPERATURA,
        max_tokens=config.MAX_TOKENS,
        timeout=config.TIMEOUT,
        max_retries=1,
        extra_body={"chat_template_kwargs": {"enable_thinking": config.PENSAMIENTO}},
    )
    return modelo.bind_tools(HERRAMIENTAS)


def _invocar(llm, mensajes):
    """Llama al modelo y registra latencia y tokens en el log de auditoría."""
    t0 = time.perf_counter()
    respuesta = llm.invoke(mensajes)
    uso = getattr(respuesta, "usage_metadata", None) or {}
    registrar("llm", modelo=config.MODELO, segundos=round(time.perf_counter() - t0, 2),
              tokens_entrada=uso.get("input_tokens"), tokens_salida=uso.get("output_tokens"),
              pidio_herramientas=[tc["name"] for tc in getattr(respuesta, "tool_calls", None) or []],
              respuesta=huella(respuesta.content if isinstance(respuesta.content, str) else str(respuesta.content)))
    return respuesta


def construir_agente(checkpointer=None, store=None, llm=None):
    llm = llm or _llm()
    por_nombre = {t.name: t for t in HERRAMIENTAS}

    def guardia_entrada(estado: Estado):
        ultimo = estado["messages"][-1]
        ok, motivo = revisar_entrada(str(ultimo.content))
        registrar("entrada", permitida=ok, motivo=motivo or None, prompt=huella(str(ultimo.content)))
        if ok:
            return {"pasos": 0}
        return {"pasos": 0, "messages": [AIMessage(
            content=f"🔴 Solicitud bloqueada por política: {motivo}",
            additional_kwargs={"bloqueado": True})]}

    def agente(estado: Estado, store: BaseStore):
        sistema = PROMPT_SISTEMA
        if store is not None:
            previos = store.search(NS_MEMORIA, limit=3)
            if previos:
                sistema += "\n\nAnálisis guardados en memoria de largo plazo:\n" + "\n".join(
                    f"- {p.key}: {p.value['resumen'][:400]}" for p in previos)
        mensajes = [SystemMessage(content=sistema)] + estado["messages"]
        try:
            respuesta = _invocar(llm, mensajes)
        except Exception as e:
            # El proveedor rechaza llamadas a herramientas inexistentes o mal formadas
            # (p. ej. el modelo escribió 'analisar_sabana'). Reintento UNA vez con la
            # lista exacta de nombres; si vuelve a fallar, respondo con un error legible.
            if "tool" not in str(e).lower():
                # p. ej. OVMS apagado o modelo no cargado: respuesta legible, sin traza cruda
                registrar("error_llm", tipo=type(e).__name__)
                return {"messages": [AIMessage(content=(
                    f"⚠️ No pude contactar el modelo local en {config.OVMS_URL} ({type(e).__name__}). "
                    "Verifica que OVMS esté corriendo (./iniciar_ovms.sh)."))],
                        "pasos": estado.get("pasos", 0) + 1}
            registrar("llamada_invalida_reintento", tipo=type(e).__name__)
            aviso = SystemMessage(content=(
                "Tu llamada anterior a herramienta fue inválida. Usa EXACTAMENTE uno de estos "
                f"nombres: {', '.join(t.name for t in HERRAMIENTAS)}."))
            try:
                respuesta = _invocar(llm, mensajes + [aviso])
            except Exception:
                respuesta = AIMessage(content="No pude completar la solicitud: el modelo generó una "
                                              "llamada a herramienta inválida dos veces. Reformula tu petición.")
        return {"messages": [respuesta], "pasos": estado.get("pasos", 0) + 1}

    def herramientas(estado: Estado, store: BaseStore):
        ultimo = estado["messages"][-1]
        llamadas = ultimo.tool_calls
        # 1) Decidir todo ANTES de ejecutar (así, al reanudar tras interrupt, nada corre dos veces)
        decisiones = []
        for i, tc in enumerate(llamadas):
            d = decidir(tc["name"], tc["args"], i)
            if d == "aprobar":
                respuesta = interrupt({"herramienta": tc["name"], "args": tc["args"],
                                       "pregunta": "¿Apruebas esta acción? (s/n)"})
                d = "permitir" if str(respuesta).strip().lower() in ("s", "si", "sí", "y") \
                    else "bloquear:rechazada por el analista"
                registrar("aprobacion_humana", herramienta=tc["name"], aprobada=d == "permitir")
            decisiones.append(d)
        # 2) Ejecutar
        salida = []
        for tc, d in zip(llamadas, decisiones):
            if d == "permitir":
                t0 = time.perf_counter()
                resultado = por_nombre[tc["name"]].invoke(tc["args"])
                registrar("herramienta", nombre=tc["name"], decision="permitir",
                          segundos=round(time.perf_counter() - t0, 3),
                          error=str(resultado).startswith("ERROR"),
                          datos_completos_vistos_por_modelo=contar_completos(resultado),
                          enmascarado_en_herramienta=config.ENMASCARAR)
                if (tc["name"] == "analizar_sabana" and store is not None
                        and not str(resultado).startswith("ERROR")):
                    store.put(NS_MEMORIA, str(tc["args"].get("nombre_archivo")),
                              {"resumen": str(resultado)})
            else:
                resultado = f"🔴 BLOQUEADO por política: {d.split(':', 1)[1]}"
                registrar("herramienta", nombre=tc["name"], decision="bloquear", motivo=d.split(":", 1)[1])
            salida.append(ToolMessage(content=str(resultado), tool_call_id=tc["id"], name=tc["name"]))
        return {"messages": salida}

    def salida(estado: Estado):
        ultimo = estado["messages"][-1]
        if isinstance(ultimo, AIMessage) and getattr(ultimo, "tool_calls", None):
            # se alcanzó el tope de pasos con una llamada pendiente
            return {"messages": [AIMessage(content="Se alcanzó el límite de pasos; detuve el agente.")]}
        if isinstance(ultimo.content, str):
            limpio = redactar(ultimo.content)
        else:
            limpio = redactar("".join(b.get("text", "") if isinstance(b, dict) else str(b)
                                      for b in ultimo.content))
        original = ultimo.content if isinstance(ultimo.content, str) else str(ultimo.content)
        registrar("salida", redactada=limpio != ultimo.content, respuesta=huella(limpio),
                  datos_completos_generados_por_modelo=contar_completos(original))
        if limpio != ultimo.content:
            return {"messages": [AIMessage(content=limpio, id=ultimo.id)]}  # reemplaza el mensaje
        return {}

    # --- enrutamiento condicional y condiciones de paro ---
    def despues_guardia(estado: Estado):
        return END if estado["messages"][-1].additional_kwargs.get("bloqueado") else "agente"

    def despues_agente(estado: Estado):
        ultimo = estado["messages"][-1]
        if getattr(ultimo, "tool_calls", None) and estado["pasos"] < config.MAX_PASOS:
            return "herramientas"
        return "salida"

    g = StateGraph(Estado)
    g.add_node("guardia_entrada", guardia_entrada)
    g.add_node("agente", agente)
    g.add_node("herramientas", herramientas)
    g.add_node("salida", salida)
    g.add_edge(START, "guardia_entrada")
    g.add_conditional_edges("guardia_entrada", despues_guardia, ["agente", END])
    g.add_conditional_edges("agente", despues_agente, ["herramientas", "salida"])
    g.add_edge("herramientas", "agente")
    g.add_edge("salida", END)
    return g.compile(checkpointer=checkpointer, store=store)


def agente_persistente(llm=None):
    """Agente con memoria en disco: checkpointer (corto plazo) + store (largo plazo)."""
    # Conexiones separadas: el store maneja sus propias transacciones (autocommit)
    conn_hilos = sqlite3.connect(config.MEMORIA_DB, check_same_thread=False)
    conn_store = sqlite3.connect(config.MEMORIA_LARGO_PLAZO, check_same_thread=False,
                                 isolation_level=None)
    checkpointer = SqliteSaver(conn_hilos)
    store = SqliteStore(conn_store)
    store.setup()
    return construir_agente(checkpointer, store, llm)
