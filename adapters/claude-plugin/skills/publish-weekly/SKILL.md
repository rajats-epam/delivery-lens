---
name: publish-weekly
description: Draft the client weekly status (Markdown, then PPT) for /delivery-lens:publish-weekly. Use when the user asks for the weekly status or client report. Client-safe by construction (audience:client rows plus evidence-backed WBS only). Independent of the dashboard.
---

Invoked with arguments: `$ARGUMENTS`

# publish-weekly (`/delivery-lens:publish-weekly`)

Produces `reports/weekly/YYYY-MM-DD-weekly-status.md` (date = the Friday of the status week; suffix from `report.fileSuffix`) and, after approval, the slide via `fill_weekly_pptx.py`. **No dashboard build required.** Format authority: `plan/formats/weekly-status-template.md` (headings, fit rules, content rules, RAG guidance). Always-on rules: the always-on guardrails (`${CLAUDE_PLUGIN_ROOT}/AGENTS.md`).

`DRY-RUN` (user asks for a dry run): show the draft in chat only. Do not save files, do not run the PPT script, do not touch other files.

## Steps

1. **Pre-flight (warn, never block).** `python ${CLAUDE_PLUGIN_ROOT}/scripts/publish_support.py preflight --target weekly [--as-of YYYY-MM-DD]`. Show the warnings (unprocessed transcripts, missing working days, stale evidence, validator errors, progress-tracks older than the last ingest, no `client` rows). If transcripts are unprocessed, offer `/delivery-lens:ingest` first; continue only if the user says so.
2. **Refresh `plan/progress-tracks.md` (optional; only if the project keeps tracks and the file exists; publish only).** Skip this step if the file does not exist, and in DRY-RUN. Update *As of*, *Evidence through* and the track rollup from the week's `reports/daily/*-ingest-summary.md` and `*-wbs-changes.md` (not transcripts). Facts only; keep status values as defined in that file.
3. **Get the inputs.** `python ${CLAUDE_PLUGIN_ROOT}/scripts/publish_support.py client-pack --as-of YYYY-MM-DD`. This is the **mechanical audience filter**: only `audience: client` actions/RAID/decisions, WBS facts (item, status, x of y, evidence), the Mon–Fri windows and heading date text, last-ingested date and mechanical RAG signals. Draft from this output (plus `progress-tracks.md` for track names/headline wording only). Do **not** read `logs/actions.md` or `logs/raid.md` directly, and do not read transcripts.
4. **Draft** in template form (fixed headings, §15.2 lock):
   - `# Weekly status: <dd Mon> – <dd Mon yyyy>` / `Report date:` / `Data as of: <date>   Last transcript ingested: <date>` (values from the pack; "Data as of" and "Last transcript ingested" must be present).
   - `## RAG` with `Overall:`, `Scope:`, `Schedule:` each `Green|Amber|Red` (or `N/A`).
   - `## Key accomplishments this week (<d>–<d> Mon)` and `## Planned for next week (<d>–<d> Mon)`; `### <Track> – <headline>` groups; planned side ends with `### Miscellaneous` and `### Dependency on <Client> (Go to Green)` (title from `report.dependencySectionTitle`).
   - Reporting window is Monday–Friday of the status week (dates from the pack). Accomplishments: only evidence-backed WBS completions/progress in that window and `client` rows closed in it. Never present planned work as done.
   - Miscellaneous: open `audience: client` actions. Dependency on the client: open `client` dependencies on the client side that would move Amber to Green; each line has `ETA: <date>` or `ETA: not yet agreed; action: <who/what>`.
   - Apply fit rules: ≤3 headings per column (dependencies excluded), ≤3 bullets per heading, ≤~18 words per bullet.
   - Unknown access/dependency/RAG inputs → "To confirm" (not Blocked, not invented). No productivity, cycle-time or cost claims. Apply the project's `claimsToAvoid` list from the config.
   - Propose RAG per the template guidance and add one-line reasons for each under `## RAG reasons (internal, not for the slide)` at the end (ignored by the PPT script; strip before sending the Markdown).
5. **Save and check (unless DRY-RUN).** Save to `reports/weekly/YYYY-MM-DD-weekly-status.md`, then run `python ${CLAUDE_PLUGIN_ROOT}/scripts/publish_support.py check-report reports/weekly/YYYY-MM-DD-weekly-status.md`. Fix every `ERROR` (locked headings, missing meta lines, **LEAK** of internal rows). Review `WARN` lines (fit, claim words, ETA). Show the draft as a diff and list open questions ("To confirm" items).
6. **After the user approves the report** (never before), ask whether to generate the slide. If yes:
   ```
   python ${CLAUDE_PLUGIN_ROOT}/scripts/fill_weekly_pptx.py --report reports/weekly/YYYY-MM-DD-weekly-status.md --out reports/weekly/YYYY-MM-DD-weekly-status.pptx
   python ${CLAUDE_PLUGIN_ROOT}/scripts/publish_support.py check-report reports/weekly/YYYY-MM-DD-weekly-status.md --pptx reports/weekly/YYYY-MM-DD-weekly-status.pptx
   ```
   - **Template:** no `--template` is needed. The script uses the workspace template if the delivery manager has put one at `plan/formats/weekly-template.pptx` (config `paths.pptTemplate`), otherwise the **bundled EPAM-branded default**. It prints `Template: <path> (workspace | bundled default)`: tell the user which one was used. Never ask the user to supply a template just to get a slide.
   - A custom template must keep the same structure as the default (3 RAG tiles, two column headers, two body boxes with at least one heading and one bullet paragraph each); if the script reports it cannot find them, fall back to the default and say so.
   - The title shows the project name from the config (`project.name`).
   Show the fit-estimate lines and remind the user to open the PPTX and check it. The PPT step uses no model tokens.
6b. **Own report format.** If `plan/formats/report.mapping.json` exists, run `python ${CLAUDE_PLUGIN_ROOT}/scripts/dl_map.py report-render reports/weekly/YYYY-MM-DD-weekly-status.md`. It writes the delivery manager's version next to the standard one (their headings and RAG wording, internal RAG reasons removed). Send that one; the standard report is still the one that was checked.
7. **Remind:** send only the deck (or the cleaned report) to the client. **Never send the dashboard.**

## Heading lock

`fill_weekly_pptx.py` reads exactly `## RAG`, `## Key accomplishments this week (<dates>)`, `## Planned for next week (<dates>)`. Do not rename them without updating the script.

## Client-safety summary

- Source is `client-pack` only: `internal` rows cannot reach the draft by construction; `check-report` re-checks the saved Markdown and the PPT text against every `internal` row (IDs and 6-word text matches).
- To get a fact onto the report that is currently `internal`, the user re-tags that row to `client` (actions/RAID/decisions) in the living log. Do not copy it by hand.
- `scripts/test_publish_safety.py` is the red-team test (planted internal rows).
