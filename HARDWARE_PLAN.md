# HARDWARE_PLAN.md

## 1. Perfil de la máquina

| Recurso | Valor | ¿Se usa? |
|---|---|---|
| CPU | Intel Core i9-10900K (Comet Lake), 10 núcleos / 20 hilos, AVX2 | **Sí, dispositivo de inferencia** |
| RAM | 62 GB | Sí |
| iGPU | Intel UHD Graphics 630 | No (ver §3) |
| dGPU | NVIDIA GeForce GTX 1050 Ti, 4 GB | No (ver §3) |
| NPU | No tiene | — |
| Almacenamiento | HDD 16 TB cifrado con LUKS (`/media/osint/data`) | Modelo, runtime, entorno y datos |
| SO | Ubuntu 24.04 | — |

Restricción operativa: el SSD de arranque está dañado. Todo el proyecto (modelo, OVMS,
entorno virtual, caché y salidas) vive en el disco de datos y el swap del SSD se desactiva
(`sudo swapoff -a`) durante las pruebas para no escribir en él.

## 2. Modelo y runtime elegidos

| Decisión | Elección | Motivo |
|---|---|---|
| Modelo | Qwen3-4B | Soporta llamadas a herramientas (formato hermes) y español; cabe holgado en RAM |
| Formato | OpenVINO IR, pesos INT4 (NNCF, `optimum-cli --weight-format int4`) | 7.6 GB → **2.2 GB** (−71 %) |
| Runtime | OpenVINO Model Server 2026.5.0, binario (sin Docker) | Endpoint compatible con OpenAI: el agente casi no cambia |
| Dispositivo | `--target_device CPU` | El único dispositivo Intel útil para un LLM aquí |
| Red | `--rest_bind_address 127.0.0.1` | Nadie fuera de la máquina puede consultar el modelo |

## 3. Dispositivos descartados

- **GTX 1050 Ti (4 GB)**: OpenVINO no usa GPUs NVIDIA; además 4 GB de VRAM no alcanzan para
  pesos + caché KV con contexto útil.
- **UHD 630**: OpenVINO la soporta, pero comparte la RAM y tiene poco cómputo; para un LLM de 4B
  se espera que sea igual o más lenta que los 10 núcleos del i9. Queda como experimento futuro
  (`--target_device GPU`).
- **NPU**: no existe en esta generación (llega con Core Ultra).

## 4. Estimación de memoria (antes de medir)

Qwen3-4B: 36 capas, 8 cabezas KV, dimensión de cabeza 128.

| Concepto | Cálculo | Estimado |
|---|---|---|
| Pesos INT4 | tamaño del IR en disco | 2.2 GB |
| Caché KV por token (FP16) | 2 × 36 × 8 × 128 × 2 bytes | 0.14 MB |
| Caché KV, 8 192 tokens | 0.14 MB × 8 192 (FP16) / u8 en CPU | 1.2 GB / 0.6 GB |
| Runtime (OVMS, tokenizer, buffers) | — | 0.5 – 1 GB |
| **Total esperado** | | **≈ 3.5 – 4.5 GB** |
| Agente Python (LangGraph, pandas) | — | ≈ 0.3 – 0.5 GB |

Con 62 GB de RAM sobra margen: podría correr un modelo de 8B INT4 (~5 GB) sin cambiar de equipo.
La medición real (RSS de OVMS durante la demo) está en la prueba HW2 de
`pruebas/resultados_despues.csv` y en el monitor de recursos del video.

## 5. Rendimiento

| Medida | Valor | Origen |
|---|---|---|
| Velocidad de generación | ≈ 10 tokens/s | curl contra OVMS |
| Pregunta corta **con** modo pensamiento | 19.95 s, 200 tokens, respuesta vacía (se acabó el presupuesto pensando) | curl |
| Pregunta corta **sin** modo pensamiento | 3.63 s, 32 tokens, respuesta correcta | curl |
| Turno del agente (2 llamadas al modelo + herramienta) | ver HW1 en resultados | `logs/auditoria.jsonl` |

**Hipótesis comprobada:** "si desactivo el modo pensamiento de Qwen3 (`enable_thinking=false`),
el agente responderá al menos 3 veces más rápido sin perder la respuesta". Resultado: 5.5 veces
más rápido y con respuesta completa. Por eso `pensamiento: false` es el valor por defecto
(ajustable) en la política.

## 6. Opción en la nube (plan B)

Si se necesitara más calidad o velocidad que la que da un 4B en CPU:

| Opción | Cuándo | Condición de soberanía |
|---|---|---|
| Modelo más grande local (Qwen3-8B INT4) | Si la calidad de herramientas no alcanza | Ninguna: sigue local |
| Servidor propio con GPU Intel (Arc) o Xeon con AMX | Varios analistas a la vez | Sigue on-premise |
| API en la nube (p. ej. Groq, como en el Proyecto 4) | Solo con datos sintéticos o anonimizados | Requiere cambiar la sección *locked* de la política (agregar el host), con revisión y commit |

Un fallback automático a la nube **no** está implementado a propósito: la política bloqueada solo
permite hosts de loopback, y abrir la red debe ser una decisión explícita y auditada, no un
reintento silencioso.
