#!/usr/bin/env python3
"""Mechanical validator for the daily ingest. No model calls.

Checks: IDs (format, uniqueness, never reused incl. archive), required columns, status / side /
audience values, side vs owner organisation, references, week rollup, overdue / stale / high-risk
warnings (thresholds from delivery-lens.config.json, same as the dashboard), ingest
summary shape, ledger health and token gate, dashboard parse skips .
Writes derived views: logs/views/actions-today.md and logs/views/actions-week.md.

Usage:
  python scripts/validate_ingest.py                    validate live files, as-of today
  python scripts/validate_ingest.py --staging DATE     validate .ingest-staging/DATE (as-of DATE)
  python scripts/validate_ingest.py --as-of YYYY-MM-DD
  python scripts/validate_ingest.py --no-views --strict
Exit code 1 on errors (or on warnings with --strict).
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_dashboard as bd  # noqa: E402
import ingest_ledger as il  # noqa: E402
import dl_common as mc  # noqa: E402

ROOT = mc.ROOT
SIDES = mc.sides()
SIDES_TXT = "|".join(sorted(SIDES))

ACTION_COLS = ["ID", "Action", "Owner", "Side", "Audience", "Raised", "Due", "Status", "Track", "WBS", "Closed", "Source", "Notes"]
RAID_COLS = {
    "Risks": ["ID", "Risk", "Owner", "Side", "Audience", "Raised", "Impact", "Likelihood", "P", "I", "Response", "Status", "Source"],
    "Assumptions": ["ID", "Assumption", "Owner", "Side", "Audience", "Raised", "Validate by", "Status", "Source"],
    "Issues": ["ID", "Issue", "Owner", "Side", "Audience", "Raised", "Impact", "Action / next step", "Status", "Source"],
    "Dependencies": ["ID", "Dependency", "Owner", "Side", "Audience", "Raised", "Needed by", "Status", "Source"],
    "Decisions": ["ID", "Decision", "Date", "Decided by", "Need by", "Status", "Audience", "Baseline impact", "Source"],
}
RAID_ID_RE = {"Risks": r"R-\d{3}", "Assumptions": r"A-\d{3}", "Issues": r"I-\d{3}", "Dependencies": r"DEP-\d{3}", "Decisions": r"DEC-\d{3}"}
WBS_COLS = ["ID", "Work item", "Workstream", "Owner", "Plan week", "Start", "End", "Status", "x of y", "Evidence", "Dependency", "Notes", "Last updated"]
UNC_COLS = ["ID", "Item", "Source", "Question to resolve", "Raised", "Status", "Resolved as"]
ROLLUP_COLS = ["Week", "Title", "Baseline dates", "Forecast dates", "Status", "Why"]

ACTION_STATUS = {"Open", "In progress", "Done", "Dropped"}
RAID_STATUS = {"Open", "In progress", "To confirm", "Done", "Closed", "Dropped"}
DECISION_STATUS = {"Decided", "Open", "Closed", "Dropped"}
WBS_STATUS = {"Not started", "In progress", "Done", "Blocked", "To confirm", "Planned"}
UNC_STATUS = {"Open", "Accepted", "Dropped"}
ROLLUP_STATUS = {"Complete", "In progress", "Not started", "At risk", "Blocked", "To confirm"}
AUDIENCES = {"internal", "client"}

REF_RE = re.compile(r"\b(?:ACT|DEC|DEP|UNC)-\d{3}\b|\b[RAI]-\d{3}\b|\bWS\d+\.\d+\b")
SUMMARY_SECTIONS = ["Decisions", "Actions (ingest)", "WBS signals", "RAID / dependencies", "Evidence stated", "Uncertainties"]


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.info: list[str] = []

    def err(self, area: str, msg: str) -> None:
        self.errors.append(f"[{area}] {msg}")

    def warn(self, area: str, msg: str) -> None:
        self.warnings.append(f"[{area}] {msg}")


def check_columns(rep: Report, area: str, headers: list[str], expected: list[str]) -> bool:
    missing = [c for c in expected if c not in headers]
    extra = [c for c in headers if c not in expected]
    if missing:
        rep.err(area, f"missing columns: {missing}")
    if extra:
        rep.warn(area, f"unexpected columns: {extra}")
    if not missing and headers != [c for c in expected if c in headers] + extra:
        rep.warn(area, "column order differs from template")
    return not missing


def table_with_headers(text: str, heading: str | None) -> tuple[list[str], list[dict]]:
    body = mc.section_text(text, heading) if heading else text
    heads = mc.table_headers(body)
    tables = mc.parse_tables_from(body)
    if not heads or not tables:
        return [], []
    return heads[0], tables[0]


def archived_ids() -> set[str]:
    ids: set[str] = set()
    for pat in (
        f"{mc.path_rel('archiveDir')}/logs/actions-*.md",
        f"{mc.path_rel('archiveDir')}/logs/raid-*.md",
        f"{mc.path_rel('archiveDir')}/logs/unconfirmed-*.md",
        f"{mc.path_rel('archiveDir')}/plan/wbs-*.md",
    ):
        for p in ROOT.glob(pat):
            ids.update(re.findall(r"^\|\s*((?:ACT|DEC|DEP|UNC)-\d{3}|[RAI]-\d{3})\s*\|", p.read_text(encoding="utf-8"), re.M))
    return ids


def validate(as_of: date, ingest_date: str | None) -> tuple[Report, dict]:
    rep = Report()
    th = mc.load_thresholds()
    es = th["engagementStartDate"]
    stale_days = int(th["staleAfterBusinessDays"])
    hi_min = int(th["highRiskMinProduct"])
    ve_wait = int(th["clientWaitingAfterBusinessDays"])
    archive_ids = archived_ids()

    all_ids: dict[str, str] = {}

    def register(rid: str, where: str) -> None:
        if rid in all_ids:
            rep.err("ids", f"{rid} duplicated ({all_ids[rid]} and {where})")
        elif rid in archive_ids:
            rep.err("ids", f"{rid} in {where} reuses an archived ID")
        all_ids[rid] = where

    texts: dict[str, str] = {}  # for reference scanning: rel -> text of non-ID cells

    # ---------------------------------------------------- actions
    actions_text = mc.read_text(mc.path_rel("actions"))
    a_heads, a_rows = table_with_headers(actions_text, None)
    actions: list[dict] = []
    if not a_heads:
        rep.err("actions", "logs/actions.md has no table")
    else:
        ok = check_columns(rep, "actions", a_heads, ACTION_COLS)
        for r in a_rows:
            rid = r.get("ID", "")
            if r.get("_cells") != r.get("_headers"):
                rep.err("actions", f"{rid or '?'}: {r.get('_cells')} cells, expected {r.get('_headers')}")
            if not re.fullmatch(r"ACT-\d{3}", rid):
                rep.err("actions", f"bad ID {rid!r}")
                continue
            register(rid, "actions")
            actions.append(r)
            if not ok:
                continue
            if r.get("Status") not in ACTION_STATUS:
                rep.err("actions", f"{rid}: status {r.get('Status')!r} not in {sorted(ACTION_STATUS)}")
            if r.get("Side") not in SIDES:
                rep.err("actions", f"{rid}: side {r.get('Side')!r} must be {SIDES_TXT}")
            if r.get("Audience") not in AUDIENCES:
                rep.err("actions", f"{rid}: audience {r.get('Audience')!r} must be internal|client")
            if not (r.get("Source") or "").strip():
                rep.warn("actions", f"{rid}: no Source")
            if r.get("Status") == "Done" and mc.is_no_value(r.get("Closed")):
                rep.warn("actions", f"{rid}: Done without Closed date")
            if r.get("Status") != "Done" and not mc.is_no_value(r.get("Closed")):
                rep.warn("actions", f"{rid}: Closed date set but status {r.get('Status')}")
            owner = r.get("Owner", "")
            orgs, unknown = mc.owner_orgs(owner, th)
            if unknown and r.get("Status") not in ("Done", "Dropped"):
                rep.warn("side", f"{rid}: owner token(s) {unknown} not in org map (ingest-thresholds.json)")
            if orgs and len(set(orgs)) == 1 and r.get("Side") in SIDES and r["Side"] != orgs[0]:
                rep.err("side", f"{rid}: Side {r['Side']} but owner {owner!r} is {orgs[0]}")
            for col in ("Raised", "Closed"):
                v = r.get(col, "")
                if not mc.is_no_value(v) and mc.parse_date(v, es) is None:
                    rep.warn("actions", f"{rid}: {col} {v!r} not parseable as a date")
        texts["actions"] = "\n".join(" ".join(v for k, v in r.items() if k not in ("ID",) and not k.startswith("_") and isinstance(v, str)) for r in actions)

    # ---------------------------------------------------- RAID
    raid_text = mc.read_text(mc.path_rel("raid"))
    raid_rows: dict[str, list[dict]] = {}
    for sec, expected in RAID_COLS.items():
        heads, rows = table_with_headers(raid_text, sec)
        raid_rows[sec] = rows
        area = f"raid/{sec}"
        if not heads:
            rep.err(area, "section table missing")
            continue
        ok = check_columns(rep, area, heads, expected)
        for r in rows:
            rid = r.get("ID", "")
            if r.get("_cells") != r.get("_headers"):
                rep.err(area, f"{rid or '?'}: {r.get('_cells')} cells, expected {r.get('_headers')}")
            if not re.fullmatch(RAID_ID_RE[sec], rid):
                rep.err(area, f"bad ID {rid!r}")
                continue
            register(rid, f"raid {sec}")
            if not ok:
                continue
            status_set = DECISION_STATUS if sec == "Decisions" else RAID_STATUS
            if r.get("Status") not in status_set:
                rep.err(area, f"{rid}: status {r.get('Status')!r} not in {sorted(status_set)}")
            if r.get("Audience") not in AUDIENCES:
                rep.err(area, f"{rid}: audience {r.get('Audience')!r} must be internal|client")
            if sec != "Decisions":
                if r.get("Side") not in SIDES:
                    rep.err(area, f"{rid}: side {r.get('Side')!r} must be {SIDES_TXT}")
                orgs, unknown = mc.owner_orgs(r.get("Owner", ""), th)
                if unknown and not mc.is_closed(r.get("Status", "")):
                    rep.warn("side", f"{rid}: owner token(s) {unknown} not in org map")
                if orgs and len(set(orgs)) == 1 and r.get("Side") in SIDES and r["Side"] != orgs[0]:
                    rep.err("side", f"{rid}: Side {r['Side']} but owner {r.get('Owner')!r} is {orgs[0]}")
                if mc.parse_date(r.get("Raised"), es) is None:
                    rep.warn(area, f"{rid}: Raised {r.get('Raised')!r} not parseable (row skipped by dashboard)")
            if sec == "Risks":
                for col in ("P", "I"):
                    v = (r.get(col) or "").strip()
                    if v not in ("1", "2", "3", "—", "-"):
                        rep.err(area, f"{rid}: {col}={v!r} must be 1-3 or —")
                if not mc.is_closed(r.get("Status", "")) and (r.get("P") in ("—", "-", "") or r.get("I") in ("—", "-", "")):
                    rep.warn("raid/Risks", f"{rid}: open risk not scored (P/I) — missing from risk matrix")
                else:
                    p, i = bd.parse_pi(r.get("P")), bd.parse_pi(r.get("I"))
                    if p and i and not mc.is_closed(r.get("Status", "")) and p * i >= hi_min:
                        rep.warn("high-risk", f"{rid}: P{p} x I{i} = {p * i} (>= {hi_min})")
            if sec == "Dependencies" and r.get("Side") == mc.side_client() and not mc.is_closed(r.get("Status", "")):
                raised = mc.parse_date(r.get("Raised"), es)
                if raised and mc.business_days_between(raised, as_of) >= ve_wait:
                    rep.warn("client-waiting", f"{rid}: open {mc.client_name()} item raised {raised} ({mc.business_days_between(raised, as_of)} working days)")
            if sec == "Decisions" and r.get("Status") == "Open" and mc.is_no_value(r.get("Need by")):
                rep.warn(area, f"{rid}: open decision without Need by")
    texts["raid"] = "\n".join(
        " ".join(v for k, v in r.items() if k != "ID" and not k.startswith("_") and isinstance(v, str))
        for rows in raid_rows.values() for r in rows
    )

    # ---------------------------------------------------- WBS
    wbs_text = mc.read_text(mc.path_rel("wbsWorking"))
    w_heads, w_rows = table_with_headers(wbs_text, "Work items")
    wbs_ids: set[str] = set()
    if not w_heads:
        rep.err("wbs", "## Work items table missing")
    else:
        ok = check_columns(rep, "wbs", w_heads, WBS_COLS)
        if len(w_heads) != 13:
            rep.err("wbs", f"{len(w_heads)} columns; wbs-template.md defines 13")
        for r in w_rows:
            rid = r.get("ID", "")
            if r.get("_cells") != r.get("_headers"):
                rep.err("wbs", f"{rid or '?'}: {r.get('_cells')} cells, expected {r.get('_headers')}")
            if not re.fullmatch(r"WS\d+\.\d+", rid):
                rep.err("wbs", f"bad ID {rid!r}")
                continue
            register(rid, "wbs")
            wbs_ids.add(rid)
            if not ok:
                continue
            if r.get("Status") not in WBS_STATUS:
                rep.err("wbs", f"{rid}: status {r.get('Status')!r} not in {sorted(WBS_STATUS)}")
            if r.get("Status") == "Done" and mc.is_no_value(r.get("Evidence")):
                rep.err("wbs", f"{rid}: Done without Evidence (Done only with evidence from the meeting record)")
            xy = mc.parse_x_of_y(r.get("x of y", ""))
            if r.get("Status") == "Done" and xy and xy[1] and xy[0] < xy[1]:
                rep.warn("wbs", f"{rid}: Done but x of y is {r.get('x of y')}")
            if "audience" in {h.lower() for h in w_heads}:
                rep.err("wbs", "WBS must not carry an Audience column (plan 3e)")
            if r.get("Status") in ("In progress", "Blocked", "To confirm"):
                upd = mc.parse_date(r.get("Last updated"), es, search=False)
                if upd and mc.business_days_between(upd, as_of) >= stale_days:
                    rep.warn("stale", f"{rid}: {r.get('Status')}, last updated {upd} ({mc.business_days_between(upd, as_of)} working days)")
            if r.get("Status") == "Not started":
                st = mc.parse_date(r.get("Start"), es, search=False)
                if st and st < as_of:
                    rep.warn("late-start", f"{rid}: Not started but planned start {st} has passed")
            if r.get("Status") != "Done":
                weeks = mc.parse_plan_weeks(r.get("Plan week", ""))
                end = mc.parse_date(r.get("End"), es, search=False)
                if weeks and end:
                    base_end = es + timedelta(days=weeks[1] * 7 - 1)
                    if end > base_end:
                        rep.warn("slip", f"{rid}: planned end {end} after baseline W{weeks[1]} end {base_end}")
                if end and end < as_of:
                    rep.warn("overdue", f"{rid}: WBS end {end} passed, status {r.get('Status')}")
        texts["wbs"] = "\n".join(
            " ".join(r.get(c, "") for c in ("Evidence", "Dependency", "Notes")) for r in w_rows
        )

    # week rollup
    ru_heads, ru_rows = table_with_headers(wbs_text, "Week rollup")
    if not ru_heads:
        rep.err("rollup", "## Week rollup table missing")
    else:
        check_columns(rep, "rollup", ru_heads, ROLLUP_COLS)
        weeks_found = [r.get("Week") for r in ru_rows]
        want = [f"W{n}" for n in range(1, int(th["totalWeeks"]) + 1)]
        if weeks_found != want:
            rep.err("rollup", f"weeks {weeks_found} != {want}")
        for r in ru_rows:
            wk = r.get("Week", "")
            if r.get("Status") not in ROLLUP_STATUS:
                rep.err("rollup", f"{wk}: status {r.get('Status')!r} not in {sorted(ROLLUP_STATUS)}")
            if r.get("Status") != "Not started" and mc.is_no_value(r.get("Why")):
                rep.warn("rollup", f"{wk}: {r.get('Status')} without a Why")
            m = re.fullmatch(r"W(\d+)", wk)
            if m and r.get("Status") == "Complete":
                n = int(m.group(1))
                for w in w_rows:
                    weeks = mc.parse_plan_weeks(w.get("Plan week", ""))
                    if weeks and weeks[1] <= n and w.get("Status") != "Done":
                        rep.warn("rollup", f"{wk} is Complete but {w.get('ID')} (plan {w.get('Plan week')}) is {w.get('Status')}")

    # ---------------------------------------------------- unconfirmed
    unc_text = mc.read_text(mc.path_rel("unconfirmed"))
    u_heads, u_rows = table_with_headers(unc_text, None)
    if not u_heads:
        rep.warn("unconfirmed", "no table in logs/unconfirmed.md")
    else:
        ok = check_columns(rep, "unconfirmed", u_heads, UNC_COLS)
        for r in u_rows:
            rid = r.get("ID", "")
            if not re.fullmatch(r"UNC-\d{3}", rid):
                rep.err("unconfirmed", f"bad ID {rid!r}")
                continue
            register(rid, "unconfirmed")
            if ok and r.get("Status") not in UNC_STATUS:
                rep.err("unconfirmed", f"{rid}: status {r.get('Status')!r}")
        texts["unconfirmed"] = "\n".join(" ".join(v for k, v in r.items() if k != "ID" and not k.startswith("_") and isinstance(v, str)) for r in u_rows)

    # ---------------------------------------------------- references
    known = set(all_ids) | archive_ids
    for area, blob in texts.items():
        seen: set[str] = set()
        for ref in REF_RE.findall(blob):
            if ref not in known and ref not in seen:
                seen.add(ref)
                rep.warn("refs", f"{area}: reference to unknown ID {ref}")
    for r in actions:
        w = (r.get("WBS") or "").strip()
        if w and w not in ("—", "-") and w not in wbs_ids:
            rep.err("refs", f"{r.get('ID')}: WBS {w!r} is not a work-item ID")

    # ---------------------------------------------------- actions: overdue / views
    open_actions = [r for r in actions if r.get("Status") in ("Open", "In progress")]
    today_rows, week_rows, overdue_rows, nodate_rows, later_rows = [], [], [], [], []
    sunday = mc.week_sunday(as_of)
    for r in open_actions:
        due = mc.parse_date(r.get("Due"), es)
        if due is None:
            nodate_rows.append(r)
        elif due < as_of:
            overdue_rows.append((due, r))
        elif due == as_of:
            today_rows.append((due, r))
        elif due <= sunday:
            week_rows.append((due, r))
        else:
            later_rows.append((due, r))
    for due, r in overdue_rows:
        rep.warn("overdue", f"{r['ID']}: due {due} ({r.get('Owner')}) {r.get('Action', '')[:70]}")
    if nodate_rows:
        rep.info.append(f"{len(nodate_rows)} open actions have no parseable due date")

    # ---------------------------------------------------- ingest summary shape
    if ingest_date:
        validate_summary(rep, ingest_date)
        if not mc.resolve(f"{mc.path_rel('reportsDaily')}/{ingest_date}-wbs-changes.md").is_file():
            rep.warn("ingest", f"{mc.path_rel('reportsDaily')}/{ingest_date}-wbs-changes.md missing")
        else:
            import wbs_change_owners as wco

            changes_text = mc.read_text(f"{mc.path_rel('reportsDaily')}/{ingest_date}-wbs-changes.md")
            for msg in wco.check(changes_text, ingest_date):
                rep.warn("wbs-changes", msg)

    # ---------------------------------------------------- ledger
    ledger, problems = mc.read_ledger()
    for p in problems:
        rep.err("ledger", p)
    ledger_ok_modes = {"dry-run", "save"}
    gate_n = 0
    for e in ledger:
        if e.get("mode") not in ledger_ok_modes:
            rep.err("ledger", f"{e.get('date')}: bad mode {e.get('mode')!r}")
        for k in ("date", "sourceFile", "sha256", "processedAtUtc", "filesTouched"):
            if k not in e:
                rep.err("ledger", f"{e.get('date')}: missing field {k}")
        if e.get("mode") == "save" and not e.get("legacy"):
            gate_n += 1
            if gate_n <= int(th["tokenGateSaveIngests"]):
                if e.get("tokenCheck") == "fail":
                    rep.warn("token-gate", f"{e['date']}: tokenCheck fail — {'; '.join(e.get('tokenFailReasons', []))}")
                elif "tokenCheck" not in e:
                    rep.warn("token-gate", f"{e['date']}: save ingest #{gate_n} missing token fields")
    pending = [st for st in il.pending_dates() if st["date"] != ingest_date]
    for st in pending:
        rep.warn("ledger", f"{st['date']}: meeting record {st['state']} (not ingested)")

    # ---------------------------------------------------- dashboard parse skips (15.1a)
    payload, skips, _ = bd.collect(as_of)
    for s in skips.rows:
        rep.warn("dashboard-parse-skips", f"{s['table']} {s['id']}: {s['column']}={s['raw']!r} unparseable; row skipped in dashboard JSON")
    errs = bd.validate_payload(payload)
    for e in errs:
        rep.err("dashboard-json", e)
    rep.info.append(f"dashboard parse: {len(payload['wbs'])} wbs, {len(payload['actions'])} actions, {len(payload['raid'])} raid rows; {len(skips.fields)} defaulted/empty fields")

    views = {
        "overdue": overdue_rows, "today": today_rows, "week": week_rows, "later": later_rows, "nodate": nodate_rows,
    }
    return rep, views


def validate_summary(rep: Report, d: str) -> None:
    p = mc.resolve(f"{mc.path_rel('reportsDaily')}/{d}-ingest-summary.md")
    if not p.is_file():
        rep.err("summary", f"{mc.path_rel('reportsDaily')}/{d}-ingest-summary.md missing")
        return
    lines = p.read_text(encoding="utf-8").splitlines()
    cap = int(mc.load_thresholds()["tokenCaps"]["summaryLinesMax"])
    if len(lines) > cap:
        rep.warn("summary", f"{len(lines)} lines > cap {cap}")
    text = "\n".join(lines)
    for sec in SUMMARY_SECTIONS:
        if not re.search(rf"^##\s*{re.escape(sec)}\s*$", text, re.M):
            rep.err("summary", f"missing section '## {sec}'")
    if not text.startswith(f"# Ingest summary — {d}") and f"# Ingest summary — {d}" not in text:
        rep.warn("summary", f"title should be '# Ingest summary — {d}'")
    for sec in ("Decisions", "WBS signals", "RAID / dependencies", "Evidence stated", "Uncertainties"):
        body = mc.section_text(text, sec)
        for ln in body.splitlines():
            if ln.strip().startswith("- ") and not re.search(r"\bL\d+", ln):
                rep.warn("summary", f"'{sec}' bullet lacks a source line ref (Lnn): {ln.strip()[:60]}")
    body = mc.section_text(text, "Actions (ingest)")
    tables = mc.parse_tables_from(body)
    for r in (tables[0] if tables else []):
        if not re.search(r"\d", r.get("Line", "")):
            rep.warn("summary", f"action row without line ref: {r.get('Text', '')[:50]}")
        if r.get("Audience") not in AUDIENCES:
            rep.err("summary", f"action audience {r.get('Audience')!r} must be internal|client")
        if r.get("Side") not in SIDES:
            rep.err("summary", f"action side {r.get('Side')!r} must be {SIDES_TXT}")


# ---------------------------------------------------------------- views


def _action_raised(r: dict, es: date) -> str:
    raw = (r.get("Raised") or "").strip()
    if not raw or mc.is_no_value(raw):
        return "—"
    d = mc.parse_date(raw, es, search=False)
    return mc.fmt_dd_mon(d) if d else raw


def _action_last_updated(r: dict, es: date) -> str:
    closed = mc.parse_date(r.get("Closed"), es, search=False)
    if (r.get("Status") or "").strip() == "Done" and closed:
        return mc.fmt_dd_mon(closed)
    found: list[date] = []
    notes = r.get("Notes") or ""
    for m in re.finditer(r"\*\*(\d{1,2}\s+\w{3}):", notes):
        d = mc.parse_date(m.group(1), es, search=False)
        if d:
            found.append(d)
    for part in notes.split("|"):
        part = part.strip()
        m = re.match(r"^(\d{1,2}\s+\w{3})\s*:", part)
        if m:
            d = mc.parse_date(m.group(1), es, search=False)
            if d:
                found.append(d)
    raised = mc.parse_date(r.get("Raised"), es, search=False)
    if raised:
        found.append(raised)
    if not found:
        return "—"
    return mc.fmt_dd_mon(max(found))


def row_line(r: dict, due: date | None, es: date) -> str:
    action = re.sub(r"\*\*", "", r.get("Action", ""))
    return (
        f"| {r['ID']} | {action} | {r.get('Owner', '')} | {r.get('Side', '')} | "
        f"{_action_raised(r, es)} | {_action_last_updated(r, es)} | "
        f"{mc.fmt_dd_mon(due) if due else (r.get('Due') or '—')} | {r.get('Status', '')} | {r.get('WBS', '—')} |"
    )


def write_views(as_of: date, views: dict) -> list[str]:
    es = mc.load_thresholds()["engagementStartDate"]
    head = (
        "| ID | Action | Owner | Side | Raised | Last updated | Due | Status | WBS |\n"
        "|---|---|---|---|---|---|---|---|---|"
    )
    stamp = (
        f"Generated by `scripts/validate_ingest.py` for {as_of.isoformat()}. "
        "Do not edit; edit `logs/actions.md`. **Raised** = first logged date. "
        "**Last updated** = latest dated note (or **Closed** when Done)."
    )

    def block(title: str, rows: list) -> str:
        if not rows:
            return f"## {title}\n\n_None._\n"
        rows = sorted(rows, key=lambda x: (x[0], x[1]["ID"]))
        return f"## {title} ({len(rows)})\n\n{head}\n" + "\n".join(row_line(r, d, es) for d, r in rows) + "\n"

    today = f"# Actions — today ({as_of.isoformat()})\n\n{stamp}\n\n" + block("Overdue", views["overdue"]) + "\n" + block("Due today", views["today"])
    sunday = mc.week_sunday(as_of)
    nodate = views["nodate"]
    nd_block = ""
    if nodate:
        nd_block = f"\n## Open, no parseable due date ({len(nodate)})\n\n{head}\n" + "\n".join(row_line(r, None, es) for r in nodate) + "\n"
    week = (
        f"# Actions — this week (to {sunday.isoformat()})\n\n{stamp}\n\n"
        + block("Overdue", views["overdue"]) + "\n"
        + block("Due today", views["today"]) + "\n"
        + block("Due later this week", views["week"])
        + nd_block
    )
    out = []
    for name, body in (("actions-today.md", today), ("actions-week.md", week)):
        path = mc.write_target(f"{mc.path_rel('views')}/{name}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        out.append(f"{mc.path_rel('views')}/{name}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--staging", metavar="DATE", help="validate .ingest-staging/DATE overlay (as-of defaults to DATE)")
    ap.add_argument("--as-of", metavar="YYYY-MM-DD")
    ap.add_argument("--no-views", action="store_true")
    ap.add_argument("--strict", action="store_true", help="warnings fail the run")
    ap.add_argument("--quiet", action="store_true", help="only summary and errors")
    ap.add_argument("--date", metavar="DATE", help="also validate the ingest summary for DATE")
    args = ap.parse_args()

    ingest_date = args.staging or args.date
    if args.staging:
        overlay = ROOT / mc.path_rel("stagingDir") / args.staging
        if not overlay.is_dir():
            print(f"error: {overlay} not found", file=sys.stderr)
            return 1
        mc.set_overlay(overlay)
    meeting_iso = args.date
    if not meeting_iso and ingest_date and "__" in ingest_date:
        meeting_iso = ingest_date.split("__", 1)[0]
    elif not meeting_iso:
        meeting_iso = ingest_date
    try:
        as_of = date.fromisoformat(args.as_of or meeting_iso or date.today().isoformat())
    except ValueError:
        print("invalid date", file=sys.stderr)
        return 1

    rep, views = validate(as_of, ingest_date)
    written = [] if args.no_views else write_views(as_of, views)

    print(f"validate_ingest as-of {as_of.isoformat()}" + (f" (staging {args.staging})" if args.staging else ""))
    for e in rep.errors:
        print(f"ERROR {e}")
    if not args.quiet:
        for w in rep.warnings:
            print(f"WARN  {w}")
    for i in rep.info:
        print(f"info  {i}")
    if written:
        print("views: " + ", ".join(written))
    print(f"{len(rep.errors)} error(s), {len(rep.warnings)} warning(s)")
    if rep.errors or (args.strict and rep.warnings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
