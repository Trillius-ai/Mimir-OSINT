"""Conservative evaluation of prospective forecasts and calibration summaries."""
import math
from datetime import datetime, timedelta, timezone

MODEL_VERSION = 2


def timestamp(raw):
    if not isinstance(raw, str):
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (ValueError, OverflowError):
        return None


def finite(value):
    try:
        return type(value) in (float, int) and math.isfinite(value)
    except OverflowError:
        return False


def daily_index_prior(rows, now, formula_version):
    """At most one value per UTC day; only earlier complete observations."""
    latest = {}
    for row in rows:
        t = timestamp(row.get("t"))
        if (t is None or t >= now or t.date() >= now.date()
                or row.get("v") != formula_version or not finite(row.get("index"))
                or row.get("coverage", 100) != 100 or row.get("stale") or row.get("provisional")):
            continue
        if t.date() not in latest or t > latest[t.date()][0]:
            latest[t.date()] = (t, row["index"])
    return [v for _, v in sorted(latest.values())]


def earthquake_observation(quakes, collected_at, complete):
    """Only dated events from a current USGS batch count as evidence."""
    end = timestamp(collected_at)
    events = set()
    for q in quakes:
        t = timestamp(q.get("time"))
        if end and t and end - timedelta(days=1) <= t <= end and finite(q.get("mag")) and q["mag"] >= 6:
            events.add(t.isoformat())
    return {"m6_times": sorted(events), "quake_complete": bool(complete), "quake_observed": collected_at}


def seismic_outcome(forecast, observations):
    """1 for a timed event in (issue, deadline]; 0 only for full feed coverage.

    Complete rolling 24-hour USGS snapshots must cover the entire interval.
    An incomplete feed may supply positive evidence, never negative evidence.
    """
    start = timestamp(forecast.get("created"))
    end = timestamp(forecast.get("resolve_at"))
    if start is None or end is None or end <= start:
        return None
    windows = []
    for row in observations:
        observed = timestamp(row.get("quake_observed"))
        if observed is None or observed < start or observed > end + timedelta(hours=2):
            continue
        for raw in row.get("m6_times") or []:
            event = timestamp(raw)
            if event and start < event <= end and event <= observed:
                return 1
        if row.get("quake_complete") is True:
            windows.append((observed - timedelta(days=1), observed))
    covered = start
    for a, b in sorted(windows):
        if a <= covered:
            covered = max(covered, b)
            if covered >= end:
                return 0
    return None


MIN_DESCRIPTIVE_WINDOWS = 30
# Phase 28: a Brier/skill claim needs outcome diversity, not just windows.
# Thirty resolved windows that all happened (or all did not) say nothing
# about discrimination, so skill abstains until both outcomes are present
# in minimally countable numbers. "Reviewable" only means a human may
# judge the cohort (e.g. the precision check-in); it never auto-validates.
MIN_DESCRIPTIVE_EACH_OUTCOME = 5
MIN_REVIEWABLE_WINDOWS = 100
MIN_REVIEWABLE_EACH_OUTCOME = 10
EVALUATION_VERSION = 4
THRESHOLDS = {
    "descriptive_windows": MIN_DESCRIPTIVE_WINDOWS,
    "descriptive_each_outcome": MIN_DESCRIPTIVE_EACH_OUTCOME,
    "reviewable_windows": MIN_REVIEWABLE_WINDOWS,
    "reviewable_each_outcome": MIN_REVIEWABLE_EACH_OUTCOME,
}


def _window(f):
    """Use actual UTC timestamps; reject contradictory declared horizons."""
    start, end = timestamp(f.get("created")), timestamp(f.get("resolve_at"))
    if start is None or end is None or end <= start:
        return None
    seconds = (end - start).total_seconds()
    declared = f.get("horizon_days")
    if declared is not None and (not finite(declared) or abs(declared - seconds / 86400) > 1e-10):
        return None
    return start, end, seconds


def _identity(f, window):
    fid = f.get("id")
    model, formula = f.get("model_version"), f.get("formula_version")
    if (not isinstance(fid, str) or not fid or "-" not in fid
            or type(model) is not int or model <= 0 or type(formula) is not int or formula <= 0):
        return None
    topic = fid.split("-", 1)[0]
    # Country-selected questions describe different targets. Do not mix them.
    target = f.get("country") if topic == "pais1" else ""
    if not isinstance(target, str) or (topic == "pais1" and not target):
        return None
    if not topic:
        return None
    question = f.get("question", "")
    if not isinstance(question, str):
        return None
    return model, formula, topic, target, question.strip(), window[2]


