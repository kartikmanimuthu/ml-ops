FROM vllm/vllm-openai:latest

# Install git (needed to install transformers from source for Gemma 4 support)
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*

# Upgrade transformers from source for Gemma 4 (gemma4 architecture) support
RUN pip install --upgrade --no-cache-dir \
    "git+https://github.com/huggingface/transformers.git" \
    accelerate

# HuggingFace cache directory — will be backed by EFS mount
ENV HF_HOME=/root/.cache/huggingface
ENV TRANSFORMERS_CACHE=/root/.cache/huggingface
ENV VLLM_USAGE_SOURCE=production

# Health check against VLLM's built-in endpoint
# start-period=300s allows time for first-run model download from HF
HEALTHCHECK --interval=30s --timeout=10s --start-period=300s --retries=3 \
  CMD curl -f http://localhost:8000/health || exit 1

EXPOSE 8000
