#!/bin/bash
# Genera SBOM, huellas del modelo y del runtime, y un paquete verificado con SHA-256.
# Uso (desde la carpeta del agente, con el .venv activo):  ./empaquetar.sh
set -e
AQUI="$(cd "$(dirname "$0")" && pwd)"
BASE="${BASE:-/media/osint/data/Agente_IA/Proyecto5}"
VERSION="${VERSION:-1.0.0}"
cd "$AQUI"
mkdir -p evidencias dist

echo "1) SBOM (CycloneDX) del entorno Python..."
cyclonedx-py environment --output-format JSON --output-file evidencias/sbom.cdx.json "$(python -c 'import sys;print(sys.executable)')"
echo "   componentes: $(python -c "import json;print(len(json.load(open('evidencias/sbom.cdx.json'))['components']))")"

echo "2) Huellas del modelo y del runtime (no se incluyen en el paquete por tamaño)..."
{
  echo "# Modelo Qwen3-4B INT4 (OpenVINO IR) y runtime OVMS"
  (cd "$BASE/modelos/Qwen3-4B-int4-ov" && sha256sum openvino_model.xml openvino_model.bin openvino_tokenizer.xml openvino_detokenizer.xml chat_template.jinja)
  sha256sum "$BASE/ovms/ovms_ubuntu24.tar.gz" | sed "s#$BASE/##"
  LD_LIBRARY_PATH="$BASE/ovms/ovms/lib" "$BASE/ovms/ovms/bin/ovms" --version 2>/dev/null | head -2 | sed 's/^/# /' || true
} > evidencias/modelo_y_runtime_sha256.txt
cat evidencias/modelo_y_runtime_sha256.txt

echo "3) Paquete del agente..."
PAQ="dist/agente_local_v${VERSION}.tar.gz"
tar --exclude='./dist' --exclude='./.venv' --exclude='./modelos' --exclude='*.sqlite*' \
    --exclude='__pycache__' --exclude='./.env' --exclude='./.git' --exclude='./logs/*.jsonl' --exclude='./salidas/*.md' --exclude='./instalacion_limpia' -czf "$PAQ" .
(cd dist && sha256sum "$(basename "$PAQ")" > "$(basename "$PAQ").sha256")

echo "4) Verificación del paquete:"
(cd dist && sha256sum -c "$(basename "$PAQ").sha256")
cat "dist/$(basename "$PAQ").sha256"
