# Controlled Collection and EDA Prototype — Final Recommendation

## Decision

**Proceed to database schema design with safeguards.**

Apple customer-review RSS was sufficiently accessible, parseable, and field-consistent across this controlled sample to justify designing the next-stage schema. This is not a recommendation to treat the source as an ordered feed or to begin production ingestion.

## Evidence

- Three occasions completed at T0, +24 hours, and +72 hours.
- All 81 App-storefront-page requests succeeded and parsed.
- The runs returned 1,300, 1,350, and 1,250 normalized reviews, respectively; 3,900 total observations.
- Review-ID completeness and core-field completeness were both 100%.
- No access-control signals, parse failures, unexplained same-ID conflicts, backward rolling-window events, source-order timestamp inversions, or non-empty schema changes were observed.
- Possible language variation was material: English dominated the US and GB storefronts, while Japanese dominated JP, with additional detected languages and short/unknown text in every storefront.
- Exact normalized text repetition occurred across different review IDs, so review ID and text hash serve different analytical purposes.

## Stability limitations

Page availability was not stable. Spotify-JP page 1 changed from empty to non-empty, while Duolingo-GB page 1 and Duolingo-JP page 2 changed from non-empty to empty. These were accessible HTTP 200 feeds rather than request or parse failures.

The rolling pages-1-3 Jaccard overlap ranged from 0.0 to 1.0, with a median of 0.3833. Spotify-US and Duolingo-US had complete three-page turnover between both pairs of occasions, while Reddit-JP was unchanged. Therefore page number cannot be used as a durable partition or cursor, and a collector that rereads only the first page can miss or misclassify window movement.

## Schema and collector requirements

The next schema design should:

1. use storefront plus App ID plus review ID as the natural review identity;
2. retain collection occasion, requested page, collection timestamp, and source review timestamp as separate attributes;
3. upsert/deduplicate by review ID without assuming that a higher page or later collection contains an older review;
4. keep a rolling multi-page snapshot or membership table so new, disappeared, and moved IDs can be compared between runs;
5. preserve raw-response hash and request metadata for lineage while keeping full raw bodies outside the public repository;
6. monitor access status, parse result, schema fingerprint, empty-page transitions, per-window overlap, timestamp movement, and unexplained same-ID changes; and
7. keep author, reviewer-profile, URI, and review-link fields excluded by default.

## Boundary of this recommendation

The evidence supports schema design and another controlled engineering stage. It does not establish a current Apple support guarantee for the legacy public route, authorize indefinite storage, or demonstrate production-scale reliability.
