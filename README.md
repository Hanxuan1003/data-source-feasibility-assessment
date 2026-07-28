# Data Source Feasibility Assessment

This repository contains my assessment of potential review sources for a recurring customer feedback pipeline.

The original assessment reviewed Amazon, Best Buy, and Yelp. A focused update was later added to assess the accessibility of Apple App Store and Google Play Store reviews.

## Summary

The controlled Apple RSS validation is complete. Spotify, Duolingo, and Reddit
were collected from the US storefront at T0, +6h, +24h, and +72h across pages
1, 2, 10, and 11. Pages 1 and 2 succeeded in
24 of 24
scheduled requests (100.0%). Responses were
non-empty in 21 of
24 cases
(87.5%), returning
1050 normalized reviews. Core-field
completeness was 100.0%, review-ID
presence was 100.0%, and the combined
page-1/page-2 windows recorded
1 backward newest-timestamp
events.

The first run-4 attempt encountered a local concurrent-recovery incident. Its
mixed files are preserved under `validation/incidents/` and excluded from the
recommendation. A locked sequential replacement run completed
48.01 minutes after its scheduled time.

The validation decision is **Remain a limited prototype source**. This decision concerns the
next controlled design stage only. It does not approve scheduled production
ingestion, model training, or indefinite storage.

## Repository Contents

| Path | Description |
|---|---|
| `report/` | The original reviewed PDF and the App Review Update in DOCX and PDF. |
| `scorecard/` | The Evidence Log and source scorecard. |
| `evidence/screenshots/` | Screenshots referenced by the Evidence Log. |
| `evidence/raw/` | Saved request summaries and sanitized repeat-collection evidence. |
| `validation/` | Reproducible Apple RSS collector, run manifest, comparison logic, tests, and finalization tools. |

## Sources Reviewed

- **Amazon**: product pages, review access, PA-API documentation, and the Creators API access path.
- **Best Buy**: product and review pages, public API documentation, and developer terms.
- **Yelp**: business pages, Reviews API documentation, Terms of Service, and Open Dataset information.
- **Apple App Store**: Spotify, Duolingo, and Reddit public pages; App Store Connect documentation; and the public customer-review RSS route.
- **Google Play Store**: Spotify, Duolingo, and Reddit public pages; the public reviews modal; and the owner-authorized Play Developer API documentation.

## Current Recommendation

**Remain a limited prototype source.**

- Accessibility: 24/24
  page-1/page-2 requests succeeded, but only
  21/24
  were non-empty; access-control signals:
  0.
- Metadata: core-field completeness was
  100.0%; unexplained ID conflicts:
  0.
- Stability: combined-window backward newest-timestamp events:
  1.
- Volume: unique page-1/page-2 IDs across all runs were Spotify
  300, Duolingo 300, and Reddit
  202.
- Maintainability: all four runs used the same script and normalized schema,
  but the legacy public route still lacks a current support guarantee.

If Apple advances, retain a rolling review-ID window, reread more than one page,
deduplicate by review ID, and monitor access, schema, page counts, empty-page
transitions, and timestamp movement. Keep reviewer profile information excluded
by default.

## Author

Hanxuan Zhang
