"""Configuração e constantes."""
import os

CACHE_FILE = os.environ.get("OSINT_CACHE", "/data/cache.json")
PORT = int(os.environ.get("OSINT_PORT", "8090"))
COLLECT_SECONDS = 1800
TRACK_SECONDS = 300
USER_AGENT = "osint-mundo/3.0 (uso pessoal)"
