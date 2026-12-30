"""Categorias de manchetes e fallback RSS."""
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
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
    ("https://www.federalreserve.gov/feeds/press_all.xml", "federalreserve.gov"),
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


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _feed_date(raw):
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        try:
            published = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            published = parsedate_to_datetime(raw)
    except (ValueError, TypeError, OverflowError):
        return None
    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    return published.astimezone(timezone.utc)


def feed_items(xml):
    """Validated title/link/date rows from RSS 2.0, RDF/RSS 1.0 or Atom.

    Age filtering belongs to callers: an official feed can be perfectly
    valid while publishing less often than the 24-hour headline window.
    """
    if not isinstance(xml, str) or len(xml) > 4 * 1024 * 1024:
        raise ValueError("unsupported feed")
    text = xml.lstrip("\ufeff \t\r\n")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError("unsupported feed")
    root = ElementTree.fromstring(text)
    if _local(root.tag) not in ("rss", "RDF", "feed"):
        raise ValueError("invalid RSS document")
    out = []
    for item in root.iter():
        if _local(item.tag) not in ("item", "entry"):
            continue
        fields = {}
        atom_link = ""
        for child in item:
            name = _local(child.tag)
            if name == "link" and child.get("href"):
                if child.get("rel") in (None, "alternate") and not atom_link:
                    atom_link = child.get("href").strip()
                continue
            fields.setdefault(name, (child.text or "").strip())
        title = " ".join(fields.get("title", "").split())
        url = (fields.get("link") or atom_link).strip()
        if not title or not safe_url(url):
            continue
        published = _feed_date(fields.get("pubDate") or fields.get("date")
                               or fields.get("published") or fields.get("updated"))
        out.append({"title": title, "url": url, "published": published})
    if not out:
        raise ValueError("feed has no usable items")
    return out


def parse_rss(xml, domain, limit=20, now=None):
    """Fresh (<24h) feed items -> headlines in state format.

    Returns [] for a valid feed with no fresh item; callers must record
    that as ``empty``, never as an invalid response or a fresh success.
    Scanning is not capped before the age filter, so a fresh item after
    twenty stale ones (WHO-style legacy feeds) is not missed.
    """
    now = now or datetime.now(timezone.utc)
    out = []
    for item in feed_items(xml):
        published = item["published"]
        if published and not now - timedelta(days=1) <= published <= now + timedelta(minutes=10):
            continue
        out.append({"title": item["title"], "url": item["url"], "domain": domain,
                    "country": "", "cat": categorize(item["title"]),
                    "published": published.isoformat() if published else None,
                    "observed": now.isoformat(), "collector": "rss"})
        if len(out) >= limit:
            break
    return out

def safe_url(url):
    if not isinstance(url, str) or len(url) > 4096:
        return False
    try:
        p = urlsplit(url)
        return p.scheme in ("http", "https") and bool(p.hostname) and p.username is None and p.password is None
    except ValueError:
        return False


# Typographic punctuation variants of the same headline (measured
# 2026-12-30: one UN story listed twice, titles differing only in curly
# vs straight quotes). Fold them before keying; negation/numbers stay.
_PUNCT_FOLD = str.maketrans({
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "´": "'", "`": "'",
    "“": '"', "”": '"', "„": '"', "‟": '"', "«": '"', "»": '"',
    "–": "-", "—": "-", "―": "-", "‐": "-", "‑": "-", "−": "-",
    "…": "...",
})


def title_key(title):
    """Normalize text, without removing negation or numbers."""
    text = unicodedata.normalize("NFKC", str(title or "")).casefold()
    return " ".join(text.translate(_PUNCT_FOLD).split())


_TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid", "ref", "ref_src"}


def url_key(url):
    """Canonical URL identity for dedupe, or None when unsafe.

    Scheme/host case, default ports, fragments, a trailing slash and
    tracking parameters do not make a new story; path and remaining
    query still do.
    """
    if not safe_url(url):
        return None
    p = urlsplit(url)
    scheme = p.scheme.lower()
    host = (p.hostname or "").lower()
    port = p.port
    if (scheme, port) in (("http", 80), ("https", 443)):
        port = None
    netloc = host if port is None else f"{host}:{port}"
    path = p.path.rstrip("/") or "/"
    query = urlencode(sorted(
        (k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAMS))
    return urlunsplit((scheme, netloc, path, query, ""))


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
    """Keep one visible row per story, with links to its other copies.

    A copy is the same normalized title or the same canonical URL
    (fase 46: the same UN story arrived with curly and straight quotes).
    Do not increase the count used by the legacy risk index for copies of a
    headline. Preserve alternate publication links, bounded per visible row.
    """
    seen, seen_url, out = {}, {}, []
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
        ukey = url_key(n.get("url"))
        row = seen.get(key) or (seen_url.get(ukey) if ukey else None)
        if row is None:
            if len(out) >= limit:
                continue
            row = dict(n)
            row["alternate_reports"] = []
            out.append(row)
        # Register both identities so a later copy matching either the
        # title or the URL of any merged copy lands on the same row.
        seen.setdefault(key, row)
        if ukey:
            seen_url.setdefault(ukey, row)
        main = report_reference(row)
        known = {url_key(r["url"]) for r in row["alternate_reports"]}
        if main:
            known.add(url_key(main["url"]))
        for ref in [n, *(n.get("alternate_reports") or [])[:8]]:
            report = report_reference(ref)
            rkey = url_key(report["url"]) if report else None
            if report and rkey not in known and len(row["alternate_reports"]) < 8:
                row["alternate_reports"].append(report)
                known.add(rkey)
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
