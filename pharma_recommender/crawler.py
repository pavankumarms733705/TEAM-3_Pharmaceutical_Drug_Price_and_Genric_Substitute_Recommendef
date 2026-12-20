"""Multi-pharmacy OOP crawler with pagination, rate limiting, and local mock HTTP servers."""

from __future__ import annotations

import html
import io
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup
from requests.adapters import BaseAdapter
from requests.structures import CaseInsensitiveDict

from .models import Medicine, PharmacyCatalog
from .parser import SaltParser


@dataclass(frozen=True)
class MockProductSpec:
    """Internal catalog record used by MockPharmacyServer and ground-truth evaluation."""

    sku_id: str
    brand_name: str
    pharmacy_name: str
    raw_composition: str
    expected_signature: str
    mrp: float
    pack_size: int
    therapeutic_class: str
    is_generic: bool


class BasePharmacyScraper(ABC):
    """Abstract base scraper handling session management, rate limits, retries, and pagination."""

    def __init__(
        self,
        pharmacy_name: str,
        base_url: str,
        rate_limit_delay: float = 0.05,
        max_retries: int = 3,
        backoff_factor: float = 0.05,
        timeout: float = 5.0,
        user_agent: str = "PharmaGenericBot/1.0 (+https://example.org/ngo-crawler)",
    ) -> None:
        self.pharmacy_name = pharmacy_name
        self.base_url = base_url.rstrip("/")
        self.rate_limit_delay = max(0.0, float(rate_limit_delay))
        self.max_retries = max(0, int(max_retries))
        self.backoff_factor = max(0.0, float(backoff_factor))
        self.timeout = float(timeout)

        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent})

        self._last_request_ts: float | None = None
        self.crawl_stats: dict[str, Any] = {
            "pharmacy": self.pharmacy_name,
            "requests_made": 0,
            "pages_fetched": 0,
            "retries_triggered": 0,
            "rate_limit_waits": 0,
            "total_sleep_seconds": 0.0,
            "items_scraped": 0,
        }

    def _throttle(self) -> None:
        """Enforce minimum delay between consecutive HTTP requests."""
        if self._last_request_ts is not None and self.rate_limit_delay > 0:
            elapsed = time.monotonic() - self._last_request_ts
            remaining = self.rate_limit_delay - elapsed
            if remaining > 0:
                time.sleep(remaining)
                self.crawl_stats["rate_limit_waits"] += 1
                self.crawl_stats["total_sleep_seconds"] = round(
                    self.crawl_stats["total_sleep_seconds"] + remaining, 4
                )

    def _get_with_retry(self, url: str) -> str:
        """Execute HTTP GET with rate-limiting, 429 Retry-After respect, and exponential backoff."""
        attempt = 0
        while True:
            self._throttle()
            self._last_request_ts = time.monotonic()
            self.crawl_stats["requests_made"] += 1

            response = self.session.get(url, timeout=self.timeout)
            if response.status_code == 200:
                return response.text

            if response.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                self.crawl_stats["retries_triggered"] += 1
                retry_after = response.headers.get("Retry-After")
                if retry_after is not None:
                    try:
                        wait_sec = float(retry_after)
                    except ValueError:
                        wait_sec = self.backoff_factor * (2**attempt)
                else:
                    wait_sec = self.backoff_factor * (2**attempt)

                if wait_sec > 0:
                    time.sleep(wait_sec)
                    self.crawl_stats["total_sleep_seconds"] = round(
                        self.crawl_stats["total_sleep_seconds"] + wait_sec, 4
                    )
                attempt += 1
                continue

            response.raise_for_status()

    @abstractmethod
    def build_page_url(self, page: int) -> str:
        """Construct the paginated URL for a given 1-indexed page."""

    @abstractmethod
    def parse_products(self, soup: BeautifulSoup, page_url: str) -> list[Medicine]:
        """Extract normalized Medicine entities from a parsed BeautifulSoup page."""

    @abstractmethod
    def has_next_page(self, soup: BeautifulSoup, current_page: int) -> bool:
        """Return True if another catalog page follows current_page."""

    def crawl(self, max_pages: int = 20) -> PharmacyCatalog:
        """Crawl paginated pharmacy pages responsibly and return a PharmacyCatalog."""
        catalog = PharmacyCatalog(pharmacy_name=self.pharmacy_name)
        page = 1
        while page <= max_pages:
            page_url = self.build_page_url(page)
            raw_html = self._get_with_retry(page_url)
            self.crawl_stats["pages_fetched"] += 1

            soup = BeautifulSoup(raw_html, "html.parser")
            products = self.parse_products(soup, page_url)
            if not products:
                break

            catalog.extend(products)
            self.crawl_stats["items_scraped"] = len(catalog)

            if not self.has_next_page(soup, page):
                break
            page += 1

        return catalog

    def close(self) -> None:
        self.session.close()


