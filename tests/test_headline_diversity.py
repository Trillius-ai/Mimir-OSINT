"""Headline coverage: domain diversity under the visible cap."""
import unittest
from collections import Counter

from osint_mundo.news import RSS_FEEDS, merge_news


def rows(domain, count):
    return [{"title": f"{domain} story {i}", "url": f"https://{domain}/{i}",
             "domain": domain, "collector": "rss"} for i in range(count)]


class HeadlineDiversityTests(unittest.TestCase):
    def test_cap_not_filled_by_first_domain(self):
        # Before: sequential merge gave 43/58 from one domain live.
        merged = merge_news(rows("aljazeera.com", 43) + rows("bbc.com", 15)
                            + rows("theguardian.com", 20)
                            + rows("rtp.pt", 20), [], limit=60)
        counts = Counter(r["domain"] for r in merged)
        self.assertEqual(len(merged), 60)
        self.assertEqual(len(counts), 4)
        self.assertLessEqual(max(counts.values()) / len(merged), 0.35)

    def test_feeds_cover_archive_domains(self):
        domains = {domain for _url, domain in RSS_FEEDS}
        self.assertTrue({"aljazeera.com", "bbc.com", "news.un.org",
                         "theguardian.com", "elpais.com", "rtp.pt",
                         "jornaldenegocios.pt", "ecb.europa.eu",
                         "federalreserve.gov"} <= domains)
