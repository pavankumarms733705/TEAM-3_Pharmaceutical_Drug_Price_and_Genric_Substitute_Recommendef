import unittest

import numpy as np

from pharma_recommender.crawler import MockPharmacyServer
from pharma_recommender.engine import SubstitutionEngine
from pharma_recommender.metrics import EvaluationSuite


class TestEngineAndMetrics(unittest.TestCase):
    def setUp(self) -> None:
        with MockPharmacyServer(page_size=6, simulate_429=False, in_memory=True) as server:
            scrapers = server.build_scrapers(rate_limit_delay=0.0)
            try:
                catalogs = [s.crawl() for s in scrapers]
            finally:
                for s in scrapers:
                    s.close()

        self.medicines = [m for cat in catalogs for m in cat]
        self.engine = SubstitutionEngine.from_medicines(self.medicines)

    def test_recommendations_and_savings_matrix(self) -> None:
        rec = self.engine.recommend_substitutes("Crocin Advance Plus", top_k=5)
        self.assertEqual(rec["composition_signature"], "caffeine:30mg + paracetamol:500mg")
        self.assertGreaterEqual(len(rec["substitutes"]), 2)
        self.assertEqual(rec["substitutes"][0]["brand_name"], "JA Paracetamol-Caffeine")
        self.assertGreater(rec["substitutes"][0]["savings_pct"], 70.0)
        self.assertLess(rec["lookup_time_ms"], 50.0)

        matrix, labels = self.engine.compute_savings_matrix(rec["salt_hash"])
        self.assertEqual(matrix.shape[0], len(labels))
        self.assertEqual(matrix.shape[1], len(labels))
        # Diagonal should be 0% savings
        self.assertTrue(np.allclose(np.diag(matrix), 0.0))

    def test_all_six_evaluation_metrics(self) -> None:
        report = EvaluationSuite(self.medicines, self.engine).evaluate(benchmark_iterations=50)
        self.assertEqual(report.salt_normalization_accuracy_pct, 100.0)
        self.assertEqual(report.cross_catalog_match_recall_pct, 100.0)
        self.assertGreater(report.average_potential_savings_pct, 60.0)
        self.assertGreater(report.unit_price_dispersion_cv_mean, 0.3)
        self.assertGreater(report.catalog_deduplication_rate_pct, 25.0)
        self.assertTrue(report.query_latency_sla_passed)
        self.assertLess(report.mean_query_lookup_time_ms, 50.0)


if __name__ == "__main__":
    unittest.main()
