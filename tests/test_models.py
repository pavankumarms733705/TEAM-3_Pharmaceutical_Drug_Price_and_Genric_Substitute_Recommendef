import unittest

from pharma_recommender.models import ActiveIngredient, Medicine, PharmacyCatalog


class TestModels(unittest.TestCase):
    def test_active_ingredient_unit_normalization_and_equality(self) -> None:
        a1 = ActiveIngredient("Levothyroxine", 50, "mcg")
        a2 = ActiveIngredient(" levothyroxine ", 0.05, "mg")
        a3 = ActiveIngredient("Paracetamol", 0.5, "g")
        a4 = ActiveIngredient("Paracetamol", 500, "mg")

        self.assertEqual(a1, a2)
        self.assertEqual(a3, a4)
        self.assertEqual(hash(a1), hash(a2))
        self.assertLess(a1, a3)  # 'levothyroxine' < 'paracetamol'

    def test_medicine_order_independent_eq_and_price_lt(self) -> None:
        branded = Medicine(
            sku_id="MM-001",
            brand_name="Crocin Advance Plus",
            pharmacy_name="MedMart",
            raw_composition="Paracetamol 500mg + Caffeine 30mg",
            ingredients=[
                ActiveIngredient("Paracetamol", 500, "mg"),
                ActiveIngredient("Caffeine", 30, "mg"),
            ],
            mrp=48.0,
            pack_size=10,
            is_generic=False,
        )
        generic = Medicine(
            sku_id="JA-001",
            brand_name="JA Paracetamol-Caffeine",
            pharmacy_name="JanAushadhi",
            raw_composition="Caffeine 30mg + Paracetamol 500mg",
            ingredients=[
                ActiveIngredient("Caffeine", 30, "mg"),
                ActiveIngredient("Paracetamol", 500, "mg"),
            ],
            mrp=11.0,
            pack_size=10,
            is_generic=True,
        )
        different = Medicine(
            sku_id="MM-003",
            brand_name="Dolo 650",
            pharmacy_name="MedMart",
            raw_composition="Paracetamol 650mg",
            ingredients=[ActiveIngredient("Paracetamol", 650, "mg")],
            mrp=34.0,
            pack_size=15,
            is_generic=False,
        )

        # __eq__ checks chemical composition equivalence regardless of salt order
        self.assertEqual(branded, generic)
        self.assertEqual(branded.salt_hash, generic.salt_hash)
        self.assertNotEqual(branded, different)

        # __lt__ orders cheaper price_per_mg first
        self.assertLess(generic, branded)
        self.assertEqual(min([branded, generic]), generic)

    def test_pharmacy_catalog_dunder_methods(self) -> None:
        para_500 = [ActiveIngredient("Paracetamol", 500, "mg")]
        med_expensive = Medicine("B1", "BrandA", "PharmA", "Paracetamol 500mg", para_500, 50.0, 10)
        med_cheap = Medicine("G1", "GenB", "PharmB", "Paracetamol 500mg", para_500, 10.0, 10, is_generic=True)

        cat_a = PharmacyCatalog("PharmA", [med_expensive])
        cat_b = PharmacyCatalog("PharmB", [med_cheap])

        self.assertEqual(len(cat_a), 1)
        self.assertIn(med_cheap, cat_a)  # matches by Medicine.__eq__ composition
        self.assertEqual(cat_a, cat_b)     # same set of canonical compositions
        self.assertLess(cat_b, cat_a)      # PharmB has lower mean price_per_mg
        self.assertEqual(cat_a.cheapest_equivalent(med_cheap), med_expensive)


if __name__ == "__main__":
    unittest.main()