class MedMartScraper(BasePharmacyScraper):
    """Scraper for MedMart-style card-based pharmacy catalogs."""

    def __init__(self, base_url: str, **kwargs: Any) -> None:
        super().__init__(pharmacy_name="MedMart", base_url=base_url, **kwargs)

    def build_page_url(self, page: int) -> str:
        return f"{self.base_url}/catalog?page={page}"

    def parse_products(self, soup: BeautifulSoup, page_url: str) -> list[Medicine]:
        items: list[Medicine] = []
        for card in soup.select("article.med-card"):
            sku_id = str(card.get("data-sku", "")).strip()
            brand = card.select_one(".brand-title").get_text(strip=True)
            raw_comp = card.select_one(".salt-comp").get_text(strip=True)
            mrp_text = card.select_one(".mrp-price").get_text(strip=True)
            pack_text = card.select_one(".pack-info").get_text(strip=True)
            ther_class = card.select_one(".therapeutic-tag").get_text(strip=True)
            is_generic = str(card.get("data-generic", "false")).lower() == "true"

            ingredients = SaltParser.parse(raw_comp)
            items.append(
                Medicine(
                    sku_id=sku_id,
                    brand_name=brand,
                    pharmacy_name=self.pharmacy_name,
                    raw_composition=raw_comp,
                    ingredients=ingredients,
                    mrp=SaltParser.parse_mrp(mrp_text),
                    pack_size=SaltParser.parse_pack_size(pack_text),
                    therapeutic_class=ther_class,
                    is_generic=is_generic,
                    url=f"{page_url}#{sku_id}",
                )
            )
        return items

    def has_next_page(self, soup: BeautifulSoup, current_page: int) -> bool:
        return soup.select_one('a.next-page[rel="next"]') is not None


class CarePlusScraper(BasePharmacyScraper):
    """Scraper for CarePlus-style tabular pharmacy catalogs."""

    def __init__(self, base_url: str, **kwargs: Any) -> None:
        super().__init__(pharmacy_name="CarePlus", base_url=base_url, **kwargs)

    def build_page_url(self, page: int) -> str:
        return f"{self.base_url}/drugs?p={page}"

    def parse_products(self, soup: BeautifulSoup, page_url: str) -> list[Medicine]:
        items: list[Medicine] = []
        for row in soup.select("table.catalog-table tr.sku-row"):
            sku_id = str(row.get("data-id", "")).strip()
            brand = row.select_one("td.col-brand").get_text(strip=True)
            raw_comp = row.select_one("td.col-formula").get_text(strip=True)
            mrp_text = row.select_one("td.col-mrp").get_text(strip=True)
            pack_text = row.select_one("td.col-pack").get_text(strip=True)
            ther_class = row.select_one("td.col-class").get_text(strip=True)
            is_generic = "generic" in row.get("class", [])

            ingredients = SaltParser.parse(raw_comp)
            items.append(
                Medicine(
                    sku_id=sku_id,
                    brand_name=brand,
                    pharmacy_name=self.pharmacy_name,
                    raw_composition=raw_comp,
                    ingredients=ingredients,
                    mrp=SaltParser.parse_mrp(mrp_text),
                    pack_size=SaltParser.parse_pack_size(pack_text),
                    therapeutic_class=ther_class,
                    is_generic=is_generic,
                    url=f"{page_url}#{sku_id}",
                )
            )
        return items

    def has_next_page(self, soup: BeautifulSoup, current_page: int) -> bool:
        pager = soup.select_one("div.pager")
        if pager is None:
            return False
        return str(pager.get("data-has-more", "false")).lower() == "true"


class JanAushadhiScraper(BasePharmacyScraper):
    """Scraper for JanAushadhi-style public generic pharmacy catalogs."""

    def __init__(self, base_url: str, **kwargs: Any) -> None:
        super().__init__(pharmacy_name="JanAushadhi", base_url=base_url, **kwargs)

    def build_page_url(self, page: int) -> str:
        return f"{self.base_url}/generics?pg={page}"

    def parse_products(self, soup: BeautifulSoup, page_url: str) -> list[Medicine]:
        items: list[Medicine] = []
        for li in soup.select("ul.janaushadhi-list li.generic-sku"):
            sku_id = str(li.get("data-code", "")).strip()
            brand = li.select_one(".generic-name").get_text(strip=True)
            raw_comp = li.select_one(".composition-text").get_text(strip=True)
            mrp_text = li.select_one(".unit-price").get_text(strip=True)
            pack_text = li.select_one(".pack-qty").get_text(strip=True)
            ther_class = li.select_one(".cat-label").get_text(strip=True)

            ingredients = SaltParser.parse(raw_comp)
            items.append(
                Medicine(
                    sku_id=sku_id,
                    brand_name=brand,
                    pharmacy_name=self.pharmacy_name,
                    raw_composition=raw_comp,
                    ingredients=ingredients,
                    mrp=SaltParser.parse_mrp(mrp_text),
                    pack_size=SaltParser.parse_pack_size(pack_text),
                    therapeutic_class=ther_class,
                    is_generic=True,
                    url=f"{page_url}#{sku_id}",
                )
            )
        return items

    def has_next_page(self, soup: BeautifulSoup, current_page: int) -> bool:
        pager = soup.select_one("div.pagination")
        if pager is None:
            return False
        total_pages = int(pager.get("data-total-pages", "1"))
        return current_page < total_pages


