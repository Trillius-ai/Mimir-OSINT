from datetime import timedelta

import pytest

from osint_mundo.association_maturity import annotate
from tests.test_phase19b import at, build, run


def make(signs, repetitions=5):
    pairs = [dict(event=(at(i*60) + timedelta(weeks=w)).isoformat(), delta_abs_pp=sign)
             for w, sign in enumerate(signs) for i in range(repetitions)]
    return dict(pairs=pairs, observed=len(pairs), matched=len(pairs))


@pytest.mark.parametrize("signs,reps,level", [
    ([], 0, "insufficient"),
    ([1], 100, "evaluating"),
    ([1]*6, 4, "evaluating"),
    ([1]*6, 5, "preliminary"),
    ([0]*12, 5, "evaluating"),
    ([-1]*12, 5, "evaluating"),
    ([1]*12, 5, "historically_consistent"),
    ([1]*9+[-1]*3, 5, "preliminary"),
])
def test_levels(signs, reps, level):
    group = make(signs, reps)
    result = annotate([group])
    assert result["levels"][level] == 1
    assert group["maturity"]["level"] == level


def test_family_adjustment_and_missing_controls():
    g = make([1]*11+[0])
    annotate([g])
    assert g["maturity"]["one_sided_p"] == pytest.approx(13/4096)
    assert g["maturity"]["level"] == "historically_consistent"
    annotate([g] + [make([]) for _ in range(19)])
    assert g["maturity"]["bonferroni_p"] == pytest.approx(260/4096)
    assert g["maturity"]["level"] == "preliminary"
    g["observed"] = 121
    annotate([g])
    assert g["maturity"]["level"] == "evaluating"


def test_no_week_dominates():
    group = make([-1]*5+[1])
    group["pairs"].extend(dict(event=at(i).isoformat(), delta_abs_pp=10) for i in range(60, 120))
    group["matched"] = group["observed"] = 90
    annotate([group])
    assert group["maturity"]["positive_weeks"] == 2
    assert group["maturity"]["level"] == "evaluating"


def test_integration(tmp_path):
    path = build(tmp_path)
    before = path.read_bytes()
    early = run(path, 29)
    assert early["maturity"]["levels"]["insufficient"] == 4
    assert early["groups"][0]["maturity"]["bonferroni_p"] is None
    later = run(path)
    assert later["maturity"]["levels"]["evaluating"] == 1
    assert later["maturity"]["family_size"] == 4
    assert not later["predictive_validation"] and not later["affects_risk"]
    assert before == path.read_bytes()
    assert annotate([])["family_size"] == 0
