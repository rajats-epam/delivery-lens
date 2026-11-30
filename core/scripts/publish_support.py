#!/usr/bin/env python3
"""Publish support. No model calls.

  preflight --target weekly|dashboard [--as-of D]   unprocessed meeting records, missing days, stale evidence
  client-pack [--as-of D]                           mechanical audience filter: ONLY client-safe inputs for the client report
  check-report REPORT [--pptx PPTX] [--as-of D]     heading lock, fit rules, leak check vs internal rows, claim words

The client weekly report is drafted by the model from `client-pack` output only (never from the raw
logs), so `audience: internal` rows cannot reach the report by construction. `check-report`
is the second line of defence (planted-row red-team test: scripts/test_publish_safety.py).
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
import validate_ingest as vi  # noqa: E402

ROOT = mc.ROOT
TH = mc.load_thresholds()
ES = TH["engagementStartDate"]

RAID_SECTIONS = (
    ("Risks", "Risk", "Risk"),
    ("Assumptions", "Assumption", "Assumption"),
    ("Issues", "Issue", "Issue"),
    ("Dependencies", "Dependency", "Dependency"),
)

# ---------------------------------------------------------------- windows


def friday_of(d: date) -> date:
    """Friday of the status week containing d (Sat/Sun -> the Friday just passed)."""
    monday = mc.week_monday(d)
    return monday + timedelta(days=4)


def windows(as_of: date) -> tuple[date, date, date, date]:
    fri = friday_of(as_of)
    mon = fri - timedelta(days=4)
    return mon, fri, mon + timedelta(days=7), fri + timedelta(days=7)


def span(a: date, b: date) -> str:
    if a.month == b.month:
        return f"{a.day}–{b.day} {b.strftime('%b')}"
    return f"{a.day} {a.strftime('%b')}–{b.day} {b.strftime('%b')}"


# ---------------------------------------------------------------- rows


def load_rows() -> dict:
    actions = mc.clean_rows(mc.parse_tables_from(mc.read_text(mc.path_rel("actions")))[0]) if mc.read_text(mc.path_rel("actions")) else []
    raid_text = mc.read_text(mc.path_rel("raid"))
    raid: list[dict] = []
    for sec, rtype, title_col in RAID_SECTIONS:
        for r in mc.clean_rows(mc.section_table(raid_text, sec)):
            r = dict(r)
            r["_type"] = rtype
            r["_text"] = r.get(title_col, "")
            raid.append(r)
    decisions = mc.clean_rows(mc.section_table(raid_text, "Decisions"))
    wbs = mc.clean_rows(mc.section_table(mc.read_text(mc.path_rel("wbsWorking")), "Work items"))
    return {"actions": actions, "raid": raid, "decisions": decisions, "wbs": wbs}


def clean(s: str) -> str:
    return re.sub(r"\*\*", "", s or "").strip()


def last_ingested() -> str:
    rows, _ = mc.read_ledger()
    saves = [str(r["date"]) for r in rows if r.get("mode") == "save" and r.get("date")]
    return max(saves) if saves else "n/a"


def previous_report_rag(before: date) -> tuple[str | None, dict]:
    best: tuple[str, Path] | None = None
    suffix = re.escape(mc.cfg()["report"]["fileSuffix"])
    for p in (ROOT / mc.path_rel("reportsWeekly")).glob(f"*-{mc.cfg()['report']['fileSuffix']}.md"):
        m = re.match(rf"(\d{{4}}-\d{{2}}-\d{{2}})-{suffix}\.md$", p.name)
        if m and m.group(1) < before.isoformat():
            if best is None or m.group(1) > best[0]:
                best = (m.group(1), p)
    if not best:
        return None, {}
    rag = {}
    for line in best[1].read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*(Overall|Scope|Schedule)\s*:\s*(\w+)", line)
        if m:
            rag[m.group(1)] = m.group(2)
    return best[0], rag


# ---------------------------------------------------------------- client pack


def client_pack(as_of: date) -> str:
    mon, fri, nmon, nfri = windows(as_of)
    data = load_rows()
    out: list[str] = []
    w = out.append

    w(f"# Client pack for the {mc.client_name()} weekly status — week {span(mon, fri)} {fri.year}")
    w("")
    w("Mechanically filtered by `scripts/publish_support.py client-pack`. Contains ONLY `audience: client` actions/RAID/decisions")
    w("plus WBS facts (item, status, x of y, evidence). Draft the report from this pack alone. Do not read the raw logs.")
    w("")
    w(f"- Report date (Friday): {fri.isoformat()}")
    w(f"- Accomplishment window: {mon.isoformat()} to {fri.isoformat()} (heading text: `{span(mon, fri)}`)")
    w(f"- Next-week window: {nmon.isoformat()} to {nfri.isoformat()} (heading text: `{span(nmon, nfri)}`)")
    w(f"- Data as of: {as_of.isoformat()}")
    w(f"- Last transcript ingested: {last_ingested()}")
    prev_d, prev_rag = previous_report_rag(fri)
    if prev_d:
        w(f"- Previous report ({prev_d}) RAG: " + ", ".join(f"{k} {v}" for k, v in prev_rag.items()))
    w("")

    # client actions
    client_actions = [r for r in data["actions"] if r.get("Audience") == "client"]
    open_a = [r for r in client_actions if r.get("Status") in ("Open", "In progress")]
    closed_a = []
    for r in client_actions:
        if r.get("Status") == "Done":
            c = mc.parse_date(r.get("Closed"), ES)
            if c and mon <= c <= fri:
                closed_a.append(r)
    w("## Client actions — open")
    w("")
    if open_a:
        w("| ID | Action | Owner | Side | Due | WBS |")
        w("|---|---|---|---|---|---|")
        for r in open_a:
            w(f"| {r['ID']} | {clean(r.get('Action'))} | {r.get('Owner')} | {r.get('Side')} | {r.get('Due')} | {r.get('WBS')} |")
    else:
        w("_None tagged `client`._")
    w("")
    w("## Client actions — closed this week")
    w("")
    if closed_a:
        for r in closed_a:
            w(f"- {r['ID']}: {clean(r.get('Action'))} (closed {r.get('Closed')})")
    else:
        w("_None._")
    w("")

    # client RAID
    client_raid = [r for r in data["raid"] if r.get("Audience") == "client" and not mc.is_closed(r.get("Status", ""))]
    w("## Client RAID — open")
    w("")
    if client_raid:
        w("| ID | Type | Item | Owner | Side | Needed by / due | Status |")
        w("|---|---|---|---|---|---|---|")
        for r in client_raid:
            due = r.get("Needed by") or r.get("Validate by") or "—"
            w(f"| {r['ID']} | {r['_type']} | {clean(r['_text'])} | {r.get('Owner')} | {r.get('Side')} | {due} | {r.get('Status')} |")
    else:
        w("_None tagged `client`._")
    w("")

    # client decisions in window
    cd = []
    for r in data["decisions"]:
        if r.get("Audience") != "client":
            continue
        d = mc.parse_date(r.get("Date"), ES)
        if r.get("Status") == "Open" or (d and mon <= d <= fri):
            cd.append(r)
    w("## Client decisions (this week or open)")
    w("")
    if cd:
        for r in cd:
            w(f"- {r['ID']} [{r.get('Status')}]: {clean(r.get('Decision'))} ({r.get('Date')})")
    else:
        w("_None tagged `client`._")
    w("")

    # WBS facts
    def strip_ids(s: str) -> str:
        # WBS rows carry no audience tag: drop internal log IDs (DEC-/ACT-/...) from free text
        s = re.sub(r"\b(?:ACT|DEC|DEP|UNC)-\d{3}\b|\b[RAI]-\d{3}\b", "", clean(s))
        return re.sub(r"\s{2,}", " ", s).strip(" ;,") or "—"

    def wbs_row(r: dict) -> str:
        return f"| {r['ID']} | {strip_ids(r.get('Work item'))} | {r.get('Workstream')} | {r.get('Status')} | {r.get('x of y')} | {strip_ids(r.get('Evidence'))} | {r.get('Plan week')} | {r.get('End')} |"

    wbs_head = "| ID | Work item | Workstream | Status | x of y | Evidence | Plan week | End |\n|---|---|---|---|---|---|---|---|"
    this_week, next_week = [], []
    for r in data["wbs"]:
        upd = mc.parse_date(r.get("Last updated"), ES, search=False)
        if upd and mon <= upd <= fri:
            this_week.append(r)
        status = r.get("Status")
        weeks = mc.parse_plan_weeks(r.get("Plan week", ""))
        nweek = (nmon - ES).days // 7 + 1
        cweek = (mon - ES).days // 7 + 1
        end = mc.parse_date(r.get("End"), ES, search=False)
        if status in ("In progress", "Planned", "Not started", "To confirm", "Blocked"):
            covers = weeks and weeks[0] <= nweek <= weeks[1]
            ends_soon = end and nmon <= end <= nfri
            if covers or ends_soon or (weeks and weeks[1] == cweek):
                next_week.append(r)
    w("## WBS — updated this week (use Evidence; Done only where Status is Done and Evidence is stated)")
    w("")
    w(wbs_head)
    for r in this_week:
        w(wbs_row(r))
    if not this_week:
        w("| _none_ | | | | | | | |")
    w("")
    w("## WBS — in progress / planned for next week")
    w("")
    w(wbs_head)
    for r in next_week:
        w(wbs_row(r))
    if not next_week:
        w("| _none_ | | | | | | | |")
    w("")

    # RAG signals (counts only; no internal text)
    slipped = 0
    for r in data["wbs"]:
        if r.get("Status") == "Done":
            continue
        weeks = mc.parse_plan_weeks(r.get("Plan week", ""))
        end = mc.parse_date(r.get("End"), ES, search=False)
        if weeks and end and end > ES + timedelta(days=weeks[1] * 7 - 1):
            slipped += 1
    client_overdue = 0
    for r in client_raid:
        if r["_type"] == "Dependency" and r.get("Side") == mc.side_client():
            nb = mc.parse_date(r.get("Needed by"), ES)
            if nb and nb < as_of:
                client_overdue += 1
    open_client_deps = sum(1 for r in client_raid if r["_type"] == "Dependency" and r.get("Side") == mc.side_client())
    w("## RAG signals (mechanical, counts only)")
    w("")
    w(f"- WBS items with planned end after their baseline week: {slipped}")
    w(f"- Open `client` dependencies on the client side: {open_client_deps}; of which overdue by Needed-by date: {client_overdue}")
    w("- Apply the RAG guidance in the weekly status template (plan/formats/weekly-status-template.md); unknown access/dependency status → \"To confirm\".")
    w("")
    return "\n".join(out)


# ---------------------------------------------------------------- report checks


def norm_words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower().replace("’", "'"))


def shingles(words: list[str], n: int = 6) -> set[str]:
    return {" ".join(words[i : i + n]) for i in range(max(0, len(words) - n + 1))}


def internal_fingerprints(data: dict) -> list[tuple[str, str, set[str]]]:
    """(id, kind, shingles) for every internal action / RAID / decision row."""
    out = []
    for r in data["actions"]:
        if r.get("Audience") == "internal":
            out.append((r["ID"], "action", shingles(norm_words(clean(r.get("Action"))))))
    for r in data["raid"]:
        if r.get("Audience") == "internal":
            out.append((r["ID"], r["_type"].lower(), shingles(norm_words(clean(r["_text"])))))
    for r in data["decisions"]:
        if r.get("Audience") == "internal":
            out.append((r["ID"], "decision", shingles(norm_words(clean(r.get("Decision"))))))
    return out


def leak_check(text: str, data: dict | None = None) -> list[str]:
    data = data or load_rows()
    problems: list[str] = []
    words = norm_words(text)
    report_sh = shingles(words)
    ids_in_text = set(re.findall(r"\b(?:ACT|DEC|DEP|UNC)-\d{3}\b|\b[RAI]-\d{3}\b", text))
    for rid, kind, sh in internal_fingerprints(data):
        if rid in ids_in_text:
            problems.append(f"internal {kind} ID {rid} appears in the report")
        hit = sh & report_sh
        if hit:
            problems.append(f"internal {kind} {rid} text appears in the report: '{sorted(hit)[0]}…'")
    return problems


RAG_ORDER = {"red": 0, "amber": 1, "green": 2}
CLAIM_PATTERNS = [
    (re.compile(r"\b\d+\s*%"), "percentage claim (needs a stated measurement)"),
    (re.compile(r"\b(cycle[- ]time|productivity|cost[- ]saving|cheaper|faster than|x faster)\b", re.I), "productivity / cycle-time / cost claim"),
    (re.compile(r"\bproduction[- ]ready\b", re.I), "'production-ready' needs evidence"),
    (re.compile(r"\bblocked\b", re.I), "'blocked' — unknown access/dependency should be 'To confirm' unless a blocker is stated"),
]


def claim_patterns() -> list[tuple[re.Pattern, str]]:
    """Built-in claim checks plus the project's `claimsToAvoid` entries ({pattern, message})."""
    out = list(CLAIM_PATTERNS)
    for item in mc.cfg().get("claimsToAvoid") or []:
        out.append((re.compile(item["pattern"], re.I), item.get("message") or f"claim to avoid: {item['pattern']}"))
    return out


