"""Offline regression fixtures: source freshness, quota, schema and cache."""
import json
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from urllib.error import HTTPError

from osint_mundo.context import parse_indicator
from osint_mundo.gdelt import MIN_GAP, GdeltDoc
from osint_mundo.headline_sources import (
    HEADLINES,
    TIMELINE,
    collect_headlines,
    parse_headlines,
    parse_timeline,
)
from osint_mundo.news import parse_rss
from osint_mundo.source_health import HOUR, TIMELINE_MAX_AGE, run_source
from osint_mundo.validate import FRESHNESS_LIMITS, health_report

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc).timestamp()


def rejected(fn):
    try:
        fn()
    except (ValueError, KeyError, TypeError, SyntaxError):
        return
    raise AssertionError("invalid input accepted")


def timeline():
    now = datetime.fromtimestamp(NOW, timezone.utc)
    return {"timeline": [{"data": [
        {"date": (now - timedelta(days=i)).strftime("%Y%m%dT000000Z"), "value": 10, "norm": 100}
        for i in range(29, -1, -1)]}]}


def test_timeline_schema_validates_before_accepting():
    result = parse_timeline(timeline(), NOW)
    assert result["share"] == result["share7"] == 10
    assert result["days"] == 30
    for bad in (-1, float("nan"), True, 101):
        data = timeline()
        data["timeline"][0]["data"][0]["value"] = bad
        rejected(lambda: parse_timeline(data, NOW))
    data = timeline()
    data["timeline"][0]["data"].pop(10)
    rejected(lambda: parse_timeline(data, NOW))


def test_headlines_require_recent_observation():
    data = {"articles": [{"title": "Public report", "url": "https://example.com/a",
                         "seendate": "20261219T100000Z"}]}
    assert len(parse_headlines(data, NOW)) == 1
    data["articles"][0]["seendate"] = "20261210T100000Z"
    rejected(lambda: parse_headlines(data, NOW))


def test_retry_after_date_survives_restart():
    retry = format_datetime(datetime.fromtimestamp(NOW + 24 * HOUR, timezone.utc), usegmt=True)
    def fetch(url, timeout):
        raise HTTPError(url, 503, "not available", {"Retry-After": retry}, None)
    meta = {}
    gdelt = GdeltDoc(meta, clock=lambda: NOW, fetch=fetch)
    assert gdelt.get("u") is None
    assert gdelt.status()["state"] == "indisponível"
    restored = GdeltDoc(json.loads(json.dumps(meta)), clock=lambda: NOW + 7 * HOUR,
                       fetch=lambda *_: (_ for _ in ()).throw(AssertionError("network call")))
    assert restored.blocked() and restored.get("u") is None


def test_spacing_persists_across_instances():
    stamp = [NOW]
    first = GdeltDoc({}, clock=lambda: stamp[0], fetch=lambda url, timeout: {})
    first.get("u")
    stamp[0] += 3
    slept = []
    second = GdeltDoc(first.meta, clock=lambda: stamp[0], sleep=slept.append,
                      fetch=lambda url, timeout: {})
    second.get("u")
    assert slept == [MIN_GAP - 3]


def test_freshness_agrees_with_index_and_health():
    assert FRESHNESS_LIMITS["news_conflict_30d"] == TIMELINE_MAX_AGE
    now = datetime.fromtimestamp(NOW, timezone.utc)
    state = {"news_conflict_30d": {"fetched": NOW - 25 * HOUR}}
    report = health_report(state, now)
    assert report["domains"]["news_conflict_30d"]["fresh"]
    assert report["sources"]["gdelt_timeline"]["fresh"]
    state["news_conflict_30d"]["fetched"] = NOW - 31 * HOUR
    assert not health_report(state, now)["sources"]["gdelt_timeline"]["fresh"]


def test_rss_malformed_is_not_a_success():
    for xml in ("<rss><channel>&broken;</channel></rss>", "<html>error</html>"):
        rejected(lambda: parse_rss(xml, "example.com"))
    meta = {}
    assert run_source(meta, "rss", lambda: parse_rss("<broken>", "example.com"),
                      2 * HOUR, 2 * HOUR, lambda: NOW) is None
    assert meta["last_error"] == "invalid_response" and "last_ok" not in meta


def test_independent_context_retry_keeps_old_success():
    meta = {"last_ok": NOW - 25 * HOUR, "count": 3}
    calls = []
    def fail():
        calls.append(1)
        raise HTTPError("u", 502, "bad gateway", {}, None)
    assert run_source(meta, "wb", fail, 24 * HOUR, 6 * HOUR, lambda: NOW) is None
    assert meta["last_ok"] == NOW - 25 * HOUR and meta["count"] == 3
    assert run_source(meta, "wb", fail, 24 * HOUR, 6 * HOUR, lambda: NOW + HOUR) is None
    assert len(calls) == 1
    assert run_source(meta, "wb", lambda: [1], 24 * HOUR, 6 * HOUR, lambda: NOW + 6 * HOUR) == [1]


def test_world_bank_rejects_nonfinite_and_non_numeric_observations():
    rows = [{"countryiso3code": "PRT", "date": "2020", "value": 5}]
    rows += [{"countryiso3code": "PRT", "date": "2024", "value": v}
             for v in (float("inf"), float("nan"), True)]
    assert parse_indicator([{}, rows], "SM.POP.TOTL")[0]["value"] == 5


def test_timeline_failure_preserves_cache_and_does_not_starve_headlines():
    # Stub only the DOC transport; RSS is an independent injected fetch.
    from unittest.mock import patch
    meta, rss, calls = {}, {}, []
    previous = {"news_conflict_30d": {"fetched": NOW - 31 * HOUR, "share": 7}}
    stamp = [NOW]
    def doc(url, timeout):
        calls.append(url)
        if url == TIMELINE:
            return {"timeline": []}
        assert url == HEADLINES
        return {"articles": [{"title": "Public report", "url": "https://example.com/a",
                              "seendate": "20261219T120000Z"}]}
    with patch("osint_mundo.gdelt.fetch_json", doc):
        result = collect_headlines(previous, meta, rss, lambda *_a, **_kw: "<broken>",
                                   lambda: stamp[0], [])
        assert result[3] == previous["news_conflict_30d"]
        stamp[0] = meta["blocked_until"] + 1
        result = collect_headlines(previous, meta, rss, lambda *_a, **_kw: "<broken>",
                                   lambda: stamp[0], [])
    assert calls == [TIMELINE, HEADLINES]
    assert result[1] == "gdelt"
