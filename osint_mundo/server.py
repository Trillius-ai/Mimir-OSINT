"""Servidor HTTP: página e API JSON."""
import copy
import gzip
import json
import math
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .config import CACHE_FILE, PORT, TRANSLATOR_URL
from .history import slim_history
from .operations import prometheus, registry
from .resilience import breakers
from .search import SearchUnavailable
from .state import lock, state
from .storage import read_forecast_archive, read_history, search_history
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
        elif self.path in ("/sw.js", "/manifest.json"):
            resource = Path(__file__).parent / "templates" / self.path[1:]
            body = resource.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript" if self.path.endswith(".js") else "application/manifest+json")
            self.send_header("Cache-Control", "no-cache")
        elif self.path == "/live":
            body = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
        elif self.path in ("/api/operations", "/metrics"):
            report = registry.snapshot()
            report["circuit_breakers"] = breakers.snapshot()
            if self.path == "/metrics":
                body = prometheus(report).encode()
                content_type = "text/plain; version=0.0.4; charset=utf-8"
            else:
                body = json.dumps(report, allow_nan=False).encode()
                content_type = "application/json"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
        elif self.path == "/api/forecasts":
            try:
                body = json.dumps(read_forecast_archive(CACHE_FILE, 5000)).encode()
                self.send_response(200)
            except Exception:
                body = b'{"error":"forecast archive unavailable"}'
                self.send_response(503)
            self.send_header("Content-Type", "application/json")
        elif urlsplit(self.path).path == "/api/search":
            params = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
            try:
                if any(len(values) != 1 for values in params.values()):
                    raise ValueError("duplicate parameter")
                limit = int(params.get("limit", ["20"])[0])
                offset = int(params.get("offset", ["0"])[0])
                result = search_history(
                    CACHE_FILE, params.get("q", [""])[0], limit=limit,
                    offset=offset, kind=params.get("kind", ["all"])[0])
                body = json.dumps(result, ensure_ascii=False).encode()
                self.send_response(200)
            except (TypeError, ValueError):
                body = b'{"error":"invalid search parameters"}'
                self.send_response(400)
            except SearchUnavailable:
                body = b'{"error":"search unavailable"}'
                self.send_response(503)
            except Exception:
                body = b'{"error":"search unavailable"}'
                self.send_response(503)
            self.send_header("Content-Type", "application/json")
        elif self.path == "/api/history":
            try:
                body = json.dumps(slim_history(read_history(CACHE_FILE))).encode()
                self.send_response(200)
            except Exception:
                body = b'{"error":"history unavailable"}'
                self.send_response(503)
            self.send_header("Content-Type", "application/json")
        elif self.path == "/api":
            with lock:
                slim = copy.deepcopy(state)
            # trajetos: no máximo 25 pontos, coordenadas arredondadas,
            # sem timestamps (a UI só desenha a linha)
            for key in ("mil_tracks", "ship_tracks"):
                tracks = slim.get(key) or {}
                slim[key] = {k: [[round(pt[0], 3), round(pt[1], 3)]
                                  for pt in (v[::max(1, math.ceil(len(v) / 25))] if len(v) > 25 else v)]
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
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def serve():
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