def dependency_prefix() -> str:
    """Lower-case start of the dependency heading, e.g. 'dependency on acme'."""
    title = mc.cfg()["report"]["dependencySectionTitle"].format(client=mc.client_name())
    return title.split("(")[0].strip().lower()


LEFT_RE = re.compile(r"^## Key accomplishments this week \(.+\)\s*$")
RIGHT_RE = re.compile(r"^## Planned for next week \(.+\)\s*$")


def parse_report_structure(text: str) -> dict:
    lines = text.splitlines()
    info: dict = {"title": None, "left": [], "right": [], "rag": {}, "meta": {}, "headings": []}
    section = None
    cur = None
    for ln in lines:
        s = ln.strip()
        if s.startswith("# ") and not s.startswith("## "):
            info["title"] = s
        if s.startswith("## "):
            info["headings"].append(s)
            if s == "## RAG":
                section = "rag"
            elif LEFT_RE.match(s):
                section = "left"
            elif RIGHT_RE.match(s):
                section = "right"
            else:
                section = None
            cur = None
            continue
        if s == "---":
            section = None
            continue
        m = re.match(r"(Report date|Data as of|Last transcript ingested)\s*:\s*(\S+)", s)
        if m:
            info["meta"][m.group(1)] = m.group(2)
        m2 = re.search(r"Last transcript ingested\s*:\s*(\S+)", s)
        if m2:
            info["meta"]["Last transcript ingested"] = m2.group(1)
        if section == "rag":
            m = re.match(r"(Overall|Scope|Schedule)\s*:\s*(\w+)", s)
            if m:
                info["rag"][m.group(1)] = m.group(2)
        elif section in ("left", "right"):
            if s.startswith("### "):
                cur = {"heading": s[4:].strip(), "bullets": []}
                info[section].append(cur)
            elif s.startswith(("- ", "* ")) and cur is not None:
                cur["bullets"].append(s[2:].strip())
    return info


