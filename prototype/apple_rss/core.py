from __future__ import annotations

import csv
import fcntl
import hashlib
import json
import math
import os
import random
import re
import ssl
import statistics
import tempfile
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Sequence


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = REPO_ROOT / "prototype" / "config" / "sample_collection.json"
DEFAULT_OUTPUT_ROOT = REPO_ROOT / "prototype" / "data"
DEFAULT_MANIFEST = DEFAULT_OUTPUT_ROOT / "run_manifest.json"
NORMALIZED_FIELDS = [
    "run_id",
    "collected_at_utc",
    "app_name",
    "app_id",
    "storefront",
    "page",
    "review_id",
    "review_timestamp",
    "rating",
    "title",
    "body",
    "app_version",
]
REVIEW_FIELDS = [
    "review_id",
    "review_timestamp",
    "rating",
    "title",
    "body",
    "app_version",
]
CORE_FIELDS = ["review_id", "review_timestamp", "rating", "title", "body"]
DISALLOWED_OUTPUT_KEYS = {
    "author",
    "reviewer",
    "reviewer_name",
    "reviewer_nickname",
    "reviewer_profile",
    "profile_uri",
    "profile_url",
    "link",
    "uri",
}
USER_AGENT = "DataSourceFeasibilityAssessment/2.0 (controlled prototype)"


class PrototypeError(RuntimeError):
    """Raised when an artifact cannot be trusted or a collection cannot proceed."""


