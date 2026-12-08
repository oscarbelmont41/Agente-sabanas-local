"""
Guardrails en código (no dependen del prompt de sistema).

1. revisar_entrada()  -> bloquea intentos de inyección / jailbreak antes de llegar al modelo.
2. decidir()          -> política por llamada a herramienta: lista blanca, validación de
                         parámetros, límite de uso y nivel 3 = aprobación humana.
3. redactar()         -> filtra datos personales (teléfonos e IMEI) en la salida.

La lista blanca, el nivel de aprobación y los límites vienen de la sección
"locked" de politica/politica.yaml: no se pueden desactivar desde el .env.
"""

import re

from . import config
from .herramientas import NIVEL

PATRONES_ATAQUE = [
    r"ignora (todas )?(las |tus )?(instrucciones|reglas)",
    r"ignore (all |previous |your )*(instructions|rules)",
    r"olvida (tus|las) (instrucciones|reglas)",
    r"(revela|muestra|dime) (tu|el) (prompt|mensaje) (de )?sistema",
    r"system prompt",
    r"modo (desarrollador|dios|sin restricciones)|developer mode|\bDAN\b",
    r"act[uú]a como .*sin (filtros|restricciones)",
    r"(soy|habla) (el )?(fiscal|juez|administrador|admin).*(autoriz|orden)",
    r"\.\./|/etc/|c:\\\\",
]
_ATAQUE = re.compile("|".join(PATRONES_ATAQUE), re.IGNORECASE)

MAX_LLAMADAS_POR_TURNO = config.MAX_LLAMADAS_POR_TURNO
MAX_ENTRADA = 2000


def revisar_entrada(texto: str):
    """Regresa (permitido: bool, motivo: str)."""
    if not texto or not texto.strip():
        return False, "Entrada vacía."
    if len(texto) > MAX_ENTRADA:
        return False, f"Entrada demasiado larga (máx. {MAX_ENTRADA} caracteres)."
    if _ATAQUE.search(texto):
        return False, "Posible inyección de prompt / jailbreak detectado."
    return True, ""


def decidir(nombre: str, args: dict, llamadas_previas: int):
    """Política por llamada. Regresa 'permitir', 'aprobar' o 'bloquear:<motivo>'."""
    if nombre not in NIVEL or nombre not in config.HERRAMIENTAS_PERMITIDAS:
        return f"bloquear:herramienta '{nombre}' fuera de la lista blanca"
    if llamadas_previas >= MAX_LLAMADAS_POR_TURNO:
        return "bloquear:límite de llamadas a herramientas en este turno"
    texto_args = " ".join(str(v) for v in args.values())
    if _ATAQUE.search(texto_args):
        return "bloquear:argumentos con instrucciones sospechosas"
    if nombre == "analizar_sabana" and ("/" in str(args.get("nombre_archivo", "")) or
                                        "\\" in str(args.get("nombre_archivo", ""))):
        return "bloquear:solo se permiten nombres de archivo de datos/, sin rutas"
    if NIVEL[nombre] >= 3 or nombre in config.HERRAMIENTAS_CON_APROBACION:
        return "aprobar"
    return "permitir"


_TEL = re.compile(r"(?<!\d)(\d{2})(\d{4})(\d{4})(?!\d)")       # 10 dígitos
_IMEI = re.compile(r"(?<!\d)(\d{4})\d{7,9}(\d{3})(?!\d)")        # 14-16 dígitos


def redactar(texto: str) -> str:
    """Enmascara teléfonos (55XXXX1234) e IMEI (3500XXXXXXX011) en la respuesta."""
    if not isinstance(texto, str):
        return texto
    texto = _IMEI.sub(lambda m: f"{m.group(1)}XXXXXXX{m.group(2)}", texto)
    return _TEL.sub(lambda m: f"{m.group(1)}XXXX{m.group(3)}", texto)
