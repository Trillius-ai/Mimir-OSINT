"""Fase 23 restante: breaker observável, swap, corroboração, RSS oficiais."""
import urllib.error

from osint_mundo.archive_feeds import FEEDS
from osint_mundo.corroboration import assess
from osint_mundo.evidence_candidates import OFFICIAL
from osint_mundo.gdelt import GdeltDoc
from osint_mundo.news import RSS_FEEDS
from osint_mundo.operations import DATASETS, HOSTS, host_memory, prometheus


def test_gdelt_status_expoe_breaker_e_skips():
    def fetch(url, timeout=40):
        raise urllib.error.HTTPError("u", 429, "x", {}, None)

    meta = {}
    client = GdeltDoc(meta, fetch=fetch, clock=lambda: 1_000_000.0,
                      sleep=lambda s: None, jitter=lambda a, b: 0)
    assert client.get("u") is None
    assert client.get("u") is None  # bloqueado: sem rede, conta skip
    status = client.status()
    assert status["breaker"] == "open" and status["state"] == "limitado"
    assert status["failures"] == 1 and status["skipped_blocked"] == 1
    assert status["pause_remaining_s"] == 3600 and status["retry_at"]


def test_host_memory_swap_e_ausencia(tmp_path):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text(
        "MemTotal:       16384000 kB\nMemAvailable:    4096000 kB\n"
        "SwapTotal:       8192000 kB\nSwapFree:        1024000 kB\n")
    memory = host_memory(str(meminfo))
    assert memory["mem_used_pct"] == 75.0
    assert memory["swap_used_pct"] == 87.5
    assert memory["swap_used_bytes"] == (8192000 - 1024000) * 1024
    missing = host_memory(str(tmp_path / "nada"))
    assert missing["swap_used_pct"] is None  # ausência nunca é zero
    text = prometheus({"started_at": 0, "operations": [], "host_memory": memory})
    assert "mimir_host_swap_used_percent 87.5" in text
    assert "mimir_host_swap_used_percent" not in prometheus(
        {"started_at": 0, "operations": [], "host_memory": missing})


def _snapshot():
    def article(url, title):
        return {"r1": {"reference": {"url": url, "title": title},
                       "sightings": [{"cycle": "2026-12-25T10:00:00+00:00"}]}}

    return {"start": "2026-12-25T00:00:00+00:00",
            "as_of": "2026-12-25T12:00:00+00:00",
            "cycles": [{"cycle": "2026-12-25T10:00:00+00:00", "ingested": "2026-12-25T10:00:00+00:00"}],
            "articles": {
                "a1": article("https://www.rtp.pt/x", "Reuters: cessar-fogo anunciado"),
                "a2": {"r2": {"reference": {"url": "https://www.bbc.com/y",
                                            "title": "cessar-fogo anunciado"},
                              "sightings": [{"cycle": "2026-12-25T10:00:00+00:00"}]}},
                "a3": {"r3": {"reference": {"url": "https://www.rtp.pt/z",
                                            "title": "outra notícia"},
                              "sightings": [{"cycle": "2026-12-25T10:00:00+00:00"}]}},
            }}


def test_corroboracao_resumo_com_denominadores():
    result = assess(_snapshot())
    summary = result["corroboration_summary"]
    assert summary["references"] == 3 and summary["hosts"] == 2
    assert summary["agencies"] == ["reuters"]
    assert summary["possible_copy_groups"] == 1
    assert summary["multi_domain_copy_groups"] == 1
    # Cópia multi-domínio não é confirmação independente.
    assert summary["independent_confirmations"] == 0
    assert result["factual_verification"] is False
    assert result["status"] == "unreviewed"


def test_rss_oficiais_ligados():
    domains = {domain for _, domain in RSS_FEEDS}
    assert {"who.int", "ec.europa.eu"} <= domains
    assert FEEDS["who.int"].startswith("https://www.who.int/")
    assert FEEDS["ec.europa.eu"].startswith("https://ec.europa.eu/")
    assert OFFICIAL["who.int"] == "institution:WHO"
    assert OFFICIAL["ec.europa.eu"] == "institution:EC"
    assert "www.who.int" in HOSTS and "ec.europa.eu" in HOSTS
    assert {"who.int", "ec.europa.eu"} <= DATASETS
