# DOCX template execution contract

## Reference

- Source: `report/Data_Source_Feasibility_Assessment_App_Review_Update_Source.docx`
- SHA-256: `00b4ebe2eb24fe1157950a069b6add2de2ec07876a20643a9a11e92bdad80aa9`
- Baseline: 4 rendered pages, 1 section, portrait US Letter.
- Template render: `/tmp/apple-validation-template-render`
- Style evidence: `/tmp/apple-validation-template-style.json`

## Page and typography system

- Page: 8.5 x 11 in; margins L/R 0.90 in, T 0.78 in, B 0.72 in.
- Body: Calibri 10.5 pt, 6 pt after paragraphs.
- Heading 1: 16 pt, bold, `#2E74B5`, 12 pt before.
- Heading 2: 13 pt, bold, `#2E74B5`, 8 pt before.
- Footer: existing gray report label at left and PAGE field at right; preserve.
- Lists use the source `List Bullet` numbering definition and hanging indent.

## Tables and recurring components

- Research-method table: 4 columns, source widths approximately
  1.10 / 2.35 / 2.10 / 1.15 in.
- Score table: 7 columns, source widths approximately
  1.30 / 0.95 / 0.75 / 0.75 / 0.80 / 0.95 / 0.80 in.
- Preserve the existing blue-gray header fill, light borders, cell padding,
  vertically centered short values, and wrapped narrative cells.
- Preserve package parts for styles, numbering, theme, footer, footnotes,
  endnotes, settings, font table, and `customXml`.

## Editable slots

- Subtitle and Apple-specific method paragraph.
- Apple findings: add AAS-OBS-06 result and replace the repeat-result and
  practical-implications conclusions.
- Apple row in the evidence-linked score table.
- Section 7 recommendation heading, lead paragraph, and five decision bullets.
- Apple-specific remaining questions and Appendix evidence list.
- Google Play and the original Amazon/Best Buy/Yelp findings remain unchanged.

## Fidelity gates

- Build from a copy of the reference; never overwrite the reference.
- Section count, page size, margins, footer, styles, numbering, and untouched
  paragraphs/tables must remain source-derived.
- Render every final page and compare against the reference; only intended
  Apple-validation slots may change.
- No clipping, broken bullets, table overflow, missing page numbers, reviewer
  profile information, internal tool tokens, or placeholder text.
