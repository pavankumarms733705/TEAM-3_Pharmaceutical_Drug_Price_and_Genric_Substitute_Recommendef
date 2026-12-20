"""Domain models for pharmaceutical entities with custom dunder comparison methods."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from typing import Any, Iterable, Iterator

import pandas as pd

_UNIT_TO_MG_FACTOR: dict[str, float] = {
    "mg": 1.0,
    "g": 1000.0,
    "gm": 1000.0,
    "mcg": 0.001,
    "ug": 0.001,
}


def _normalize_whitespace(text: str) -> str:
    return " ".join(text.strip().split())


@dataclass(frozen=False)
class ActiveIngredient:
    """Represents a single normalized chemical salt and its dosage."""

    name: str
    dosage: float
    unit: str = "mg"

    def __post_init__(self) -> None:
        cleaned_name = _normalize_whitespace(self.name).lower()
        if not cleaned_name:
            raise ValueError("ActiveIngredient name cannot be empty.")
        self.name = cleaned_name

        cleaned_unit = self.unit.strip().lower()
        if cleaned_unit in _UNIT_TO_MG_FACTOR:
            factor = _UNIT_TO_MG_FACTOR[cleaned_unit]
            self.dosage_mg = round(float(self.dosage) * factor, 6)
            self.unit = "mg"
        else:
            self.dosage_mg = round(float(self.dosage), 6)
            self.unit = cleaned_unit
        self.dosage = self.dosage_mg

    @property
    def canonical_label(self) -> str:
        """Canonical string representation such as 'paracetamol:500mg'."""
        qty = int(self.dosage_mg) if self.dosage_mg.is_integer() else self.dosage_mg
        return f"{self.name}:{qty}{self.unit}"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, ActiveIngredient):
            return NotImplemented
        return (
            self.name == other.name
            and self.unit == other.unit
            and math.isclose(self.dosage_mg, other.dosage_mg, rel_tol=1e-6, abs_tol=1e-6)
        )

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, ActiveIngredient):
            return NotImplemented
        return (self.name, self.unit, self.dosage_mg) < (
            other.name,
            other.unit,
            other.dosage_mg,
        )

    def __hash__(self) -> int:
        return hash((self.name, self.unit, round(self.dosage_mg, 6)))

    def __repr__(self) -> str:
        qty = int(self.dosage_mg) if self.dosage_mg.is_integer() else self.dosage_mg
        return f"ActiveIngredient(name={self.name!r}, dosage={qty}, unit={self.unit!r})"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "dosage_mg": self.dosage_mg,
            "unit": self.unit,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ActiveIngredient:
        return cls(
            name=str(data["name"]),
            dosage=float(data.get("dosage_mg", data.get("dosage", 0.0))),
            unit=str(data.get("unit", "mg")),
        )


@dataclass
class Medicine:
    """Represents a medicine SKU with normalized active ingredients and pricing."""

    sku_id: str
    brand_name: str
    pharmacy_name: str
    raw_composition: str
    ingredients: tuple[ActiveIngredient, ...] | list[ActiveIngredient]
    mrp: float
    pack_size: int = 1
    therapeutic_class: str = "General"
    is_generic: bool = False
    url: str = ""

    def __post_init__(self) -> None:
        self.sku_id = self.sku_id.strip()
        self.brand_name = _normalize_whitespace(self.brand_name)
        self.pharmacy_name = _normalize_whitespace(self.pharmacy_name)
        self.raw_composition = _normalize_whitespace(self.raw_composition)
        self.mrp = round(float(self.mrp), 4)
        self.pack_size = max(1, int(self.pack_size))
        self.therapeutic_class = _normalize_whitespace(self.therapeutic_class) or "General"
        self.ingredients = tuple(sorted(self.ingredients))

    @property
    def unit_price(self) -> float:
        """Price per single tablet/unit."""
        return round(self.mrp / self.pack_size, 6)

    @property
    def total_active_mg(self) -> float:
        """Sum of normalized active ingredient dosages."""
        return round(sum(ing.dosage_mg for ing in self.ingredients), 6)

    @property
    def price_per_mg(self) -> float:
        """Unit price divided by total active dosage in mg."""
        total_mg = self.total_active_mg
        if total_mg <= 0:
            return 0.0
        return round(self.unit_price / total_mg, 6)

    @property
    def composition_signature(self) -> str:
        """Order-independent canonical chemical signature."""
        if not self.ingredients:
            return ""
        return " + ".join(ing.canonical_label for ing in self.ingredients)

    @property
    def salt_hash(self) -> str:
        """Deterministic 12-char hash of the normalized molecular profile."""
        sig = self.composition_signature
        if not sig:
            return ""
        return hashlib.sha256(sig.encode("utf-8")).hexdigest()[:12]

    def __eq__(self, other: object) -> bool:
        """Two medicines are equivalent if their normalized salt profiles match exactly."""
        if not isinstance(other, Medicine):
            return NotImplemented
        if not self.ingredients or not other.ingredients:
            return False
        return self.ingredients == other.ingredients

    def __lt__(self, other: object) -> bool:
        """Compare medicines primarily by price_per_mg, then unit_price, then brand."""
        if not isinstance(other, Medicine):
            return NotImplemented
        return (self.price_per_mg, self.unit_price, self.mrp, self.brand_name.lower()) < (
            other.price_per_mg,
            other.unit_price,
            other.mrp,
            other.brand_name.lower(),
        )

    def __hash__(self) -> int:
        return hash(self.ingredients)

    def to_dict(self) -> dict[str, Any]:
        return {
            "sku_id": self.sku_id,
            "brand_name": self.brand_name,
            "pharmacy_name": self.pharmacy_name,
            "raw_composition": self.raw_composition,
            "ingredients": [ing.to_dict() for ing in self.ingredients],
            "composition_signature": self.composition_signature,
            "salt_hash": self.salt_hash,
            "mrp": self.mrp,
            "pack_size": self.pack_size,
            "unit_price": self.unit_price,
            "total_active_mg": self.total_active_mg,
            "price_per_mg": self.price_per_mg,
            "therapeutic_class": self.therapeutic_class,
            "is_generic": self.is_generic,
            "url": self.url,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Medicine:
        ingredients = tuple(
            ActiveIngredient.from_dict(item) for item in data.get("ingredients", [])
        )
        return cls(
            sku_id=str(data["sku_id"]),
            brand_name=str(data["brand_name"]),
            pharmacy_name=str(data["pharmacy_name"]),
            raw_composition=str(data["raw_composition"]),
            ingredients=ingredients,
            mrp=float(data["mrp"]),
            pack_size=int(data.get("pack_size", 1)),
            therapeutic_class=str(data.get("therapeutic_class", "General")),
            is_generic=bool(data.get("is_generic", False)),
            url=str(data.get("url", "")),
        )


@dataclass
class PharmacyCatalog:
    """Container for medicines scraped from a single online pharmacy."""

    pharmacy_name: str
    medicines: list[Medicine] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.pharmacy_name = _normalize_whitespace(self.pharmacy_name)

    def add_medicine(self, medicine: Medicine) -> None:
        self.medicines.append(medicine)

    def extend(self, medicines: Iterable[Medicine]) -> None:
        self.medicines.extend(medicines)

    @property
    def mean_price_per_mg(self) -> float:
        valid = [m.price_per_mg for m in self.medicines if m.price_per_mg > 0]
        if not valid:
            return 0.0
        return round(sum(valid) / len(valid), 6)

    @property
    def unique_salt_hashes(self) -> set[str]:
        return {m.salt_hash for m in self.medicines if m.salt_hash}

    def find_equivalents(self, target: Medicine) -> list[Medicine]:
        """Return all medicines matching target's composition via __eq__, sorted via __lt__."""
        return sorted(med for med in self.medicines if med == target)

    def cheapest_equivalent(self, target: Medicine) -> Medicine | None:
        matches = [med for med in self.medicines if med == target]
        return min(matches) if matches else None

    def to_dataframe(self) -> pd.DataFrame:
        if not self.medicines:
            return pd.DataFrame(
                columns=[
                    "sku_id",
                    "brand_name",
                    "pharmacy_name",
                    "raw_composition",
                    "composition_signature",
                    "salt_hash",
                    "mrp",
                    "pack_size",
                    "unit_price",
                    "total_active_mg",
                    "price_per_mg",
                    "therapeutic_class",
                    "is_generic",
                    "url",
                ]
            )
        rows = [
            {k: v for k, v in med.to_dict().items() if k != "ingredients"}
            for med in self.medicines
        ]
        return pd.DataFrame(rows)

    def __len__(self) -> int:
        return len(self.medicines)

    def __iter__(self) -> Iterator[Medicine]:
        return iter(self.medicines)

    def __getitem__(self, index: int) -> Medicine:
        return self.medicines[index]

    def __contains__(self, item: object) -> bool:
        if isinstance(item, Medicine):
            return any(med == item for med in self.medicines)
        return False

    def __eq__(self, other: object) -> bool:
        """Compare catalogs by their set of canonical salt profiles."""
        if not isinstance(other, PharmacyCatalog):
            return NotImplemented
        return self.unique_salt_hashes == other.unique_salt_hashes

    def __lt__(self, other: object) -> bool:
        """Rank catalogs by average price_per_mg (lower is more affordable)."""
        if not isinstance(other, PharmacyCatalog):
            return NotImplemented
        return (self.mean_price_per_mg, len(self.medicines)) < (
            other.mean_price_per_mg,
            len(other.medicines),
        )
