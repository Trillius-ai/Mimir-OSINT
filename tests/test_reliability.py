from datetime import datetime, timedelta, timezone

from osint_mundo.credibility import score_news
from osint_mundo.history import FORMULA_VERSION
from osint_mundo.news import categorize, parse_rss, safe_url
from osint_mundo.quality import apply_quality
from osint_mundo.storage import read_history, record_snapshot, save_cache


def test_same_publisher_is_not_independent():
    rows = score_news([
        {"title": "Global markets decline overnight", "domain": "bbc.com"},
        {"title": "Global markets decline overnight", "domain": "www.bbc.co.uk"},
        {"title": "Global markets decline overnight", "domain": "example.org"},
    ])
    assert rows[0]["corroboration"] == 1
    assert rows[0]["verification"] == "não verificada"
    assert rows[0]["credibility"] != "corroborada"


def test_headline_word_boundaries():
    assert categorize("Local bakery wins award") == "Geral"
    assert categorize("Oil markets decline") == "Economia"


def test_news_old_and_unsafe():
    old = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    xml = f"""<rss><channel><item><title>Old report</title><link>https://example.com</link>
    <pubDate>{old}</pubDate></item><item><title>Bad URL</title>
    <link>javascript:alert(1)</link></item></channel></rss>"""
    assert not parse_rss(xml, "example.com")
    assert not safe_url("javascript:alert(1)")


def test_missing_source_preserves_previous_component_and_marks_coverage():
    parts = {"Desastres e alertas": 0}
    previous = {"v": FORMULA_VERSION, "parts": {"Desastres e alertas": 10}}
    updated, quality = apply_quality(parts, ["disasters"], previous)
    assert updated["Desastres e alertas"] == 10
    assert quality["coverage"] == 88
    assert quality["provisional"]
    assert quality["carried"] == ["disasters"]


def test_missing_source_without_history_is_unknown():
    _, quality = apply_quality({"Desastres e alertas": 0}, ["disasters"], {})
    assert quality["unavailable"] == ["disasters"]


def test_cache_atomic_and_sqlite_history(tmp_path):
    p = tmp_path / "cache.json"
    snapshot = {"history": [{"t": "2026-01-01T00:00:00+00:00", "index": 32, "v": 4, "coverage": 88}]}
    save_cache(p, snapshot)
    assert p.exists()
    record_snapshot(p, snapshot)
    record_snapshot(p, snapshot)
    assert read_history(p) == snapshot["history"]


def test_world_bank_context_uses_observation_year():
    from osint_mundo.context import parse_indicator

    rows = parse_indicator([{}, [
        {"countryiso3code": "PRT", "date": "2023", "value": 10},
        {"countryiso3code": "PRT", "date": "2024", "value": None},
        {"countryiso3code": "PRT", "date": "2022", "value": 5},
    ]], "SM.POP.TOTL")
    assert rows[0]["year"] == "2023" and rows[0]["value"] == 10
