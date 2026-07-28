#!/usr/bin/env python3
"""Controlled Apple public RSS validation for AAS-OBS-06.

The collector intentionally retains only the review fields approved for this
validation. Reviewer names, author objects, profile URIs, and review links are
never written to disk.
"""

from __future__ import annotations

import argparse
import copy
import fcntl
import hashlib
import json
import math
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = REPO_ROOT / "validation" / "run_manifest.json"
EVIDENCE_DIR = REPO_ROOT / "evidence" / "raw"
COMPARISON_PATH = EVIDENCE_DIR / "AAS-OBS-06-Apple-Validation-Comparison.json"

STOREFRONT = "us"
APPS = {
    "Spotify": "324684580",
    "Duolingo": "570060128",
    "Reddit": "1064216828",
}
PAGES = [1, 2, 10, 11]
RUN_OFFSETS_HOURS = [0, 6, 24, 72]
NORMALIZED_FIELDS = [
    "review_id",
    "review_timestamp",
    "rating",
    "title",
    "body",
    "app_version",
]
DISALLOWED_KEYS = {
    "author",
    "reviewer",
    "reviewer_nickname",
    "reviewer_profile",
    "profile_uri",
    "profile_url",
    "link",
}
USER_AGENT = (
    "DataSourceFeasibilityAssessment/1.0 "
    "(controlled Apple RSS reliability validation)"
)


