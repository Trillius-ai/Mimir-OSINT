"""Public RSS observations for the archive and headline synthesis."""
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import urlsplit

from .evidence import archive_cycle
from .news import feed_items
from .source_health import NEWS_REFRESH, error_kind, record, retry_after

FEEDS = {
    "jornaldenegocios.pt": "https://www.jornaldenegocios.pt/rss",
    "elpais.com": "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/internacional/portada",
    "federalreserve.gov": "https://www.federalreserve.gov/feeds/press_all.xml",
    "rtp.pt": "https://www.rtp.pt/noticias/rss/pais",
    "theguardian.com": "https://www.theguardian.com/world/rss",
    "ecb.europa.eu": "https://www.ecb.europa.eu/rss/press.html",
    "who.int": "https://www.who.int/rss-feeds/news-english.xml",
    "ec.europa.eu": "https://ec.europa.eu/commission/presscorner/api/rss?language=en",
}


def _rows(xml, domain, observed):
    """Fresh archive rows; [] means a valid feed with nothing <24h old."""
    if len(xml) > 1024 * 1024:
        raise ValueError("unsupported feed")
    rows = {}
    for item in feed_items(xml):
        link = item["url"].split("#", 1)[0]
        if "\\" in link or any(c.isspace() for c in link):
            continue
        if urlsplit(link).netloc.lower() not in (domain, "www." + domain):
            continue
        published = item["published"]
        if not published or not observed - timedelta(hours=24) <= published <= observed:
            continue
        rows.setdefault(link, dict(title=item["title"][:500], url=link, domain=domain,
                                   collector="rss", published=published.isoformat(),
                                   observed=observed.isoformat()))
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
        record(meta, domain, started, clock(), count=len(rows),
               outcome="empty" if not rows else None)
        news.extend(rows)
    if news:
        cycle = datetime.fromtimestamp(clock(), timezone.utc).isoformat()
        fetched = min(datetime.fromisoformat(row["observed"]).timestamp() for row in news)
        if not archive_cycle(cache, cycle, news, "archive_rss", fetched, {}, NEWS_REFRESH):
            raise ValueError("incomplete RSS archive")
    return news
