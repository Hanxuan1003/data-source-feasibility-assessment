#!/usr/bin/env python3
"""Finalize README and the Apple validation DOCX after all four runs."""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.shared import Pt
from docx.text.paragraph import Paragraph


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = (
    REPO_ROOT
    / "report"
    / "Data_Source_Feasibility_Assessment_App_Review_Update_Source.docx"
)
DEFAULT_OUTPUT = (
    REPO_ROOT
    / "report"
    / "Data_Source_Feasibility_Assessment_Apple_Validation_Update.docx"
)
DEFAULT_COMPARISON = (
    REPO_ROOT
    / "evidence"
    / "raw"
    / "AAS-OBS-06-Apple-Validation-Comparison.json"
)
EXPECTED_TEMPLATE_SHA256 = (
    "00b4ebe2eb24fe1157950a069b6add2de2ec07876a20643a9a11e92bdad80aa9"
)


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def pct(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:.1f}%"


def friendly_utc(value: str | None) -> str:
    if not value:
        return "not recorded"
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.strftime("%B %-d, %Y %H:%M UTC")


def replace_paragraph(paragraph, text: str) -> None:
    for run in list(paragraph.runs):
        paragraph._p.remove(run._r)
    paragraph.add_run(text)


def paragraph_by_prefix(document: Document, prefix: str):
    matches = [p for p in document.paragraphs if p.text.startswith(prefix)]
    if len(matches) != 1:
        raise RuntimeError(
            f"Expected exactly one paragraph beginning {prefix!r}; found {len(matches)}"
        )
    return matches[0]


def insert_paragraph_after(paragraph, text: str, style: str):
    new_p = OxmlElement("w:p")
    paragraph._p.addnext(new_p)
    new_paragraph = Paragraph(new_p, paragraph._parent)
    new_paragraph.style = style
    new_paragraph.add_run(text)
    return new_paragraph


def rating_for_dimension(
    dimension: str, summary: dict[str, Any], recommendation: str
) -> str:
    if dimension == "Accessibility & Compliance":
        return "2/5" if summary["access_control_signal_count"] else "3/5"
    if dimension == "Collection":
        return {
            "Move forward as primary source": "4/5",
            "Remain a limited prototype source": "3/5",
            "Put on hold": "2/5",
        }[recommendation]
    if dimension == "Metadata":
        rate = summary["core_field_completeness_rate"]
        return "4/5" if rate >= 0.99 else "3/5" if rate >= 0.95 else "2/5"
    if dimension == "Incremental":
        return {
            "Move forward as primary source": "4/5",
            "Remain a limited prototype source": "3/5",
            "Put on hold": "2/5",
        }[recommendation]
    if dimension == "Maintainability":
        return {
            "Move forward as primary source": "3/5",
            "Remain a limited prototype source": "2/5",
            "Put on hold": "1/5",
        }[recommendation]
    return "5/5"


def recommendation_sentence(recommendation: str) -> str:
    if recommendation == "Move forward as primary source":
        return (
            "Apple should move forward as the primary source for the next design "
            "stage, while remaining separate from production approval."
        )
    if recommendation == "Put on hold":
        return (
            "Apple should be put on hold because the controlled validation did "
            "not meet the minimum stability or metadata thresholds."
        )
    return (
        "Apple should remain a limited prototype source because the public route "
        "is usable but still requires a rolling ID window, repeated page reads, "
        "deduplication, and explicit stability monitoring."
    )


def collect_volume_metrics(comparison: dict[str, Any]) -> dict[str, int]:
    per_app: dict[str, set[str]] = {
        "Spotify": set(),
        "Duolingo": set(),
        "Reddit": set(),
    }
    for evidence_path in sorted(
        (REPO_ROOT / "evidence" / "raw").glob("AAS-OBS-06-*-page[12]-run_*.json")
    ):
        evidence = load_json(evidence_path)
        for record in evidence.get("records", []):
            review_id = record.get("review_id")
            if review_id:
                per_app[evidence["app"]].add(str(review_id))
    return {app: len(ids) for app, ids in per_app.items()}


