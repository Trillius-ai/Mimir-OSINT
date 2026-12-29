"""Servidor HTTP: página e API JSON (só leitura).

Fase 8D — segurança operacional da superfície HTTP:
- apenas GET/HEAD nas rotas conhecidas; outros métodos recebem 405;
- limites de tamanho do alvo/cabeçalhos, corpo recusado, timeout de socket;
- rate limit por IP e teto de pedidos concorrentes, generosos para LAN/TV,
  Grafana e validação read-only, mas suficientes para travar abuso;
- CSP e headers de segurança em todas as respostas, erros JSON genéricos
  sem detalhes internos e sem revelar versão do Python/servidor.
Não altera a fórmula do índice nem limiares de alerta.
"""
import copy
import gzip
import json
import math
import threading
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .config import CACHE_FILE, PORT, TRANSLATOR_URL
from .history import slim_history
from .operations import host_memory, prometheus, registry
from .pwa import png_icon
from .resilience import breakers
from .search import SearchUnavailable
from .state import lock, state
from .storage import read_forecast_archive, read_history, search_history
from .validate import health_report

PAGE = (Path(__file__).parent / "templates" / "index.html").read_text(encoding="utf-8")

# A UI é um único HTML com script/style inline e imagens/tiles HTTPS das
# fontes; o tradutor local pode ser HTTP na LAN (hostname:8091) e o
# anti-suspensão usa um vídeo mudo data: em loop. A CSP restringe tudo o
# resto: sem objetos, sem frames, sem forms externos.
CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: https:; "
    "media-src 'self' data:; "
    "connect-src 'self' https: http:; "
    "worker-src 'self'; "
    "manifest-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)

MAX_TARGET_BYTES = 4096
MAX_HEADERS = 64
RATE_LIMIT_REQUESTS = 600
RATE_LIMIT_WINDOW_SECONDS = 60.0
MAX_CONCURRENT_REQUESTS = 32


class RateLimiter:
    """Janela deslizante por IP; memória limitada por poda periódica."""

    def __init__(self, limit=RATE_LIMIT_REQUESTS, window=RATE_LIMIT_WINDOW_SECONDS):
        self.limit = limit
        self.window = window
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()
        self._last_prune = 0.0

    def allow(self, client, now=None):
        now = time.monotonic() if now is None else now
        with self._lock:
            if now - self._last_prune > self.window:
                self._last_prune = now
                stale = [ip for ip, hits in self._hits.items()
                         if not hits or hits[-1] <= now - self.window]
                for ip in stale:
                    del self._hits[ip]
            hits = self._hits[client]
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True


rate_limiter = RateLimiter()
_request_slots = threading.BoundedSemaphore(MAX_CONCURRENT_REQUESTS)


def render_page(translator_url=None):
    """Injeta a URL do tradutor configurada (OSINT_TRANSLATOR_URL).

    Vazia = o browser cai para http://<hostname>:8091/translate.
    json.dumps + escape de '<' para a URL nunca partir o <script>.
    """
    url = TRANSLATOR_URL if translator_url is None else translator_url
    encoded = json.dumps(url).replace("<", "\\u003c")
    return PAGE.replace("__OSINT_TRANSLATOR_URL_JSON__", encoded)


