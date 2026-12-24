"""Bind local model suggestions to the exact private review queue at read time."""
from datetime import datetime, timedelta, timezone

from .dossier_ai import ANALYSIS_MAX_AGE, GAPS, STANCES, _read
from .forecast_eval import timestamp


def _proposal(row, item, refs, now):
    checks = item["checks"]
    seed = item["seed"]
    title = refs[seed]["title"]
    analysed = timestamp(row["analysed_at"])
    if (not analysed or not timedelta(0) <= now - analysed <= ANALYSIS_MAX_AGE
            or row["headline"] != title or row["claim"] != title
            or not isinstance(row["gaps"], list) or any(g not in GAPS for g in row["gaps"])
            or not isinstance(row["comparisons"], list)
            or len(row["comparisons"]) != len(checks) - 1
            or checks[0]["revision"] != seed):
        return None
    suggestions = []
    for check, candidate in zip(checks[1:], row["comparisons"], strict=True):
        if (check["revision"] != candidate["revision"] or candidate["independent"] is not False
                or candidate["stance"] not in STANCES):
            return None
        stance = candidate["stance"]
        if checks[0]["flags"] or check["flags"]:
            stance = "unclear"
        elif stance == "supports" and (check["group"] == checks[0]["group"]
                                       or check["shared"] or check["differences"]):
            stance = "unclear"
        suggestions.append(stance)
    return dict(stances=suggestions, gaps=sorted(set(row["gaps"]) | {"primary_document", "independent_source"}))


def suggestions(root, assistant, queue):
    """Missing, stale or invalid model data must never block manual review."""
    try:
        ai = _read(root / "mimir-dossier-ai.json")
        now = datetime.now(timezone.utc)
        cutoff = timestamp(queue["as_of"])
        # Bind per analysis (seed + exact candidate revisions + headline
        # in _proposal), not to the whole-queue hash: the queue moves
        # every collection and used to orphan still-valid analyses.
        # A stale queue itself still yields no suggestions.
        if (not cutoff or not timedelta(0) <= now - cutoff <= timedelta(hours=2)
                or ai["status"] != "experimental" or ai["affects_risk"] is not False
                or ai["factual_verification"] is not False or ai["independent_confirmation"] is not None
                or not isinstance(ai["analyses"], list) or len(ai["analyses"]) > 20):
            return {}
        items = {item["seed"]: item for item in assistant["items"]}
        result = {}
        for row in ai["analyses"]:
            seed = row["seed"]
            if seed in result:
                return {}
            if seed not in items:
                continue  # Left the current queue: expired, not fatal.
            result[seed] = _proposal(row, items[seed], queue["references"], now)
        return {key: value for key, value in result.items() if value}
    except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError):
        return {}
