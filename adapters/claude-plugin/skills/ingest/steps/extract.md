# Step 1 — extract (the only step that reads the full meeting record)

Run inline when `ingest_stage.py init` printed `extract-mode: inline`; otherwise in a subagent or a fresh chat. Input: meeting date `DATE` and optional **`stream`** (default stream if omitted). Output: staged `reports/daily/{STEM}-ingest-summary.md`, **≤60 lines** (`STEM` is `DATE`, or `DATE-<reportSuffix>` for non-default streams). Return only the file path and its line count.

## Read

1. Transcript at the stream path (`streams.streams.<id>.pathTemplate` in `delivery-lens.config.json`, `{date}` = DATE), **with line numbers** (read once, fully).
2. `python ${CLAUDE_PLUGIN_ROOT}/scripts/active_rows.py wbs` (so WBS signals use real IDs), `python ${CLAUDE_PLUGIN_ROOT}/scripts/active_rows.py actions` only if needed to recognise a continuation of an existing action.
3. `delivery-lens.config.json` → `orgs` and `people` (which org each owner belongs to, for `side`).

Do not read other logs, archives, or other transcripts.

## Write (fixed sections, every item carries a source line ref `Lnn` from the transcript)

```markdown
# Ingest summary — DATE
Source: <full source path of the transcript, e.g. inbox/main/DATE.md>
Stream: <stream id>

## Decisions
- DEC candidate | line Lxx | audience internal|client | decided by <names> | <one-line decision>

## Actions (ingest)
| Owner | Due | Line | Audience | Side | Text |
|---|---|---|---|---|---|
| <name(s)> | <DD Mon YYYY or —> | L12 | internal | <org id> | <verb-first action> |

## WBS signals
- WS3.2 | line L40 | started|progressed|done|blocked|slipped|rescoped|new | <fact> (use `new` + proposed title when no ID fits)

## RAID / dependencies
- type R|A|I|DEP | line Lxx | audience | side <internal org id>|<client org id> | <text> | P<1-3> I<1-3> only if the transcript states likelihood/impact

## Evidence stated
- <completion evidence: demo held, merged, ticket closed, explicit "done"> | line Lxx

## Uncertainties
- <item> | line Lxx | why uncertain (unclear owner/date/term, conflicting statements, unconfirmed access)
```

## Source type

- `meeting-notes` (default): the record is an AI or facilitator summary, usually with headings such as Decisions, Open questions, Meeting notes (see `extract.noteHeadings` in the config). Map those sections directly: Decisions → Decisions, Open questions → Uncertainties, bulleted notes → Actions, WBS signals, RAID. Speaker attribution can be wrong and terms can be misspelt (AI-generated notes): copy names and terms as written, and put anything doubtful in Uncertainties. The AI-notes disclaimer does not relax the "Done needs explicit completion wording" rule.
- `raw-transcript`: reserved, not supported in v1. Stop and tell the user.

## Rules

- Facts only, as stated in the transcript. Never invent owners, dates, numbers or outcomes. If the transcript is silent, write `—` or put it under Uncertainties.
- **audience** (actions, RAID, decisions only): default `internal`. Use `client` only for follow-ups or dependencies that are explicitly the client-visible (an ask of the client, or an outcome agreed with them) and phrased neutrally.
- **side**: the org id (internal or client, from `orgs`) of the stated owner, looked up in `people`. Owners not in `people` → use the stated side if the transcript gives it, otherwise add to Uncertainties (do not guess).
- Evidence section feeds "Done" decisions later: list only explicit completion statements.
- Anything that would make a later step re-read the transcript belongs in Uncertainties with its line ref, so the transcript is only revisited for those items.
- Keep each line short; merge duplicates. If you exceed 60 lines, drop low-value detail, never the line refs.
