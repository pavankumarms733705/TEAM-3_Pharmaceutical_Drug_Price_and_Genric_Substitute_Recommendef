import sys
import time

from crawler import DemoPharmacyScraper
from engine import SubstitutionEngine
from mock_pharmacy import PRODUCTS, serve
from models import Medicine, PharmacyCatalog
from salt_parser import SaltParser
from store import DrugMasterStore

# Hand-written expected answers (independent of the parser), used for accuracy.
TRUTH = {
    "BrandCalm": "Paracetamol:500", "GenPara": "Paracetamol:500",
    "BrandHead": "Caffeine:30,Paracetamol:500", "GenHead": "Caffeine:30,Paracetamol:500",
    "BrandClav": "Amoxicillin:500,Clavulanic Acid:125", "GenClav": "Amoxicillin:500,Clavulanic Acid:125",
    "BrandGlu SR": "Metformin:500", "GenMet SR": "Metformin:500", "GenMet": "Metformin:500",
    "BrandKid": "Paracetamol:125", "GenKid": "Paracetamol:125",
    "BrandThy": "Levothyroxine:0.05", "GenThy": "Levothyroxine:0.05",
}


def build_catalog():
    parser, catalog, correct, total = SaltParser(), PharmacyCatalog(), 0, 0
    for shop, factor in [("PharmaOne", 1.0), ("MediTwo", 0.92), ("HealthThree", 1.07)]:
        server, url = serve(factor)
        try:
            for raw in DemoPharmacyScraper(shop, url).crawl():
                expected = set(TRUTH[raw["name"]].split(","))
                total += len(expected)
                try:
                    ingredients = parser.parse(raw.pop("composition"))
                except ValueError as e:
                    print("Skipped:", e)
                    continue
                correct += len(expected & {f"{i.name}:{i.strength_mg:g}" for i in ingredients})
                catalog.add(Medicine(ingredients=ingredients, **raw))
        finally:
            server.shutdown()
            server.server_close()
    return catalog, 100 * correct / total


def match_recall(catalog):
    """Share of true equivalent pairs that __eq__ also matches."""
    group = {p[1]: p[0] for p in PRODUCTS}
    items = list(catalog)
    pairs = [(a, b) for i, a in enumerate(items) for b in items[i + 1:]
             if group[a.name] == group[b.name]]
    return 100 * sum(a == b for a, b in pairs) / len(pairs)


def main():
    catalog, accuracy = build_catalog()
    store = DrugMasterStore()
    version = store.save(catalog)
    engine = SubstitutionEngine(store.load_latest())

    names = sorted(engine.df["name"].unique())
    start = time.perf_counter()
    for n in names:
        engine.substitutes(n)
    lookup_ms = (time.perf_counter() - start) * 1000 / len(names)

    print(f"\nCrawled {len(catalog)} listings, snapshot {version}\n")
    print(f"1. Salt normalization accuracy : {accuracy:.1f}%")
    print(f"2. Average potential savings   : {engine.average_savings():.1f}%")
    print(f"3. Cross-catalog match recall  : {match_recall(catalog):.1f}%")
    print("4. Unit price dispersion (CV)  :")
    print(engine.dispersion().round(3).to_string())
    print(f"5. Catalog deduplication rate  : {100 * len(engine.groups) / len(catalog):.1f}%")
    print(f"6. Mean query lookup time      : {lookup_ms:.2f} ms")

    query = " ".join(sys.argv[1:]) or "BrandHead"
    result = engine.substitutes(query)
    print(f"\nSubstitutes for {query}:")
    if result is None:
        print("Not found. Available:", ", ".join(names))
        return
    print(result[["name", "pharmacy", "brand_type", "mrp", "unit_price"]].to_string(index=False))
    key = engine.by_name[query.strip().lower()]
    print("\nSavings matrix (%), rows = current, columns = switch to (cheapest first):")
    print(engine.savings_matrix(key).round(1))
    print("\nDemo data only. Ask a doctor or pharmacist before switching any medicine.")


if __name__ == "__main__":
    main()
