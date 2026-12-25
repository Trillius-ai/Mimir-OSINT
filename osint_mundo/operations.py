"""Bounded in-process operational telemetry (not a measure of OSINT truth)."""
import math
import socket
import ssl
import threading
import time
from collections import Counter, deque
from contextlib import contextmanager
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

# Only public, configured upstreams are exposed. No URL paths, parameters,
# credentials, exception text, model names, client IPs or arbitrary labels.
HOSTS = frozenset("""
air-quality-api.open-meteo.com ais.openwaters.io api.adsb.lol api.frankfurter.app
api.gdeltproject.org api.ioda.inetintel.cc.gatech.edu api.ipma.pt api.open-meteo.com
api.poupaenergia.pt api.rainviewer.com api.wheretheiss.at api.worldbank.org celestrak.org
data.gdeltproject.org data.ransomware.live earthquake.usgs.gov ec.europa.eu efts.sec.gov
eonet.gsfc.nasa.gov feeds.bbci.co.uk gamma-api.polymarket.com impact.netarx.com
marine-api.open-meteo.com news.un.org query1.finance.yahoo.com services.swpc.noaa.gov
ssd-api.jpl.nasa.gov www.aljazeera.com www.cisa.gov www.fao.org www.gdacs.org
www.jornaldenegocios.pt feeds.elpais.com www.federalreserve.gov
www.omie.es www.seismicportal.eu www.rtp.pt www.theguardian.com www.ecb.europa.eu
www.who.int
""".split())
COLLECTORS = frozenset({"main", "context", "aircraft", "ships", "local_ai", "archive_startup"})
DATASETS = frozenset({"usgs", "emsc", "eonet", "gdelt_doc", "gdelt_headlines", "gdelt_timeline", "open_meteo_cities",
                      "SM.POP.TOTL", "NY.GDP.MKTP.KD.ZG", "FP.CPI.TOTL.ZG",
                      "migr_asyappctza", "bbc.com", "aljazeera.com", "news.un.org",
                      "jornaldenegocios.pt", "elpais.com", "federalreserve.gov",
                      "rtp.pt", "theguardian.com", "ecb.europa.eu",
                      "who.int", "ec.europa.eu"})
LABELS = {"http": HOSTS, "collector": COLLECTORS, "dataset": DATASETS}
OUTCOMES = frozenset({"ok", "empty", "partial", "skipped", "rate_limited",
                      "http_4xx", "http_5xx", "http_other", "timeout",
                      "dns", "tls", "invalid_response", "unavailable", "error"})
SUCCESS = {"ok", "empty"}
BUCKETS = (.05, .1, .25, .5, 1, 2.5, 5, 10, 30, 60, 180, 600, 1800)
RECENT = 128


def origin(url):
    try:
        host = urlsplit(url).hostname
    except (ValueError, TypeError):
        return "other"
    return host if host in HOSTS else "other"


def failure(error):
    if isinstance(error, HTTPError):
        if error.code == 429:
            return "rate_limited"
        if 400 <= error.code < 500:
            return "http_4xx"
        if 500 <= error.code < 600:
            return "http_5xx"
        return "http_other"
    reason = error.reason if isinstance(error, URLError) else error
    if isinstance(reason, TimeoutError):
        return "timeout"
    if isinstance(reason, socket.gaierror):
        return "dns"
    if isinstance(reason, ssl.SSLError):
        return "tls"
    if isinstance(error, (ValueError, TypeError, KeyError, SyntaxError)):
        return "invalid_response"
    return "unavailable" if isinstance(error, (OSError, URLError)) else "error"


def normalize_outcome(outcome):
    if outcome in OUTCOMES:
        return outcome
    if isinstance(outcome, str) and outcome.startswith("http_"):
        code = outcome[5:]
        if code.isdigit() and len(code) == 3:
            return "rate_limited" if code == "429" else {
                "4": "http_4xx", "5": "http_5xx"}.get(code[0], "http_other")
    return "error"


