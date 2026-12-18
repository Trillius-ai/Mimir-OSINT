"""RSS primário enquanto GDELT limitado: parse e merge sem duplicados."""
from osint_mundo.news import merge_news, parse_rss

XML = """<rss><channel>
<item><title><![CDATA[War talks resume]]></title><link>https://x/1</link></item>
<item><title>Markets &amp; oil</title><link>https://x/2</link></item>
<item><title>Sem link</title></item>
</channel></rss>"""


def test_parse_rss():
    out = parse_rss(XML, "bbc.com")
    assert [n["title"] for n in out] == ["War talks resume", "Markets &amp; oil"]
    assert out[0]["cat"] == "Conflito" and out[0]["domain"] == "bbc.com"


def test_merge_rss_primeiro_sem_duplicados():
    rss = [{"title": "Nova"}, {"title": "Repetida"}]
    stale = [{"title": "repetida"}, {"title": "Antiga"}]
    assert [n["title"] for n in merge_news(rss, stale)] == ["Nova", "Repetida", "Antiga"]
    assert len(merge_news(rss, stale, limit=2)) == 2
