# Step 3 — wbs

Writes (staged only): `.ingest-staging/DATE/plan/wbs-working.md` and `.ingest-staging/DATE/reports/daily/DATE-wbs-changes.md`.
Frozen baseline `plan/wbs-baseline.md` is never edited.

## Read

1. `.ingest-staging/DATE/reports/daily/DATE-ingest-summary.md` (sections *WBS signals*, *Evidence stated*, *Uncertainties*)
2. `python ${CLAUDE_PLUGIN_ROOT}/scripts/active_rows.py wbs --staging DATE` (active rows only; Done rows are not loaded)
3. `plan/formats/wbs-template.md` (13 columns, in this order) and, for rollup dates, `plan/wbs-baseline.md`
4. The transcript only for *Uncertainties* (line refs)

## Update rules

- Match signals to existing **Work items** rows; add a row only for new work (next `WS<n>.<m>` from `python ${CLAUDE_PLUGIN_ROOT}/scripts/active_rows.py next-ids --staging DATE`). No duplicate IDs.
- Columns: `ID | Work item | Workstream | Owner | Plan week | Start | End | Status | x of y | Evidence | Dependency | Notes | Last updated`. **No `Audience` column** on WBS.
- Work item text: verb first, outcome, ~6–14 words, no names (names go in Owner), client-safe wording.
- Status: `Not started | In progress | Done | Blocked | To confirm | Planned`.
  - **Done** only with an item in *Evidence stated*; fill **Evidence** with that fact.
  - **Blocked** only when the transcript names the blocker; unknown access/dependency → **To confirm**.
  - `x of y` only when counts are stated (`n of m`, `n of ~m`); otherwise `—`. Never invent percentages.
- Dates: `DD Mon` (year inferred by the dashboard parser). `End` may be `TBD`.
- Notes: append `DD Mon: <fact>` separated by ` | `; never delete earlier lines. Set **Last updated** to the meeting date of the latest change.
- **Slip:** new End later than planned → Notes `Slip: was X, now Y`; do not edit **Plan week** to hide a slip.
- **Week rollup:** keep `## Week rollup` (one row per engagement week, `calendar.totalWeeks`) in sync with item statuses; one short **Why** per non-"Not started" week from evidence. Statuses: `Complete | In progress | Not started | At risk | Blocked | To confirm`. Update `As of` / `Evidence through` lines in the header to DATE.

## Change log — `reports/daily/DATE-wbs-changes.md`

Include the reader line from the plan template (**Added on** / **Updated on**; Delivery owner vs Follow-ups; cite transcript inside **Change** / **Why**).

```markdown
# WBS changes - DATE
Source: `<stream path>/DATE.md`

**Columns:** **Added on** = first WBS date. **Updated on** = Last updated on the row. **Delivery owner** / **Follow-ups** / **End** / **Status** as in plan.

## Updated
| ID | Work item | Added on | Updated on | Delivery owner | End | Status | Change | Follow-ups |
|---|---|---|---|---|---|---|---|---|
## Added
| ID | Work item | Added on | Updated on | Delivery owner | End | Status | Why | Follow-ups |
|---|---|---|---|---|---|---|---|---|
## Status changes
| ID | Added on | Updated on | Delivery owner | End | From -> To | Follow-ups |
|---|---|---|---|---|---|---|
## Flags
Stale / Overdue / Slipped / Unowned / Needs evidence (also reflect validator warnings)

## Questions for me
```

**Routing (which section)**

- **Added** — brand-new `WS*` row created this DATE.
- **Updated** — existing row: End, Notes, Evidence (grid), x of y, Owner, Dependency changed; status unchanged.
- **Status changes** — Status changed (`From -> To` only). If status and other fields both changed, use **Status changes** plus **Updated** (do not repeat the status transition in **Change**).
- Call-only discussion with no row change → **Flags** / **Questions**, not a table row.

**What you write vs script**

- Draft **only** `ID`, `Work item`, and **Change** / **Why** / **From -> To`** in human language. Embed transcript cites in the text: `(L37–38: Sam described override.json …)`. Never a separate **Evidence** column; never bare `L37–38`.
- On **new** rows set **Start** and **Last updated** to meeting DATE in `wbs-working.md`.
- Then run **`python ${CLAUDE_PLUGIN_ROOT}/scripts/wbs_change_owners.py fill DATE`** — fills **Added on**, **Updated on**, **Delivery owner**, **End**, **Status**, **Follow-ups** from staged `wbs-working.md` and `actions.md`.

`validate_ingest.py` warns via `wbs_change_owners.py check` (missing columns, bare line refs, owner mismatch). Dashboard still reads **Change**, **Why**, **From -> To** only.