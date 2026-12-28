import json
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from urllib.error import HTTPError

import pytest

from osint_mundo import gdelt, intelligence, news
from osint_mundo.ai_quality import synthesis_metrics
from osint_mundo.archive_feeds import collect_archive_feeds
from osint_mundo.headline_sources import HEADLINES, TIMELINE, collect_headlines
from tests.test_phase16a import feed

NOW = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
HOUR = 3600


class FeedClock(datetime):
    instant = NOW

    @classmethod
    def now(cls, tz=timezone.utc):
        return cls.instant


@pytest.fixture(autouse=True)
def use_feed_clock(monkeypatch):
    monkeypatch.setattr(news, "datetime", FeedClock)


def timeline(now):
    return {"timeline": [{"data": [
        dict(date=(now - timedelta(days=d)).strftime("%Y%m%dT000000Z"), value=1, norm=100)
        for d in range(30)]}]}


def collect(now, meta, rss_meta, previous=None):
    FeedClock.instant = now

    def rss(url, timeout):
        return ("<rss><channel><item><title>News</title><link>https://news.example/a</link>"
                f"<pubDate>{format_datetime(now)}</pubDate></item></channel></rss>")
    return collect_headlines(previous or {}, meta, rss_meta, rss, now.timestamp, [])


def test_429_restart_and_series_first(monkeypatch):
    calls = []
    end = NOW + timedelta(hours=9)
    old = {"fetched": NOW.timestamp() - 40 * HOUR, "share": 7}

    def request(url, timeout):
        calls.append(url)
        if len(calls) == 1:
            raise HTTPError(url, 429, "limit", {"Retry-After": format_datetime(end)}, None)
        return timeline(end)

    monkeypatch.setattr(gdelt, "fetch_json", request)
    meta, rss = {}, {}
    first = collect(NOW, meta, rss, {"news_conflict_30d": old})
    assert first[1] == "rss" and first[3] == old and first[4]["state"] == "limitado"
    meta = json.loads(json.dumps(meta))
    assert collect(end - timedelta(seconds=1), meta, rss)[1] == "rss"
    assert calls == [TIMELINE]
    recovered = collect(end, meta, rss)
    assert calls == [TIMELINE, TIMELINE]
    assert recovered[3]["days"] == 30 and recovered[3]["fetched"] == end.timestamp()
    assert recovered[4]["state"] == "ok"


def test_request_budget_and_rss_independence(monkeypatch):
    calls = []
    meta, rss = {}, {}

    def request(url, timeout):
        calls.append(url)
        if url == TIMELINE:
            return timeline(now)
        return {"articles": [dict(title=f"Article {i}", url=f"https://example.org/{i}",
                                  seendate=now.strftime("%Y%m%dT%H%M%SZ")) for i in range(60)]}

    monkeypatch.setattr(gdelt, "fetch_json", request)
    prev = {}
    for step in range(48):
        now = NOW + timedelta(minutes=step * 30)
        rows, source, fetched, series, _, _quota = collect(now, meta, rss, prev)
        if source == "gdelt":
            assert len(rows) == 30
        prev = dict(news=rows, news_source=source, news_fetched=fetched, news_conflict_30d=series)
    assert calls == [TIMELINE] + [HEADLINES] * 4
    assert "maxrecords=30&" in HEADLINES
    assert all(v["last_ok"] > NOW.timestamp() + 20 * HOUR for v in rss.values())


def test_headline_429_does_not_retry_after_short_pause(monkeypatch):
    meta = {"endpoints": {"timeline": {"last_ok": NOW.timestamp()}}}
    calls = []

    def request(url, timeout):
        calls.append(url)
        raise HTTPError(url, 429, "limited", {}, None)

    monkeypatch.setattr(gdelt, "fetch_json", request)
    for hours in (0, 2, 4, 6):
        assert collect(NOW + timedelta(hours=hours), meta, {})[1] == "rss"
    assert calls == [HEADLINES, HEADLINES]


def row(host, i, now=NOW):
    return dict(title=f"{host} {i}", url=f"https://{host}/{i}", domain=host,
                published=now.isoformat(), observed=now.isoformat(), collector="rss")


