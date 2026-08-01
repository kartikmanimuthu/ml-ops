#!/bin/bash
set -e

# Substitute INTERNAL_ALB_DNS into config at container startup
sed "s|INTERNAL_ALB_DNS|${INTERNAL_ALB_DNS}|g" \
  /app/litellm_config_template.yaml > /app/config.yaml

exec litellm --config /app/config.yaml --port 4000
