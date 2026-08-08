# Data Source Feasibility Assessment

This repository evaluates review-data sources for a recurring customer-feedback pipeline. It contains the original source assessment, Apple RSS feasibility validation, and a controlled multi-storefront collection and EDA prototype.

## Current Outcome

The controlled prototype collected Spotify, Duolingo, and Reddit reviews from the US, GB, and JP storefronts across pages 1–3 at T0, +24 hours, and +72 hours.

- 81 of 81 requests succeeded and parsed.
- The three occasions produced 3,900 normalized review observations.
- Review-ID and core-field completeness were both 100%.
- Page availability changed between runs, and rolling-window Jaccard overlap ranged from 0.0 to 1.0.
- No unexplained same-ID conflicts, non-empty schema changes, or privacy-scan violations were found.

**Recommendation:** proceed to database schema design with safeguards. The next stage should deduplicate by review ID, retain a rolling multi-page window, and monitor request, schema, empty-page, overlap, and timestamp anomalies. This is a design-stage recommendation, not approval for production ingestion.

## Repository Structure

| Path | Contents |
|---|---|
| `report/` | Original assessment and Apple validation reports. |
| `scorecard/` | Evidence log, source scorecard, and validation results. |
| `evidence/` | Sanitized evidence and referenced screenshots. |
| `validation/` | Earlier Apple RSS feasibility collector, manifest, and tests. |
| `prototype/apple_rss/` | Configurable controlled-collection CLI and analysis code. |
| `prototype/config/` | Multi-App, multi-storefront sample configuration. |
| `prototype/data/metadata/` | Request metadata for all 81 requests. |
| `prototype/data/normalized/` | Three committed normalized JSONL outputs. |
| `prototype/data/analysis/` | EDA tables, decision summary, and chart. |
| `prototype/examples/` | Sanitized raw-response and metadata examples. |
| `prototype/notebooks/` | Executed controlled-collection EDA notebook. |
| `prototype/tests/` | Prototype unit and fixture-based tests. |

The main handoff documents are:

- `prototype/methodology.md`
- `prototype/requirements_traceability.md`
- `prototype/test_results.md`
- `prototype/final_recommendation.md`

## Reproduce and Verify

From the repository root:

```bash
python3 -m venv prototype/.venv
prototype/.venv/bin/pip install -r prototype/requirements.txt

prototype/.venv/bin/python -m prototype.apple_rss verify \
  --manifest prototype/data/run_manifest.json
prototype/.venv/bin/python -m prototype.apple_rss analyze \
  --manifest prototype/data/run_manifest.json
prototype/.venv/bin/python prototype/scripts/execute_notebook.py
prototype/.venv/bin/python -m unittest -v prototype.tests.test_core
PYTHONPATH=validation python3 -m unittest -v validation/test_apple_rss_validation.py
```

Collector configuration and scheduling details are documented in `prototype/methodology.md` and `prototype/config/sample_collection.json`.

## Public Data Boundary

Untouched Apple RSS responses remain local under the gitignored `prototype/data/raw/` directory. The repository includes sanitized raw-response examples, request metadata, and complete normalized outputs. Committed normalized data excludes author, reviewer-profile, URI, and review-link fields. Local environments, lock files, incident files, caches, and QA artifacts are also excluded.

## Author

Hanxuan Zhang
