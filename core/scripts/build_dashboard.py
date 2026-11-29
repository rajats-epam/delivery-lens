#!/usr/bin/env python3
"""Build dashboard/weekly-internal.html from WBS, actions, RAID and the ingest ledger.

Script only, zero model tokens. Paths and thresholds come from delivery-lens.config.json.

Reads : the working WBS, actions, RAID and ledger (config `paths`), the daily *-wbs-changes.md reports,
        the thresholds in the config,
        latest prior dashboard/snapshots/status.weekly.YYYY-MM-DD.json
Writes: dashboard/weekly-internal.html (JSON between /*DATA_START*/ and /*DATA_END*/),
        dashboard/snapshots/status.weekly.YYYY-MM-DD.json,
        dashboard/status.weekly.previous.json (rolling pointer: counts of this build)

Internal only. Never send the HTML, its JSON or snapshots to the client.
The dashboard/ folder must not live in a shared or cloud-synced folder (guarded below).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ingest_ledger as il  # noqa: E402
import dl_common as mc  # noqa: E402

ROOT = mc.ROOT
DASH = ROOT / mc.path_rel("dashboardDir")
SNAP_DIR = DASH / "snapshots"
HTML_NAME = "weekly-internal.html"
POINTER = DASH / "status.weekly.previous.json"

DATA_BLOCK_RE = re.compile(r"(/\*DATA_START\*/\s*)(.*?)(\s*/\*DATA_END\*/)", re.DOTALL)

TOP_LEVEL_KEYS = frozenset({"meta", "previous", "wbs", "actions", "raid", "decisions", "changes"})
META_KEYS = frozenset(
    {
        "title", "engagementStart", "totalWeeks", "asOf", "lastTranscript", "unprocessedDays",
        "staleAfterBusinessDays", "clientWaitingAfterBusinessDays", "highRiskMinProduct",
        "internalSide", "clientSide", "clientName",
        "dataFreshnessBusinessDays", "previousSnapshotDate", "sample",
    }
)
PREVIOUS_KEYS = frozenset({"wbsDone", "actionsOpen", "actionsOverdue", "raidOpen", "highRisks"})
WBS_KEYS = frozenset({"id", "item", "ws", "owner", "baseFrom", "baseTo", "start", "end", "status", "done", "total", "updated"})
ACTION_KEYS = frozenset({"id", "action", "owner", "side", "due", "status", "wbs"})
RAID_KEYS = frozenset({"id", "type", "title", "owner", "raised", "due", "status", "side"})
DECISION_KEYS = frozenset({"id", "text", "owner", "needBy", "status"})
CHANGE_KEYS = frozenset({"date", "text"})

def meta_title() -> str:
    return f"{mc.cfg()['project']['name']} – Weekly Check"


SYNCED_MARKERS = ("onedrive", "sharepoint", "dropbox", "google drive", "icloud")


def log_warn(msg: str) -> None:
    print(f"build_dashboard: warning: {msg}", file=sys.stderr)


class Skips:
    """Parse problems surfaced by validate_ingest.py (section dashboard-parse-skips)."""

    def __init__(self) -> None:
        self.rows: list[dict] = []   # rows dropped from the JSON
        self.fields: list[dict] = []  # fields left empty / defaulted (row kept)

    def skip_row(self, table: str, rid: str, column: str, raw: str) -> None:
        self.rows.append({"table": table, "id": rid, "column": column, "raw": raw})
        log_warn(f"skipping {table} row {rid}: unparseable {column} {raw!r}")

    def note_field(self, table: str, rid: str, column: str, raw: str, outcome: str) -> None:
        self.fields.append({"table": table, "id": rid, "column": column, "raw": raw, "outcome": outcome})


def iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


# ---------------------------------------------------------------- WBS


def normalize_wbs_status(raw: str) -> str:
    low = (raw or "").strip().lower()
    return {
        "done": "Done", "complete": "Done", "completed": "Done",
        "in progress": "In progress", "in-progress": "In progress",
        "blocked": "Blocked", "not started": "Not started", "planned": "Planned",
        "to confirm": "To confirm", "to-confirm": "To confirm",
    }.get(low, (raw or "").strip() or "Not started")


def parse_wbs(th: dict, skips: Skips) -> list[dict]:
    es = th["engagementStartDate"]
    content = mc.read_text(mc.path_rel("wbsWorking"))
    out: list[dict] = []
    for r in mc.clean_rows(mc.section_table(content, "Work items")):
        wid = (r.get("ID") or "").strip()
        if not wid or wid == "ID":
            continue
        weeks = mc.parse_plan_weeks(r.get("Plan week") or "")
        if weeks is None:
            skips.skip_row("wbs", wid, "Plan week", r.get("Plan week", ""))
            continue
        base_from, base_to = weeks
        start = mc.parse_date(r.get("Start"), es, search=False)
        if start is None:
            skips.skip_row("wbs", wid, "Start", r.get("Start", ""))
            continue
        end_raw = r.get("End") or ""
        end = mc.parse_date(end_raw, es, search=False)
        end_tbd = False
        if end is None:
            if mc.is_no_value(end_raw):
                # Explicit unknown end: draw to the end of the baseline week; never counts as slip.
                end = es + timedelta(days=base_to * 7 - 1)
                if end < start:
                    end = start
                end_tbd = True
                skips.note_field("wbs", wid, "End", end_raw, "TBD: shown to end of baseline week")
            else:
                skips.skip_row("wbs", wid, "End", end_raw)
                continue
        updated = mc.parse_date(r.get("Last updated"), es, search=False)
        if updated is None:
            skips.skip_row("wbs", wid, "Last updated", r.get("Last updated", ""))
            continue
        xy = mc.parse_x_of_y(r.get("x of y") or "")
        if xy is None:
            skips.skip_row("wbs", wid, "x of y", r.get("x of y", ""))
            continue
        row = {
            "id": wid,
            "item": (r.get("Work item") or "").strip(),
            "ws": (r.get("Workstream") or "").strip(),
            "owner": (r.get("Owner") or "").strip(),
            "baseFrom": base_from,
            "baseTo": base_to,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "status": normalize_wbs_status(r.get("Status") or ""),
            "done": xy[0],
            "total": xy[1],
            "updated": updated.isoformat(),
        }
        if end_tbd:
            row["endTbd"] = True
        out.append(row)
    return out


# ---------------------------------------------------------------- actions


def normalize_action_status(raw: str) -> str:
    s = (raw or "Open").strip()
    low = s.lower()
    return {"done": "Done", "dropped": "Dropped", "in progress": "In progress", "in-progress": "In progress"}.get(
        low, s or "Open"
    )


def parse_actions(th: dict, skips: Skips) -> list[dict]:
    es = th["engagementStartDate"]
    tables = mc.parse_tables_from(mc.read_text(mc.path_rel("actions")))
    if not tables:
        return []
    out: list[dict] = []
    for r in mc.clean_rows(tables[0]):
        aid = (r.get("ID") or "").strip()
        if not aid.startswith("ACT-"):
            continue
        owner = (r.get("Owner") or "").strip()
        status = normalize_action_status(r.get("Status") or "")
        due_raw = r.get("Due") or ""
        due = mc.parse_date(due_raw, es)
        if due is None and not mc.is_no_value(due_raw):
            skips.note_field("actions", aid, "Due", due_raw, "no ISO date; due left empty")
        side = (r.get("Side") or "").strip() or mc.infer_side(owner, th) or mc.side_internal()
        row: dict = {
            "id": aid,
            "action": re.sub(r"\*\*", "", (r.get("Action") or "").strip()),
            "owner": owner,
            "side": side,
            "due": iso(due),
            "status": status,
            "wbs": "" if (r.get("WBS") or "").strip() in ("—", "-") else (r.get("WBS") or "").strip(),
        }
        if due is None and due_raw.strip() and not mc.is_no_value(due_raw):
            row["dueText"] = due_raw.strip()
        if mc.is_closed(status):
            closed = mc.parse_date(r.get("Closed"), es)
            if closed:
                row["closed"] = closed.isoformat()
        out.append(row)
    return out


# ---------------------------------------------------------------- RAID


def parse_pi(raw: str | None) -> int | None:
    s = (raw or "").strip()
    return int(s) if s in ("1", "2", "3") else None


def parse_raid(th: dict, skips: Skips) -> list[dict]:
    es = th["engagementStartDate"]
    content = mc.read_text(mc.path_rel("raid"))
    out: list[dict] = []

    def add(section: str, raid_type: str, title_col: str, due_col: str | None) -> None:
        for r in mc.clean_rows(mc.section_table(content, section)):
            rid = (r.get("ID") or "").strip()
            if not rid:
                continue
            raised = mc.parse_date(r.get("Raised"), es)
            if raised is None:
                skips.skip_row("raid", rid, "Raised", r.get("Raised", ""))
                continue
            due = mc.parse_date(r.get(due_col), es) if due_col else None
            owner = (r.get("Owner") or "").strip()
            status = (r.get("Status") or "Open").strip()
            if status.lower() == "done":
                status = "Done"
            row: dict = {
                "id": rid,
                "type": raid_type,
                "title": re.sub(r"\*\*", "", (r.get(title_col) or "").strip()),
                "owner": owner,
                "raised": raised.isoformat(),
                "due": iso(due),
                "status": status,
                "side": (r.get("Side") or "").strip() or mc.infer_side(owner, th) or mc.side_internal(),
            }
            if raid_type == "Risk":
                p, i = parse_pi(r.get("P")), parse_pi(r.get("I"))
                if p is not None:
                    row["p"] = p
                if i is not None:
                    row["i"] = i
                if p is None or i is None:
                    skips.note_field("raid", rid, "P/I", f"P={r.get('P')!r} I={r.get('I')!r}", "unscored: not on risk matrix")
            out.append(row)

    add("Risks", "Risk", "Risk", None)
    add("Assumptions", "Assumption", "Assumption", "Validate by")
    add("Issues", "Issue", "Issue", None)
    add("Dependencies", "Dependency", "Dependency", "Needed by")
    return out


def parse_decisions(th: dict) -> list[dict]:
    es = th["engagementStartDate"]
    content = mc.read_text(mc.path_rel("raid"))
    out: list[dict] = []
    for r in mc.clean_rows(mc.section_table(content, "Decisions")):
        did = (r.get("ID") or "").strip()
        if not did.startswith("DEC-"):
            continue
        raw_status = (r.get("Status") or "Decided").strip()
        status = "Open" if raw_status.lower() == "open" else "Closed"
        need = mc.parse_date(r.get("Need by"), es)
        if status == "Closed":
            need_by = iso(mc.parse_date(r.get("Date"), es)) or ""
        else:
            need_by = iso(need) or ""
        out.append(
            {
                "id": did,
                "text": re.sub(r"\*\*", "", (r.get("Decision") or "").strip()),
                "owner": (r.get("Decided by") or "").strip(),
                "needBy": need_by,
                "status": status,
            }
        )
    return out


# ---------------------------------------------------------------- changes


def table_after_heading(content: str, heading: str) -> list[dict[str, str]]:
    idx = content.find(heading)
    if idx < 0:
        return []
    tables = mc.parse_tables_from(content[idx:])
    return mc.clean_rows(tables[0]) if tables else []


def parse_changes(th: dict, as_of: date, actions: list[dict]) -> list[dict]:
    lookback = int(th["changesLookbackDays"])
    changes: list[dict] = []
    names = {p.name for p in (ROOT / mc.path_rel("reportsDaily")).glob("*-wbs-changes.md")}
    overlay = mc.get_overlay()
    if overlay is not None and (overlay / mc.path_rel("reportsDaily")).is_dir():
        names |= {p.name for p in (overlay / mc.path_rel("reportsDaily")).glob("*-wbs-changes.md")}
    for name in sorted(names):
        m = re.match(r"^(\d{4}-\d{2}-\d{2})-wbs-changes\.md$", name)
        if not m:
            continue
        fdate = date.fromisoformat(m.group(1))
        if (as_of - fdate).days > lookback:
            continue
        content = mc.resolve(f"{mc.path_rel('reportsDaily')}/{name}").read_text(encoding="utf-8")
        for heading, cols in (
            ("## Status changes", ("ID", "From -> To")),
            ("## Updated", ("ID", "Change")),
            ("## Added", ("ID", "Why")),
        ):
            for row in table_after_heading(content, heading):
                rid = (row.get(cols[0]) or "").strip()
                detail = (row.get(cols[1]) or "").strip()
                if not rid or rid == "—" or not detail:
                    continue
                text = f"{rid} added — {detail}" if heading == "## Added" else f"{rid}: {detail}"
                changes.append({"date": fdate.isoformat(), "text": text})
    cutoff = as_of - timedelta(days=lookback)
    for a in actions:
        if a.get("status") == "Done" and a.get("closed"):
            if date.fromisoformat(a["closed"]) >= cutoff:
                changes.append({"date": a["closed"], "text": f"{a['id']} closed: {a.get('action', '')[:120]}"})
    changes.sort(key=lambda c: (c["date"], c["text"]), reverse=True)
    seen: set[tuple[str, str]] = set()
    out = []
    for c in changes:
        k = (c["date"], c["text"])
        if k not in seen:
            seen.add(k)
            out.append(c)
    return out[:80]


# ---------------------------------------------------------------- meta / snapshots


def meta_from_ledger(th: dict, as_of: date, prev_date: str | None) -> dict:
    rows, _ = mc.read_ledger()
    saves = [str(r["date"]) for r in rows if r.get("mode") == "save" and r.get("date")]
    unprocessed = [st["date"] for st in il.pending_dates()]
    last = max(saves) if saves else ""
    if not saves:
        log_warn("ledger has no save rows; lastTranscript empty (run ingest_ledger.py backfill --through DATE, or /dl-ingest)")
    return {
        "title": meta_title(),
        "engagementStart": th["engagementStart"],
        "totalWeeks": int(th["totalWeeks"]),
        "asOf": as_of.isoformat(),
        "lastTranscript": last,
        "unprocessedDays": unprocessed,
        "staleAfterBusinessDays": int(th["staleAfterBusinessDays"]),
        "clientWaitingAfterBusinessDays": int(th["clientWaitingAfterBusinessDays"]),
        "internalSide": mc.side_internal(),
        "clientSide": mc.side_client(),
        "clientName": mc.client_name(),
        "highRiskMinProduct": int(th["highRiskMinProduct"]),
        "dataFreshnessBusinessDays": int(th["dataFreshnessBusinessDays"]),
        "previousSnapshotDate": prev_date,
        "sample": False,
    }


def snapshot_files() -> list[tuple[str, Path]]:
    if not SNAP_DIR.is_dir():
        return []
    out = []
    for p in SNAP_DIR.glob("status.weekly.*.json"):
        m = re.fullmatch(r"status\.weekly\.(\d{4}-\d{2}-\d{2})\.json", p.name)
        if m:
            out.append((m.group(1), p))
    return sorted(out)


def load_previous(as_of: date) -> tuple[dict | None, str | None]:
    """Counts from the most recent snapshot strictly before as_of."""
    prior = [(d, p) for d, p in snapshot_files() if d < as_of.isoformat()]
    if not prior:
        return None, None
    d, p = prior[-1]
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        counts = data.get("counts") or compute_counts(data)
    except (json.JSONDecodeError, KeyError):
        log_warn(f"unreadable snapshot {p.name}; ignoring for week-on-week")
        return None, None
    return {k: int(counts.get(k, 0)) for k in PREVIOUS_KEYS}, d


def action_open(a: dict) -> bool:
    return not mc.is_closed(a.get("status", ""))


def raid_open(r: dict) -> bool:
    return not mc.is_closed(r.get("status", ""))


def compute_counts(payload: dict) -> dict:
    meta = payload["meta"]
    as_of = date.fromisoformat(meta["asOf"])
    threshold = int(meta.get("highRiskMinProduct", 6))
    actions = payload["actions"]
    raid = payload["raid"]
    overdue = sum(1 for a in actions if action_open(a) and a.get("due") and date.fromisoformat(a["due"]) < as_of)
    high = sum(
        1 for r in raid
        if r.get("type") == "Risk" and raid_open(r) and r.get("p") and r.get("i") and r["p"] * r["i"] >= threshold
    )
    return {
        "wbsDone": sum(1 for w in payload["wbs"] if w.get("status") == "Done"),
        "actionsOpen": sum(1 for a in actions if action_open(a)),
        "actionsOverdue": overdue,
        "raidOpen": sum(1 for r in raid if raid_open(r)),
        "highRisks": high,
    }


def collect(as_of: date) -> tuple[dict, Skips, dict]:
    th = mc.load_thresholds()
    skips = Skips()
    wbs = parse_wbs(th, skips)
    actions = parse_actions(th, skips)
    raid = parse_raid(th, skips)
    decisions = parse_decisions(th)
    changes = parse_changes(th, as_of, actions)
    previous, prev_date = load_previous(as_of)
    payload = {
        "meta": meta_from_ledger(th, as_of, prev_date),
        "previous": previous,
        "wbs": wbs,
        "actions": actions,
        "raid": raid,
        "decisions": decisions,
        "changes": changes,
    }
    return payload, skips, th


# ---------------------------------------------------------------- validation / output


def validate_payload(data: dict) -> list[str]:
    errors: list[str] = []
    missing = TOP_LEVEL_KEYS - set(data)
    if missing:
        errors.append(f"missing top-level keys: {sorted(missing)}")
    meta = data.get("meta")
    if not isinstance(meta, dict):
        errors.append("meta must be an object")
    else:
        mm = META_KEYS - set(meta)
        if mm:
            errors.append(f"meta missing keys: {sorted(mm)}")
        if meta.get("sample") is not False:
            errors.append("meta.sample must be false")
    prev = data.get("previous")
    if prev is not None:
        if not isinstance(prev, dict):
            errors.append("previous must be an object or null")
        else:
            pm = PREVIOUS_KEYS - set(prev)
            if pm:
                errors.append(f"previous missing keys: {sorted(pm)}")

    def check(name: str, rows: object, required: frozenset[str], key: str = "id") -> None:
        if not isinstance(rows, list):
            errors.append(f"{name} must be an array")
            return
        for i, row in enumerate(rows):
            if not isinstance(row, dict):
                errors.append(f"{name}[{i}] must be an object")
                continue
            miss = required - set(row)
            if miss:
                errors.append(f"{name}[{i}] ({row.get(key, i)}) missing: {sorted(miss)}")

    check("wbs", data.get("wbs"), WBS_KEYS)
    check("actions", data.get("actions"), ACTION_KEYS)
    check("raid", data.get("raid"), RAID_KEYS)
    check("decisions", data.get("decisions"), DECISION_KEYS)
    check("changes", data.get("changes"), CHANGE_KEYS, key="date")
    return errors


def resolve_template() -> Path:
    for p in (ROOT / mc.path_rel("dashboardTemplate"), Path(__file__).resolve().parent.parent / "templates" / "weekly-dashboard-template.html"):
        if p.is_file():
            return p
    raise FileNotFoundError("weekly-dashboard-template.html not found (workspace paths.dashboardTemplate or core/templates/)")


def embed_html(payload: dict) -> str:
    path = resolve_template()
    template = path.read_text(encoding="utf-8")
    if not DATA_BLOCK_RE.search(template):
        raise ValueError(f"template missing DATA_START/DATA_END markers: {path}")
    block = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    return DATA_BLOCK_RE.sub(lambda m: m.group(1) + block + m.group(3), template, count=1)


def synced_folder_reason() -> str | None:
    low = str(DASH.resolve()).lower()
    for marker in SYNCED_MARKERS:
        if marker in low:
            return f"path contains '{marker}'"
    import os
    for var in ("OneDrive", "OneDriveCommercial", "OneDriveConsumer"):
        base = os.environ.get(var)
        if base and low.startswith(str(Path(base).resolve()).lower()):
            return f"path is under %{var}%"
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the internal weekly working dashboard (script only, no model).")
    ap.add_argument("--as-of", metavar="YYYY-MM-DD", help="As-of date (default: today)")
    ap.add_argument("--check", action="store_true", help="Parse and validate only; write nothing")
    ap.add_argument("--allow-synced", action="store_true", help="Override the synced-folder guard (not recommended)")
    args = ap.parse_args()

    try:
        as_of = date.fromisoformat(args.as_of) if args.as_of else date.today()
    except ValueError:
        print("Invalid --as-of; use YYYY-MM-DD", file=sys.stderr)
        return 1

    reason = synced_folder_reason()
    if reason and not args.check and not args.allow_synced:
        print(
            f"build_dashboard: refusing to write dashboard/ ({reason}). dashboard/ must stay on a local, "
            "non-synced path. Use --allow-synced to override.",
            file=sys.stderr,
        )
        return 1

    payload, skips, _ = collect(as_of)
    errors = validate_payload(payload)
    if errors:
        for e in errors:
            print(f"build_dashboard: error: {e}", file=sys.stderr)
        return 1

    print(
        f"Parsed wbs={len(payload['wbs'])} actions={len(payload['actions'])} raid={len(payload['raid'])} "
        f"decisions={len(payload['decisions'])} changes={len(payload['changes'])}; "
        f"skipped rows={len(skips.rows)}, defaulted fields={len(skips.fields)}"
    )
    if args.check:
        return 0

    DASH.mkdir(parents=True, exist_ok=True)
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    html_path = DASH / HTML_NAME
    html_path.write_text(embed_html(payload), encoding="utf-8")

    counts = compute_counts(payload)
    snap = dict(payload)
    snap["counts"] = counts
    snap_path = SNAP_DIR / f"status.weekly.{as_of.isoformat()}.json"
    snap_path.write_text(json.dumps(snap, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    POINTER.write_text(
        json.dumps({"snapshotDate": as_of.isoformat(), **counts}, indent=2) + "\n", encoding="utf-8"
    )

    print(f"Wrote {html_path.relative_to(ROOT).as_posix()}")
    print(f"Wrote {snap_path.relative_to(ROOT).as_posix()}")
    print(f"Wrote {POINTER.relative_to(ROOT).as_posix()}")
    pd = payload["meta"]["previousSnapshotDate"]
    print(f"Week-on-week compares to snapshot: {pd or 'none (first snapshot)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
