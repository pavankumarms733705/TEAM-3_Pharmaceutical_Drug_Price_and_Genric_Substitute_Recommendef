"""Evaluation suite computing the 6 core metrics defined in the architecture spec."""

from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .crawler import MockProductSpec, build_benchmark_catalog_specs
from .engine import SubstitutionEngine
from .models import Medicine


@dataclass
class EvaluationReport:
    """Structured report of the 6 core system evaluation metrics."""

    salt_normalization_accuracy_pct: float
    average_potential_savings_pct: float
    cross_catalog_match_recall_pct: float
    unit_price_dispersion_cv_mean: float
    unit_price_dispersion_by_class: dict[str, float]
    catalog_deduplication_rate_pct: float
    mean_query_lookup_time_ms: float
    query_latency_sla_passed: bool
    counts: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "salt_normalization_accuracy_pct": self.salt_normalization_accuracy_pct,
            "average_potential_savings_pct": self.average_potential_savings_pct,
            "cross_catalog_match_recall_pct": self.cross_catalog_match_recall_pct,
            "unit_price_dispersion_cv_mean": self.unit_price_dispersion_cv_mean,
            "unit_price_dispersion_by_class": self.unit_price_dispersion_by_class,
            "catalog_deduplication_rate_pct": self.catalog_deduplication_rate_pct,
            "mean_query_lookup_time_ms": self.mean_query_lookup_time_ms,
            "query_latency_sla_passed": self.query_latency_sla_passed,
            "counts": self.counts,
        }

    def format_table(self) -> str:
        lines = [
            "=== Pharmaceutical Recommender Evaluation Metrics ===",
            f"1. Salt Normalization Accuracy : {self.salt_normalization_accuracy_pct:.2f}% "
            f"({self.counts.get('correctly_parsed', 0)}/{self.counts.get('total_skus', 0)} SKUs)",
            f"2. Average Potential Savings   : {self.average_potential_savings_pct:.2f}%",
            f"3. Cross-Catalog Match Recall  : {self.cross_catalog_match_recall_pct:.2f}% "
            f"({self.counts.get('matched_eq_pairs', 0)}/{self.counts.get('ground_truth_pairs', 0)} pairs via Medicine.__eq__)",
            f"4. Unit Price Dispersion (CV)  : {self.unit_price_dispersion_cv_mean:.4f} (mean across classes)",
            f"5. Catalog Deduplication Rate  : {self.catalog_deduplication_rate_pct:.2f}% "
            f"({self.counts.get('unique_canonical_drugs', 0)}/{self.counts.get('total_skus', 0)} unique/total)",
            f"6. Mean Query Lookup Time (k=5): {self.mean_query_lookup_time_ms:.4f} ms "
            f"(SLA < 50 ms: {'PASS' if self.query_latency_sla_passed else 'FAIL'})",
        ]
        if self.unit_price_dispersion_by_class:
            lines.append("   CV by Therapeutic Class:")
            for cls_name, cv in sorted(self.unit_price_dispersion_by_class.items()):
                lines.append(f"     - {cls_name:<18}: {cv:.4f}")
        return "\n".join(lines)


