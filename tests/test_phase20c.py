from osint_mundo import maturity_summary as ms
from tests.test_phase19b import at, build


def test_coverage_and_reasons(tmp_path):
    path = build(tmp_path)
    before = path.read_bytes()
    data = ms.summary(tmp_path / "cache", at(30))
    c = data["coverage"]
    assert c["first_cycle"] == at(-7 * 1440).isoformat()
    assert c["last_cycle"] == at(30).isoformat()
    assert (c["span_days"], c["collection_days"], c["fresh_news_days"], c["quote_days"]) == (8, 2, 2, 2)
    assert (c["observed_events"], c["matched_pairs"], c["best_pairs"], c["best_weeks"]) == (1, 1, 1, 1)
    assert c["reasons"]["no_pairs"] == 3
    assert c["reasons"]["minimum_pairs"] == c["reasons"]["minimum_weeks"] == 4
    assert c["extended_reasons"]["extended_pairs"] == 4
    assert path.read_bytes() == before
