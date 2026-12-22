"""Phase 10: verifiable local AI provenance and deterministic validation."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from osint_mundo import intelligence
from osint_mundo.credibility import score_news


def row(title, domain="bbc.com"):
    return {"title": title, "domain": domain, "url": f"https://{domain}/story"}


class Reply:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size):
        return json.dumps(self.payload).encode()


class GroundingTests(unittest.TestCase):
    def setUp(self):
        self.news = score_news([row("Inflation rises 1,5% as markets fall 200 points")])
        self.items = intelligence.evidence_items(self.news)

    def raw(self, claim):
        return json.dumps({"claims": [{"text": claim, "refs": [1]}],
                           "uncertainties": [{"text": "Não confirmado.", "refs": [1]}]})

    def test_list_boundaries_and_reported_failure(self):
        for claims, uncertainties in [(1, 1), (5, 5), (0, 1), (1, 0), (6, 1), (1, 6), (14, 0)]:
            with self.subTest(claims=claims, uncertainties=uncertainties):
                data = json.loads(self.raw("Inflação sobe."))
                data["claims"] *= claims
                data["uncertainties"] *= uncertainties
                if 1 <= claims <= 5 and 1 <= uncertainties <= 5:
                    self.assertEqual(intelligence._validate(json.dumps(data), self.items), data)
                else:
                    with self.assertRaisesRegex(ValueError, "invalid analysis list"):
                        intelligence._validate(json.dumps(data), self.items)

    def test_grounded_numbers_pass_across_decimal_formats(self):
        data = intelligence._validate(self.raw("Inflação sobe 1.50% e mercados caem 200 pontos."), self.items)
        self.assertEqual(len(data["claims"]), 1)

    def test_ungrounded_number_rejected(self):
        with self.assertRaises(ValueError):
            intelligence._validate(self.raw("Inflação sobe 9,9%."), self.items)

    def test_url_in_claim_rejected(self):
        with self.assertRaises(ValueError):
            intelligence._validate(self.raw("Ver https://example.com para detalhes."), self.items)

    def test_validation_report_is_deterministic_and_not_factual(self):
        data = intelligence._validate(self.raw("Inflação sobe 1,5%."), self.items)
        report = intelligence.validation_report(data, self.items)
        self.assertEqual(report["citation_coverage"], 1.0)
        self.assertFalse(report["factual_verification"])
        self.assertIn("numbers_grounded_in_cited_headlines", report["checks"])


class ProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.news = score_news([row("Markets decline after inflation report")])

    def analyse_with(self, replies):
        with patch.object(intelligence.urllib.request, "build_opener") as opener:
            opener.return_value.open.side_effect = replies
            return intelligence.analyse(self.news, "http://ollama:11434", "local-model")

    def test_ollama_request_declares_both_list_limits(self):
        output = {"claims": [{"text": "Mercados em queda.", "refs": [1]}],
                  "uncertainties": [{"text": "A causa não está confirmada.", "refs": [1]}]}
        with patch.object(intelligence.urllib.request, "build_opener") as opener:
            opener.return_value.open.side_effect = [
                Reply({"models": []}), Reply({"done": True, "response": json.dumps(output)})]
            result = intelligence.analyse(self.news, "http://ollama:11434", "local-model")
            body = json.loads(opener.return_value.open.call_args.args[0].data)
        self.assertEqual(result["status"], "experimental")
        for key in ("claims", "uncertainties"):
            schema = body["format"]["properties"][key]
            self.assertEqual((schema["minItems"], schema["maxItems"]), (1, 5))
            self.assertIn("1 to 5 " + key, body["system"])

    def test_provenance_hashes_digest_and_eval_counts(self):
        output = {"claims": [{"text": "Alegação.", "refs": [1]}],
                  "uncertainties": [{"text": "Incerto.", "refs": [1]}]}
        digest = "a" * 64
        result = self.analyse_with([
            Reply({"models": [{"name": "local-model", "digest": digest}]}),
            Reply({"done": True, "response": json.dumps(output),
                   "eval_count": 42, "prompt_eval_count": 17}),
        ])
        prov = result["provenance"]
        self.assertEqual(prov["provider"], "ollama")
        self.assertEqual(prov["model_digest"], digest)
        self.assertEqual(prov["evidence_sha256"], result["evidence_key"])
        self.assertEqual(len(prov["prompt_sha256"]), 64)
        self.assertEqual(len(prov["response_sha256"]), 64)
        self.assertEqual((prov["eval_count"], prov["prompt_eval_count"]), (42, 17))
        self.assertEqual(prov["validation"]["claims"], 1)

    def test_missing_digest_never_blocks_synthesis(self):
        output = {"claims": [{"text": "Alegação.", "refs": [1]}],
                  "uncertainties": [{"text": "Incerto.", "refs": [1]}]}
        result = self.analyse_with([
            Reply({"models": []}),
            Reply({"done": True, "response": json.dumps(output)}),
        ])
        self.assertEqual(result["status"], "experimental")
        self.assertIsNone(result["provenance"]["model_digest"])

    def test_deterministic_fallback_provenance(self):
        result = intelligence.fallback(intelligence.evidence_items(self.news))
        self.assertEqual(result["provenance"]["provider"], "deterministic")
        self.assertIsNone(result["provenance"]["validation"])

    def test_failure_records_type_without_model_text(self):
        snapshot = {"news": self.news}
        with patch.object(intelligence, "state", snapshot), \
                patch.object(intelligence, "analyse", side_effect=ValueError("secret text")):
            intelligence.refresh_intelligence("http://local", "model", None)
        prov = snapshot["intelligence"]["provenance"]
        self.assertEqual(prov["failure_type"], "ValueError")
        self.assertNotIn("secret", json.dumps(snapshot["intelligence"]))


class ComposeProfileTests(unittest.TestCase):
    def test_ollama_profile_publishes_no_ports(self):
        compose = (Path(__file__).parent.parent / "compose.yaml").read_text()
        ollama = compose.split("  ollama:", 1)[1]
        self.assertIn('profiles: ["ia-local"]', ollama)
        self.assertNotIn("ports:", ollama)


if __name__ == "__main__":
    unittest.main()