class EvaluationSuite:
    """Evaluates scraper normalization, OOP __eq__ matching, savings, dispersion, and query latency."""

    def __init__(
        self,
        medicines: list[Medicine],
        engine: SubstitutionEngine,
        ground_truth_specs: list[MockProductSpec] | None = None,
    ) -> None:
        self.medicines = medicines
        self.engine = engine
        self.ground_truth_specs = (
            ground_truth_specs
            if ground_truth_specs is not None
            else build_benchmark_catalog_specs()
        )

    def evaluate(self, benchmark_iterations: int = 100) -> EvaluationReport:
        # 1. Salt Normalization Accuracy: (Correctly Parsed Salt-Dosage Pairs / Total SKUs) x 100
        sku_to_med = {m.sku_id: m for m in self.medicines}
        expected_by_sku = {s.sku_id: s for s in self.ground_truth_specs}

        total_skus = len(self.medicines)
        correctly_parsed = 0
        for med in self.medicines:
            spec = expected_by_sku.get(med.sku_id)
            if spec is not None and med.composition_signature == spec.expected_signature:
                correctly_parsed += 1
        salt_accuracy = (correctly_parsed / total_skus * 100.0) if total_skus else 0.0

        # 2. Average Potential Savings (%):
        # Mean((Branded MRP - Cheapest Generic MRP) / Branded MRP) x 100 per canonical group
        variance_df = self.engine.compute_salt_variance_matrix()
        if not variance_df.empty:
            avg_savings = float(np.mean(variance_df["potential_savings_pct"].to_numpy()))
        else:
            avg_savings = 0.0

        # 3. Cross-Catalog Match Recall: (Matched Generic Equivalents / Ground Truth Pairs) x 100
        # Evaluates OOP Medicine.__eq__ across distinct-pharmacy pairs sharing expected_signature
        sig_groups: dict[str, list[MockProductSpec]] = {}
        for spec in self.ground_truth_specs:
            if spec.sku_id in sku_to_med:
                sig_groups.setdefault(spec.expected_signature, []).append(spec)

        ground_truth_pairs = 0
        matched_pairs = 0
        for specs_in_group in sig_groups.values():
            for spec_a, spec_b in itertools.combinations(specs_in_group, 2):
                if spec_a.pharmacy_name == spec_b.pharmacy_name:
                    continue
                ground_truth_pairs += 1
                med_a = sku_to_med[spec_a.sku_id]
                med_b = sku_to_med[spec_b.sku_id]
                if med_a == med_b:  # Explicit OOP __eq__ evaluation
                    matched_pairs += 1

        match_recall = (
            (matched_pairs / ground_truth_pairs * 100.0) if ground_truth_pairs else 0.0
        )

        # 4. Unit Price Dispersion (CV): StdDev(Price per mg) / Mean(Price per mg)
        dispersion_df = self.engine.compute_therapeutic_dispersion_matrix()
        cv_by_class = {
            str(row.therapeutic_class): float(row.unit_price_cv)
            for row in dispersion_df.itertuples(index=False)
        }
        cv_mean = (
            float(np.mean(list(cv_by_class.values()))) if cv_by_class else 0.0
        )

        # 5. Catalog Deduplication Rate: (Unique Canonical Drugs / Total Scraped Listings) x 100
        unique_canonical = len({m.salt_hash for m in self.medicines if m.salt_hash})
        dedup_rate = (unique_canonical / total_skus * 100.0) if total_skus else 0.0

        # 6. Query Lookup Time: Mean time to retrieve top-5 substitutes in Pandas (< 50 ms)
        sample_queries = [m.brand_name for m in self.medicines if not m.is_generic][:10]
        if not sample_queries:
            sample_queries = [m.brand_name for m in self.medicines[:10]]

        latencies_ms: list[float] = []
        for i in range(max(1, benchmark_iterations)):
            q = sample_queries[i % len(sample_queries)]
            t0 = time.perf_counter()
            self.engine.recommend_substitutes(q, top_k=5)
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        mean_lookup_ms = float(np.mean(latencies_ms)) if latencies_ms else 0.0

        return EvaluationReport(
            salt_normalization_accuracy_pct=round(salt_accuracy, 2),
            average_potential_savings_pct=round(avg_savings, 2),
            cross_catalog_match_recall_pct=round(match_recall, 2),
            unit_price_dispersion_cv_mean=round(cv_mean, 4),
            unit_price_dispersion_by_class=cv_by_class,
            catalog_deduplication_rate_pct=round(dedup_rate, 2),
            mean_query_lookup_time_ms=round(mean_lookup_ms, 4),
            query_latency_sla_passed=mean_lookup_ms < 50.0,
            counts={
                "total_skus": total_skus,
                "correctly_parsed": correctly_parsed,
                "unique_canonical_drugs": unique_canonical,
                "ground_truth_pairs": ground_truth_pairs,
                "matched_eq_pairs": matched_pairs,
            },
        )
