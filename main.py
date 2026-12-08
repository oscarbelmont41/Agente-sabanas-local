"""
Agente LOCAL de análisis de sábanas de llamadas (Qwen3-4B INT4 en OpenVINO, CPU).

Uso:
    python main.py                    # chat (hilo "analista-1")
    python main.py --hilo caso-42     # otro hilo de conversación
    python main.py --grafo            # imprime el grafo en Mermaid
"""

import argparse
import sys
import time

from langgraph.types import Command

from src import config
from src import salida_red
from src.auditoria import registrar
from src.grafo import agente_persistente, construir_agente
from src.guardrails import redactar


def texto(msg):
    c = msg.content
    return c if isinstance(c, str) else "".join(b.get("text", "") for b in c if isinstance(b, dict))


def imprimir_traza(mensajes):
    for m in mensajes:
        for tc in getattr(m, "tool_calls", None) or []:
            print(f"  🔧 el modelo pidió: {tc['name']}({redactar(str(tc['args']))})")
        if m.type == "tool":
            print(f"  ↳ resultado: {redactar(str(m.content))[:300]}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--hilo", default="analista-1")
    p.add_argument("--grafo", action="store_true")
    a = p.parse_args()

    if a.grafo:
        class _Falso:  # no hace falta llave para dibujar el grafo
            def invoke(self, *_):
                raise RuntimeError
        print(construir_agente(llm=_Falso()).get_graph().draw_mermaid())
        return

    salida_red.instalar()                       # solo se permite tráfico a 127.0.0.1
    agente = agente_persistente()
    cfg = {"configurable": {"thread_id": a.hilo}}
    registrar("inicio", hilo=a.hilo, modelo=config.MODELO, endpoint=config.OVMS_URL,
              enmascarado_en_herramienta=config.ENMASCARAR, pensamiento=config.PENSAMIENTO)
    print(f"Agente LOCAL de sábanas · {config.AFIRMACION}\n"
          f"Modelo {config.MODELO} en {config.OVMS_URL} · hilo '{a.hilo}' · "
          f"enmascarado en herramienta {'ON' if config.ENMASCARAR else 'OFF'}\n"
          "Escribe 'salir' para terminar.\n")

    while True:
        try:
            entrada = input("Tú: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if entrada.lower() in ("salir", "exit", "quit"):
            break
        visto = len(agente.get_state(cfg).values.get("messages", []))
        t0 = time.perf_counter()
        resultado = agente.invoke({"messages": [("user", entrada)]}, cfg)
        while "__interrupt__" in resultado:                      # aprobación humana
            info = resultado["__interrupt__"][0].value
            print(f"\n⚠️  El agente quiere ejecutar {info['herramienta']} con {redactar(str(info['args']))}")
            resp = input(info["pregunta"] + " ").strip()
            resultado = agente.invoke(Command(resume=resp), cfg)
        imprimir_traza(resultado["messages"][visto:])
        seg = time.perf_counter() - t0
        registrar("turno", hilo=a.hilo, segundos=round(seg, 2))
        print(f"\nAgente: {texto(resultado['messages'][-1])}\n  ⏱ {seg:.1f} s (incluye tu tiempo de aprobación)\n")


if __name__ == "__main__":
    sys.exit(main())
