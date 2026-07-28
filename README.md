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

## Public Repository Scope

The public repository includes the aggregate validation comparison, report,
scorecard, manifest, and reproducibility code. The 48 record-level AAS-OBS-06
request files are retained locally because they contain review titles and
bodies. The excluded concurrent-run incident files, local QA renders, runtime
dependencies, lock files, and machine-specific finalization wrapper are also
not published. Reviewer profile information was not retained in the validation
evidence.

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

## Author

Hanxuan Zhang
