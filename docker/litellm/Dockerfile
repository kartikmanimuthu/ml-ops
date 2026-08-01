FROM ghcr.io/berriai/litellm:main-latest

COPY config.yaml /app/litellm_config_template.yaml
COPY entrypoint.sh /litellm_entrypoint.sh
RUN chmod +x /litellm_entrypoint.sh

EXPOSE 4000

ENTRYPOINT ["/litellm_entrypoint.sh"]
