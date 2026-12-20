"""Pandas + NumPy Substitution Engine for generic equivalents and price-variance analytics."""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import pandas as pd

from .models import Medicine
from .parser import SaltParser


class SubstitutionEngine:
    """Indexes normalized drug catalogs by salt_hash and computes NumPy savings/variance matrices."""

    def __init__(self, df: pd.DataFrame) -> None:
        if df.empty:
            raise ValueError("Cannot initialize SubstitutionEngine with an empty DataFrame.")

        self.df = df.copy()
        self.df["salt_hash"] = self.df["salt_hash"].fillna("").astype(str)
        self.df["brand_lower"] = self.df["brand_name"].astype(str).str.lower()
        self.df["sku_lower"] = self.df["sku_id"].astype(str).str.lower()

        # Pre-sort by price_per_mg and unit_price for sub-millisecond top-k retrieval
        self.df = self.df.sort_values(
            by=["salt_hash", "price_per_mg", "unit_price", "brand_name"],
            ascending=[True, True, True, True],
        ).reset_index(drop=True)

        # Pre-partitioned Pandas DataFrames by canonical salt_hash for O(1) lookup
        self._grouped = self.df.groupby("salt_hash", sort=False)
        self._hash_partitions: dict[str, pd.DataFrame] = {
            str(salt_hash): group.reset_index(drop=True)
            for salt_hash, group in self._grouped
            if str(salt_hash)
        }
        self._brand_to_row: dict[str, pd.Series] = {
            row["brand_lower"]: row for _, row in self.df.iterrows()
        }
        self._sku_to_row: dict[str, pd.Series] = {
            row["sku_lower"]: row for _, row in self.df.iterrows()
        }

    @classmethod
    def from_medicines(cls, medicines: list[Medicine]) -> SubstitutionEngine:
        rows = [
            {k: v for k, v in med.to_dict().items() if k != "ingredients"}
            for med in medicines
        ]
        return cls(pd.DataFrame(rows))

    def compute_savings_matrix(self, salt_hash: str) -> tuple[np.ndarray, list[str]]:
        """Build an NxN NumPy matrix where M[i, j] = % savings switching from i to j."""
        group = self._hash_partitions.get(salt_hash)
        if group is None or group.empty:
            raise KeyError(f"Unknown salt_hash: {salt_hash!r}")

        prices = group["unit_price"].to_numpy(dtype=np.float64)
        labels = [
            f"{row.brand_name} ({row.pharmacy_name})"
            for row in group.itertuples(index=False)
        ]

        # Vectorized pairwise savings matrix: (price_i - price_j) / price_i * 100
        col_prices = prices[:, np.newaxis]
        row_prices = prices[np.newaxis, :]
        with np.errstate(divide="ignore", invalid="ignore"):
            matrix = np.where(
                col_prices > 0,
                ((col_prices - row_prices) / col_prices) * 100.0,
                0.0,
            )
        return np.round(matrix, 2), labels

    def compute_salt_variance_matrix(self) -> pd.DataFrame:
        """Compute price-per-mg variance, CV, and savings stats per canonical salt_hash."""
        records: list[dict[str, Any]] = []
        for salt_hash, group in self._hash_partitions.items():
            ppm = group["price_per_mg"].to_numpy(dtype=np.float64)
            unit_prices = group["unit_price"].to_numpy(dtype=np.float64)

            mean_ppm = float(np.mean(ppm))
            std_ppm = float(np.std(ppm, ddof=0))
            var_ppm = float(np.var(ppm, ddof=0))
            cv_ppm = (std_ppm / mean_ppm) if mean_ppm > 0 else 0.0

            branded = group[~group["is_generic"]]
            generic = group[group["is_generic"]]
            mean_branded_unit = (
                float(np.mean(branded["unit_price"].to_numpy(dtype=np.float64)))
                if not branded.empty
                else float(np.max(unit_prices))
            )
            cheapest_generic_unit = (
                float(np.min(generic["unit_price"].to_numpy(dtype=np.float64)))
                if not generic.empty
                else float(np.min(unit_prices))
            )
            potential_savings_pct = (
                ((mean_branded_unit - cheapest_generic_unit) / mean_branded_unit) * 100.0
                if mean_branded_unit > 0
                else 0.0
            )

            records.append(
                {
                    "salt_hash": salt_hash,
                    "composition_signature": group["composition_signature"].iloc[0],
                    "therapeutic_class": group["therapeutic_class"].iloc[0],
                    "listings_count": len(group),
                    "min_price_per_mg": round(float(np.min(ppm)), 6),
                    "max_price_per_mg": round(float(np.max(ppm)), 6),
                    "mean_price_per_mg": round(mean_ppm, 6),
                    "std_price_per_mg": round(std_ppm, 6),
                    "var_price_per_mg": round(var_ppm, 8),
                    "cv_price_per_mg": round(cv_ppm, 4),
                    "mean_branded_unit_price": round(mean_branded_unit, 4),
                    "cheapest_generic_unit_price": round(cheapest_generic_unit, 4),
                    "potential_savings_pct": round(potential_savings_pct, 2),
                }
            )

        result = pd.DataFrame(records)
        if not result.empty:
            result = result.sort_values(
                by="potential_savings_pct", ascending=False
            ).reset_index(drop=True)
        return result

    def compute_therapeutic_dispersion_matrix(self) -> pd.DataFrame:
        """Compute Unit Price Dispersion (CV = StdDev / Mean) per therapeutic class."""
        records: list[dict[str, Any]] = []
        for ther_class, group in self.df.groupby("therapeutic_class"):
            ppm = group["price_per_mg"].to_numpy(dtype=np.float64)
            mean_ppm = float(np.mean(ppm))
            std_ppm = float(np.std(ppm, ddof=0))
            var_ppm = float(np.var(ppm, ddof=0))
            cv = (std_ppm / mean_ppm) if mean_ppm > 0 else 0.0
            records.append(
                {
                    "therapeutic_class": ther_class,
                    "sku_count": len(group),
                    "unique_formulas": int(group["salt_hash"].nunique()),
                    "mean_price_per_mg": round(mean_ppm, 6),
                    "std_price_per_mg": round(std_ppm, 6),
                    "var_price_per_mg": round(var_ppm, 8),
                    "unit_price_cv": round(cv, 4),
                }
            )
        return pd.DataFrame(records).sort_values(
            by="unit_price_cv", ascending=False
        ).reset_index(drop=True)

    def _resolve_target(self, query: str | Medicine) -> tuple[str, pd.Series | None]:
        if isinstance(query, Medicine):
            return query.salt_hash, None

        q_clean = query.strip().lower()
        if q_clean in self._sku_to_row:
            row = self._sku_to_row[q_clean]
            return str(row["salt_hash"]), row

        if q_clean in self._brand_to_row:
            row = self._brand_to_row[q_clean]
            return str(row["salt_hash"]), row

        # Substring brand match
        for brand_key, row in self._brand_to_row.items():
            if q_clean in brand_key:
                return str(row["salt_hash"]), row

        # Fallback: parse as raw composition string
        salt_hash = SaltParser.parse_to_hash(query)
        return salt_hash, None

    def recommend_substitutes(
        self,
        query: str | Medicine,
        top_k: int = 5,
    ) -> dict[str, Any]:
        """Retrieve top-k cost-effective substitutes in Pandas and measure lookup latency."""
        t0 = time.perf_counter()
        salt_hash, target_row = self._resolve_target(query)

        partition = self._hash_partitions.get(salt_hash)
        if partition is None or partition.empty:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            return {
                "query": str(query.brand_name if isinstance(query, Medicine) else query),
                "salt_hash": salt_hash,
                "composition_signature": "",
                "reference_unit_price": None,
                "substitutes": [],
                "lookup_time_ms": round(elapsed_ms, 4),
            }

        if target_row is not None:
            ref_unit_price = float(target_row["unit_price"])
            ref_sku = str(target_row["sku_id"])
            candidates = partition[partition["sku_id"] != ref_sku]
        else:
            ref_unit_price = float(partition["unit_price"].max())
            candidates = partition

        top_candidates = candidates.head(top_k)
        substitutes: list[dict[str, Any]] = []
        for row in top_candidates.itertuples(index=False):
            unit_p = float(row.unit_price)
            savings_pct = (
                ((ref_unit_price - unit_p) / ref_unit_price) * 100.0
                if ref_unit_price > 0
                else 0.0
            )
            substitutes.append(
                {
                    "sku_id": row.sku_id,
                    "brand_name": row.brand_name,
                    "pharmacy_name": row.pharmacy_name,
                    "mrp": float(row.mrp),
                    "pack_size": int(row.pack_size),
                    "unit_price": round(unit_p, 4),
                    "price_per_mg": float(row.price_per_mg),
                    "is_generic": bool(row.is_generic),
                    "savings_per_unit": round(ref_unit_price - unit_p, 4),
                    "savings_pct": round(savings_pct, 2),
                }
            )

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return {
            "query": (
                target_row["brand_name"]
                if target_row is not None
                else str(query.brand_name if isinstance(query, Medicine) else query)
            ),
            "salt_hash": salt_hash,
            "composition_signature": str(partition["composition_signature"].iloc[0]),
            "reference_unit_price": round(ref_unit_price, 4),
            "substitutes": substitutes,
            "lookup_time_ms": round(elapsed_ms, 4),
        }
