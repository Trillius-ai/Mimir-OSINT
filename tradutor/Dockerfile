# Tradutor local Argos EN<->PT — imagem autónoma, sem pip no arranque.
FROM public.ecr.aws/docker/library/python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/home/app \
    TRADUTOR_PORT=8091

WORKDIR /app
COPY requirements.txt install_models.py ./

# Instala dependências e modelos Argos na imagem. As bibliotecas
# NVIDIA/CUDA/Triton vêm como dependências transitivas do torch mas
# não são usadas em CPU (removidas e testadas no Pi a 2026-12-16).
# O torch fica: o stanza (divisão de frases do Argos) importa-o;
# removê-lo não foi provado seguro sem testar a imagem construída.
# torch fixado <2.6: o stanza/Argos carrega checkpoints antigos e o
# torch>=2.6 recusa-os com weights_only=True (erro visto no Pi).
# Índice CPU evita descarregar as wheels NVIDIA/CUDA (vários GB).
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu "torch==2.5.1" \
    && pip install --no-cache-dir -r requirements.txt \
    && python3 install_models.py \
    && SP=$(python3 -c "import sysconfig; print(sysconfig.get_paths()['purelib'])") \
    && rm -rf "$SP/nvidia" "$SP/triton" "$SP/cuda" \
    && useradd --create-home --uid 10001 app \
    && chown -R app:app /home/app /app

COPY app.py ./

USER app
EXPOSE 8091

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8091/health', timeout=4)"

CMD ["python3", "app.py"]
