"""Keep missing observations distinct from genuine zero values."""
from .history import FORMULA_VERSION, PART_KEYS
from .validate import COMPONENT_CAPS

# GDELT timeline quota: full weight while reasonably fresh, then an
# explicit, published degradation instead of carrying the last value
# at full weight forever during a long rate-limit.
GDELT_FULL_WEIGHT_HOURS = 72
GDELT_HALF_WEIGHT_HOURS = 7 * 24


def gdelt_weight_factor(age_seconds):
    """Weight for the GDELT-derived news component at a given age."""
    if age_seconds is None:
        return 1.0
    hours = age_seconds / 3600
    if hours <= GDELT_FULL_WEIGHT_HOURS:
        return 1.0
    if hours <= GDELT_HALF_WEIGHT_HOURS:
        return 0.5
    return 0.25


def apply_quality(parts, stale, previous, previous_quality=None, degraded=None):
    """Carry last known component only within the same formula; label uncertainty.

    ``degraded`` maps a stale short key to a weight factor in (0, 1]:
    the freshly computed (old-data) value is used at that weight instead
    of carrying the previous component at full weight, and coverage
    loses only the degraded share of the component cap.
    """
    missing = set(stale)
    degraded = {key: factor for key, factor in (degraded or {}).items()
                if key in missing and isinstance(factor, (int, float))
                and not isinstance(factor, bool) and 0 < factor < 1}
    old = previous.get("parts", {}) if previous.get("v") == FORMULA_VERSION else {}
    previous_quality = previous_quality or {}
    previously_unknown = set(previous_quality.get("unavailable", []))
    used = dict(parts)
    carried, unavailable = [], []
    for short in sorted(missing):
        name = PART_KEYS.get(short)
        if name not in used:
            continue
        if short in degraded:
            used[name] = used[name] * degraded[short]
        elif name in old and short not in previously_unknown:
            used[name] = old[name]
            carried.append(short)
        else:
            unavailable.append(short)
    missing_weight = sum(
        COMPONENT_CAPS.get(PART_KEYS.get(key), 0) * (1 - degraded.get(key, 0))
        for key in missing)
    coverage = round(100 - missing_weight, 1)
    return used, {"coverage": int(coverage) if coverage == int(coverage) else coverage,
                  "stale": sorted(missing),
                  "carried": carried, "unavailable": unavailable,
                  "degraded": {key: degraded[key] for key in sorted(degraded)},
                  "provisional": bool(missing)}