def test_round_robin_and_private_metrics(tmp_path):
    primary = [row("aljazeera.com", i) for i in range(14)] + [row("bbc.com", 0)]
    extra = [row(host, i) for host in ("rtp.pt", "elpais.com", "theguardian.com") for i in range(5)]
    state = dict(news=primary, synthesis_rss=extra)
    before = deepcopy(state)
    items = intelligence.evidence_items(intelligence._synthesis_news(state, primary, NOW))
    assert len(items) == 15 and len(set(i["story_id"] for i in items)) == 15
    assert Counter(i["domain"] for i in items)["aljazeera.com"] == 4
    assert state == before
    cache = tmp_path / "cache.json"
    data = intelligence.fallback(items, "experimental")
    data.update(claims=[dict(text="Resumo", refs=[1])], uncertainties=[dict(text="Incerto", refs=[2])])
    cache.write_text(json.dumps({"intelligence": data}))
    metrics = synthesis_metrics(cache)
    assert metrics["domains"] == 5 and metrics["largest_domain_share"] == 0.2667
    assert "rtp.pt" not in json.dumps(metrics)


def test_no_stale_future_or_duplicate_supplements():
    primary = [row("a.example", 0)]
    rows = [row("x.example", 1, NOW - timedelta(hours=13)), row("x.example", 2, NOW + timedelta(hours=1)),
            dict(row("x.example", 3), title=primary[0]["title"].upper()),
            dict(row("x.example", 4), url=primary[0]["url"])]
    assert intelligence._synthesis_news(dict(synthesis_rss=rows), primary, NOW) == primary


def test_reuse_batch_without_extra_network(tmp_path):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    calls, schedule = [], {}

    def rss(url, timeout):
        calls.append(url)
        return feed("rtp.pt", [now])

    batch = collect_archive_feeds(tmp_path / "cache", schedule, rss, now.timestamp)
    assert len(batch) == 1 and batch[0]["domain"] == "rtp.pt"
    assert collect_archive_feeds(tmp_path / "cache", schedule, rss, now.timestamp) is None
    assert len(calls) == 8  # 6 anteriores + WHO + Comissão Europeia


def test_late_ai_discarded_after_supplement_change(monkeypatch):
    now = datetime.now(timezone.utc) - timedelta(seconds=1)
    state = dict(news=[row("a.example", 1, now)], synthesis_rss=[row("rtp.pt", 2, now)])
    monkeypatch.setattr(intelligence, "state", state)

    def analyse(news, *_):
        assert len(news) == 2
        state["synthesis_rss"] = [row("elpais.com", 3, now)]
        return intelligence.fallback(intelligence.evidence_items(news), "experimental")

    monkeypatch.setattr(intelligence, "analyse", analyse)
    assert intelligence.refresh_intelligence("base", "model", None) is None
    assert state["intelligence"]["status"] == "deterministic"


def test_reserve_next_timeline_slot(monkeypatch):
    calls = []
    meta = {"endpoints": {"timeline": {"last_ok": NOW.timestamp() - 23 * HOUR}}}

    def request(url, timeout):
        calls.append(url)
        return timeline(NOW + timedelta(hours=1))

    monkeypatch.setattr(gdelt, "fetch_json", request)
    assert collect(NOW, meta, {})[1] == "rss"
    assert not calls
    collect(NOW + timedelta(hours=1), meta, {})
    assert calls == [TIMELINE]


def test_retry_limit_cannot_be_reset_by_rss(monkeypatch):
    calls = []

    def request(url, timeout):
        calls.append(url)
        raise HTTPError(url, 429, "limited", {"Retry-After": "100000"}, None)

    monkeypatch.setattr(gdelt, "fetch_json", request)
    meta, rss = {}, {}
    for hour in range(0, 28, 2):
        _, source, _, series, status, _quota = collect(NOW + timedelta(hours=hour), meta, rss)
        assert not series and source == "rss" and status["state"] == "limitado"
        assert status["retry_at"] == NOW.timestamp() + 100000
    assert calls == [TIMELINE]
