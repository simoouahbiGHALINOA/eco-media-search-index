# ECO Media Search Index

A local SQLite search service for media assets, publication releases, and curated catalogs. It maintains a persistent inverted token index and ranks title matches above descriptive and metadata matches.

## Requirements

- Python 3.11+
- SQLite (the Python standard library `sqlite3` module)

## Install and validate

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e '.[dev]'
.venv\Scripts\python -m unittest discover -s tests -v
.venv\Scripts\ruff check .
.venv\Scripts\python -m compileall -q src tests
.venv\Scripts\python -m pip wheel --no-deps . -w build
```

## CLI

The database is retained at the path passed to `--db` (default: `media-search.sqlite3`).

```powershell
python -m eco_media_search_index --db media.sqlite3 add-asset --id asset-01 --title "Coastal campaign" --type image --tag summer
python -m eco_media_search_index --db media.sqlite3 add-release --id release-01 --asset-id asset-01 --title "Summer launch" --version 1.0 --status published
python -m eco_media_search_index --db media.sqlite3 add-catalog --id catalog-01 --title "Seasonal collection"
python -m eco_media_search_index --db media.sqlite3 catalog-asset --catalog-id catalog-01 --asset-id asset-01
python -m eco_media_search_index --db media.sqlite3 search summer
```

CLI output is JSON. Invalid records, unsupported media/release states, invalid dates, unknown relationships, and invalid search limits are rejected.

## Python API

```python
from eco_media_search_index import EcoMediaSearchIndexStore

index = EcoMediaSearchIndexStore("media.sqlite3")
index.add_asset("asset-01", "Coastal campaign", "image", tags=["summer"])
index.add_release("release-01", "asset-01", "Summer launch", "1.0")
index.add_catalog("catalog-01", "Seasonal collection")
index.add_to_catalog("catalog-01", "asset-01")
for match in index.search("summer"):
    print(match["entity_type"], match["title"], match["score"])
```

Search accepts one or more words and returns matching assets, releases, and catalogs ranked by weighted token frequency. Results include `entity_type`, `entity_id`, `title`, `description`, `score`, and `matched_terms`; the result limit is 1–100.

## Architecture

See [`docs/architecture.md`](docs/architecture.md) for the SQLite schema, index update strategy, ranking, and validation rules.
