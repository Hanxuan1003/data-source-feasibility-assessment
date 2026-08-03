# Apple RSS Controlled Collection and EDA Methodology

## Objective

This phase tests whether Apple customer-review RSS is sufficiently observable and repeatable to justify database schema design. It does not approve production ingestion, indefinite retention, or use of page number or timestamp order as a cursor.

## Controlled sample

- Apps: Spotify (`324684580`), Duolingo (`570060128`), and Reddit (`1064216828`).
- Storefronts: United States (`us`), Great Britain (`gb`), and Japan (`jp`).
- Pages: 1 through 3, always treated as a rolling window rather than stable partitions.
- Occasions: T0, T0 + 24 hours, and T0 + 72 hours.
- Request policy: sequential requests, one-second pacing, a 30-second timeout, and at most two retries for timeouts, HTTP 429, and HTTP 5xx responses.

The manifest records scheduled and actual times. A delayed automation run remains evidence only at its actual time. It is never backdated. The collector performs at most one occasion per invocation and enforces an 18-hour minimum separation unless an operator explicitly forces a test run.

## Storage and privacy

Every HTTP response body is written byte-for-byte to `prototype/data/raw/` before parsing. A separate metadata file records the request dimensions, timing, status, content type, retries, byte count, SHA-256 digest, parse result, entry count, and schema fingerprint. The raw directory is gitignored because the source response contains author objects and links that are not needed for analysis.

The committed normalized JSONL files contain only collection dimensions and the six review fields needed for analysis: review ID, review timestamp, rating, title, body, and App version. Author names, reviewer profiles, URIs, and review links are never copied into normalized output. The committed raw example is explicitly sanitized and is not represented as an untouched response.

## Repeatability metrics

For every App-storefront-page combination and every consecutive pair of occasions, the analysis records prior/current volume, ID overlap, new IDs, disappeared IDs, Jaccard overlap, timestamp bounds, timestamp movement, HTTP/empty-page transitions, and schema changes. The same set comparison is repeated across the complete pages 1-3 window to separate normal cross-page movement from true window change.

Timestamp calculations use parsed timestamps across the full returned set. Source order is inspected for inversions but is not used to sort, deduplicate, or determine incremental state. Review ID is the only collection key used for overlap and deduplication.

## Exploratory analysis

The generated notebook and CSV outputs cover:

- total and unique review volume;
- completeness of every normalized review field;
- timestamp minimum, maximum, span, future values, and source-order inversions;
- App-version availability and unique-version counts;
- character and word-length distributions;
- normalized exact-text repetition across distinct review IDs;
- possible language variation by storefront; and
- page-level and rolling-window changes between occasions.

Language labels are exploratory rather than ground truth. When `langdetect` is available it is seeded with `0`; very short text is labeled `unknown`. A deterministic script/word fallback is recorded when the package is unavailable.

## Decision rule

The source is considered stable enough to enter database schema design only after all three occasions complete and the following conditions hold:

- request success rate is at least 95%;
- every HTTP 200 response parses successfully;
- review-ID completeness is 100%;
- completeness across review ID, timestamp, rating, title, and body is at least 99%;
- no unexplained same-ID field conflict is observed; and
- integrity and privacy verification passes.

Backward timestamps, page transitions, and cross-page movement are recorded as operational warnings rather than automatic failures because the proposed design explicitly uses a rolling multi-page ID window. A positive decision therefore means “proceed with safeguards,” not “the source is a stable ordered feed.”

## Reproduction

```bash
python3 -m prototype.apple_rss init \
  --config prototype/config/sample_collection.json
python3 -m prototype.apple_rss collect-due \
  --manifest prototype/data/run_manifest.json
python3 -m prototype.apple_rss status \
  --manifest prototype/data/run_manifest.json
python3 -m prototype.apple_rss verify \
  --manifest prototype/data/run_manifest.json
python3 -m prototype.apple_rss analyze \
  --manifest prototype/data/run_manifest.json
```

Run tests with:

```bash
python3 -m unittest -v prototype.tests.test_core
PYTHONPATH=validation python3 -m unittest -v validation/test_apple_rss_validation.py
```