def page_11_metrics(comparison: dict[str, Any]) -> tuple[int, int]:
    statuses = []
    for run in comparison["runs"]:
        for app_data in run["apps"].values():
            page = app_data["pages"].get("11")
            if page:
                statuses.append(page.get("http_status"))
    return statuses.count(400), len(statuses)


def page_10_transition_count(comparison: dict[str, Any]) -> int:
    transitions = 0
    for run_pair in comparison["consecutive_run_comparisons"]:
        for app_data in run_pair["apps"].values():
            page = app_data["pages"]["10"]
            if page.get("entry_count_change") not in (None, 0):
                transitions += 1
            elif page.get("status_changed"):
                transitions += 1
    return transitions


def update_score_table(
    document: Document, summary: dict[str, Any], recommendation: str
) -> None:
    score_table = document.tables[1]
    apple_row = next(
        row for row in score_table.rows if row.cells[0].text == "Apple App Store (public)"
    )
    dimensions = [
        "Accessibility & Compliance",
        "Collection",
        "Metadata",
        "Incremental",
        "Maintainability",
        "Insight",
    ]
    values = ["Apple App Store (public)"] + [
        rating_for_dimension(dimension, summary, recommendation)
        for dimension in dimensions
    ]
    for cell, value in zip(apple_row.cells, values):
        cell.text = value
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                run.font.size = Pt(9)


