"""Keep missing observations distinct from genuine zero values."""
from .history import FORMULA_VERSION, PART_KEYS
from .validate import COMPONENT_CAPS


def apply_quality(parts, stale, previous, previous_quality=None):
    """Carry last known component only within the same formula; label uncertainty."""
    missing = set(stale)
    old = previous.get("parts", {}) if previous.get("v") == FORMULA_VERSION else {}
    previous_quality = previous_quality or {}
    previously_unknown = set(previous_quality.get("unavailable", []))
    used = dict(parts)
    carried, unavailable = [], []
    for short in sorted(missing):
        name = PART_KEYS.get(short)
        if name not in used:
            continue
        if name in old and short not in previously_unknown:
            used[name] = old[name]
            carried.append(short)
        else:
            unavailable.append(short)
    missing_weight = sum(COMPONENT_CAPS.get(PART_KEYS.get(key), 0) for key in missing)
    return used, {"coverage": 100 - missing_weight, "stale": sorted(missing),
                  "carried": carried, "unavailable": unavailable,
                  "provisional": bool(missing)}
