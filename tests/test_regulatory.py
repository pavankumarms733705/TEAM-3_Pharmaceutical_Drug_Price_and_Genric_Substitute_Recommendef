import tempfile
import unittest
from pathlib import Path

from pharma_recommender.regulatory import RegulatoryRegistry
from pharma_recommender.web_app import PharmaWebState


class TestRegulatory(unittest.TestCase):
    def test_mixed_restricted_and_widely_banned_drugs(self) -> None:
        # Nimesulide: banned in US/UK/Canada/Australia, restricted in India, approved in Italy/Brazil
        nim = RegulatoryRegistry.search("Nimesulide")
        self.assertEqual(nim["overall_status"], "Mixed / Restricted")
        banned_countries = {e["country"] for e in nim["banned_or_restricted"]}
        approved_countries = {e["country"] for e in nim["approved"]}
        self.assertIn("United States", banned_countries)
        self.assertIn("United Kingdom", banned_countries)
        self.assertIn("Italy", approved_countries)

        # Vioxx -> Rofecoxib: widely banned
        vioxx = RegulatoryRegistry.search("Vioxx")
        self.assertEqual(vioxx["overall_status"], "Widely Banned")
        self.assertEqual(len(vioxx["approved"]), 0)
        self.assertGreaterEqual(len(vioxx["banned_or_restricted"]), 5)

        # Paracetamol: approved globally
        para = RegulatoryRegistry.search("Paracetamol 500mg")
        self.assertEqual(para["overall_status"], "Approved Globally")
        self.assertEqual(len(para["banned_or_restricted"]), 0)

    def test_web_state_regulatory_integration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = PharmaWebState(store_dir=Path(tmp), rate_limit_delay=0.0)
            rec = state.recommend("Pan-D", top_k=5)
            self.assertIn("regulatory_status", rec)
            self.assertEqual(rec["regulatory_status"]["overall_status"], "Mixed / Restricted")
            self.assertIn("domperidone", rec["regulatory_status"]["ingredients_checked"])

            reg_nise = state.get_regulatory("Nise")
            self.assertIn("nimesulide", reg_nise["ingredients_checked"])

            notable = state.list_notable_regulatory()["notable"]
            self.assertGreaterEqual(len(notable), 7)

            # Verify Pioglitazone (banned in France & Germany) and Nimesulide are in the catalog
            rec_pioz = state.recommend("Pioz 15", top_k=5)
            self.assertEqual(rec_pioz["composition_signature"], "pioglitazone:15mg")
            self.assertGreaterEqual(len(rec_pioz["substitutes"]), 2)
            pioz_banned = {
                e["country"]
                for e in rec_pioz["regulatory_status"]["banned_or_restricted"]
                if e["status"] == "banned"
            }
            self.assertIn("France", pioz_banned)

            rec_nise = state.recommend("Nise 100", top_k=5)
            self.assertEqual(rec_nise["composition_signature"], "nimesulide:100mg")
            self.assertGreaterEqual(len(rec_nise["substitutes"]), 2)
            self.assertEqual(rec_nise["regulatory_status"]["overall_status"], "Mixed / Restricted")


if __name__ == "__main__":
    unittest.main()
