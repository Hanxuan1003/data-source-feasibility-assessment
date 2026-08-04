# Test and Verification Results

## Automated tests

Executed on 2026-08-02 America/New_York with Python 3.12.

```text
Command: MPLCONFIGDIR=/private/tmp/apple-rss-mpl prototype/.venv/bin/python -m unittest -v prototype.tests.test_core
Result: PASS — 11 tests

Command: PYTHONPATH=validation python3 -m unittest -v validation/test_apple_rss_validation.py
Result: PASS — 7 tests

Combined result: PASS — 18 tests, 0 failures, 0 errors
```

Prototype coverage includes config validation, URL construction, byte-for-byte raw storage, SHA-256 verification, normalization/privacy filtering, transient retry behavior, concurrent lock rejection, due-run/idempotency behavior, page/window set metrics, backward timestamp detection, language short-text handling, tamper detection, and end-to-end analysis over three fixture occasions.

## Artifact verification through +24 hours

```text
Expected request combinations: 81 total; 54 due and collected
Request metadata files:        54
Untouched local raw files:     54
Successful requests:           54
Normalized reviews:            2,650
Unique request keys:            54
Integrity/privacy violations:   0
Verification result:            PASS
```

T0 started 5.07 minutes after schedule and returned 1,300 normalized reviews.
The +24-hour occasion started 23.93 minutes after schedule and returned 1,350.
Spotify-JP page 1 changed from an accessible empty feed at T0 to 50 reviews at
+24 hours. This is recorded as an empty-to-non-empty page transition, not as a
breaking schema change.

The first rolling-window comparison found no backward newest-timestamp events,
source-order inversions, unexplained ID conflicts, access failures, or
non-empty schema changes. Window overlap varied substantially: Spotify-US and
Duolingo-US had no IDs in common after 24 hours, while Reddit-JP was unchanged.
This supports ID-set comparison across multiple pages rather than page- or
timestamp-based cursor assumptions.

## Notebook verification

`prototype/notebooks/apple_rss_controlled_collection_eda.ipynb` was executed in place with four successful code cells. It regenerated all analysis CSV/JSON outputs and the review-volume chart. The database-schema decision remains deferred until the +72-hour occasion completes.
