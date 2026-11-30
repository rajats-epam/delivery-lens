#!/usr/bin/env python3
"""Seed the baseline WBS from a SoW or plan. The model proposes; this script extracts text and validates and writes.

Usage:
  seed_baseline.py extract FILE [--max-chars N]      print the document as plain text (.docx .xlsx .csv .md .txt)
  seed_baseline.py apply PROPOSAL.json [--apply] [--force]

PROPOSAL.json (written by the agent AFTER the delivery manager approved the rows):
  {"rows": [{"Work item": "...", "Workstream": "...", "Owner": "Alex", "Plan week": "W1-W2",
             "Start": "12 Oct", "End": "23 Oct", "Dependency": "...", "Notes": "...", "ID": "WS1.1"}],
   "weekTitles": {"1": "Mobilise", "2": "Build"}}
Rules: status is always Not started; Last updated = the engagement start date; blank owner becomes Unowned;
ids are generated per workstream when missing; plan weeks must fall inside calendar.totalWeeks.
Without --apply nothing is written. Refuses to overwrite a WBS that already has work items unless --force.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dl_common as mc  # noqa: E402
import dl_formats as fm  # noqa: E402

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
TEXT_SUFFIXES = {".md", ".txt", ".markdown"}


def docx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    body = root.find(W + "body")
    out: list[str] = []

    def para(p) -> str:
        return "".join(t.text or "" for t in p.iter(W + "t")).strip()

    for el in body:
        if el.tag == W + "p":
            t = para(el)
            style = el.find(f"{W}pPr/{W}pStyle")
            if t and style is not None and (style.get(W + "val") or "").lower().startswith("heading"):
                t = "## " + t
            if t:
                out.append(t)
        elif el.tag == W + "tbl":
            for tr in el.iter(W + "tr"):
                cells = [" ".join(para(p) for p in tc.iter(W + "p")).strip() for tc in tr.findall(W + "tc")]
                if any(cells):
                    out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def xlsx_text(path: Path) -> str:
    try:
        import openpyxl
    except ImportError:
        raise ValueError("Excel files need: pip install openpyxl") from None
    wb = openpyxl.load_workbook(path, data_only=True)
    out = []
    for ws in wb.worksheets:
        out.append(f"## Sheet: {ws.title}")
        for row in ws.iter_rows(values_only=True):
            if any(v not in (None, "") for v in row):
                out.append("| " + " | ".join("" if v is None else str(v) for v in row) + " |")
    return "\n".join(out)


def extract(path: Path) -> str:
    suf = path.suffix.lower()
    if suf == ".docx":
        return docx_text(path)
    if suf in (".xlsx", ".xlsm"):
        return xlsx_text(path)
    if suf == ".csv" or suf in TEXT_SUFFIXES:
        return path.read_text(encoding="utf-8-sig", errors="replace")
    if suf == ".pdf":
        raise ValueError("PDF is not supported: export the SoW to Word or text, or paste the relevant sections")
    raise ValueError(f"unsupported file type {suf!r} (supported: .docx .xlsx .csv .md .txt)")


def validate_proposal(p: dict) -> tuple[list[dict], list[str], list[str]]:
    th = mc.load_thresholds()
    total = int(th["totalWeeks"])
    start = th["engagementStartDate"]
    errs: list[str] = []
    warns: list[str] = []
    rows: list[dict] = []
    if not p.get("rows"):
        return [], ["proposal has no rows"], warns
    for n, r in enumerate(p["rows"], 1):
        row = {f: str(r.get(f, "") or "").strip() for f in fm.CANON["wbs"]["fields"]}
        if not row["Work item"]:
            errs.append(f"row {n}: Work item is required")
            continue
        if row["ID"] and not re.fullmatch(fm.CANON["wbs"]["idPattern"], row["ID"]):
            errs.append(f"row {n}: ID {row['ID']!r} must look like WS1.1")
        row["Status"] = "Not started"
        row["x of y"] = row["x of y"] or "—"
        row["Last updated"] = mc.fmt_dd_mon(start)
        row["Owner"] = row["Owner"] or "Unowned"
        row["Evidence"] = row["Evidence"] or "—"
        row["Dependency"] = row["Dependency"] or "—"
        row["Notes"] = row["Notes"] or "—"
        row["Workstream"] = row["Workstream"] or "—"
        weeks = mc.parse_plan_weeks(row["Plan week"]) if row["Plan week"] else None
        if row["Plan week"] and not weeks:
            warns.append(f"row {n} ({row['Work item'][:30]}): Plan week {row['Plan week']!r} is not W<n> or W<n>-W<m>")
        elif weeks and not (1 <= weeks[0] and weeks[1] <= total):
            errs.append(f"row {n} ({row['Work item'][:30]}): Plan week {row['Plan week']!r} is outside weeks 1 to {total}")
        if not row["Plan week"]:
            row["Plan week"] = "—"
            warns.append(f"row {n} ({row['Work item'][:30]}): no Plan week; the dashboard cannot place it")
        for f in ("Start", "End"):
            if row[f] and not mc.is_no_value(row[f]) and mc.parse_date(row[f], start, search=False) is None:
                warns.append(f"row {n}: {f} {row[f]!r} is not a date (DD Mon); kept as written")
            row[f] = row[f] or ("—" if f == "Start" else "TBD")
        if not str(r.get("Owner") or "").strip():
            warns.append(f"row {n} ({row['Work item'][:30]}): no owner stated; set to Unowned")
        rows.append(row)
    ids = [r["ID"] for r in rows if r["ID"]]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        errs.append(f"duplicate ids in the proposal: {sorted(dup)}")
    fm._assign_ids("wbs", rows, "ID", set(ids))
    return rows, errs, warns


def apply_proposal(path: str, apply: bool, force: bool) -> int:
    p = json.loads(Path(path).read_text(encoding="utf-8"))
    rows, errs, warns = validate_proposal(p)
    for w in warns:
        print(f"WARN  {w}")
    for e in errs:
        print(f"ERROR {e}")
    if errs:
        return 1
    wbs_path = mc.ROOT / mc.path_rel("wbsWorking")
    if not wbs_path.is_file():
        print(f"ERROR {wbs_path.relative_to(mc.ROOT)} not found: run setup first")
        return 1
    backend = fm.canonical_backend("wbs")
    existing = backend.read().rows
    if existing and not force:
        print(f"ERROR the WBS already has {len(existing)} work item(s); refusing to overwrite (use --force, or edit by ingest)")
        return 1
    print(f"{len(rows)} work item(s) validated" + ("" if apply else " (dry-run: nothing written)"))
    for r in rows:
        print(f"  {r['ID']:7} {r['Plan week']:8} {r['Owner']:10} {r['Work item']}")
    if not apply:
        return 0
    if existing and force:
        text = wbs_path.read_text(encoding="utf-8").splitlines()
        h, end = backend._locate(text)
        text[h + 2:end] = []
        wbs_path.write_text("\n".join(text) + "\n", encoding="utf-8")
    backend.write({}, rows, [])
    titles = p.get("weekTitles") or {}
    if titles:
        txt = wbs_path.read_text(encoding="utf-8").splitlines()
        for i, ln in enumerate(txt):
            m = re.match(r"\|\s*W(\d+)\s*\|\s*—\s*\|", ln)
            if m and m.group(1) in titles:
                txt[i] = re.sub(r"^\|\s*W(\d+)\s*\|\s*—\s*\|", f"| W{m.group(1)} | {titles[m.group(1)]} |", ln, count=1)
        wbs_path.write_text("\n".join(txt) + "\n", encoding="utf-8")
    base = mc.ROOT / mc.path_rel("wbsBaseline")
    base.write_text("# WBS baseline (frozen)\n\nSeeded from the approved plan. Do not edit without a DEC- decision.\n\n"
                    + fm._md_table(fm.CANON["wbs"]["fields"], rows), encoding="utf-8")
    print(f"wrote {wbs_path.relative_to(mc.ROOT)} and {base.relative_to(mc.ROOT)}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract"); e.add_argument("file"); e.add_argument("--max-chars", type=int, default=60000)
    a = sub.add_parser("apply"); a.add_argument("proposal"); a.add_argument("--apply", action="store_true"); a.add_argument("--force", action="store_true")
    args = ap.parse_args()
    try:
        if args.cmd == "extract":
            text = extract(Path(args.file))
            if len(text) > args.max_chars:
                print(text[: args.max_chars])
                print(f"\n[truncated at {args.max_chars} characters of {len(text)}; read the rest in parts or narrow the document]")
            else:
                print(text)
            return 0
        return apply_proposal(args.proposal, args.apply, args.force)
    except (ValueError, FileNotFoundError, zipfile.BadZipFile, KeyError) as ex:
        print(f"ERROR {ex}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
