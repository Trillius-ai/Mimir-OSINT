# Tradutor Argos EN<->PT sem PyTorch/stanza/spacy.
# Modelo de tradução já era CTranslate2; torch só vinha do stanza
# (divisão de frases). Substituído por MiniSBD (ONNX, ~180 KB/língua)
# + stub stanza mínimo porque argostranslate importa-o sem guarda.
# Base via mirror.gcr.io (espelho Google do Docker Hub): o ECR público
# devolveu 429 "Data limit exceeded" na CI (quota de dados esgotada).
FROM mirror.gcr.io/library/python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/home/app \
    TRADUTOR_PORT=8091 \
    ARGOS_CHUNK_TYPE=MINISBD \
    PYTHONPATH=/app/stubs

WORKDIR /app
COPY requirements.txt install_models.py ./
COPY stubs ./stubs

RUN pip install --no-cache-dir --no-deps "argostranslate==1.11.0" \
    && pip install --no-cache-dir -r requirements.txt \
    && python3 install_models.py \
    && useradd --create-home --uid 10001 app \
    && chown -R app:app /home/app /app

COPY --chown=app:app app.py ./

USER app
EXPOSE 8091

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8091/health', timeout=4)"

CMD ["python3", "app.py"]
