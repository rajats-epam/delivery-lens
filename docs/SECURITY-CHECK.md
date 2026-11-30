# Security and data check (D-8)

**Status: not confirmed.** The rule below is the author's working rule. It is not an EPAM policy. Get a written answer before anyone uses Delivery Lens on real client meeting notes. Until then, use only synthetic or fully public notes.

## The rule being checked

Delivery Lens may be used on client meeting notes when:

1. the AI tool is on a **client-provided licence**, or
2. the AI tool is on an **EPAM licence**, an **NDA** exists between EPAM and the client covering this use, and the notes are **stored within EPAM** for delivery tracking.

## Questions for EPAM security / legal / the engagement's data owner

Fill in the answers, date and who answered.

| # | Question | Answer | By / date |
|---|---|---|---|
| 1 | Is the rule above acceptable as stated, or what must change? | | |
| 2 | Which AI tools are approved for client meeting notes on EPAM licences (Claude Code, Cursor, GitHub Copilot)? Which plans or data-retention settings are required? | | |
| 3 | Does the client's contract or NDA allow AI processing of meeting notes? Who confirms per project? | | |
| 4 | Where may the workspace (notes, logs, reports) live? Local disk, EPAM-managed drive, EPAM GitLab? Is a laptop disk acceptable? | | |
| 5 | The weekly report goes to the client and is built only from rows tagged `client`. Is a delivery-manager review step sufficient before sending? | | |
| 6 | May the tool repo itself (scripts, skills, sample data, no client data) be hosted on EPAM GitLab and shared with other delivery managers? Which group? | | |
| 7 | Do notes that name individuals (client staff) need extra handling? | | |
| 8 | Does using a third-party plugin marketplace or a copy-in installer need approval? | | |

## What Delivery Lens does and does not do

- Runs scripts locally. The only data leaving the machine is what the AI tool itself sends to its model provider while you work.
- Keeps no cloud service of its own, no telemetry, no network calls in its scripts.
- Keeps the dashboard local. The build refuses a OneDrive, SharePoint, Dropbox or iCloud folder.
- Keeps the repo free of client data. The test suite scans the shared core for leftover project terms.
- Does **not** anonymise names inside the notes. The model sees them.

## Before the pilot

- [ ] Answers 1 to 4 above in writing.
- [ ] Each pilot delivery manager confirms the licence basis for their project in `delivery-lens.config.json` (`dataPolicy.licenceBasis`).
- [ ] Pilot workspaces are outside synced folders.
- [ ] Repo location agreed (question 6) before it is shared.
