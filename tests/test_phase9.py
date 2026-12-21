"""Fase 9: PWA instalável e snapshots offline limitados/privados."""
import json
import struct
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from osint_mundo import server as server_mod
from osint_mundo import state as state_mod
from osint_mundo.pwa import png_icon
from osint_mundo.server import Handler
from tests.conftest import make_state

ROOT = Path(__file__).parents[1]


@pytest.fixture
def server():
    saved = dict(state_mod.state)
    state_mod.state.clear()
    state_mod.state.update(make_state(datetime.now(timezone.utc)))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    state_mod.state.clear()
    state_mod.state.update(saved)


def _get(url, method="GET"):
    req = urllib.request.Request(url, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


def test_manifest_instalavel_e_icones(server):
    status, headers, body = _get(server + "/manifest.json")
    assert status == 200
    assert headers["Content-Type"] == "application/manifest+json"
    assert headers["Cache-Control"] == "no-cache"
    manifest = json.loads(body)
    assert manifest["id"] == manifest["start_url"] == manifest["scope"] == "/"
    assert manifest["display"] == "standalone"
    assert {icon["sizes"] for icon in manifest["icons"]} == {"192x192", "512x512"}
    assert all("maskable" in icon["purpose"] for icon in manifest["icons"])

    for size in (192, 512):
        status, headers, body = _get(server + f"/icon-{size}.png")
        assert status == 200
        assert headers["Content-Type"] == "image/png"
        assert "immutable" in headers["Cache-Control"]
        assert body[:8] == b"\x89PNG\r\n\x1a\n"
        assert struct.unpack(">II", body[16:24]) == (size, size)
        assert body == png_icon(size)
    status, _, body = _get(server + "/icon-512.png", method="HEAD")
    assert status == 200 and body == b""


def test_service_worker_politica_offline(server):
    status, headers, body = _get(server + "/sw.js")
    assert status == 200
    assert headers["Cache-Control"] == "no-cache"
    assert headers["Service-Worker-Allowed"] == "/"
    sw = body.decode()
    # Versão nova invalida caches mimir-* anteriores e assume clientes.
    assert "const VERSION = 'v2'" in sw
    assert "key.startsWith('mimir-')" in sw
    assert "skipWaiting" in sw and "clients.claim" in sw
    # Só shell + três snapshots agregados entram em cache.
    assert "DATA_PATHS = new Set(['/api', '/api/history', '/api/forecasts'])" in sw
    assert "'/api/search'" not in sw.split("DATA_PATHS")[1].split(");")[0]
    for private in ("mil", "mil_tracks", "ships", "ship_tracks",
                    "flights_lisbon", "war_events", "iss", "satellites"):
        assert f"'{private}'" in sw
    assert "history: 96" in sw and "forecasts: 100" in sw and "news: 60" in sw
    assert "offline_snapshot" in sw and "as_of" in sw
    assert "X-Mimir-Offline" in sw
    # 503 com snapshot serve cache marcada; sem snapshot mantém erro explícito.
    assert "cachedData(cache, cacheKey)) || response" in sw
    assert "offline and no cached snapshot" in sw


def test_pagina_estado_ligacao_e_pesquisa_local(server):
    status, _, body = _get(server + "/")
    assert status == 200
    html = body.decode()
    assert 'id="connection"' in html and 'aria-live="polite"' in html
    assert "window.addEventListener('offline'" in html
    assert "window.addEventListener('online'" in html
    assert "localArchiveSearch" in html
    assert "snapshot local offline" in html
    assert "warmOfflineSnapshots" in html
    assert "/api/forecasts?limit=100" in html
    assert 'rel="apple-touch-icon"' in html
    # SW também em testes/automação: sem isto offline não era testável.
    assert "navigator.webdriver" not in html


def test_forecasts_limit_para_snapshot(server, monkeypatch, tmp_path):
    from osint_mundo.storage import record_snapshot

    cache = tmp_path / "cache.json"
    monkeypatch.setattr(server_mod, "CACHE_FILE", str(cache))
    forecasts = [
        {"id": f"f{i}", "created": f"2026-12-{i + 1:02d}T00:00:00+00:00",
         "prob": 0.5, "baseline": 0.5, "outcome": None}
        for i in range(3)
    ]
    record_snapshot(cache, {"forecasts": forecasts})
    status, _, body = _get(server + "/api/forecasts?limit=2")
    assert status == 200
    assert [item["id"] for item in json.loads(body)] == ["f1", "f2"]
    for suffix in ("?limit=0", "?limit=5001", "?limit=x", "?limit=1&limit=2",
                   "?outro=1"):
        status, _, body = _get(server + "/api/forecasts" + suffix)
        assert status == 400, suffix
        assert json.loads(body) == {"error": "invalid forecast parameters"}


def test_readme_documenta_privacidade_offline():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "PWA/offline (Fase 9)" in readme
    assert "nunca guarda" in readme and "pesquisas" in readme
    assert "96 pontos de histórico" in readme
