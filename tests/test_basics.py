"""Testes rápidos das peças puras, sem rede."""
from osint_mundo.forecast import _clamp, _median, _robust_z
from osint_mundo.news import categorize


def test_categorize():
    assert categorize("Missile attack on city") == "Conflito"
    assert categorize("Earthquake hits coast") == "Desastre"
    assert categorize("Local bakery opens") == "Geral"


def test_stats():
    assert _median([1, 3, 2]) == 2
    assert _clamp(2) == 0.97 and _clamp(-1) == 0.03
    assert _robust_z(10, [1] * 10) > 2
    assert _robust_z(1, [1, 2]) is None


def test_parse_omie():
    from osint_mundo.extra import parse_omie
    txt = ("MARGINALPDBC;\n2026;12;19;1;100.5;101.5;\n"
           "2026;12;19;2;99.0;98.0;\nlixo\n")
    pt, es = parse_omie(txt)
    assert pt == [101.5, 98.0] and es == [100.5, 99.0]
