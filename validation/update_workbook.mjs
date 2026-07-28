#!/usr/bin/env node

import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { FileBlob, SpreadsheetFile } from "@oai/artifact-tool";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const defaultWorkbook = path.join(
  repoRoot,
  "scorecard",
  "Evidence log and Scorecard.xlsx",
);
const defaultComparison = path.join(
  repoRoot,
  "evidence",
  "raw",
  "AAS-OBS-06-Apple-Validation-Comparison.json",
);

function parseArgs(argv) {
  const result = {
    workbook: defaultWorkbook,
    comparison: defaultComparison,
    output: defaultWorkbook,
    qaDir: path.join(repoRoot, "validation", "qa", "workbook"),
  };
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (token === "--workbook") result.workbook = path.resolve(argv[++index]);
    else if (token === "--comparison") result.comparison = path.resolve(argv[++index]);
    else if (token === "--output") result.output = path.resolve(argv[++index]);
    else if (token === "--qa-dir") result.qaDir = path.resolve(argv[++index]);
    else throw new Error(`Unknown argument: ${token}`);
  }
  return result;
}

function asPercent(value) {
  if (value === null || value === undefined) return "n/a";
  return `${(value * 100).toFixed(1)}%`;
}

function formatNumber(value, digits = 0) {
  if (value === null || value === undefined) return "n/a";
  return Number(value).toFixed(digits);
}

function evidenceObservation(summary) {
  return [
    `${summary.terminal_run_count ?? summary.completed_run_count} scheduled runs reached a terminal state (${summary.completed_run_count} completed; ${summary.stopped_run_count ?? 0} stopped).`,
    `Pages 1 and 2 were accessible in ${summary.page_1_2_success_count} of ${summary.page_1_2_expected_count} requests (${asPercent(summary.page_1_2_success_rate)}).`,
    `${summary.page_1_2_nonempty_count} of ${summary.page_1_2_expected_count} page-1/page-2 responses were non-empty (${asPercent(summary.page_1_2_nonempty_rate)}), returning ${summary.page_1_2_returned_record_count} normalized records.`,
    `Core-field completeness was ${asPercent(summary.core_field_completeness_rate)} and review-ID presence was ${asPercent(summary.review_id_presence_rate)}.`,
    `The combined page-1/page-2 windows produced ${summary.combined_window_backward_timestamp_events} backward newest-timestamp events, ${summary.unexplained_id_conflict_count} unexplained ID conflicts, ${summary.access_control_signal_count} access-control signals, and ${summary.breaking_schema_event_count} breaking-schema events.`,
    "The first run-4 attempt had a concurrent-recovery incident; its mixed files are archived and excluded. The final run-4 evidence comes from a locked sequential replacement.",
  ].join(" ");
}

function evidenceInterpretation(recommendation) {
  if (recommendation === "Move forward as primary source") {
    return "Apple met the controlled validation thresholds and can move forward as the primary source for the next design stage, while remaining separate from production approval.";
  }
  if (recommendation === "Put on hold") {
    return "Apple did not meet the minimum controlled-validation thresholds and should be put on hold pending a safer or more maintainable access route.";
  }
  return "Apple remains usable only as a limited prototype source. A rolling review-ID window, repeated page reads, deduplication, and stability monitoring remain required.";
}

function ratingForDimension(dimension, summary, recommendation) {
  if (dimension === "Accessibility & Compliance") {
    return summary.access_control_signal_count > 0 ? "2/5" : "3/5";
  }
  if (dimension === "Collection Feasibility") {
    return recommendation === "Move forward as primary source"
      ? "4/5"
      : recommendation === "Remain a limited prototype source"
        ? "3/5"
        : "2/5";
  }
  if (dimension === "Metadata Richness") {
    return summary.core_field_completeness_rate >= 0.99
      ? "4/5"
      : summary.core_field_completeness_rate >= 0.95
        ? "3/5"
        : "2/5";
  }
  if (dimension === "Update & Incremental Collection") {
    return recommendation === "Move forward as primary source"
      ? "4/5"
      : recommendation === "Remain a limited prototype source"
        ? "3/5"
        : "2/5";
  }
  if (dimension === "Maintainability") {
    return recommendation === "Move forward as primary source"
      ? "3/5"
      : recommendation === "Remain a limited prototype source"
        ? "2/5"
        : "1/5";
  }
  return "5/5";
}

