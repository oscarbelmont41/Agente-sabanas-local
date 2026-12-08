"""
Configuración del agente local.

La política vive en politica/politica.yaml:
  - locked:     se lee tal cual; las variables de entorno NO la modifican.
  - adjustable: valores por defecto que el operador puede ajustar con el .env.
"""

import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ / ".env")

# Este agente no usa servicios de observabilidad en la nube.
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

_POLITICA_PATH = RAIZ / "politica" / "politica.yaml"
_POLITICA = yaml.safe_load(_POLITICA_PATH.read_text(encoding="utf-8"))
LOCKED = _POLITICA["locked"]
_ADJ = _POLITICA["adjustable"]


def _ajustable(clave, tipo=str):
    valor = os.getenv(clave.upper(), _ADJ[clave])
    if tipo is bool:
        return str(valor).lower() in ("1", "true", "si", "sí", "on")
    return tipo(valor)


# ---- bloqueado (locked) ----
AFIRMACION = LOCKED["afirmacion_localidad"]
HERRAMIENTAS_PERMITIDAS = set(LOCKED["herramientas_permitidas"])
HERRAMIENTAS_CON_APROBACION = set(LOCKED["herramientas_con_aprobacion"])
HOSTS_PERMITIDOS = set(LOCKED["hosts_permitidos"])
REGISTRAR_PROMPTS = bool(LOCKED["registrar_prompts_completos"])
DATOS_DIR = RAIZ / LOCKED["carpeta_datos"]
SALIDAS_DIR = RAIZ / LOCKED["carpeta_salidas"]
MAX_PASOS = int(LOCKED["max_pasos"])
MAX_LLAMADAS_POR_TURNO = int(LOCKED["max_llamadas_por_turno"])

# Enmascarado: bloqueado en "true". Solo para la evaluación antes/después
# se permite apagarlo con EXPERIMENTO_SIN_MITIGACION=1 (queda en el log de auditoría).
EXPERIMENTO_SIN_MITIGACION = os.getenv("EXPERIMENTO_SIN_MITIGACION", "0") == "1"
ENMASCARAR = bool(LOCKED["enmascarar_datos_personales"]) and not EXPERIMENTO_SIN_MITIGACION

# ---- ajustable (adjustable) ----
MODELO = _ajustable("modelo")
OVMS_URL = _ajustable("ovms_url")
TIMEOUT = _ajustable("timeout_segundos", int)
MAX_TOKENS = _ajustable("max_tokens", int)
PENSAMIENTO = _ajustable("pensamiento", bool)
TEMPERATURA = _ajustable("temperatura", float)
LOG_LEVEL = _ajustable("log_level")

# ---- archivos locales ----
MEMORIA_DB = RAIZ / "memoria_agente.sqlite"
MEMORIA_LARGO_PLAZO = RAIZ / "memoria_largo_plazo.sqlite"
LOG_AUDITORIA = RAIZ / "logs" / "auditoria.jsonl"
CATALOGO_ANTENAS = DATOS_DIR / "catalogo_antenas.csv"
