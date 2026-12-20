"""HTTP web server & REST API for the Pharmaceutical Drug Price & Generic Substitute Recommender."""

from __future__ import annotations

import json
import mimetypes
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .crawler import MockPharmacyServer
from .engine import SubstitutionEngine
from .metrics import EvaluationReport, EvaluationSuite
from .models import Medicine, PharmacyCatalog
from .parser import SaltParser
from .regulatory import RegulatoryRegistry
from .repository import DrugMasterStore, SnapshotInfo


class PharmaWebState:
    """Thread-safe application state holding the active catalogs, engine, store, and metrics."""

    def __init__(self, store_dir: str | Path = "data/snapshots", rate_limit_delay: float = 0.01) -> None:
        self.lock = threading.RLock()
        self.store = DrugMasterStore(store_dir=store_dir)
        self.rate_limit_delay = rate_limit_delay

        self.catalogs: list[PharmacyCatalog] = []
        self.telemetry: list[dict[str, Any]] = []
        self.medicines: list[Medicine] = []
        self.snapshot_info: SnapshotInfo | None = None
        self.engine: SubstitutionEngine | None = None
        self.report: EvaluationReport | None = None

        self.run_crawl()

    def run_crawl(self) -> dict[str, Any]:
        """Crawl all mock pharmacy catalogs, save a versioned snapshot, and refresh analytics."""
        with self.lock:
            with MockPharmacyServer(page_size=6, simulate_429=True, in_memory=True) as server:
                scrapers = server.build_scrapers(rate_limit_delay=self.rate_limit_delay)
                try:
                    catalogs = [scraper.crawl() for scraper in scrapers]
                    telemetry = [dict(scraper.crawl_stats) for scraper in scrapers]
                finally:
                    for scraper in scrapers:
                        scraper.close()

            snapshot_info = self.store.save_snapshot(catalogs)
            df, medicines = self.store.load_snapshot(snapshot_info.version)
            engine = SubstitutionEngine(df)
            report = EvaluationSuite(medicines=medicines, engine=engine).evaluate(
                benchmark_iterations=100
            )

            self.catalogs = catalogs
            self.telemetry = telemetry
            self.snapshot_info = snapshot_info
            self.medicines = medicines
            self.engine = engine
            self.report = report
            return self.get_overview()

    def get_overview(self) -> dict[str, Any]:
        """Return full dashboard state: metrics, variance matrices, telemetry, and snapshots."""
        with self.lock:
            assert self.engine is not None and self.report is not None and self.snapshot_info is not None
            ranked_catalogs = sorted(self.catalogs)
            catalog_ranking = [
                {
                    "rank": idx,
                    "pharmacy_name": cat.pharmacy_name,
                    "sku_count": len(cat),
                    "unique_formulas": len(cat.unique_salt_hashes),
                    "mean_price_per_mg": cat.mean_price_per_mg,
                }
                for idx, cat in enumerate(ranked_catalogs, start=1)
            ]

            variance_records = self.engine.compute_salt_variance_matrix().to_dict(orient="records")
            dispersion_records = self.engine.compute_therapeutic_dispersion_matrix().to_dict(
                orient="records"
            )
            branded_examples = [
                "Crocin Advance Plus",
                "Augmentin 625 Duo",
                "Pan-D",
                "Pioz 15",
                "Nise 100",
                "Novalgin 500",
            ]

            return {
                "snapshot": self.snapshot_info.to_dict(),
                "snapshots": self.store.list_versions(),
                "telemetry": self.telemetry,
                "catalog_ranking": catalog_ranking,
                "metrics": self.report.to_dict(),
                "therapeutic_dispersion": dispersion_records,
                "salt_variance": variance_records,
                "popular_queries": branded_examples,
            }

    def recommend(self, query: str, top_k: int = 5) -> dict[str, Any]:
        """Find top-k substitutes and pairwise NumPy savings matrix for a query."""
        with self.lock:
            assert self.engine is not None
            rec = self.engine.recommend_substitutes(query, top_k=top_k)
            salt_hash = rec.get("salt_hash", "")
            matrix_data: dict[str, Any] | None = None

            if salt_hash and salt_hash in self.engine._hash_partitions:
                mat, labels = self.engine.compute_savings_matrix(salt_hash)
                matrix_data = {
                    "labels": labels,
                    "matrix": mat.tolist(),
                }

            # Also include ingredient pill breakdown
            matching_med = next((m for m in self.medicines if m.salt_hash == salt_hash), None)
            if matching_med is not None:
                ingredients = [
                    {**ing.to_dict(), "canonical_label": ing.canonical_label}
                    for ing in matching_med.ingredients
                ]
                regulatory_status = RegulatoryRegistry.lookup_ingredients(matching_med.ingredients)
            else:
                parsed_ings = SaltParser.parse(query)
                ingredients = [
                    {**ing.to_dict(), "canonical_label": ing.canonical_label}
                    for ing in parsed_ings
                ]
                regulatory_status = RegulatoryRegistry.search(query, catalog_medicines=self.medicines)

            return {
                **rec,
                "ingredients": ingredients,
                "savings_matrix": matrix_data,
                "regulatory_status": regulatory_status,
            }

    def get_regulatory(self, query: str) -> dict[str, Any]:
        """Lookup global banned/restricted vs. approved country status for a drug or salt."""
        with self.lock:
            return RegulatoryRegistry.search(query, catalog_medicines=self.medicines)

    def list_notable_regulatory(self) -> dict[str, Any]:
        """Return notable drugs with bans or restrictions across countries."""
        return {"notable": RegulatoryRegistry.list_notable_drugs()}

    def list_catalog(
        self,
        pharmacy: str = "",
        therapeutic_class: str = "",
        kind: str = "",
        search: str = "",
    ) -> dict[str, Any]:
        """Return filtered medicine catalog items plus available filter facets."""
        with self.lock:
            pharm_filter = pharmacy.strip().lower()
            class_filter = therapeutic_class.strip().lower()
            kind_filter = kind.strip().lower()
            search_filter = search.strip().lower()

            items = []
            for med in self.medicines:
                if pharm_filter and med.pharmacy_name.lower() != pharm_filter:
                    continue
                if class_filter and med.therapeutic_class.lower() != class_filter:
                    continue
                if kind_filter == "generic" and not med.is_generic:
                    continue
                if kind_filter == "branded" and med.is_generic:
                    continue
                if search_filter:
                    haystack = (
                        f"{med.sku_id} {med.brand_name} {med.raw_composition} "
                        f"{med.composition_signature} {med.therapeutic_class}"
                    ).lower()
                    if search_filter not in haystack:
                        continue
                item_dict = med.to_dict()
                reg = RegulatoryRegistry.lookup_ingredients(med.ingredients)
                item_dict["regulatory_overall"] = reg["overall_status"]
                item_dict["banned_countries"] = [
                    e["country"] for e in reg["banned_or_restricted"] if e["status"] == "banned"
                ]
                items.append(item_dict)

            return {
                "total": len(items),
                "items": items,
                "facets": {
                    "pharmacies": sorted({m.pharmacy_name for m in self.medicines}),
                    "therapeutic_classes": sorted({m.therapeutic_class for m in self.medicines}),
                },
            }

    def parse_composition(self, raw_composition: str) -> dict[str, Any]:
        """Run SaltParser on arbitrary user input and match against the active catalog."""
        with self.lock:
            ingredients = SaltParser.parse(raw_composition)
            sig = " + ".join(ing.canonical_label for ing in ingredients)
            salt_hash = SaltParser.parse_to_hash(raw_composition)
            matches = (
                [m.to_dict() for m in self.medicines if m.salt_hash == salt_hash]
                if salt_hash
                else []
            )
            matches.sort(key=lambda item: (item["price_per_mg"], item["unit_price"]))
            return {
                "raw_composition": raw_composition,
                "ingredients": [
                    {**ing.to_dict(), "canonical_label": ing.canonical_label}
                    for ing in ingredients
                ],
                "composition_signature": sig,
                "salt_hash": salt_hash,
                "matching_skus": matches,
            }


