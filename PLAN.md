# Delivery Lens: generic plan

**Status:** Draft v0.1 for review
**Author:** Delivery Manager (EPAM) + Claude Code
**Date:** 29 November 2026
**Source project:** `maestro-pm-latest` (VitalEdge, plan v6.4), referred to below as the **VE project**
**Working name:** Delivery Lens (rename freely)

---

## Implementation status

**Phase 6 prepared (30 Nov 2026); the pilot itself has not started.** Written: `docs/DM-GUIDE.md` (daily and Friday routine, safety rules, own formats, limits), `docs/SECURITY-CHECK.md` (the D-8 questions for EPAM security, answers blank, status "not confirmed"), `docs/PILOT.md` (2 to 3 DMs, two weeks each, what to measure, exit criteria for Phase 7, feedback form). New `tests/test_docs.py` keeps the guide in step with the skills and checks the "no network calls in scripts" claim. **Needs you:** get written answers to the security questions, pick the pilot DMs, and open the default slide in PowerPoint.

**Phase 5 done (30 Nov 2026), not yet run live in Cursor or Copilot.** Built from the vendors' current docs (researched 30 Nov; several pages were thin, see the open list). 76 tests pass across 8 suites.

- **Design:** commands are Agent Skills named `dl-<command>` (both tools read `SKILL.md` folders: Cursor `.cursor/skills`, Copilot `.github/skills`). Prompt files and a separate commands folder are not used (Copilot is phasing prompt files out; Cursor's command docs are thin). Always-on rules go in `AGENTS.md`, which both read natively, merged between markers so a user's own `AGENTS.md` is never overwritten. Scripts and templates are copied into the workspace under `.delivery-lens/` because neither tool has a plugin-root variable.
- **Generated, not committed:** `build/install_adapter.py --tool cursor|copilot --dir WORKSPACE` generates the bundle from `core/` straight into the workspace (never stale, no duplicate trees in the repo). `build/build_adapters.py --tool ... --out DIR` writes one elsewhere. Only the Claude plugin stays committed (its marketplace install needs it). `--dry-run` and idempotent re-install; unrelated files are never touched.
- **Per tool:** `argument-hint` kept for Copilot, dropped for Cursor (undocumented there); extractor subagent as `.cursor/agents/dl-extractor.md` (`model: inherit`) and `.github/agents/dl-extractor.agent.md` (no `tools`/`model`, since tool names differ per harness); `/dl-publish weekly` becomes `/dl-publish-weekly`. Scaffold writes `CLAUDE.md` only for Claude installs (`.delivery-lens/tool.json`).
- **Bug found by the new tests and fixed:** the dashboard skill's frontmatter name was `dashboard-publish`, so the Claude command would not have been `/delivery-lens:publish-dashboard` as documented. A test now requires every skill name to equal its folder name.
- **Install guide:** `docs/INSTALL.md`.
- **Unverified (from the research):** how Cursor passes command arguments (we say "whatever the user typed"); which working directory each tool's shell uses (skills say "run from the workspace root"); Cursor's third-party-config toggle and subagent nesting limits; Copilot subagent behaviour outside the deprecated Local harness (so the extractor is optional and short records extract inline); neither tool's terminal-approval settings were tested. Cursor and VS Code agent-plugin formats (and whether VS Code loads the Claude plugin directly) are a possible later packaging step.


**Phase 4 done (30 Nov 2026), pending a live test with a real own-format file.** New: skill `map` (`/delivery-lens:map`), `dl_map.py`, `dl_formats.py`, `dl_pptmap.py`, `seed_baseline.py`; `setup`, `ingest` and `publish-weekly` updated. 69 tests pass across 7 suites (`./run_tests.sh`).

- **Design:** the standard Markdown files stay the working copy. A mapping file per artefact (`plan/formats/<artefact>.mapping.json`) syncs the DM's own file with them both ways: `import` (DM file to standard) and `export` (standard to DM file, in place, so layout, extra columns, title rows, formatting and column order survive). Rows are matched by an id column (prefix and zero-pad handled, or ids generated and written back into the DM's file).
- **Formats:** WBS and action log as Excel (`openpyxl`), CSV (any delimiter) or a Markdown table. Dates (real Excel dates or text formats) and status words are translated both ways.
- **Safety:** each field has a baseline from the last sync. A side's change is applied only if that side changed it and the other did not; if both changed it, it is a conflict (flagged, nothing overwritten). Empty DM cells never blank a value. Excel formula cells are never overwritten. A `<file>.dl-backup` is kept before any write. First import is the exception: the DM's file wins, so the dry run must be read first. Imported rows get `Last updated` = import date, and imported Done rows get an honest evidence note ("Marked Done in the DM's own file (imported)").
- **Hooks:** `ingest apply` exports to the DM's files automatically; `ingest init` warns if the DM edited their file since the last sync.
- **Report and PPT:** `report-render` applies the DM's headings and RAG wording and drops the internal RAG reasons; PPT templates map by shape id (`ppt-propose` detects it), used only for the DM's own template, never the bundled default.
- **SoW or plan seeding:** `seed_baseline.py extract` (docx, xlsx, csv, md, txt; PDF refused) feeds the model; `seed_baseline.py apply` validates the DM-approved proposal (plan weeks inside the calendar, no duplicate ids, status forced to Not started, blank owner becomes Unowned, refuses to overwrite an existing WBS) and writes the working and baseline files.
- **Checked on real data:** the source project's 19-row WBS imported with 0 cell differences, and export was idempotent.
- **Limits (stated in the `map` skill):** RAID and unconfirmed logs are not mappable; no merged cells, formula columns or several tables per sheet; `% done` cannot be converted to `n of m`; custom PPTs must keep the default's structure; Word/PDF are read for seeding only. Not tested in a live agent session yet.


