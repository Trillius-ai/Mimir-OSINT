"""Offline fixtures for Portugal local-context Eurostat series."""
import unittest

from osint_mundo.local_context import SERIES, parse_series, series_url


def cube(dataset, periods, values):
    filters = SERIES[dataset][0]
    codes = {k: [v] for k, v in filters.items()}
    codes.update(geo=["PT"], time=periods)
    ids = ["time", "geo", *filters]
    return {"id": ids, "size": [len(codes[k]) for k in ids],
            "dimension": {k: {"category": {"index": {x: i for i, x in enumerate(codes[k])}}}
                          for k in ids},
            "value": {str(i): v for i, v in enumerate(values) if v is not None},
            "status": {str(len(values) - 1): "p"}}


class LocalContextTests(unittest.TestCase):
    def test_hicp_latest_and_previous(self):
        rows = parse_series(cube("prc_hicp_minr", ["2026-10", "2026-11"], [3.9, 3.4]),
                            "prc_hicp_minr")
        self.assertEqual(rows[0]["value"], 3.4)
        self.assertEqual(rows[0]["period"], "2026-11")
        self.assertEqual(rows[0]["previous_value"], 3.9)
        self.assertEqual(rows[0]["flag"], "p")
        self.assertIn("coicop18=TOTAL", series_url("prc_hicp_minr"))

    def test_immigration_flow_and_population(self):
        imm = parse_series(cube("migr_imm1ctz", ["2023", "2024"], [461751, 394904]),
                           "migr_imm1ctz")[0]
        pop = parse_series(cube("demo_pjan", ["2025"], [11387222]), "demo_pjan")[0]
        self.assertEqual(imm["previous_value"], 461751)
        self.assertAlmostEqual(imm["value"] / pop["value"] * 100, 3.47, places=2)

    def test_missing_latest_falls_back_not_zero(self):
        rows = parse_series(cube("une_rt_m", ["2026-09", "2026-10"], [5.9, None]),
                            "une_rt_m")
        self.assertEqual(rows[0]["period"], "2026-09")
        self.assertEqual(rows[0]["value"], 5.9)

    def test_reject_wrong_slice(self):
        data = cube("prc_hpi_q", ["2026-Q2"], [16.5])
        data["dimension"]["purchase"]["category"]["index"] = {"DW_NEW": 0}
        with self.assertRaises(ValueError):
            parse_series(data, "prc_hpi_q")
