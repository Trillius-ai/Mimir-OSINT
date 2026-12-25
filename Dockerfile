# Mimir OSINT — imagem própria, sem dependências externas.
# Multi-arch (arm64 no Pi, amd64 no CI). Alpine: app só usa biblioteca
# padrão, imagem ~3x mais pequena que a slim.
# Base via mirror.gcr.io (espelho Google do Docker Hub): o ECR público
# devolveu 429 "Data limit exceeded" na CI (quota de dados esgotada).
FROM mirror.gcr.io/library/python:3.12-alpine

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Europe/Lisbon \
    OSINT_PORT=8090 \
    OSINT_CACHE=/data/cache.json

WORKDIR /app

# Utilizador não-root. O entrypoint arranca como root só para acertar
# permissões do volume /data (no Pi o cache.json antigo é de root) e
# depois baixa para este utilizador antes de correr a app.
RUN addgroup -g 10001 app \
    && adduser -D -u 10001 -G app -H -s /sbin/nologin app \
    && mkdir -p /data \
    && chown app:app /data

COPY tz/Lisbon /usr/share/zoneinfo/Europe/Lisbon
COPY --chown=app:app osint_mundo ./osint_mundo
COPY --chown=app:app docker-entrypoint.py /usr/local/bin/docker-entrypoint.py
RUN chmod -R a+rX /app /usr/local/bin/docker-entrypoint.py

VOLUME ["/data"]
EXPOSE 8090

# /health devolve 503 enquanto a primeira recolha não terminar ou os
# dados estiverem velhos/inválidos; start-period dá tempo à recolha.
HEALTHCHECK --interval=60s --timeout=10s --start-period=240s --retries=3 \
    CMD python3 -c "import urllib.request,sys; \
sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8090/health', timeout=8).status == 200 else 1)"

ENTRYPOINT ["python3", "/usr/local/bin/docker-entrypoint.py"]
CMD ["python3", "-m", "osint_mundo"]
