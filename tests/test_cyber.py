"""Ciber v4: KEV baseline, SEC confirmado, alegações separadas."""
from datetime import date, timedelta

from osint_mundo.cyber import (
    ai_points,
    cyber_points,
    ioda_points,
    kev_stats,
    parse_ransomware_range,
    parse_sec_hits,
)
from osint_mundo.history import FORMULA_VERSION
from osint_mundo.validate import COMPONENT_CAPS

TODAY = date(2026, 12, 17)


def _kev(n_week, weeks=13, ransomware=False):
    rows = []
    for w in range(weeks):
        for i in range(n_week):
            d = TODAY - timedelta(days=7 * w + 1)
            rows.append({"cveID": f"CVE-{w}-{i}", "vulnerabilityName": "x",
                         "vendorProject": "v", "dateAdded": d.isoformat(),
                         "knownRansomwareCampaignUse":
                             "Known" if ransomware else "Unknown"})
    return rows


def test_kev_semana_normal_nao_satura():
    st = kev_stats(_kev(5), TODAY)
    assert st["new7"] == 5 and st["baseline_week"] == 5 and st["ratio"] == 1
    assert 0.9 < st["points"] < 1.1  # ~1 de 2, não máximo


def test_kev_pico_sobe_com_saturacao_suave():
    rows = _kev(2) + _kev(20, weeks=1)
    st = kev_stats(rows, TODAY)
    assert st["ratio"] > 5 and 1.5 < st["points"] <= 2


def test_sec_confirmado_critico_e_dedupe():
    payload = {"hits": {"hits": [
        {"_source": {"display_names": ["BIG BANK INC (CIK 1)"],
                     "file_date": "2026-12-10", "sics": ["6021"]}},
        {"_source": {"display_names": ["BIG BANK INC (CIK 1)"],
                     "file_date": "2026-12-10", "sics": ["6021"]}},
        {"_source": {"display_names": ["SHOP CO (CIK 2)"],
                     "file_date": "2026-12-09", "sics": ["5411"]}},
    ]}}
    rows = parse_sec_hits(payload)
    assert len(rows) == 2
    assert rows[0]["critical"] and rows[0]["status"] == "confirmado"
    assert rows[0]["confidence"] == "alta"


def test_ransomware_alegado_nao_confirmado():
    text = "".join(
        '{"post_title": "Bank %d", "group_name": "g", '
        '"discovered": "2026-12-%02dT00:00:00", "country": "PT", '
        '"activity": "Financial Services"}' % (i, 17 - i)
        for i in range(5))
    out = parse_ransomware_range(text, TODAY)
    assert out["financial30"] == 5 and out["critical7"] == 5
    assert out["recent"][0]["status"] == "alegado"
    assert out["recent"][0]["confidence"] == "baixa"
    assert out["points"] <= 2


def test_ioda_outlier_limitado_e_ai():
    assert ioda_points([{"score": 1.77e10}]) <= 1.5
    assert ioda_points([]) == 0
    assert ai_points({"confirmed90": 0}) == 0
    assert 0 < ai_points({"confirmed90": 3}) < 1.5


def test_peso_v4_soma_100():
    assert FORMULA_VERSION == 4
    assert COMPONENT_CAPS["Cibersegurança"] == 10
    assert sum(COMPONENT_CAPS.values()) == 100
    pts, detail = cyber_points(kev_stats(_kev(5), TODAY),
                               {"sec": [], "ransomware": {}, "ai": {}}, [])
    assert 0 < pts < 2 and detail["sec_pts"] == 0