def build_benchmark_catalog_specs() -> list[MockProductSpec]:
    """Return realistic multi-pharmacy dataset spanning 6 therapeutic classes & 18 canonical formulas."""
    # Pack size is standardized to 10 tablets/capsules per strip for clean MRP comparison,
    # while still exercising varied pack text parsing (e.g. 10 tabs, 15 tabs) and per-mg normalization.
    return [
        # --- 1. Paracetamol 500mg + Caffeine 30mg (Analgesic) ---
        MockProductSpec(
            "MM-001", "Crocin Advance Plus", "MedMart",
            "Paracetamol 500mg + Caffeine 30mg",
            "caffeine:30mg + paracetamol:500mg",
            48.0, 10, "Analgesic", False,
        ),
        MockProductSpec(
            "CP-001", "Metacin Ex", "CarePlus",
            "Caffeine 30 mg + Acetaminophen IP 500 mg",
            "caffeine:30mg + paracetamol:500mg",
            44.0, 10, "Analgesic", False,
        ),
        MockProductSpec(
            "MM-002", "ParaCaff Generic", "MedMart",
            "Paracetamol IP (500mg) + Caffeine (30mg)",
            "caffeine:30mg + paracetamol:500mg",
            18.0, 10, "Analgesic", True,
        ),
        MockProductSpec(
            "JA-001", "JA Paracetamol-Caffeine", "JanAushadhi",
            "Paracetamol 500mg + Caffeine 30mg",
            "caffeine:30mg + paracetamol:500mg",
            11.0, 10, "Analgesic", True,
        ),
        # --- 2. Paracetamol 650mg (Analgesic) ---
        MockProductSpec(
            "MM-003", "Dolo 650", "MedMart",
            "Paracetamol IP 650mg",
            "paracetamol:650mg",
            34.0, 15, "Analgesic", False,
        ),
        MockProductSpec(
            "CP-002", "Calpol 650", "CarePlus",
            "Acetaminophen 650 mg",
            "paracetamol:650mg",
            32.0, 15, "Analgesic", False,
        ),
        MockProductSpec(
            "JA-002", "JA Paracetamol 650", "JanAushadhi",
            "Paracetamol 650mg",
            "paracetamol:650mg",
            12.0, 15, "Analgesic", True,
        ),
        # --- 3. Ibuprofen 400mg + Paracetamol 325mg (Analgesic) ---
        MockProductSpec(
            "MM-004", "Combiflam", "MedMart",
            "Ibuprofen 400mg + Paracetamol 325mg",
            "ibuprofen:400mg + paracetamol:325mg",
            45.0, 20, "Analgesic", False,
        ),
        MockProductSpec(
            "CP-003", "Ibugesic Plus", "CarePlus",
            "Paracetamol 325mg + Ibuprofen IP 400mg",
            "ibuprofen:400mg + paracetamol:325mg",
            42.0, 20, "Analgesic", False,
        ),
        MockProductSpec(
            "JA-003", "JA Ibuprofen-Para", "JanAushadhi",
            "Ibuprofen 400mg + Paracetamol 325mg",
            "ibuprofen:400mg + paracetamol:325mg",
            14.0, 20, "Analgesic", True,
        ),
        # --- 4. Amoxicillin 500mg + Clavulanic Acid 125mg (Antibiotic) ---
        MockProductSpec(
            "MM-005", "Augmentin 625 Duo", "MedMart",
            "Amoxicillin Trihydrate 500mg + Potassium Clavulanate 125mg",
            "amoxicillin:500mg + clavulanic acid:125mg",
            220.0, 10, "Antibiotic", False,
        ),
        MockProductSpec(
            "CP-004", "Clavam 625", "CarePlus",
            "Amoxycillin 500 mg + Clavulanate Potassium 125 mg",
            "amoxicillin:500mg + clavulanic acid:125mg",
            205.0, 10, "Antibiotic", False,
        ),
        MockProductSpec(
            "MM-006", "Moxclav 625 Generic", "MedMart",
            "Amoxicillin 500mg + Clavulanic Acid 125mg",
            "amoxicillin:500mg + clavulanic acid:125mg",
            98.0, 10, "Antibiotic", True,
        ),
        MockProductSpec(
            "JA-004", "JA Amoxi-Clav 625", "JanAushadhi",
            "Amoxicillin 500mg + Clavulanic Acid 125mg",
            "amoxicillin:500mg + clavulanic acid:125mg",
            58.0, 10, "Antibiotic", True,
        ),
        # --- 5. Azithromycin 500mg (Antibiotic) ---
        MockProductSpec(
            "MM-007", "Azithral 500", "MedMart",
            "Azithromycin Dihydrate 500mg",
            "azithromycin:500mg",
            132.0, 5, "Antibiotic", False,
        ),
        MockProductSpec(
            "CP-005", "Azee 500", "CarePlus",
            "Azithromycin IP 500 mg",
            "azithromycin:500mg",
            126.0, 5, "Antibiotic", False,
        ),
        MockProductSpec(
            "JA-005", "JA Azithromycin 500", "JanAushadhi",
            "Azithromycin 500mg",
            "azithromycin:500mg",
            42.0, 5, "Antibiotic", True,
        ),
        # --- 6. Cefixime 200mg (Antibiotic) ---
        MockProductSpec(
            "MM-008", "Taxim-O 200", "MedMart",
            "Cefixime IP 200mg",
            "cefixime:200mg",
            118.0, 10, "Antibiotic", False,
        ),
        MockProductSpec(
            "CP-006", "Zifi 200", "CarePlus",
            "Cefixime 200 mg",
            "cefixime:200mg",
            112.0, 10, "Antibiotic", False,
        ),
        MockProductSpec(
            "JA-006", "JA Cefixime 200", "JanAushadhi",
            "Cefixime 200mg",
            "cefixime:200mg",
            39.0, 10, "Antibiotic", True,
        ),
        # --- 7. Metformin 500mg + Glimepiride 2mg (Antidiabetic) ---
        MockProductSpec(
            "MM-009", "Glycomet-GP 2", "MedMart",
            "Metformin Hydrochloride 500mg + Glimepiride 2mg",
            "glimepiride:2mg + metformin:500mg",
            152.0, 15, "Antidiabetic", False,
        ),
        MockProductSpec(
            "CP-007", "Amaryl M2", "CarePlus",
            "Glimepiride 2mg + Metformin HCl 500mg",
            "glimepiride:2mg + metformin:500mg",
            165.0, 15, "Antidiabetic", False,
        ),
        MockProductSpec(
            "JA-007", "JA Glimepiride-Metformin", "JanAushadhi",
            "Metformin 500mg + Glimepiride 2mg",
            "glimepiride:2mg + metformin:500mg",
            28.0, 15, "Antidiabetic", True,
        ),
        # --- 8. Metformin 500mg (Antidiabetic) ---
        MockProductSpec(
            "MM-010", "Glycomet 500 SR", "MedMart",
            "Metformin Hydrochloride IP 500mg",
            "metformin:500mg",
            48.0, 20, "Antidiabetic", False,
        ),
        MockProductSpec(
            "CP-008", "Cetapin XR 500", "CarePlus",
            "Metformin HCl 500 mg",
            "metformin:500mg",
            46.0, 20, "Antidiabetic", False,
        ),
        MockProductSpec(
            "JA-008", "JA Metformin 500", "JanAushadhi",
            "Metformin 500mg",
            "metformin:500mg",
            14.0, 20, "Antidiabetic", True,
        ),
        # --- 9. Sitagliptin 50mg + Metformin 500mg (Antidiabetic) ---
        MockProductSpec(
            "MM-011", "Janumet 50/500", "MedMart",
            "Sitagliptin 50mg + Metformin HCl 500mg",
            "metformin:500mg + sitagliptin:50mg",
            290.0, 14, "Antidiabetic", False,
        ),
        MockProductSpec(
            "CP-009", "Istamet 50/500", "CarePlus",
            "Metformin 500mg + Sitagliptin 50mg",
            "metformin:500mg + sitagliptin:50mg",
            265.0, 14, "Antidiabetic", False,
        ),
        MockProductSpec(
            "JA-009", "JA Sitagliptin-Metformin", "JanAushadhi",
            "Sitagliptin 50mg + Metformin 500mg",
            "metformin:500mg + sitagliptin:50mg",
            84.0, 14, "Antidiabetic", True,
        ),
        # --- 10. Atorvastatin 20mg (Cardiovascular) ---
        MockProductSpec(
            "MM-012", "Atorva 20", "MedMart",
            "Atorvastatin Calcium 20mg",
            "atorvastatin:20mg",
            148.0, 15, "Cardiovascular", False,
        ),
        MockProductSpec(
            "CP-010", "Storvas 20", "CarePlus",
            "Atorvastatin IP 20 mg",
            "atorvastatin:20mg",
            142.0, 15, "Cardiovascular", False,
        ),
        MockProductSpec(
            "JA-010", "JA Atorvastatin 20", "JanAushadhi",
            "Atorvastatin 20mg",
            "atorvastatin:20mg",
            19.0, 15, "Cardiovascular", True,
        ),
        # --- 11. Telmisartan 40mg (Cardiovascular) ---
        MockProductSpec(
            "MM-013", "Telma 40", "MedMart",
            "Telmisartan IP 40mg",
            "telmisartan:40mg",
            182.0, 15, "Cardiovascular", False,
        ),
        MockProductSpec(
            "CP-011", "Tazloc 40", "CarePlus",
            "Telmisartan 40 mg",
            "telmisartan:40mg",
            174.0, 15, "Cardiovascular", False,
        ),
        MockProductSpec(
            "JA-011", "JA Telmisartan 40", "JanAushadhi",
            "Telmisartan 40mg",
            "telmisartan:40mg",
            22.0, 15, "Cardiovascular", True,
        ),
        # --- 12. Amlodipine 5mg (Cardiovascular) ---
        MockProductSpec(
            "MM-014", "Amlong 5", "MedMart",
            "Amlodipine Besylate 5mg",
            "amlodipine:5mg",
            44.0, 15, "Cardiovascular", False,
        ),
        MockProductSpec(
            "CP-012", "Amlokind 5", "CarePlus",
            "Amlodipine 5mg",
            "amlodipine:5mg",
            38.0, 15, "Cardiovascular", False,
        ),
        MockProductSpec(
            "JA-012", "JA Amlodipine 5", "JanAushadhi",
            "Amlodipine 5mg",
            "amlodipine:5mg",
            7.5, 15, "Cardiovascular", True,
        ),
        # --- 13. Pantoprazole 40mg + Domperidone 30mg (Gastrointestinal) ---
        MockProductSpec(
            "MM-015", "Pan-D", "MedMart",
            "Pantoprazole Sodium 40mg + Domperidone Maleate 30mg",
            "domperidone:30mg + pantoprazole:40mg",
            210.0, 15, "Gastrointestinal", False,
        ),
        MockProductSpec(
            "CP-013", "Pantocid DSR", "CarePlus",
            "Domperidone 30 mg + Pantoprazole 40 mg",
            "domperidone:30mg + pantoprazole:40mg",
            205.0, 15, "Gastrointestinal", False,
        ),
        MockProductSpec(
            "MM-016", "PantoDom Generic", "MedMart",
            "Pantoprazole 40mg + Domperidone 30mg",
            "domperidone:30mg + pantoprazole:40mg",
            68.0, 15, "Gastrointestinal", True,
        ),
        MockProductSpec(
            "JA-013", "JA Pantoprazole-Dom", "JanAushadhi",
            "Pantoprazole 40mg + Domperidone 30mg",
            "domperidone:30mg + pantoprazole:40mg",
            26.0, 15, "Gastrointestinal", True,
        ),
        # --- 14. Omeprazole 20mg (Gastrointestinal) ---
        MockProductSpec(
            "MM-017", "Omez 20", "MedMart",
            "Omeprazole Magnesium 20mg",
            "omeprazole:20mg",
            62.0, 15, "Gastrointestinal", False,
        ),
        MockProductSpec(
            "CP-014", "Ocid 20", "CarePlus",
            "Omeprazole 20 mg",
            "omeprazole:20mg",
            55.0, 15, "Gastrointestinal", False,
        ),
        MockProductSpec(
            "JA-014", "JA Omeprazole 20", "JanAushadhi",
            "Omeprazole 20mg",
            "omeprazole:20mg",
            12.5, 15, "Gastrointestinal", True,
        ),
        # --- 15. Rabeprazole 20mg + Domperidone 30mg (Gastrointestinal) ---
        MockProductSpec(
            "MM-018", "Razo-D", "MedMart",
            "Rabeprazole Sodium 20mg + Domperidone 30mg",
            "domperidone:30mg + rabeprazole:20mg",
            195.0, 15, "Gastrointestinal", False,
        ),
        MockProductSpec(
            "CP-015", "Veloz-D", "CarePlus",
            "Rabeprazole 20mg + Domperidone Maleate 30mg",
            "domperidone:30mg + rabeprazole:20mg",
            178.0, 15, "Gastrointestinal", False,
        ),
        MockProductSpec(
            "JA-015", "JA Rabeprazole-Dom", "JanAushadhi",
            "Rabeprazole 20mg + Domperidone 30mg",
            "domperidone:30mg + rabeprazole:20mg",
            29.0, 15, "Gastrointestinal", True,
        ),
        # --- 16. Montelukast 10mg + Levocetirizine 5mg (Antihistamine) ---
        MockProductSpec(
            "MM-019", "Montair LC", "MedMart",
            "Montelukast Sodium 10mg + Levocetirizine Dihydrochloride 5mg",
            "levocetirizine:5mg + montelukast:10mg",
            225.0, 15, "Antihistamine", False,
        ),
        MockProductSpec(
            "CP-016", "Monticope", "CarePlus",
            "Levocetirizine HCl 5mg + Montelukast 10mg",
            "levocetirizine:5mg + montelukast:10mg",
            198.0, 15, "Antihistamine", False,
        ),
        MockProductSpec(
            "JA-016", "JA Montelukast-Levo", "JanAushadhi",
            "Montelukast 10mg + Levocetirizine 5mg",
            "levocetirizine:5mg + montelukast:10mg",
            27.0, 15, "Antihistamine", True,
        ),
        # --- 17. Cetirizine 10mg (Antihistamine) ---
        MockProductSpec(
            "MM-020", "Cetzine 10", "MedMart",
            "Cetirizine Dihydrochloride 10mg",
            "cetirizine:10mg",
            24.0, 10, "Antihistamine", False,
        ),
        MockProductSpec(
            "CP-017", "Okacet 10", "CarePlus",
            "Cetirizine HCl 10mg",
            "cetirizine:10mg",
            21.0, 10, "Antihistamine", False,
        ),
        MockProductSpec(
            "JA-017", "JA Cetirizine 10", "JanAushadhi",
            "Cetirizine 10mg",
            "cetirizine:10mg",
            4.5, 10, "Antihistamine", True,
        ),
        # --- 18. Levothyroxine 50mcg (0.05mg) (Endocrine) ---
        MockProductSpec(
            "MM-021", "Thyronorm 50", "MedMart",
            "Levothyroxine Sodium 50mcg",
            "levothyroxine:0.05mg",
            115.0, 100, "Endocrine", False,
        ),
        MockProductSpec(
            "CP-018", "Eltroxin 50", "CarePlus",
            "Levothyroxine 0.05mg",
            "levothyroxine:0.05mg",
            108.0, 100, "Endocrine", False,
        ),
        MockProductSpec(
            "JA-018", "JA Levothyroxine 50", "JanAushadhi",
            "Levothyroxine 50mcg",
            "levothyroxine:0.05mg",
            32.0, 100, "Endocrine", True,
        ),
        # --- 19. Nimesulide 100mg (Analgesic - banned in US/UK/CA/AU/ES/FI/IE; adult use in IN/IT/BR) ---
        MockProductSpec(
            "MM-022", "Nise 100", "MedMart",
            "Nimesulide IP 100mg",
            "nimesulide:100mg",
            92.0, 15, "Analgesic", False,
        ),
        MockProductSpec(
            "CP-019", "Nimulid 100", "CarePlus",
            "Nimesulide 100 mg",
            "nimesulide:100mg",
            86.0, 15, "Analgesic", False,
        ),
        MockProductSpec(
            "JA-019", "JA Nimesulide 100", "JanAushadhi",
            "Nimesulide 100mg",
            "nimesulide:100mg",
            14.0, 15, "Analgesic", True,
        ),
        # --- 20. Pioglitazone 15mg (Antidiabetic - banned/suspended in France & Germany; used in IN/US/UK/JP) ---
        MockProductSpec(
            "MM-023", "Pioz 15", "MedMart",
            "Pioglitazone Hydrochloride 15mg",
            "pioglitazone:15mg",
            78.0, 15, "Antidiabetic", False,
        ),
        MockProductSpec(
            "CP-020", "Actos 15", "CarePlus",
            "Pioglitazone 15 mg",
            "pioglitazone:15mg",
            84.0, 15, "Antidiabetic", False,
        ),
        MockProductSpec(
            "JA-020", "JA Pioglitazone 15", "JanAushadhi",
            "Pioglitazone 15mg",
            "pioglitazone:15mg",
            16.0, 15, "Antidiabetic", True,
        ),
        # --- 21. Metamizole 500mg (Analgesic - banned in US/UK/AU/SE/JP; used in DE/ES/BR) ---
        MockProductSpec(
            "MM-024", "Novalgin 500", "MedMart",
            "Metamizole Sodium 500mg",
            "metamizole:500mg",
            64.0, 10, "Analgesic", False,
        ),
        MockProductSpec(
            "CP-021", "Baralgan M", "CarePlus",
            "Metamizole 500 mg",
            "metamizole:500mg",
            59.0, 10, "Analgesic", False,
        ),
        MockProductSpec(
            "JA-021", "JA Metamizole 500", "JanAushadhi",
            "Metamizole 500mg",
            "metamizole:500mg",
            11.5, 10, "Analgesic", True,
        ),
    ]


