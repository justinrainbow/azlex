#!/bin/bash
# GLM-OCR vLLM server on 127.0.0.1:8080, the settings every GPU-worker GLM run used. --enforce-eager: no CUDA graphs
# (the first runs had no usable nvcc); 0.72 leaves room for the desktop on the 12 GB card.
. "$(dirname "$0")/env.sh"
exec $VLM_HOME/venvs/glm/bin/vllm serve zai-org/GLM-OCR --revision 2e85a62840ccac27daa451df36c736c4636b8628 --host 127.0.0.1 --port 8080 \
  --served-model-name glm-ocr --speculative-config '{"method": "mtp", "num_speculative_tokens": 3}' \
  --gpu-memory-utilization 0.72 --max-model-len 16384 --enforce-eager
