"""Fecho fase 23 (revisão Codex): orçamento GDELT, zonas canónicas,
swap PSI/tendência, corroboração agrupada."""
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

from osint_mundo.corroboration import assess
from osint_mundo.gdelt import BUDGET_LIMIT, GdeltDoc
from osint_mundo.local_risk import SUPPORTED_ZONES, local_risk, local_risks
from osint_mundo.operations import host_memory

NOW = datetime(2026, 12, 25, 18, 0, tzinfo=timezone.utc)
PARTS = {"Conflitos ativos (War Map)": 22, "Mercados em queda": 3.9,
         "Bens essenciais": 0.5, "Cibersegurança": 4.6}
HTML = Path("osint_mundo/templates/index.html").read_text()


def test_gdelt_retry_after_jitter_e_recuperacao():
    clock = [1_000_000.0]
    calls = []

    def fetch(url, timeout=40):
        calls.append(url)
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                url, 429, "x", {"Retry-After": "7200"}, None)
        return [{"title": "ok"}]

    meta = {}
    client = GdeltDoc(meta, fetch=fetch, clock=lambda: clock[0],
                      sleep=lambda s: None, jitter=lambda a, b: b)
    assert client.get("u") is None
    # Retry-After (7200) vence backoff+jitter (3600+360).
    assert meta["blocked_until"] == clock[0] + 7200
    assert client.get("u") is None and len(calls) == 1  # breaker, sem rede
    clock[0] += 7201
    assert client.get("u") == [{"title": "ok"}]  # recuperação
    assert client.status()["breaker"] == "closed"
    assert client.status()["failures"] == 0


def test_gdelt_orcamento_chamadas():
    clock = [2_000_000.0]
    calls = []
    client = GdeltDoc({}, fetch=lambda u, timeout=40: calls.append(u) or [],
                      clock=lambda: clock[0], sleep=lambda s: None,
                      jitter=lambda a, b: 0)
    for _ in range(BUDGET_LIMIT):
        clock[0] += 20  # respeita MIN_GAP
        assert client.get("u") == []
    clock[0] += 20
    assert client.get("u") is None  # orçamento esgotado, sem rede
    assert len(calls) == BUDGET_LIMIT
    budget = client.status()["budget"]
    assert budget["used"] == BUDGET_LIMIT and budget["remaining"] == 0
    assert budget["skipped_budget"] == 1


def _state():
    return {"quakes": [], "alerts": [], "ipma": [],
            "marine": {"wave_height": 1.0},
            "air_quality": {"european_aqi": 30},
            "socioeconomic": {
                "prc_hicp_minr": {"rows": [{"value": 3.4, "period": "2026-11"}]},
                "prc_hpi_q": {"rows": [{"value": 16.5, "period": "2026-Q2"}]},
                "une_rt_m": {"rows": [{"value": 5.7, "period": "2026-10"}]},
                "migr_imm1ctz": {"rows": [{"value": 394904, "period": "2024",
                                           "previous_value": 300000}]},
                "demo_pjan": {"rows": [{"value": 10700000, "period": "2025"}]},
            }, "war_events": []}


def test_risco_local_todas_zonas_canonicas():
    risks = local_risks(_state(), PARTS, now=NOW,
                        fetched_ok={"quakes", "alerts"})
    assert set(risks) == {z[0] for z in SUPPORTED_ZONES}
    assert risks["Lisboa"]["denom"] == 100
    # Fora de Portugal: IPMA/socioeconómico sem dados saem do denominador.
    madrid = risks["Madrid"]
    assert madrid["parts"]["ipma"] is None
    assert madrid["parts"]["cost"] is None
    assert madrid["denom"] < 100 and madrid["index"] is not None
    # Porto usa área IPMA própria e socioeconómico PT.
    porto = risks["Porto"]
    assert porto["ipma_area"] == "PTO" and porto["parts"]["cost"] is not None
    # Paridade referência: local_risk default == Lisboa do mapa.
    assert local_risk(_state(), PARTS, now=NOW,
                      fetched_ok={"quakes", "alerts"}) == risks["Lisboa"]


def test_ui_sem_formula_local():
    assert "DATA.local_risks" in HTML
    for marker in ("quakePts", "levelPts", "costPts", "warGlobal/28"):
        assert marker not in HTML, marker


def test_swap_psi_tendencia_e_ausencia(tmp_path):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal: 16384000 kB\nMemAvailable: 4096000 kB\n"
                       "SwapTotal: 8192000 kB\nSwapFree: 1024000 kB\n")
    vmstat = tmp_path / "vmstat"
    psi = tmp_path / "psi"
    psi.write_text("some avg10=0.10 avg60=0.20 avg300=0.30 total=123\n"
                   "full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n")
    prev = {}
    vmstat.write_text("pswpin 1000\npswpout 500\n")
    first = host_memory(str(meminfo), str(vmstat), str(psi),
                        clock=lambda: 100.0, prev=prev)
    assert first["psi"]["some_avg60"] == 0.20
    assert first["trend"]["swap_in_pages_s"] is None  # 1ª amostra
    vmstat.write_text("pswpin 1100\npswpout 500\n")
    second = host_memory(str(meminfo), str(vmstat), str(psi),
                         clock=lambda: 110.0, prev=prev)
    assert second["trend"]["swap_in_pages_s"] == 10.0
    assert second["swap_pressure_active"] is True
    missing = host_memory(str(tmp_path / "x"), str(tmp_path / "y"),
                          str(tmp_path / "z"), clock=lambda: 1.0, prev={})
    assert missing["swap_used_pct"] is None
    assert missing["psi"]["some_avg60"] is None
    assert missing["swap_pressure_active"] is None


def test_corroboracao_agrupamento_sem_revisao():
    def article(url, title):
        return {"reference": {"url": url, "title": title},
                "sightings": [{"cycle": "2026-12-25T10:00:00+00:00"}]}

    snapshot = {"start": "2026-12-25T00:00:00+00:00",
                "as_of": "2026-12-25T12:00:00+00:00",
                "cycles": [{"cycle": "2026-12-25T10:00:00+00:00",
                            "ingested": "2026-12-25T10:00:00+00:00"}],
                "articles": {
                    "a1": {"r1": article("https://www.rtp.pt/x",
                                         "Reuters: cessar-fogo anunciado")},
                    "a2": {"r2": article("https://www.bbc.com/y",
                                         "cessar-fogo anunciado")},
                    "a3": {"r3": article("https://www.efe.com/z",
                                         "EFE: cessar-fogo não anunciado")},
                    "a4": {"r4": article("https://www.rtp.pt/w",
                                         "outra notícia distinta")},
                }}
    result = assess(snapshot)
    summary = result["corroboration_summary"]
    assert summary["republication_groups"] >= 1
    assert summary["agency_common_groups"] >= 1
    assert summary["possible_contradictions"] >= 1
    assert summary["independent_confirmations"] == 0
    assert result["factual_verification"] is False
