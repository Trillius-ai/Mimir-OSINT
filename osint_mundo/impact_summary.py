"""Public aggregate only. Never copy free text or identifiers from dossiers."""
from collections import Counter

from .market_events import MINUTES

SECTORS = ("transport", "power", "food", "energy", "banking")


def summarize(queue, impacts):
    reports = impacts["reports"]
    packets = queue["packets"]
    if (queue["as_of"] != impacts["as_of"] or
            [p["seed"] for p in packets] != [r["revision"] for r in reports]):
        raise ValueError("inconsistent snapshots")
    sectors = Counter()
    coverage = {m: Counter() for m in MINUTES}
    for report in reports:
        for window in report["market"]["windows"]:
            coverage[window["minutes"]][window["status"]] += 1
        sectors.update({r["sector"] for r in report["portugal"]["routes"]})

    def counts(minutes):
        rows = coverage[minutes]
        return dict(minutes=minutes, observed=rows["observed"], pending=rows["pending"],
                    missing=len(reports)-rows["observed"]-rows["pending"])

    return dict(as_of=queue["as_of"], hours=queue["window_hours"], dossiers=len(reports),
                with_candidates=sum(bool(p["candidates"]) for p in packets),
                disagreements=sum(any(c["kind"] == "disagreement" for c in p["candidates"]) for p in packets),
                unassessed=sum(r["claim_confidence"] == "unassessed" for r in reports),
                hypotheses=sum(any(c.get("hypothesis") for c in a["comparisons"]) for a in impacts["asset_context"]),
                sectors={s: sectors["sector:" + s] for s in SECTORS if sectors["sector:" + s]},
                coverage=[counts(m) for m in MINUTES])
