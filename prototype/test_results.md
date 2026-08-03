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

## T0 artifact verification

```text
Expected request combinations: 27
Request metadata files:        27
Untouched local raw files:     27
Successful requests:           27
Normalized reviews:            1,300
Unique request keys:            27
Integrity/privacy violations:   0
Verification result:            PASS
```

One expected combination, Spotify-JP page 1, returned an accessible and parseable empty feed at T0. It remains explicitly represented as a zero-volume row in the analysis rather than being dropped.

## Notebook verification

`prototype/notebooks/apple_rss_controlled_collection_eda.ipynb` was executed in place with four successful code cells. It regenerated all analysis CSV/JSON outputs and the review-volume chart. The database-schema decision remains deferred until the +24-hour and +72-hour occasions complete.