def create_request_handler(state: PharmaWebState, web_dir: Path) -> type[BaseHTTPRequestHandler]:
    """Build a BaseHTTPRequestHandler bound to PharmaWebState and static web_dir."""

    resolved_web_dir = web_dir.resolve()

    class PharmaHTTPHandler(BaseHTTPRequestHandler):
        def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_file(self, file_path: Path, download_name: str | None = None) -> None:
            if not file_path.exists() or not file_path.is_file():
                self._send_json({"error": "File not found"}, status=HTTPStatus.NOT_FOUND)
                return

            content = file_path.read_bytes()
            mime_type, _ = mimetypes.guess_type(str(file_path))
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", mime_type or "application/octet-stream")
            self.send_header("Content-Length", str(len(content)))
            if download_name:
                self.send_header(
                    "Content-Disposition", f'attachment; filename="{download_name}"'
                )
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            query = parse_qs(parsed.query)

            if path == "/api/overview":
                self._send_json(state.get_overview())
                return

            if path == "/api/recommend":
                q = query.get("q", [""])[0].strip()
                if not q:
                    self._send_json({"error": "Query parameter 'q' is required."}, status=HTTPStatus.BAD_REQUEST)
                    return
                try:
                    top_k = max(1, min(20, int(query.get("top_k", ["5"])[0])))
                except ValueError:
                    top_k = 5
                self._send_json(state.recommend(q, top_k=top_k))
                return

            if path == "/api/catalog":
                self._send_json(
                    state.list_catalog(
                        pharmacy=query.get("pharmacy", [""])[0],
                        therapeutic_class=query.get("therapeutic_class", [""])[0],
                        kind=query.get("kind", [""])[0],
                        search=query.get("search", [""])[0],
                    )
                )
                return

            if path == "/api/snapshots":
                self._send_json({"versions": state.store.list_versions()})
                return

            if path == "/api/regulatory":
                q = query.get("q", [""])[0].strip()
                if not q:
                    self._send_json({"error": "Query parameter 'q' is required."}, status=HTTPStatus.BAD_REQUEST)
                    return
                self._send_json(state.get_regulatory(q))
                return

            if path == "/api/regulatory/notable":
                self._send_json(state.list_notable_regulatory())
                return

            if path == "/api/database/sqlite":
                self._send_file(state.store.db_path, download_name="drug_master.db")
                return

            if path.startswith("/api/snapshots/"):
                parts = [p for p in path.split("/") if p]
                # Expected: ["api", "snapshots", "<version>", "csv"|"json"]
                if len(parts) == 4 and parts[3] in ("csv", "json"):
                    version, ext = parts[2], parts[3]
                    if not version.replace("_", "").replace("-", "").isalnum():
                        self._send_json({"error": "Invalid version"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    target = state.store.store_dir / f"drug_master_{version}.{ext}"
                    self._send_file(target, download_name=target.name)
                    return
                self._send_json({"error": "Invalid snapshot endpoint"}, status=HTTPStatus.NOT_FOUND)
                return

            # Static asset routing
            rel_path = "index.html" if path in ("", "/") else path.lstrip("/")
            candidate = (resolved_web_dir / rel_path).resolve()
            if not str(candidate).startswith(str(resolved_web_dir)):
                self._send_json({"error": "Forbidden"}, status=HTTPStatus.FORBIDDEN)
                return
            self._send_file(candidate)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = unquote(parsed.path)

            if path == "/api/crawl":
                overview = state.run_crawl()
                self._send_json(overview)
                return

            if path == "/api/parse":
                content_len = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(content_len) if content_len > 0 else b"{}"
                try:
                    payload = json.loads(raw_body.decode("utf-8"))
                except json.JSONDecodeError:
                    self._send_json({"error": "Invalid JSON body"}, status=HTTPStatus.BAD_REQUEST)
                    return
                raw_comp = str(payload.get("composition", ""))
                self._send_json(state.parse_composition(raw_comp))
                return

            self._send_json({"error": "Endpoint not found"}, status=HTTPStatus.NOT_FOUND)

        def log_message(self, format: str, *args: Any) -> None:
            return

    return PharmaHTTPHandler


def run_web_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    store_dir: str | Path = "data/snapshots",
    web_dir: str | Path = "web",
) -> None:
    """Start the blocking ThreadingHTTPServer for PharmaLens."""
    state = PharmaWebState(store_dir=store_dir)
    handler_cls = create_request_handler(state, Path(web_dir))
    server = ThreadingHTTPServer((host, port), handler_cls)
    actual_port = server.server_address[1]
    print(f"PharmaLens Web App running at http://{host}:{actual_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down PharmaLens server...")
    finally:
        server.shutdown()
        server.server_close()
