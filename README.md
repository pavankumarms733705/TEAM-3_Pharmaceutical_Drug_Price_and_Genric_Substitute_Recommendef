# PharmaLens: Pharmaceutical Drug Price and Generic Substitute Recommender

PharmaLens collects medicine listings from multiple pharmacies, normalizes the salt/composition text, and recommends cheaper generic substitutes that have the same composition as a branded drug. It comes with a command-line pipeline and a web dashboard.
 
## Features

- **Multi-pharmacy crawler**: 3 scrapers (MedMart, CarePlus, JanAushadhi) with pagination, rate limiting and retry on HTTP 429. Runs against a built-in mock pharmacy server.
- **Composition parser**: regex-based normalization of salts, strengths and units. Handles multi-salt drugs (`+`, `/`, `&`, `and`, `with`), pharmacopeia tags (IP/BP/USP) and salt aliases (e.g. acetaminophen to paracetamol).
- **Canonical drug identity**: each composition gets a SHA-256 `salt_hash`, so two products with the same salts and strengths are treated as the same medicine.
- **Substitute recommendation**: finds the cheapest same-composition alternatives (top-k) and calculates savings percentage. Lookup works by SKU, brand name, partial name or raw composition.
- **Versioned snapshots**: every crawl is saved as `drug_master_vN.json` and `.csv`, mirrored to a SQLite database, with a manifest and version diffs.
- **Regulatory lookup**: shows which ingredients are banned or approved in which country.
- **Evaluation metrics**: 6 metrics computed by `EvaluationSuite`.
- **Web dashboard**: single-page UI backed by a REST API.

## Tech stack

Python 3, Pandas, NumPy, Requests, BeautifulSoup4, SQLite (`sqlite3`), plain HTML/CSS/JavaScript for the frontend.

## Project structure

```
pp_a2/
├── app.py                      # Web server entry point
├── main.py                     # CLI pipeline runner
├── requirements.txt
├── pharma_recommender/         # Main package
│   ├── crawler.py              # Scrapers, mock pharmacy server, benchmark catalog
│   ├── parser.py               # Composition / MRP / pack-size parsing
│   ├── models.py               # Medicine and PharmacyCatalog classes
│   ├── repository.py           # Versioned snapshot storage (JSON/CSV/SQLite)
│   ├── engine.py               # Substitution engine and savings matrices
│   ├── metrics.py              # Evaluation suite
│   ├── regulatory.py           # Regulatory registry (banned/approved by country)
│   └── web_app.py              # HTTP server and REST API
├── web/                        # Frontend (index.html, styles.css, app.js)
├── data/snapshots/             # drug_master_vN.json/.csv, manifest.json
├── tests/                      # Unit tests, one file per module
└── clas/drug_recommender/      # Earlier, simpler version of the project
```

## How it works

```
Crawler (3 scrapers)
   -> Parser (normalize composition, compute salt_hash)
   -> Models (Medicine, PharmacyCatalog)
   -> Repository (versioned snapshots)
   -> Engine (group by salt_hash, compute savings)
   -> Metrics / Web app -> Dashboard
```

## Getting started

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Run the web dashboard

```bash
python app.py --port 8000
```

Open `http://localhost:8000` in your browser. The server crawls the mock pharmacies on startup, so wait a few seconds.

### 3. Run the CLI pipeline (optional)

```bash
python main.py
```

### 4. Run the tests

```bash
python -m unittest discover -s tests -v
```

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/overview` | Summary of the current data |
| GET | `/api/recommend` | Substitute recommendations for a medicine |
| GET | `/api/catalog` | Browse the medicine catalog |
| GET | `/api/snapshots` | List saved snapshot versions |
| GET | `/api/regulatory` | Regulatory lookup by ingredient |
| GET | `/api/regulatory/notable` | Notable banned/restricted ingredients |
| GET | `/api/database/sqlite` | Download the SQLite database file |
| POST | `/api/crawl` | Run a new crawl and save a snapshot |
| POST | `/api/parse` | Parse a raw composition string |

## Notes

- Every server start runs a crawl and saves a new snapshot version in `data/snapshots/`.
- The SQLite file `drug_master.db` is generated on the first run.
- Data comes from a local mock server, so no real pharmacy websites are contacted.

## Team-3
 
- Pavan Kumar M S - 26MCAR0204
- Nandan T R - 26MCAR0075
- Mohammed Nabeel - 26MCAR060
- Keerthi Vasan - 26MCAR096
- Sudhanva P Kikkeri - 26MCAR0109
