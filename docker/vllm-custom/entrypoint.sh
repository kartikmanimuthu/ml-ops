#!/bin/bash
set -e

# Both are supplied by the task definition; the defaults keep the image
# runnable standalone for a local smoke test.
MODEL_DIR="${MODEL_DIR:-/models/custom-model}"
SERVED_MODEL_NAME="${SERVED_MODEL_NAME:-custom-model}"

S3_BUCKET="${MODEL_S3_BUCKET}"
S3_KEY="${MODEL_S3_KEY}"

if [ ! -d "${MODEL_DIR}" ]; then
  echo "Downloading model from s3://${S3_BUCKET}/${S3_KEY} ..."
  mkdir -p /models
  aws s3 cp "s3://${S3_BUCKET}/${S3_KEY}" /tmp/model.tar.gz
  echo "Extracting model..."
  tar -xzf /tmp/model.tar.gz -C /models/
  rm /tmp/model.tar.gz
  echo "Model ready at ${MODEL_DIR}"
else
  echo "Model already present at ${MODEL_DIR}, skipping download."
fi

exec python -m vllm.entrypoints.openai.api_server \
  --model "${MODEL_DIR}" \
  --dtype bfloat16 \
  --max-model-len "${MAX_MODEL_LEN:-8192}" \
  --gpu-memory-utilization "${GPU_MEMORY_UTILIZATION:-0.90}" \
  --tensor-parallel-size "${GPU_COUNT:-1}" \
  --port 8000 \
  --host 0.0.0.0 \
  --trust-remote-code \
  --served-model-name "${SERVED_MODEL_NAME}"
