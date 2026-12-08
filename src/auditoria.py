"""
Log de auditoría estructurado (JSON Lines) en logs/auditoria.jsonl.

Cada línea es un evento con fecha, tipo y datos. Por política no se guardan
prompts ni respuestas completas: se guarda su longitud y un hash SHA-256 corto,
y todo texto pasa por el enmascarado de teléfonos e IMEI.
"""

import hashlib
import json
import re
from datetime import datetime, timezone

from . import config

_TEL = re.compile(r"(?<!\d)(\d{2})(\d{4})(\d{4})(?!\d)")
_IMEI = re.compile(r"(?<!\d)(\d{4})\d{7,9}(\d{3})(?!\d)")


def _limpiar(valor):
    if isinstance(valor, str):
        valor = _IMEI.sub(lambda m: f"{m.group(1)}XXXXXXX{m.group(2)}", valor)
        return _TEL.sub(lambda m: f"{m.group(1)}XXXX{m.group(3)}", valor)
    if isinstance(valor, dict):
        return {k: _limpiar(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_limpiar(v) for v in valor]
    return valor


def huella(texto: str) -> dict:
    """Representa un texto sin guardarlo: longitud + hash corto."""
    texto = texto or ""
    return {"longitud": len(texto), "sha256": hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]}


def registrar(evento: str, **datos):
    config.LOG_AUDITORIA.parent.mkdir(parents=True, exist_ok=True)
    linea = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
             "evento": evento, **_limpiar(datos)}
    with open(config.LOG_AUDITORIA, "a", encoding="utf-8") as f:
        f.write(json.dumps(linea, ensure_ascii=False) + "\n")