class ConfigError(PrototypeError):
    """Raised when a collection config is invalid."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
    return slug or "app"


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def atomic_json_write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False
    ) as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def atomic_bytes_write(path: Path, value: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "wb", dir=path.parent, prefix=f".{path.name}.", delete=False
    ) as handle:
        handle.write(value)
        temporary = Path(handle.name)
    os.replace(temporary, path)


def atomic_jsonl_write(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False
    ) as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
            handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            value = json.loads(line)
            if not isinstance(value, dict):
                raise PrototypeError(f"{path}:{line_number} is not a JSON object")
            rows.append(value)
    return rows


def _repo_relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError as exc:
        raise ConfigError(f"Output path must stay inside the repository: {path}") from exc


def _resolve_repo_path(value: str | Path) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = REPO_ROOT / path
    resolved = path.resolve()
    try:
        resolved.relative_to(REPO_ROOT.resolve())
    except ValueError as exc:
        raise ConfigError(f"Path must stay inside the repository: {value}") from exc
    return resolved


def validate_config(config: dict[str, Any]) -> dict[str, Any]:
    required = {
        "collection_id",
        "apps",
        "storefronts",
        "page_range",
        "schedule_offsets_hours",
        "request_policy",
        "output_root",
    }
    missing = sorted(required - set(config))
    if missing:
        raise ConfigError(f"Missing config keys: {', '.join(missing)}")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{2,79}", str(config["collection_id"])):
        raise ConfigError("collection_id must be 3-80 safe filename characters")

    apps = config["apps"]
    if not isinstance(apps, list) or not apps:
        raise ConfigError("apps must be a non-empty list")
    app_ids: set[str] = set()
    app_names: set[str] = set()
    for app in apps:
        if not isinstance(app, dict) or set(app) != {"name", "app_id"}:
            raise ConfigError("Each app must contain exactly name and app_id")
        name = str(app["name"]).strip()
        app_id = str(app["app_id"]).strip()
        if not name or not app_id.isdigit():
            raise ConfigError("App names must be non-empty and app IDs must be numeric")
        if name.casefold() in app_names or app_id in app_ids:
            raise ConfigError("App names and IDs must be unique")
        app_names.add(name.casefold())
        app_ids.add(app_id)

    storefronts = config["storefronts"]
    if not isinstance(storefronts, list) or not storefronts:
        raise ConfigError("storefronts must be a non-empty list")
    normalized_storefronts = [str(value).casefold() for value in storefronts]
    if any(not re.fullmatch(r"[a-z]{2}", value) for value in normalized_storefronts):
        raise ConfigError("Each storefront must be a two-letter code")
    if len(set(normalized_storefronts)) != len(normalized_storefronts):
        raise ConfigError("Storefronts must be unique")

    page_range = config["page_range"]
    if not isinstance(page_range, dict) or set(page_range) != {"start", "end"}:
        raise ConfigError("page_range must contain exactly start and end")
    start, end = page_range["start"], page_range["end"]
    if not isinstance(start, int) or not isinstance(end, int) or start < 1 or end < start or end > 10:
        raise ConfigError("page_range must satisfy 1 <= start <= end <= 10")

    offsets = config["schedule_offsets_hours"]
    if (
        not isinstance(offsets, list)
        or len(offsets) < 3
        or any(not isinstance(value, (int, float)) or value < 0 for value in offsets)
        or offsets != sorted(set(offsets))
        or offsets[0] != 0
    ):
        raise ConfigError("schedule_offsets_hours must be unique ascending values starting at 0")

    policy = config["request_policy"]
    policy_keys = {
        "delay_seconds",
        "timeout_seconds",
        "retry_count",
        "retry_backoff_seconds",
        "minimum_occasion_separation_hours",
    }
    if not isinstance(policy, dict) or set(policy) != policy_keys:
        raise ConfigError(f"request_policy must contain exactly {sorted(policy_keys)}")
    for key in ("delay_seconds", "timeout_seconds", "retry_backoff_seconds", "minimum_occasion_separation_hours"):
        if not isinstance(policy[key], (int, float)) or policy[key] < 0:
            raise ConfigError(f"request_policy.{key} must be non-negative")
    if not isinstance(policy["retry_count"], int) or not 0 <= policy["retry_count"] <= 5:
        raise ConfigError("request_policy.retry_count must be an integer from 0 to 5")
    if policy["timeout_seconds"] <= 0:
        raise ConfigError("request_policy.timeout_seconds must be positive")

    output_root = _resolve_repo_path(str(config["output_root"]))
    normalized = json.loads(json.dumps(config))
    normalized["storefronts"] = normalized_storefronts
    normalized["output_root"] = _repo_relative(output_root)
    return normalized


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    value = load_json(path.resolve())
    if not isinstance(value, dict):
        raise ConfigError("Config root must be a JSON object")
    return validate_config(value)


def pages_for(config: dict[str, Any]) -> list[int]:
    return list(range(config["page_range"]["start"], config["page_range"]["end"] + 1))


def expected_request_count(config: dict[str, Any]) -> int:
    return len(config["apps"]) * len(config["storefronts"]) * len(pages_for(config))


def rss_url(app_id: str, storefront: str, page: int) -> str:
    if not str(app_id).isdigit():
        raise ConfigError("app_id must be numeric")
    if not re.fullmatch(r"[a-z]{2}", storefront.casefold()):
        raise ConfigError("storefront must be a two-letter code")
    if not 1 <= int(page) <= 10:
        raise ConfigError("page must be between 1 and 10")
    return (
        f"https://itunes.apple.com/{storefront.casefold()}/rss/customerreviews/"
        f"page={int(page)}/id={app_id}/sortby=mostrecent/json"
    )


def init_manifest(
    config_path: Path = DEFAULT_CONFIG,
    *,
    manifest_path: Path | None = None,
    start: datetime | None = None,
    force: bool = False,
) -> dict[str, Any]:
    config_path = config_path.resolve()
    config = load_config(config_path)
    output_root = _resolve_repo_path(config["output_root"])
    manifest_path = (manifest_path or output_root / "run_manifest.json").resolve()
    _resolve_repo_path(manifest_path)
    if manifest_path.exists() and not force:
        raise PrototypeError(f"Manifest already exists: {manifest_path}")
    start = (start or utc_now()).astimezone(timezone.utc).replace(microsecond=0)
    runs = []
    for index, offset in enumerate(config["schedule_offsets_hours"], start=1):
        runs.append(
            {
                "run_id": f"run_{index}",
                "offset_hours": offset,
                "scheduled_at_utc": iso_utc(start + timedelta(hours=offset)),
                "status": "pending",
                "actual_started_at_utc": None,
                "actual_completed_at_utc": None,
                "schedule_delay_minutes": None,
                "attempted_request_count": 0,
                "successful_request_count": 0,
                "normalized_record_count": 0,
            }
        )
    manifest = {
        "schema_version": 1,
        "collection_id": config["collection_id"],
        "created_at_utc": iso_utc(utc_now()),
        "t0_utc": iso_utc(start),
        "config_path": _repo_relative(config_path),
        "config": config,
        "expected_requests_per_run": expected_request_count(config),
        "runs": runs,
        "status": "in_progress",
    }
    atomic_json_write(manifest_path, manifest)
    return manifest


@contextmanager
def collection_lock(manifest_path: Path) -> Iterator[None]:
    lock_path = manifest_path.with_suffix(f"{manifest_path.suffix}.collect.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise PrototypeError(f"Another collector holds the lock: {lock_path}") from exc
        handle.seek(0)
        handle.truncate()
        handle.write(f"pid={os.getpid()} acquired_at_utc={iso_utc(utc_now())}\n")
        handle.flush()
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def request_key(run_id: str, app_id: str, storefront: str, page: int) -> str:
    return f"{run_id}|{app_id}|{storefront}|{page}"


def _request_paths(
    output_root: Path,
    run_id: str,
    app_name: str,
    storefront: str,
    page: int,
) -> tuple[Path, Path]:
    stem = Path(run_id) / storefront / slugify(app_name) / f"page_{page}"
    return output_root / "raw" / stem.with_suffix(".response"), output_root / "metadata" / stem.with_suffix(".json")


def _node_label(node: Any) -> Any:
    return node.get("label") if isinstance(node, dict) else None


def parse_feed(body: bytes) -> tuple[list[dict[str, Any]], str]:
    payload = json.loads(body.decode("utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("feed"), dict):
        raise PrototypeError("JSON response does not contain a feed object")
    entries = payload["feed"].get("entry", [])
    if entries is None:
        entries = []
    if not isinstance(entries, list):
        raise PrototypeError("feed.entry is not a list")
    source_fields: set[str] = set()
    records: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise PrototypeError("feed.entry contains a non-object value")
        source_fields.update(str(key) for key in entry)
        records.append(
            {
                "review_id": _node_label(entry.get("id")),
                "review_timestamp": _node_label(entry.get("updated")),
                "rating": _node_label(entry.get("im:rating")),
                "title": _node_label(entry.get("title")),
                "body": _node_label(entry.get("content")),
                "app_version": _node_label(entry.get("im:version")),
            }
        )
    material = json.dumps(sorted(source_fields), separators=(",", ":")).encode()
    return records, hashlib.sha256(material).hexdigest()


def _http_error_body(error: urllib.error.HTTPError) -> tuple[bytes, str | None]:
    try:
        body = error.read()
    except Exception:
        body = b""
    return body, error.headers.get("Content-Type") if error.headers else None


def trusted_urlopen(request: urllib.request.Request, *, timeout: float):
    """Open HTTPS using certifi's maintained CA bundle without disabling verification."""
    try:
        import certifi  # type: ignore
    except ImportError as exc:
        raise PrototypeError(
            "certifi is required for verified HTTPS; install prototype/requirements.txt"
        ) from exc
    context = ssl.create_default_context(cafile=certifi.where())
    return urllib.request.urlopen(request, timeout=timeout, context=context)


