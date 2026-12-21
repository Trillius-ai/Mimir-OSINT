"""Private market context for the current review queue only."""
import logging
import os
from pathlib import Path

from .asset_context import asset_context
from .impact_brief import _from_graph
from .knowledge_graph import graph
from .review_queue import write_snapshot

logger = logging.getLogger(__name__)


def refresh_impacts(cache, queue):
    path = Path(cache).with_name("mimir-evidence.sqlite3")
    asset = os.getenv("MIMIR_IMPACT_ASSET", "^IXIC").strip()
    benchmark = os.getenv("MIMIR_IMPACT_BENCHMARK", "^GSPC").strip()
    if not asset or not benchmark or asset == benchmark:
        raise ValueError("two distinct instruments required")
    start, cutoff = queue["start"], queue["as_of"]
    seeds = [p["seed"] for p in queue["packets"]]
    if len(seeds) > 20 or len(set(seeds)) != len(seeds):
        raise ValueError("invalid review queue")
    reports = []
    if seeds:
        network = graph(path, start, cutoff)
        reports = [_from_graph(path, network, seed, asset, benchmark) for seed in seeds]
    coverage = {key: sum(report["coverage"][key] for report in reports)
                for key in ("observed", "pending", "unavailable")}
    result = dict(version=1, start=start, as_of=cutoff, window_hours=queue["window_hours"],
                  asset=asset, benchmark=benchmark, comparison="general_context",
                  reports=reports, coverage=coverage, affects_risk=False, causal_attribution=False,
                  factual_verification=False)
    result["asset_context"] = [asset_context(path, report) for report in reports]
    write_snapshot(path.with_name("mimir-impact-briefs.json"), result)
    logger.info("impact_queue as_of=%s reports=%d observed=%d pending=%d unavailable=%d",
                cutoff, len(reports), coverage["observed"], coverage["pending"], coverage["unavailable"])
    return result
