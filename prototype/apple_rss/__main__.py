from __future__ import annotations

import argparse
import json
from pathlib import Path

from .core import (
    analyze_collection,
    collect_due,
    init_manifest,
    parse_datetime,
    status_payload,
    verify_collection,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Configurable controlled collector for Apple customer-review RSS feeds."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_command = subparsers.add_parser("init", help="Create a collection manifest")
    init_command.add_argument("--config", type=Path, required=True)
    init_command.add_argument("--manifest", type=Path)
    init_command.add_argument("--start-utc")
    init_command.add_argument("--force", action="store_true")

    collect_command = subparsers.add_parser(
        "collect-due", help="Collect the earliest due or interrupted occasion"
    )
    collect_command.add_argument("--manifest", type=Path, required=True)
    collect_command.add_argument(
        "--force", action="store_true", help="Collect the next occasion before it is due"
    )

    for name, help_text in (
        ("status", "Show collection progress"),
        ("analyze", "Generate repeatability and EDA outputs"),
        ("verify", "Verify raw hashes, coverage, and privacy invariants"),
    ):
        command = subparsers.add_parser(name, help=help_text)
        command.add_argument("--manifest", type=Path, required=True)

    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "init":
        start = parse_datetime(args.start_utc) if args.start_utc else None
        if args.start_utc and start is None:
            raise SystemExit("--start-utc is not a valid ISO-8601 timestamp")
        result = init_manifest(
            args.config,
            manifest_path=args.manifest,
            start=start,
            force=args.force,
        )
    elif args.command == "collect-due":
        result = collect_due(args.manifest, force=args.force)
    elif args.command == "status":
        result = status_payload(args.manifest)
    elif args.command == "analyze":
        result = analyze_collection(args.manifest)
    else:
        result = verify_collection(args.manifest)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
