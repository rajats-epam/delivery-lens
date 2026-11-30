# Delivery Lens: delivery manager guide

For a delivery manager who keeps a project running from daily meeting notes. Install first: `docs/INSTALL.md`.

## What you get

From the meeting notes you save each day, Delivery Lens keeps four things current:

| Output | What it is | Who sees it |
|---|---|---|
| Working WBS | Work items with status, owner, plan and evidence | You |
| Actions and RAID | Open actions, risks, issues, dependencies, decisions | You (rows tagged `client` can go in the weekly report) |
| Weekly client status | A Markdown report, then a one-slide PPT | The client |
| Internal dashboard | One HTML page with attention flags | You only. Never send it |

Nothing runs by itself. Saving a note into the inbox does nothing until you run a command.

## Commands

Claude Code: `/delivery-lens:<name>`. Cursor and Copilot: `/dl-<name>` (weekly and dashboard publish are `/dl-publish-weekly` and `/dl-publish-dashboard`).

| Command | When | What it does |
|---|---|---|
| `setup` | Once per project | Interview, optional SoW or plan seeding, creates the workspace |
| `ingest YYYY-MM-DD` | Each working day | Reads that day's notes, proposes WBS, action and RAID changes, shows a diff, applies after you approve |
| `ingest --catch-up` | After missed days | Processes every unprocessed day in order |
| `digest today` or `digest week` | Whenever | Short summary from the already-extracted rows |
| `check` | Before publishing | Validates the logs, flags stale or missing data |
| `map` | If you keep your own Excel, CSV or report format | Syncs your file with the working copy both ways |
| `publish-weekly` | Friday | Client report, then the slide after you approve the report |
| `publish-dashboard` | Whenever | Builds the internal dashboard. No model tokens |

## First day (about 30 minutes)

1. Confirm the licence basis (below). `setup` stops if you cannot.
2. Run `setup`. Have ready: client and org names, who is on the team and which side they are on, your working calendar, and your meeting streams (for example daily stand-up, weekly client call).
3. If you have a SoW or quarter plan (docx, xlsx, csv, md, txt), give it to `setup`. It proposes a WBS; you approve or edit before anything is written. PDFs are not read; export the text first.
4. If you already keep a WBS or action log in Excel or CSV, say so. `setup` hands over to `map`. Read the first import's dry run: on the first import your file wins.
5. Save one day's Teams or Loop AI meeting notes (`.md` or `.txt`) into `inbox/<stream>/`, then run `ingest` for that date.

## Daily routine

1. Save the notes into the inbox, named with the date.
2. `ingest YYYY-MM-DD`. Read the ingest summary (about 60 lines, each item with a line reference to the note).
3. Read the diff. Anything the model was unsure of is in the unconfirmed log or "Questions for me". Answer or leave them.
4. Approve. The change is applied, the ledger records it, and your own Excel or CSV files are updated if mapped.

Missed days are fine: `ingest --catch-up`.

## Friday routine

1. `check weekly`. Fix errors; read the warnings.
2. `publish-weekly`. The pre-flight warns about unprocessed days.
3. Read the Markdown report. "To confirm" lines are things the notes did not settle; do not turn them into facts.
4. Approve, then generate the slide. Open the PPTX and look at it before sending.
5. Send the deck (or the cleaned report). Not the dashboard.

## How it stays honest

- **Done needs evidence** from the notes (demo held, merged, ticket closed, explicit completion). Otherwise the item stays in progress.
- **Nothing invented.** Missing owners become Unowned; unclear items go to the unconfirmed log.
- **Unknown access or dependency is "To confirm"**, not Blocked.
- **No productivity, cost or cycle-time claims** unless the notes state a measurement, and the wording in your config's `claimsToAvoid` is blocked.
- **Client safety.** Every action and RAID row is `internal` or `client`. The client report is built only from `client` rows plus evidence-backed WBS facts, and a check compares the saved report and slide against every internal row. To put an internal fact in the report, re-tag that row yourself.

## Your own formats

- **WBS and actions:** `map wbs`, `map actions`, then `map sync`. Excel, CSV (any delimiter) or a Markdown table. Not supported: merged cells, formula columns, several tables per sheet, `% done` (cannot become "x of y"). Formula cells are never overwritten. A `.dl-backup` is saved before every write. If you and the notes both changed a field it is flagged as a conflict and neither side is overwritten.
- **Report:** `map report` for your own headings and RAG wording.
- **Slide:** `map ppt` for your own template. It must keep the default's structure (3 RAG tiles, two column headers, two body boxes). With none, the EPAM-branded default is used.

## Licence and data rules

Use Delivery Lens on meeting notes only when one of these holds:

- the AI tool runs on a **client-provided licence**, or
- it runs on an **EPAM licence, an NDA is in place between EPAM and the client, and the notes are stored within EPAM** for delivery tracking.

This is the author's working rule, not an EPAM policy. See `docs/SECURITY-CHECK.md` before using real client notes.

Also: keep the workspace outside OneDrive, SharePoint sync, Dropbox and iCloud (the dashboard build refuses synced folders). Never put workspace files in this repo.

## Limits

English only. Notes over about 4,000 words (raw transcripts 12,000) get a warning, not a block. Each workspace is one project. No steering-committee report in this version. PDF is not read.

## When something looks wrong

- Run `check`; it names the file and row.
- Re-running `ingest` for a date already applied does nothing (the ledger knows).
- A bad apply: the staged copies and `.dl-backup` files are still there; ask the agent to compare, do not edit the logs by hand while an ingest is staged.
- Tell the author what you ran and what you saw (`docs/PILOT.md` has the template).
