"""Categorias de manchetes e fallback RSS."""
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from xml.etree import ElementTree

CATS = {
    "Conflito": r"war|conflict|attack|missile|drone|ceasefire|invasion|troops|bomb|airstrike|guerra|ataque",
    "Política": r"election|president|government|minister|parliament|coup|summit|sanction|elei|governo",
    "Desastre": r"earthquake|flood|storm|hurricane|wildfire|tsunami|volcano|drought|sismo|incêndio|cheia",
    "Economia": r"oil|gas|market|inflation|trade|tariff|bank|petróleo|mercado|inflação",
    "Humanitário": r"refugee|famine|aid|hunger|displaced|humanitarian|refugiado|fome|ajuda",
}

# Feeds RSS de recurso: fonte primária enquanto o GDELT DOC estiver
# limitado (429), para as manchetes não ficarem horas em cache stale.
RSS_FEEDS = [
    ("https://www.aljazeera.com/xml/rss/all.xml", "aljazeera.com"),
    ("https://news.un.org/feed/subscribe/en/news/all/rss.xml", "news.un.org"),
    ("https://feeds.bbci.co.uk/news/world/rss.xml", "bbc.com"),
]


def categorize(title):
    for cat, pat in CATS.items():
        if re.search(r"\b(?:" + pat + r")\w*\b", title, re.I):
            return cat
    return "Geral"


def parse_rss(xml, domain, limit=20):
    """Itens de um feed RSS -> manchetes no formato do estado."""
    out = []
    root = ElementTree.fromstring(xml)
    now = datetime.now(timezone.utc)
    for item in root.findall(".//item")[:limit]:
        title = (item.findtext("title") or "").strip()
        url = (item.findtext("link") or "").strip()
        if not title or not safe_url(url):
            continue
        published = None
        try:
            published = parsedate_to_datetime(item.findtext("pubDate") or "")
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            pass
        if published and not now - timedelta(days=1) <= published <= now + timedelta(minutes=10):
            continue
        out.append({"title": title, "url": url, "domain": domain, "country": "",
                    "cat": categorize(title), "published": published.isoformat() if published else None})
    return out


def safe_url(url):
    try:
        p = urlsplit(url or "")
        return p.scheme in ("http", "https") and bool(p.hostname) and not p.username
    except ValueError:
        return False


def merge_news(primary, secondary, limit=60):
    """Primárias primeiro, secundárias preenchem sem duplicar títulos."""
    seen, out = set(), []
    for n in list(primary) + list(secondary):
        key = (n.get("title") or "").strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(n)
            if len(out) >= limit:
                break
    return out
