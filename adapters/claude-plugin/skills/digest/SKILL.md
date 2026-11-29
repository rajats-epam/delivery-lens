---
name: digest
description: Show today's or this week's actions from the action log. Use for /delivery-lens:digest today|week, or when the user asks what is due today, overdue, or due this week.
argument-hint: "today|week [YYYY-MM-DD]"
---

Invoked with arguments: `$ARGUMENTS`

# digest (`/delivery-lens:digest today|week`)

Reads only generated views; no transcripts and no edits to the logs.

1. Run `python ${CLAUDE_PLUGIN_ROOT}/scripts/dl_digest.py today|week [--as-of YYYY-MM-DD]` from the workspace root.
2. Show the output as printed (overdue, due today, due later this week, open with no parseable date).
3. Add at most five lines: how many items are overdue, which owners have the most open items, and any item with no parseable due date that needs a date from the DM. Do not invent dates or owners.
4. If the script warns that the validator reported errors, suggest `/delivery-lens:check`.
