"""Multi-group regex that turns a composition string into ActiveIngredient objects."""
import re
from models import ActiveIngredient


class SaltParser:
    PART = re.compile(
        r"^\s*(?P<name>[A-Za-z][A-Za-z\- ]*?)\s*\(?\s*"
        r"(?P<dose>\d+(?:\.\d+)?)\s*(?P<unit>mcg|mg|g)"
        r"(?:\s*/\s*(?P<per>\d+(?:\.\d+)?)?\s*ml)?\s*\)?\s*$", re.IGNORECASE)
    TO_MG = {"mcg": 0.001, "mg": 1.0, "g": 1000.0}
    ALIASES = {"acetaminophen": "Paracetamol", "amoxycillin": "Amoxicillin"}

    def parse(self, text):
        """Return a list of ingredients. Raise ValueError rather than guess."""
        result = []
        for part in text.split("+"):
            m = self.PART.match(part)
            if not m:
                raise ValueError(f"Cannot parse: {text!r}")
            name = " ".join(m["name"].split()).lower()
            name = self.ALIASES.get(name, name.title())
            per_ml = float(m["per"] or 1) if "/" in part else 0.0
            mg = round(float(m["dose"]) * self.TO_MG[m["unit"].lower()], 6)
            result.append(ActiveIngredient(name, mg, per_ml))
        return result