def _render_medmart_html(items: list[MockProductSpec], page: int, total_pages: int) -> str:
    cards = []
    for item in items:
        gen = "true" if item.is_generic else "false"
        cards.append(
            f'<article class="med-card" data-sku="{html.escape(item.sku_id)}" data-generic="{gen}">'
            f'<h3 class="brand-title">{html.escape(item.brand_name)}</h3>'
            f'<p class="salt-comp">{html.escape(item.raw_composition)}</p>'
            f'<span class="mrp-price">MRP ₹{item.mrp:.2f}</span>'
            f'<span class="pack-info">Strip of {item.pack_size} tablets</span>'
            f'<span class="therapeutic-tag">{html.escape(item.therapeutic_class)}</span>'
            f"</article>"
        )
    next_link = (
        f'<a class="next-page" rel="next" href="/catalog?page={page + 1}">Next</a>'
        if page < total_pages
        else ""
    )
    return f"<html><body><section>{''.join(cards)}</section>{next_link}</body></html>"


def _render_careplus_html(items: list[MockProductSpec], page: int, total_pages: int) -> str:
    rows = []
    for item in items:
        row_cls = "sku-row generic" if item.is_generic else "sku-row branded"
        rows.append(
            f'<tr class="{row_cls}" data-id="{html.escape(item.sku_id)}">'
            f'<td class="col-brand">{html.escape(item.brand_name)}</td>'
            f'<td class="col-formula">{html.escape(item.raw_composition)}</td>'
            f'<td class="col-mrp">Rs. {item.mrp:.2f}</td>'
            f'<td class="col-pack">{item.pack_size} tabs</td>'
            f'<td class="col-class">{html.escape(item.therapeutic_class)}</td>'
            f"</tr>"
        )
    has_more = "true" if page < total_pages else "false"
    return (
        f'<html><body><table class="catalog-table">{"".join(rows)}</table>'
        f'<div class="pager" data-has-more="{has_more}"></div></body></html>'
    )


