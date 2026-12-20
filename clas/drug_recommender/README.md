# Drug Price & Generic Substitute Recommender

Run:

    pip install -r requirements.txt
    python main.py              # demo query: BrandHead
    python main.py BrandClav

Files: models.py (OOP, __eq__/__lt__), salt_parser.py (regex), crawler.py
(pagination, rate limit, robots.txt), store.py (versioned JSON/CSV),
engine.py (Pandas/NumPy), mock_pharmacy.py (local demo site), main.py (6 metrics).

## Notes for the report
- Data is invented and served locally. Metrics describe this small demo, not the real market.
- For a real site, check its terms of use and robots.txt, get permission, and write a
  new BasePharmacyScraper subclass (adjust the page URL and HTML parsing).
- Changes from the given design: regex also handles multi-word salts, mcg/g and per-ml
  syrups; matching also requires the same form and release type (SR is not regular).
- Accuracy is measured per expected salt-dose pair, so it cannot exceed 100%.
- Not medical advice.
