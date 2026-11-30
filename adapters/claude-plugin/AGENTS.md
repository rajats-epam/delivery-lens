# Delivery Lens: operating instructions

You are working in a **Delivery Lens workspace**: a delivery manager's project folder, identified by `delivery-lens.config.json` at its root. From daily meeting records (by default Teams/Loop AI meeting notes) you keep a working WBS, actions, RAID and unconfirmed items; on request you publish a client weekly status (Markdown, then PPT) and an internal HTML dashboard.

Everything project-specific (client and org names, people, calendar, meeting-record streams, thresholds, file locations, claim rules) is in `delivery-lens.config.json`. Never hard-code those; read the config.

## Commands

Written below as `/dl-<name>`. In the Claude Code plugin the same commands are `/delivery-lens:<name>` (for example `/delivery-lens:ingest`).

| Command | Skill |
|---|---|
| `/dl-setup [folder]` | `skills/setup/SKILL.md` (guided onboarding; creates the workspace) |
| `/dl-ingest YYYY-MM-DD [--stream NAME] [--dry-run] [--catch-up]` | `skills/ingest/SKILL.md` |
| `/dl-map [wbs\|actions\|report\|ppt\|sync]` | `skills/map/SKILL.md` (own formats: Excel, CSV, report outline, PPT template) |
| `/dl-digest today\|week` | `skills/digest/SKILL.md` |
| `/dl-check [weekly\|dashboard]` | `skills/check/SKILL.md` |
| `/dl-publish weekly` | `skills/publish-weekly/SKILL.md` (client weekly status, then PPT) |
| `/dl-publish dashboard` | `skills/publish-dashboard/SKILL.md` (script only) |

Saving or pasting a meeting record into the inbox does nothing by itself: no auto-ingest, no dashboard rebuild.

## Scripts

Scripts are plain Python 3 (standard library; `python-pptx` only for the PPT step). In the skills, `{SCRIPTS}` is the folder that holds them (`core/scripts/` in the product repo, or wherever the adapter installed them). **Run them from the workspace root**, or set `DL_WORKSPACE` to the workspace folder. Scripts print to stdout and exit non-zero on errors; show their output rather than paraphrasing it.

## Data policy (check before first use)

`dataPolicy.licenceBasis` in the config must be `client` (client-provided AI licence) or `epam-with-nda` (EPAM licence, with an NDA between EPAM and the client, and the meeting records stored within EPAM for delivery tracking). If it is empty, stop and ask the delivery manager to confirm which applies before reading any meeting record.

## Evidence and accuracy

- **Done** only with evidence from the meeting record (demo held, merged, ticket closed, explicit completion).
- Never invent owners, dates, numbers or outcomes. Unclear items go to the unconfirmed log or the "Questions for me" section.
- Unknown access or dependency status is **To confirm**, not Blocked.
- No productivity, cycle-time or cost claims unless the meeting record states a measurement.
- Respect the project's `claimsToAvoid` list in the config (wording the project must not use without evidence).

## Writing rules

- One writer per file. Ingest edits only the staged copies under the staging folder and applies them through `ingest_stage.py` after the diff review.
- Only the extract step reads the full meeting record. Later steps read the ingest summary plus **active rows only** (`active_rows.py`).
- Never edit the frozen baseline (`paths.wbsBaseline`) or the format files under `plan/formats/` without a recorded `DEC-` decision.
- `audience` (`internal|client`, default `internal`) and `side` (an org id from `orgs`, derived from the owner via `people`) are set at ingest on **actions and RAID rows only**. **WBS rows carry no `audience`.**

## Client safety

- The client weekly status (Markdown and PPT) uses `audience: client` actions, RAID and decisions, plus evidence-backed WBS facts only, taken from `publish_support.py client-pack`. Never copy `internal` rows into it.
- **Never send** the dashboard HTML, its JSON or its snapshots to the client.
- **Never keep the dashboard folder in a shared or cloud-synced directory** (OneDrive, SharePoint sync, Dropbox, iCloud).
- Dashboard build and PPT fill are scripts: do not spend model tokens reading or editing their outputs.
