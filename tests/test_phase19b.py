import json
import sys

import pytest

from osint_mundo.association_controls import _screen, compare, main
from tests.test_phase19a import add, at

WEEK = 7 * 1440


def build(root, control="Other", source="rss"):
    path = add(root, -WEEK, control, source=source)
    add(root, -WEEK+30, "Other", 99)
    add(root, 0, "Nasdaq Composite rises")
    add(root, 30, "Other", 103)
    return path


def run(path, minute=30):
    return compare(path, at(0).isoformat(), at(minute).isoformat())


def test_prior_slot_and_cutoff(tmp_path):
    path = build(tmp_path)
    before = path.read_bytes()
    result = run(path)
    group = result["groups"][0]
    assert group["matched"] == group["larger"] == 1
    assert group["larger_share"] is None and group["median_delta_abs_pp"] == 2
    assert group["pairs"][0]["control"] == at(-WEEK).isoformat()
    assert not run(path, 29)["groups"][0]["matched"]
    assert run(path) == result and path.read_bytes() == before


@pytest.mark.parametrize("title,source,reason", [
    ("Trade war", "rss", "associated_headline"),
    ("Nasdaq Composite", "rss", "associated_headline"),
    ("Other", "cache", "missing_coverage"),
    ("Other", "archive_rss", "missing_coverage"),
])
def test_control_rejections(tmp_path, title, source, reason):
    group = run(build(tmp_path, title, source))["groups"][0]
    assert group["rejected_attempts"][reason] == 1
    assert group["matched"] == 0 and group["unmatched"] == 1
    assert group["median_delta_abs_pp"] is None


def test_skip_contaminated_week(tmp_path):
    path = build(tmp_path, "Nasdaq Composite")
    add(tmp_path, -2*WEEK, "Other")
    add(tmp_path, -2*WEEK+30, "Other", 105)
    group = run(path)["groups"][0]
    assert group["pairs"][0]["control"] == at(-2*WEEK).isoformat()
    assert group["median_delta_abs_pp"] == -2


def test_gaps():
    assert _screen([at(0), at(360)], [], at(0), at(360)) == "missing_coverage"
    assert _screen([at(i) for i in range(0, 361, 120)], [], at(0), at(360)) is None


def test_non_reuse(tmp_path):
    path = build(tmp_path)
    add(tmp_path, WEEK, "Nasdaq Composite new report")
    add(tmp_path, WEEK+30, "Other", 104)
    group = run(path, WEEK+30)["groups"][0]
    assert group["observed"] == 2 and group["matched"] == 1
    assert group["rejected_attempts"]["overlap"] == 1


def test_cli(tmp_path, monkeypatch, capsys):
    path = build(tmp_path)
    monkeypatch.setattr(sys, "argv", ["controls", str(path), "--start", at(0).isoformat(),
                                     "--as-of", at(30).isoformat()])
    main()
    assert json.loads(capsys.readouterr().out) == run(path)
