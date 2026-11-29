#!/usr/bin/env python3
"""Monthly archive of closed rows (plan D10 / Phase 2.6). Dry-run unless --apply. No model calls.

Moves rows out of the living files so daily steps stay small; daily steps never load the archive.
  logs/actions.md      Done/Dropped rows with a parseable Closed date on or before the month end
                       -> archive/logs/actions-YYYY-MM.md
  logs/raid.md         Done/Closed/Dropped rows in Risks/Assumptions/Issues/Dependencies
                       (RAID has no closed date, so the cutoff is the run itself)
                       -> archive/logs/raid-YYYY-MM.md
  logs/unconfirmed.md  Accepted/Dropped rows -> archive/logs/unconfirmed-YYYY-MM.md
WBS rows are NOT archived: Done items stay visible to the dashboard (counts, timeline).
The validator reads archive IDs so closed IDs are never reused and references still resolve.

Usage: python scripts/archive_closed.py [--month YYYY-MM] [--apply]
"""

from __future__ import annotations

import argparse
import calendar
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dl_common as mc  # noqa: E402

ROOT = mc.ROOT
ES = mc.load_thresholds()["engagementStartDate"]
ARCHIVE = ROOT / mc.path_rel("archiveDir") / "logs"


def find_tables(lines: list[str]) -> list[tuple[int, int, list[str]]]:
    out = []
    i = 0
    while i < len(lines) - 1:
        if lines[i].strip().startswith("|") and re.match(r"^\|?\s*:?-{2,}", lines[i + 1].strip()):
            headers = mc.split_row(lines[i])
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                j += 1
            out.append((i, j, headers))
            i = j
        else:
            i += 1
    return out


def archive_table(lines: list[str], hi: int, end: int, headers: list[str], pick) -> list[str]:
    """Remove picked body lines in place (returns the removed raw lines)."""
    removed, kept = [], []
    for ln in lines[hi + 2 : end]:
        row = dict(zip(headers, mc.split_row(ln)))
        (removed if pick(row) else kept).append(ln)
    lines[hi + 2 : end] = kept
    return removed


def write_archive(name: str, title: str, headers: list[str], rows: list[str], apply: bool) -> None:
    path = ARCHIVE / name
    if not apply:
        return
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        existing = path.read_text(encoding="utf-8").rstrip("\n").splitlines()
        text = "\n".join(existing + rows) + "\n"
    else:
        head = [f"# {title}", "", "Archived by `scripts/archive_closed.py`. Not loaded by daily ingest steps.", ""]
        head += ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
        text = "\n".join(head + rows) + "\n"
    path.write_text(text, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    today = date.today()
    prev = date(today.year - 1, 12, 1) if today.month == 1 else date(today.year, today.month - 1, 1)
    ap.add_argument("--month", default=f"{prev.year}-{prev.month:02d}", help="YYYY-MM (default: previous month)")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    y, m = (int(x) for x in args.month.split("-"))
    month_end = date(y, m, calendar.monthrange(y, m)[1])
    total = 0

    # actions
    path = ROOT / mc.path_rel("actions")
    lines = path.read_text(encoding="utf-8").splitlines()
    tables = find_tables(lines)
    if tables:
        hi, end, headers = tables[0]

        def pick_action(r: dict) -> bool:
            if r.get("Status") not in ("Done", "Dropped"):
                return False
            closed = mc.parse_date(r.get("Closed"), ES)
            return closed is not None and closed <= month_end

        removed = archive_table(lines, hi, end, headers, pick_action)
        print(f"actions: {len(removed)} row(s) to archive")
        total += len(removed)
        if removed and args.apply:
            write_archive(f"actions-{args.month}.md", f"Archived actions ({args.month})", headers, removed, True)
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # raid
    path = ROOT / mc.path_rel("raid")
    lines = path.read_text(encoding="utf-8").splitlines()
    per_section: dict[str, tuple[list[str], list[str]]] = {}
    for sec in ("Risks", "Assumptions", "Issues", "Dependencies"):
        idx = next((n for n, ln in enumerate(lines) if re.match(rf"^##\s+{sec}\s*$", ln)), None)
        if idx is None:
            continue
        t = next((t for t in find_tables(lines) if t[0] > idx), None)
        if not t:
            continue
        hi, end, headers = t
        removed = archive_table(lines, hi, end, headers, lambda r: mc.is_closed(r.get("Status", "")))
        if removed:
            per_section[sec] = (headers, removed)
    n_removed = sum(len(v[1]) for v in per_section.values())
    print(f"raid: {n_removed} row(s) to archive")
    total += n_removed
    if n_removed and args.apply:
        ARCHIVE.mkdir(parents=True, exist_ok=True)
        apath = ARCHIVE / f"raid-{args.month}.md"
        out = [f"# Archived RAID rows ({args.month})", "", "Archived by `scripts/archive_closed.py`. Not loaded by daily ingest steps.", ""]
        if apath.is_file():
            out = apath.read_text(encoding="utf-8").rstrip("\n").splitlines() + [""]
        for sec, (headers, rows) in per_section.items():
            out += [f"## {sec}", "", "| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)] + rows + [""]
        apath.write_text("\n".join(out).rstrip("\n") + "\n", encoding="utf-8")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # unconfirmed
    path = ROOT / mc.path_rel("unconfirmed")
    lines = path.read_text(encoding="utf-8").splitlines()
    tables = find_tables(lines)
    if tables:
        hi, end, headers = tables[0]
        removed = archive_table(lines, hi, end, headers, lambda r: r.get("Status") in ("Accepted", "Dropped"))
        print(f"unconfirmed: {len(removed)} row(s) to archive")
        total += len(removed)
        if removed and args.apply:
            write_archive(f"unconfirmed-{args.month}.md", f"Archived unconfirmed ({args.month})", headers, removed, True)
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(("Applied." if args.apply else "Dry-run only (pass --apply to move rows)."), f"Total rows: {total}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