def _outcome_status(f, window, as_of):
    outcome = f.get("outcome")
    if f.get("indeterminate"):
        return "indeterminate" if outcome is None else "invalid"
    if outcome is None:
        return "overdue" if as_of > window[1] + timedelta(hours=2) else "open"
    if type(outcome) is not int or outcome not in (0, 1):
        return "invalid"
    resolved = timestamp(f.get("resolved_at"))
    if resolved is None:
        return "unverified"
    if not window[1] <= resolved <= min(as_of, window[1] + timedelta(hours=2)):
        return "invalid"
    return "resolved"


def _wilson(positive, n):
    """Illustrative binomial 95% interval; serial dependence may invalidate it."""
    if not n:
        return None
    z = 1.959963984540054
    p = positive / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [round(max(0, centre - half), 4), round(min(1, centre + half), 4)]


def _verdict(n, positives, baseline_total):
    """Abstain / descriptive / reviewable from non-overlapping windows only."""
    negatives = n - positives
    reasons = []
    if n < MIN_DESCRIPTIVE_WINDOWS:
        reasons.append("windows")
    if positives < MIN_DESCRIPTIVE_EACH_OUTCOME:
        reasons.append("positives")
    if negatives < MIN_DESCRIPTIVE_EACH_OUTCOME:
        reasons.append("negatives")
    if n and baseline_total <= 0:
        reasons.append("baseline_zero_error")
    if reasons:
        verdict = "abstain"
    elif n >= MIN_REVIEWABLE_WINDOWS and min(positives, negatives) >= MIN_REVIEWABLE_EACH_OUTCOME:
        verdict = "reviewable"
    else:
        verdict = "descriptive"
    return verdict, reasons, {
        "windows": max(0, MIN_DESCRIPTIVE_WINDOWS - n),
        "positives": max(0, MIN_DESCRIPTIVE_EACH_OUTCOME - positives),
        "negatives": max(0, MIN_DESCRIPTIVE_EACH_OUTCOME - negatives),
    }


def _summarize(rows, as_of, nonoverlap=False):
    counts = dict.fromkeys(("resolved", "open", "overdue", "indeterminate", "unverified", "invalid"), 0)
    total, baseline = 0.0, 0.0
    positives = 0
    prob_sum = 0.0
    deltas = []
    bins = [[0, 0.0, 0] for _ in range(5)]
    for f, window in rows:
        status = _outcome_status(f, window, as_of)
        counts[status] += 1
        if status != "resolved":
            continue
        p, base, outcome = f["prob"], f["baseline"], f["outcome"]
        total += (p - outcome) ** 2
        baseline += (base - outcome) ** 2
        deltas.append((p - outcome) ** 2 - (base - outcome) ** 2)
        positives += outcome
        prob_sum += p
        b = bins[min(4, int(p * 5))]
        b[0] += 1
        b[1] += p
        b[2] += outcome
    n = counts["resolved"]
    verdict, reasons, remaining = _verdict(n, positives, baseline) if nonoverlap else ("abstain", ["overlapping"], None)
    descriptive = verdict in ("descriptive", "reviewable")
    # Paired per-window delta interval: illustrative only. Adjacent windows
    # can still be serially dependent, so this never proves superiority.
    delta_ci = None
    if descriptive and n >= 2:
        mean = sum(deltas) / n
        var = sum((d - mean) ** 2 for d in deltas) / (n - 1)
        half = 1.959963984540054 * math.sqrt(var / n)
        delta_ci = [round(mean - half, 4), round(mean + half, 4)]
    ece = (sum(b[0] / n * abs(b[1] / b[0] - b[2] / b[0]) for b in bins if b[0])
           if descriptive and n else None)
    return {**counts, "issued": len(rows),
            "positives": positives, "negatives": n - positives,
            "base_rate": round(positives / n, 4) if n else None,
            "mean_probability": round(prob_sum / n, 4) if n else None,
            "calibration_in_the_large": round(prob_sum / n - positives / n, 4) if n else None,
            "brier": round(total / n, 4) if n else None,
            "baseline": round(baseline / n, 4) if n else None,
            "brier_delta": round((total - baseline) / n, 4) if n else None,
            "brier_delta_ci95_illustrative": delta_ci,
            "expected_calibration_error": round(ece, 4) if ece is not None else None,
            "skill": round(1 - total / baseline, 4) if descriptive and baseline > 0 else None,
            "verdict": verdict, "abstain_reasons": reasons if verdict == "abstain" else [],
            "remaining_to_descriptive": remaining,
            "sample": verdict if descriptive else "limited",
            "bins": [{"range": [i / 5, (i + 1) / 5], "n": b[0],
                      "mean_probability": round(b[1] / b[0], 4) if b[0] else None,
                      "observed_rate": round(b[2] / b[0], 4) if b[0] else None,
                      **({"observed_rate_wilson95": _wilson(b[2], b[0])} if nonoverlap else {})}
                     for i, b in enumerate(bins)]}