def build_docx(
    source: Path,
    output: Path,
    comparison: dict[str, Any],
) -> None:
    if sha256_file(source) != EXPECTED_TEMPLATE_SHA256:
        raise RuntimeError("DOCX template SHA-256 no longer matches artifact contract")
    shutil.copy2(source, output)
    document = Document(output)
    summary = comparison["decision_summary"]
    recommendation = summary["recommendation"]
    volume = collect_volume_metrics(comparison)
    page_11_400, page_11_total = page_11_metrics(comparison)
    page_10_changes = page_10_transition_count(comparison)
    first_run = comparison["runs"][0]
    last_run = comparison["runs"][-1]
    terminal_run_count = summary.get(
        "terminal_run_count", summary["completed_run_count"]
    )

    source_table = document.tables[0]
    apple_source_row = next(
        row for row in source_table.rows if row.cells[0].text == "Apple App Store"
    )
    source_values = [
        "Apple App Store",
        (
            "Spotify, Duolingo, Reddit public pages; App Store Connect API docs; "
            "public RSS JSON feed; July 8/12 evidence and four-run AAS-OBS-06 validation"
        ),
        (
            "Does the public route remain accessible, consistent, and usable for "
            "review-ID deduplication across four collection times?"
        ),
        "AAS-DOC-01 to AAS-DOC-03; AAS-OBS-01 to AAS-OBS-06",
    ]
    for cell, value in zip(apple_source_row.cells, source_values):
        cell.text = value
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                run.font.size = Pt(9)

    replace_paragraph(
        document.paragraphs[1],
        "Apple RSS limited stability validation update",
    )
    replace_paragraph(
        paragraph_by_prefix(document, "I used Spotify, Duolingo, and Reddit across"),
        (
            "I used Spotify, Duolingo, and Reddit across both stores. For Apple, "
            "the earlier July 8 and July 12 evidence was followed by a controlled "
            f"four-run US-storefront validation from "
            f"{friendly_utc(first_run['actual_started_at_utc'])} to "
            f"{friendly_utc(last_run['actual_completed_at_utc'])}. Each run requested pages "
            "1, 2, 10, and 11. The validation retained source URL, page, collection "
            "timestamp, review ID and timestamp, rating, title, body, and app "
            "version; it did not retain reviewer names, profile URIs, or author objects."
        ),
    )

    aas05 = paragraph_by_prefix(document, "AAS-OBS-05:")
    insert_paragraph_after(
        aas05,
        (
            f"AAS-OBS-06: {terminal_run_count} scheduled validation runs reached a "
            f"terminal state ({summary['completed_run_count']} completed; "
            f"{summary.get('stopped_run_count', 0)} stopped). Pages 1 and 2 "
            f"were accessible in {summary['page_1_2_success_count']} of "
            f"{summary['page_1_2_expected_count']} requests "
            f"({pct(summary['page_1_2_success_rate'])}); "
            f"{summary['page_1_2_nonempty_count']} of "
            f"{summary['page_1_2_expected_count']} responses were non-empty "
            f"({pct(summary['page_1_2_nonempty_rate'])}), returning "
            f"{summary['page_1_2_returned_record_count']} normalized reviews. "
            f"Core-field completeness "
            f"was {pct(summary['core_field_completeness_rate'])}. The combined "
            f"100-review windows recorded "
            f"{summary['combined_window_backward_timestamp_events']} backward "
            f"newest-timestamp events and "
            f"{summary['unexplained_id_conflict_count']} unexplained ID conflicts. "
            f"Page 10 changed status or count in {page_10_changes} consecutive "
            f"comparisons, while page 11 returned HTTP 400 in {page_11_400} of "
            f"{page_11_total} probes."
        ),
        "List Bullet",
    )

    replace_paragraph(
        paragraph_by_prefix(document, "The repeat test supports a narrow conclusion."),
        (
            f"The completed validation supports this decision: {recommendation}. "
            f"Across the four runs, review-ID presence was "
            f"{pct(summary['review_id_presence_rate'])}, and the collector recorded "
            f"{summary['access_control_signal_count']} access-control signals and "
            f"{summary['breaking_schema_event_count']} breaking-schema events. "
            f"Unique page-1/page-2 review volumes were Spotify {volume['Spotify']}, "
            f"Duolingo {volume['Duolingo']}, and Reddit {volume['Reddit']}. "
            f"{summary['page_1_2_empty_200_count']} of "
            f"{summary['page_1_2_expected_count']} parseable page-1/page-2 "
            f"responses were empty. "
            "The comparison still treats page 1 and page 2 as a rolling window, "
            "not as a guaranteed incremental cursor."
        ),
    )
    replace_paragraph(
        paragraph_by_prefix(document, "My judgment is that Apple is the most reasonable"),
        (
            f"{recommendation_sentence(recommendation)} Accessibility, metadata "
            "quality, review volume, and automated replay were evaluated separately "
            "from long-term policy and support expectations. The result does not "
            "approve scheduled production ingestion, model training, or indefinite storage."
        ),
    )

    update_score_table(document, summary, recommendation)
    replace_paragraph(
        paragraph_by_prefix(document, "Apple remains the next limited reliability-test"),
        (
            f"Apple's validation decision is: {recommendation}. The updated scores "
            "use AAS-OBS-06 and reflect the observed accessibility rate, field "
            "completeness, review-ID behavior, timestamp movement, and the continued "
            "lack of a public-feed support guarantee. Google Play's public score "
            "remains unchanged and excludes owner-only API fields."
        ),
    )

    replace_paragraph(
        paragraph_by_prefix(document, "Recommended next step:"),
        f"Validation decision: {recommendation}",
    )
    replace_paragraph(
        paragraph_by_prefix(document, "I recommend one more small, permission-gated"),
        (
            f"{recommendation_sentence(recommendation)} This is a decision about "
            "whether Apple justifies the next controlled stage, not permission to "
            "operate a recurring production pipeline."
        ),
    )
    decision_bullets = [
        (
            f"Accessibility: page 1 and page 2 succeeded in "
            f"{summary['page_1_2_success_count']}/{summary['page_1_2_expected_count']} "
            f"scheduled requests, while "
            f"{summary['page_1_2_nonempty_count']}/{summary['page_1_2_expected_count']} "
            f"were non-empty; access-control signals: "
            f"{summary['access_control_signal_count']}."
        ),
        (
            f"Metadata quality: core-field completeness was "
            f"{pct(summary['core_field_completeness_rate'])}; review-ID presence "
            f"was {pct(summary['review_id_presence_rate'])}; reviewer profile "
            "information was not stored."
        ),
        (
            f"Stability: the combined page-1/page-2 windows showed "
            f"{summary['combined_window_backward_timestamp_events']} backward "
            f"newest-timestamp events and "
            f"{summary['unexplained_id_conflict_count']} unexplained ID conflicts."
        ),
        (
            f"Review volume: unique page-1/page-2 IDs across the four runs were "
            f"Spotify {volume['Spotify']}, Duolingo {volume['Duolingo']}, and "
            f"Reddit {volume['Reddit']}."
        ),
        (
            "Maintainability: the same collector and normalized schema were used "
            "for all runs without a browser, but the public RSS route still lacks "
            "a current support or recurring-use guarantee."
        ),
    ]
    old_bullet_prefixes = [
        "Confirm that the company allows",
        "Use Spotify, Duolingo, and Reddit",
        "Record review ID, title, body",
        "Run the same request at more than one time",
        "Stop if access controls appear",
    ]
    for prefix, replacement in zip(old_bullet_prefixes, decision_bullets):
        replace_paragraph(paragraph_by_prefix(document, prefix), replacement)

    remaining_updates = {
        "Does company policy allow temporary storage": (
            "Does company policy allow any recurring use, longer retention, or "
            "model-training use beyond this limited validation?"
        ),
        "Does Apple provide an explicit current policy": (
            "Does Apple provide an explicit current policy, support commitment, "
            "or licensed alternative for the public customer-review RSS route?"
        ),
        "Why did Duolingo and Reddit return older": (
            "Would the same timestamp and overlap behavior hold for other "
            "storefronts, lower-volume apps, and longer collection intervals?"
        ),
        "Is a 10-page public-feed cap acceptable": (
            "Can a rolling page-1/page-2 review-ID window reliably cover the "
            "highest-volume apps at the intended production cadence?"
        ),
        "Can the team use an owned app": (
            "Can the team use an owned app through App Store Connect, which would "
            "provide a documented and authorized alternative to the public route?"
        ),
    }
    for prefix, replacement in remaining_updates.items():
        replace_paragraph(paragraph_by_prefix(document, prefix), replacement)
    insert_paragraph_after(
        paragraph_by_prefix(
            document,
            "Can the team use an owned app through App Store Connect",
        ),
        (
            "Execution limitation: concurrent recovery made the first run-4 "
            "evidence set mixed, so it was archived and excluded. After adding a "
            "file lock, a clean replacement completed "
            f"{last_run['schedule_delay_minutes']:.2f} minutes late and added "
            "requests beyond the nominal 48-request plan."
        ),
        "List Bullet",
    )

    replace_paragraph(
        paragraph_by_prefix(document, "The detailed Evidence Log, screenshots"),
        (
            "The detailed Evidence Log, screenshots, AAS-OBS-06 request files, "
            "run manifest, and final comparison JSON are maintained in the research "
            "folder. This report summarizes the evidence but does not replace the raw log."
        ),
    )
    replace_paragraph(
        paragraph_by_prefix(document, "New evidence groups:"),
        (
            "New evidence groups: AAS-DOC-01 to AAS-DOC-03 and AAS-OBS-01 "
            "to AAS-OBS-06; GPS-DOC-01 to GPS-DOC-03 and GPS-OBS-01 to "
            "GPS-OBS-04. The original Amazon, Best Buy, and Yelp evidence groups "
            "remain unchanged."
        ),
    )
    for section in document.sections:
        for table in section.footer.tables:
            if table.rows and table.rows[0].cells:
                replace_paragraph(
                    table.rows[0].cells[0].paragraphs[0],
                    "Data Source Feasibility Assessment - Apple Validation Update",
                )
    document.save(output)


