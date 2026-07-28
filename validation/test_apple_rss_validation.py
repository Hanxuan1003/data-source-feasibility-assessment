from __future__ import annotations

import json
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import apple_rss_validation as validation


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

    def __exit__(self, exc_type, exc, tb):
        return False


def review_entry(
    review_id: str,
    timestamp: str,
    *,
    rating: str = "5",
    title: str = "Title",
    body: str = "Body",
    version: str = "1.0",
):
    return {
        "author": {
            "name": {"label": "Reviewer Name"},
            "uri": {"label": "https://example.com/reviewer"},
        },
        "id": {"label": review_id},
        "updated": {"label": timestamp},
        "im:rating": {"label": rating},
        "title": {"label": title},
        "content": {"label": body},
        "im:version": {"label": version},
        "link": {"attributes": {"href": "https://example.com/review"}},
    }


class AppleRssValidationTests(unittest.TestCase):
    def test_existing_spotify_payload_parses_50_without_reviewer_profile(self):
        sample = (
            validation.REPO_ROOT
            / "evidence"
            / "raw"
            / "AAS-OBS-04-Spotify-RSS-page1.json"
        )
        payload = json.loads(sample.read_text(encoding="utf-8"))
        records, fingerprint = validation.parse_feed_payload(payload)
        self.assertEqual(len(records), 50)
        self.assertEqual(len(fingerprint), 64)
        self.assertEqual(set(records[0]), set(validation.NORMALIZED_FIELDS))
        serialized = json.dumps(records).lower()
        self.assertNotIn("author", serialized)
        self.assertNotIn("reviewer", serialized)
        self.assertNotIn("profile", serialized)
        self.assertNotIn('"link"', serialized)

    def test_parse_strips_author_profile_and_link_values(self):
        payload = {
            "feed": {
                "entry": [
                    review_entry("1", "2026-07-24T10:00:00-07:00"),
                ]
            }
        }
        records, _ = validation.parse_feed_payload(payload)
        self.assertEqual(records[0]["review_id"], "1")
        self.assertEqual(records[0]["title"], "Title")
        self.assertNotIn("Reviewer Name", json.dumps(records))
        self.assertNotIn("example.com", json.dumps(records))

    def test_set_comparison_detects_overlap_new_missing_and_backward_timestamp(self):
        prior = [
            {
                "review_id": "1",
                "review_timestamp": "2026-07-24T12:00:00Z",
                "rating": "5",
                "title": "A",
                "body": "A",
                "app_version": "1",
            },
            {
                "review_id": "2",
                "review_timestamp": "2026-07-24T11:00:00Z",
                "rating": "4",
                "title": "B",
                "body": "B",
                "app_version": "1",
            },
        ]
        current = [
            {
                "review_id": "2",
                "review_timestamp": "2026-07-24T11:00:00Z",
                "rating": "4",
                "title": "B",
                "body": "B",
                "app_version": "1",
            },
            {
                "review_id": "3",
                "review_timestamp": "2026-07-24T10:00:00Z",
                "rating": "3",
                "title": "C",
                "body": "C",
                "app_version": "1",
            },
        ]
        metrics = validation._set_comparison(prior, current, 6)
        self.assertEqual(metrics["overlap_count"], 1)
        self.assertEqual(metrics["new_count"], 1)
        self.assertEqual(metrics["missing_count"], 1)
        self.assertEqual(metrics["newest_timestamp_movement"], "backward")

    def test_field_change_with_forward_timestamp_is_update_not_conflict(self):
        prior = [
            {
                "review_id": "1",
                "review_timestamp": "2026-07-24T10:00:00Z",
                "rating": "4",
                "title": "Before",
                "body": "Before",
                "app_version": "1",
            }
        ]
        current = [
            {
                "review_id": "1",
                "review_timestamp": "2026-07-24T11:00:00Z",
                "rating": "5",
                "title": "After",
                "body": "After",
                "app_version": "1",
            }
        ]
        metrics = validation._field_change_metrics(prior, current)
        self.assertEqual(metrics["timestamp_advanced_updates"], 1)
        self.assertEqual(metrics["unexplained_id_conflicts"], 0)

    def test_page_evidence_marks_empty_and_expected_page_11_boundary(self):
        result = {
            "http_status": 400,
            "content_type": "text/html",
            "body": b"",
            "error_type": "HTTPError",
            "error_message": "Bad Request",
            "attempts": [{"attempt": 1, "http_status": 400}],
        }
        evidence = validation.build_page_evidence(
            app="Spotify",
            app_id=validation.APPS["Spotify"],
            page=11,
            run_id="run_1",
            result=result,
            collected_at=datetime(2026, 7, 24, tzinfo=timezone.utc),
        )
        self.assertTrue(evidence["expected_boundary_behavior"])
        self.assertTrue(evidence["is_empty"])
        self.assertFalse(evidence["access_control_signal"])

    def test_transient_500_retries_once(self):
        payload = json.dumps({"feed": {"entry": []}}).encode()
        calls = []

        def opener(request, timeout):
            calls.append(request.full_url)
            if len(calls) == 1:
                raise urllib.error.HTTPError(
                    request.full_url,
                    500,
                    "Server Error",
                    FakeHeaders({"Content-Type": "text/plain"}),
                    None,
                )
            return FakeResponse(payload)

        result = validation.fetch_url(
            "https://example.com",
            opener=opener,
            sleeper=lambda _: None,
            retry_delay=0,
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual(result["http_status"], 200)
        self.assertEqual(len(result["attempts"]), 2)

    def test_manifest_schedule_is_t0_plus_6_24_72_hours(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            start = datetime(2026, 7, 24, 12, 0, tzinfo=timezone.utc)
            manifest = validation.init_manifest(path, start)
            scheduled = [
                validation.parse_datetime(run["scheduled_at_utc"])
                for run in manifest["runs"]
            ]
            offsets = [
                int((timestamp - start).total_seconds() / 3600)
                for timestamp in scheduled
            ]
            self.assertEqual(offsets, [0, 6, 24, 72])


if __name__ == "__main__":
    unittest.main()
