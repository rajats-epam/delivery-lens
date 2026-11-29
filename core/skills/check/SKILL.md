---
name: check
description: Health check for a Delivery Lens workspace. Use for /dl-check, or before publishing, or when the user asks whether the logs and config are in order and which meeting records are not yet ingested.
argument-hint: "[weekly|dashboard]"
---

# check (`/dl-check`)

1. Run `python {SCRIPTS}/dl_check.py [--target weekly|dashboard] [--as-of YYYY-MM-DD]` from the workspace root. It checks the config (including the data-policy basis), validates the logs and WBS, lists meeting records not yet ingested, and with `--target` runs the publish pre-flight.
2. Summarise in plain language: errors first (these block `/dl-ingest` apply and publishing), then warnings, grouped by theme (unprocessed records, stale or overdue items, side/owner mismatches).
3. For each error, say which file and row, and propose the fix. Do not edit living files here; fixes go through `/dl-ingest` staging or a direct edit the DM approves.
4. If there are unprocessed meeting records, offer `/dl-ingest DATE` (oldest first) or `/dl-ingest --catch-up`.
