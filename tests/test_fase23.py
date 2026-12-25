"""Fase 23: expiração GDELT, fonte única local, RSS RDF/Atom, gráfico."""
from datetime import datetime, timezone
from pathlib import Path

from osint_mundo.news import parse_rss
from osint_mundo.quality import apply_quality, gdelt_weight_factor

HTML = Path("osint_mundo/templates/index.html").read_text()


def test_gdelt_degradacao_com_expiracao_14d():
    h = 3600
    assert gdelt_weight_factor(72 * h) == 1.0
    assert gdelt_weight_factor(100 * h) == 0.5
    assert gdelt_weight_factor(10 * 24 * h) == 0.25
    assert gdelt_weight_factor(14 * 24 * h) == 0.25
    assert gdelt_weight_factor(15 * 24 * h) == 0.0


def test_componente_expirado_sai_e_perde_cobertura():
    parts = {"Manchetes de conflito (30 dias)": 4.0}
    used, q = apply_quality(parts, ["news"], {}, degraded={"news": 0.0})
    assert used["Manchetes de conflito (30 dias)"] == 0.0
    assert q["degraded"] == {"news": 0.0}
    assert "news" in q["unavailable"] and q["provisional"]
    assert q["coverage"] == 95  # cap 5 perdido por inteiro


def test_rss_rdf_ecb_e_atom():
    now = datetime.now(timezone.utc).isoformat()
    rdf = f"""<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
      xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/">
      <item rdf:about="https://www.ecb.europa.eu/press/pr/date/2026/html/x.html">
      <title>ECB keeps rates</title>
      <link>https://www.ecb.europa.eu/press/pr/date/2026/html/x.html</link>
      <dc:date>{now}</dc:date></item></rdf:RDF>"""
    rows = parse_rss(rdf, "ecb.europa.eu")
    assert rows and rows[0]["domain"] == "ecb.europa.eu"
    atom = f"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
      <title>Fed statement</title><link href="https://www.federalreserve.gov/x"/>
      <published>{now}</published></entry></feed>"""
    rows = parse_rss(atom, "federalreserve.gov")
    assert rows and rows[0]["url"].endswith("/x")


def test_fonte_unica_local_e_quebras_grafico():
    assert 'state["local_risk"] = entry["local"]' in Path(
        "osint_mundo/collect.py").read_text()
    assert "DATA.local_risk" in HTML and "canon.index" in HTML
    # gráfico global: quebras de versão/lacuna, sem filtrar só versão atual
    assert "vbreak" in HTML and "2*3600*1000" in HTML
    assert "hist.filter(h=>h.v===v)" not in HTML
    assert "expira aos 14 dias" in HTML
