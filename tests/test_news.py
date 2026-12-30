"""RSS primário enquanto GDELT limitado: parse e merge sem duplicados."""
from osint_mundo.news import merge_news, parse_rss, title_key, url_key

XML = """<rss><channel>
<item><title><![CDATA[War talks resume]]></title><link>https://x/1</link></item>
<item><title>Markets &amp; oil</title><link>https://x/2</link></item>
<item><title>Sem link</title></item>
</channel></rss>"""


def test_parse_rss():
    out = parse_rss(XML, "bbc.com")
    assert [n["title"] for n in out] == ["War talks resume", "Markets & oil"]
    assert out[0]["cat"] == "Conflito" and out[0]["domain"] == "bbc.com"


def test_merge_rss_primeiro_sem_duplicados():
    rss = [{"title": "Nova"}, {"title": "Repetida"}]
    stale = [{"title": "repetida"}, {"title": "Antiga"}]
    assert [n["title"] for n in merge_news(rss, stale)] == ["Nova", "Repetida", "Antiga"]
    assert len(merge_news(rss, stale, limit=2)) == 2


# Fase 46: mesma história ONU duplicada por aspas curvas vs rectas.
UN_URL = "https://news.un.org/story/2026/12/1169084"


def test_title_key_dobra_aspas_e_travessoes():
    assert title_key("UN: ‘peace’ — “now”") == title_key('un: \'peace\' - "now"')
    assert title_key("Não há 3 mortos") != title_key("Há 3 mortos")


def test_merge_mesma_manchete_onu_aspas_diferentes():
    rss = [{"title": "ONU pede ‘cessar-fogo’ — já", "url": UN_URL,
            "domain": "news.un.org"}]
    stale = [{"title": "ONU pede 'cessar-fogo' - já", "url": UN_URL,
              "domain": "news.un.org"}]
    out = merge_news(rss, stale)
    assert len(out) == 1
    assert out[0]["alternate_reports"] == []


def test_merge_mesmo_url_canonico_titulos_diferentes():
    rss = [{"title": "Título original", "domain": "news.un.org",
            "url": UN_URL + "?utm_source=feed#topo"}]
    stale = [{"title": "Título reescrito", "domain": "news.un.org",
              "url": "https://NEWS.un.org/story/2026/12/1169084/"}]
    out = merge_news(rss, stale)
    assert len(out) == 1
    # A cópia não entra como alternate_report: é o mesmo URL canónico.
    assert out[0]["alternate_reports"] == []


def test_url_key_distinque_historias():
    assert url_key(UN_URL) != url_key(UN_URL + "5")
    assert url_key("javascript:alert(1)") is None
    assert url_key("") is None


def test_merge_copia_por_url_mantem_alternates_reais():
    rss = [{"title": "História", "url": "https://a.example/1", "domain": "a.example"}]
    stale = [{"title": "História", "url": "https://b.example/2", "domain": "b.example"},
             {"title": "Outra manchete", "url": "https://a.example/1",
              "domain": "a.example"}]
    out = merge_news(rss, stale)
    assert len(out) == 1
    assert [r["url"] for r in out[0]["alternate_reports"]] == ["https://b.example/2"]
