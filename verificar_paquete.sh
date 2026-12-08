#!/bin/bash
# Verifica el hash del paquete y lo instala en una carpeta LIMPIA del disco de datos.
set -e
AQUI="$(cd "$(dirname "$0")" && pwd)"
BASE="${BASE:-/media/osint/data/Agente_IA/Proyecto5}"
VERSION="${VERSION:-1.0.0}"
PAQ="agente_local_v${VERSION}.tar.gz"
LIMPIA="$BASE/instalacion_limpia"

echo "1) Verificando hash..."
(cd "$AQUI/dist" && sha256sum -c "$PAQ.sha256")

echo "2) Instalando en carpeta limpia: $LIMPIA"
rm -rf "$LIMPIA" && mkdir -p "$LIMPIA"
tar -xzf "$AQUI/dist/$PAQ" -C "$LIMPIA"
python3 -m venv "$LIMPIA/.venv"
PIP_CACHE_DIR="$BASE/pip_cache" "$LIMPIA/.venv/bin/pip" install -q -r "$LIMPIA/requirements.txt"

echo "3) Probando la instalación limpia..."
cd "$LIMPIA" && .venv/bin/python verificar_localidad.py