def _nonoverlapping(rows):
    """Greedy chronological selection on issuance windows, never outcomes.

    Open/indeterminate/unverified windows occupy their full interval too.
    This avoids choosing a different forecast merely because it resolved.
    Adjacent intervals are allowed; independence is still not established.
    """
    chosen = []
    end = None
    for f, window in sorted(rows, key=lambda row: (row[1][0], row[1][1], row[0]["id"])):
        if end is None or window[0] >= end:
            chosen.append((f, window))
            end = window[1]
    return chosen


def calibration(forecasts, as_of=None):
    """Prospective cohort review; never pool Brier across incompatible questions."""
    as_of = as_of or datetime.now(timezone.utc)
    by_id, conflicts = {}, set()
    legacy_count, excluded = 0, 0
    for f in forecasts:
        if not isinstance(f, dict):
            excluded += 1
            continue
        legacy_count += f.get("model_version") != MODEL_VERSION
        fid = f.get("id")
        if not isinstance(fid, str) or not fid:
            excluded += 1
            continue
        if fid in by_id and by_id[fid] != f:
            conflicts.add(fid)
        else:
            by_id[fid] = f
    cohorts = {}
    for fid, f in by_id.items():
        if fid in conflicts:
            continue
        window = _window(f)
        key = _identity(f, window) if window else None
        p, base = f.get("prob"), f.get("baseline")
        if key is None or window[0] > as_of or not finite(p) or not finite(base) or not 0 <= p <= 1 or not 0 <= base <= 1:
            excluded += 1
            continue
        cohorts.setdefault(key, []).append((f, window))
    summaries, current_topics = [], {}
    for (model, formula, topic, target, question, seconds), rows in sorted(cohorts.items()):
        selected = _nonoverlapping(rows)
        paired = _summarize(selected, as_of, nonoverlap=True)
        paired["excluded_overlap"] = len(rows) - len(selected)
        summary = {**_summarize(rows, as_of), "model_version": model, "formula_version": formula,
                   "topic": topic, "target": target or None, "question": question or None,
                   "horizon_days": seconds / 86400,
                   "sample": paired["sample"], "verdict": paired["verdict"],
                   "abstain_reasons": paired["abstain_reasons"],
                   "remaining_to_descriptive": paired["remaining_to_descriptive"],
                   "non_overlapping": paired, "validated": False}
        summaries.append(summary)
        if model == MODEL_VERSION:
            current_topics.setdefault(topic, []).append(summary)
    # Backward-compatible topic view: retain counts, but do not pool unlike cohorts.
    groups = {}
    for topic, entries in current_topics.items():
        if len(entries) == 1:
            groups[topic] = entries[0]
        else:
            counts = {key: sum(entry[key] for entry in entries) for key in
                      ("resolved", "open", "overdue", "indeterminate", "unverified", "invalid", "issued")}
            groups[topic] = {**counts, "brier": None, "baseline": None, "skill": None,
                             "bins": [], "sample": "limited", "verdict": "abstain",
                             "abstain_reasons": ["mixed_cohorts"], "mixed_cohorts": True,
                             "cohort_count": len(entries), "validated": False}
    verdicts = dict.fromkeys(("abstain", "descriptive", "reviewable"), 0)
    for summary in summaries:
        verdicts[summary["verdict"]] += 1
    return {"model_version": MODEL_VERSION, "evaluation_version": EVALUATION_VERSION,
            "groups": groups, "cohorts": summaries, "legacy_count": legacy_count,
            "as_of": as_of.isoformat(),
            "excluded_records": excluded + len(conflicts), "conflicting_ids": len(conflicts),
            "minimum_descriptive_windows": MIN_DESCRIPTIVE_WINDOWS,
            "thresholds": THRESHOLDS, "verdict_counts": verdicts,
            "validated": False, "interval_assumption": "binomial independence not established",
            "selection": "chronological_nonoverlap_including_unresolved"}
