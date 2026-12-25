"""Categorias de manchetes e fallback RSS."""
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urlunsplit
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
    # Same public feeds already collected for the archive; merging them
    # into visible headlines widens domain/language coverage while the
    # GDELT DOC API is rate-limited, at no extra source risk.
    ("https://www.theguardian.com/world/rss", "theguardian.com"),
    ("https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/internacional/portada", "elpais.com"),
    ("https://www.rtp.pt/noticias/rss/pais", "rtp.pt"),
    ("https://www.jornaldenegocios.pt/rss", "jornaldenegocios.pt"),
    ("https://www.ecb.europa.eu/rss/press.html", "ecb.europa.eu"),
    ("https://www.federalreserve.gov/feeds/press_monetary.xml", "federalreserve.gov"),
    # Fontes oficiais (verificadas 200 em 2026-12-25): saúde global e
    # Comissão Europeia — primárias, sem intermediário editorial.
    ("https://www.who.int/rss-feeds/news-english.xml", "who.int"),
    ("https://ec.europa.eu/commission/presscorner/api/rss?language=en", "ec.europa.eu"),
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
    # RSS 2.0 (<rss><channel>), RDF/RSS 1.0 (ECB: <rdf:RDF><item> com
    # dc:date) e Atom (<feed><entry>) — sem isto ECB/Fed falhavam com
    # invalid_response e contavam como cobertura esperada em falta.
    def local(tag):
        return tag.rsplit("}", 1)[-1]
    if local(root.tag) not in ("rss", "RDF", "feed"):
        raise ValueError("invalid RSS document")
    now = datetime.now(timezone.utc)
    items = [e for e in root.iter() if local(e.tag) in ("item", "entry")]
    for item in items[:limit]:
        fields = {local(c.tag): (c.text or "").strip() for c in item}
        title = fields.get("title", "")
        url = fields.get("link", "")
        if not url:  # Atom: <link href="..."/>
            for c in item:
                if local(c.tag) == "link" and c.get("href"):
                    url = c.get("href").strip()
                    break
        if not title or not safe_url(url):
            continue
        published = None
        try:
            raw_date = fields.get("pubDate") or fields.get("date") or fields.get("published") or fields.get("updated") or ""
            try:
                published = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
            except ValueError:
                published = parsedate_to_datetime(raw_date)
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            pass
        if published and not now - timedelta(days=1) <= published <= now + timedelta(minutes=10):
            continue
        out.append({"title": title, "url": url, "domain": domain, "country": "",
                    "cat": categorize(title), "published": published.isoformat() if published else None,
                    "observed": now.isoformat(), "collector": "rss"})
    return out


def safe_url(url):
    if not isinstance(url, str) or len(url) > 4096:
        return False
    try:
        p = urlsplit(url)
        return p.scheme in ("http", "https") and bool(p.hostname) and p.username is None and p.password is None
    except ValueError:
        return False


def title_key(title):
    """Normalize text, without removing negation or numbers."""
    return " ".join(unicodedata.normalize("NFKC", str(title or "")).casefold().split())


def report_reference(row):
    """A bounded citation, without embedded HTML or recursive references."""
    url = row.get("url")
    if not safe_url(url):
        return None
    p = urlsplit(url)
    published, observed = row.get("published"), row.get("observed")
    # Legacy cached GDELT seendate was stored as published.
    if isinstance(published, str) and re.fullmatch(r"\d{8}T\d{6}Z", published):
        observed, published = observed or published, None
    return {"title": str(row.get("title") or "")[:500],
            "url": urlunsplit((p.scheme, p.netloc, p.path, p.query, "")),
            "domain": str(row.get("domain") or "")[:200],
            "published": published, "observed": observed,
            "collector": row.get("collector")}


def merge_news(primary, secondary, limit=60):
    """Keep one visible row per title, with links to exact-title copies.

    Do not increase the count used by the legacy risk index for copies of a
    headline. Preserve alternate publication links, bounded per visible row.
    """
    seen, out = {}, []
    # Interleave by domain so the visible cap cannot be filled by the
    # first feed alone (measured 2026-12-25: 43/58 from one domain).
    queues = {}
    for n in list(primary) + list(secondary):
        queues.setdefault(n.get("domain") or "", []).append(n)
    interleaved = []
    while queues:
        for domain in list(queues):
            interleaved.append(queues[domain].pop(0))
            if not queues[domain]:
                del queues[domain]
    for n in interleaved:
        key = title_key(n.get("title"))
        if not key:
            continue
        if key not in seen:
            if len(out) >= limit:
                continue
            row = dict(n)
            row["alternate_reports"] = []
            seen[key] = row
            out.append(row)
        row = seen[key]
        main = report_reference(row)
        known = {r["url"] for r in row["alternate_reports"]}
        if main:
            known.add(main["url"])
        for ref in [n, *(n.get("alternate_reports") or [])[:8]]:
            report = report_reference(ref)
            if report and report["url"] not in known and len(row["alternate_reports"]) < 8:
                row["alternate_reports"].append(report)
                known.add(report["url"])
    return out


def prune_cached_news(rows, fetched_at, now=None):
    """Expire individual cached reports, even when RSS refreshes the batch."""
    now = now or datetime.now(timezone.utc)
    try:
        fallback = datetime.fromtimestamp(fetched_at, timezone.utc) if fetched_at else None
    except (ValueError, OverflowError, TypeError, OSError):
        fallback = None

    def recent(row):
        ref = report_reference(row)
        if not ref:
            return None
        raw = ref["published"] or ref["observed"]
        try:
            if isinstance(raw, str) and re.fullmatch(r"\d{8}T\d{6}Z", raw):
                ts = datetime.strptime(raw, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            elif isinstance(raw, str):
                ts = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                ts = ts.replace(tzinfo=ts.tzinfo or timezone.utc)
            else:
                ts = fallback
        except ValueError:
            ts = fallback
        if ts is None or not now - timedelta(days=1) <= ts <= now + timedelta(minutes=10):
            return None
        if not ref["observed"] and not ref["published"]:
            ref["observed"] = ts.isoformat()  # legacy batch observation, not publication
        return ref

    out = []
    for row in rows[:60]:
        primary = recent(row)
        if primary:
            refs = [recent(r) for r in (row.get("alternate_reports") or [])[:8]]
            out.append({**row, **primary, "alternate_reports": [r for r in refs if r]})
    return out
