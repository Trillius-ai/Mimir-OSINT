"""Fase 35: UN News devolve gzip mesmo sem Accept-Encoding."""
import gzip
from datetime import datetime, timezone
from email.message import Message
from email.utils import format_datetime

import pytest

from osint_mundo import fetch as fetch_module
from osint_mundo.fetch import _decode_response
from osint_mundo.news import parse_rss
from osint_mundo.source_health import HOUR, run_source

NOW = datetime(2026, 12, 29, 12, 52, tzinfo=timezone.utc)
UN_RSS = f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xml:base="https://news.un.org/en/">
  <channel>
    <title>UN News - Global perspective Human stories</title>
    <link>https://news.un.org/en/</link>
    <item>
      <title>UN fixture headline</title>
      <link>https://news.un.org/en/story/2026/12/fixture</link>
      <pubDate>{format_datetime(NOW)}</pubDate>
    </item>
  </channel>
</rss>"""


def headers(content_encoding=None):
    result = Message()
    result["Content-Type"] = "application/rss+xml; charset=utf-8"
    if content_encoding:
        result["Content-Encoding"] = content_encoding
    return result


def test_onu_gzip_declarado_e_parseado_como_rss():
    body = gzip.compress(UN_RSS.encode())
    text = _decode_response(body, headers("gzip"))
    rows = parse_rss(text, "news.un.org", now=NOW)
    assert [row["title"] for row in rows] == ["UN fixture headline"]


def test_onu_gzip_nao_solicitado_sem_header_tambem_e_detectado():
    # Produção recebia magic bytes gzip; sem descompressão, ElementTree
    # classificava um feed válido como invalid_response.
    body = gzip.compress(UN_RSS.encode())
    assert parse_rss(_decode_response(body, headers()), "news.un.org", now=NOW)


def test_fetch_anuncia_gzip_e_descomprime_resposta(monkeypatch):
    seen = {}

    class Response:
        headers = headers("gzip")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, limit):
            return gzip.compress(UN_RSS.encode())[:limit]

    def fake_urlopen(request, timeout):
        seen["headers"] = dict(request.header_items())
        seen["timeout"] = timeout
        return Response()

    monkeypatch.setattr(fetch_module.urllib.request, "urlopen", fake_urlopen)
    text = fetch_module._fetch("https://news.un.org/feed", timeout=20)
    assert seen["headers"]["Accept-encoding"] == "gzip"
    assert parse_rss(text, "news.un.org", now=NOW)[0]["domain"] == "news.un.org"


def test_gzip_corrompido_continua_invalid_response():
    meta = {}
    rows = run_source(
        meta, "news.un.org",
        lambda: parse_rss(
            _decode_response(b"\x1f\x8bnot-gzip", headers("gzip")),
            "news.un.org", now=NOW),
        2 * HOUR, 2 * HOUR, lambda: NOW.timestamp(), allow_empty=True)
    assert rows is None
    assert meta["last_result"] == "invalid_response"
    assert meta["last_error"] == "invalid_response"


def test_gzip_expandido_respeita_limite(monkeypatch):
    monkeypatch.setattr(fetch_module, "MAX_RESPONSE_BYTES", 128)
    with pytest.raises(ValueError, match="16 MiB"):
        _decode_response(gzip.compress(b"x" * 129), headers("gzip"))


def test_encoding_nao_suportado_e_erro_honesto():
    with pytest.raises(ValueError, match="não suportado"):
        _decode_response(b"not-brotli", headers("br"))
