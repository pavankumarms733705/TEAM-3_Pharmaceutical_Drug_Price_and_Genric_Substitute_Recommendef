"""Core OOP entities."""
from dataclasses import dataclass
from functools import total_ordering


@dataclass(frozen=True, order=True)
class ActiveIngredient:
    name: str
    strength_mg: float
    per_ml: float = 0.0          # 5.0 for "125mg/5ml", 0 for solids

    def __str__(self):
        base = f"{self.name} {self.strength_mg:g}mg"
        return f"{base}/{self.per_ml:g}ml" if self.per_ml else base


@total_ordering
class Medicine:
    """== means same composition, form and release type. < means cheaper per mg."""

    def __init__(self, name, ingredients, form, release, mrp, pack_size, brand_type, pharmacy):
        if not ingredients or mrp <= 0 or pack_size <= 0:
            raise ValueError(f"Invalid medicine record: {name}")
        self.name = name
        self.ingredients = tuple(sorted(ingredients))
        self.form, self.release = form, release
        self.mrp, self.pack_size = float(mrp), float(pack_size)
        self.brand_type, self.pharmacy = brand_type, pharmacy

    @property
    def salt_key(self):
        return f"{' + '.join(map(str, self.ingredients))} | {self.form} | {self.release}"

    @property
    def unit_price(self):        # per tablet/capsule, or per ml
        return self.mrp / self.pack_size

    @property
    def price_per_mg(self):
        mg = sum(i.strength_mg / (i.per_ml or 1) for i in self.ingredients)
        return self.unit_price / mg

    def __eq__(self, other):
        if not isinstance(other, Medicine):
            return NotImplemented
        return self.salt_key == other.salt_key

    def __lt__(self, other):
        if not isinstance(other, Medicine):
            return NotImplemented
        return self.price_per_mg < other.price_per_mg

    def __hash__(self):
        return hash(self.salt_key)

    def to_dict(self):
        return {"name": self.name, "salt_key": self.salt_key, "brand_type": self.brand_type,
                "pharmacy": self.pharmacy, "mrp": self.mrp, "pack_size": self.pack_size,
                "unit_price": round(self.unit_price, 4),
                "price_per_mg": round(self.price_per_mg, 6)}


class PharmacyCatalog:
    def __init__(self):
        self.medicines = []

    def add(self, medicine):
        self.medicines.append(medicine)

    def __len__(self):
        return len(self.medicines)

    def __iter__(self):
        return iter(self.medicines)
