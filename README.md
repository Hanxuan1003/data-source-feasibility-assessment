# Data Source Feasibility Assessment

This repository contains my assessment of potential review sources for a recurring customer feedback pipeline.

The original assessment reviewed Amazon, Best Buy, and Yelp. A focused update was later added to assess the accessibility of Apple App Store and Google Play Store reviews.

## Summary

The controlled Apple RSS validation is complete. Spotify, Duolingo, and Reddit
were collected from the US storefront at T0, +6h, +24h, and +72h across pages
1, 2, 10, and 11. Pages 1 and 2 succeeded in 24 of 24 scheduled requests
(100.0%). Responses were non-empty in 21 of 24 cases (87.5%), returning 1,050
normalized reviews. Core-field completeness and review-ID presence were both
100.0%. The combined page-1/page-2 windows recorded one backward
newest-timestamp event.

The first run-4 attempt encountered a local concurrent-recovery incident. Its
mixed files are preserved only in the local evidence package and are excluded
from both this public repository and the recommendation. A locked sequential
replacement run completed 48.01 minutes after its scheduled time.

The validation decision is **Remain a limited prototype source**. This decision
concerns the next controlled design stage only. It does not approve scheduled
production ingestion, model training, or indefinite storage.

## Repository Contents

| Path | Description |
|---|---|
| `report/` | The original assessment, App Review Update, and Apple Validation Update PDFs. |
| `scorecard/` | The Evidence Log, source scorecard, and Apple validation results. |
| `evidence/screenshots/` | Screenshots referenced by the Evidence Log. |
| `evidence/raw/` | Sanitized earlier evidence and the aggregate AAS-OBS-06 comparison JSON. |
| `validation/` | Reproducible Apple RSS collector, run manifest, tests, and workbook/report update tools. |
| `prototype/` | Configurable multi-storefront collector, normalized outputs, EDA notebook, tests, methodology, and decision artifacts. |

## Public Repository Scope

The public repository includes the aggregate validation comparison, report,
scorecard, manifest, and reproducibility code. The 48 record-level AAS-OBS-06
request files are retained locally because they contain review titles and
bodies. The excluded concurrent-run incident files, local QA renders, runtime
dependencies, lock files, and machine-specific finalization wrapper are also
not published. Reviewer profile information was not retained in the validation
evidence.

For the controlled prototype, untouched source responses remain local and
gitignored. The repository does include the full normalized prototype JSONL
outputs requested for analysis; these retain public review IDs and text but
exclude author, profile, URI, and link fields. The raw-response example is
sanitized and labeled accordingly.

## Sources Reviewed

- **Amazon**: product pages, review access, PA-API documentation, and the Creators API access path.
- **Best Buy**: product and review pages, public API documentation, and developer terms.
- **Yelp**: business pages, Reviews API documentation, Terms of Service, and Open Dataset information.
- **Apple App Store**: Spotify, Duolingo, and Reddit public pages; App Store Connect documentation; and the public customer-review RSS route.
- **Google Play Store**: Spotify, Duolingo, and Reddit public pages; the public reviews modal; and the owner-authorized Play Developer API documentation.

## Current Recommendation

**Remain a limited prototype source.**

- Accessibility: 24/24 page-1/page-2 requests succeeded, but only 21/24 were
  non-empty; there were no access-control signals.
- Metadata: core-field completeness was 100.0%, with no unexplained ID
  conflicts.
- Stability: the combined windows recorded one backward newest-timestamp event.
- Volume: unique page-1/page-2 IDs across all runs were Spotify 300, Duolingo
  300, and Reddit 202.
- Maintainability: all four runs used the same script and normalized schema,
  but the legacy public route still lacks a current support guarantee.

If Apple advances, retain a rolling review-ID window, reread more than one page,
deduplicate by review ID, and monitor access, schema, page counts, empty-page
transitions, and timestamp movement. Keep reviewer profile information excluded
by default.

## Controlled Collection and EDA Prototype

The next phase is implemented in `prototype/`. It expands the limited-source
recommendation into a configurable, controlled collector and an analysis that
can support a database-schema decision.

The default sample collects Spotify, Duolingo, and Reddit from the US, GB, and
JP storefronts across pages 1-3 at T0, +24 hours, and +72 hours. Untouched
response bytes are stored locally under the gitignored `prototype/data/raw/`
directory. Request metadata and normalized JSONL outputs are separate;
normalized rows never include author, reviewer-profile, URI, or review-link
fields.

All three occasions are complete: all 81 requests succeeded and returned 3,900
normalized reviews. Review-ID and core-field completeness were both 100%, and
there were no parse failures, unexplained same-ID conflicts, backward rolling-
window events, or non-empty schema changes. Page availability was not stable:
one page changed from empty to non-empty and two changed from non-empty to
empty. Pages-1-3 Jaccard overlap between occasions ranged from 0.0 to 1.0.

The controlled-prototype conclusion is **proceed to database schema design with
safeguards**. The schema and collector must deduplicate by review ID, preserve a
rolling multi-page window, and monitor request status, empty-page transitions,
schema fingerprints, overlap, and timestamp movement. This remains a design-
stage recommendation rather than approval for production ingestion.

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

See `prototype/methodology.md` for the sample design, privacy boundary,
repeatability measures, EDA definitions, and decision thresholds. The
repository includes a sanitized raw-response example; it is explicitly not an
untouched source response.

## Author

Hanxuan Zhang
