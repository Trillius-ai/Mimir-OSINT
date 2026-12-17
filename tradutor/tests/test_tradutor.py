"""Testes do tradutor sem rede; Argos real só se estiver instalado."""
import json
import sys
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app  # noqa: E402


def fake_translate(q, source, target):
    return f"[{source}->{target}] {q}"


def test_heuristica_pt_devolve_original():
    q = "Governo anuncia novas medidas para Portugal"
    out, source, code = app.translate_text(q, "pt", translator=fake_translate)
    assert (out, source, code) == (q, "pt", 200)


def test_heuristica_pt_br_devolve_original():
    q = "Presidente do Brasil fala sobre a economia do país"
    out, source, code = app.translate_text(q, "pt", translator=fake_translate)
    assert (out, source, code) == (q, "pt", 200)


def test_marcas_pt_detetam_portugues():
    assert app.detect_source("A inflação não abranda") == "pt"


def test_ingles_traduz_para_pt():
    out, source, code = app.translate_text(
        "Markets fall as conflict escalates", "pt",
        translator=fake_translate, detector=lambda q: "en")
    assert source == "en" and code == 200
    assert out.startswith("[en->pt]")


def test_lingua_desconhecida_devolve_422():
    out, source, code = app.translate_text(
        "Bonjour le monde", "pt",
        translator=fake_translate, detector=lambda q: "fr")
    assert out is None and source == "fr" and code == 422


def test_mesma_lingua_nao_traduz():
    q = "Hello world"
    out, source, code = app.translate_text(
        q, "en", translator=fake_translate, detector=lambda q: "en")
    assert (out, source, code) == (q, "en", 200)


@pytest.fixture()
def server():
    handler = type("TestH", (app.H,), {"translator": staticmethod(fake_translate),
                                       "detector": staticmethod(lambda q: "en")})
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_http_health(server):
    with urllib.request.urlopen(server + "/health", timeout=5) as r:
        data = json.loads(r.read())
    assert data["status"] == "ok" and data["languages"] == ["en", "pt"]


def test_http_translate_contrato(server):
    req = urllib.request.Request(
        server + "/translate",
        data=json.dumps({"q": "Hello world", "target": "pt"}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        data = json.loads(r.read())
        assert r.headers["Access-Control-Allow-Origin"] == "*"
    assert data == {"translatedText": "[en->pt] Hello world", "source": "en"}


def test_http_options_cors(server):
    req = urllib.request.Request(server + "/translate", method="OPTIONS")
    with urllib.request.urlopen(req, timeout=5) as r:
        assert r.status == 204
        assert r.headers["Access-Control-Allow-Origin"] == "*"


@pytest.mark.skipif(app._argos is None,
                    reason="argostranslate/modelos não instalados neste ambiente")
def test_argos_real_en_pt():
    out, source, code = app.translate_text(
        "Markets fall as conflict escalates in the region", "pt")
    assert code == 200 and source == "en" and out and "Mercados" in out
