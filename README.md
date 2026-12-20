# Pharmaceutical Drug Price & Generic Substitute Recommender (PharmaLens)

Automated multi-pharmacy crawler, regex-based chemical salt normalizer, versioned drug master repository, Pandas/NumPy substitution & price-variance engine, and interactive web dashboard.

## Project Structure

- `pharma_recommender/models.py` — `ActiveIngredient`, `Medicine`, and `PharmacyCatalog` OOP entities with custom `__eq__` (composition matching) and `__lt__` (price-per-mg ranking).
- `pharma_recommender/parser.py` — `SaltParser` multi-group regex rules decomposing complex drug compositions (salts, pharmacopeia tags, units `mg`/`mcg`/`g`/`IU`, aliases) into normalized molecular profiles and SHA-256 `salt_hash`.
- `pharma_recommender/crawler.py` — `BasePharmacyScraper` abstract crawler (pagination, rate limiting, HTTP 429 `Retry-After` & exponential backoff) with `MedMartScraper`, `CarePlusScraper`, `JanAushadhiScraper`, and `MockPharmacyServer`.
- `pharma_recommender/repository.py` — `DrugMasterStore` persisting versioned JSON & CSV snapshots (`drug_master_vN.json`, `drug_master_vN.csv`, `manifest.json`) with snapshot diffing.
- `pharma_recommender/engine.py` — `SubstitutionEngine` using Pandas `groupby("salt_hash")` partitions and NumPy pairwise savings & price-per-mg variance matrices.
- `pharma_recommender/metrics.py` — `EvaluationSuite` computing all 6 core metrics (Salt Normalization Accuracy, Average Potential Savings %, Cross-Catalog Match Recall, Unit Price Dispersion CV, Catalog Deduplication Rate, Mean Query Lookup Time).
- `pharma_recommender/web_app.py` & `web/` — Thread-safe HTTP server & REST API + single-page web UI (`index.html`, `styles.css`, `app.js`).
- `main.py` — End-to-end CLI pipeline runner.
- `app.py` — Web server entry point.

## Quick Start

Install dependencies:

```bash
pip install -r requirements.txt
```

Run the interactive website:

```bash
python app.py --host 127.0.0.1 --port 8000
```

Then open `http://127.0.0.1:8000` in your browser.

Run the CLI pipeline:

```bash
python main.py
```

Run the unit test suite:

```bash
python -m unittest discover -s tests -v
```