def check_report(text: str, pptx_text: str | None = None) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    info = parse_report_structure(text)
    if not info["title"] or not info["title"].startswith("# Weekly status:"):
        errors.append("missing title '# Weekly status: <dd Mon> – <dd Mon yyyy>'")
    if "## RAG" not in info["headings"]:
        errors.append("locked heading missing: '## RAG'")
    if not any(LEFT_RE.match(h) for h in info["headings"]):
        errors.append("locked heading missing: '## Key accomplishments this week (<dates>)'")
    if not any(RIGHT_RE.match(h) for h in info["headings"]):
        errors.append("locked heading missing: '## Planned for next week (<dates>)'")
    for k in ("Overall", "Scope", "Schedule"):
        v = info["rag"].get(k)
        if v is None:
            errors.append(f"RAG {k} missing")
        elif v.lower() not in ("green", "amber", "red", "n"):
            errors.append(f"RAG {k} value {v!r} invalid (Green|Amber|Red|N/A)")
    for k in ("Report date", "Data as of", "Last transcript ingested"):
        if k not in info["meta"]:
            errors.append(f"meta line missing: {k}")
    li = info["meta"].get("Last transcript ingested")
    if li and li != last_ingested():
        warnings.append(f"'Last transcript ingested' {li} != ledger {last_ingested()}")
    rag = {k: v.lower() for k, v in info["rag"].items()}
    if all(k in rag and rag[k] in RAG_ORDER for k in ("Overall", "Scope", "Schedule")):
        if RAG_ORDER[rag["Overall"]] > max(RAG_ORDER[rag["Scope"]], RAG_ORDER[rag["Schedule"]]):
            warnings.append("Overall is greener than both Scope and Schedule — needs a stated reason")
    # fit
    if len(info["left"]) > 3:
        warnings.append(f"fit: {len(info['left'])} accomplishment headings (max 3)")
    right_main = [g for g in info["right"] if not g["heading"].lower().startswith(dependency_prefix())]
    if len(right_main) > 3:
        warnings.append(f"fit: {len(right_main)} planned headings excluding dependencies (max 3)")
    for col, groups in (("accomplishments", info["left"]), ("planned", info["right"])):
        for g in groups:
            if len(g["bullets"]) > 3:
                warnings.append(f"fit: '{g['heading']}' has {len(g['bullets'])} bullets (max 3)")
            for b in g["bullets"]:
                n = len(b.split())
                if n > 22:
                    warnings.append(f"fit: {col} bullet {n} words (aim <= ~18): {b[:50]}…")
            if g["heading"].lower().startswith(dependency_prefix()):
                for b in g["bullets"]:
                    if "eta" not in b.lower():
                        warnings.append(f"dependency without ETA or 'ETA not yet agreed': {b[:50]}…")
    # claims (only the slide-bound sections + whole file for safety)
    body = text.split("## RAG reasons")[0]
    for pat, why in claim_patterns():
        for m in pat.finditer(body):
            warnings.append(f"claim check: {why}: '{m.group(0)}'")
    # leak check (markdown and pptx)
    data = load_rows()
    for p in leak_check(text, data):
        errors.append("LEAK " + p)
    if pptx_text is not None:
        for p in leak_check(pptx_text, data):
            errors.append("LEAK (pptx) " + p)
        if "rag reasons" in pptx_text.lower():
            errors.append("LEAK (pptx) internal 'RAG reasons' text present on the slide")
    return errors, warnings