def _render_janaushadhi_html(items: list[MockProductSpec], page: int, total_pages: int) -> str:
    lis = []
    for item in items:
        lis.append(
            f'<li class="generic-sku" data-code="{html.escape(item.sku_id)}">'
            f'<span class="generic-name">{html.escape(item.brand_name)}</span>'
            f'<span class="composition-text">{html.escape(item.raw_composition)}</span>'
            f'<span class="unit-price">INR {item.mrp:.2f}</span>'
            f'<span class="pack-qty">{item.pack_size} tablets</span>'
            f'<span class="cat-label">{html.escape(item.therapeutic_class)}</span>'
            f"</li>"
        )
    return (
        f'<html><body><ul class="janaushadhi-list">{"".join(lis)}</ul>'
        f'<div class="pagination" data-total-pages="{total_pages}"></div></body></html>'
    )


class InMemoryPharmacyAdapter(BaseAdapter):
    """Requests HTTPAdapter serving paginated HTML & 429 responses in-memory (sandbox-safe)."""

    def __init__(
        self,
        pharmacy_name: str,
        items: list[MockProductSpec],
        param_name: str,
        renderer: Any,
        page_size: int = 6,
        simulate_429: bool = True,
    ) -> None:
        super().__init__()
        self.pharmacy_name = pharmacy_name
        self.items = items
        self.param_name = param_name
        self.renderer = renderer
        self.page_size = page_size
        self.simulate_429 = simulate_429
        self.total_pages = max(1, (len(items) + page_size - 1) // page_size)
        self._triggered_429 = False

    def send(self, request: requests.PreparedRequest, **kwargs: Any) -> requests.Response:
        parsed = urlparse(request.url or "")
        query = parse_qs(parsed.query)
        page = int(query.get(self.param_name, ["1"])[0])

        resp = requests.Response()
        resp.request = request
        resp.url = request.url or ""

        if (
            self.simulate_429
            and self.pharmacy_name == "CarePlus"
            and page == 2
            and not self._triggered_429
        ):
            self._triggered_429 = True
            body = b"Rate limit exceeded. Retry shortly."
            resp.status_code = 429
            resp.reason = "Too Many Requests"
            resp.headers = CaseInsensitiveDict({"Retry-After": "0.05"})
            resp.raw = io.BytesIO(body)
            resp._content = body
            return resp

        start_idx = (page - 1) * self.page_size
        page_items = self.items[start_idx : start_idx + self.page_size]
        body = self.renderer(page_items, page, self.total_pages).encode("utf-8")

        resp.status_code = 200
        resp.reason = "OK"
        resp.headers = CaseInsensitiveDict(
            {"Content-Type": "text/html; charset=utf-8", "Content-Length": str(len(body))}
        )
        resp.raw = io.BytesIO(body)
        resp._content = body
        return resp

    def close(self) -> None:
        return


class MockPharmacyServer:
    """Local multi-server HTTP test harness serving paginated HTML catalogs with simulated 429s."""

    def __init__(
        self,
        page_size: int = 6,
        simulate_429: bool = True,
        in_memory: bool = False,
    ) -> None:
        self.page_size = page_size
        self.simulate_429 = simulate_429
        self.in_memory = in_memory
        self._servers: list[ThreadingHTTPServer] = []
        self._threads: list[threading.Thread] = []
        self._adapters: dict[str, InMemoryPharmacyAdapter] = {}
        self.base_urls: dict[str, str] = {}

    def start(self) -> dict[str, str]:
        specs = build_benchmark_catalog_specs()
        grouped: dict[str, list[MockProductSpec]] = {
            "MedMart": [s for s in specs if s.pharmacy_name == "MedMart"],
            "CarePlus": [s for s in specs if s.pharmacy_name == "CarePlus"],
            "JanAushadhi": [s for s in specs if s.pharmacy_name == "JanAushadhi"],
        }

        renderers = {
            "MedMart": ("page", _render_medmart_html),
            "CarePlus": ("p", _render_careplus_html),
            "JanAushadhi": ("pg", _render_janaushadhi_html),
        }

        for pharmacy_name, items in grouped.items():
            param_name, renderer = renderers[pharmacy_name]
            if self.in_memory:
                base_url = f"http://{pharmacy_name.lower()}.mock.local"
                self._adapters[pharmacy_name] = InMemoryPharmacyAdapter(
                    pharmacy_name=pharmacy_name,
                    items=items,
                    param_name=param_name,
                    renderer=renderer,
                    page_size=self.page_size,
                    simulate_429=self.simulate_429,
                )
                self.base_urls[pharmacy_name] = base_url
                continue

            total_pages = max(1, (len(items) + self.page_size - 1) // self.page_size)
            state = {"triggered_429": False}
            page_size = self.page_size
            simulate_429 = self.simulate_429

            class CatalogHandler(BaseHTTPRequestHandler):
                def do_GET(self) -> None:  # noqa: N802
                    parsed = urlparse(self.path)
                    query = parse_qs(parsed.query)
                    page = int(query.get(param_name, ["1"])[0])

                    # Simulate transient rate limit on CarePlus page 2 once
                    if (
                        simulate_429
                        and pharmacy_name == "CarePlus"
                        and page == 2
                        and not state["triggered_429"]
                    ):
                        state["triggered_429"] = True
                        self.send_response(429)
                        self.send_header("Retry-After", "0.05")
                        self.end_headers()
                        self.wfile.write(b"Rate limit exceeded. Retry shortly.")
                        return

                    start_idx = (page - 1) * page_size
                    page_items = items[start_idx : start_idx + page_size]
                    body = renderer(page_items, page, total_pages).encode("utf-8")

                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def log_message(self, format: str, *args: Any) -> None:
                    return

            server = ThreadingHTTPServer(("127.0.0.1", 0), CatalogHandler)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self._servers.append(server)
            self._threads.append(thread)
            self.base_urls[pharmacy_name] = f"http://127.0.0.1:{port}"

        return dict(self.base_urls)

    def build_scrapers(self, rate_limit_delay: float = 0.02) -> list[BasePharmacyScraper]:
        """Instantiate all 3 pharmacy scrapers, mounting in-memory adapters if configured."""
        scrapers: list[BasePharmacyScraper] = [
            MedMartScraper(self.base_urls["MedMart"], rate_limit_delay=rate_limit_delay),
            CarePlusScraper(self.base_urls["CarePlus"], rate_limit_delay=rate_limit_delay),
            JanAushadhiScraper(self.base_urls["JanAushadhi"], rate_limit_delay=rate_limit_delay),
        ]
        if self.in_memory:
            for scraper in scrapers:
                adapter = self._adapters[scraper.pharmacy_name]
                scraper.session.mount(scraper.base_url, adapter)
        return scrapers

    def stop(self) -> None:
        for server in self._servers:
            server.shutdown()
            server.server_close()
        self._servers.clear()
        self._threads.clear()
        self._adapters.clear()

    def __enter__(self) -> MockPharmacyServer:
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.stop()
