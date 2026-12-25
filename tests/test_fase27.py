"""Fase 27: RSS oficiais válidos mas infrequentes não são invalid_response."""
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

from osint_mundo.archive_feeds import FEEDS, _rows
from osint_mundo.news import RSS_FEEDS, parse_rss
from osint_mundo.source_health import HOUR, public_status, run_source

NOW = datetime(2026, 12, 25, 20, 0, tzinfo=timezone.utc)


def rss(domain, when, title="Official release"):
    return (f"<rss><channel><item><title>{title}</title>"
            f"<link>https://www.{domain}/x</link>"
            f"<pubDate>{format_datetime(when)}</pubDate></item></channel></rss>")


def test_oficial_valido_sem_item_fresco_e_empty_nao_invalid():
    # ECB/Fed publicam dias/semanas apartados; WHO legacy está parado.
    for domain, age in (("ecb.europa.eu", timedelta(days=1, hours=12)),
                        ("federalreserve.gov", timedelta(days=16)),
                        ("who.int", timedelta(days=76))):
        xml = rss(domain, NOW - age)
        assert parse_rss(xml, domain, now=NOW) == []
        assert _rows(xml, domain, NOW) == []
        meta = {}
        rows = run_source(meta, domain, lambda xml=xml, domain=domain:
                          parse_rss(xml, domain, now=NOW),
                          2 * HOUR, 2 * HOUR, lambda: NOW.timestamp(),
                          allow_empty=True)
        assert rows == []
        assert meta["last_result"] == "empty" and meta["last_error"] is None
        assert meta["count"] == 0 and meta["failures"] == 0
        assert "last_ok" not in meta  # empty nunca finge observação fresca
        status = public_status(meta, NOW.timestamp(), 12 * HOUR)
        assert status["status"] == "empty" and not status["fresh"]


def test_malformado_continua_invalid_response():
    meta = {}
    assert run_source(meta, "ecb.europa.eu",
                      lambda: parse_rss("<html>error</html>", "ecb.europa.eu", now=NOW),
                      2 * HOUR, 2 * HOUR, lambda: NOW.timestamp(),
                      allow_empty=True) is None
    assert meta["last_error"] == "invalid_response"


def test_archive_aceita_rdf_atom_e_bom():
    rdf = f"""<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
      xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/">
      <item><title>ECB</title><link>https://www.ecb.europa.eu/x</link>
      <dc:date>{NOW.isoformat()}</dc:date></item></rdf:RDF>"""
    assert _rows(rdf, "ecb.europa.eu", NOW)[0]["title"] == "ECB"
    atom = f"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Fed</title>
      <link rel="self" href="https://www.federalreserve.gov/feed"/>
      <link rel="alternate" href="https://www.federalreserve.gov/x"/>
      <published>{NOW.isoformat()}</published></entry></feed>"""
    assert _rows(atom, "federalreserve.gov", NOW)[0]["url"].endswith("/x")
    bom = "\ufeff" + rss("who.int", NOW)
    assert parse_rss(bom, "who.int", now=NOW)[0]["domain"] == "who.int"
    assert _rows(bom, "who.int", NOW)[0]["domain"] == "who.int"


def test_item_fresco_depois_de_20_antigos_nao_e_perdido():
    old = "".join(
        f"<item><title>Old {i}</title><link>https://www.who.int/{i}</link>"
        f"<pubDate>{format_datetime(NOW - timedelta(days=30))}</pubDate></item>"
        for i in range(25))
    xml = f"<rss><channel>{old}<item>" + rss("who.int", NOW).split("<item>", 1)[1]
    rows = parse_rss(xml, "who.int", now=NOW)
    assert [row["title"] for row in rows] == ["Official release"]


def test_fed_usa_press_all_mais_frequente():
    assert FEEDS["federalreserve.gov"].endswith("/feeds/press_all.xml")
    assert dict((domain, url) for url, domain in RSS_FEEDS)[
        "federalreserve.gov"].endswith("/feeds/press_all.xml")
