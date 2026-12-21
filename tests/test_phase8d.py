"""Fase 8D: segurança operacional da superfície HTTP. Sem rede externa."""
import json
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer

import pytest

from osint_mundo import server as server_mod
from osint_mundo import state as state_mod
from osint_mundo.server import Handler, RateLimiter
from tests.conftest import make_state


@pytest.fixture
def server():
    saved = dict(state_mod.state)
    state_mod.state.clear()
    state_mod.state.update(make_state(datetime.now(timezone.utc)))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    state_mod.state.clear()
    state_mod.state.update(saved)


def _request(url, method="GET", data=None, headers=None):
    req = urllib.request.Request(url, method=method, data=data,
                                 headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def test_metodos_escrita_405_com_allow(server):
    for method in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS"):
        status, headers, body = _request(server + "/api", method=method, data=b"{}")
        assert status == 405, method
        assert headers.get("Allow") == "GET, HEAD"
        assert json.loads(body) == {"error": "method not allowed"}


def test_head_sem_corpo_mas_com_headers(server):
    status, headers, body = _request(server + "/health", method="HEAD")
    assert status == 200
    assert body == b""
    assert int(headers["Content-Length"]) > 0


def test_headers_seguranca_em_tudo(server):
    for path in ("/", "/api", "/health", "/nao-existe"):
        _, headers, _ = _request(server + path)
        csp = headers.get("Content-Security-Policy", "")
        assert "default-src 'self'" in csp
        # Vídeo anti-suspensão da UI é data:; sem isto a CSP gera erro
        # de consola em todas as páginas (testes UI falham).
        assert "media-src 'self' data:" in csp
        assert "object-src 'none'" in csp
        assert "frame-ancestors 'none'" in csp
        assert headers.get("X-Content-Type-Options") == "nosniff"
        assert headers.get("X-Frame-Options") == "DENY"
        assert headers.get("Referrer-Policy") == "no-referrer"
        assert "camera=()" in headers.get("Permissions-Policy", "")
        # Sem revelar versão do Python nem do servidor base.
        assert "Python" not in headers.get("Server", "")


def test_api_e_health_sem_cache(server):
    for path in ("/api", "/health", "/api/operations", "/metrics"):
        _, headers, _ = _request(server + path)
        assert headers.get("Cache-Control") == "no-store", path


def test_404_json_generico(server):
    status, headers, body = _request(server + "/../etc/passwd")
    assert status == 404
    assert json.loads(body) == {"error": "not found"}
    assert headers.get("Content-Type") == "application/json"


def test_alvo_demasiado_longo_414(server):
    status, _, body = _request(server + "/api/search?q=" + "a" * 5000)
    assert status == 414
    assert json.loads(body) == {"error": "request target too long"}


def test_corpo_em_get_recusado(server):
    status, _, body = _request(server + "/api", data=b"x")
    assert status == 413
    assert json.loads(body) == {"error": "request body not accepted"}


def test_rate_limit_429(server, monkeypatch):
    monkeypatch.setattr(server_mod, "rate_limiter", RateLimiter(limit=2, window=60))
    assert _request(server + "/live")[0] == 200
    assert _request(server + "/live")[0] == 200
    status, headers, body = _request(server + "/live")
    assert status == 429
    assert headers.get("Retry-After") == "60"
    assert json.loads(body) == {"error": "too many requests"}


def test_rate_limiter_janela_deslizante():
    limiter = RateLimiter(limit=2, window=10)
    assert limiter.allow("10.0.0.1", now=100.0)
    assert limiter.allow("10.0.0.1", now=101.0)
    assert not limiter.allow("10.0.0.1", now=102.0)
    assert limiter.allow("10.0.0.2", now=102.0)  # outro IP não é afetado
    assert limiter.allow("10.0.0.1", now=111.0)  # janela passou


def test_concorrencia_limitada_503(server, monkeypatch):
    slots = threading.BoundedSemaphore(1)
    assert slots.acquire(blocking=False)
    monkeypatch.setattr(server_mod, "_request_slots", slots)
    status, headers, body = _request(server + "/live")
    assert status == 503
    assert headers.get("Retry-After") == "5"
    assert json.loads(body) == {"error": "server busy"}
