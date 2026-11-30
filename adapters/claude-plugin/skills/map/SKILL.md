---
name: map
description: Let the delivery manager keep their own WBS, action log, status report or PPT template. Use for /delivery-lens:map, when the user says they already have their own format (Excel, CSV, a Markdown table, a report outline, a PPT), or when an own-format file needs syncing. Builds a field mapping, then syncs both ways.
argument-hint: "[wbs|actions|report|ppt|sync]"
---

Invoked with arguments: `$ARGUMENTS`

# map (`/delivery-lens:map`)

The standard files (`plan/wbs-working.md`, `logs/actions.md`) stay the working copy that the scripts use. A mapping lets the delivery manager's (DM) own file stay theirs: `import` reads it into the standard files, `export` writes updates back into it **in place**, so their layout, extra columns, formatting and column order survive. Always-on rules: `${CLAUDE_PLUGIN_ROOT}/AGENTS.md`.

Scripts: `python ${CLAUDE_PLUGIN_ROOT}/scripts/dl_map.py ...`, run from the workspace root. The DM's file must be **inside the workspace** (copy it in, for example under `own/`). Excel needs `openpyxl`; PPT needs `python-pptx`.

## What can be mapped

- **WBS** and **action log**: tables in `.xlsx` (one sheet, optional header row), `.csv` (any delimiter) or a Markdown table.
- **Weekly report**: the DM's own headings and RAG wording, rendered from the standard report.
- **Weekly PPT**: the DM's own template with the same structure as the default (3 RAG tiles, two column headers, two text boxes).
- **Not mappable in v1**: RAID log, unconfirmed log, merged cells, formula columns (formula cells are never overwritten), several tables in one sheet. Say so plainly if the DM asks.

## A. Tables (WBS or action log)

1. Ask which file and which artefact (`wbs` or `actions`). Copy the file into the workspace if it is not there. For Excel ask for the sheet and the header row if it is not row 1.
2. `python ${CLAUDE_PLUGIN_ROOT}/scripts/dl_map.py inspect FILE [--sheet S] [--header-row N] [--section TITLE]` to see headers and sample rows.
3. `python ${CLAUDE_PLUGIN_ROOT}/scripts/dl_map.py propose --artefact wbs|actions FILE [...]`. Show the DM a plain table: **their column → our field**, the columns that stay theirs only, and the proposed **status words** (for example `WIP` → In progress). Go through every item in `notes` and every status value listed as having no obvious match: ask, never guess.
   - **Ids:** rows are matched by an ID column. If theirs are like `1.1` the mapping adds the prefix (`WS1.1`); digit-only action refs get zero-padded (`ACT-001`). With no usable id column the proposal sets `generateIds`: ids are generated and **written into a new ID column of their file** on import (a backup `<file>.dl-backup` is kept). Tell the DM this before applying.
   - **Progress:** a `% done` column cannot become `n of m`; leave it unmapped.
   - **Dates:** real Excel dates and common text formats are detected. Confirm the format with the DM if it is `dd/mm` or `mm/dd`.
4. After the DM confirms (apply their corrections by editing `plan/formats/<artefact>.mapping.json`), write it: rerun `propose ... --write`, or edit the JSON, then `python ${CLAUDE_PLUGIN_ROOT}/scripts/dl_map.py validate`. Fix every ERROR.
5. **First sync.** `python ${CLAUDE_PLUGIN_ROOT}/scripts/dl_map.py import --artefact <a>` (dry run). Show the change list: new rows, changed fields, warnings. On approval run it again with `--apply`. For a WBS the DM wants frozen as the baseline add `--as-baseline`. On the first import the DM's file wins where the two differ, so read the dry run with them.
6. Check: `python ${CLAUDE_PLUGIN_ROOT}/scripts/validate_ingest.py --no-views` must report no errors.

## B. Weekly report headings

Ask for their section names and RAG wording. Write `plan/formats/report.mapping.json`:

```
{"headings": {"RAG": "Status", "Key accomplishments": "Done this week", "Planned for next week": "Coming up",
              "Miscellaneous": "Other", "Dependency": "Needs from {client}"},
 "ragLabels": {"Green": "On track", "Amber": "At risk", "Red": "Off track"}, "outputSuffix": "custom"}
```

`/delivery-lens:publish-weekly` then renders the DM's version with `python ${CLAUDE_PLUGIN_ROOT}/scripts/dl_map.py report-render REPORT.md` (the internal "RAG reasons" section is dropped). The standard report is still the one that is checked.

## C. Weekly PPT template

Copy their `.pptx` to `plan/formats/weekly-template.pptx`. Run `python ${CLAUDE_PLUGIN_ROOT}/scripts/dl_map.py ppt-propose plan/formats/weekly-template.pptx --write`. If it cannot detect the layout, run `ppt-inspect`, show the shapes (id, position, text) and write `plan/formats/weekly-template.mapping.json` with the shape ids (tiles: value, pill, oval for overall, scope, schedule; headers left/right; bodies left/right). Test with `python ${CLAUDE_PLUGIN_ROOT}/scripts/fill_weekly_pptx.py --report <a report> --out <tmp>.pptx` and tell the DM to open it. Never ask for a template just to produce a slide: without one the bundled EPAM default is used.

## D. Staying in sync (tell the DM how it works)

- After every `/delivery-lens:ingest` apply, the changes are **exported into their file automatically** (only mapped columns; a backup is kept).
- If they edit their file, `ingest` warns before staging. Run `dl_map.py status`, then `import` (dry run, then `--apply`).
- A field is only overwritten by the side that changed it since the last sync. If both changed the same field it is a **conflict**: nothing is overwritten and the warning names the row and field. The DM edits one side to match.
- `python ${CLAUDE_PLUGIN_ROOT}/scripts/dl_map.py status` shows `in-sync`, `dm-file-changed` or `never-synced` per artefact.
