from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from urllib.error import HTTPError

import pytest

from osint_mundo.archive_feeds import FEEDS, _rows, collect_archive_feeds
from osint_mundo.evidence_history import history

NOW = datetime.now(timezone.utc).replace(microsecond=0)


def feed(domain, dates, dc=False):
    items = ""
    for i, dt in enumerate(dates):
        date = f"<dc:date>{dt.isoformat()}</dc:date>" if dc else f"<pubDate>{format_datetime(dt)}</pubDate>"
        items += f"<item><title>Teste</title><link>https://www.{domain}/{i}</link>{date}</item>"
    return f'<rss xmlns:dc="http://purl.org/dc/elements/1.1/"><channel>{items}</channel></rss>'


def test_separate_batch(tmp_path):
    calls = []
    schedule = {}

    def fetch(url, timeout):
        calls.append(url)
        assert timeout == 5
        domain = next(key for key, value in FEEDS.items() if value == url)
        return feed(domain, [NOW] * 8, dc=domain == "ecb.europa.eu")

    for _ in range(2):
        collect_archive_feeds(tmp_path / "cache", schedule, fetch, NOW.timestamp)
    assert calls == list(FEEDS.values())
    result = history(tmp_path / "mimir-evidence.sqlite3", NOW.isoformat(), datetime.now(timezone.utc).isoformat())
    assert result["sightings"] == 5 * len(FEEDS)
    assert [c["source"] for c in result["cycles"]] == ["archive_rss"]
    assert len(result["candidates"]) == 1
    assert next(iter(result["candidates"].values()))["verification"] == "unverified"


def test_failure_isolation_and_backoff(tmp_path):
    schedule = {}
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        if url == FEEDS["rtp.pt"]:
            raise HTTPError(url, 429, "", {"Retry-After": "10800"}, None)
        if url == FEEDS["theguardian.com"]:
            return "<html/>"
        return feed("ecb.europa.eu", [NOW])

    for dt in (NOW, NOW + timedelta(hours=2)):
        collect_archive_feeds(tmp_path / "cache", schedule, fetch, dt.timestamp)
    assert calls.count(FEEDS["rtp.pt"]) == 1
    assert schedule["theguardian.com"]["failures"] == 2
    assert schedule["ecb.europa.eu"]["count"] == 1
    assert (tmp_path / "mimir-evidence.sqlite3").exists()


def test_filters():
    xml = feed("rtp.pt", [NOW, NOW - timedelta(hours=25), NOW + timedelta(seconds=1)])
    assert len(_rows(xml, "rtp.pt", NOW)) == 1
    assert not _rows(xml.replace("rtp.pt", "rtp.pt.example"), "rtp.pt", NOW)
    assert not _rows(xml.replace("pubDate", "missing"), "rtp.pt", NOW)
    assert len(_rows(feed("rtp.pt", [NOW, NOW]).replace("/1", "/0#copy"), "rtp.pt", NOW)) == 1
    with pytest.raises(ValueError):
        _rows("<!DOCTYPE rss>" + xml, "rtp.pt", NOW)
