"""Operational telemetry: no live network, bounded state and privacy."""
import json
import socket
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from osint_mundo import fetch, server
from osint_mundo.operations import RECENT, Registry, observe, origin, prometheus
from osint_mundo.source_health import record


class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.registry = Registry()
        patcher = patch("osint_mundo.operations.registry", self.registry)
        patcher.start()
        self.addCleanup(patcher.stop)
        bypass = patch("osint_mundo.resilience.breakers.enter", return_value=None)
        bypass.start()
        self.addCleanup(bypass.stop)

    def test_http_success_empty_error_and_no_double_count(self):
        url = "https://api.worldbank.org/private?token=SECRET"
        with patch("osint_mundo.fetch._fetch", side_effect=[
            '{"data":[1]}', '[]', 'not json', HTTPError(url, 429, "SECRET", None, None),
            URLError(socket.gaierror("SECRET")), TimeoutError("SECRET"),
        ]):
            self.assertEqual(fetch.fetch_json(url), {"data": [1]})
            self.assertEqual(fetch.fetch_json(url), [])
            for _ in range(4):
                with self.assertRaises((ValueError, HTTPError, URLError, TimeoutError)):
                    fetch.fetch_json(url)
        result = self.registry.snapshot()["operations"][0]
        self.assertEqual(result["count"], 6)
        self.assertEqual(result["source"], "api.worldbank.org")
        self.assertEqual(result["outcomes"], {"ok": 1, "empty": 1, "invalid_response": 1,
                                             "rate_limited": 1, "dns": 1, "timeout": 1})
        self.assertEqual(result["in_flight"], 0)
        self.assertEqual(result["consecutive_failures"], 4)
        self.assertNotIn("SECRET", json.dumps(result))
        with patch("osint_mundo.fetch._fetch", return_value=""):
            self.assertEqual(fetch.fetch(url), "")
        self.assertEqual(self.registry.snapshot()["operations"][0]["consecutive_failures"], 0)

    def test_transport_and_dataset_validation_are_separate(self):
        with patch("osint_mundo.fetch._fetch", return_value='{"articles":[]}'):
            fetch.fetch_json("https://api.gdeltproject.org/api")
        record({}, "gdelt_headlines", 1, 2, "invalid_response")
        rows = {(r["kind"], r["source"]): r for r in self.registry.snapshot()["operations"]}
        self.assertEqual(rows["http", "api.gdeltproject.org"]["last_result"], "ok")
        self.assertEqual(rows["dataset", "gdelt_headlines"]["last_result"], "invalid_response")

    def test_cardinality_samples_and_thread_safety(self):
        def task(i):
            url = f"https://secret-{i}.example.net/SECRET"
            with observe("http", origin(url)) as operation:
                operation.payload("ok")
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(task, range(400)))
        report = self.registry.snapshot()
        self.assertEqual(len(report["operations"]), 1)
        row = report["operations"][0]
        self.assertEqual(row["source"], "other")
        self.assertEqual(row["count"], 400)
        self.assertEqual(row["recent_samples"], RECENT)
        self.assertEqual(row["in_flight"], 0)
        self.assertNotIn("secret", json.dumps(report))

    def test_in_flight_partial_and_skip(self):
        with observe("collector", "main") as operation:
            self.assertEqual(self.registry.snapshot()["operations"][0]["in_flight"], 1)
            operation.result = "partial"
        with observe("collector", "main") as operation:
            operation.result = "skipped"
        row = self.registry.snapshot()["operations"][0]
        self.assertEqual(row["outcomes"], {"partial": 1, "skipped": 1})
        self.assertEqual(row["consecutive_failures"], 1)
        self.assertIsNone(row["last_success_at"])

    def test_histogram_and_prometheus_text(self):
        for seconds in (.01, .1, 1, 2000):
            self.registry.finish("http", "www.cisa.gov", "ok", seconds)
        report = self.registry.snapshot()
        row = report["operations"][0]
        self.assertEqual(row["duration_buckets"]["0.1"], 2)
        self.assertEqual(row["duration_buckets"]["1800"], 3)
        self.assertEqual(row["recent_p95_ms"], 2000000)
        output = prometheus(report)
        self.assertIn('mimir_operation_total{kind="http",source="www.cisa.gov",result="ok"} 4', output)
        self.assertIn('mimir_operation_duration_seconds_bucket{kind="http",source="www.cisa.gov",le="+Inf"} 4', output)
        self.assertNotIn("None", output)

    def test_endpoints_are_read_only_no_cache(self):
        # Actual HTTP server on loopback; all source traffic remains mocked.
        self.registry.finish("http", "www.cisa.gov", "ok", 1)
        http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        with tempfile.TemporaryDirectory() as tmp, patch("osint_mundo.server.registry", self.registry), patch(
                "osint_mundo.server.CACHE_FILE", str(Path(tmp) / "cache.json")):
            base = f"http://127.0.0.1:{http.server_port}"
            with urlopen(base + "/api/operations", timeout=5) as response:
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertEqual(json.load(response)["operations"][0]["count"], 1)
            with urlopen(base + "/metrics", timeout=5) as response:
                self.assertIn("text/plain", response.headers["Content-Type"])
                self.assertIn(b"mimir_operation_total", response.read())
            self.assertEqual(list(Path(tmp).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
