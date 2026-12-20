"""Polite crawler: robots.txt, rate limit, retries with backoff, pagination."""
import re
import time
from abc import ABC, abstractmethod
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import urlopen
from urllib.robotparser import RobotFileParser
 

class _CatalogHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.products, self.next_link = [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("class") == "product":
            self.products.append(a)
        elif tag == "a" and a.get("rel") == "next":
            self.next_link = a.get("href")


class BasePharmacyScraper(ABC):
    name = "base"

    def __init__(self, base_url, delay=0.2, retries=3):
        self.base_url, self.delay, self.retries = base_url, delay, retries

    def fetch(self, url):
        for attempt in range(self.retries):
            time.sleep(self.delay * (2 ** attempt))
            try:
                with urlopen(url, timeout=10) as response:
                    return response.read().decode()
            except HTTPError as e:
                if e.code != 429 and e.code < 500:
                    raise
            except URLError:
                pass
        raise RuntimeError(f"Failed to fetch {url}")

    def crawl(self):
        robots = RobotFileParser()
        robots.parse(self.fetch(urljoin(self.base_url, "/robots.txt")).splitlines())
        url, seen = urljoin(self.base_url, "/catalog?page=1"), set()
        while url and url not in seen and robots.can_fetch("*", url):
            seen.add(url)
            page = _CatalogHTML()
            page.feed(self.fetch(url))
            for product in page.products:
                yield self.extract(product)
            url = urljoin(url, page.next_link) if page.next_link else None

    @abstractmethod
    def extract(self, product):
        """Convert site-specific attributes to a common dict."""


class DemoPharmacyScraper(BasePharmacyScraper):
    def __init__(self, name, base_url, **kwargs):
        super().__init__(base_url, **kwargs)
        self.name = name

    def extract(self, p):
        return {"name": p["data-name"], "composition": p["data-composition"],
                "form": p["data-form"], "release": p["data-release"],
                "pack_size": float(p["data-pack"]), "brand_type": p["data-type"],
                "mrp": float(re.search(r"\d+(?:\.\d+)?$", p["data-mrp"])[0]),
                "pharmacy": self.name}
