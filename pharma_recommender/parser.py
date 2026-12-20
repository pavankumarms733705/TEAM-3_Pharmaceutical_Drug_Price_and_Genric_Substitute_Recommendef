"""Multi-group regex composition parser for decomposing drug salt formulas."""

from __future__ import annotations

import hashlib
import re
from typing import ClassVar

from .models import ActiveIngredient


class SaltParser:
    """Decomposes raw pharmaceutical salt composition strings into normalized profiles."""

    # Base specification pattern for single-word salt + mg dosage
    BASE_SALT_REGEX: ClassVar[re.Pattern[str]] = re.compile(
        r"([A-Za-z]+)\s*(\d+(?:\.\d+)?\s*mg)",
        re.IGNORECASE,
    )

    # Multi-group regex supporting multi-word salts, pharmacopeia tags, parentheses, and units
    MULTI_SALT_REGEX: ClassVar[re.Pattern[str]] = re.compile(
        r"(?P<salt>[A-Za-z][A-Za-z0-9\s\-]*?)\s*"
        r"(?:\b(?:IP|BP|USP)\b\.?\s*)?"
        r"\(?\s*(?P<dosage>\d+(?:\.\d+)?)\s*(?P<unit>mg|mcg|ug|gm|g|ml|iu)\b\s*\)?",
        re.IGNORECASE,
    )

    # Splitters for compound formulations before running regex if needed
    SEGMENT_SPLIT_REGEX: ClassVar[re.Pattern[str]] = re.compile(
        r"\s*(?:\+|/|&|,|\band\b|\bwith\b)\s*",
        re.IGNORECASE,
    )

    # Prefix noise like "Each tablet contains:", "Composition:", "Eq. to"
    NOISE_PREFIX_REGEX: ClassVar[re.Pattern[str]] = re.compile(
        r"^(?:composition|contains|each\s+(?:film[- ]coated\s+)?(?:tablet|capsule|strip)\s+contains)\s*[:\-]?\s*",
        re.IGNORECASE,
    )

    PHARMACOPEIA_TAG_REGEX: ClassVar[re.Pattern[str]] = re.compile(
        r"\b(?:IP|BP|USP|PH\.?\s*EUR\.?)\b",
        re.IGNORECASE,
    )

    MRP_REGEX: ClassVar[re.Pattern[str]] = re.compile(
        r"(?:₹|rs\.?|inr)?\s*(\d+(?:,\d{3})*(?:\.\d{1,2})?)",
        re.IGNORECASE,
    )

    PACK_SIZE_REGEX: ClassVar[re.Pattern[str]] = re.compile(
        r"(\d+)\s*(?:tablets?|tabs?|capsules?|caps?|units?|pcs?)",
        re.IGNORECASE,
    )

    SALT_ALIASES: ClassVar[dict[str, str]] = {
        "acetaminophen": "paracetamol",
        "amoxycillin": "amoxicillin",
        "amoxicillin trihydrate": "amoxicillin",
        "potassium clavulanate": "clavulanic acid",
        "clavulanate potassium": "clavulanic acid",
        "metformin hydrochloride": "metformin",
        "metformin hcl": "metformin",
        "atorvastatin calcium": "atorvastatin",
        "amlodipine besylate": "amlodipine",
        "telmisartan": "telmisartan",
        "omeprazole magnesium": "omeprazole",
        "pantoprazole sodium": "pantoprazole",
        "domperidone maleate": "domperidone",
        "cetirizine dihydrochloride": "cetirizine",
        "cetirizine hydrochloride": "cetirizine",
        "cetirizine hcl": "cetirizine",
        "levocetirizine dihydrochloride": "levocetirizine",
        "levocetirizine hcl": "levocetirizine",
        "montelukast sodium": "montelukast",
        "azithromycin dihydrate": "azithromycin",
        "losartan potassium": "losartan",
        "glimepiride": "glimepiride",
        "diclofenac sodium": "diclofenac",
        "diclofenac potassium": "diclofenac",
        "cholecalciferol": "vitamin d3",
        "cyanocobalamin": "vitamin b12",
        "methylcobalamin": "mecobalamin",
        "levothyroxine sodium": "levothyroxine",
        "rosuvastatin calcium": "rosuvastatin",
        "rabeprazole sodium": "rabeprazole",
        "pioglitazone hydrochloride": "pioglitazone",
        "pioglitazone hcl": "pioglitazone",
        "metamizole sodium": "metamizole",
        "dipyrone": "metamizole",
        "analgin": "metamizole",
    }

    @classmethod
    def normalize_salt_name(cls, raw_name: str) -> str:
        """Normalize whitespace, strip pharmacopeia tags, and resolve canonical aliases."""
        cleaned = cls.PHARMACOPEIA_TAG_REGEX.sub("", raw_name)
        cleaned = re.sub(r"[^A-Za-z0-9\s\-]", " ", cleaned)
        cleaned = " ".join(cleaned.strip().lower().split())
        return cls.SALT_ALIASES.get(cleaned, cleaned)

    @classmethod
    def parse(cls, raw_composition: str) -> tuple[ActiveIngredient, ...]:
        """Parse a raw composition string into a canonically sorted tuple of ActiveIngredients."""
        if not raw_composition or not raw_composition.strip():
            return ()

        text = cls.NOISE_PREFIX_REGEX.sub("", raw_composition.strip())
        segments = cls.SEGMENT_SPLIT_REGEX.split(text)

        ingredients: list[ActiveIngredient] = []
        for segment in segments:
            seg = segment.strip()
            if not seg:
                continue
            for match in cls.MULTI_SALT_REGEX.finditer(seg):
                raw_salt = match.group("salt")
                salt_name = cls.normalize_salt_name(raw_salt)
                if not salt_name:
                    continue
                dosage = float(match.group("dosage"))
                unit = match.group("unit").lower()
                ingredients.append(
                    ActiveIngredient(name=salt_name, dosage=dosage, unit=unit)
                )

        # Deduplicate identical parsed entries if repeated in noisy text, then sort canonically
        unique_sorted = tuple(sorted(set(ingredients)))
        return unique_sorted

    @classmethod
    def parse_to_signature(cls, raw_composition: str) -> str:
        """Return canonical signature string for a raw composition."""
        parsed = cls.parse(raw_composition)
        return " + ".join(ing.canonical_label for ing in parsed)

    @classmethod
    def parse_to_hash(cls, raw_composition: str) -> str:
        """Return deterministic 12-char SHA-256 salt hash for a raw composition."""
        sig = cls.parse_to_signature(raw_composition)
        if not sig:
            return ""
        return hashlib.sha256(sig.encode("utf-8")).hexdigest()[:12]

    @classmethod
    def parse_mrp(cls, mrp_text: str) -> float:
        """Extract numeric price from currency strings like 'MRP ₹145.50' or 'Rs. 42'."""
        match = cls.MRP_REGEX.search(mrp_text)
        if not match:
            raise ValueError(f"Could not parse MRP from {mrp_text!r}")
        return float(match.group(1).replace(",", ""))

    @classmethod
    def parse_pack_size(cls, pack_text: str, default: int = 1) -> int:
        """Extract tablet/capsule count from pack descriptions like 'Strip of 10 tablets'."""
        match = cls.PACK_SIZE_REGEX.search(pack_text)
        return int(match.group(1)) if match else default