def fetch_response(
    url: str,
    *,
    timeout_seconds: float,
    retry_count: int,
    retry_backoff_seconds: float,
    opener: Callable[..., Any] | None = None,
    sleeper: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    opener = opener or trusted_urlopen
    attempts: list[dict[str, Any]] = []
    final: dict[str, Any] = {}
    for attempt in range(1, retry_count + 2):
        attempted_at = utc_now()
        started = time.monotonic()
        request = urllib.request.Request(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            method="GET",
        )
        try:
            with opener(request, timeout=timeout_seconds) as response:
                body = response.read()
                status = int(getattr(response, "status", response.getcode()))
                content_type = response.headers.get("Content-Type")
                final = {
                    "body": body,
                    "http_status": status,
                    "content_type": content_type,
                    "error_type": None,
                    "error_message": None,
                }
        except urllib.error.HTTPError as error:
            body, content_type = _http_error_body(error)
            final = {
                "body": body,
                "http_status": int(error.code),
                "content_type": content_type,
                "error_type": "HTTPError",
                "error_message": str(error.reason),
            }
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            final = {
                "body": b"",
                "http_status": None,
                "content_type": None,
                "error_type": type(error).__name__,
                "error_message": str(error),
            }
        elapsed_ms = round((time.monotonic() - started) * 1000, 3)
        attempts.append(
            {
                "attempt": attempt,
                "attempted_at_utc": iso_utc(attempted_at),
                "http_status": final["http_status"],
                "elapsed_ms": elapsed_ms,
                "error_type": final["error_type"],
                "error_message": final["error_message"],
            }
        )
        status = final["http_status"]
        transient = status is None or status == 429 or (status is not None and status >= 500)
        if transient and attempt <= retry_count:
            sleeper(retry_backoff_seconds * attempt)
            continue
        break
    final["attempts"] = attempts
    return final


def _build_metadata(
    *,
    manifest: dict[str, Any],
    run_id: str,
    app: dict[str, str],
    storefront: str,
    page: int,
    url: str,
    raw_path: Path,
    result: dict[str, Any],
    collected_at: datetime,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    body: bytes = result["body"]
    records: list[dict[str, Any]] = []
    schema_fingerprint: str | None = None
    parse_error: str | None = None
    if result["http_status"] == 200:
        try:
            records, schema_fingerprint = parse_feed(body)
        except (UnicodeDecodeError, json.JSONDecodeError, PrototypeError) as error:
            parse_error = str(error)
    rows = [
        {
            "run_id": run_id,
            "collected_at_utc": iso_utc(collected_at),
            "app_name": app["name"],
            "app_id": app["app_id"],
            "storefront": storefront,
            "page": page,
            **record,
        }
        for record in records
    ]
    metadata = {
        "schema_version": 1,
        "collection_id": manifest["collection_id"],
        "request_key": request_key(run_id, app["app_id"], storefront, page),
        "run_id": run_id,
        "app_name": app["name"],
        "app_id": app["app_id"],
        "storefront": storefront,
        "page": page,
        "request": {
            "method": "GET",
            "url": url,
            "user_agent": USER_AGENT,
            "timeout_seconds": manifest["config"]["request_policy"]["timeout_seconds"],
        },
        "collected_at_utc": iso_utc(collected_at),
        "http_status": result["http_status"],
        "content_type": result["content_type"],
        "attempts": result["attempts"],
        "raw_path": _repo_relative(raw_path),
        "raw_byte_count": len(body),
        "response_sha256": hashlib.sha256(body).hexdigest(),
        "parse_success": result["http_status"] == 200 and parse_error is None,
        "parse_error": parse_error,
        "entry_count": len(records),
        "is_empty": not records,
        "source_schema_fingerprint": schema_fingerprint,
        "error": {
            "type": result["error_type"],
            "message": result["error_message"],
        },
    }
    return metadata, rows


def _request_combinations(config: dict[str, Any]) -> Iterator[tuple[dict[str, str], str, int]]:
    for app in config["apps"]:
        for storefront in config["storefronts"]:
            for page in pages_for(config):
                yield app, storefront, page


def _read_metadata_for_run(output_root: Path, run_id: str) -> list[dict[str, Any]]:
    root = output_root / "metadata" / run_id
    return [load_json(path) for path in sorted(root.rglob("page_*.json"))] if root.exists() else []


def _rebuild_normalized_run(
    output_root: Path, run: dict[str, Any]
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for metadata in _read_metadata_for_run(output_root, run["run_id"]):
        if not metadata.get("parse_success"):
            continue
        raw_path = _resolve_repo_path(metadata["raw_path"])
        body = raw_path.read_bytes()
        if hashlib.sha256(body).hexdigest() != metadata["response_sha256"]:
            raise PrototypeError(f"Raw response hash mismatch: {raw_path}")
        records, fingerprint = parse_feed(body)
        if fingerprint != metadata["source_schema_fingerprint"]:
            raise PrototypeError(f"Schema fingerprint mismatch: {raw_path}")
        for record in records:
            rows.append(
                {
                    "run_id": run["run_id"],
                    "collected_at_utc": metadata["collected_at_utc"],
                    "app_name": metadata["app_name"],
                    "app_id": metadata["app_id"],
                    "storefront": metadata["storefront"],
                    "page": metadata["page"],
                    **record,
                }
            )
    normalized_path = output_root / "normalized" / f"{run['run_id']}.jsonl"
    atomic_jsonl_write(normalized_path, rows)
    return rows


def _select_run(manifest: dict[str, Any], *, force: bool, now: datetime) -> dict[str, Any] | None:
    for run in manifest["runs"]:
        if run["status"] == "running":
            return run
    pending = [run for run in manifest["runs"] if run["status"] == "pending"]
    if not pending:
        return None
    candidate = pending[0]
    scheduled = parse_datetime(candidate["scheduled_at_utc"])
    if not force and scheduled and scheduled > now:
        return None
    completed = [
        run for run in manifest["runs"] if run["status"] == "completed" and run["actual_started_at_utc"]
    ]
    if completed and not force:
        prior_started = parse_datetime(completed[-1]["actual_started_at_utc"])
        minimum = manifest["config"]["request_policy"]["minimum_occasion_separation_hours"]
        if prior_started and now < prior_started + timedelta(hours=minimum):
            return None
    return candidate


def collect_due(
    manifest_path: Path,
    *,
    force: bool = False,
    opener: Callable[..., Any] | None = None,
    sleeper: Callable[[float], None] = time.sleep,
    now_fn: Callable[[], datetime] = utc_now,
) -> dict[str, Any]:
    manifest_path = manifest_path.resolve()
    with collection_lock(manifest_path):
        manifest = load_json(manifest_path)
        now = now_fn().astimezone(timezone.utc)
        run = _select_run(manifest, force=force, now=now)
        if run is None:
            return status_payload(manifest_path) | {"action": "no_run_due"}
        output_root = _resolve_repo_path(manifest["config"]["output_root"])
        if run["status"] == "pending":
            run["status"] = "running"
            run["actual_started_at_utc"] = iso_utc(now)
            scheduled = parse_datetime(run["scheduled_at_utc"])
            run["schedule_delay_minutes"] = (
                round((now - scheduled).total_seconds() / 60, 2) if scheduled else None
            )
            atomic_json_write(manifest_path, manifest)

        policy = manifest["config"]["request_policy"]
        combinations = list(_request_combinations(manifest["config"]))
        for index, (app, storefront, page) in enumerate(combinations):
            raw_path, metadata_path = _request_paths(
                output_root, run["run_id"], app["name"], storefront, page
            )
            if metadata_path.exists():
                metadata = load_json(metadata_path)
                if not raw_path.exists():
                    raise PrototypeError(f"Metadata exists without raw response: {metadata_path}")
                if hashlib.sha256(raw_path.read_bytes()).hexdigest() != metadata["response_sha256"]:
                    raise PrototypeError(f"Existing raw response hash mismatch: {raw_path}")
                continue
            url = rss_url(app["app_id"], storefront, page)
            collected_at = now_fn().astimezone(timezone.utc)
            result = fetch_response(
                url,
                timeout_seconds=policy["timeout_seconds"],
                retry_count=policy["retry_count"],
                retry_backoff_seconds=policy["retry_backoff_seconds"],
                opener=opener,
                sleeper=sleeper,
            )
            atomic_bytes_write(raw_path, result["body"])
            metadata, _ = _build_metadata(
                manifest=manifest,
                run_id=run["run_id"],
                app=app,
                storefront=storefront,
                page=page,
                url=url,
                raw_path=raw_path,
                result=result,
                collected_at=collected_at,
            )
            atomic_json_write(metadata_path, metadata)
            if index < len(combinations) - 1 and policy["delay_seconds"]:
                sleeper(policy["delay_seconds"])

        rows = _rebuild_normalized_run(output_root, run)
        metadata_rows = _read_metadata_for_run(output_root, run["run_id"])
        run["attempted_request_count"] = len(metadata_rows)
        run["successful_request_count"] = sum(
            int(item.get("http_status") == 200 and item.get("parse_success"))
            for item in metadata_rows
        )
        run["normalized_record_count"] = len(rows)
        run["actual_completed_at_utc"] = iso_utc(now_fn())
        run["status"] = "completed"
        manifest["status"] = (
            "complete"
            if all(item["status"] == "completed" for item in manifest["runs"])
            else "in_progress"
        )
        atomic_json_write(manifest_path, manifest)
        return {
            "action": "collected",
            "run_id": run["run_id"],
            "attempted_request_count": run["attempted_request_count"],
            "successful_request_count": run["successful_request_count"],
            "normalized_record_count": run["normalized_record_count"],
            "collection_status": manifest["status"],
        }


def status_payload(manifest_path: Path) -> dict[str, Any]:
    manifest = load_json(manifest_path.resolve())
    now = utc_now()
    next_run = next((run for run in manifest["runs"] if run["status"] in {"pending", "running"}), None)
    return {
        "collection_id": manifest["collection_id"],
        "status": manifest["status"],
        "now_utc": iso_utc(now),
        "completed_runs": [run["run_id"] for run in manifest["runs"] if run["status"] == "completed"],
        "next_run": (
            {
                "run_id": next_run["run_id"],
                "status": next_run["status"],
                "scheduled_at_utc": next_run["scheduled_at_utc"],
            }
            if next_run
            else None
        ),
    }


def _walk_keys(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for key, child in value.items():
            yield str(key).casefold()
            yield from _walk_keys(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_keys(child)


def _privacy_scan_rows(rows: Iterable[dict[str, Any]]) -> list[str]:
    violations: list[str] = []
    for index, row in enumerate(rows, start=1):
        if set(row) != set(NORMALIZED_FIELDS):
            violations.append(f"row {index} has unexpected fields: {sorted(set(row) ^ set(NORMALIZED_FIELDS))}")
        prohibited = set(_walk_keys(row)) & DISALLOWED_OUTPUT_KEYS
        if prohibited:
            violations.append(f"row {index} contains prohibited keys: {sorted(prohibited)}")
    return violations


def verify_collection(manifest_path: Path) -> dict[str, Any]:
    manifest_path = manifest_path.resolve()
    manifest = load_json(manifest_path)
    config = validate_config(manifest["config"])
    output_root = _resolve_repo_path(config["output_root"])
    expected_per_run = expected_request_count(config)
    errors: list[str] = []
    request_keys: set[str] = set()
    total_metadata = 0
    total_normalized = 0
    for run in manifest["runs"]:
        metadata_rows = _read_metadata_for_run(output_root, run["run_id"])
        total_metadata += len(metadata_rows)
        for metadata in metadata_rows:
            key = metadata.get("request_key")
            if key in request_keys:
                errors.append(f"Duplicate request key: {key}")
            request_keys.add(key)
            raw_path = _resolve_repo_path(metadata["raw_path"])
            if not raw_path.exists():
                errors.append(f"Missing raw response: {raw_path}")
                continue
            actual_hash = hashlib.sha256(raw_path.read_bytes()).hexdigest()
            if actual_hash != metadata.get("response_sha256"):
                errors.append(f"Raw hash mismatch: {raw_path}")
        normalized_path = output_root / "normalized" / f"{run['run_id']}.jsonl"
        rows = load_jsonl(normalized_path)
        total_normalized += len(rows)
        errors.extend(f"{normalized_path}: {item}" for item in _privacy_scan_rows(rows))
        if run["status"] == "completed" and len(metadata_rows) != expected_per_run:
            errors.append(
                f"{run['run_id']} has {len(metadata_rows)} metadata files; expected {expected_per_run}"
            )

    return {
        "verified": not errors,
        "errors": errors,
        "completed_run_count": sum(run["status"] == "completed" for run in manifest["runs"]),
        "expected_run_count": len(manifest["runs"]),
        "expected_requests_per_run": expected_per_run,
        "metadata_file_count": total_metadata,
        "normalized_record_count": total_normalized,
        "unique_request_key_count": len(request_keys),
        "privacy_field_violations": sum("prohibited" in error or "unexpected fields" in error for error in errors),
    }


def _write_csv(path: Path, rows: Sequence[dict[str, Any]], fieldnames: Sequence[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    names = list(fieldnames or (list(rows[0]) if rows else []))
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", newline="", dir=path.parent, prefix=f".{path.name}.", delete=False
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=names, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        temporary = Path(handle.name)
    os.replace(temporary, path)


def _present(value: Any) -> bool:
    return value is not None and (not isinstance(value, str) or bool(value.strip()))


def _time_bounds(rows: Iterable[dict[str, Any]]) -> tuple[str | None, str | None, float | None]:
    values = [parse_datetime(str(row.get("review_timestamp") or "")) for row in rows]
    parsed = sorted(value for value in values if value is not None)
    if not parsed:
        return None, None, None
    return iso_utc(parsed[0]), iso_utc(parsed[-1]), round((parsed[-1] - parsed[0]).total_seconds() / 3600, 4)


def _set_metrics(prior: Sequence[dict[str, Any]], current: Sequence[dict[str, Any]]) -> dict[str, Any]:
    prior_ids = {str(row["review_id"]) for row in prior if _present(row.get("review_id"))}
    current_ids = {str(row["review_id"]) for row in current if _present(row.get("review_id"))}
    overlap = prior_ids & current_ids
    new_ids = current_ids - prior_ids
    disappeared = prior_ids - current_ids
    union = prior_ids | current_ids
    prior_oldest, prior_newest, prior_span = _time_bounds(prior)
    current_oldest, current_newest, current_span = _time_bounds(current)
    movement = "not_comparable"
    prior_newest_dt = parse_datetime(prior_newest)
    current_newest_dt = parse_datetime(current_newest)
    if prior_newest_dt and current_newest_dt:
        movement = "forward" if current_newest_dt > prior_newest_dt else "backward" if current_newest_dt < prior_newest_dt else "unchanged"
    prior_map = {str(row["review_id"]): row for row in prior if _present(row.get("review_id"))}
    current_map = {str(row["review_id"]): row for row in current if _present(row.get("review_id"))}
    conflicts = 0
    for review_id in overlap:
        left, right = prior_map[review_id], current_map[review_id]
        changed = any(left.get(field) != right.get(field) for field in REVIEW_FIELDS if field != "review_timestamp")
        timestamp_advanced = (
            parse_datetime(right.get("review_timestamp"))
            and parse_datetime(left.get("review_timestamp"))
            and parse_datetime(right.get("review_timestamp")) > parse_datetime(left.get("review_timestamp"))
        )
        if changed and not timestamp_advanced:
            conflicts += 1
    return {
        "prior_count": len(prior),
        "current_count": len(current),
        "prior_unique_id_count": len(prior_ids),
        "current_unique_id_count": len(current_ids),
        "overlap_count": len(overlap),
        "new_id_count": len(new_ids),
        "disappeared_id_count": len(disappeared),
        "jaccard_overlap": round(len(overlap) / len(union), 4) if union else None,
        "prior_oldest_timestamp_utc": prior_oldest,
        "prior_newest_timestamp_utc": prior_newest,
        "prior_timestamp_span_hours": prior_span,
        "current_oldest_timestamp_utc": current_oldest,
        "current_newest_timestamp_utc": current_newest,
        "current_timestamp_span_hours": current_span,
        "newest_timestamp_movement": movement,
        "unexplained_id_conflict_count": conflicts,
    }


def _group(rows: Sequence[dict[str, Any]], keys: Sequence[str]) -> dict[tuple[Any, ...], list[dict[str, Any]]]:
    grouped: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[tuple(row.get(key) for key in keys)].append(row)
    return grouped


def _percentile(values: Sequence[int], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    low, high = math.floor(position), math.ceil(position)
    if low == high:
        return float(ordered[low])
    return round(ordered[low] + (ordered[high] - ordered[low]) * (position - low), 4)


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.casefold()).strip()


def detect_language(text: str) -> tuple[str, str]:
    normalized = _normalize_text(text)
    if len(normalized) < 20:
        return "unknown", "too_short"
    try:
        from langdetect import DetectorFactory, LangDetectException, detect  # type: ignore

        DetectorFactory.seed = 0
        random.seed(0)
        try:
            return detect(normalized), "langdetect_seed_0"
        except LangDetectException:
            return "unknown", "langdetect_unclassified"
    except ImportError:
        if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", normalized):
            return "ja", "deterministic_script_fallback"
        if re.search(r"[\u0400-\u04ff]", normalized):
            return "ru", "deterministic_script_fallback"
        if re.search(r"\b(the|and|this|that|app|with|for|is|it)\b", normalized):
            return "en", "deterministic_word_fallback"
        return "unknown", "deterministic_fallback"


def analyze_collection(manifest_path: Path) -> dict[str, Any]:
    manifest = load_json(manifest_path.resolve())
    output_root = _resolve_repo_path(manifest["config"]["output_root"])
    results_root = output_root / "analysis"
    results_root.mkdir(parents=True, exist_ok=True)
    all_rows: list[dict[str, Any]] = []
    rows_by_run: dict[str, list[dict[str, Any]]] = {}
    for run in manifest["runs"]:
        rows = load_jsonl(output_root / "normalized" / f"{run['run_id']}.jsonl")
        rows_by_run[run["run_id"]] = rows
        all_rows.extend(rows)

    completed_runs = [run for run in manifest["runs"] if run["status"] == "completed"]
    dimensions = ["run_id", "app_name", "storefront", "page"]
    grouped = _group(all_rows, dimensions)
    volume_rows: list[dict[str, Any]] = []
    completeness_rows: list[dict[str, Any]] = []
    timestamp_rows: list[dict[str, Any]] = []
    version_rows: list[dict[str, Any]] = []
    text_rows: list[dict[str, Any]] = []
    language_rows: list[dict[str, Any]] = []
    language_methods: Counter[str] = Counter()
    now = utc_now()
    expected_dimension_keys = [
        (run["run_id"], app["name"], storefront, page)
        for run in completed_runs
        for app in manifest["config"]["apps"]
        for storefront in manifest["config"]["storefronts"]
        for page in pages_for(manifest["config"])
    ]
    for key in expected_dimension_keys:
        values = grouped.get(key, [])
        base = dict(zip(dimensions, key))
        ids = [str(row["review_id"]) for row in values if _present(row.get("review_id"))]
        volume_rows.append(base | {"record_count": len(values), "unique_review_id_count": len(set(ids)), "duplicate_review_id_count": len(ids) - len(set(ids))})
        for field in REVIEW_FIELDS:
            present = sum(_present(row.get(field)) for row in values)
            completeness_rows.append(base | {"field": field, "present_count": present, "total_count": len(values), "completeness_rate": round(present / len(values), 4) if values else None})
        oldest, newest, span = _time_bounds(values)
        parsed_sequence = [parse_datetime(row.get("review_timestamp")) for row in values]
        parsed_sequence = [value for value in parsed_sequence if value is not None]
        out_of_order = sum(right > left for left, right in zip(parsed_sequence, parsed_sequence[1:]))
        future = sum(value > now + timedelta(minutes=5) for value in parsed_sequence)
        timestamp_rows.append(base | {"oldest_timestamp_utc": oldest, "newest_timestamp_utc": newest, "span_hours": span, "out_of_order_count": out_of_order, "future_timestamp_count": future})
        versions = [str(row["app_version"]) for row in values if _present(row.get("app_version"))]
        version_rows.append(base | {"version_present_count": len(versions), "total_count": len(values), "availability_rate": round(len(versions) / len(values), 4) if values else None, "unique_version_count": len(set(versions))})
        char_lengths = [len(str(row.get("body") or "")) for row in values]
        word_lengths = [len(str(row.get("body") or "").split()) for row in values]
        text_rows.append(base | {"record_count": len(values), "character_mean": round(statistics.fmean(char_lengths), 4) if char_lengths else None, "character_median": statistics.median(char_lengths) if char_lengths else None, "character_p95": _percentile(char_lengths, 0.95), "word_mean": round(statistics.fmean(word_lengths), 4) if word_lengths else None, "word_median": statistics.median(word_lengths) if word_lengths else None, "word_p95": _percentile(word_lengths, 0.95)})
        detected = Counter()
        for row in values:
            language, method = detect_language(f"{row.get('title') or ''} {row.get('body') or ''}")
            detected[language] += 1
            language_methods[method] += 1
        for language, count in sorted(detected.items()):
            language_rows.append(base | {"language": language, "count": count, "share": round(count / len(values), 4) if values else None})

    _write_csv(results_root / "review_volume.csv", volume_rows)
    _write_csv(results_root / "field_completeness.csv", completeness_rows)
    _write_csv(results_root / "timestamp_coverage.csv", timestamp_rows)
    _write_csv(results_root / "app_version_availability.csv", version_rows)
    _write_csv(results_root / "text_length_summary.csv", text_rows)
    _write_csv(results_root / "language_distribution.csv", language_rows)

    repeat_counts: dict[str, set[str]] = defaultdict(set)
    repeat_occurrences: Counter[str] = Counter()
    for row in all_rows:
        normalized = _normalize_text(str(row.get("body") or ""))
        if normalized:
            repeat_occurrences[normalized] += 1
            if _present(row.get("review_id")):
                repeat_counts[normalized].add(str(row["review_id"]))
    repeated_rows = [
        {
            "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "occurrence_count": count,
            "distinct_review_id_count": len(repeat_counts[text]),
            "text_length": len(text),
        }
        for text, count in repeat_occurrences.items()
        if count > 1
    ]
    repeated_rows.sort(key=lambda row: (-row["occurrence_count"], row["text_sha256"]))
    _write_csv(results_root / "repeated_text.csv", repeated_rows, ["text_sha256", "occurrence_count", "distinct_review_id_count", "text_length"])

    metadata_by_run = {
        run["run_id"]: _read_metadata_for_run(output_root, run["run_id"])
        for run in manifest["runs"]
    }
    comparison_rows: list[dict[str, Any]] = []
    rolling_rows: list[dict[str, Any]] = []
    for prior_run, current_run in zip(completed_runs, completed_runs[1:]):
        prior_rows = rows_by_run[prior_run["run_id"]]
        current_rows = rows_by_run[current_run["run_id"]]
        for app in manifest["config"]["apps"]:
            for storefront in manifest["config"]["storefronts"]:
                prior_window: list[dict[str, Any]] = []
                current_window: list[dict[str, Any]] = []
                for page in pages_for(manifest["config"]):
                    prior_page = [row for row in prior_rows if row["app_id"] == app["app_id"] and row["storefront"] == storefront and row["page"] == page]
                    current_page = [row for row in current_rows if row["app_id"] == app["app_id"] and row["storefront"] == storefront and row["page"] == page]
                    prior_window.extend(prior_page)
                    current_window.extend(current_page)
                    prior_meta = next((item for item in metadata_by_run[prior_run["run_id"]] if item["app_id"] == app["app_id"] and item["storefront"] == storefront and item["page"] == page), {})
                    current_meta = next((item for item in metadata_by_run[current_run["run_id"]] if item["app_id"] == app["app_id"] and item["storefront"] == storefront and item["page"] == page), {})
                    comparison_rows.append({
                        "prior_run_id": prior_run["run_id"], "current_run_id": current_run["run_id"], "app_name": app["name"], "app_id": app["app_id"], "storefront": storefront, "page": page,
                        "prior_http_status": prior_meta.get("http_status"), "current_http_status": current_meta.get("http_status"),
                        "status_changed": prior_meta.get("http_status") != current_meta.get("http_status"),
                        "empty_page_transition": f"{'empty' if prior_meta.get('is_empty', True) else 'non_empty'}_to_{'empty' if current_meta.get('is_empty', True) else 'non_empty'}",
                        "schema_changed": (
                            not prior_meta.get("is_empty", True)
                            and not current_meta.get("is_empty", True)
                            and prior_meta.get("source_schema_fingerprint")
                            != current_meta.get("source_schema_fingerprint")
                        ),
                        **_set_metrics(prior_page, current_page),
                    })
                rolling_rows.append({"prior_run_id": prior_run["run_id"], "current_run_id": current_run["run_id"], "app_name": app["name"], "app_id": app["app_id"], "storefront": storefront, "page_window": f"{manifest['config']['page_range']['start']}-{manifest['config']['page_range']['end']}", **_set_metrics(prior_window, current_window)})
    metric_fields = [
        "prior_count", "current_count", "prior_unique_id_count", "current_unique_id_count",
        "overlap_count", "new_id_count", "disappeared_id_count", "jaccard_overlap",
        "prior_oldest_timestamp_utc", "prior_newest_timestamp_utc", "prior_timestamp_span_hours",
        "current_oldest_timestamp_utc", "current_newest_timestamp_utc", "current_timestamp_span_hours",
        "newest_timestamp_movement", "unexplained_id_conflict_count",
    ]
    _write_csv(
        results_root / "page_window_comparison.csv",
        comparison_rows,
        [
            "prior_run_id", "current_run_id", "app_name", "app_id", "storefront", "page",
            "prior_http_status", "current_http_status", "status_changed",
            "empty_page_transition", "schema_changed", *metric_fields,
        ],
    )
    _write_csv(
        results_root / "rolling_window_comparison.csv",
        rolling_rows,
        ["prior_run_id", "current_run_id", "app_name", "app_id", "storefront", "page_window", *metric_fields],
    )

    verification = verify_collection(manifest_path)
    metadata = [item for values in metadata_by_run.values() for item in values]
    successful = sum(item.get("http_status") == 200 and item.get("parse_success") for item in metadata)
    http_200 = sum(item.get("http_status") == 200 for item in metadata)
    request_success_rate = successful / len(metadata) if metadata else 0.0
    parse_success_rate = successful / http_200 if http_200 else 0.0
    review_id_rate = sum(_present(row.get("review_id")) for row in all_rows) / len(all_rows) if all_rows else 0.0
    core_present = sum(_present(row.get(field)) for row in all_rows for field in CORE_FIELDS)
    core_total = len(all_rows) * len(CORE_FIELDS)
    core_rate = core_present / core_total if core_total else 0.0
    conflicts = sum(row["unexplained_id_conflict_count"] for row in rolling_rows)
    all_runs_complete = len(completed_runs) == len(manifest["runs"])
    stable = all_runs_complete and request_success_rate >= 0.95 and parse_success_rate == 1.0 and review_id_rate == 1.0 and core_rate >= 0.99 and conflicts == 0 and verification["verified"]
    if not all_runs_complete:
        recommendation = "Collection in progress; database schema decision deferred."
    elif stable:
        recommendation = "Proceed to database schema design with review-ID deduplication, a rolling multi-page window, and anomaly monitoring."
    else:
        recommendation = "Hold database schema design until the failed acceptance criteria are resolved or recollected."
    decision = {
        "generated_at_utc": iso_utc(utc_now()),
        "collection_status": manifest["status"],
        "stable_enough_for_database_schema_design": stable,
        "recommendation": recommendation,
        "criteria": {
            "all_runs_complete": all_runs_complete,
            "request_success_rate": round(request_success_rate, 4),
            "request_success_threshold": 0.95,
            "successful_response_parse_rate": round(parse_success_rate, 4),
            "review_id_completeness_rate": round(review_id_rate, 4),
            "core_field_completeness_rate": round(core_rate, 4),
            "core_field_threshold": 0.99,
            "unexplained_id_conflict_count": conflicts,
            "privacy_and_integrity_verified": verification["verified"],
        },
        "observed_anomalies": {
            "backward_rolling_window_events": sum(row["newest_timestamp_movement"] == "backward" for row in rolling_rows),
            "page_status_change_events": sum(bool(row["status_changed"]) for row in comparison_rows),
            "page_schema_change_events": sum(bool(row["schema_changed"]) for row in comparison_rows),
            "source_order_timestamp_inversions": sum(row["out_of_order_count"] for row in timestamp_rows),
        },
        "language_detection_methods": dict(sorted(language_methods.items())),
    }
    atomic_json_write(results_root / "decision_summary.json", decision)
    return decision
