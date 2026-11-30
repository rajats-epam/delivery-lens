---
name: publish-dashboard
description: Build the internal weekly working dashboard for /delivery-lens:publish-dashboard. Use when the user asks to publish, refresh or rebuild the dashboard. Script only (zero model tokens); never produces anything for the client. Independent of the VE weekly report.
---

Invoked with arguments: `$ARGUMENTS`

# dashboard-publish (`/delivery-lens:publish-dashboard`)

Runs the scripts; does **not** use the model for data. Output: `dashboard/weekly-internal.html` (JSON embedded between `/*DATA_START*/` and `/*DATA_END*/`, `meta.sample: false`), a dated snapshot, and the rolling previous-counts pointer. **No VE report is required.**

## Steps

1. **Pre-flight (warn, never block).** `python ${CLAUDE_PLUGIN_ROOT}/scripts/publish_support.py preflight --target dashboard [--as-of YYYY-MM-DD]`. Show warnings: unprocessed transcripts, missing working days, stale evidence, validator errors, `dashboard/` on a synced path.
2. **Validate (optional but cheap).** `python ${CLAUDE_PLUGIN_ROOT}/scripts/validate_ingest.py --no-views --quiet`. Surface the `dashboard-parse-skips` warnings: unparseable rows are skipped, never defaulted.
3. **Build.** `python ${CLAUDE_PLUGIN_ROOT}/scripts/build_dashboard.py [--as-of YYYY-MM-DD]`. It refuses to write if the folder looks cloud-synced. It writes:
   - `dashboard/weekly-internal.html`
   - `dashboard/snapshots/status.weekly.YYYY-MM-DD.json`
   - `dashboard/status.weekly.previous.json`
   Week-on-week arrows compare against the most recent snapshot before the as-of date; the UI shows that date.
4. **Report to the user:** file path, row counts, skipped rows / defaulted fields, the snapshot compared against, unprocessed days. Tell them to open the HTML file locally in a browser (it is a static page; no server needed).
5. **Do not** read, summarise or edit the generated HTML/JSON with the model, and do not rebuild on ingest or when a transcript is saved.

## Rules

Attention flags (overdue, slip, stale, late start, client waiting, high risk, data-freshness banner) are computed in the browser from the thresholds in `meta` (`delivery-lens.config.json`). All `audience` values are shown (internal triage view).

## Safety

- Internal only. **Never send** `weekly-internal.html`, its JSON or `dashboard/snapshots/*` to the client.
- `dashboard/` must stay on a local, non-synced path (OneDrive/SharePoint sync/Dropbox).
