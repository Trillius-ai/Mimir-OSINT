"""Servidor HTTP: página e API JSON."""
import copy
import gzip
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import PORT, TRANSLATOR_URL
from .history import slim_history
from .state import lock, state
from .validate import health_report

PAGE = (Path(__file__).parent / "templates" / "index.html").read_text(encoding="utf-8")


def render_page(translator_url=None):
    """Injeta a URL do tradutor configurada (OSINT_TRANSLATOR_URL).

    Vazia = o browser cai para http://<hostname>:8091/translate.
    json.dumps + escape de '<' para a URL nunca partir o <script>.
    """
    url = TRANSLATOR_URL if translator_url is None else translator_url
    encoded = json.dumps(url).replace("<", "\\u003c")
    return PAGE.replace("__OSINT_TRANSLATOR_URL_JSON__", encoded)

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            with lock:
                snapshot = copy.deepcopy(state)
            report = health_report(snapshot)
            body = json.dumps(report).encode()
            self.send_response(200 if report["status"] == "ok" else 503)
            self.send_header("Content-Type", "application/json")
        elif self.path == "/api":
            with lock:
                slim = copy.deepcopy(state)
            # trajetos: no máximo 25 pontos, coordenadas arredondadas,
            # sem timestamps (a UI só desenha a linha)
            for key in ("mil_tracks", "ship_tracks"):
                tracks = slim.get(key) or {}
                slim[key] = {k: [[round(pt[0], 3), round(pt[1], 3)]
                                  for pt in (v[::max(1, len(v) // 25)] if len(v) > 25 else v)]
                             for k, v in tracks.items()}
            slim.pop("ukraine_front", None)
            # Histórico instrumentado fica completo na cache; na API só
            # t/index/v/parts, para não inchar a resposta a cada recolha.
            slim["history"] = slim_history(slim.get("history"))
            body = json.dumps(slim).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            if "gzip" in (self.headers.get("Accept-Encoding") or ""):
                body = gzip.compress(body, 6)
                self.send_header("Content-Encoding", "gzip")
        elif self.path in ("/", "/index.html"):
            body = render_page().encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
        else:
            self.send_response(404)
            body = b"not found"
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def serve():
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