function reasonForDimension(dimension, summary, recommendation) {
  const success = `${summary.page_1_2_success_count}/${summary.page_1_2_expected_count}`;
  const completeness = asPercent(summary.core_field_completeness_rate);
  const backward = summary.combined_window_backward_timestamp_events;
  if (dimension === "Accessibility & Compliance") {
    return `The controlled runs recorded ${summary.access_control_signal_count} access-control signals and ${summary.breaking_schema_event_count} breaking-schema events. Temporary validation approval does not establish long-term storage or production permission.`;
  }
  if (dimension === "Collection Feasibility") {
    return `Pages 1 and 2 returned usable structured responses in ${success} scheduled requests. Page 10 and page 11 were retained as boundary probes rather than incremental windows.`;
  }
  if (dimension === "Metadata Richness") {
    return `Review ID, timestamp, rating, title, body, and app version were ${completeness} complete across saved page-1/page-2 records. Reviewer profile fields were excluded.`;
  }
  if (dimension === "Update & Incremental Collection") {
    return `Review IDs supported overlap/new/missing calculations, but the combined 100-review windows recorded ${backward} backward newest-timestamp events and ${summary.unexplained_id_conflict_count} unexplained ID conflicts.`;
  }
  if (dimension === "Maintainability") {
    return `The same collector reached a terminal state for ${summary.terminal_run_count ?? summary.completed_run_count} scheduled runs without browser interaction (${summary.stopped_run_count ?? 0} stopped). The public route remains legacy and lacks a support guarantee.`;
  }
  return "The sampled records retain app-use feedback, ratings, timestamps, versions, titles, and bodies suitable for bug, usability, feature-request, and satisfaction analysis.";
}

function decisionEffectForDimension(dimension, recommendation) {
  const base = evidenceInterpretation(recommendation);
  if (dimension === "Accessibility & Compliance") {
    return "This validation does not approve long-term storage, model training, or scheduled production ingestion.";
  }
  if (dimension === "Customer Insight Value") {
    return "Insight value remains high; source stability and permission remain the deciding constraints.";
  }
  return base;
}

function styleHeader(range) {
  range.format = {
    fill: "#4472C4",
    font: { bold: true, color: "#FFFFFF" },
    wrapText: true,
    verticalAlignment: "center",
    borders: { preset: "all", style: "thin", color: "#D9E1F2" },
  };
}

function styleBody(range) {
  range.format = {
    font: { color: "#000000" },
    wrapText: true,
    verticalAlignment: "center",
    borders: { preset: "all", style: "thin", color: "#D9E1F2" },
  };
}

