# John Requirements Traceability

| Requested item | Implementation and evidence |
|---|---|
| Configurable App ID, storefront, page range, and collection time | `prototype/config/sample_collection.json`; `init --start-utc`; manifest schedule offsets. |
| Untouched source response and request metadata | Byte-for-byte local `prototype/data/raw/` response files plus committed request sidecars under `prototype/data/metadata/`. Raw bodies are gitignored because they contain source-supplied author/link data. |
| Separate normalized output with analysis-only fields | One committed JSONL file per occasion under `prototype/data/normalized/`; normalized schema excludes author/profile/link fields. |
| Modest multi-App, multi-storefront sample | Spotify, Duolingo, Reddit × US, GB, JP × pages 1-3. |
| At least three occasions | T0, +24 hours, and +72 hours are complete. Actual times and delays are retained in the manifest. |
| Full repeatability analysis for every App-page combination | `page_window_comparison.csv` contains overlap, new, disappeared, timestamp range, status, schema, and empty-page changes for every App-storefront-page pair. |
| Rolling multi-page comparison | `rolling_window_comparison.csv` compares complete pages 1-3 ID sets between consecutive occasions. |
| Review volume and field completeness | `review_volume.csv` and `field_completeness.csv`. |
| Timestamp coverage and unreliable order handling | `timestamp_coverage.csv`; timestamps are parsed as a set and source-order inversions are reported separately. |
| App-version availability | `app_version_availability.csv`. |
| Text length and repeated text | `text_length_summary.csv` and hashed `repeated_text.csv`. |
| Possible language variation | Seeded language detection summarized in `language_distribution.csv`; short/unclassified text is labeled unknown. |
| Collector, config, examples, outputs, notebook, tests, methodology in one repository | All are contained under `prototype/`, alongside the prior assessment artifacts. |
| Do not collect reviewer profile links by default | Profile/link fields never enter normalized outputs. Full raw source bytes are local-only; the committed raw example removes those values. |
| Recommendation before database schema design | `decision_summary.json` applies the documented acceptance thresholds and recommends proceeding with ID deduplication, a rolling multi-page window, and anomaly monitoring. |
