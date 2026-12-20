"""Versioned JSON & CSV file repository for scraped pharmaceutical catalogs."""

from __future__ import annotations

import csv
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from .models import Medicine, PharmacyCatalog
from .regulatory import RegulatoryRegistry


@dataclass(frozen=True)
class SnapshotInfo:
    """Metadata describing a saved versioned drug master snapshot."""

    version: str
    created_at: str
    total_listings: int
    unique_canonical_drugs: int
    pharmacies: list[str]
    json_path: str
    csv_path: str
    db_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "created_at": self.created_at,
            "total_listings": self.total_listings,
            "unique_canonical_drugs": self.unique_canonical_drugs,
            "pharmacies": self.pharmacies,
            "json_path": self.json_path,
            "csv_path": self.csv_path,
            "db_path": self.db_path,
        }


class DrugMasterStore:
    """Manages versioned JSON, CSV, and SQLite drug master snapshots with a manifest index."""

    CSV_COLUMNS: tuple[str, ...] = (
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
        "regulatory_status",
        "banned_countries",
        "restricted_countries",
        "approved_countries",
        "url",
    )

    def __init__(self, store_dir: str | Path = "data/snapshots") -> None:
        self.store_dir = Path(store_dir)
        self.store_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.store_dir / "manifest.json"
        self.db_path = self.store_dir / "drug_master.db"

    def _load_manifest(self) -> dict[str, Any]:
        if not self.manifest_path.exists():
            return {"latest": None, "versions": []}
        with self.manifest_path.open("r", encoding="utf-8") as fh:
            return json.load(fh)

    def _save_manifest(self, manifest: dict[str, Any]) -> None:
        with self.manifest_path.open("w", encoding="utf-8") as fh:
            json.dump(manifest, fh, indent=2)

    def _next_version(self, manifest: dict[str, Any]) -> str:
        versions = manifest.get("versions", [])
        max_num = 0
        for entry in versions:
            ver = str(entry.get("version", ""))
            if ver.startswith("v") and ver[1:].isdigit():
                max_num = max(max_num, int(ver[1:]))
        return f"v{max_num + 1}"

    def _enrich_record(self, med: Medicine) -> tuple[dict[str, Any], dict[str, Any]]:
        reg = RegulatoryRegistry.lookup_ingredients(med.ingredients)
        banned = sorted(
            {e["country"] for e in reg["banned_or_restricted"] if e["status"] == "banned"}
        )
        restricted = sorted(
            {e["country"] for e in reg["banned_or_restricted"] if e["status"] == "restricted"}
        )
        approved = sorted({e["country"] for e in reg["approved"]})
        rec = med.to_dict()
        rec["regulatory_status"] = reg["overall_status"]
        rec["banned_countries"] = "; ".join(banned)
        rec["restricted_countries"] = "; ".join(restricted)
        rec["approved_countries"] = "; ".join(approved)
        return rec, reg

    def _sync_sqlite(
        self,
        version: str,
        enriched_records: list[tuple[dict[str, Any], dict[str, Any]]],
    ) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS medicines (
                    version TEXT NOT NULL,
                    sku_id TEXT NOT NULL,
                    brand_name TEXT NOT NULL,
                    pharmacy_name TEXT NOT NULL,
                    raw_composition TEXT NOT NULL,
                    composition_signature TEXT NOT NULL,
                    salt_hash TEXT NOT NULL,
                    mrp REAL NOT NULL,
                    pack_size INTEGER NOT NULL,
                    unit_price REAL NOT NULL,
                    total_active_mg REAL NOT NULL,
                    price_per_mg REAL NOT NULL,
                    therapeutic_class TEXT NOT NULL,
                    is_generic INTEGER NOT NULL,
                    regulatory_status TEXT NOT NULL,
                    banned_countries TEXT NOT NULL,
                    restricted_countries TEXT NOT NULL,
                    approved_countries TEXT NOT NULL,
                    url TEXT NOT NULL,
                    PRIMARY KEY (version, sku_id, pharmacy_name)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS medicine_country_status (
                    version TEXT NOT NULL,
                    sku_id TEXT NOT NULL,
                    brand_name TEXT NOT NULL,
                    ingredient TEXT NOT NULL,
                    country TEXT NOT NULL,
                    authority TEXT NOT NULL,
                    status TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    year TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS banned_reference_drugs (
                    ingredient TEXT PRIMARY KEY,
                    summary TEXT NOT NULL,
                    banned_countries TEXT NOT NULL,
                    restricted_countries TEXT NOT NULL,
                    approved_countries TEXT NOT NULL
                )
                """
            )

            conn.execute("DELETE FROM medicines WHERE version = ?", (version,))
            conn.execute("DELETE FROM medicine_country_status WHERE version = ?", (version,))

            med_rows = []
            country_rows = []
            for rec, reg in enriched_records:
                med_rows.append(
                    (
                        version,
                        rec["sku_id"],
                        rec["brand_name"],
                        rec["pharmacy_name"],
                        rec["raw_composition"],
                        rec["composition_signature"],
                        rec["salt_hash"],
                        rec["mrp"],
                        rec["pack_size"],
                        rec["unit_price"],
                        rec["total_active_mg"],
                        rec["price_per_mg"],
                        rec["therapeutic_class"],
                        1 if rec["is_generic"] else 0,
                        rec["regulatory_status"],
                        rec["banned_countries"],
                        rec["restricted_countries"],
                        rec["approved_countries"],
                        rec["url"],
                    )
                )
                for entry in reg["banned_or_restricted"] + reg["approved"]:
                    country_rows.append(
                        (
                            version,
                            rec["sku_id"],
                            rec["brand_name"],
                            entry["ingredient"],
                            entry["country"],
                            entry["authority"],
                            entry["status"],
                            entry["reason"],
                            entry["year"],
                        )
                    )

            conn.executemany(
                """
                INSERT INTO medicines VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                med_rows,
            )
            conn.executemany(
                """
                INSERT INTO medicine_country_status VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                country_rows,
            )

            conn.execute("DELETE FROM banned_reference_drugs")
            conn.executemany(
                """
                INSERT INTO banned_reference_drugs VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (
                        item["ingredient"],
                        item["summary"],
                        "; ".join(item["banned_countries"]),
                        "; ".join(item["restricted_countries"]),
                        "; ".join(item["approved_countries"]),
                    )
                    for item in RegulatoryRegistry.list_notable_drugs()
                ],
            )
            conn.commit()

    def save_snapshot(
        self,
        catalogs: Iterable[PharmacyCatalog],
        version: str | None = None,
    ) -> SnapshotInfo:
        """Persist combined PharmacyCatalogs into versioned JSON, CSV, and SQLite snapshots."""
        manifest = self._load_manifest()
        ver = version or self._next_version(manifest)

        medicines: list[Medicine] = []
        pharmacies: list[str] = []
        for catalog in catalogs:
            pharmacies.append(catalog.pharmacy_name)
            medicines.extend(catalog.medicines)

        timestamp = datetime.now(timezone.utc).isoformat()
        json_file = self.store_dir / f"drug_master_{ver}.json"
        csv_file = self.store_dir / f"drug_master_{ver}.csv"

        enriched = [self._enrich_record(m) for m in medicines]
        unique_hashes = {m.salt_hash for m in medicines if m.salt_hash}
        payload = {
            "version": ver,
            "created_at": timestamp,
            "pharmacies": sorted(set(pharmacies)),
            "total_listings": len(medicines),
            "unique_canonical_drugs": len(unique_hashes),
            "records": [rec for rec, _ in enriched],
        }
        with json_file.open("w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)

        with csv_file.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(self.CSV_COLUMNS))
            writer.writeheader()
            for rec, _ in enriched:
                writer.writerow({col: rec[col] for col in self.CSV_COLUMNS})

        self._sync_sqlite(ver, enriched)

        info = SnapshotInfo(
            version=ver,
            created_at=timestamp,
            total_listings=len(medicines),
            unique_canonical_drugs=len(unique_hashes),
            pharmacies=sorted(set(pharmacies)),
            json_path=str(json_file),
            csv_path=str(csv_file),
            db_path=str(self.db_path),
        )

        # Replace existing version metadata if explicitly overwritten, else append
        versions = [v for v in manifest.get("versions", []) if v.get("version") != ver]
        versions.append(info.to_dict())
        manifest["latest"] = ver
        manifest["versions"] = versions
        self._save_manifest(manifest)
        return info

    def list_versions(self) -> list[dict[str, Any]]:
        """Return manifest entries for all stored snapshot versions."""
        return list(self._load_manifest().get("versions", []))

    def load_snapshot(self, version: str | None = None) -> tuple[pd.DataFrame, list[Medicine]]:
        """Load a snapshot version (latest by default) as a Pandas DataFrame and Medicine list."""
        manifest = self._load_manifest()
        target_version = version or manifest.get("latest")
        if not target_version:
            raise FileNotFoundError("No drug master snapshots exist in store.")

        json_file = self.store_dir / f"drug_master_{target_version}.json"
        csv_file = self.store_dir / f"drug_master_{target_version}.csv"
        if not json_file.exists() or not csv_file.exists():
            raise FileNotFoundError(f"Snapshot files for version {target_version!r} not found.")

        with json_file.open("r", encoding="utf-8") as fh:
            payload = json.load(fh)
        medicines = [Medicine.from_dict(rec) for rec in payload.get("records", [])]
        df = pd.read_csv(csv_file)
        return df, medicines

    def diff_versions(self, old_version: str, new_version: str) -> pd.DataFrame:
        """Compute MRP and price-per-mg deltas for matching SKUs across two snapshots."""
        df_old, _ = self.load_snapshot(old_version)
        df_new, _ = self.load_snapshot(new_version)

        merged = pd.merge(
            df_old[["sku_id", "pharmacy_name", "brand_name", "mrp", "price_per_mg"]],
            df_new[["sku_id", "pharmacy_name", "brand_name", "mrp", "price_per_mg"]],
            on=["sku_id", "pharmacy_name"],
            suffixes=(f"_{old_version}", f"_{new_version}"),
            how="outer",
        )
        merged["mrp_delta"] = (
            merged[f"mrp_{new_version}"] - merged[f"mrp_{old_version}"]
        )
        return merged