function findRowIndex(matrix, columnIndex, expectedValue) {
  return matrix.findIndex((row) => row[columnIndex] === expectedValue);
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const comparison = JSON.parse(await fs.readFile(args.comparison, "utf8"));
  if (comparison.status !== "complete") {
    throw new Error("Workbook finalization requires four completed validation runs");
  }
  const summary = comparison.decision_summary;
  const recommendation = summary.recommendation;

  const workbook = await SpreadsheetFile.importXlsx(
    await FileBlob.load(args.workbook),
  );

  const evidenceSheet = workbook.worksheets.getItem("Evidence Log");
  const evidenceUsed = evidenceSheet.getUsedRange();
  const evidenceValues = evidenceUsed.values;
  const existingEvidenceRow = findRowIndex(evidenceValues, 0, "AAS-OBS-06");
  const firstRun = comparison.runs[0];
  const lastRun = comparison.runs[comparison.runs.length - 1];
  const evidenceRow = [
    "AAS-OBS-06",
    "Apple App Store",
    "Controlled validation",
    "Does the public Apple RSS route remain stable across four scheduled collection times?",
    "Spotify, Duolingo, and Reddit; US storefront; pages 1, 2, 10, and 11",
    `${firstRun.actual_started_at_utc} to ${lastRun.actual_completed_at_utc}`,
    "Ran the same sequential public RSS requests at T0, +6h, +24h, and +72h. Preserved source URL, page, collection timestamp, review ID/timestamp, rating, title, body, and app version; excluded reviewer profile fields. Compared accessibility, schema, page counts, empty-page transitions, overlap/new/missing IDs, timestamp movement, and ID conflicts.",
    evidenceObservation(summary),
    "evidence/raw/AAS-OBS-06-Apple-Validation-Comparison.json; evidence/raw/AAS-OBS-06-*-run_*.json",
    evidenceInterpretation(recommendation),
    "The validation is limited to the US storefront, the three sampled apps, and the observed collection times.",
    "The public RSS route has no current long-term support guarantee. Results do not authorize production ingestion, model training, or long-term storage.",
    "High",
  ];
  if (existingEvidenceRow >= 0) {
    evidenceSheet
      .getRangeByIndexes(existingEvidenceRow, 0, 1, evidenceRow.length)
      .values = [evidenceRow];
  } else {
    const evidenceTable = evidenceSheet.tables.items[0];
    evidenceTable.rows.add(null, [evidenceRow]);
  }

  const scorecard = workbook.worksheets.getItem("Scorecard");
  const scoreValues = scorecard.getUsedRange().values;
  for (let rowIndex = 1; rowIndex < scoreValues.length; rowIndex += 1) {
    if (scoreValues[rowIndex][0] !== "Apple App Store") continue;
    const dimension = scoreValues[rowIndex][1];
    scorecard.getRangeByIndexes(rowIndex, 2, 1, 5).values = [[
      ratingForDimension(dimension, summary, recommendation),
      "AAS-OBS-04; AAS-OBS-05; AAS-OBS-06",
      reasonForDimension(dimension, summary, recommendation),
      "High",
      decisionEffectForDimension(dimension, recommendation),
    ]];
  }

  const validationSheet = workbook.worksheets.getOrAdd("Apple Validation");
  validationSheet.deleteAllDrawings();
  const existingRange = validationSheet.getUsedRange();
  if (existingRange) existingRange.clear({ applyTo: "all" });
  for (const table of validationSheet.tables.items) table.delete();
  validationSheet.showGridLines = false;

  validationSheet.getRange("A1:L1").merge();
  validationSheet.getRange("A1").values = [[
    "Apple RSS Limited Stability Validation — AAS-OBS-06",
  ]];
  validationSheet.getRange("A1:L1").format = {
    fill: "#2E74B5",
    font: { bold: true, color: "#FFFFFF" },
    horizontalAlignment: "left",
    verticalAlignment: "center",
  };
  validationSheet.getRange("A1:L1").format.rowHeight = 28;

  validationSheet.getRange("A3:B14").values = [
    ["Decision metric", "Result"],
    ["Recommendation", recommendation],
    ["Terminal runs", `${summary.terminal_run_count ?? summary.completed_run_count}/${summary.expected_run_count}`],
    ["Stopped runs", `${summary.stopped_run_count ?? 0}`],
    ["Page 1/2 accessibility", `${summary.page_1_2_success_count}/${summary.page_1_2_expected_count} (${asPercent(summary.page_1_2_success_rate)})`],
    ["Page 1/2 non-empty", `${summary.page_1_2_nonempty_count}/${summary.page_1_2_expected_count} (${asPercent(summary.page_1_2_nonempty_rate)})`],
    ["Page 1/2 returned records", summary.page_1_2_returned_record_count],
    ["Core-field completeness", asPercent(summary.core_field_completeness_rate)],
    ["Review-ID presence", asPercent(summary.review_id_presence_rate)],
    ["Backward timestamp events", summary.combined_window_backward_timestamp_events],
    ["Access-control / schema events", `${summary.access_control_signal_count} / ${summary.breaking_schema_event_count}`],
    ["Run-4 incident", "Mixed first attempt archived and excluded; locked sequential replacement used"],
  ];
  styleHeader(validationSheet.getRange("A3:B3"));
  styleBody(validationSheet.getRange("A4:B14"));
  validationSheet.getRange("B4").format = {
    fill:
      recommendation === "Move forward as primary source"
        ? "#E2F0D9"
        : recommendation === "Put on hold"
          ? "#FCE4D6"
          : "#FFF2CC",
    font: { bold: true, color: "#1F1F1F" },
    wrapText: true,
    borders: { preset: "all", style: "thin", color: "#D9E1F2" },
  };

  const runHeaders = [
    "Run",
    "Scheduled UTC",
    "Actual UTC",
    "Delay min",
    "App",
    "Page",
    "HTTP",
    "Accessible",
    "Entries",
    "Empty",
    "Newest UTC",
    "Oldest UTC",
  ];
  const runRows = [];
  for (const run of comparison.runs) {
    for (const [app, appData] of Object.entries(run.apps)) {
      for (const page of ["1", "2", "10", "11"]) {
        const pageData = appData.pages[page];
        runRows.push([
          run.run_id,
          run.scheduled_at_utc,
          run.actual_started_at_utc,
          run.schedule_delay_minutes,
          app,
          Number(page),
          pageData?.http_status ?? null,
          pageData?.accessible ?? false,
          pageData?.entry_count ?? null,
          pageData?.is_empty ?? true,
          pageData?.newest_timestamp_utc ?? "",
          pageData?.oldest_timestamp_utc ?? "",
        ]);
      }
    }
  }
  const runStart = 16;
  validationSheet
    .getRangeByIndexes(runStart - 1, 0, 1, runHeaders.length)
    .values = [runHeaders];
  validationSheet
    .getRangeByIndexes(runStart, 0, runRows.length, runHeaders.length)
    .values = runRows;
  styleHeader(
    validationSheet.getRangeByIndexes(runStart - 1, 0, 1, runHeaders.length),
  );
  styleBody(
    validationSheet.getRangeByIndexes(runStart, 0, runRows.length, runHeaders.length),
  );

  const comparisonHeaders = [
    "Prior→Current",
    "Elapsed h",
    "App",
    "Scope",
    "Overlap",
    "New",
    "Missing",
    "Jaccard",
    "Timestamp movement",
    "Entry Δ",
    "Empty transition",
    "ID conflicts",
  ];
  const comparisonRows = [];
  for (const item of comparison.consecutive_run_comparisons) {
    for (const [app, appData] of Object.entries(item.apps)) {
      const window = appData.page_1_2_window;
      comparisonRows.push([
        `${item.prior_run_id}→${item.current_run_id}`,
        item.elapsed_hours,
        app,
        "Pages 1+2 window",
        window.overlap_count,
        window.new_count,
        window.missing_count,
        window.jaccard_overlap,
        window.newest_timestamp_movement,
        "",
        "",
        window.unexplained_id_conflicts,
      ]);
      for (const page of ["1", "2", "10", "11"]) {
        const pageData = appData.pages[page];
        comparisonRows.push([
          `${item.prior_run_id}→${item.current_run_id}`,
          item.elapsed_hours,
          app,
          `Page ${page}`,
          pageData.overlap_count ?? "",
          pageData.new_count ?? "",
          pageData.missing_count ?? "",
          pageData.jaccard_overlap ?? "",
          pageData.newest_timestamp_movement ?? "not_comparable",
          pageData.entry_count_change ?? "",
          pageData.empty_page_transition ?? "",
          pageData.unexplained_id_conflicts ?? "",
        ]);
      }
    }
  }
  const comparisonStart = runStart + runRows.length + 3;
  validationSheet
    .getRangeByIndexes(comparisonStart - 1, 0, 1, comparisonHeaders.length)
    .values = [comparisonHeaders];
  validationSheet
    .getRangeByIndexes(
      comparisonStart,
      0,
      comparisonRows.length,
      comparisonHeaders.length,
    )
    .values = comparisonRows;
  styleHeader(
    validationSheet.getRangeByIndexes(
      comparisonStart - 1,
      0,
      1,
      comparisonHeaders.length,
    ),
  );
  styleBody(
    validationSheet.getRangeByIndexes(
      comparisonStart,
      0,
      comparisonRows.length,
      comparisonHeaders.length,
    ),
  );

  validationSheet.freezePanes.freezeRows(3);
  const widths = [18, 24, 24, 12, 15, 11, 11, 12, 22, 14, 24, 24];
  widths.forEach((width, index) => {
    validationSheet
      .getRangeByIndexes(0, index, comparisonStart + comparisonRows.length, 1)
      .format.columnWidth = width;
  });
  const runFirstDataRow = runStart + 1;
  const runLastDataRow = runStart + runRows.length;
  validationSheet
    .getRange(`B${runFirstDataRow}:C${runLastDataRow}`)
    .format.numberFormat = "yyyy-mm-dd hh:mm:ss";
  validationSheet
    .getRange(`D${runFirstDataRow}:D${runLastDataRow}`)
    .format.numberFormat = "0.00";
  validationSheet
    .getRange(`K${runFirstDataRow}:L${runLastDataRow}`)
    .format.numberFormat = "yyyy-mm-dd hh:mm:ss";
  const comparisonFirstDataRow = comparisonStart + 1;
  const comparisonLastDataRow = comparisonStart + comparisonRows.length;
  validationSheet
    .getRange(`B${comparisonFirstDataRow}:B${comparisonLastDataRow}`)
    .format.numberFormat = "0.00";
  validationSheet
    .getRange(`H${comparisonFirstDataRow}:H${comparisonLastDataRow}`)
    .format.numberFormat = "0.0%";
  validationSheet.getUsedRange().format.autofitRows();

  await fs.mkdir(path.dirname(args.output), { recursive: true });
  const temporaryOutput = `${args.output}.tmp.xlsx`;
  const output = await SpreadsheetFile.exportXlsx(workbook);
  await output.save(temporaryOutput);
  await fs.rename(temporaryOutput, args.output);
  await fs.rm(`${temporaryOutput}.inspect.ndjson`, { force: true });

  await fs.mkdir(args.qaDir, { recursive: true });
  for (const sheetName of ["Evidence Log", "Scorecard", "Apple Validation"]) {
    const preview = await workbook.render({
      sheetName,
      autoCrop: "all",
      scale: 1,
      format: "png",
    });
    const filename = `${sheetName.replaceAll(" ", "_")}.png`;
    await fs.writeFile(
      path.join(args.qaDir, filename),
      new Uint8Array(await preview.arrayBuffer()),
    );
  }
  const errorScan = await workbook.inspect({
    kind: "match",
    searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A",
    options: { useRegex: true, maxResults: 300 },
    summary: "final formula error scan",
  });
  const validationPreview = await workbook.inspect({
    kind: "region",
    sheetId: "Apple Validation",
    range: "A1:L24",
    maxChars: 8000,
  });
  console.log(JSON.stringify({
    output: args.output,
    recommendation,
    qaDir: args.qaDir,
    errorScan: errorScan.ndjson,
    validationPreview: validationPreview.ndjson,
  }, null, 2));
}

await main();
