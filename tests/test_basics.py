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
