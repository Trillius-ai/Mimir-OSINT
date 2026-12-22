from datetime import datetime, timedelta, timezone

import pytest

from osint_mundo.archive_feeds import FEEDS, _rows
from osint_mundo.dossier_ai import _validate
from osint_mundo.evidence import archive_cycle
from osint_mundo.evidence_candidates import candidates
from osint_mundo.intelligence import evidence_items
from osint_mundo.operations import DATASETS
from tests.test_phase14a import at
from tests.test_phase16a import feed
from tests.test_phase16b import save


def packets(root, *titles):
    path = save(root, 0, *((str(i), title) for i, title in enumerate(titles)))
    return candidates(path, at(0).isoformat(), at(30).isoformat(), prioritize=True)


@pytest.mark.parametrize("pt,en,es", [
    ("Sismo no Japão", "Earthquake strikes Japan", "Terremoto en Japón"),
    ("Cheias em Espanha", "Flooding in Spain", "Inundaciones en España"),
    ("Cessar-fogo em Gaza", "Ceasefire in Gaza", "Alto el fuego en Gaza"),
    ("Sanções à Rússia", "Sanctions against Russia", "Sanciones contra Rusia"),
    ("Eleições na Alemanha", "Elections in Germany", "Elecciones en Alemania"),
    ("Incêndios em França", "Wildfires in France", "Incendios en Francia"),
])
def test_multilingual_event_leads(tmp_path, pt, en, es):
    result = packets(tmp_path, pt, en, es)
    assert len(result["packets"]) == 3
    for packet in result["packets"]:
        assert [c["kind"] for c in packet["candidates"]] == ["event_lead"] * 2
        assert all(not e["independent"] and e["stance"] == "unclear" for e in packet["review_draft"]["evidence"])
    assert result["independent_confirmation"] is None and not result["affects_risk"]


def test_location_or_event_alone_is_insufficient(tmp_path):
    result = packets(tmp_path, "Sismo no Japão", "Earthquake strikes Spain", "Elecciones en Japón")
    assert not any(p["candidates"] for p in result["packets"])


def test_same_agency_cannot_supply_support(tmp_path):
    result = packets(tmp_path, "EFE: Sismo no Japão", "EFE: Terremoto en Japón")
    packet = result["packets"][0]
    assert packet["candidates"][0]["shared_signals"] == ["agency"]
    title = result["references"][packet["seed"]]["title"]
    model = dict(claim=title, comparisons=[dict(id=1, stance="supports")], gaps=[])
    assert _validate(model, packet, title)["comparisons"][0]["stance"] == "unclear"


def test_official_source_and_lookalike(tmp_path):
    now = datetime.now(timezone.utc)
    rows = [dict(title="Reserva Federal revê taxas de juro", url="https://news.example/1")]
    rows.extend(dict(title="Federal Reserve issues FOMC statement", url=f"https://{host}/press")
                for host in ("www.federalreserve.gov", "federalreserve.gov.example"))
    archive_cycle(tmp_path / "cache", now.isoformat(), rows, "rss", now.timestamp(), {}, 43200)
    result = candidates(tmp_path / "mimir-evidence.sqlite3", now.isoformat(), (now + timedelta(minutes=1)).isoformat())
    packet = next(p for p in result["packets"] if result["references"][p["seed"]]["host"] == "news.example")
    assert [c["kind"] for c in packet["candidates"]] == ["fed_context", "related"]


def test_archive_domains():
    now = datetime.now(timezone.utc)
    for domain in ("jornaldenegocios.pt", "elpais.com", "federalreserve.gov"):
        assert domain in FEEDS and domain in DATASETS
        assert len(_rows(feed(domain, [now] * 8), domain, now)) == 5
        assert not _rows(feed(domain + ".example", [now]), domain, now)


def test_diverse_selection_only_when_over_budget():
    rows = [dict(title=str(i), url=f"https://same.example/{i}") for i in range(16)]
    rows.append(dict(title="Outro assunto", url="https://other.example/1"))
    rows[0]["related_reports"] = [dict(title="Outra versão", url="https://third.example/1")]
    items = evidence_items(rows)
    assert [i["id"] for i in items] == list(range(1, 16))
    assert len({i["story_id"] for i in items}) == 15
    assert items[1]["title"] == "Outro assunto"
    assert [i["title"] for i in evidence_items(rows[:2])] == ["0", "Outra versão", "1"]