class Registry:
    def __init__(self):
        self.lock = threading.Lock()
        self.started_at = time.time()
        self.started_monotonic = time.monotonic()
        self.rows = {}

    def _row(self, kind, name):
        if kind not in LABELS:
            raise ValueError("invalid operation kind")
        name = name if name in LABELS[kind] else "other"
        return self.rows.setdefault((kind, name), {
            "outcomes": Counter(), "recent": deque(maxlen=RECENT),
            "buckets": [0] * len(BUCKETS), "sum": 0.0, "in_flight": 0,
            "last_started_at": None, "last_completed_at": None,
            "last_success_at": None, "last_result": None, "last_duration_ms": None,
            "consecutive_failures": 0, "last_observation_count": None,
        })

    def begin(self, kind, name):
        with self.lock:
            row = self._row(kind, name)
            row["in_flight"] += 1
            row["last_started_at"] = time.time()

    def finish(self, kind, name, outcome, duration, *, measured=False, observation_count=None):
        outcome = normalize_outcome(outcome)
        duration = max(0.0, duration) if math.isfinite(duration) else 0.0
        with self.lock:
            row = self._row(kind, name)
            if measured:
                row["in_flight"] = max(0, row["in_flight"] - 1)
            if not measured:
                row["last_started_at"] = time.time() - duration
            row["outcomes"][outcome] += 1
            row["sum"] += duration
            row["recent"].append(duration)
            for i, upper in enumerate(BUCKETS):
                if duration <= upper:
                    row["buckets"][i] += 1
            now = time.time()
            row.update(last_completed_at=now, last_result=outcome,
                       last_duration_ms=round(duration * 1000, 2),
                       last_observation_count=observation_count if kind == "dataset" else None)
            if outcome in SUCCESS:
                row["last_success_at"] = now
                row["consecutive_failures"] = 0
            elif outcome != "skipped":
                row["consecutive_failures"] += 1

    def snapshot(self):
        with self.lock:
            rows = []
            for (kind, name), row in sorted(self.rows.items()):
                samples = sorted(row["recent"])
                count = sum(row["outcomes"].values())
                rows.append({k: v for k, v in row.items()
                             if k not in ("outcomes", "recent", "buckets", "sum")} | {
                    "kind": kind, "source": name, "outcomes": dict(row["outcomes"]),
                    "count": count, "duration_sum_seconds": round(row["sum"], 6),
                    "duration_buckets": dict(zip(map(str, BUCKETS), row["buckets"])),
                    "recent_samples": len(samples),
                    "recent_p95_ms": round(samples[math.ceil(.95 * len(samples)) - 1] * 1000, 2)
                    if samples else None,
                })
        return {"version": 1, "scope": "since_process_start",
                "started_at": self.started_at, "uptime_seconds": round(time.monotonic() - self.started_monotonic, 2),
                "recent_sample_limit": RECENT, "operations": rows}


def host_memory(path="/proc/meminfo"):
    """Bounded host RAM/swap diagnostics; absence is None, never zero.

    Swap pressure on PRAGMA was only visible outside the app (fase 22:
    85,5%). Aggregates only — no process names or paths.
    """
    wanted = {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}
    values = {}
    try:
        with open(path, encoding="ascii", errors="ignore") as handle:
            for line in handle:
                key, _, rest = line.partition(":")
                if key in wanted:
                    parts = rest.split()
                    if parts and parts[0].isdigit():
                        values[key] = int(parts[0]) * 1024
                if len(values) == len(wanted):
                    break
    except OSError:
        values = {}
    total, available = values.get("MemTotal"), values.get("MemAvailable")
    swap_total, swap_free = values.get("SwapTotal"), values.get("SwapFree")
    swap_used = (swap_total - swap_free
                 if swap_total is not None and swap_free is not None else None)
    return {
        "mem_total_bytes": total, "mem_available_bytes": available,
        "mem_used_pct": round((total - available) / total * 100, 1)
        if total and available is not None else None,
        "swap_total_bytes": swap_total, "swap_free_bytes": swap_free,
        "swap_used_bytes": swap_used,
        "swap_used_pct": round(swap_used / swap_total * 100, 1)
        if swap_total and swap_used is not None else None,
    }


