import unittest

from pharma_recommender.models import ActiveIngredient
from pharma_recommender.parser import SaltParser


class TestSaltParser(unittest.TestCase):
    def test_base_and_multi_salt_parsing(self) -> None:
        parsed = SaltParser.parse("Paracetamol 500mg + Caffeine 30mg")
        self.assertEqual(
            parsed,
            (
                ActiveIngredient("caffeine", 30, "mg"),
                ActiveIngredient("paracetamol", 500, "mg"),
            ),
        )

    def test_aliases_parentheses_and_pharmacopeia_tags(self) -> None:
        p1 = SaltParser.parse("Amoxicillin Trihydrate 500mg + Potassium Clavulanate 125mg")
        p2 = SaltParser.parse("Amoxycillin IP (500 mg) / Clavulanate Potassium (125 mg)")
        self.assertEqual(p1, p2)
        self.assertEqual(
            SaltParser.parse_to_signature("Acetaminophen IP 650 mg"),
            "paracetamol:650mg",
        )

    def test_microgram_and_gram_conversions(self) -> None:
        mcg = SaltParser.parse("Levothyroxine Sodium 50mcg")
        mg = SaltParser.parse("Levothyroxine 0.05mg")
        self.assertEqual(mcg, mg)

        g_parsed = SaltParser.parse("Paracetamol 0.5g")
        mg_parsed = SaltParser.parse("Paracetamol 500mg")
        self.assertEqual(g_parsed, mg_parsed)

    def test_mrp_and_pack_size_helpers(self) -> None:
        self.assertEqual(SaltParser.parse_mrp("MRP ₹1,245.50"), 1245.50)
        self.assertEqual(SaltParser.parse_mrp("INR 32.00"), 32.0)
        self.assertEqual(SaltParser.parse_pack_size("Strip of 15 tablets"), 15)
        self.assertEqual(SaltParser.parse_pack_size("10 tabs"), 10)


if __name__ == "__main__":
    unittest.main()
