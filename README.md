# 2027 NSW State Election Forecast

Production-ready weekly data pipeline and Next.js dashboard forecasting the **13 March 2027 New South Wales Legislative Assembly election** (93 seats, majority threshold: 47).

## Zero Synthetic Data Policy

- No fake polls, dummy electorate results, or placeholder numbers exist anywhere in the codebase, tests, or seed files.
- Every number rendered on the site traces to a verifiable source URL, retrieval timestamp, and raw snapshot SHA-256 hash stored in `data/verified/`.
- Every external source in `pipeline/sources.toml` is gated behind `confirmed = true`; the pipeline refuses to make network requests to unconfirmed URLs.
- If a scraper fails or parses zero valid polls, it exits loudly without touching the last verified dataset.

## Structure

- `pipeline/` — Python ingestion, Pydantic schemas, deterministic seat-projection model, and audit-trail validator:
  - `pipeline/sources.toml` — Human-confirmed source URL registry and CSV/XLSX column mappings.
  - `pipeline/schemas.py` — Strict Pydantic v2 schemas for `baseline_2023.json`, `polls.json`, `predictions.json`, and optional `regions.json` / `seat_changes.json`.
  - `pipeline/fetch_baseline.py` — Downloads and parses official 2023 NSW Electoral Commission (NSWEC) first-preference and two-candidate-preferred results into `data/verified/baseline_2023.json`.
  - `pipeline/scrape_polls.py` — Scrapes 2023–2027 NSW state opinion polls (primary + 2PP, exact fieldwork dates, sample size, original publisher citation) into `data/verified/polls.json`.
  - `pipeline/model.py` — Deterministic recency/sample-size/house-weighted 2PP aggregator and uniform/regional swing engine outputting `data/verified/predictions.json`.
  - `pipeline/validate.py` — Verifies schemas, raw-snapshot SHA-256 hashes, and input-file freshness.
- `data/verified/` — Validated JSON datasets consumed directly by the frontend.
- `data/raw/` — Immutable raw source snapshots referenced by SHA-256 from `provenance.sources`.
- `web/` — Next.js + TypeScript + Tailwind CSS dashboard reading directly from `data/verified/predictions.json` and `data/verified/polls.json`.
- `.github/workflows/weekly-update.yml` — Runs every Sunday at 00:00 UTC to scrape polls, recompute projections, validate schemas, and commit only if new verified data exists.

## Quickstart

### 1. Pipeline (Python 3.12+)

```bash
python -m venv .venv
.venv/Scripts/activate   # Windows
pip install -r pipeline/requirements.txt
```

After confirming the source URLs and column headers in `pipeline/sources.toml`:

```bash
python -m pipeline.fetch_baseline --inspect
python -m pipeline.fetch_baseline
python -m pipeline.scrape_polls
python -m pipeline.model
python -m pipeline.validate
python -m pytest
```

### 2. Frontend (Node.js 20.9+)

```bash
cd web
npm install
npm run typecheck
npm run dev
```
