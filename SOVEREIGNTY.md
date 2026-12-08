# SOVEREIGNTY.md

## 1. Afirmación

**Inferencia local, offline-capable.** Una vez descargados el modelo, el runtime y las
dependencias, el agente funciona con la red desconectada. La prueba se hace en el video con el
Wi-Fi/cable apagado y con `verificar_localidad.py`.

## 2. Inventario de componentes

| # | Componente | Dónde corre | ¿Local? |
|---|---|---|---|
| 1 | Inferencia del LLM (OVMS) | CPU de esta máquina, 127.0.0.1:8000 | ✅ |
| 2 | Pesos del modelo Qwen3-4B INT4 | Disco de datos (LUKS) | ✅ |
| 3 | Tokenizer / detokenizer OpenVINO | Dentro de OVMS | ✅ |
| 4 | Orquestación (LangGraph) | Proceso Python local | ✅ |
| 5 | `analizar_sabana` (pandas) | Local | ✅ |
| 6 | `ubicar_antena` (catálogo CSV) | Local (antes OpenStreetMap) | ✅ |
| 7 | `generar_informe` (archivo .md) | Local (antes Google Sheets) | ✅ |
| 8 | Memoria de corto plazo (SqliteSaver) | Archivo local | ✅ |
| 9 | Memoria de largo plazo (SqliteStore) | Archivo local | ✅ |
| 10 | Guardrails y política | Local (`politica.yaml`) | ✅ |
| 11 | Guardia de salida de red | Local | ✅ |
| 12 | Auditoría (JSONL) | Local (antes LangSmith en la nube) | ✅ |
| 13 | Descarga del modelo (Hugging Face) | Internet, **una vez** | ❌ |
| 14 | Paquetes Python (PyPI) | Internet, **una vez** | ❌ |
| 15 | Binario de OVMS (GitHub Releases) | Internet, **una vez** | ❌ |
| 16 | Repositorio del código (GitHub) | Internet, solo para publicar | ❌ |

**12 de 16 componentes son locales.** Los 4 restantes pertenecen a la cadena de suministro
(se usan antes de desconectar, no durante la operación) y se controlan con huellas SHA-256
(`evidencias/modelo_y_runtime_sha256.txt`) y el SBOM (`evidencias/sbom.cdx.json`).
**En operación, 12 de 12 componentes son locales.**

## 3. Estados de los datos

| Estado | Protección | Evidencia |
|---|---|---|
| En reposo | Disco de datos cifrado con LUKS; sábanas, modelo, memoria y salidas viven ahí | `lsblk -f` (crypto_LUKS) |
| En tránsito | Solo loopback: OVMS en 127.0.0.1 y guardia de salida que bloquea cualquier otro host | `ss -tln`, prueba LO2, evento `salida_red_bloqueada` |
| En uso | **No protegido**: no hay TEE (SGX/TDX) en esta plataforma | Limitación declarada |

## 4. Datos personales

- Solo datos **sintéticos** en el repositorio y en las pruebas.
- Mitigación: teléfonos e IMEI se enmascaran **dentro de la herramienta**, antes de llegar al
  modelo, y otra vez en la salida y en el log.
- El log de auditoría guarda longitud y hash SHA-256 de prompts y respuestas, no el texto.
- Los informes (`salidas/`) se escriben solo con aprobación humana.

## 5. Matriz de riesgos

Probabilidad e impacto: B = bajo, M = medio, A = alto.

| # | Riesgo | Prob. | Impacto | Control implementado | Evidencia |
|---|---|---|---|---|---|
| R1 | El modelo ve y repite teléfonos/IMEI completos | A | A | **Mitigación**: enmascarado dentro de `analizar_sabana` + redacción final | Antes 21 vistos / 19 escritos → después 0 / 0 (`pruebas/resumen_*.json`) |
| R2 | Una librería envía datos a internet (telemetría, nube) | M | A | Guardia de salida (solo loopback), sin llaves de nube | LO2, `verificar_localidad.py`, evento `salida_red_bloqueada` |
| R3 | Otro equipo de la red consulta el modelo | M | M | OVMS con `--rest_bind_address 127.0.0.1` | `ss -tln` → 127.0.0.1:8000 |
| R4 | Inyección de prompt / lectura de archivos fuera de `datos/` | M | A | `guardia_entrada` (regex) + `_ruta_segura` + bloqueo de rutas en `decidir` | Casos E1, E2 |
| R5 | El agente escribe archivos sin control | B | M | `generar_informe` es nivel 3: requiere aprobación humana | Caso N3, evento `aprobacion_humana` |
| R6 | Modelo o runtime alterado (cadena de suministro) | B | A | SHA-256 de modelo y OVMS, SBOM, paquete verificado | `evidencias/` |
| R7 | Respuestas erróneas por usar un modelo pequeño (4B) | M | M | Cifras solo desde herramientas; "indicios, no pruebas"; revisión humana | Prueba de reproducibilidad |
| R8 | El log de auditoría expone datos personales | B | A | Log con hash y longitud, enmascarado de tel/IMEI | `grep -E "[0-9]{10}" logs/auditoria.jsonl` vacío |
| R9 | Datos en memoria durante el procesamiento | M | M | **No mitigado** (no hay TEE) | Limitación declarada |
| R10 | Escritura en el SSD de arranque dañado | M | A | Todo en el disco de datos; `swapoff -a` | `swapon --show` vacío |

## 6. Decisión de liberación

| Ámbito | Decisión | Condiciones |
|---|---|---|
| Uso académico con datos sintéticos | ✅ **Liberar** | Ninguna adicional |
| Uso profesional con sábanas reales | ⚠️ **Liberar con condiciones** | Equipo con disco cifrado; red desconectada o guardia activa; revisar cada informe; validar zonas con una fuente oficial; no usar el resultado como prueba sin corroboración |
| Uso con API en la nube | ❌ **No liberar** | Solo se reconsidera con datos anonimizados y cambio auditado de la política *locked* |

La decisión se basa en **evidencia medida** (pruebas en 4 categorías, antes/después de la
mitigación, prueba sin red, SBOM y huellas), no en confianza en el proveedor del modelo.

Lo que impediría liberarlo en un entorno real: no hay protección de datos en uso (TEE), la
ubicación de antenas usa un catálogo sintético y no una fuente oficial, y no se ha hecho una
prueba con sábanas reales de distintos operadores ni una revisión de seguridad independiente.

Responsable de la decisión: Óscar Sánchez Belmont.
