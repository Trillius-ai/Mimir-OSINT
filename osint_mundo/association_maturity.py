"""Retrospective evidence for larger absolute spreads than matched controls."""
from collections import Counter, defaultdict
from math import comb
from statistics import median

from .association_history import MIN_SAMPLE
from .forecast_eval import timestamp

LEVELS = ("insufficient", "evaluating", "preliminary", "historically_consistent")
ALPHA = 0.05


def _classify(group, family_size):
    weeks = defaultdict(list)
    for pair in group["pairs"]:
        week = timestamp(pair["event"]).isocalendar()[:2]
        weeks[week].append(pair["delta_abs_pp"])
    values = [median(weeks[key]) for key in sorted(weeks)]
    n = len(values)
    positive = sum(v > 0 for v in values)
    matched = group["matched"]
    coverage = matched / group["observed"] if group["observed"] else None
    # One-sided exact binomial tail. Ties count against the proposed effect.
    tail = sum(comb(n, k) for k in range(positive, n+1)) / (2**n) if n else None
    adjusted = min(1.0, tail * family_size) if n else None
    halves = [values[:n//2], values[n//2:]]
    stable = all(part and sum(v > 0 for v in part) > len(part)/2 for part in halves)
    checks = {
        "minimum_pairs": matched >= MIN_SAMPLE,
        "minimum_weeks": n >= 6,
        "half_coverage": coverage is not None and coverage >= 0.5,
        "positive_week_majority": positive > n/2,
        "extended_pairs": matched >= 2 * MIN_SAMPLE,
        "extended_weeks": n >= 12,
        "both_halves_positive": stable,
        "adjusted_tail": adjusted is not None and adjusted <= ALPHA,
    }
    if not matched:
        level = "insufficient"
    elif not all(checks[k] for k in ("minimum_pairs", "minimum_weeks", "half_coverage", "positive_week_majority")):
        level = "evaluating"
    elif not all(checks.values()):
        level = "preliminary"
    else:
        level = "historically_consistent"
    return dict(level=level, matched_fraction=coverage, weeks=n, positive_weeks=positive,
                median_weekly_delta_pp=median(values) if n else None,
                one_sided_p=tail, bonferroni_p=adjusted, checks=checks)


def annotate(groups):
    """Attach diagnostics only after the complete query family is known."""
    counts = Counter()
    for group in groups:
        group["maturity"] = _classify(group, len(groups))
        counts[group["maturity"]["level"]] += 1
    return dict(version=1, metric="larger_absolute_spread", family_size=len(groups),
                alpha=ALPHA, levels={name: counts[name] for name in LEVELS})
