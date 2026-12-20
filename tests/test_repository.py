import sqlite3
import tempfile
import unittest
from pathlib import Path

from pharma_recommender.models import ActiveIngredient, Medicine, PharmacyCatalog
from pharma_recommender.repository import DrugMasterStore


class TestRepository(unittest.TestCase):
    def test_versioned_json_csv_snapshots_and_diff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = DrugMasterStore(Path(tmp))
            ings = [ActiveIngredient("Paracetamol", 500, "mg")]
            pio_ings = [ActiveIngredient("Pioglitazone", 15, "mg")]

            cat_v1 = PharmacyCatalog(
                "MedMart",
                [
                    Medicine("MM-1", "BrandX", "MedMart", "Paracetamol 500mg", ings, 40.0, 10),
                    Medicine("MM-2", "Pioz 15", "MedMart", "Pioglitazone 15mg", pio_ings, 78.0, 15),
                ],
            )
            info_v1 = store.save_snapshot([cat_v1])
            self.assertEqual(info_v1.version, "v1")
            self.assertTrue(Path(info_v1.json_path).exists())
            self.assertTrue(Path(info_v1.csv_path).exists())
            self.assertTrue(Path(info_v1.db_path).exists())

            cat_v2 = PharmacyCatalog(
                "MedMart",
                [
                    Medicine("MM-1", "BrandX", "MedMart", "Paracetamol 500mg", ings, 45.0, 10),
                    Medicine("MM-2", "Pioz 15", "MedMart", "Pioglitazone 15mg", pio_ings, 78.0, 15),
                ],
            )
            info_v2 = store.save_snapshot([cat_v2])
            self.assertEqual(info_v2.version, "v2")

            df_v2, meds_v2 = store.load_snapshot()
            self.assertEqual(len(df_v2), 2)
            self.assertEqual(len(meds_v2), 2)
            self.assertEqual(meds_v2[0].mrp, 45.0)
            self.assertIn("banned_countries", df_v2.columns)
            pio_row = df_v2[df_v2["brand_name"] == "Pioz 15"].iloc[0]
            self.assertIn("France", str(pio_row["banned_countries"]))

            # Verify SQLite database tables store banned medicines and country statuses
            with sqlite3.connect(info_v2.db_path) as conn:
                banned_rows = conn.execute(
                    "SELECT brand_name, country, status FROM medicine_country_status "
                    "WHERE version = 'v2' AND status = 'banned'"
                ).fetchall()
                self.assertTrue(any(r[0] == "Pioz 15" and r[1] == "France" for r in banned_rows))
                ref_count = conn.execute(
                    "SELECT COUNT(*) FROM banned_reference_drugs"
                ).fetchone()[0]
                self.assertGreaterEqual(ref_count, 7)

            diff = store.diff_versions("v1", "v2")
            brandx_delta = float(diff[diff["sku_id"] == "MM-1"]["mrp_delta"].iloc[0])
            self.assertEqual(brandx_delta, 5.0)
            self.assertEqual(len(store.list_versions()), 2)


if __name__ == "__main__":
    unittest.main()
