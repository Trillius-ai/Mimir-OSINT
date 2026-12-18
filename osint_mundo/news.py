"""Categorias de manchetes e fallback RSS."""
import re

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
        if re.search(pat, title, re.I):
            return cat
    return "Geral"


def parse_rss(xml, domain, limit=20):
    """Itens de um feed RSS -> manchetes no formato do estado."""
    out = []
    for item in re.findall(r"<item>(.*?)</item>", xml, re.S)[:limit]:
        t = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", item, re.S)
        link = re.search(r"<link>(.*?)</link>", item, re.S)
        if t and link:
            title = re.sub(r"<[^>]+>", "", t.group(1)).strip()
            if title:
                out.append({"title": title, "url": link.group(1).strip(),
                            "domain": domain, "country": "",
                            "cat": categorize(title)})
    return out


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
