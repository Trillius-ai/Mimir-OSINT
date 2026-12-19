"""Índice de risco local: avisos IPMA têm de sobreviver por área."""
from osint_mundo.extra import parse_ipma


def _w(area, level="red", tipo="Agitação Marítima"):
    return {"idAreaAviso": area, "awarenessTypeName": tipo,
            "awarenessLevelID": level, "text": "Ondas de 7 a 9 m.",
            "startTime": "2026-12-19T00:00:00", "endTime": "2026-12-20T15:00:00"}


def test_ipma_mesmo_aviso_em_areas_diferentes_nao_colapsa():
    out = parse_ipma([_w("LSB"), _w("FAR"), _w("PTO"), _w("LSB")])
    assert [w["area"] for w in out] == ["LSB", "FAR", "PTO"]


def test_ipma_ignora_verde_e_ordena_por_nivel():
    out = parse_ipma([_w("LSB", "green"), _w("LSB", "yellow", "Vento"),
                      _w("LSB", "red")])
    assert [w["level"] for w in out] == ["red", "yellow"]
