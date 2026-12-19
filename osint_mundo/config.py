"""Configuração e constantes."""
import os

CACHE_FILE = os.environ.get("OSINT_CACHE", "/data/cache.json")
PORT = int(os.environ.get("OSINT_PORT", "8090"))
# URL completa do tradutor (ex.: https://tradutor.exemplo/translate).
# Vazio = o browser usa http://<hostname do Mimir>:8091/translate.
TRANSLATOR_URL = os.environ.get("OSINT_TRANSLATOR_URL", "").strip()
COLLECT_SECONDS = 1800
TRACK_SECONDS = 300
USER_AGENT = "osint-mundo/3.0 (uso pessoal)"
