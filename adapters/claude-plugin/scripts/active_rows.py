#!/usr/bin/env python3
"""Compact view of ACTIVE rows only, for ingest steps (plan 3e, 5b, 5c). No model calls.

Daily steps read the ingest summary plus these active rows, never the whole living files.
  python scripts/active_rows.py actions [--staging DATE]
  python scripts/active_rows.py raid    [--staging DATE]
  python scripts/active_rows.py wbs     [--staging DATE]
  python scripts/active_rows.py unconfirmed [--staging DATE]
  python scripts/active_rows.py next-ids [--staging DATE]     next free ID per prefix (living + archive)
Active = not Done/Closed/Dropped/Accepted (WBS: not Done). Text is truncated for token economy.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dl_common as mc  # noqa: E402
import validate_ingest as vi  # noqa: E402

ROOT = mc.ROOT


def trunc(s: str, n: int) -> str:
    s = re.sub(r"\*\*", "", s or "").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def actions() -> list[str]:
    _, rows = vi.table_with_headers(mc.read_text(mc.path_rel("actions")), None)
    out = ["ID | Owner | Side/Aud | Due | Status | WBS | Action"]
    for r in rows:
        if r.get("ID", "").startswith("ACT-") and not mc.is_closed(r.get("Status", "")):
            out.append(
                f"{r['ID']} | {r.get('Owner')} | {r.get('Side')}/{r.get('Audience')} | {r.get('Due')} | {r.get('Status')} | {r.get('WBS')} | {trunc(r.get('Action'), 90)}"
            )
    return out


def raid() -> list[str]:
    text = mc.read_text(mc.path_rel("raid"))
    out = ["ID | Owner | Side/Aud | Status | P/I | Text"]
    for sec in ("Risks", "Assumptions", "Issues", "Dependencies"):
        col = {"Risks": "Risk", "Assumptions": "Assumption", "Issues": "Issue", "Dependencies": "Dependency"}[sec]
        for r in mc.section_table(text, sec):
            if r.get("ID") and not mc.is_closed(r.get("Status", "")):
                pi = f"{r.get('P')}/{r.get('I')}" if sec == "Risks" else "-"
                out.append(f"{r['ID']} | {r.get('Owner')} | {r.get('Side')}/{r.get('Audience')} | {r.get('Status')} | {pi} | {trunc(r.get(col), 90)}")
    decs = [r for r in mc.section_table(text, "Decisions") if r.get("Status") == "Open"]
    last = mc.section_table(text, "Decisions")[-3:]
    out.append(f"-- open decisions: {len(decs)}; last IDs: {', '.join(r.get('ID', '') for r in last)}")
    for r in decs:
        out.append(f"{r['ID']} | {r.get('Decided by')} | -/{r.get('Audience')} | Open | - | {trunc(r.get('Decision'), 90)}")
    return out


def wbs() -> list[str]:
    rows = mc.section_table(mc.read_text(mc.path_rel("wbsWorking")), "Work items")
    out = ["ID | Owner | Plan | Start-End | Status | x of y | Updated | Work item"]
    for r in rows:
        if r.get("ID") and r.get("Status") != "Done":
            out.append(
                f"{r['ID']} | {r.get('Owner')} | {r.get('Plan week')} | {r.get('Start')}-{r.get('End')} | {r.get('Status')} | {r.get('x of y')} | {r.get('Last updated')} | {trunc(r.get('Work item'), 80)}"
            )
    return out


def unconfirmed() -> list[str]:
    _, rows = vi.table_with_headers(mc.read_text(mc.path_rel("unconfirmed")), None)
    out = ["ID | Status | Item"]
    for r in rows:
        if r.get("Status") == "Open":
            out.append(f"{r['ID']} | Open | {trunc(r.get('Item'), 100)}")
    return out


def next_ids() -> list[str]:
    ids = set()
    for rel in (mc.path_rel("actions"), mc.path_rel("raid"), mc.path_rel("unconfirmed"), mc.path_rel("wbsWorking")):
        ids.update(re.findall(r"^\|\s*((?:ACT|DEC|DEP|UNC)-\d{3}|[RAI]-\d{3}|WS\d+\.\d+)\s*\|", mc.read_text(rel), re.M))
    ids |= vi.archived_ids()
    out = []
    for prefix in ("ACT", "DEC", "DEP", "UNC", "R", "A", "I"):
        nums = [int(i.split("-")[1]) for i in ids if re.fullmatch(rf"{prefix}-\d{{3}}", i)]
        out.append(f"{prefix}: next {prefix}-{max(nums, default=0) + 1:03d}")
    ws = {}
    for i in ids:
        m = re.fullmatch(r"WS(\d+)\.(\d+)", i)
        if m:
            ws[int(m.group(1))] = max(ws.get(int(m.group(1)), 0), int(m.group(2)))
    out.append("WBS next per stream: " + ", ".join(f"WS{k}.{v + 1}" for k, v in sorted(ws.items())))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["actions", "raid", "wbs", "unconfirmed", "next-ids"])
    ap.add_argument("--staging", metavar="DATE")
    args = ap.parse_args()
    if args.staging:
        overlay = ROOT / mc.path_rel("stagingDir") / args.staging
        if not overlay.is_dir():
            print(f"error: {overlay} not found", file=sys.stderr)
            return 1
        mc.set_overlay(overlay)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    lines = {"actions": actions, "raid": raid, "wbs": wbs, "unconfirmed": unconfirmed, "next-ids": next_ids}[args.what]()
    print("\n".join(lines))
    print(f"({max(0, len(lines) - 1)} line(s))" if args.what != "next-ids" else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