class ValidationError(RuntimeError):
    """Raised when a validation artifact cannot be trusted."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def atomic_json_write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        delete=False,
    ) as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        temp_name = handle.name
    os.replace(temp_name, path)


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


@contextmanager
def collection_lock(manifest_path: Path):
    lock_path = manifest_path.with_suffix(f"{manifest_path.suffix}.collect.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValidationError(
                f"Another collector holds the run lock: {lock_path}"
            ) from exc
        handle.seek(0)
        handle.truncate()
        handle.write(f"pid={os.getpid()} acquired_at_utc={iso_utc(utc_now())}\n")
        handle.flush()
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def rss_url(app_id: str, page: int, storefront: str = STOREFRONT) -> str:
    return (
        f"https://itunes.apple.com/{storefront}/rss/customerreviews/"
        f"page={page}/id={app_id}/sortby=mostrecent/json"
    )


def init_manifest(
    path: Path = DEFAULT_MANIFEST,
    start: datetime | None = None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    if path.exists() and not force:
        return load_json(path)
    start = (start or utc_now()).astimezone(timezone.utc).replace(microsecond=0)
    runs = []
    for index, offset in enumerate(RUN_OFFSETS_HOURS, start=1):
        runs.append(
            {
                "run_id": f"run_{index}",
                "offset_hours": offset,
                "scheduled_at_utc": iso_utc(start + timedelta(hours=offset)),
                "status": "pending",
                "actual_started_at_utc": None,
                "actual_completed_at_utc": None,
                "schedule_delay_minutes": None,
                "output_files": [],
                "stop_reason": None,
            }
        )
    manifest = {
        "validation_id": "AAS-OBS-06",
        "created_at_utc": iso_utc(utc_now()),
        "t0_utc": iso_utc(start),
        "storefront": STOREFRONT,
        "apps": APPS,
        "pages": PAGES,
        "run_offsets_hours": RUN_OFFSETS_HOURS,
        "request_policy": {
            "sequential": True,
            "default_delay_seconds": 1.0,
            "timeout_seconds": 30,
            "transient_retry_count": 1,
            "retry_delay_seconds": 10,
            "page_11_expected_status": 400,
        },
        "privacy_policy": {
            "stored_review_fields": NORMALIZED_FIELDS,
            "excluded": sorted(DISALLOWED_KEYS),
        },
        "runs": runs,
        "status": "in_progress",
    }
    atomic_json_write(path, manifest)
    return manifest


def _node_label(node: Any) -> Any:
    if isinstance(node, dict):
        return node.get("label")
    return None


def parse_feed_payload(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    feed = payload.get("feed")
    if not isinstance(feed, dict):
        raise ValidationError("JSON response does not contain a feed object")
    raw_entries = feed.get("entry", [])
    if raw_entries is None:
        raw_entries = []
    if not isinstance(raw_entries, list):
        raise ValidationError("feed.entry is not a list")

    source_fields: set[str] = set()
    records: list[dict[str, Any]] = []
    for entry in raw_entries:
        if not isinstance(entry, dict):
            raise ValidationError("feed.entry contains a non-object value")
        source_fields.update(str(key) for key in entry.keys())
        record = {
            "review_id": _node_label(entry.get("id")),
            "review_timestamp": _node_label(entry.get("updated")),
            "rating": _node_label(entry.get("im:rating")),
            "title": _node_label(entry.get("title")),
            "body": _node_label(entry.get("content")),
            "app_version": _node_label(entry.get("im:version")),
        }
        records.append(record)

    schema_material = json.dumps(
        sorted(source_fields), ensure_ascii=True, separators=(",", ":")
    ).encode("utf-8")
    schema_fingerprint = hashlib.sha256(schema_material).hexdigest()
    return records, schema_fingerprint


def _read_http_error(exc: urllib.error.HTTPError) -> tuple[bytes, str | None]:
    try:
        body = exc.read()
    except Exception:
        body = b""
    content_type = exc.headers.get("Content-Type") if exc.headers else None
    return body, content_type


def fetch_url(
    url: str,
    *,
    timeout: float = 30,
    retry_delay: float = 10,
    opener: Callable[..., Any] = urllib.request.urlopen,
    sleeper: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    attempts: list[dict[str, Any]] = []
    final: dict[str, Any] = {}
    for attempt_number in (1, 2):
        attempted_at = iso_utc(utc_now())
        request = urllib.request.Request(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        try:
            with opener(request, timeout=timeout) as response:
                body = response.read()
                status = int(getattr(response, "status", response.getcode()))
                content_type = response.headers.get("Content-Type")
                final = {
                    "http_status": status,
                    "content_type": content_type,
                    "body": body,
                    "error_type": None,
                    "error_message": None,
                }
        except urllib.error.HTTPError as exc:
            body, content_type = _read_http_error(exc)
            final = {
                "http_status": int(exc.code),
                "content_type": content_type,
                "body": body,
                "error_type": "HTTPError",
                "error_message": str(exc.reason),
            }
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            final = {
                "http_status": None,
                "content_type": None,
                "body": b"",
                "error_type": type(exc).__name__,
                "error_message": str(exc),
            }

        attempts.append(
            {
                "attempt": attempt_number,
                "attempted_at_utc": attempted_at,
                "http_status": final["http_status"],
                "error_type": final["error_type"],
                "error_message": final["error_message"],
            }
        )
        status = final["http_status"]
        transient = status is None or status == 429 or (status is not None and status >= 500)
        if transient and attempt_number == 1:
            sleeper(retry_delay)
            continue
        break
    final["attempts"] = attempts
    return final


def build_page_evidence(
    *,
    app: str,
    app_id: str,
    page: int,
    run_id: str,
    result: dict[str, Any],
    collected_at: datetime,
) -> dict[str, Any]:
    body: bytes = result["body"]
    status = result["http_status"]
    content_type = result["content_type"]
    records: list[dict[str, Any]] = []
    schema_fingerprint: str | None = None
    parse_error: str | None = None
    html_signal = False
    breaking_schema = False

    if status == 200:
        stripped = body.lstrip().lower()
        html_signal = stripped.startswith(b"<!doctype html") or stripped.startswith(b"<html")
        if html_signal:
            parse_error = "HTTP 200 response appears to be HTML"
        else:
            try:
                payload = json.loads(body.decode("utf-8"))
                records, schema_fingerprint = parse_feed_payload(payload)
            except (UnicodeDecodeError, json.JSONDecodeError, ValidationError) as exc:
                parse_error = str(exc)
                breaking_schema = True

    expected_boundary = page == 11 and status == 400
    access_control_signal = status in {401, 403} or html_signal
    accessible = status == 200 and parse_error is None
    evidence = {
        "evidence_id": "AAS-OBS-06",
        "app": app,
        "app_id": app_id,
        "storefront": STOREFRONT,
        "run_id": run_id,
        "source_url": rss_url(app_id, page),
        "page": page,
        "collection_timestamp_utc": iso_utc(collected_at),
        "http_status": status,
        "content_type": content_type,
        "accessible": accessible,
        "expected_boundary_behavior": expected_boundary,
        "access_control_signal": access_control_signal,
        "breaking_schema": breaking_schema,
        "entry_count": len(records),
        "is_empty": len(records) == 0,
        "response_sha256": hashlib.sha256(body).hexdigest(),
        "schema_fields": NORMALIZED_FIELDS,
        "source_schema_fingerprint": schema_fingerprint,
        "attempts": result["attempts"],
        "error": {
            "type": result["error_type"],
            "message": result["error_message"],
            "parse_error": parse_error,
        },
        "records": records,
    }
    return evidence


def evidence_filename(app: str, page: int, run_id: str) -> str:
    return f"AAS-OBS-06-{slugify(app)}-page{page}-{run_id}.json"


def _next_pending_due_run(
    manifest: dict[str, Any], now: datetime, force_next: bool
) -> dict[str, Any] | None:
    interrupted = [
        run
        for run in manifest["runs"]
        if run["status"] == "in_progress"
        and run.get("actual_completed_at_utc") is None
    ]
    if interrupted:
        return interrupted[0]
    pending = [run for run in manifest["runs"] if run["status"] == "pending"]
    if not pending:
        return None
    next_run = pending[0]
    scheduled = parse_datetime(next_run["scheduled_at_utc"])
    if scheduled is None:
        raise ValidationError("Manifest contains an invalid scheduled_at_utc")
    if not force_next and scheduled > now:
        return None
    return next_run


def collect_due(
    manifest_path: Path = DEFAULT_MANIFEST,
    *,
    force_next: bool = False,
    request_delay: float = 1.0,
    retry_delay: float = 10.0,
    timeout: float = 30.0,
    now: datetime | None = None,
    opener: Callable[..., Any] = urllib.request.urlopen,
    sleeper: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    manifest = init_manifest(manifest_path)
    now = (now or utc_now()).astimezone(timezone.utc)
    run = _next_pending_due_run(manifest, now, force_next)
    if run is None:
        return {"action": "no_due_run", "manifest": manifest}

    scheduled = parse_datetime(run["scheduled_at_utc"])
    assert scheduled is not None
    run["status"] = "in_progress"
    run["actual_started_at_utc"] = iso_utc(now)
    run["schedule_delay_minutes"] = round(
        max(0.0, (now - scheduled).total_seconds() / 60.0), 2
    )
    atomic_json_write(manifest_path, manifest)

    stop_reason: str | None = None
    request_counter = 0
    total_requests = len(APPS) * len(PAGES)
    for app, app_id in APPS.items():
        for page in PAGES:
            request_counter += 1
            url = rss_url(app_id, page)
            collected_at = utc_now()
            result = fetch_url(
                url,
                timeout=timeout,
                retry_delay=retry_delay,
                opener=opener,
                sleeper=sleeper,
            )
            evidence = build_page_evidence(
                app=app,
                app_id=app_id,
                page=page,
                run_id=run["run_id"],
                result=result,
                collected_at=collected_at,
            )
            output_path = EVIDENCE_DIR / evidence_filename(app, page, run["run_id"])
            atomic_json_write(output_path, evidence)
            relative = str(output_path.relative_to(REPO_ROOT))
            if relative not in run["output_files"]:
                run["output_files"].append(relative)
            atomic_json_write(manifest_path, manifest)

            if evidence["access_control_signal"]:
                stop_reason = (
                    f"Access-control signal for {app} page {page}: "
                    f"HTTP {evidence['http_status']}"
                )
            elif evidence["breaking_schema"]:
                stop_reason = f"Breaking schema or parse failure for {app} page {page}"
            if stop_reason:
                break
            if request_counter < total_requests and request_delay > 0:
                sleeper(request_delay)
        if stop_reason:
            break

    completed_at = utc_now()
    run["actual_completed_at_utc"] = iso_utc(completed_at)
    run["stop_reason"] = stop_reason
    run["status"] = "stopped" if stop_reason else "completed"
    all_terminal = all(
        item["status"] in {"completed", "stopped"} for item in manifest["runs"]
    )
    manifest["status"] = "complete" if all_terminal else "in_progress"
    atomic_json_write(manifest_path, manifest)
    comparison = generate_comparison(manifest_path)
    return {
        "action": "collected",
        "run_id": run["run_id"],
        "run_status": run["status"],
        "files_written": len(run["output_files"]),
        "stop_reason": stop_reason,
        "comparison_status": comparison["status"],
    }


def _ids(records: Iterable[dict[str, Any]]) -> list[str]:
    return [
        str(record["review_id"])
        for record in records
        if record.get("review_id") not in (None, "")
    ]


def _time_bounds(records: Iterable[dict[str, Any]]) -> tuple[str | None, str | None]:
    parsed = [
        parse_datetime(record.get("review_timestamp"))
        for record in records
        if record.get("review_timestamp")
    ]
    valid = [value for value in parsed if value is not None]
    if not valid:
        return None, None
    return iso_utc(max(valid)), iso_utc(min(valid))


def _record_map(records: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        str(record["review_id"]): record
        for record in records
        if record.get("review_id") not in (None, "")
    }


def _field_change_metrics(
    prior_records: list[dict[str, Any]],
    current_records: list[dict[str, Any]],
) -> dict[str, int]:
    prior = _record_map(prior_records)
    current = _record_map(current_records)
    changed = 0
    legitimate_updates = 0
    conflicts = 0
    for review_id in sorted(set(prior) & set(current)):
        old = prior[review_id]
        new = current[review_id]
        if old == new:
            continue
        changed += 1
        old_time = parse_datetime(old.get("review_timestamp"))
        new_time = parse_datetime(new.get("review_timestamp"))
        if old_time and new_time and new_time > old_time:
            legitimate_updates += 1
        else:
            conflicts += 1
    return {
        "changed_overlap_records": changed,
        "timestamp_advanced_updates": legitimate_updates,
        "unexplained_id_conflicts": conflicts,
    }


def _set_comparison(
    prior_records: list[dict[str, Any]],
    current_records: list[dict[str, Any]],
    elapsed_hours: float | None,
) -> dict[str, Any]:
    prior_ids = set(_ids(prior_records))
    current_ids = set(_ids(current_records))
    overlap = prior_ids & current_ids
    new = current_ids - prior_ids
    missing = prior_ids - current_ids
    union = prior_ids | current_ids
    prior_newest, prior_oldest = _time_bounds(prior_records)
    current_newest, current_oldest = _time_bounds(current_records)
    prior_dt = parse_datetime(prior_newest)
    current_dt = parse_datetime(current_newest)
    if prior_dt and current_dt:
        if current_dt > prior_dt:
            movement = "forward"
        elif current_dt < prior_dt:
            movement = "backward"
        else:
            movement = "unchanged"
    else:
        movement = "not_comparable"
    metrics = {
        "prior_id_count": len(prior_ids),
        "current_id_count": len(current_ids),
        "overlap_count": len(overlap),
        "new_count": len(new),
        "missing_count": len(missing),
        "jaccard_overlap": round(len(overlap) / len(union), 4) if union else None,
        "prior_newest_timestamp_utc": prior_newest,
        "current_newest_timestamp_utc": current_newest,
        "prior_oldest_timestamp_utc": prior_oldest,
        "current_oldest_timestamp_utc": current_oldest,
        "newest_timestamp_movement": movement,
        "new_per_elapsed_hour": (
            round(len(new) / elapsed_hours, 4)
            if elapsed_hours and elapsed_hours > 0
            else None
        ),
    }
    metrics.update(_field_change_metrics(prior_records, current_records))
    return metrics


def _page_summary(evidence: dict[str, Any]) -> dict[str, Any]:
    newest, oldest = _time_bounds(evidence.get("records", []))
    ids = _ids(evidence.get("records", []))
    duplicate_count = sum(count - 1 for count in Counter(ids).values() if count > 1)
    return {
        "http_status": evidence.get("http_status"),
        "accessible": evidence.get("accessible"),
        "expected_boundary_behavior": evidence.get("expected_boundary_behavior"),
        "entry_count": evidence.get("entry_count"),
        "is_empty": evidence.get("is_empty"),
        "source_schema_fingerprint": evidence.get("source_schema_fingerprint"),
        "newest_timestamp_utc": newest,
        "oldest_timestamp_utc": oldest,
        "duplicate_id_count": duplicate_count,
        "access_control_signal": evidence.get("access_control_signal"),
        "breaking_schema": evidence.get("breaking_schema"),
    }


def _core_completeness(records: Iterable[dict[str, Any]]) -> tuple[int, int]:
    present = 0
    total = 0
    for record in records:
        for field in NORMALIZED_FIELDS:
            total += 1
            if record.get(field) not in (None, ""):
                present += 1
    return present, total


def _load_run_evidence(
    manifest: dict[str, Any],
) -> dict[str, dict[str, dict[int, dict[str, Any]]]]:
    runs: dict[str, dict[str, dict[int, dict[str, Any]]]] = {}
    for run in manifest["runs"]:
        if run["status"] not in {"completed", "stopped"}:
            continue
        run_bucket: dict[str, dict[int, dict[str, Any]]] = defaultdict(dict)
        for relative in run["output_files"]:
            evidence = load_json(REPO_ROOT / relative)
            run_bucket[evidence["app"]][int(evidence["page"])] = evidence
        runs[run["run_id"]] = dict(run_bucket)
    return runs


def generate_comparison(
    manifest_path: Path = DEFAULT_MANIFEST,
    output_path: Path = COMPARISON_PATH,
) -> dict[str, Any]:
    manifest = load_json(manifest_path)
    evidence_by_run = _load_run_evidence(manifest)
    completed_runs = [
        run for run in manifest["runs"] if run["status"] == "completed"
    ]
    stopped_runs = [run for run in manifest["runs"] if run["status"] == "stopped"]
    terminal_runs = completed_runs + stopped_runs

    run_summaries: list[dict[str, Any]] = []
    for run in manifest["runs"]:
        if run["run_id"] not in evidence_by_run:
            continue
        app_summaries: dict[str, Any] = {}
        for app in APPS:
            pages = evidence_by_run[run["run_id"]].get(app, {})
            page_summaries = {
                str(page): _page_summary(evidence)
                for page, evidence in sorted(pages.items())
            }
            window_records = []
            for page in (1, 2):
                if page in pages:
                    window_records.extend(pages[page].get("records", []))
            window_ids = _ids(window_records)
            newest, oldest = _time_bounds(window_records)
            app_summaries[app] = {
                "pages": page_summaries,
                "page_1_2_window": {
                    "record_count": len(window_records),
                    "unique_review_id_count": len(set(window_ids)),
                    "cross_page_duplicate_id_count": len(window_ids)
                    - len(set(window_ids)),
                    "newest_timestamp_utc": newest,
                    "oldest_timestamp_utc": oldest,
                },
            }
        run_summaries.append(
            {
                "run_id": run["run_id"],
                "scheduled_at_utc": run["scheduled_at_utc"],
                "actual_started_at_utc": run["actual_started_at_utc"],
                "actual_completed_at_utc": run["actual_completed_at_utc"],
                "schedule_delay_minutes": run["schedule_delay_minutes"],
                "status": run["status"],
                "apps": app_summaries,
            }
        )

    consecutive: list[dict[str, Any]] = []
    for prior_run, current_run in zip(completed_runs, completed_runs[1:]):
        prior_actual = parse_datetime(prior_run["actual_started_at_utc"])
        current_actual = parse_datetime(current_run["actual_started_at_utc"])
        elapsed_hours = (
            (current_actual - prior_actual).total_seconds() / 3600
            if prior_actual and current_actual
            else None
        )
        app_comparisons: dict[str, Any] = {}
        prior_bucket = evidence_by_run[prior_run["run_id"]]
        current_bucket = evidence_by_run[current_run["run_id"]]
        for app in APPS:
            page_comparisons: dict[str, Any] = {}
            for page in PAGES:
                prior_page = prior_bucket.get(app, {}).get(page)
                current_page = current_bucket.get(app, {}).get(page)
                if not prior_page or not current_page:
                    page_comparisons[str(page)] = {"comparable": False}
                    continue
                set_metrics = _set_comparison(
                    prior_page.get("records", []),
                    current_page.get("records", []),
                    elapsed_hours,
                )
                page_comparisons[str(page)] = {
                    "comparable": True,
                    "prior_http_status": prior_page.get("http_status"),
                    "current_http_status": current_page.get("http_status"),
                    "status_changed": prior_page.get("http_status")
                    != current_page.get("http_status"),
                    "prior_entry_count": prior_page.get("entry_count"),
                    "current_entry_count": current_page.get("entry_count"),
                    "entry_count_change": (
                        (current_page.get("entry_count") or 0)
                        - (prior_page.get("entry_count") or 0)
                    ),
                    "empty_page_transition": (
                        f"{'empty' if prior_page.get('is_empty') else 'non_empty'}"
                        f"_to_"
                        f"{'empty' if current_page.get('is_empty') else 'non_empty'}"
                    ),
                    "schema_changed": prior_page.get("source_schema_fingerprint")
                    != current_page.get("source_schema_fingerprint"),
                    **set_metrics,
                }
            prior_window = []
            current_window = []
            for page in (1, 2):
                prior_window.extend(
                    prior_bucket.get(app, {}).get(page, {}).get("records", [])
                )
                current_window.extend(
                    current_bucket.get(app, {}).get(page, {}).get("records", [])
                )
            app_comparisons[app] = {
                "pages": page_comparisons,
                "page_1_2_window": _set_comparison(
                    prior_window, current_window, elapsed_hours
                ),
            }
        consecutive.append(
            {
                "prior_run_id": prior_run["run_id"],
                "current_run_id": current_run["run_id"],
                "elapsed_hours": round(elapsed_hours, 4)
                if elapsed_hours is not None
                else None,
                "apps": app_comparisons,
            }
        )

    page_1_2_total = len(terminal_runs) * len(APPS) * 2
    page_1_2_success = 0
    page_1_2_nonempty = 0
    page_1_2_returned_records = 0
    core_present = 0
    core_total = 0
    review_id_present = 0
    review_id_total = 0
    access_control_signals = 0
    breaking_schema_events = 0
    duplicate_ids = 0
    app_failure_runs: dict[str, int] = {app: 0 for app in APPS}
    for run in terminal_runs:
        bucket = evidence_by_run.get(run["run_id"], {})
        for app in APPS:
            app_failed = False
            for page in (1, 2):
                evidence = bucket.get(app, {}).get(page)
                if evidence and evidence.get("accessible"):
                    page_1_2_success += 1
                    if evidence.get("entry_count", 0) > 0:
                        page_1_2_nonempty += 1
                else:
                    app_failed = True
                if evidence:
                    records = evidence.get("records", [])
                    page_1_2_returned_records += len(records)
                    present, total = _core_completeness(records)
                    core_present += present
                    core_total += total
                    ids = _ids(records)
                    review_id_present += len(ids)
                    review_id_total += len(records)
                    duplicate_ids += len(ids) - len(set(ids))
                    access_control_signals += int(
                        bool(evidence.get("access_control_signal"))
                    )
                    breaking_schema_events += int(bool(evidence.get("breaking_schema")))
            if app_failed:
                app_failure_runs[app] += 1

    backward_window_events = 0
    unexplained_id_conflicts = 0
    for comparison in consecutive:
        for app_metrics in comparison["apps"].values():
            window = app_metrics["page_1_2_window"]
            if window["newest_timestamp_movement"] == "backward":
                backward_window_events += 1
            unexplained_id_conflicts += window["unexplained_id_conflicts"]

    success_rate = (
        page_1_2_success / page_1_2_total if page_1_2_total else None
    )
    nonempty_rate = (
        page_1_2_nonempty / page_1_2_total if page_1_2_total else None
    )
    completeness_rate = core_present / core_total if core_total else None
    review_id_rate = (
        review_id_present / review_id_total if review_id_total else None
    )
    final_ready = len(terminal_runs) == len(RUN_OFFSETS_HOURS)
    hold = (
        access_control_signals > 0
        or breaking_schema_events > 0
        or unexplained_id_conflicts > 0
        or duplicate_ids > 0
        or any(count >= 2 for count in app_failure_runs.values())
        or (
            final_ready
            and (
                success_rate is None
                or success_rate < 0.95
                or completeness_rate is None
                or completeness_rate < 0.95
                or review_id_rate is None
                or review_id_rate < 1.0
            )
        )
    )
    primary = (
        final_ready
        and not hold
        and math.isclose(success_rate or 0, 1.0)
        and (completeness_rate or 0) >= 0.99
        and math.isclose(review_id_rate or 0, 1.0)
        and backward_window_events == 0
    )
    if not final_ready:
        recommendation = "Validation in progress"
    elif primary:
        recommendation = "Move forward as primary source"
    elif hold:
        recommendation = "Put on hold"
    else:
        recommendation = "Remain a limited prototype source"

    comparison_payload = {
        "evidence_id": "AAS-OBS-06",
        "generated_at_utc": iso_utc(utc_now()),
        "status": "complete" if final_ready else "in_progress",
        "method": {
            "storefront": STOREFRONT,
            "apps": APPS,
            "pages": PAGES,
            "scheduled_offsets_hours": RUN_OFFSETS_HOURS,
            "reviewer_profile_fields_stored": False,
        },
        "runs": run_summaries,
        "consecutive_run_comparisons": consecutive,
        "decision_summary": {
            "recommendation": recommendation,
            "completed_run_count": len(completed_runs),
            "stopped_run_count": len(stopped_runs),
            "terminal_run_count": len(terminal_runs),
            "expected_run_count": len(RUN_OFFSETS_HOURS),
            "page_1_2_success_count": page_1_2_success,
            "page_1_2_expected_count": page_1_2_total,
            "page_1_2_success_rate": round(success_rate, 4)
            if success_rate is not None
            else None,
            "page_1_2_nonempty_count": page_1_2_nonempty,
            "page_1_2_nonempty_rate": round(nonempty_rate, 4)
            if nonempty_rate is not None
            else None,
            "page_1_2_empty_200_count": page_1_2_success - page_1_2_nonempty,
            "page_1_2_returned_record_count": page_1_2_returned_records,
            "core_field_completeness_rate": round(completeness_rate, 4)
            if completeness_rate is not None
            else None,
            "review_id_presence_rate": round(review_id_rate, 4)
            if review_id_rate is not None
            else None,
            "duplicate_id_count": duplicate_ids,
            "unexplained_id_conflict_count": unexplained_id_conflicts,
            "combined_window_backward_timestamp_events": backward_window_events,
            "access_control_signal_count": access_control_signals,
            "breaking_schema_event_count": breaking_schema_events,
            "app_page_1_2_failure_runs": app_failure_runs,
        },
    }
    atomic_json_write(output_path, comparison_payload)
    return comparison_payload


def _walk_keys(value: Any) -> Iterable[str]:
    if isinstance(value, dict):
        for key, child in value.items():
            yield str(key).lower()
            yield from _walk_keys(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_keys(child)


def verify_artifacts(manifest_path: Path = DEFAULT_MANIFEST) -> dict[str, Any]:
    manifest = load_json(manifest_path)
    errors: list[str] = []
    checked_files = 0
    for run in manifest["runs"]:
        if run["status"] not in {"completed", "stopped"}:
            continue
        expected = len(APPS) * len(PAGES) if run["status"] == "completed" else None
        if expected is not None and len(run["output_files"]) != expected:
            errors.append(
                f"{run['run_id']} has {len(run['output_files'])} files; expected {expected}"
            )
        seen_pairs: set[tuple[str, int]] = set()
        for relative in run["output_files"]:
            path = REPO_ROOT / relative
            if not path.exists():
                errors.append(f"Missing evidence file: {relative}")
                continue
            evidence = load_json(path)
            checked_files += 1
            pair = (evidence.get("app"), int(evidence.get("page")))
            if pair in seen_pairs:
                errors.append(f"Duplicate app/page file in {run['run_id']}: {pair}")
            seen_pairs.add(pair)
            if parse_datetime(evidence.get("collection_timestamp_utc")) is None:
                errors.append(f"Invalid collection timestamp: {relative}")
            if len(evidence.get("response_sha256", "")) != 64:
                errors.append(f"Invalid response hash: {relative}")
            for record in evidence.get("records", []):
                if set(record) != set(NORMALIZED_FIELDS):
                    errors.append(f"Unexpected record schema: {relative}")
            keys = set(_walk_keys(evidence))
            disallowed = keys & DISALLOWED_KEYS
            if disallowed:
                errors.append(
                    f"Reviewer-profile keys found in {relative}: {sorted(disallowed)}"
                )
    comparison = generate_comparison(manifest_path)
    result = {
        "valid": not errors,
        "checked_evidence_files": checked_files,
        "comparison_status": comparison["status"],
        "errors": errors,
    }
    if errors:
        raise ValidationError(json.dumps(result, indent=2))
    return result


def status_payload(manifest_path: Path = DEFAULT_MANIFEST) -> dict[str, Any]:
    manifest = init_manifest(manifest_path)
    now = utc_now()
    next_pending = next(
        (run for run in manifest["runs"] if run["status"] == "pending"), None
    )
    return {
        "validation_status": manifest["status"],
        "now_utc": iso_utc(now),
        "completed_runs": [
            run["run_id"] for run in manifest["runs"] if run["status"] == "completed"
        ],
        "stopped_runs": [
            run["run_id"] for run in manifest["runs"] if run["status"] == "stopped"
        ],
        "next_run": copy.deepcopy(next_pending),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST,
        help="Path to the validation run manifest",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_cmd = subparsers.add_parser("init", help="Create the four-run manifest")
    init_cmd.add_argument("--start-utc", help="Optional ISO-8601 T0")
    init_cmd.add_argument("--force", action="store_true")

    collect_cmd = subparsers.add_parser(
        "collect-due", help="Collect the earliest pending run when due"
    )
    collect_cmd.add_argument("--force-next", action="store_true")
    collect_cmd.add_argument("--request-delay", type=float, default=1.0)
    collect_cmd.add_argument("--retry-delay", type=float, default=10.0)
    collect_cmd.add_argument("--timeout", type=float, default=30.0)

    subparsers.add_parser("compare", help="Regenerate the comparison artifact")
    subparsers.add_parser("verify", help="Verify evidence privacy and integrity")
    subparsers.add_parser("status", help="Show manifest status")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "init":
        start = parse_datetime(args.start_utc) if args.start_utc else None
        if args.start_utc and start is None:
            raise SystemExit("--start-utc is not a valid ISO-8601 timestamp")
        result = init_manifest(args.manifest, start, force=args.force)
    elif args.command == "collect-due":
        with collection_lock(args.manifest):
            result = collect_due(
                args.manifest,
                force_next=args.force_next,
                request_delay=args.request_delay,
                retry_delay=args.retry_delay,
                timeout=args.timeout,
            )
    elif args.command == "compare":
        result = generate_comparison(args.manifest)
    elif args.command == "verify":
        result = verify_artifacts(args.manifest)
    else:
        result = status_payload(args.manifest)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
