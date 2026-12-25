"""Public RSS observations for the archive and headline synthesis."""
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError
from urllib.parse import urlsplit
from xml.etree import ElementTree

from .evidence import archive_cycle
from .forecast_eval import timestamp
from .news import safe_url
from .source_health import NEWS_REFRESH, error_kind, record, retry_after

FEEDS = {
    "jornaldenegocios.pt": "https://www.jornaldenegocios.pt/rss",
    "elpais.com": "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/internacional/portada",
    "federalreserve.gov": "https://www.federalreserve.gov/feeds/press_monetary.xml",
    "rtp.pt": "https://www.rtp.pt/noticias/rss/pais",
    "theguardian.com": "https://www.theguardian.com/world/rss",
    "ecb.europa.eu": "https://www.ecb.europa.eu/rss/press.html",
    "who.int": "https://www.who.int/rss-feeds/news-english.xml",
    "ec.europa.eu": "https://ec.europa.eu/commission/presscorner/api/rss?language=en",
}


def _published(item):
    raw = (item.findtext("pubDate") or item.findtext("{http://purl.org/dc/elements/1.1/}date") or "").strip()
    try:
        dt = parsedate_to_datetime(raw)
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (ValueError, TypeError, OverflowError):
        return timestamp(raw)


def _rows(xml, domain, observed):
    if len(xml) > 1024 * 1024 or "<!DOCTYPE" in xml or "<!ENTITY" in xml:
        raise ValueError("unsupported feed")
    root = ElementTree.fromstring(xml)
    if root.tag != "rss" or root.find("channel") is None:
        raise ValueError("expected RSS")
    rows = {}
    for item in root.findall("./channel/item")[:50]:
        title = " ".join((item.findtext("title") or "").split())
        link = (item.findtext("link") or "").strip().split("#", 1)[0]
        if not title or not safe_url(link) or "\\" in link or any(c.isspace() for c in link):
            continue
        if urlsplit(link).netloc.lower() not in (domain, "www." + domain):
            continue
        published = _published(item)
        if not published or not observed - timedelta(hours=24) <= published <= observed:
            continue
        rows.setdefault(link, dict(title=title[:500], url=link, domain=domain, collector="rss",
                                   published=published.isoformat(), observed=observed.isoformat()))
        if len(rows) == 5:
            break
    return list(rows.values())


def collect_archive_feeds(cache, schedule, fetch, clock):
    """One separate batch after the main cycle. Never reuse stale observations."""
    if clock() < schedule.get("next", 0):
        return
    schedule["next"] = clock() + NEWS_REFRESH
    news = []
    for domain, url in FEEDS.items():
        meta = schedule.setdefault(domain, {})
        started = clock()
        if started < meta.get("next_attempt", 0):
            continue
        try:
            xml = fetch(url, timeout=5)
            observed = datetime.fromtimestamp(clock(), timezone.utc)
            rows = _rows(xml, domain, observed)
        except Exception as exc:
            ended = clock()
            delay = retry_after(exc, ended) if isinstance(exc, HTTPError) else None
            record(meta, domain, started, ended, error_kind(exc), retry_at=ended + max(NEWS_REFRESH, delay or 0))
            continue
        record(meta, domain, started, clock(), count=len(rows))
        news.extend(rows)
    if news:
        cycle = datetime.fromtimestamp(clock(), timezone.utc).isoformat()
        fetched = min(datetime.fromisoformat(row["observed"]).timestamp() for row in news)
        if not archive_cycle(cache, cycle, news, "archive_rss", fetched, {}, NEWS_REFRESH):
            raise ValueError("incomplete RSS archive")
    return news
