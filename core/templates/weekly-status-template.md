# Weekly status ({client}) - report template

File name: `reports/weekly/YYYY-MM-DD-weekly-status.md` (date = the report day; the default suffix is `report.fileSuffix` in the config).
Headings are fixed so `fill_weekly_pptx.py` can fill the slide from this file.

---

# Weekly status: <dd Mon> – <dd Mon yyyy>
Report date: <YYYY-MM-DD>
Data as of: <YYYY-MM-DD>   Last transcript ingested: <YYYY-MM-DD>

## RAG
Overall: <Green|Amber|Red>
Scope: <Green|Amber|Red>
Schedule: <Green|Amber|Red>

## Key accomplishments this week (<d>–<d> Mon)
### <Track> – <one-line headline>
- <bullet>
- <bullet>
- <bullet>
### <Track> – <one-line headline>
- <bullet>

## Planned for next week (<d>–<d> Mon)
### <Track> – <one-line headline>
- <bullet>
### Miscellaneous
- <bullet>
### Dependency on {client} (Go to Green)
- <Item>. ETA: <date>
- <Item>. ETA: not yet agreed; action: <who/what>

## RAG reasons (internal, not for the slide)
Overall: <one line>
Scope: <one line>
Schedule: <one line>

---

## Fit rules (so it fits one slide)
- Left and right columns: at most 3 headings each, at most 3 bullets per heading, each bullet at most ~18 words.
- Heading format: `Track – headline`.
- Dependencies: every line has an ETA or "ETA not yet agreed" plus a named next step.

## Content rules
- Client-safe only: use rows tagged `client`; no internal commentary, staffing, cost or candid risk text.
- Plain business language. Describe outcomes, not tools or file names. Neutral, transparent tone; no blame.
- Only what happened in the week window (updates dated Mon–Fri). No invented results, numbers, owners or dates.
- Unknown status = "status to confirm". Do not present planned work as done.
- No productivity, cycle-time or cost claims without a measurement. Add project-specific wording rules under `claimsToAvoid` in the config.

## RAG guidance (suggested defaults, agree with the client)
- Green = on track, no help needed beyond normal cadence.
- Amber = at risk but recoverable; a named action and owner exist.
- Red = off track; needs a leadership decision or intervention.
- Overall = judgement; never greener than Scope or Schedule without a stated reason.
- Schedule: Amber if a WBS item has slipped past its baseline week or a client dependency is overdue.
- Scope: Amber if work is unclear, unbaselined or waiting on a scope decision.
- "Dependency on {client} (Go to Green)" lists only the items that would move an Amber to Green.
