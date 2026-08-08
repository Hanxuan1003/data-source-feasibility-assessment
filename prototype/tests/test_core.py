from __future__ import annotations

import csv
import json
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

from prototype.apple_rss import core


class FakeHeaders(dict):
    def get(self, key, default=None):
        return super().get(key, default)


class FakeResponse:
    def __init__(self, body: bytes, status: int = 200, content_type: str = "application/json"):
        self.body = body
        self.status = status
        self.headers = FakeHeaders({"Content-Type": content_type})

    def read(self):
        return self.body

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False


def source_entry(
    review_id: str = "review-1",
    timestamp: str = "2026-08-01T12:00:00Z",
    *,
    title: str = "Useful app",
    body: str = "This is a sufficiently long English review for deterministic tests.",
    version: str | None = "1.2.3",
):
    entry = {
        "author": {
            "name": {"label": "Private Reviewer"},
            "uri": {"label": "https://example.com/private-profile"},
        },
        "id": {"label": review_id},
        "updated": {"label": timestamp},
        "im:rating": {"label": "5"},
        "title": {"label": title},
        "content": {"label": body},
        "link": {"attributes": {"href": "https://example.com/review"}},
    }
    if version is not None:
        entry["im:version"] = {"label": version}
    return entry


def feed_bytes(entries=None) -> bytes:
    return json.dumps({"feed": {"entry": entries or []}}, ensure_ascii=False).encode("utf-8")


def minimal_config(output_root: str) -> dict:
    return {
        "collection_id": "TEST-COLLECTION",
        "apps": [{"name": "Test App", "app_id": "123456"}],
        "storefronts": ["us"],
        "page_range": {"start": 1, "end": 1},
        "schedule_offsets_hours": [0, 24, 72],
        "request_policy": {
            "delay_seconds": 0,
            "timeout_seconds": 1,
            "retry_count": 2,
            "retry_backoff_seconds": 0,
            "minimum_occasion_separation_hours": 18,
        },
        "output_root": output_root,
    }


class PrototypeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=core.REPO_ROOT / "prototype")
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def write_config(self, config: dict) -> Path:
        path = self.root / "config.json"
        path.write_text(json.dumps(config), encoding="utf-8")
        return path

    def test_sample_config_is_valid_and_has_81_requests(self):
        config = core.load_config(core.DEFAULT_CONFIG)
        self.assertEqual(core.expected_request_count(config) * len(config["schedule_offsets_hours"]), 81)
        self.assertEqual(config["storefronts"], ["us", "gb", "jp"])

    def test_config_rejects_page_beyond_public_route_limit(self):
        config = minimal_config("prototype/data-test")
        config["page_range"] = {"start": 1, "end": 11}
        with self.assertRaises(core.ConfigError):
            core.validate_config(config)

    def test_rss_url_uses_app_storefront_and_page(self):
        self.assertEqual(
            core.rss_url("324684580", "JP", 3),
            "https://itunes.apple.com/jp/rss/customerreviews/page=3/id=324684580/sortby=mostrecent/json",
        )

    def test_parser_keeps_only_normalized_review_fields(self):
        records, fingerprint = core.parse_feed(feed_bytes([source_entry()]))
        self.assertEqual(set(records[0]), set(core.REVIEW_FIELDS))
        self.assertEqual(len(fingerprint), 64)
        serialized = json.dumps(records)
        self.assertNotIn("Private Reviewer", serialized)
        self.assertNotIn("private-profile", serialized)
        self.assertNotIn('"author"', serialized)
        self.assertNotIn('"link"', serialized)

    def test_fetch_retries_500_and_preserves_final_bytes(self):
        calls = []
        final_body = feed_bytes([source_entry()])

        def opener(request, timeout):
            calls.append(request.full_url)
            if len(calls) < 3:
                raise urllib.error.HTTPError(
                    request.full_url,
                    500,
                    "temporary",
                    FakeHeaders({"Content-Type": "text/plain"}),
                    None,
                )
            return FakeResponse(final_body)

        result = core.fetch_response(
            "https://example.com/feed",
            timeout_seconds=1,
            retry_count=2,
            retry_backoff_seconds=0,
            opener=opener,
            sleeper=lambda _: None,
        )
        self.assertEqual(len(calls), 3)
        self.assertEqual(result["body"], final_body)
        self.assertEqual(result["http_status"], 200)

    def test_collect_writes_untouched_raw_metadata_and_private_normalized_output(self):
        output = self.root / "data"
        config = minimal_config(core._repo_relative(output))
        config_path = self.write_config(config)
        start = datetime(2026, 8, 1, 12, tzinfo=timezone.utc)
        manifest_path = output / "run_manifest.json"
        core.init_manifest(config_path, manifest_path=manifest_path, start=start)
        body = b'{"feed":{"entry":[' + json.dumps(source_entry(), ensure_ascii=False).encode("utf-8") + b']}}\n'
        calls = []

        def opener(request, timeout):
            calls.append(request.full_url)
            return FakeResponse(body, content_type="text/javascript; charset=UTF-8")

        result = core.collect_due(
            manifest_path,
            force=True,
            opener=opener,
            sleeper=lambda _: None,
            now_fn=lambda: start + timedelta(minutes=2),
        )
        self.assertEqual(result["attempted_request_count"], 1)
        raw_path = next((output / "raw").rglob("*.response"))
        metadata_path = next((output / "metadata").rglob("*.json"))
        self.assertEqual(raw_path.read_bytes(), body)
        metadata = json.loads(metadata_path.read_text())
        self.assertEqual(metadata["response_sha256"], core.hashlib.sha256(body).hexdigest())
        rows = core.load_jsonl(output / "normalized" / "run_1.jsonl")
        self.assertEqual(len(rows), 1)
        self.assertEqual(set(rows[0]), set(core.NORMALIZED_FIELDS))
        self.assertNotIn("Private Reviewer", json.dumps(rows))

        second = core.collect_due(
            manifest_path,
            opener=lambda *_args, **_kwargs: self.fail("idempotent run fetched again"),
            sleeper=lambda _: None,
            now_fn=lambda: start + timedelta(hours=1),
        )
        self.assertEqual(second["action"], "no_run_due")
        self.assertEqual(len(calls), 1)

    def test_lock_rejects_concurrent_collector(self):
        manifest = self.root / "manifest.json"
        with core.collection_lock(manifest):
            with self.assertRaises(core.PrototypeError):
                with core.collection_lock(manifest):
                    pass

    def test_set_metrics_detect_page_drift_and_backward_timestamp(self):
        prior = [
            {"review_id": "1", "review_timestamp": "2026-08-02T12:00:00Z", "rating": "5", "title": "A", "body": "A", "app_version": "1"},
            {"review_id": "2", "review_timestamp": "2026-08-02T11:00:00Z", "rating": "4", "title": "B", "body": "B", "app_version": "1"},
        ]
        current = [
            {"review_id": "2", "review_timestamp": "2026-08-02T11:00:00Z", "rating": "4", "title": "B", "body": "B", "app_version": "1"},
            {"review_id": "3", "review_timestamp": "2026-08-01T10:00:00Z", "rating": "3", "title": "C", "body": "C", "app_version": "1"},
        ]
        metrics = core._set_metrics(prior, current)
        self.assertEqual(metrics["overlap_count"], 1)
        self.assertEqual(metrics["new_id_count"], 1)
        self.assertEqual(metrics["disappeared_id_count"], 1)
        self.assertEqual(metrics["newest_timestamp_movement"], "backward")

    def test_language_detection_marks_short_text_unknown(self):
        self.assertEqual(core.detect_language("Great")[0], "unknown")

    def test_verify_flags_tampered_raw_response(self):
        output = self.root / "data"
        config = minimal_config(core._repo_relative(output))
        config_path = self.write_config(config)
        start = datetime(2026, 8, 1, 12, tzinfo=timezone.utc)
        manifest_path = output / "run_manifest.json"
        core.init_manifest(config_path, manifest_path=manifest_path, start=start)
        core.collect_due(
            manifest_path,
            force=True,
            opener=lambda *_args, **_kwargs: FakeResponse(feed_bytes([source_entry()])),
            sleeper=lambda _: None,
            now_fn=lambda: start,
        )
        raw_path = next((output / "raw").rglob("*.response"))
        raw_path.write_bytes(b"tampered")
        verification = core.verify_collection(manifest_path)
        self.assertFalse(verification["verified"])
        self.assertTrue(any("hash mismatch" in error.lower() for error in verification["errors"]))

    def test_three_fake_occasions_generate_comparisons_and_positive_decision(self):
        output = self.root / "data"
        config = minimal_config(core._repo_relative(output))
        config_path = self.write_config(config)
        start = datetime(2026, 8, 1, 12, tzinfo=timezone.utc)
        manifest_path = output / "run_manifest.json"
        core.init_manifest(config_path, manifest_path=manifest_path, start=start)
        clock = {"value": start}

        def now_fn():
            return clock["value"]

        for offset in (0, 24, 72):
            clock["value"] = start + timedelta(hours=offset)
            core.collect_due(
                manifest_path,
                force=True,
                opener=lambda *_args, **_kwargs: FakeResponse(feed_bytes([source_entry()])),
                sleeper=lambda _: None,
                now_fn=now_fn,
            )
        decision = core.analyze_collection(manifest_path)
        self.assertTrue(decision["stable_enough_for_database_schema_design"])
        with (output / "analysis" / "page_window_comparison.csv").open(encoding="utf-8") as handle:
            comparisons = list(csv.DictReader(handle))
        with (output / "analysis" / "rolling_window_comparison.csv").open(encoding="utf-8") as handle:
            rolling = list(csv.DictReader(handle))
        self.assertEqual(len(comparisons), 2)
        self.assertEqual(len(rolling), 2)
        self.assertEqual(comparisons[0]["overlap_count"], "1")


if __name__ == "__main__":
    unittest.main()
