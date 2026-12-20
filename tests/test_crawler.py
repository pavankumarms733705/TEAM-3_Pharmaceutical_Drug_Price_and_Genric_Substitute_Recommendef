import unittest

from pharma_recommender.crawler import (
    MockPharmacyServer,
    build_benchmark_catalog_specs,
)


class TestCrawler(unittest.TestCase):
    def test_multi_pharmacy_pagination_and_429_retry(self) -> None:
        expected_specs = build_benchmark_catalog_specs()
        expected_counts = {
            "MedMart": sum(1 for s in expected_specs if s.pharmacy_name == "MedMart"),
            "CarePlus": sum(1 for s in expected_specs if s.pharmacy_name == "CarePlus"),
            "JanAushadhi": sum(1 for s in expected_specs if s.pharmacy_name == "JanAushadhi"),
        }

        with MockPharmacyServer(page_size=6, simulate_429=True, in_memory=True) as server:
            mm, cp, ja = server.build_scrapers(rate_limit_delay=0.01)

            try:
                cat_mm = mm.crawl()
                cat_cp = cp.crawl()
                cat_ja = ja.crawl()
            finally:
                mm.close()
                cp.close()
                ja.close()

        self.assertEqual(len(cat_mm), expected_counts["MedMart"])
        self.assertEqual(len(cat_cp), expected_counts["CarePlus"])
        self.assertEqual(len(cat_ja), expected_counts["JanAushadhi"])

        # CarePlus page 2 simulated an HTTP 429 once; verify retry occurred and succeeded
        self.assertEqual(cp.crawl_stats["retries_triggered"], 1)
        self.assertGreater(mm.crawl_stats["pages_fetched"], 1)
        self.assertGreater(ja.crawl_stats["rate_limit_waits"], 0)


if __name__ == "__main__":
    unittest.main()
