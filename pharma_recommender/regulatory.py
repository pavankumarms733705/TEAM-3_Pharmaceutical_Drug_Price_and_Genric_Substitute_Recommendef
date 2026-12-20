"""Curated global regulatory status registry (countries where drugs are banned/restricted vs. used)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from .models import ActiveIngredient, Medicine
from .parser import SaltParser


@dataclass(frozen=True)
class CountryRegulatoryEntry:
    """Regulatory status of an active ingredient in a specific country/jurisdiction."""

    country: str
    authority: str
    status: str  # "banned" | "restricted" | "approved"
    reason: str = ""
    year: str = ""

    def to_dict(self, ingredient: str = "") -> dict[str, Any]:
        return {
            "ingredient": ingredient,
            "country": self.country,
            "authority": self.authority,
            "status": self.status,
            "reason": self.reason,
            "year": self.year,
        }


@dataclass(frozen=True)
class IngredientRegulatoryProfile:
    """Global regulatory profile for a canonical active pharmaceutical ingredient."""

    ingredient_name: str
    summary: str
    entries: tuple[CountryRegulatoryEntry, ...] = field(default_factory=tuple)

    @property
    def banned_or_restricted(self) -> list[CountryRegulatoryEntry]:
        return [e for e in self.entries if e.status in ("banned", "restricted")]

    @property
    def approved(self) -> list[CountryRegulatoryEntry]:
        return [e for e in self.entries if e.status == "approved"]


def _standard_global_approvals(note: str = "Approved prescription/OTC medication") -> tuple[CountryRegulatoryEntry, ...]:
    return (
        CountryRegulatoryEntry("India", "CDSCO", "approved", note),
        CountryRegulatoryEntry("United States", "US FDA", "approved", note),
        CountryRegulatoryEntry("European Union", "EMA", "approved", note),
        CountryRegulatoryEntry("United Kingdom", "MHRA", "approved", note),
        CountryRegulatoryEntry("Canada", "Health Canada", "approved", note),
        CountryRegulatoryEntry("Australia", "TGA", "approved", note),
        CountryRegulatoryEntry("Japan", "PMDA", "approved", note),
    )


_REGULATORY_PROFILES: dict[str, IngredientRegulatoryProfile] = {
    "domperidone": IngredientRegulatoryProfile(
        ingredient_name="domperidone",
        summary="Prokinetic antiemetic. Not FDA-approved in the US and restricted in EU/UK due to cardiac QT-prolongation risk; widely used in India and Asia.",
        entries=(
            CountryRegulatoryEntry("United States", "US FDA", "banned", "Not approved for human marketing; restricted investigational access only due to cardiac arrhythmia risk", "2004"),
            CountryRegulatoryEntry("European Union", "EMA", "restricted", "Restricted to low dose (max 30 mg/day) and short-term nausea/vomiting use due to cardiac risk", "2014"),
            CountryRegulatoryEntry("United Kingdom", "MHRA", "restricted", "Restricted to prescription-only; contraindicated in cardiac conditions", "2014"),
            CountryRegulatoryEntry("Canada", "Health Canada", "restricted", "Approved with boxed safety warning for serious ventricular arrhythmias", "2015"),
            CountryRegulatoryEntry("India", "CDSCO", "approved", "Widely approved (often in PPI combinations such as Pantoprazole + Domperidone)"),
            CountryRegulatoryEntry("Japan", "PMDA", "approved", "Approved prescription antiemetic"),
            CountryRegulatoryEntry("Australia", "TGA", "approved", "Approved with cardiac safety labeling"),
        ),
    ),
    "nimesulide": IngredientRegulatoryProfile(
        ingredient_name="nimesulide",
        summary="NSAID pain reliever banned/never approved in US, UK, Canada, and Australia due to severe hepatotoxicity (liver injury); still used in adults in India and parts of Europe/Latin America.",
        entries=(
            CountryRegulatoryEntry("United States", "US FDA", "banned", "Never approved for marketing due to liver toxicity concerns"),
            CountryRegulatoryEntry("United Kingdom", "MHRA", "banned", "Never authorized / withdrawn in EU member reviews"),
            CountryRegulatoryEntry("Canada", "Health Canada", "banned", "Not approved due to hepatotoxicity risk"),
            CountryRegulatoryEntry("Australia", "TGA", "banned", "Not approved / withdrawn due to liver safety concerns"),
            CountryRegulatoryEntry("Spain", "AEMPS", "banned", "Suspended/withdrawn due to severe hepatotoxicity cases", "2002"),
            CountryRegulatoryEntry("Finland", "Fimea", "banned", "Suspended due to hepatic adverse reactions", "2002"),
            CountryRegulatoryEntry("Ireland", "HPRA", "banned", "Suspended due to fulminant hepatic failure reports", "2007"),
            CountryRegulatoryEntry("India", "CDSCO", "restricted", "Banned in children under 12 years (2011); adult prescription use permitted with warnings", "2011"),
            CountryRegulatoryEntry("Italy", "AIFA", "approved", "Approved for second-line acute pain in adults (max 15 days)"),
            CountryRegulatoryEntry("Brazil", "ANVISA", "approved", "Approved prescription NSAID for adults"),
        ),
    ),
    "metamizole": IngredientRegulatoryProfile(
        ingredient_name="metamizole",
        summary="Analgesic/antipyretic (Dipyrone / Analgin) banned in the US, UK, Australia, and Japan due to agranulocytosis risk, yet widely used in Germany, Spain, Brazil, and Latin America.",
        entries=(
            CountryRegulatoryEntry("United States", "US FDA", "banned", "Withdrawn due to potentially fatal agranulocytosis", "1977"),
            CountryRegulatoryEntry("United Kingdom", "MHRA", "banned", "Banned / withdrawn due to agranulocytosis risk"),
            CountryRegulatoryEntry("Australia", "TGA", "banned", "Prohibited due to blood dyscrasia / agranulocytosis"),
            CountryRegulatoryEntry("Sweden", "MPA", "banned", "Withdrawn due to agranulocytosis incidence", "1999"),
            CountryRegulatoryEntry("Japan", "PMDA", "banned", "Discontinued / not approved for systemic analgesic use"),
            CountryRegulatoryEntry("India", "CDSCO", "restricted", "Suspended in 2013, later permitted as prescription-only with boxed agranulocytosis warning", "2014"),
            CountryRegulatoryEntry("Germany", "BfArM", "approved", "Widely prescribed analgesic for severe/acute pain"),
            CountryRegulatoryEntry("Spain", "AEMPS", "approved", "Approved prescription analgesic (with agranulocytosis monitoring)"),
            CountryRegulatoryEntry("Brazil", "ANVISA", "approved", "Widely used OTC/prescription analgesic & antipyretic"),
        ),
    ),
    "ranitidine": IngredientRegulatoryProfile(
        ingredient_name="ranitidine",
        summary="H2-blocker withdrawn/banned across major global markets since 2019-2020 due to NDMA (probable carcinogen) impurity formation.",
        entries=(
            CountryRegulatoryEntry("United States", "US FDA", "banned", "Requested market withdrawal of all ranitidine products due to NDMA levels increasing over time", "2020"),
            CountryRegulatoryEntry("European Union", "EMA", "banned", "Suspended all ranitidine medicines across the EU due to NDMA", "2020"),
            CountryRegulatoryEntry("United Kingdom", "MHRA", "banned", "Recalled and suspended across the UK", "2020"),
            CountryRegulatoryEntry("Australia", "TGA", "banned", "Recalled and suspended due to NDMA contamination", "2020"),
            CountryRegulatoryEntry("Canada", "Health Canada", "banned", "Stopped distribution and recalled products due to NDMA", "2019"),
            CountryRegulatoryEntry("India", "CDSCO", "restricted", "Removed from National List of Essential Medicines (NLEM) after NDMA safety alerts", "2022"),
        ),
    ),
    "rofecoxib": IngredientRegulatoryProfile(
        ingredient_name="rofecoxib",
        summary="COX-2 inhibitor NSAID (Vioxx) voluntarily withdrawn and banned worldwide in 2004 due to elevated heart attack and stroke risk.",
        entries=(
            CountryRegulatoryEntry("United States", "US FDA", "banned", "Withdrawn worldwide due to myocardial infarction and stroke risk", "2004"),
            CountryRegulatoryEntry("European Union", "EMA", "banned", "Withdrawn across all EU member states", "2004"),
            CountryRegulatoryEntry("United Kingdom", "MHRA", "banned", "Withdrawn due to cardiovascular toxicity", "2004"),
            CountryRegulatoryEntry("India", "CDSCO", "banned", "Prohibited manufacture and sale across India", "2004"),
            CountryRegulatoryEntry("Australia", "TGA", "banned", "Withdrawn from Australian market", "2004"),
            CountryRegulatoryEntry("Canada", "Health Canada", "banned", "Withdrawn due to cardiovascular events", "2004"),
        ),
    ),
    "sibutramine": IngredientRegulatoryProfile(
        ingredient_name="sibutramine",
        summary="Weight-loss drug banned globally around 2010-2011 after clinical trials showed increased non-fatal heart attack and stroke risk.",
        entries=(
            CountryRegulatoryEntry("United States", "US FDA", "banned", "Withdrawn due to increased risk of heart attack and stroke", "2010"),
            CountryRegulatoryEntry("European Union", "EMA", "banned", "Marketing authorizations suspended across EU", "2010"),
            CountryRegulatoryEntry("United Kingdom", "MHRA", "banned", "Suspended following EMA cardiovascular safety review", "2010"),
            CountryRegulatoryEntry("India", "CDSCO", "banned", "Prohibited manufacture and sale", "2011"),
            CountryRegulatoryEntry("Australia", "TGA", "banned", "Withdrawn from market", "2010"),
        ),
    ),
    "phenylpropanolamine": IngredientRegulatoryProfile(
        ingredient_name="phenylpropanolamine",
        summary="Decongestant/appetite suppressant banned in the US, India, and other markets due to hemorrhagic stroke risk.",
        entries=(
            CountryRegulatoryEntry("United States", "US FDA", "banned", "Removed from OTC/prescription products due to hemorrhagic stroke risk", "2000"),
            CountryRegulatoryEntry("India", "CDSCO", "banned", "Banned for human use due to stroke risk", "2011"),
            CountryRegulatoryEntry("Canada", "Health Canada", "banned", "Withdrawn due to hemorrhagic stroke risk", "2001"),
            CountryRegulatoryEntry("United Kingdom", "MHRA", "banned", "Withdrawn from human decongestant preparations"),
        ),
    ),
    "pioglitazone": IngredientRegulatoryProfile(
        ingredient_name="pioglitazone",
        summary="Thiazolidinedione antidiabetic suspended in France and Germany over bladder cancer concerns, but approved with monitoring in the US, UK, India, and Japan.",
        entries=(
            CountryRegulatoryEntry("France", "ANSM", "banned", "Suspended marketing authorization due to bladder cancer risk", "2011"),
            CountryRegulatoryEntry("Germany", "BfArM", "restricted", "Recommended against initiating new patients due to bladder cancer concerns", "2011"),
            CountryRegulatoryEntry("United States", "US FDA", "approved", "Approved with boxed warning (heart failure) and bladder cancer precautions"),
            CountryRegulatoryEntry("India", "CDSCO", "approved", "Briefly suspended in 2013, restored with boxed warning on bladder cancer"),
            CountryRegulatoryEntry("United Kingdom", "MHRA", "approved", "Approved with contraindication in active/prior bladder cancer"),
            CountryRegulatoryEntry("Japan", "PMDA", "approved", "Approved antidiabetic medication"),
        ),
    ),
    "paracetamol": IngredientRegulatoryProfile(
        ingredient_name="paracetamol",
        summary="Widely used analgesic/antipyretic (Acetaminophen) approved globally (WHO Essential Medicine).",
        entries=_standard_global_approvals("Approved OTC/prescription analgesic (daily max dose limits apply)"),
    ),
    "caffeine": IngredientRegulatoryProfile(
        ingredient_name="caffeine",
        summary="Adjuvant central nervous system stimulant widely approved globally in analgesic combinations.",
        entries=_standard_global_approvals("Approved adjuvant in OTC analgesic formulations"),
    ),
    "ibuprofen": IngredientRegulatoryProfile(
        ingredient_name="ibuprofen",
        summary="First-line NSAID approved worldwide (WHO Essential Medicine).",
        entries=_standard_global_approvals("Approved OTC and prescription NSAID"),
    ),
    "amoxicillin": IngredientRegulatoryProfile(
        ingredient_name="amoxicillin",
        summary="Core penicillin-class antibiotic approved globally (WHO Essential Medicine).",
        entries=_standard_global_approvals("Approved prescription beta-lactam antibiotic"),
    ),
    "clavulanic acid": IngredientRegulatoryProfile(
        ingredient_name="clavulanic acid",
        summary="Beta-lactamase inhibitor approved globally in combination with amoxicillin (WHO Essential Medicine).",
        entries=_standard_global_approvals("Approved in combination with Amoxicillin"),
    ),
    "azithromycin": IngredientRegulatoryProfile(
        ingredient_name="azithromycin",
        summary="Macrolide antibiotic approved globally (WHO Essential Medicine).",
        entries=_standard_global_approvals("Approved prescription macrolide antibiotic"),
    ),
    "cefixime": IngredientRegulatoryProfile(
        ingredient_name="cefixime",
        summary="Third-generation oral cephalosporin antibiotic approved globally (WHO Essential Medicine).",
        entries=_standard_global_approvals("Approved prescription cephalosporin antibiotic"),
    ),
    "metformin": IngredientRegulatoryProfile(
        ingredient_name="metformin",
        summary="First-line type 2 diabetes medication approved worldwide (WHO Essential Medicine).",
        entries=_standard_global_approvals("Approved first-line oral antihyperglycemic"),
    ),
    "glimepiride": IngredientRegulatoryProfile(
        ingredient_name="glimepiride",
        summary="Sulfonylurea antidiabetic approved globally.",
        entries=_standard_global_approvals("Approved prescription sulfonylurea"),
    ),
    "sitagliptin": IngredientRegulatoryProfile(
        ingredient_name="sitagliptin",
        summary="DPP-4 inhibitor antidiabetic approved globally.",
        entries=_standard_global_approvals("Approved prescription DPP-4 inhibitor"),
    ),
    "atorvastatin": IngredientRegulatoryProfile(
        ingredient_name="atorvastatin",
        summary="Lipid-lowering statin approved globally (WHO Essential Medicine).",
        entries=_standard_global_approvals("Approved prescription HMG-CoA reductase inhibitor"),
    ),
    "telmisartan": IngredientRegulatoryProfile(
        ingredient_name="telmisartan",
        summary="Angiotensin II receptor blocker (ARB) antihypertensive approved globally.",
        entries=_standard_global_approvals("Approved prescription antihypertensive (pregnancy contraindicated)"),
    ),
    "amlodipine": IngredientRegulatoryProfile(
        ingredient_name="amlodipine",
        summary="Calcium channel blocker antihypertensive approved worldwide (WHO Essential Medicine).",
        entries=_standard_global_approvals("Approved prescription calcium channel blocker"),
    ),
    "pantoprazole": IngredientRegulatoryProfile(
        ingredient_name="pantoprazole",
        summary="Proton pump inhibitor (PPI) approved globally.",
        entries=_standard_global_approvals("Approved proton pump inhibitor"),
    ),
    "omeprazole": IngredientRegulatoryProfile(
        ingredient_name="omeprazole",
        summary="Proton pump inhibitor (PPI) approved globally (WHO Essential Medicine).",
        entries=_standard_global_approvals("Approved OTC/prescription proton pump inhibitor"),
    ),
    "rabeprazole": IngredientRegulatoryProfile(
        ingredient_name="rabeprazole",
        summary="Proton pump inhibitor (PPI) approved globally.",
        entries=_standard_global_approvals("Approved prescription proton pump inhibitor"),
    ),
    "montelukast": IngredientRegulatoryProfile(
        ingredient_name="montelukast",
        summary="Leukotriene receptor antagonist approved globally; carries heightened neuropsychiatric warnings (US FDA boxed warning).",
        entries=(
            CountryRegulatoryEntry("United States", "US FDA", "restricted", "Approved with Boxed Warning for serious neuropsychiatric events", "2020"),
            CountryRegulatoryEntry("United Kingdom", "MHRA", "approved", "Approved with strengthened neuropsychiatric safety warnings"),
            CountryRegulatoryEntry("European Union", "EMA", "approved", "Approved prescription asthma/allergic rhinitis drug"),
            CountryRegulatoryEntry("India", "CDSCO", "approved", "Approved prescription medication"),
            CountryRegulatoryEntry("Canada", "Health Canada", "approved", "Approved with psychiatric adverse event warnings"),
            CountryRegulatoryEntry("Australia", "TGA", "approved", "Approved with neuropsychiatric safety advisories"),
            CountryRegulatoryEntry("Japan", "PMDA", "approved", "Approved prescription leukotriene antagonist"),
        ),
    ),
    "levocetirizine": IngredientRegulatoryProfile(
        ingredient_name="levocetirizine",
        summary="Second-generation antihistamine approved globally.",
        entries=_standard_global_approvals("Approved antihistamine"),
    ),
    "cetirizine": IngredientRegulatoryProfile(
        ingredient_name="cetirizine",
        summary="Second-generation antihistamine approved globally.",
        entries=_standard_global_approvals("Approved OTC/prescription antihistamine"),
    ),
    "levothyroxine": IngredientRegulatoryProfile(
        ingredient_name="levothyroxine",
        summary="Thyroid hormone replacement approved worldwide (WHO Essential Medicine).",
        entries=_standard_global_approvals("Approved prescription thyroid hormone replacement"),
    ),
}

# Common brand/synonym -> canonical active ingredient mappings for direct regulatory search
_KNOWN_BRAND_OR_SYNONYM_MAP: dict[str, tuple[str, ...]] = {
    "nise": ("nimesulide",),
    "nimulid": ("nimesulide",),
    "nice": ("nimesulide",),
    "analgin": ("metamizole",),
    "dipyrone": ("metamizole",),
    "novalgin": ("metamizole",),
    "baralgan": ("metamizole",),
    "zinetac": ("ranitidine",),
    "rantac": ("ranitidine",),
    "zantac": ("ranitidine",),
    "vioxx": ("rofecoxib",),
    "meridia": ("sibutramine",),
    "reductil": ("sibutramine",),
    "obestat": ("sibutramine",),
    "ppa": ("phenylpropanolamine",),
    "actos": ("pioglitazone",),
    "pioz": ("pioglitazone",),
    "domstal": ("domperidone",),
    "motilium": ("domperidone",),
    "vomistop": ("domperidone",),
}


class RegulatoryRegistry:
    """Queries global banned/restricted vs. approved country status for drugs & ingredients."""

    @classmethod
    def lookup_ingredients(
        cls,
        ingredients: Iterable[ActiveIngredient | str],
    ) -> dict[str, Any]:
        """Aggregate country-level banned/restricted and approved statuses across ingredients."""
        names: list[str] = []
        for item in ingredients:
            if isinstance(item, ActiveIngredient):
                name = item.name
            else:
                name = SaltParser.normalize_salt_name(str(item))
            if name and name not in names:
                names.append(name)

        banned_or_restricted: list[dict[str, Any]] = []
        approved: list[dict[str, Any]] = []
        summaries: list[dict[str, str]] = []

        for name in names:
            profile = _REGULATORY_PROFILES.get(name)
            if profile is None:
                continue
            summaries.append({"ingredient": name, "summary": profile.summary})
            for entry in profile.banned_or_restricted:
                banned_or_restricted.append(entry.to_dict(ingredient=name))
            for entry in profile.approved:
                approved.append(entry.to_dict(ingredient=name))

        banned_count = sum(1 for e in banned_or_restricted if e["status"] == "banned")
        restricted_count = sum(1 for e in banned_or_restricted if e["status"] == "restricted")
        approved_count = len(approved)

        if not summaries:
            overall_status = "Unlisted"
            overall_label = "No regulatory record in curated reference DB"
        elif banned_count > 0 and approved_count == 0 and restricted_count == 0:
            overall_status = "Widely Banned"
            overall_label = f"Banned/withdrawn across {banned_count} major jurisdictions"
        elif banned_count > 0 or restricted_count > 0:
            overall_status = "Mixed / Restricted"
            overall_label = (
                f"Banned/restricted in {len(banned_or_restricted)} entries, "
                f"approved in {approved_count} countries"
            )
        else:
            overall_status = "Approved Globally"
            overall_label = f"Approved across {approved_count} major jurisdictions"

        return {
            "ingredients_checked": names,
            "overall_status": overall_status,
            "overall_label": overall_label,
            "banned_or_restricted": banned_or_restricted,
            "approved": approved,
            "summaries": summaries,
            "disclaimer": "Curated regulatory reference data (US FDA, EMA, UK MHRA, CDSCO India, Health Canada, TGA, PMDA). Always verify latest national pharmacopeia alerts.",
        }

    @classmethod
    def search(
        cls,
        query: str,
        catalog_medicines: list[Medicine] | None = None,
    ) -> dict[str, Any]:
        """Resolve a brand name, catalog SKU, or salt name and return its global country status."""
        q_clean = " ".join(query.strip().lower().split())
        if not q_clean:
            return cls.lookup_ingredients([])

        resolved_names: list[str] = []

        # 1. Check catalog medicines by SKU or brand name
        if catalog_medicines:
            for med in catalog_medicines:
                if q_clean == med.sku_id.lower() or q_clean == med.brand_name.lower():
                    resolved_names = [ing.name for ing in med.ingredients]
                    break
            if not resolved_names:
                for med in catalog_medicines:
                    if q_clean in med.brand_name.lower():
                        resolved_names = [ing.name for ing in med.ingredients]
                        break

        # 2. Check known banned/restricted brand aliases
        if not resolved_names and q_clean in _KNOWN_BRAND_OR_SYNONYM_MAP:
            resolved_names = list(_KNOWN_BRAND_OR_SYNONYM_MAP[q_clean])

        # 3. Parse raw composition string (e.g., "Paracetamol 500mg + Caffeine 30mg")
        if not resolved_names:
            parsed = SaltParser.parse(query)
            if parsed:
                resolved_names = [ing.name for ing in parsed]

        # 4. Direct or substring match against known regulatory salt names
        if not resolved_names:
            normalized_q = SaltParser.normalize_salt_name(q_clean)
            if normalized_q in _REGULATORY_PROFILES:
                resolved_names = [normalized_q]
            else:
                for key in _REGULATORY_PROFILES:
                    if normalized_q in key or key in normalized_q:
                        resolved_names.append(key)

        result = cls.lookup_ingredients(resolved_names)
        result["query"] = query
        return result

    @classmethod
    def list_notable_drugs(cls) -> list[dict[str, Any]]:
        """Return all curated drugs that have bans or restrictions in at least one country."""
        notable: list[dict[str, Any]] = []
        for name, profile in _REGULATORY_PROFILES.items():
            if profile.banned_or_restricted:
                notable.append(
                    {
                        "ingredient": name,
                        "summary": profile.summary,
                        "banned_countries": [
                            e.country for e in profile.entries if e.status == "banned"
                        ],
                        "restricted_countries": [
                            e.country for e in profile.entries if e.status == "restricted"
                        ],
                        "approved_countries": [
                            e.country for e in profile.entries if e.status == "approved"
                        ],
                    }
                )
        return notable
