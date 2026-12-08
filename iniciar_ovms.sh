#!/bin/bash
# Inicia OpenVINO Model Server con Qwen3-4B INT4 en CPU, SOLO en 127.0.0.1:8000.
BASE="${BASE:-/media/osint/data/Agente_IA/Proyecto5}"
export LD_LIBRARY_PATH=$BASE/ovms/ovms/lib
export PATH=$PATH:$BASE/ovms/ovms/bin
exec ovms --model_path $BASE/modelos/Qwen3-4B-int4-ov \
     --model_name qwen3-4b-int4 \
     --task text_generation \
     --target_device CPU \
     --tool_parser hermes3 \
     --rest_port 8000 \
     --rest_bind_address 127.0.0.1 \
     --cache_dir $BASE/ovms_cache \
     --log_level INFO
