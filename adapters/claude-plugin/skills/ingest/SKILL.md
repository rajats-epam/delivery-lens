---
name: ingest
description: Daily meeting-record ingest for a Delivery Lens workspace. Use for /delivery-lens:ingest YYYY-MM-DD (optionally --stream NAME, --dry-run, or --catch-up), or when the user asks to process a meeting note from the inbox. Extracts once, updates actions/RAID/unconfirmed and the working WBS through a staged diff review gate, validates, saves, and records the ledger.
argument-hint: "YYYY-MM-DD [--stream NAME] [--dry-run] [--catch-up]"
---

Invoked with arguments: `$ARGUMENTS`

# ingest (`/delivery-lens:ingest YYYY-MM-DD`)

Orchestrator for the daily path. Always-on rules: `${CLAUDE_PLUGIN_ROOT}/AGENTS.md` (check `dataPolicy.licenceBasis` first).

**Streams** (config key `streams` in `delivery-lens.config.json`): each stream has a `pathTemplate` such as `inbox/main/{date}.md`. Without `--stream` the default stream is used. Pass `--stream NAME` on every ingest script step when using another stream.

**Staging key:** `DATE` for the default stream; `DATE__STREAM` for others (folder `.ingest-staging/DATE__STREAM/`).

**Not on the daily path:** `plan/progress-tracks.md`, `reports/weekly/*`, dashboard build.

## Arguments

| Form | Behaviour |
|------|-----------|
| `/delivery-lens:ingest 2026-11-20` | Transcript from the default stream |
| `/delivery-lens:ingest 2026-11-27 --stream evening` | Transcript from another configured stream |
| `/delivery-lens:ingest 2026-11-20 --dry-run` | Stage → show diff → record a dry-run ledger entry → nothing saved |
| `/delivery-lens:ingest --catch-up` | Ingest every pending date **and stream**, oldest → newest, one full cycle per slot |
| `--auto-approve` | Skip the gate. Only when the user says so explicitly in that message. Default is off (D7). |

## Steps

Run commands from the workspace root (the folder with `delivery-lens.config.json`). All file edits go to the **staged copies** under `.ingest-staging/STAGE_KEY/`, never to the live files. Add `--stream …` when not the default stream.

0. **Own-format check.** `python ${CLAUDE_PLUGIN_ROOT}/scripts/dl_map.py status`. If it lists `dm-file-changed` or `never-synced`, the delivery manager keeps their own file: run `python ${CLAUDE_PLUGIN_ROOT}/scripts/dl_map.py import --artefact <a>` (dry run), show the changes, and on approval re-run with `--apply` **before** staging. `no mappings` means the default format is in use: continue.
0b. **Ledger check.** `python ${CLAUDE_PLUGIN_ROOT}/scripts/ingest_ledger.py status DATE [--stream SESSION]`
   - `no-transcript` → stop and tell the user to save the path from `sourceFile` in status JSON.
   - `unchanged` → stop: already ingested with the same hash (re-run only with `--force`).
   - `changed` → corrected transcript: see "Corrected transcript" below.
   - Catch-up: `python ${CLAUDE_PLUGIN_ROOT}/scripts/ingest_ledger.py missing` lists `DATE`, session, state (oldest → newest).
1. **Stage.** `python ${CLAUDE_PLUGIN_ROOT}/scripts/ingest_stage.py init DATE [--stream SESSION]` (add `--force` to reprocess an unchanged hash).
2. **Extract** (the only step that reads the full meeting record). `ingest_stage.py init` printed `extract-mode: inline|subagent` and the source type.
   - `inline` (short record, below `extract.inlineBelowWords`): write the summary yourself in this chat, following `steps/extract.md`.
   - `subagent`: delegate to the `delivery-lens:extractor` subagent with **date + stream**; it returns only the summary path and line count.
   Summary path under staging: `reports/daily/{STEM}-ingest-summary.md` where `STEM` is `DATE` or `DATE-<reportSuffix>` for non-default streams (≤60 lines). Never paste the whole record into the chat.
3. **actions-raid.** Follow `steps/actions-raid.md`: reads the summary + `python ${CLAUDE_PLUGIN_ROOT}/scripts/active_rows.py … --staging STAGE_KEY`.
4. **wbs.** Follow `steps/wbs.md`; staged `reports/daily/{STEM}-wbs-changes.md`; then `python ${CLAUDE_PLUGIN_ROOT}/scripts/wbs_change_owners.py fill DATE [--stream SESSION]`.
5. **Validate.** `python ${CLAUDE_PLUGIN_ROOT}/scripts/validate_ingest.py --staging STAGE_KEY --date DATE`. Fix every `ERROR` in the staged files and re-run.
6. **Review gate.** `python ${CLAUDE_PLUGIN_ROOT}/scripts/ingest_stage.py diff DATE [--stream SESSION]` and show the unified diff in chat, plus a 5-line summary.
   - `--dry-run`: `python ${CLAUDE_PLUGIN_ROOT}/scripts/ingest_stage.py dry-run DATE [--stream SESSION]`.
   - On approval: `python ${CLAUDE_PLUGIN_ROOT}/scripts/ingest_stage.py apply DATE [--stream SESSION]`.
   - On rejection: `python ${CLAUDE_PLUGIN_ROOT}/scripts/ingest_stage.py discard DATE [--stream SESSION]`.
7. **After apply.** The apply step also **exports the changes into the delivery manager's own files** when a mapping exists (it prints `export wbs: ...`); report what changed there and any `WARN` (conflicts, skipped formula cells). Report: files touched, `tokenCheck` result (first five save ingests), where the views are (`logs/views/actions-today.md`, `actions-week.md`), and any unconfirmed items needing the user's answer. To undo a bad run: `git revert` the ingest commit (or restore from the pre-save diff if git is not initialised).

## Token discipline

- Extract: reads the meeting record once (about 3k–6k tokens for meeting notes; 8k–25k for long raw transcripts). Summary ≤60 lines.
- Steps 3–4 read the summary and `python ${CLAUDE_PLUGIN_ROOT}/scripts/active_rows.py actions|raid|wbs|unconfirmed --staging DATE` (compact active rows, targets ≤40 actions, ≤30 WBS). Never open an entire living file to "see what is there". Edit specific rows with targeted replacements.
- The meeting record is re-read only for items listed under **Uncertainties** in the summary (use line refs).
- Do not read archives. The validator and `next-ids` account for archived IDs.

## Corrected transcript (ledger state `changed`)

Re-ingest with the new file. Compare the new summary against rows whose `Source` cites that date: update changed facts, remove rows no longer supported **only if** they cite no other date (otherwise edit just the portion attributable to that date), never duplicate rows. The `save` entry carries the new hash.

## Catch-up

For each pending date, oldest first, run the full cycle (stage → … → apply) before starting the next date, so later dates see earlier results. With `--dry-run`, run all dates without applying and warn that later diffs ignore unsaved earlier dates.

## Outputs (one writer per file)

| File | Written by |
|------|------------|
| `reports/daily/DATE-ingest-summary.md` | extract |
| `logs/actions.md`, `logs/raid.md`, `logs/unconfirmed.md` | actions-raid |
| `plan/wbs-working.md`, `reports/daily/DATE-wbs-changes.md` | wbs |
| `logs/views/*`, `logs/ingest-ledger.jsonl` | scripts only |

Monthly housekeeping (not per ingest): `python ${CLAUDE_PLUGIN_ROOT}/scripts/archive_closed.py --month YYYY-MM` (dry-run) then `--apply`.
