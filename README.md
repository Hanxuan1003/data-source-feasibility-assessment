# Data Source Feasibility Assessment

This repository contains my assessment of potential review sources for a recurring customer feedback pipeline.

The original assessment reviewed Amazon, Best Buy, and Yelp. A focused update was later added to assess the accessibility of Apple App Store and Google Play Store reviews.

## Summary

Apple is the most reasonable source for one more small reliability validation, but I do not consider it ready for scheduled ingestion. The public RSS route returned structured review batches for Spotify, Duolingo, and Reddit on July 8 and July 12. Review IDs and fields remained usable, but the repeat test also showed inconsistent first-page timestamps and a page-count change. A validation would therefore need a rolling ID window, more than one page, and explicit checks for backward movement.

Google Play public pages and the “Ratings and reviews” modal are useful for manual review. I did not verify a stable public batch or incremental route for arbitrary apps. Google’s documented review API is a separate owner-authorized option: it applies to production releases, returns only reviews with text, is limited to reviews created or modified within the last week, returns up to 100 reviews per page, and has a 200 GET requests per hour per app limit.

The technical findings do not approve long-term storage, recurring collection, or model-training use. Those uses still require a data-use and permission decision.

## Repository Contents

| Path | Description |
|---|---|
| `report/` | The original reviewed PDF and the App Review Update in DOCX and PDF. |
| `scorecard/` | The Evidence Log and source scorecard. |
| `evidence/screenshots/` | Screenshots referenced by the Evidence Log. |
| `evidence/raw/` | Saved request summaries and sanitized repeat-collection evidence. |

## Sources Reviewed

- **Amazon**: product pages, review access, PA-API documentation, and the Creators API access path.
- **Best Buy**: product and review pages, public API documentation, and developer terms.
- **Yelp**: business pages, Reviews API documentation, Terms of Service, and Open Dataset information.
- **Apple App Store**: Spotify, Duolingo, and Reddit public pages; App Store Connect documentation; and the public customer-review RSS route.
- **Google Play Store**: Spotify, Duolingo, and Reddit public pages; the public reviews modal; and the owner-authorized Play Developer API documentation.

## Current Recommendation

If the data-use boundary is approved, I recommend one limited Apple reliability test before deciding whether to proceed further.

- Keep the sample to Spotify, Duolingo, and Reddit and pages 1 and 2.
- Save review ID, title, body, rating, timestamp, app version, page, source URL, and collection timestamp. Do not save reviewer profile URIs by default.
- Repeat the same requests at more than one time, deduplicate by review ID, and report overlap, new records, missing pages, and backward timestamp movement.
- Stop if access controls appear, the response schema changes, the feed becomes unavailable, or permission is not confirmed.

Best Buy remains the fallback if Apple is not approved or cannot pass the reliability checks. Google Play should be reconsidered through its documented API only when the project can use an app available to an authorized publisher account.

## Author

Hanxuan Zhang
