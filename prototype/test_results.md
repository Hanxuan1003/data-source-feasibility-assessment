# Test and Verification Results

## Automated tests

Final full-suite execution: 2026-08-08 America/New_York with Python 3.12, after the third collection occasion completed.

```text
Command: MPLCONFIGDIR=/private/tmp/apple-rss-mpl prototype/.venv/bin/python -m unittest -v prototype.tests.test_core
Result: PASS — 11 tests

Command: PYTHONPATH=validation python3 -m unittest -v validation/test_apple_rss_validation.py
Result: PASS — 7 tests

Combined result: PASS — 18 tests, 0 failures, 0 errors
```

Prototype coverage includes config validation, URL construction, byte-for-byte raw storage, SHA-256 verification, normalization/privacy filtering, transient retry behavior, concurrent lock rejection, due-run/idempotency behavior, page/window set metrics, backward timestamp detection, language short-text handling, tamper detection, and end-to-end analysis over three fixture occasions.

## Final artifact verification

```text
Expected request combinations: 81
Request metadata files:        81
Untouched local raw files:     81
Successful requests:           81
Normalized reviews:            3,900
Unique request keys:            81
Integrity/privacy violations:   0
Verification result:            PASS
```

T0 started 5.07 minutes after schedule and returned 1,300 normalized reviews.
The +24-hour occasion started 23.93 minutes after schedule and returned 1,350.
The +72-hour occasion started 46.34 minutes after schedule and returned 1,250.
Spotify-JP page 1 changed from empty to non-empty; Duolingo-GB page 1 and
Duolingo-JP page 2 changed from non-empty to empty. All were accessible,
parseable HTTP 200 responses and are represented explicitly in the analysis.

Across both consecutive comparisons there were no backward newest-timestamp
events, source-order inversions, unexplained ID conflicts, access failures, or
non-empty schema changes. Pages-1-3 Jaccard overlap ranged from 0.0 to 1.0
(median 0.3833). Spotify-US and Duolingo-US had no IDs in common between either
pair of occasions, while Reddit-JP was unchanged. This supports ID-set
comparison across multiple pages rather than page- or timestamp-based cursor
assumptions.

## Notebook verification

`prototype/notebooks/apple_rss_controlled_collection_eda.ipynb` was executed in place with four successful code cells. It regenerated all analysis CSV/JSON outputs and the review-volume chart. All acceptance criteria passed; the resulting recommendation is to proceed to database schema design with review-ID deduplication, a rolling multi-page window, and anomaly monitoring.
