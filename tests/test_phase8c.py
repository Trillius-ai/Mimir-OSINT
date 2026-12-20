"""Resilience: deterministic clocks and no external network."""
import unittest
from email.message import Message
from unittest.mock import patch
from urllib.error import HTTPError

from osint_mundo import fetch
from osint_mundo.operations import Registry
from osint_mundo.resilience import Breakers, SourcePaused, supervise
from osint_mundo.source_health import ship_data_fresh
from osint_mundo.tracks import publish_ship_cycle
from osint_mundo.validate import health_report

HOST = "api.worldbank.org"
URL = "https://api.worldbank.org/test"


def http_error(code, seconds=None):
    headers = Message()
    if seconds is not None:
        headers["Retry-After"] = str(seconds)
    return HTTPError(URL, code, "test", headers, None)


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class BreakerTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.breakers = Breakers(clock=self.clock, wall=self.clock)

    def test_threshold_half_open_single_probe_and_recovery(self):
        for _ in range(3):
            self.breakers.finish(self.breakers.enter(HOST), TimeoutError())
        self.assertEqual(self.breakers.snapshot()[0]["state"], "open")
        with self.assertRaises(SourcePaused):
            self.breakers.enter(HOST)
        self.clock.now += 60
        probe = self.breakers.enter(HOST)
        with self.assertRaises(SourcePaused):
            self.breakers.enter(HOST)
        self.breakers.finish(probe)
        self.assertEqual(self.breakers.snapshot()[0]["state"], "closed")
        self.assertEqual(self.breakers.snapshot()[0]["skipped"], 2)

    def test_retry_after_and_stale_inflight_success(self):
        old = self.breakers.enter(HOST)
        self.breakers.finish(self.breakers.enter(HOST), http_error(429, 300))
        self.breakers.finish(old)
        self.assertEqual(self.breakers.snapshot()[0]["retry_at"], 400)
        self.clock.now = 399
        with self.assertRaises(SourcePaused):
            self.breakers.enter(HOST)
        self.clock.now = 400
        self.breakers.finish(self.breakers.enter(HOST), http_error(503, 800))
        self.assertEqual(self.breakers.snapshot()[0]["retry_at"], 1200)
        self.assertIsNotNone(self.breakers.enter("www.cisa.gov"))

    def test_late_rate_limit_reopens_after_recovery(self):
        old = self.breakers.enter(HOST)
        self.breakers.finish(self.breakers.enter(HOST), http_error(429))
        self.clock.now += 60
        self.breakers.finish(self.breakers.enter(HOST))
        self.breakers.finish(old, http_error(429, 300))
        self.assertEqual(self.breakers.snapshot()[0]["state"], "open")
        self.assertEqual(self.breakers.snapshot()[0]["retry_at"], 460)

    def test_other_4xx_and_existing_gdelt_breaker_not_blocked(self):
        for _ in range(4):
            self.breakers.finish(self.breakers.enter(HOST), http_error(404))
        self.assertEqual(self.breakers.snapshot()[0]["state"], "closed")
        self.assertIsNone(self.breakers.enter("api.gdeltproject.org"))
        self.assertIsNone(self.breakers.enter("other"))
        self.assertEqual(len(self.breakers.snapshot()), 1)

    def test_paused_does_not_make_http_request_or_count_as_attempt(self):
        reg = Registry()
        with patch("osint_mundo.resilience.breakers", self.breakers), patch(
                "osint_mundo.operations.registry", reg), patch(
                "osint_mundo.fetch._fetch", side_effect=[http_error(429), '{"ok":true}']) as network:
            with self.assertRaises(HTTPError):
                fetch.fetch_json(URL)
            with self.assertRaises(SourcePaused):
                fetch.fetch_json(URL)
            self.assertEqual(network.call_count, 1)
            self.assertEqual(reg.snapshot()["operations"][0]["count"], 1)
            self.clock.now += 60
            self.assertEqual(fetch.fetch_json(URL), {"ok": True})
        self.assertEqual(self.breakers.snapshot()[0]["state"], "closed")


class SnapshotTests(unittest.TestCase):
    def test_failed_or_partial_retains_complete_snapshot_and_timestamp(self):
        snapshot = {}
        # Generic synthetic rows; no live position or identity.
        first = [{"display": "previous"}]
        self.assertTrue(publish_ship_cycle(snapshot, first, 0, 12, 100))
        self.assertFalse(publish_ship_cycle(snapshot, [{"display": "partial"}], 2, 12, 200))
        self.assertEqual(snapshot["ships"], first)
        self.assertEqual(snapshot["ships_count"], 1)
        self.assertEqual(snapshot["ship_source_status"]["last_ok"], 100)
        self.assertFalse(ship_data_fresh(snapshot["ship_source_status"], 200))
        self.assertFalse(publish_ship_cycle(snapshot, [], 12, 12, 300))
        self.assertEqual(snapshot["ships"], first)
        self.assertTrue(publish_ship_cycle(snapshot, [], 0, 12, 400))
        self.assertEqual(snapshot["ships"], [])
        self.assertEqual(snapshot["ships_count"], 0)
        self.assertTrue(ship_data_fresh(snapshot["ship_source_status"], 400))

    def test_health_explicitly_marks_partial_and_complete_empty(self):
        from datetime import datetime, timezone

        snapshot = {}
        publish_ship_cycle(snapshot, [], 0, 12, 100)
        now = datetime.fromtimestamp(105, timezone.utc)
        self.assertTrue(health_report(snapshot, now)["sources"]["ships"]["fresh"])
        publish_ship_cycle(snapshot, [], 1, 12, 110)
        report = health_report(snapshot, datetime.fromtimestamp(115, timezone.utc))
        self.assertEqual(report["sources"]["ships"]["status"], "partial")
        self.assertFalse(report["sources"]["ships"]["fresh"])


class SupervisionTests(unittest.TestCase):
    def test_restart_backoff_and_no_tight_loop(self):
        delays = []
        calls = []

        def target():
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("PRIVATE")
            # unexpected return also gets supervised

        def sleep(delay):
            delays.append(delay)
            if len(delays) == 3:
                raise KeyboardInterrupt

        with self.assertLogs("osint_mundo.resilience", level="ERROR") as log:
            with self.assertRaises(KeyboardInterrupt):
                supervise("test", target, sleep=sleep, clock=Clock())
        self.assertEqual(delays, [5, 10, 20])
        self.assertNotIn("PRIVATE", "\n".join(log.output))

    def test_optional_worker_can_exit_without_restart(self):
        supervise("local_ai", lambda: None, allow_return=True,
                  sleep=lambda _: self.fail("unexpected retry"))


if __name__ == "__main__":
    unittest.main()
