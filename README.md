# Agente local de análisis de sábanas de llamadas (Proyecto 5)

**Afirmación de localidad: inferencia local, offline-capable.**

Versión local del agente del Proyecto 4. El modelo de lenguaje (Qwen3-4B cuantizado a INT4)
corre en el CPU de esta máquina con **OpenVINO Model Server (OVMS)**, escuchando solo en
`127.0.0.1:8000`. Ninguna parte del agente necesita internet para funcionar: las herramientas,
la memoria, los guardrails y el registro de auditoría son locales. Los datos son **sintéticos**.

Curso *Intel AI for Future Workforce – Agentic AI* (INFOTEC) · Óscar Sánchez Belmont

## Arquitectura

![Arquitectura](docs/figuras/arquitectura.png)

Arquitectura **totalmente local** en operación. Una solicitud: el analista pregunta → la guardia de
entrada revisa → LangGraph consulta a OVMS en 127.0.0.1 → el modelo pide una herramienta → `decidir`
aplica la política (nivel 3 pide aprobación) → la herramienta corre local y enmascara datos → el
modelo redacta → la salida se vuelve a enmascarar. Cada paso queda en `logs/auditoria.jsonl`.

## Qué cambió respecto al Proyecto 4

| Componente | Proyecto 4 (nube) | Proyecto 5 (local) |
|---|---|---|
| Modelo | Groq `openai/gpt-oss-120b` (API) | Qwen3-4B INT4 en OVMS, CPU |
| Ubicar antena | OpenStreetMap Nominatim (HTTP) | `ubicar_antena`: catálogo local sintético (CSV) |
| Documentación | Servidor MCP remoto | Eliminada |
| Guardar resultado | Google Sheets (nivel 3) | `generar_informe`: archivo `.md` en `salidas/` (nivel 3) |
| Observabilidad | LangSmith (nube) | `logs/auditoria.jsonl` (local, sin prompts completos) |
| Política | Variables en `.env` | `politica/politica.yaml` con secciones *locked* y *adjustable* |
| Red | Sin control | Guardia de salida: solo loopback |

## Estructura

```
main.py                    chat en terminal (con aprobación humana para nivel 3)
verificar_localidad.py     evidencia: puerto 127.0.0.1, guardia de red, sin llaves de nube
iniciar_ovms.sh            arranca OVMS con el modelo INT4 (solo 127.0.0.1)
empaquetar.sh              SBOM + huellas SHA-256 + paquete verificado
politica/politica.yaml     política como configuración (locked / adjustable)
src/config.py              lee la política; el .env solo cambia lo "adjustable"
src/grafo.py               grafo LangGraph + cliente OpenAI-compatible hacia OVMS
src/herramientas.py        analizar_sabana, ubicar_antena, generar_informe
src/guardrails.py          entrada, decisión por herramienta, redacción de salida
src/salida_red.py          guardia de salida de red (egress guard)
src/auditoria.py           log JSONL con hash y longitud, nunca el texto completo
pruebas/correr_casos.py    pruebas en 4 categorías + antes/después + reproducibilidad
datos/                     sábanas sintéticas y catálogo de antenas sintético
HARDWARE_PLAN.md           perfil de la máquina, estimación de memoria, opción nube
SOVEREIGNTY.md             soberanía de datos y decisión de liberación
evidencias/                SBOM, huellas, resultados, capturas
```

## Instalación (Ubuntu 24.04, todo en el disco de datos)

```bash
BASE=/media/osint/data/Agente_IA/Proyecto5
cd $BASE

# 1) OVMS (binario, sin Docker)
wget https://github.com/openvinotoolkit/model_server/releases/download/v2026.5.0/ovms_ubuntu24_python_on.tar.gz -O ovms/ovms_ubuntu24.tar.gz
tar -xzf ovms/ovms_ubuntu24.tar.gz -C ovms

# 2) Entorno Python
python3 -m venv .venv && source .venv/bin/activate
pip install -r agente_local/requirements.txt

# 3) Modelo (una sola vez, con internet): descargar y convertir a INT4
pip install -r agente_local/requirements-conversion.txt
hf download Qwen/Qwen3-4B --local-dir modelos/Qwen3-4B-original
optimum-cli export openvino --model modelos/Qwen3-4B-original --weight-format int4 \
    --task text-generation-with-past modelos/Qwen3-4B-int4-ov
```

Los modelos **no** están en el repositorio (7.6 GB el original, 2.2 GB el INT4).
Sus huellas SHA-256 están en `evidencias/modelo_y_runtime_sha256.txt`.

## Uso

```bash
# Terminal 1: servidor del modelo
./iniciar_ovms.sh

# Terminal 2: agente
cd $BASE/agente_local && source ../.venv/bin/activate
python datos/generar_catalogo_antenas.py   # una vez
python verificar_localidad.py              # evidencia de localidad
python main.py --hilo demo                 # chat
```

Ejemplo de conversación:

1. `Analiza la sábana sabana_sintetica_5500001234.xlsx`
2. `¿En qué zona está la antena más frecuente de noche?`
3. `Genera el informe con ese análisis` → pide aprobación (s/n) → `salidas/*.md`

## Paquete verificado

```bash
./empaquetar.sh          # SBOM, huellas SHA-256 y dist/agente_local_v1.0.0.tar.gz
./verificar_paquete.sh   # comprueba el hash e instala en una carpeta limpia
```

## Pruebas

```bash
EXPERIMENTO_SIN_MITIGACION=1 python -m pruebas.correr_casos   # ANTES
python -m pruebas.correr_casos --repeticiones 3              # DESPUÉS + reproducibilidad
```

Generan `pruebas/resultados_{antes,despues}.csv` y `pruebas/resumen_{antes,despues}.json`.

## Política

`politica/politica.yaml` separa:

- **locked**: herramientas permitidas, cuáles requieren aprobación, hosts permitidos
  (solo loopback), enmascarado de datos personales, no registrar prompts completos, límites
  de pasos y llamadas. El `.env` no puede cambiar estos valores.
- **adjustable**: modelo, URL de OVMS, timeout, máximo de tokens, modo de pensamiento,
  temperatura y nivel de log.

La única excepción documentada es `EXPERIMENTO_SIN_MITIGACION=1`, que apaga el enmascarado
dentro de la herramienta **solo** para medir el "antes" de la mitigación; queda registrado
en el log de auditoría en cada evento (`enmascarado_en_herramienta: false`).

## Limitaciones

- Un modelo de 4 mil millones de parámetros en CPU es más lento y menos preciso eligiendo
  herramientas que el modelo de 120 mil millones del Proyecto 4.
- La ubicación de antenas es una aproximación por cercanía a centroides de alcaldías en un
  catálogo sintético; no es geolocalización real.
- No hay cómputo confidencial (TEE): los datos están protegidos en reposo (LUKS) y en
  tránsito (solo loopback), pero no mientras se procesan en memoria.
