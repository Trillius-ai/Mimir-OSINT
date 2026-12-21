"""Private review suggestions. No market data or automatic votes."""
from pathlib import Path

from .corroboration import _groups
from .forecast_eval import timestamp
from .intelligence import _sha256
from .review_queue import write_snapshot
from .triage import UNCERTAIN

ORDER = ("check_disagreement", "check_provenance", "compare_sources", "seek_sources", "reviewed")


def _suggest(packet, refs, claim, start, cutoff):
    seed = packet["seed"]
    matches = {c["revision"]: c for c in packet["candidates"]}
    ids = [seed, *matches]
    groups = _groups(dict(refs[r], revision=r, origin=None) for r in ids)
    group = {r: i for i, members in enumerate(groups) for r in members}
    checks = []
    represented = set()
    for rev in ids:
        ref = refs[rev]
        available = timestamp(ref["available"])
        if not available or available > cutoff:
            raise ValueError("unavailable reference")
        match = matches.get(rev, {})
        flags = []
        published = timestamp(ref.get("published"))
        if published and not start <= published <= cutoff:
            flags.append("outside_window")
        if "present" not in ref["batch_states"]:
            flags.append("no_fresh_batch")
        if UNCERTAIN.search(ref["wording"]):
            flags.append("uncertain")
        if match.get("kind") == "possible_copy":
            flags.append("possible_copy")
        differences = match.get("differences", [])
        checks.append(dict(revision=rev, group=group[rev], flags=flags, differences=differences,
                           kind=match.get("kind", "seed"), shared=match.get("shared_signals", [])))
        if not flags:
            represented.add(group[rev])

    if any(c["differences"] for c in checks) or claim in ("conflicting", "challenged"):
        action = "check_disagreement"
    elif claim == "corroborated_by_review":
        action = "reviewed"
    elif checks[0]["flags"] or claim in ("invalid_review", "limited"):
        action = "check_provenance"
    elif len(represented) > 1:
        action = "compare_sources"
    else:
        action = "seek_sources"
    return dict(seed=seed, action=action, claim_status=claim, checks=checks,
                groups=len(groups), omitted=packet["omitted"])


def refresh_assistant(cache, queue, reliability):
    start, cutoff = timestamp(queue["start"]), timestamp(queue["as_of"])
    packets = queue["packets"]
    reports = reliability["reports"]
    if (not start or not cutoff or start > cutoff or len(packets) > 20
            or any(queue[k] != reliability[k] for k in ("start", "as_of"))
            or [p["seed"] for p in packets] != [r["revision"] for r in reports]):
        raise ValueError("inconsistent review snapshots")
    items = [_suggest(p, queue["references"], r["claim"], start, cutoff)
             for p, r in zip(packets, reports, strict=True)]
    # Stable sort keeps Phase 17 priorities within each action.
    items.sort(key=lambda item: ORDER.index(item["action"]))
    result = dict(version=1, queue_sha256=_sha256(queue), start=queue["start"], as_of=queue["as_of"], items=items,
                  independent_confirmation=None, factual_verification=False, affects_risk=False)
    write_snapshot(Path(cache).with_name("mimir-assistant.json"), result)
    return result
