# Pilot plan

**Goal:** find out whether other delivery managers can install Delivery Lens, run it for two weeks on their own project, and send a weekly report they trust, without help from the author.

**Gate:** do not start until `docs/SECURITY-CHECK.md` questions 1 to 4 are answered (or the pilot uses synthetic notes only).

## Who

2 or 3 delivery managers besides the author, each with an active project with daily or near-daily meeting notes (Teams or Loop AI). Aim for one on Cursor and one on GitHub Copilot, the rest on Claude Code. The Cursor and Copilot adapters have not been run live yet, so expect the most findings there.

## Plan (two weeks each)

| When | Step | Success looks like |
|---|---|---|
| Day 0 | 30-minute call: walk `docs/INSTALL.md` and the first-day section of `docs/DM-GUIDE.md` | Installed, `setup` finished, no author help needed after the call |
| Days 1 to 5 | Daily `ingest`, read the diff | Each ingest under 10 minutes including review |
| Day 5 | First `publish-weekly` | Report sent, or reasons it was not |
| Days 6 to 10 | Repeat; try `map` only if they keep their own files | WBS and actions still match their own files |
| Day 10 | Feedback call (30 minutes) plus the form below | |

## What to measure

Ask the DM to note, not estimate afterwards:

- Minutes per daily ingest and per weekly publish.
- Number of diff changes they rejected or corrected, and why.
- Any fact in the weekly report they had to change before sending.
- Any case of an internal item appearing in client material (this is a stop-and-report event).
- Any command that failed, hung or asked for something unexpected.

No productivity or time-saved claims will be made from this; the numbers are for fixing the tool.

## Exit criteria for Phase 7

- Every pilot DM sent at least one weekly report built with it.
- No client-safety leak.
- No open "cannot install" or "command not found" issue on any of the three tools.
- The default slide opened and looked right in PowerPoint for each pilot (it has not been rendered by the author yet).

## Feedback form

Copy, fill in, send to the author. No client data, no names from the notes.

```
Name / project (code name only):
Tool and version (Claude Code, Cursor, Copilot):
Install: worked first time? yes / no. If no, what failed:
Setup: minutes taken, anything confusing:
Notes source and typical length (words):
Ingest:  days run, minutes each, diffs you corrected (and why):
Wrong or invented facts you found (item, what it said, what was true):
Weekly report: sent? Changes you made before sending:
Slide: default or your template? Layout problems (what, where):
Own formats (map): used? Excel / CSV / report / PPT. What broke:
Anything that felt unsafe for client material:
What you would stop using it for:
What you would pay for in time saved (one line, no numbers needed):
Would you keep using it? yes / no / only if ...
```

## After the pilot

Fix findings in order: client-safety, install failures, wrong facts, layout, convenience. Re-run `./run_tests.sh`, add a test for every defect found, update `PLAN.md`, then Phase 7.