def pptx_text_of(path: Path) -> str:
    from pptx import Presentation

    prs = Presentation(str(path))
    chunks: list[str] = []

    def walk(shapes):
        for sh in shapes:
            if sh.shape_type == 6:
                walk(sh.shapes)
            elif sh.has_text_frame:
                chunks.append(sh.text_frame.text)

    for slide in prs.slides:
        walk(slide.shapes)
        if slide.has_notes_slide:
            chunks.append(slide.notes_slide.notes_text_frame.text)
    return "\n".join(chunks)


# ---------------------------------------------------------------- preflight


def preflight(target: str, as_of: date) -> int:
    warns: list[str] = []
    infos: list[str] = []
    pend = il.pending_dates()
    for st in pend:
        warns.append(f"unprocessed meeting record {st['date']} ({st['state']}) — run /dl-ingest {st['date']}")
    rows, _ = mc.read_ledger()
    saves = sorted({str(r["date"]) for r in rows if r.get("mode") == "save"})
    last = saves[-1] if saves else None
    loop = set(mc.transcript_dates())
    if last:
        d = date.fromisoformat(last)
        gap = mc.business_days_between(d, as_of)
        if gap >= int(TH["dataFreshnessBusinessDays"]):
            warns.append(f"stale evidence: last ingested meeting record {last} is {gap} working days before {as_of}")
        day = d + timedelta(days=1)
        while day <= as_of:
            if day.weekday() < 5 and day.isoformat() not in loop:
                warns.append(f"no meeting record for working day {day.isoformat()} (holiday, or missing?)")
            day += timedelta(days=1)
    else:
        warns.append("ledger has no save entries")
    rep, _ = vi.validate(as_of, None)
    if rep.errors:
        warns.append(f"validator reports {len(rep.errors)} error(s): run python scripts/validate_ingest.py")
    stale = [w for w in rep.warnings if w.startswith("[stale]")]
    if stale:
        warns.append(f"{len(stale)} WBS item(s) stale per threshold")
    if target == "weekly":
        pt = mc.read_text(mc.path_rel("progressTracks"))
        m = re.search(r"As of:\s*(\d{1,2} \w+ \d{4})", pt)
        pt_date = mc.parse_date(m.group(1), ES) if m else None
        if pt.strip() and last and (pt_date is None or pt_date.isoformat() < last):
            warns.append(f"progress-tracks.md as-of {pt_date} older than last ingest {last}: refresh it first (publish only)")
        data = load_rows()
        n_client_a = sum(1 for r in data["actions"] if r.get("Audience") == "client")
        n_client_r = sum(1 for r in data["raid"] if r.get("Audience") == "client")
        infos.append(f"client-tagged rows: {n_client_a} action(s), {n_client_r} RAID row(s)")
        if n_client_a + n_client_r == 0:
            warns.append("no `audience: client` rows: Miscellaneous and Dependency sections will be empty")
    else:
        reason = bd.synced_folder_reason()
        if reason:
            warns.append(f"{mc.path_rel('dashboardDir')}/ looks synced ({reason}) — the dashboard folder must stay local")
    mon, fri, _, _ = windows(as_of)
    infos.append(f"status week {mon}..{fri}")
    print(f"preflight ({target}) as-of {as_of}")
    for w in warns:
        print(f"WARN  {w}")
    for i in infos:
        print(f"info  {i}")
    print(f"{len(warns)} warning(s) (pre-flight never blocks; review before publishing)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("preflight")
    p1.add_argument("--target", choices=["weekly", "dashboard"], required=True)
    p1.add_argument("--as-of")
    p2 = sub.add_parser("client-pack")
    p2.add_argument("--as-of")
    p3 = sub.add_parser("check-report")
    p3.add_argument("report")
    p3.add_argument("--pptx")
    p3.add_argument("--as-of")
    args = ap.parse_args()
    as_of = date.fromisoformat(args.as_of) if getattr(args, "as_of", None) else date.today()
    if args.cmd == "preflight":
        return preflight(args.target, as_of)
    if args.cmd == "client-pack":
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        print(client_pack(as_of))
        return 0
    text = Path(args.report).read_text(encoding="utf-8")
    ptxt = pptx_text_of(Path(args.pptx)) if args.pptx else None
    errors, warnings = check_report(text, ptxt)
    for e in errors:
        print(f"ERROR {e}")
    for w in warnings:
        print(f"WARN  {w}")
    print(f"{len(errors)} error(s), {len(warnings)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
