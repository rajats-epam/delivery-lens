# Step 2 — actions-raid

Writes (staged copies only): `.ingest-staging/DATE/logs/actions.md`, `logs/raid.md`, `logs/unconfirmed.md`.

## Read

1. `.ingest-staging/DATE/reports/daily/DATE-ingest-summary.md`
2. `python ${CLAUDE_PLUGIN_ROOT}/scripts/active_rows.py actions --staging DATE`, `... raid ...`, `... unconfirmed ...` (active rows only)
3. `python ${CLAUDE_PLUGIN_ROOT}/scripts/active_rows.py next-ids --staging DATE` for new IDs
4. The transcript **only** for items under *Uncertainties* (use their line refs). Never re-read it in full.

## Row formats (columns are mandatory; the validator enforces them)

- `logs/actions.md`: `| ID | Action | Owner | Side | Audience | Raised | Due | Status | Track | WBS | Closed | Source | Notes |`
- `logs/raid.md` sections (Risks, Assumptions, Issues, Dependencies, Decisions): column sets as in the existing headers, including `Side`, `Audience`, `P`/`I` (risks), `Raised` (dependencies), and `Need by`/`Status`/`Audience` (decisions).

## Rules

- **Continuation vs new:** if an ingest action/risk/dependency clearly continues an active row, update that row (Notes: append `**DD Mon:** <fact>`, add the date to `Source`); otherwise add a row with the next free ID. Never reuse or renumber IDs.
- **Status:** actions `Open|In progress|Done|Dropped`. **Done** only with an item from *Evidence stated*; set `Closed` to the meeting date. RAID: `Open|In progress|To confirm|Done|Closed|Dropped`. Decisions: `Decided` (or `Open` with `Need by`).
- **Dates:** `DD Mon YYYY` (e.g. `19 Nov 2026`). Relative words ("this week", "next week") stay as stated in `Due`; never convert them to a guessed date.
- **audience:** copy from the summary (default `internal`). **Do not flip an existing row from `client` to `internal` or vice versa** unless the transcript says so; mention any change to the user.
- **side:** from the owner's org per `delivery-lens.config.json`; the validator errors if Side contradicts a single-org owner.
- **P / I:** a number 1–3 only when the transcript states likelihood/impact; otherwise `—`. Never score risks yourself.
- **WBS column:** a work-item ID only when the summary's WBS signals tie the action to it; otherwise `—`.
- **Unclear items** → one row in `logs/unconfirmed.md` (`UNC-nnn`, `Question to resolve`, status `Open`); do not guess an owner, date or term.
- Keep text terse and client-safe in wording (internal rows may be candid, but never speculate about people).
- Do not touch `logs/views/*` (generated) or archives.