class Handler(BaseHTTPRequestHandler):
    server_version = "Mimir"
    sys_version = ""
    timeout = 10
    protocol_version = "HTTP/1.1"

    # -- respostas ------------------------------------------------------
    def _respond(self, status, body, content_type="application/json",
                 extra_headers=(), head=False):
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            for name, value in extra_headers:
                self.send_header(name, value)
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Permissions-Policy",
                             "camera=(), microphone=(), geolocation=(), payment=()")
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not head:
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _error(self, status, message, extra_headers=(), head=False):
        body = json.dumps({"error": message}).encode()
        self._respond(status, body, extra_headers=extra_headers, head=head)

    # -- métodos --------------------------------------------------------
    def do_GET(self):
        self._handle(head=False)

    def do_HEAD(self):
        self._handle(head=True)

    def _method_not_allowed(self):
        self.close_connection = True
        self._error(405, "method not allowed",
                    extra_headers=(("Allow", "GET, HEAD"),))

    do_POST = _method_not_allowed
    do_PUT = _method_not_allowed
    do_DELETE = _method_not_allowed
    do_PATCH = _method_not_allowed
    do_OPTIONS = _method_not_allowed
    do_TRACE = _method_not_allowed
    do_CONNECT = _method_not_allowed

    def _handle(self, head):
        # Limites antes de qualquer trabalho: alvo, cabeçalhos e corpo.
        if len(self.path.encode("utf-8", "ignore")) > MAX_TARGET_BYTES:
            self.close_connection = True
            return self._error(414, "request target too long", head=head)
        if len(self.headers) > MAX_HEADERS:
            self.close_connection = True
            return self._error(431, "too many headers", head=head)
        if self.headers.get("Transfer-Encoding") is not None:
            self.close_connection = True
            return self._error(400, "unsupported transfer encoding", head=head)
        try:
            content_length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self.close_connection = True
            return self._error(400, "invalid content length", head=head)
        if content_length != 0:
            # API só de leitura: nenhum pedido legítimo traz corpo.
            self.close_connection = True
            return self._error(413, "request body not accepted", head=head)
        if not rate_limiter.allow(self.client_address[0]):
            return self._error(429, "too many requests",
                               extra_headers=(("Retry-After", "60"),), head=head)
        if not _request_slots.acquire(blocking=False):
            return self._error(503, "server busy",
                               extra_headers=(("Retry-After", "5"),), head=head)
        try:
            self._route(head)
        finally:
            _request_slots.release()

    def _route(self, head):
        no_store = (("Cache-Control", "no-store"),)
        if self.path == "/health":
            with lock:
                snapshot = copy.deepcopy(state)
            report = health_report(snapshot)
            body = json.dumps(report).encode()
            self._respond(200 if report["status"] == "ok" else 503, body,
                          extra_headers=no_store, head=head)
        elif urlsplit(self.path).path in ("/sw.js", "/manifest.json"):
            resource = Path(__file__).parent / "templates" / urlsplit(self.path).path[1:]
            body = resource.read_bytes()
            content_type = ("application/javascript" if urlsplit(self.path).path.endswith(".js")
                            else "application/manifest+json")
            headers = [("Cache-Control", "no-cache")]
            if urlsplit(self.path).path == "/sw.js":
                headers.append(("Service-Worker-Allowed", "/"))
            self._respond(200, body, content_type,
                          extra_headers=headers, head=head)
        elif self.path in ("/icon-192.png", "/icon-512.png"):
            size = int(self.path.removeprefix("/icon-").removesuffix(".png"))
            self._respond(200, png_icon(size), "image/png",
                          extra_headers=(("Cache-Control",
                                          "public, max-age=86400, immutable"),),
                          head=head)
        elif self.path == "/live":
            self._respond(200, b'{"status":"ok"}', extra_headers=no_store, head=head)
        elif self.path in ("/api/operations", "/metrics"):
            report = registry.snapshot()
            report["circuit_breakers"] = breakers.snapshot()
            report["host_memory"] = host_memory()
            if self.path == "/metrics":
                body = prometheus(report).encode()
                content_type = "text/plain; version=0.0.4; charset=utf-8"
            else:
                body = json.dumps(report, allow_nan=False).encode()
                content_type = "application/json"
            self._respond(200, body, content_type, extra_headers=no_store, head=head)
        elif urlsplit(self.path).path == "/api/forecasts":
            params = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
            try:
                if set(params) - {"limit"} or any(len(v) != 1 for v in params.values()):
                    raise ValueError("invalid parameter")
                limit = int(params.get("limit", ["5000"])[0])
                if not 1 <= limit <= 5000:
                    raise ValueError("invalid limit")
            except (TypeError, ValueError):
                body, status = b'{"error":"invalid forecast parameters"}', 400
            else:
                try:
                    body = json.dumps(
                        read_forecast_archive(CACHE_FILE, limit)).encode()
                    status = 200
                except Exception:
                    body, status = b'{"error":"forecast archive unavailable"}', 503
            self._respond(status, body, extra_headers=no_store, head=head)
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
                body, status = json.dumps(result, ensure_ascii=False).encode(), 200
            except (TypeError, ValueError):
                body, status = b'{"error":"invalid search parameters"}', 400
            except SearchUnavailable:
                body, status = b'{"error":"search unavailable"}', 503
            except Exception:
                body, status = b'{"error":"search unavailable"}', 503
            self._respond(status, body, extra_headers=no_store, head=head)
        elif self.path == "/api/history":
            try:
                body = json.dumps(slim_history(read_history(CACHE_FILE))).encode()
                status = 200
            except Exception:
                body, status = b'{"error":"history unavailable"}', 503
            self._respond(status, body, extra_headers=no_store, head=head)
        elif self.path in ("/api", "/api/mapa"):
            with lock:
                slim = copy.deepcopy(state)
            if self.path == "/api/mapa":
                # Dados pesados do mapa, fora da resposta principal leve.
                keep = ("war_events", "mil", "mil_tracks", "ships",
                        "ship_tracks", "flights_lisbon", "iss", "satellites",
                        "quakes", "alerts", "events")
                slim = {k: slim.get(k) for k in keep}
                for key in ("mil_tracks", "ship_tracks"):
                    tracks = slim.get(key) or {}
                    slim[key] = {k: [[round(pt[0], 3), round(pt[1], 3)]
                                      for pt in (v[::max(1, math.ceil(len(v) / 25))] if len(v) > 25 else v)]
                                 for k, v in tracks.items()}
            else:
                # /api leve para UI/PWA: mapa em /api/mapa, histórico
                # instrumentado em /api/history e /api/forecasts; chaves
                # internas/não usadas pela UI ficam fora.
                for key in ("war_events", "mil", "mil_tracks", "ships",
                            "ship_tracks", "flights_lisbon", "iss",
                            "satellites", "forecast_observations", "series",
                            "signal_series", "index_shadow", "eonet_coverage",
                            "mil_stats", "rss_status", "synthesis_rss", "weather_status",
                            "ukraine_front"):
                    slim.pop(key, None)
                slim["history"] = slim_history(slim.get("history"))
                # Registo completo de candidatos fica no estado/cache;
                # a UI só precisa dos dias recentes.
                if isinstance(slim.get("forecast_candidates"), list):
                    slim["forecast_candidates"] = slim["forecast_candidates"][-16:]
                if isinstance(slim.get("opportunity_ledger"), list):
                    slim["opportunity_ledger"] = slim["opportunity_ledger"][-45:]
                if isinstance(slim.get("escalation_ledger"), list):
                    slim["escalation_ledger"] = slim["escalation_ledger"][-60:]
                if isinstance(slim.get("escalation_events"), list):
                    slim["escalation_events"] = slim["escalation_events"][-100:]
            body = json.dumps(slim).encode()
            headers = list(no_store)
            if "gzip" in (self.headers.get("Accept-Encoding") or ""):
                body = gzip.compress(body, 6)
                headers.append(("Content-Encoding", "gzip"))
                headers.append(("Vary", "Accept-Encoding"))
            self._respond(200, body, extra_headers=headers, head=head)
        elif self.path in ("/", "/index.html"):
            body = render_page().encode()
            self._respond(200, body, "text/html; charset=utf-8",
                          extra_headers=(("Cache-Control", "no-cache"),), head=head)
        else:
            self._error(404, "not found", head=head)

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64
    allow_reuse_address = True


def serve():
    Server(("0.0.0.0", PORT), Handler).serve_forever()
