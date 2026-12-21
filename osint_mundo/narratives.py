"""Read-only headline timelines and cross-URL reuse candidates."""
import argparse
import json
import sqlite3
from collections import defaultdict
from datetime import timedelta

from .corroboration import assess
from .evidence_history import history
from .forecast_eval import timestamp
from .triage import triage

MAX_REVISIONS = 2000
REUSE_HOURS = 24


def _timeline(versions, index, batches):
    # A cached repeat cannot establish a return to an earlier headline.
    events = defaultdict(set)
    for rev, version in versions.items():
        for sighting in version["sightings"]:
            cycle = sighting["cycle"]
            if cycle in batches:
                events[batches[cycle]].add(rev)
    steps = []
    seen = set()
    previous = None
    for at, ids in sorted(events.items()):
        titles = {index[r]["wording"] for r in ids}
        current = next(iter(titles)) if len(titles) == 1 else None
        if current and current == previous:
            steps[-1]["last_seen"] = at.isoformat()
            steps[-1]["revisions"].update(ids)
            continue
        if not current:
            kind = "ambiguous"
        elif not previous:
            kind = "baseline"
        else:
            kind = "return" if current in seen else "changed"
        steps.append(dict(kind=kind, first_seen=at.isoformat(), last_seen=at.isoformat(), revisions=set(ids)))
        if current:
            seen.add(current)
        else:
            seen.clear()
        previous = current
    for step in steps:
        step["revisions"] = sorted(step["revisions"])
    return steps


def _reuse(index):
    groups = defaultdict(lambda: defaultdict(list))
    for rev, row in index.items():
        groups[row["wording"]][row["article"]].append(rev)
    result = []
    for wording, articles in sorted(groups.items()):
        if len(articles) < 2:
            continue
        entries = []
        for article, ids in sorted(articles.items()):
            first = min(timestamp(index[r]["available"]) for r in ids)
            entries.append(dict(article=article, first_available=first.isoformat(), revisions=sorted(ids)))
        entries.sort(key=lambda entry: timestamp(entry["first_available"]))
        start = timestamp(entries[0]["first_available"])
        for entry in entries:
            gap = timestamp(entry["first_available"]) - start
            entry["delayed_reuse_candidate"] = gap >= timedelta(hours=REUSE_HOURS)
        result.append(dict(wording=wording, articles=entries))
    return result


def narratives(path, start, as_of):
    snapshot = history(path, start, as_of)
    if sum(map(len, snapshot["articles"].values())) > MAX_REVISIONS:
        raise ValueError("too many revisions, narrow the window")
    index = assess(snapshot)["references"]
    review = triage(snapshot, index)
    batches = {c["cycle"]: max(timestamp(c["cycle"]), timestamp(c["ingested"]))
               for c in snapshot["cycles"] if c["status"] == "present"}
    timelines = {}
    for article, versions in sorted(snapshot["articles"].items()):
        steps = _timeline(versions, index, batches)
        if len(steps) > 1 or (steps and steps[0]["kind"] == "ambiguous"):
            timelines[article] = steps
    return dict(version=1, start=snapshot["start"], as_of=snapshot["as_of"],
                references=index, timelines=timelines, possible_republications=_reuse(index),
                reuse_hours=REUSE_HOURS, possible_disagreements=review["possible_disagreements"],
                independent_confirmation=None, factual_verification=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("--start", required=True)
    parser.add_argument("--as-of", required=True)
    args = parser.parse_args()
    try:
        result = narratives(args.database, args.start, args.as_of)
    except (sqlite3.Error, ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, sort_keys=True))


if __name__ == "__main__":
    main()