registry = Registry()


class Observation:
    def __init__(self):
        self.result = "ok"
        self.count = None

    def payload(self, value):
        # A valid empty object/list/string is a successful, empty response,
        # not confirmation that the source has no real-world events.
        if value is None or (isinstance(value, (str, bytes, list, dict)) and not value):
            self.result = "empty"
        return value


@contextmanager
def observe(kind, name):
    observation = Observation()
    started = time.monotonic()
    registry.begin(kind, name)
    try:
        yield observation
    except BaseException as error:
        observation.result = failure(error)
        raise
    finally:
        registry.finish(kind, name, observation.result, time.monotonic() - started,
                        measured=True, observation_count=observation.count)


def dataset_result(name, error, count, duration):
    outcome = normalize_outcome(error) if error else "empty" if count == 0 else "ok"
    registry.finish("dataset", name, outcome, duration, observation_count=count if not error else None)


def prometheus(report):
    """Prometheus text exposition from the same atomic JSON snapshot."""
    lines = [
        "# TYPE mimir_operation_total counter",
        "# TYPE mimir_operation_duration_seconds histogram",
        "# TYPE mimir_operation_in_flight gauge",
        "# TYPE mimir_operation_consecutive_failures gauge",
        "# TYPE mimir_operation_last_success_timestamp_seconds gauge",
        "# TYPE mimir_operation_last_completed_timestamp_seconds gauge",
        "# TYPE mimir_process_start_time_seconds gauge",
        f"mimir_process_start_time_seconds {report['started_at']}",
    ]
    for row in report["operations"]:
        label = f'kind="{row["kind"]}",source="{row["source"]}"'
        for outcome, count in sorted(row["outcomes"].items()):
            lines.append(f'mimir_operation_total{{{label},result="{outcome}"}} {count}')
        for bound, count in row["duration_buckets"].items():
            lines.append(f'mimir_operation_duration_seconds_bucket{{{label},le="{bound}"}} {count}')
        lines.extend([
            f'mimir_operation_duration_seconds_bucket{{{label},le="+Inf"}} {row["count"]}',
            f'mimir_operation_duration_seconds_count{{{label}}} {row["count"]}',
            f'mimir_operation_duration_seconds_sum{{{label}}} {row["duration_sum_seconds"]}',
            f'mimir_operation_in_flight{{{label}}} {row["in_flight"]}',
            f'mimir_operation_consecutive_failures{{{label}}} {row["consecutive_failures"]}',
        ])
        for key in ("last_success_at", "last_completed_at"):
            if row[key] is not None:
                metric = key.replace("_at", "_timestamp_seconds")
                lines.append(f'mimir_operation_{metric}{{{label}}} {row[key]}')
    memory = report.get("host_memory") or {}
    gauges = [("mimir_host_memory_used_percent", memory.get("mem_used_pct")),
              ("mimir_host_swap_used_percent", memory.get("swap_used_pct")),
              ("mimir_host_swap_used_bytes", memory.get("swap_used_bytes")),
              ("mimir_host_memory_available_bytes", memory.get("mem_available_bytes"))]
    for name, value in gauges:
        if value is not None:
            lines.append(f"# TYPE {name} gauge")
            lines.append(f"{name} {value}")
    if "circuit_breakers" in report:
        lines.extend(["# TYPE mimir_source_circuit_open gauge",
                      "# TYPE mimir_source_circuit_skipped_total counter"])
        for row in report["circuit_breakers"]:
            name = row["source"]
            lines.append(f'mimir_source_circuit_open{{source="{name}"}} {int(row["state"] != "closed")}')
            lines.append(f'mimir_source_circuit_skipped_total{{source="{name}"}} {row["skipped"]}')
    return "\n".join(lines) + "\n"
