import tempfile
import unittest
from pathlib import Path

from pharma_recommender.web_app import PharmaWebState


class TestWebApp(unittest.TestCase):
    def test_web_state_endpoints_and_recrawl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = PharmaWebState(store_dir=Path(tmp), rate_limit_delay=0.0)

            overview = state.get_overview()
            self.assertEqual(overview["snapshot"]["version"], "v1")
            self.assertEqual(overview["metrics"]["salt_normalization_accuracy_pct"], 100.0)
            self.assertEqual(overview["metrics"]["cross_catalog_match_recall_pct"], 100.0)
            self.assertTrue(overview["metrics"]["query_latency_sla_passed"])

            rec = state.recommend("Crocin Advance Plus", top_k=5)
            self.assertEqual(rec["composition_signature"], "caffeine:30mg + paracetamol:500mg")
            self.assertGreaterEqual(len(rec["substitutes"]), 2)
            self.assertIsNotNone(rec["savings_matrix"])
            self.assertEqual(len(rec["ingredients"]), 2)

            catalog = state.list_catalog(pharmacy="JanAushadhi", kind="generic")
            self.assertGreater(catalog["total"], 10)
            self.assertTrue(all(item["is_generic"] for item in catalog["items"]))

            parsed = state.parse_composition("Acetaminophen 0.5g + Caffeine 30mg")
            self.assertEqual(parsed["composition_signature"], "caffeine:30mg + paracetamol:500mg")
            self.assertGreaterEqual(len(parsed["matching_skus"]), 3)

            refreshed = state.run_crawl()
            self.assertEqual(refreshed["snapshot"]["version"], "v2")
            self.assertEqual(len(refreshed["snapshots"]), 2)

    def test_static_web_assets_exist(self) -> None:
        web_dir = Path(__file__).resolve().parent.parent / "web"
        self.assertTrue((web_dir / "index.html").is_file())
        self.assertTrue((web_dir / "styles.css").is_file())
        self.assertTrue((web_dir / "app.js").is_file())


if __name__ == "__main__":
    unittest.main()