def replace_readme_section(text: str, heading: str, replacement: str) -> str:
    pattern = re.compile(
        rf"(^## {re.escape(heading)}\n\n).*?(?=^## |\Z)",
        flags=re.MULTILINE | re.DOTALL,
    )
    if not pattern.search(text):
        raise RuntimeError(f"README section not found: {heading}")
    return pattern.sub(rf"\1{replacement.strip()}\n\n", text)


def update_readme(comparison: dict[str, Any]) -> None:
    readme_path = REPO_ROOT / "README.md"
    text = readme_path.read_text(encoding="utf-8")
    summary = comparison["decision_summary"]
    recommendation = summary["recommendation"]
    volume = collect_volume_metrics(comparison)
    last_run = comparison["runs"][-1]
    summary_text = f"""
The controlled Apple RSS validation is complete. Spotify, Duolingo, and Reddit
were collected from the US storefront at T0, +6h, +24h, and +72h across pages
1, 2, 10, and 11. Pages 1 and 2 succeeded in
{summary['page_1_2_success_count']} of {summary['page_1_2_expected_count']}
scheduled requests ({pct(summary['page_1_2_success_rate'])}). Responses were
non-empty in {summary['page_1_2_nonempty_count']} of
{summary['page_1_2_expected_count']} cases
({pct(summary['page_1_2_nonempty_rate'])}), returning
{summary['page_1_2_returned_record_count']} normalized reviews. Core-field
completeness was {pct(summary['core_field_completeness_rate'])}, review-ID
presence was {pct(summary['review_id_presence_rate'])}, and the combined
page-1/page-2 windows recorded
{summary['combined_window_backward_timestamp_events']} backward newest-timestamp
events.

The first run-4 attempt encountered a local concurrent-recovery incident. Its
mixed files are preserved under `validation/incidents/` and excluded from the
recommendation. A locked sequential replacement run completed
{last_run['schedule_delay_minutes']:.2f} minutes after its scheduled time.

The validation decision is **{recommendation}**. This decision concerns the
next controlled design stage only. It does not approve scheduled production
ingestion, model training, or indefinite storage.
"""
    recommendation_text = f"""
**{recommendation}.**

- Accessibility: {summary['page_1_2_success_count']}/{summary['page_1_2_expected_count']}
  page-1/page-2 requests succeeded, but only
  {summary['page_1_2_nonempty_count']}/{summary['page_1_2_expected_count']}
  were non-empty; access-control signals:
  {summary['access_control_signal_count']}.
- Metadata: core-field completeness was
  {pct(summary['core_field_completeness_rate'])}; unexplained ID conflicts:
  {summary['unexplained_id_conflict_count']}.
- Stability: combined-window backward newest-timestamp events:
  {summary['combined_window_backward_timestamp_events']}.
- Volume: unique page-1/page-2 IDs across all runs were Spotify
  {volume['Spotify']}, Duolingo {volume['Duolingo']}, and Reddit
  {volume['Reddit']}.
- Maintainability: all four runs used the same script and normalized schema,
  but the legacy public route still lacks a current support guarantee.

If Apple advances, retain a rolling review-ID window, reread more than one page,
deduplicate by review ID, and monitor access, schema, page counts, empty-page
transitions, and timestamp movement. Keep reviewer profile information excluded
by default.
"""
    text = replace_readme_section(text, "Summary", summary_text)
    text = replace_readme_section(
        text, "Current Recommendation", recommendation_text
    )
    if "| `validation/` |" not in text:
        marker = "| `evidence/raw/` | Saved request summaries and sanitized repeat-collection evidence. |"
        replacement = (
            marker
            + "\n| `validation/` | Reproducible Apple RSS collector, run manifest, "
            "comparison logic, tests, and finalization tools. |"
        )
        if marker not in text:
            raise RuntimeError("README repository-contents table marker not found")
        text = text.replace(marker, replacement)
    readme_path.write_text(text, encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--comparison", type=Path, default=DEFAULT_COMPARISON)
    parser.add_argument("--skip-readme", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    comparison = load_json(args.comparison)
    if comparison.get("status") != "complete":
        raise SystemExit("Report finalization requires four completed validation runs")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    build_docx(args.source, args.output, comparison)
    if not args.skip_readme:
        update_readme(comparison)
    print(
        json.dumps(
            {
                "docx": str(args.output),
                "readme_updated": not args.skip_readme,
                "recommendation": comparison["decision_summary"]["recommendation"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
