"""End-to-end CLI pipeline for the Pharmaceutical Drug Price & Generic Substitute Recommender."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from pharma_recommender import (
    DrugMasterStore,
    EvaluationSuite,
    MockPharmacyServer,
    SubstitutionEngine,
)


def run_pipeline(
    store_dir: Path,
    queries: list[str],
    rate_limit_delay: float = 0.03,
    top_k: int = 5,
    json_output: bool = False,
    in_memory: bool = True,
) -> int:
    with MockPharmacyServer(page_size=6, simulate_429=True, in_memory=in_memory) as server:
        scrapers = server.build_scrapers(rate_limit_delay=rate_limit_delay)
        try:
            catalogs = [scraper.crawl() for scraper in scrapers]
            telemetry = [scraper.crawl_stats for scraper in scrapers]
        finally:
            for scraper in scrapers:
                scraper.close()

    # Demonstrate PharmacyCatalog OOP __lt__ ranking (cheapest mean price_per_mg first)
    ranked_catalogs = sorted(catalogs)

    store = DrugMasterStore(store_dir=store_dir)
    snapshot_info = store.save_snapshot(catalogs)
    df, medicines = store.load_snapshot(snapshot_info.version)

    engine = SubstitutionEngine(df)
    variance_df = engine.compute_salt_variance_matrix()
    recommendations = [engine.recommend_substitutes(q, top_k=top_k) for q in queries]

    # Sample NumPy savings matrix for the top-savings canonical composition
    top_salt_hash = str(variance_df.iloc[0]["salt_hash"])
    top_sig = str(variance_df.iloc[0]["composition_signature"])
    savings_matrix, matrix_labels = engine.compute_savings_matrix(top_salt_hash)

    report = EvaluationSuite(medicines=medicines, engine=engine).evaluate(
        benchmark_iterations=100
    )

    if json_output:
        payload = {
            "snapshot": snapshot_info.to_dict(),
            "crawler_telemetry": telemetry,
            "recommendations": recommendations,
            "evaluation_metrics": report.to_dict(),
        }
        print(json.dumps(payload, indent=2))
        return 0

    print("=== 1. Multi-Pharmacy Crawler Telemetry ===")
    for stats in telemetry:
        print(
            f"- {stats['pharmacy']:<12} | Pages: {stats['pages_fetched']} | "
            f"Requests: {stats['requests_made']} | Retries(429): {stats['retries_triggered']} | "
            f"SKUs: {stats['items_scraped']}"
        )

    print("\n=== 2. Catalog Affordability Ranking (PharmacyCatalog.__lt__) ===")
    for rank, cat in enumerate(ranked_catalogs, start=1):
        print(
            f"  #{rank} {cat.pharmacy_name:<12} | SKUs: {len(cat):<2} | "
            f"Mean Price/mg: ₹{cat.mean_price_per_mg:.5f}"
        )

    print("\n=== 3. Versioned Drug Master Snapshot ===")
    print(f"- Version : {snapshot_info.version}")
    print(f"- JSON    : {snapshot_info.json_path}")
    print(f"- CSV     : {snapshot_info.csv_path}")
    print(
        f"- Records : {snapshot_info.total_listings} listings -> "
        f"{snapshot_info.unique_canonical_drugs} unique canonical profiles"
    )

    print("\n=== 4. Top Generic Substitute Recommendations ===")
    for rec in recommendations:
        print(
            f"\nQuery: {rec['query']} | Formula: {rec['composition_signature']} "
            f"(hash={rec['salt_hash']}, ref_unit=₹{rec['reference_unit_price']}, "
            f"lookup={rec['lookup_time_ms']:.3f} ms)"
        )
        for idx, sub in enumerate(rec["substitutes"], start=1):
            kind = "Generic" if sub["is_generic"] else "Branded"
            print(
                f"  {idx}. {sub['brand_name']} [{sub['pharmacy_name']}, {kind}] "
                f"- MRP ₹{sub['mrp']:.2f}/{sub['pack_size']}tabs "
                f"(₹{sub['unit_price']:.2f}/unit, savings: {sub['savings_pct']:.1f}%)"
            )

    print(f"\n=== 5. Sample NumPy Pairwise Savings Matrix (%) for [{top_sig}] ===")
    print("Labels:", matrix_labels)
    print(savings_matrix)

    print("\n=== 6. Price-per-mg Variance Matrix (Top 5 High-Spread Formulations) ===")
    cols = [
        "composition_signature",
        "listings_count",
        "cv_price_per_mg",
        "mean_branded_unit_price",
        "cheapest_generic_unit_price",
        "potential_savings_pct",
    ]
    print(variance_df[cols].head(5).to_string(index=False))

    print("\n" + report.format_table())
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Pharmaceutical Drug Price & Generic Substitute Recommender"
    )
    parser.add_argument(
        "--query",
        action="append",
        help="Brand name, SKU, or salt composition to look up (can be passed multiple times).",
    )
    parser.add_argument(
        "--store-dir",
        type=Path,
        default=Path("data/snapshots"),
        help="Directory for versioned JSON/CSV snapshots (default: data/snapshots).",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=5,
        help="Number of substitute recommendations per query (default: 5).",
    )
    parser.add_argument(
        "--rate-limit",
        type=float,
        default=0.02,
        help="Minimum delay in seconds between HTTP requests per scraper (default: 0.02).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print structured JSON output instead of formatted tables.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    default_queries = [
        "Crocin Advance Plus",
        "Augmentin 625 Duo",
        "Glycomet-GP 2",
        "Paracetamol 500mg + Caffeine 30mg",
    ]
    raise SystemExit(
        run_pipeline(
            store_dir=args.store_dir,
            queries=args.query or default_queries,
            rate_limit_delay=args.rate_limit,
            top_k=args.top_k,
            json_output=args.json,
        )
    )
