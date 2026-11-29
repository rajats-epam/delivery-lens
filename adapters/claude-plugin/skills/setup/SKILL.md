---
name: setup
description: Guided onboarding for a new Delivery Lens project workspace. Use for /delivery-lens:setup, or when the user wants to start tracking a new project from meeting notes. Interviews the delivery manager, optionally seeds the baseline WBS from a SoW or quarterly plan, then creates the workspace.
argument-hint: "[workspace folder]"
---

Invoked with arguments: `$ARGUMENTS`

# setup (`/delivery-lens:setup`)

Creates a workspace (config, folders, starter logs, WBS skeleton, format files). Run it in an empty folder or pass the target folder. Always-on rules: `${CLAUDE_PLUGIN_ROOT}/AGENTS.md`. Never invent answers: if the delivery manager (DM) does not know something, leave it blank or mark it `To confirm`.

## 1. Interview (ask in small groups, not all at once)

1. **Data policy first (required).** Which basis applies: `client` (the client's own AI licence) or `epam-with-nda` (EPAM licence, NDA signed between EPAM and the client, meeting records stored within EPAM for delivery tracking)? If neither can be confirmed, **stop** and tell the DM to confirm before any meeting record is used. For `epam-with-nda` ask for the NDA reference.
2. **Project:** project name, client name, DM name.
3. **Orgs and people:** a short id for the client org (e.g. `ACME`; the internal org defaults to `EPAM`). List the people who own actions on each side, as `org = names`. Owners not listed will get a validator warning.
4. **Calendar:** engagement start date (week 1, ideally a Monday) and total weeks.
5. **Meeting records:** what the DM uploads each day (default: Teams/Loop AI meeting notes as `.md`/`.txt`), the folder name for them, and whether it is `meeting-notes` (default) or `raw-transcript` (reserved, not built in v1). Ask for **one sample note** and list its headings (for example Decisions, Open questions, Meeting notes): these become `extract.noteHeadings` hints.
6. **Client report:** will a client-facing weekly status be sent? If not, `client` tags stay unused.
7. **Claims to avoid (optional):** wording the project must not use without evidence (for example "go-live complete"). Add as `claimsToAvoid` entries (`pattern` regex plus `message`) after scaffolding.
8. **Own formats (optional):** if the DM has their own WBS grid, status report or PPT template, note it. Field mapping is a later phase (`dl map`); for now use the defaults and record the wish in the project notes.

## 2. Seed the baseline WBS (optional)

Ask: "Do you have a SoW, a quarterly plan, or an existing WBS?" Accept pasted text, a `.md`/`.txt` file, or an Excel/CSV file the DM names.

- From it, **propose** a baseline: workstreams, work items (verb first, about 6 to 14 words), plan week (`W<n>` or `W<n>-W<m>` counted from the start date) and owner **only where the source states them**. Unknown owner or date: `—`.
- Show the proposal as a table in the 13-column WBS format (`plan/formats/wbs-template.md`). The DM edits it. **Nothing is written until the DM approves.**
- On approval: write the rows to `plan/wbs-baseline.md` (frozen copy) and to `plan/wbs-working.md` under `## Work items` with every row `Not started`, `x of y` only if stated, `Last updated` = start date. Fill `## Week rollup` titles from the plan phases if the source gives them.

## 3. Scaffold

Run (the script refuses to overwrite an existing config):

```
python ${CLAUDE_PLUGIN_ROOT}/scripts/scaffold_workspace.py --dir <folder> --project "<name>" --client "<client>" --client-org <ID> --start YYYY-MM-DD --weeks <n> --licence-basis <client|epam-with-nda> [--nda-ref <ref>] --people "EPAM=A,B;<ID>=C,D" [--dm "<name>"] [--stream-id <id>] [--stream-path "inbox/<id>/{date}.md"] [--note-headings "H1,H2"]
```

Then, from the workspace: `python ${CLAUDE_PLUGIN_ROOT}/scripts/check_config.py` and fix any error.

## 4. Finish

Tell the DM: where the workspace is, that the dashboard folder must stay on a local, non-synced path, and the next step: save the first meeting record as `<stream path>/YYYY-MM-DD.md` and run `/delivery-lens:ingest YYYY-MM-DD --dry-run`. If the project is already under way, offer `python ${CLAUDE_PLUGIN_ROOT}/scripts/ingest_ledger.py backfill --through YYYY-MM-DD` for records that are already reflected in the WBS.