**Phase 3 done (30 Nov 2026), pending your visual check of the slide.** Both tracks are built and tested.

- **Default weekly PPT (your first-run feedback):** `core/templates/weekly-template.pptx` is the EPAM-branded slide (EPAM Master 2026.1, Human Sans, EPAM footer), derived from the source project's deck by `build/make_default_template.py` with all project and client text, speaker notes and author properties replaced. `fill_weekly_pptx.py` now picks the template in this order: `--template`, the workspace file (`paths.pptTemplate`, default `plan/formats/weekly-template.pptx`), then the bundled default, and prints which one it used. `--out` defaults next to the report, and the title shows `project.name`. The skill no longer asks the DM for a template.
- **Changes to D-4:** the default is now the EPAM-branded slide, not a neutral one (the author asked for it). The source deck is not stored in the repo.
- **Track A (weekly):** planted-row leak test now runs for real against the default template (Markdown and PPT). Weekly pre-flight no longer warns about a missing `progress-tracks.md` (optional file).
- **Track B (dashboard):** new tests cover live data (`sample: false`), dated snapshots, week-on-week previous-snapshot date, internal rows visible, and the synced-folder guard (build refuses; pre-flight warns).
- **Not verified:** the slide has not been rendered (no LibreOffice or PowerPoint here), so layout is checked structurally and by the fit estimate only. Open `reports/weekly/*.pptx` and look at it.
- **Known gap:** a DM's own PPT template must keep the default's structure (3 RAG tiles, two column headers, two bodies); arbitrary layouts need the Phase 4 field mapping.

**Phase 2 done (29 Nov 2026), pending a live test.** Claude Code plugin generated at `adapters/claude-plugin/` (skills `setup`, `ingest`, `digest`, `check`, `publish-weekly`, `publish-dashboard`; subagent `extractor`; scripts and templates bundled), with a marketplace file at `.claude-plugin/marketplace.json`. `claude plugin validate` passes (only icon and licence warnings for directory submission). New scripts: `scaffold_workspace.py` (used by setup), `dl_digest.py`, `dl_check.py`, `build/build_adapters.py`. Section 4.3 changes are in: `sourceType` per stream, `extract-mode: inline|subagent`, per-type size caps (4,000 words notes / 12,000 raw, warn only), "meeting record" wording. Tests: `./run_tests.sh` (5 suites incl. adapter freshness). Deviations:

- **Command names:** Claude Code namespaces plugin commands, so they are `/delivery-lens:ingest`, `:setup`, `:digest`, `:check`, `:publish-weekly`, `:publish-dashboard`. The `/dl-*` spellings stay in the core text and will be used by the Cursor and Copilot adapters.
- **Always-on rules:** a plugin cannot inject `CLAUDE.md`, so `/delivery-lens:setup` writes `AGENTS.md` plus a `CLAUDE.md` containing `@AGENTS.md` into the workspace, and each skill points at the plugin's own `AGENTS.md`.
- **Not yet done:** the plugin has not been run interactively in a live Claude Code session (the skills' behaviour is unverified until then); `raw-transcript` streams are reserved only; the report meta line "Last transcript ingested" and the dashboard key `lastTranscript` keep the old wording (they are locked by the report and dashboard formats).
- **Install:** `claude --plugin-dir adapters/claude-plugin` for local tests; `/plugin marketplace add rajats-epam/delivery-lens` then `/plugin install delivery-lens@delivery-lens` once pushed (private repo needs GitHub access for the installing user).


**Phase 1 done (29 Nov 2026).** `core/` holds the config-driven scripts, neutral skills, `AGENTS.md`, default templates, config schema and a synthetic sample project. All three test suites pass (`./run_tests.sh`): ingest flow, publish safety (planted-row leak test) and a core-clean grep for source-project terms. Deviations from the plan above:

- `transcript_observability.py` not carried over (Cursor-specific token logging; the ledger token gate stays).
- `reportWeekday` left out of the config: the status week is Monday to Friday and the report date is that Friday. Make it configurable if a DM needs another day.
- The `--session` flag is now `--stream` (`--session` still works as an alias); config key `streams`; default stream id `main`.
- `ledger backfill` now takes `--through DATE` so a project can be adopted mid-stream.
- Size cap: `limits.maxTranscriptWords` = 12,000, **warning only**. This was sized for raw transcripts; the author's real inputs are AI meeting notes, so it becomes per source type in Phase 2 (section 4.3).
- No neutral PPT template yet (`python-pptx` 1.0.2 now installed for the user; template to be built in Phase 3); the PPT leak test skips until `core/templates/template.pptx` exists. Due in Phase 3.
- Added `check_config.py`, which enforces the D-8 licence rule (`dataPolicy.licenceBasis`).
- Verified on Python 3.9; scripts need 3.9 or newer.

## 1. Goal

Turn the VE project into a product that any EPAM delivery manager can install in Claude Code, Cursor or GitHub Copilot. From daily meeting transcripts it keeps a working WBS, actions, RAID, a weekly client status (Markdown and PPT), an internal HTML dashboard and daily/weekly action digests.

## 2. Decisions recorded (from the review questions)

| # | Topic | Decision |
|---|-------|----------|
| G1 | Audience | EPAM delivery managers; internal distribution. EPAM data-handling rules can be built in. Design the core without EPAM specifics so it can be opened up later (cheap to keep, so I assumed it). |
| G2 | Packaging | One portable core (instructions, scripts, templates, `AGENTS.md`) plus thin per-tool adapters. |
| G3 | First adapter | Claude Code plugin, built and tested end to end first. Cursor second, GHCP third. |
| G4 | Runtime | Python 3 for scripts; `python-pptx` optional (PPT only). |
| G5 | v1 outputs | Working WBS + actions/RAID; weekly client status (MD + PPT); internal HTML dashboard; daily and weekly action digests. |
| G6 | Onboarding | Guided `/dl-setup` interview. Accepts a SoW or quarterly plan as input so the WBS **starts from the DM's input**, then is tracked and updated from daily transcripts. If the DM has their own formats, use them; otherwise use the defaults from the VE project. |
| G7 | Planning model | Baseline WBS plus weekly plan (fixed baseline weeks, status, x-of-y, slip/stale rules). Calendar and dates are configurable. Agile/sprint mode is out of v1. |
| G8 | Input | Drop meeting-record files into an inbox folder. No connectors in v1. |
| G13 | Source type | The author uploads **Teams/Loop AI meeting notes** as Markdown or text, not raw transcripts. v1 targets meeting notes. Raw transcripts are a later option, kept possible through `sourceType` in the config. Input format: `.md`/`.txt` only (no `.docx` step in v1). |
| G9 | Scope of an install | One workspace per project. Several meeting streams per project are supported (the VE "sessions" idea). |
| G10 | Custom formats | Field-mapping config: the DM's columns and headings map to canonical fields. Logic runs on canonical fields; reports render back into the DM's format. |
| G11 | Client safety | Kept as core and configurable: `audience` tagging, client-pack filter, leak test. Org names and owner lists come from setup. |
| G12 | VE project | New repo. The VE project is not refactored. Later it is re-pointed at the plugin; a sanitised VE sample becomes the regression fixture. |

## 3. What I found in the VE project

### 3.1 Keep as-is (the real value)

- Extract once, into a summary of 60 lines or fewer with line refs. Later steps read only active rows.
- The model writes only to staged copies. Diff review gate, then apply.
- Hash ledger: idempotent re-runs, corrected-transcript handling, catch-up for missed days.
- Validator for IDs, rollups, columns, stale/overdue/high-risk, side vs owner org.
- Client safety by construction: client-pack filter plus leak test with planted rows.
- Dashboard and PPT are script-only (zero model tokens); attention rules run in the browser.
- Frozen formats with decisions logged, and a guardrails file (evidence-based "Done", "To confirm" instead of invented status).

### 3.2 VE-specific content that must become configuration or be removed

| Item in VE project | Generic treatment |
|---|---|
| `EPAM` / `VE` side values, `ownerOrg` name lists in `ingest-thresholds.json` | `orgs` and `people` in project config; side = org id, with the client org name set in setup. |
| `engagementStart = 2026-10-12`, `totalWeeks = 8` | `calendar` block in config, collected in setup or derived from the SoW/plan. |
| Pilot 1/2/3 tracks, `T1..T4`, `progress-tracks.md` | Generic `tracks` (optional, DM-defined). |
| Evening pilot sessions, `config/ingest-sessions.json` | Already generic; keep as `streams` in config. |
| Guardrail lines on Graphify, QA integration, "V1 production-ready" | Move to a per-project `claims-to-avoid` list in config; default list is empty. |
| VE report headings, "Dependency on VE (Go to Green)", 3 RAG tiles, 2 columns | Report template from config. Default template keeps today's layout with the client name substituted. |
| `/publish weekly` is "the VitalEdge Friday status" | `/dl-publish weekly`; client name, weekday and window come from config. |
| `.cursor/*` locations and Cursor command syntax | Core lives outside any tool folder; adapters generate tool-specific files. |
| Windows `.cmd`/`.ps1` launchers | Replace with cross-platform Python commands (`dl serve`, `dl build`). |
| Teams notifier (off) | Out of v1; `archive/pre-d4-teams` not carried over. |
| Hard-coded names (`pilot2-evening`, `VitalEdge QA`) inside scripts | Audit in Phase 1 (see 9.1). |
| Plan versioning noise (v2 to v6.4, retired artefacts, `archive/` of old setup) | Not carried over. Product docs are written fresh. |

## 4. Architecture

```text
delivery-lens/                      (one repo, the product)
  core/
    AGENTS.md                       tool-neutral operating instructions (the "brain")
    skills/                         neutral skill text + step files
      setup/  ingest/  publish-weekly/  publish-dashboard/  digest/
    guardrails.md                   always-on invariants (parameterised)
    templates/                      default WBS, actions, RAID, report, dashboard, PPT
    schemas/                        canonical field definitions + config schema
    scripts/                        dl CLI (Python): ledger, stage, validate, archive,
                                    map, build_dashboard, client_pack, fill_pptx, digest
    examples/                       sanitised sample project (regression fixture)
  adapters/
    claude-plugin/                  .claude-plugin/, skills/, commands/, agents/, hooks/
    cursor/                         .cursor/rules, commands, skills
    ghcp/                           .github/copilot-instructions.md, prompts/, agents/
  build/                            script that generates adapters from core
  docs/                             DM guide, setup guide, format-mapping guide
  tests/
```

**Principle:** the core is the single source of truth. Adapters are generated, never edited by hand, so a fix lands in all three tools.

### 4.1 Per-project workspace (created by `/dl-setup`)

```text
<project-workspace>/
  delivery-lens.config.json         project, orgs, people, calendar, streams, formats, thresholds
  inbox/<stream>/YYYY-MM-DD.md
  plan/
    wbs-baseline.md  wbs-working.md  formats/   (mapping files, custom templates)
  logs/  actions.md  raid.md  unconfirmed.md  ingest-ledger.jsonl  views/
  reports/daily/  reports/weekly/
  dashboard/                         local only, never synced
  archive/
```

The adapter files (rules, commands) are installed alongside, so the workspace stays self-describing.

### 4.2 Config (`delivery-lens.config.json`)

JSON keeps scripts stdlib-only. YAML would need PyYAML (open decision D-5).

Blocks: `project` (name, client, DM); `orgs` (internal org id, client org id, display names); `people` (name, org, role); `calendar` (start date, total weeks, working days, report weekday); `streams` (id, label, path template); `tracks` (optional); `thresholds` (stale days, high-risk product, freshness, token caps); `formats` (see section 5); `claimsToAvoid`; `reportWindow`; `paths`.

### 4.3 Source type: meeting notes first (G13)

The VE project's inputs were Teams/Loop AI notes (Decisions, Open questions and Meeting notes sections, about 700 to 2,400 words on most days). The extract design in section 3 was sized for raw transcripts. Changes for notes, to be built in Phase 2:

1. **`sourceType` per stream:** `meeting-notes` (default) or `raw-transcript` (reserved, not built in v1). The extract step reads the rules for the stream's type.
2. **Inline extract for short inputs:** `extract.inlineBelowWords` (about 3,000). Below it, the main agent writes the ingest summary itself, with no subagent or fresh chat. The summary file is still always written (the validator, ledger and line refs depend on it).
3. **Per-type size caps** (warn only): meeting notes about 4,000 words; raw transcripts 12,000. A far larger "note" is probably a merge of several days or a transcript.
4. **Token budget:** the 8k to 25k extract figure is for raw transcripts. Expect about 3k to 6k for notes; re-baseline the caps after the first real runs.
5. **Trust rules:** AI notes can misattribute speakers and misname terms. Owners and dates must be stated in the note; unclear items go to Uncertainties; the AI-notes disclaimer does not relax the "Done needs explicit completion wording" rule.
6. **Setup asks what the DM uploads:** `/dl-setup` takes one sample note and records its headings (for example Decisions, Open questions) as extract hints in the config, so the extract step maps those sections directly.
7. **Terminology:** "meeting record" in the skills and docs, with "meeting notes" and "raw transcript" as the two source types. The current `transcript` wording in scripts and config (`pathTemplate`, `maxTranscriptWords`) is renamed in Phase 2.

Unchanged: the ledger and hashing, the staged diff gate, the validator, the client safety model and the data policy (D-8 applies to notes as much as to transcripts).

## 5. Canonical schema and format mapping (G10)

The default formats from the VE project define the **canonical fields**. A DM's own format is supported by a mapping, not by teaching every script their layout.

- **Canonical objects:** WorkItem (13 columns today), Action, RaidItem (type R/A/I/DEP/DEC, P, I, audience, side), Decision, Change, ReportSection.
- **Mapping file** (`plan/formats/wbs.mapping.json` and similar): `their column -> canonical field`, value maps for status, date format, and plan-week syntax.
- **`dl map` command:** reads the DM's sample file and proposes the mapping; DM confirms. Unmapped required fields are listed, never guessed.
- **Read and write through the mapping.** Scripts parse into canonical objects and render back, so the DM's file keeps their layout and column order.
- **Reports:** the DM supplies a Markdown skeleton and/or PPT template. The mapping gives section names and the PPT shape ids. Default is the VE template with the client name substituted.
- **Fallback:** no mapping means the default formats are used as-is.

**Risk:** this is the largest piece of new engineering. Scope for v1 is tabular Markdown, CSV and XLSX for the WBS and logs, and Markdown plus PPTX for reports. Anything else is flagged as unsupported.

## 6. Setup flow (`/dl-setup`) (G6)

1. **Interview:** project and client names, orgs, people and which org each belongs to, meeting streams, calendar and cadence, report weekday, whether a client-facing report is sent, claims to avoid.
2. **Formats:** "Do you already have a WBS, status report or PPT template?" If yes, `dl map` builds mappings. If no, defaults.
3. **Seed the WBS (optional, any one of):**
   - SoW or contract text
   - Quarterly or milestone plan (document, Excel or pasted)
   - An existing WBS file
   
   The agent proposes a **baseline WBS** (workstreams, work items, plan weeks, owners where stated). The DM reviews and edits. On approval, it is written to `wbs-baseline.md` and copied to `wbs-working.md` with every item `Not started`. Nothing is invented: unknown owners and dates are `—`/`To confirm`.
4. **Scaffold:** folders, config, mapping files, adapter files for the current tool.
5. **Dry run:** optionally ingest one sample transcript in dry-run mode so the DM sees a diff before relying on it.

From here the daily loop updates the working WBS against the baseline, as in the VE project.

## 7. Commands

Namespaced `dl-*`, plus tool-specific spellings in each adapter.

| Command | Behaviour | Source in VE project |
|---|---|---|
| `/dl-setup` | Guided onboarding (section 6) | New |
| `/dl-ingest DATE [--stream S] [--dry-run] [--catch-up]` | Stage, extract once, actions/RAID, WBS, validate, diff gate, apply, ledger | `daily-ingest` |
| `/dl-publish weekly` | Client-safe weekly report (MD), then PPT script | `publish-report` |
| `/dl-publish dashboard` | Script-only HTML and dated snapshot | `dashboard-publish` |
| `/dl-digest today\|week` | Action digests from the logs (script views plus a short model summary if asked) | `logs/views` (today, week) |
| `/dl-check` | Validator, pre-flight warnings, unprocessed days | `validate_ingest`, `preflight` |

## 8. Platform adapters

| Capability | Claude Code | Cursor | GitHub Copilot |
|---|---|---|---|
| Always-on guardrails | `CLAUDE.md` in workspace (from `AGENTS.md`) | `.cursor/rules/*.mdc` (`alwaysApply`) | `.github/copilot-instructions.md` |
| Skills with step files | Plugin `skills/` | `.cursor/skills/` | Custom agent instructions + files read on demand |
| Slash commands | Plugin `commands/` | `.cursor/commands/` | `.github/prompts/*.prompt.md` |
| Subagent for extract-once | Plugin `agents/` (native) | Subagent or fresh chat | Custom agent or fresh chat; **to verify** |
| Hooks | Plugin `hooks/` (not needed in v1) | `hooks.json` (not needed in v1) | Not available or limited; not needed |
| Distribution | Internal plugin marketplace or Git repo | Repo template or copy | Repo template or copy |

**Rule:** the process works with no hooks and no native subagents. Where a tool lacks a subagent, the skill instructs "run extract in a fresh chat" (as the VE project allows today). GHCP details must be checked against current docs before Phase 5.

## 9. Scripts: reuse and change

| VE script | Generic work |
|---|---|
| `maestro_common.py` | Split into `config`, `canonical`, `mapping`; remove VE constants. |
| `ingest_ledger.py`, `ingest_stage.py`, `active_rows.py` | Read streams from config; read/write rows through the mapping. |
| `validate_ingest.py`, `wbs_change_owners.py` | Org/people from config; thresholds from config; column names from the mapping. |
| `archive_closed.py` | Mostly unchanged; paths from config. |
| `build_dashboard.py` | Parsing contract kept; calendar from config; template stays default; add mapping input. |
| `publish_support.py` (client-pack, check-report, preflight) | Keep the filter and leak test; replace VE heading names with the report template config. |
| `fill_weekly_pptx.py` | Make the tile and column shape ids configurable; keep the fit estimate. |
| `transcript_observability.py` | Keep as optional token-gate tooling. |
| Tests (`test_ingest_flow`, `test_publish_safety`) | Rebuild on the sanitised fixture; add mapping tests and adapter smoke tests. |
| `*.ps1`, `*.cmd` | Replace with `dl serve` and `dl build`. |

### 9.1 Known audit items

- Grep every script for VE names, `pilot`, `Graphify`, `T1..T4`, fixed years and `2026`.
- Confirm which scripts are stdlib-only; `python-pptx` should be imported only inside the PPT script.
- Check `read` and `write` paths for hard-coded `01-plan/`, `.cursor/`, `inbox/loop`.

## 10. Client safety (G11)

- Config defines the client org and the owner-to-org map. Owners not in the map produce a validator warning (as today).
- `audience` (`internal|client`, default `internal`) and `side` stay on actions, RAID and decisions only; no `audience` on WBS rows.
- Weekly report comes only from `client-pack`. `check-report` scans the report and PPT for any `internal` row (IDs and 6-word matches).
- Dashboard stays local-only; setup refuses or warns when the dashboard path is inside OneDrive, SharePoint, Dropbox or iCloud sync folders.
- **Licence and NDA rule (D-8):** the tool may be used (a) on **client-provided AI licences**, or (b) on **EPAM licences only if an NDA between EPAM and the client is signed** and the client transcripts are stored within EPAM for delivery tracking. `/dl-setup` asks which applies and records it in the config (`dataPolicy.licenceBasis`: `client` | `epam-with-nda`, plus an NDA reference field). Setup stops if neither is confirmed. The DM guide states the rule.
- Transcripts and client data never go into the plugin repo. The sample fixture is fully synthetic.
- If a DM sends no client report, `client` rows can be switched off via config.

## 11. Testing

| Layer | Test |
|---|---|
| Core scripts | Unit tests on the sanitised fixture: ledger idempotency, corrected transcript, catch-up, validator rules, dashboard parse skips. |
| Safety | Planted-row leak test (MD and PPT), sync-folder warning test. |
| Mapping | Round-trip: custom WBS -> canonical -> same file, no lost columns. |
| Agent behaviour | Scripted dry runs on 2–3 synthetic transcripts in each tool; compare ingest summary against expected facts (spot-check, not exact match). |
| Adapters | Build output check (files present, links valid); smoke test in each tool. |
| Regression | Sanitised VE sample produces the same dashboard and report structure as the VE project. |

## 12. Phases

| Phase | Deliverable | Exit criteria |
|---|---|---|
| **0. Review** | This plan, D-1 to D-9 answered (done), GitLab path, check D-8 against EPAM guidance | Sign-off; GitLab path known; no pilot on real client transcripts before D-8 is confirmed for that project |
| **1. Extract and parameterise** | New repo; `core/scripts` with VE constants removed, config schema, sanitised fixture, `AGENTS.md` and neutral skills | VE-free grep is clean; existing tests green on the fixture |
| **2. Claude plugin (daily path)** | `adapters/claude-plugin`; `/dl-setup` (defaults only, plus sample-note heading hints), `/dl-ingest`, `/dl-digest`, `/dl-check`; section 4.3 changes (`sourceType`, inline extract, per-type caps, rename to "meeting record") | New workspace from scratch to first saved ingest with diff gate |
| **3. Publish** | `/dl-publish weekly` + PPT, `/dl-publish dashboard`, client-safety checks | Leak test green; dashboard has live data; works on the fixture |
| **4. Formats and seeding** | `dl map`, mapping read/write, SoW/plan-seeded baseline in setup | Round-trip test on at least 2 sample custom formats; seeded WBS reviewed by DM |
| **5. Cursor and GHCP adapters** | Generator in `build/`; both adapters | Same ingest and publish scenario passes in each tool |
| **6. Pilot and docs** | 2–3 EPAM DMs on real projects; DM guide; feedback fixes | Pilots complete two Fridays; defects triaged |
| **7. Release** | Internal distribution, versioning, change log | Installable from the internal channel |
| **8. VE migration** | Re-point the VE project at the plugin | Same outputs as current workflow |

Rough effort: 1–2 sessions for Phases 1, 2, 3 and 5 each, 2–3 for Phase 4 (the heavy one), and calendar time for pilots.

## 13. Risks

| Risk | Mitigation |
|---|---|
| Format mapping grows without limit | Fixed v1 input types; unsupported formats flagged; mapping is explicit and reviewed. |
| Three tools behave differently (subagents, tokens, command syntax) | Process works with no hooks or subagents; adapters generated from one core; smoke test per tool. |
| SoW-seeded WBS is wrong or invented | Always a proposal; DM approves; unknowns left blank or `To confirm`. |
| Client data leaks into the product repo | Synthetic fixture only; repo scan in CI for known client strings. |
| Python not installable on some machines | Document the paste route for PPT; core steps need only stdlib. |
| Generalised scripts regress VE behaviour | Sanitised VE sample as regression; VE project untouched until Phase 8. |
| Overbuilding before real use | Pilot gate in Phase 6; the Phase 4 mapping can ship after a defaults-only pilot if needed. |

## 14. Decisions D-1 to D-9 (all resolved 29 Nov 2026)

| # | Question | Resolution |
|---|----------|------------|
| D-1 | Product name and repo location | **Delivery Lens**. Development repo: private GitHub repo `github.com/rajats-epam/delivery-lens` (changed 29 Nov 2026 from EPAM GitLab). Move or mirror to EPAM GitLab before sharing with other DMs; GitLab path still to be supplied. No client data may go in the repo. |
| D-2 | Distribution inside EPAM | **Shared GitLab repo first**; revisit a marketplace or registry after the pilot. |
| D-3 | Pilot DMs | **Just the author for now**, on Claude Code. Recruit 2–3 more (ideally one on Cursor and one on GHCP) once the Claude plugin works. |
| D-4 | Default report/PPT template | **EPAM-branded default** derived from the source project's deck (changed 30 Nov 2026 at the author's request, after first-run feedback); sanitised of all project text. A DM's own template overrides it. |
| D-5 | Config format | **JSON** (stdlib only). |
| D-6 | Transcript language and size | **English only**, size cap **warn only**. Superseded in part by G13: the cap is per source type (section 4.3). |
| D-7 | Bi-weekly / steering report | **Out of v1**; reuse two weekly reports. |
| D-8 | AI tooling on client transcripts | **Policy rule (from the author):** use client-provided licences; or, if EPAM licences are used, an **NDA between EPAM and the client must be in place** and the client transcripts are **stored within EPAM for delivery tracking**. The author's working rule, with no EPAM policy source yet; the DM guide labels it as such. Still to be checked with EPAM security before any pilot on real client transcripts (section 10, Phase 0 gate). |
| D-9 | Script invocation | **Plain Python scripts** for v1; a pip package may follow. |

**Still open:** the repo must be created on GitHub and the first push made (no `gh` CLI on this machine); the EPAM GitLab path for the later move.

## 15. Assumptions I made (correct me)

- The generic product is a new repo; the VE folder stays as it is.
- Plugin commands use the `dl-` prefix to avoid clashing with other tools.
- Teams notification, Agile mode, connectors and multi-project workspaces are out of v1.
- Mapping covers Markdown, CSV and XLSX inputs; Word and PDF inputs are used only for SoW/plan seeding.
- The leak test and dashboard "not in a synced folder" rule carry over unchanged.
- GHCP capabilities (custom agents, prompt files, subagents) are unverified and checked before Phase 5.
