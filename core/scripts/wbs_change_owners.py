#!/usr/bin/env python3
"""Add Added on, Updated on, Delivery owner, End, Status, Follow-ups (plan 7.1 v6.4). No model calls.

  python scripts/wbs_change_owners.py fill  DATE [--live]    rewrite the staged file (default) or the live one
  python scripts/wbs_change_owners.py check DATE [--live]    report missing columns / blank / stale owner cells

Rules (plan 7.1 v6.4):
  Added on       = earliest of Start and first DD Mon: line in Notes on the WBS row.
  Updated on     = Last updated on the WBS row.
  Delivery owner = Owner cell, copied as written (`Unowned` if empty).
  End, Status    = from the same WBS row.
  Follow-ups     = open/in-progress actions (or Done on DATE) with WBS ref: `ACT-nnn (owner): short Action text`.
The dashboard reads only ID / Change / Why / From -> To, so it is unaffected.
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dl_common as mc  # noqa: E402

ROOT = mc.ROOT

TARGETS = {
    "Updated": ["ID", "Work item", "Added on", "Updated on", "Delivery owner", "End", "Status", "Change", "Follow-ups"],
    "Added": ["ID", "Work item", "Added on", "Updated on", "Delivery owner", "End", "Status", "Why", "Follow-ups"],
    "Status changes": ["ID", "Added on", "Updated on", "Delivery owner", "End", "From -> To", "Follow-ups"],
}
SEP = re.compile(r"^\|?\s*:?-{2,}")
FOLLOW_SNIP = 56


def _first_note_date(notes: str, es) -> date | None:
    found: list[date] = []
    for part in (notes or "").split("|"):
        part = part.strip()
        m = re.match(r"^(\d{1,2}\s+\w{3})\s*:", part)
        if m:
            d = mc.parse_date(m.group(1), es, search=False)
            if d:
                found.append(d)
    return min(found) if found else None


def _added_on(meta: dict[str, str], es) -> str:
    candidates: list[date] = []
    st = mc.parse_date(meta.get("Start"), es, search=False)
    if st:
        candidates.append(st)
    nd = _first_note_date(meta.get("Notes") or "", es)
    if nd:
        candidates.append(nd)
    if not candidates:
        return "—"
    return mc.fmt_dd_mon(min(candidates))


def _updated_on(meta: dict[str, str], es) -> str:
    raw = (meta.get("Last updated") or "").strip()
    if mc.is_no_value(raw):
        return "—"
    d = mc.parse_date(raw, es, search=False)
    return mc.fmt_dd_mon(d) if d else raw


def wbs_by_id() -> dict[str, dict[str, str]]:
    rows = mc.section_table(mc.read_text(mc.path_rel("wbsWorking")), "Work items")
    out: dict[str, dict[str, str]] = {}
    for r in rows:
        rid = (r.get("ID") or "").strip()
        if not rid:
            continue
        out[rid] = {
            "Owner": (r.get("Owner") or "").strip(),
            "End": (r.get("End") or "").strip(),
            "Status": (r.get("Status") or "").strip(),
            "Start": (r.get("Start") or "").strip(),
            "Notes": (r.get("Notes") or "").strip(),
            "Last updated": (r.get("Last updated") or "").strip(),
        }
    return out


def _owner_value(raw: str | None) -> str:
    raw = (raw or "").strip()
    return "Unowned" if mc.is_no_value(raw) else raw


def _field(raw: str | None) -> str:
    raw = (raw or "").strip()
    return "—" if mc.is_no_value(raw) else raw


def follow_ups(date_iso: str, es) -> dict[str, list[str]]:
    from datetime import date

    d = date.fromisoformat(date_iso)
    tables = mc.parse_tables_from(mc.read_text(mc.path_rel("actions")))
    rows = tables[0] if tables else []
    out: dict[str, list[str]] = {}
    for r in rows:
        w = (r.get("WBS") or "").strip()
        aid = (r.get("ID") or "").strip()
        if not aid or w in ("", "—", "-"):
            continue
        status = (r.get("Status") or "").strip()
        keep = status in ("Open", "In progress")
        if status == "Done":
            closed = mc.parse_date(r.get("Closed"), es)
            keep = closed == d
        if not keep:
            continue
        owner = (r.get("Owner") or "").strip() or "Unowned"
        action = (r.get("Action") or "").strip().replace("\n", " ")
        if len(action) > FOLLOW_SNIP:
            action = action[: FOLLOW_SNIP - 1].rstrip() + "…"
        for ref in re.split(r"\s*[,;/]\s*", w):
            if ref:
                out.setdefault(ref, []).append(f"{aid} ({owner}): {action}" if action else f"{aid} ({owner})")
    return out


def _cells(headers: list[str], line: str) -> dict[str, str]:
    return dict(zip(headers, mc.split_row(line)))


def _fmt(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _normalize_row(section: str, headers: list[str], row: dict[str, str]) -> dict[str, str]:
    """Map v6.1/v6.0 headers into v6.3 field names before fill."""
    hmap = {h.strip().lower(): h for h in headers}
    out = dict(row)
    if "delivery owner" not in {k.lower() for k in row} and "owner" in hmap:
        out["Delivery owner"] = row.get(hmap["owner"], "")
    if "follow-ups" not in {k.lower() for k in row} and "action owner" in hmap:
        out["Follow-ups"] = row.get(hmap["action owner"], "")
    # Legacy Evidence column: merge into Change if Change is thin and Evidence looks like a cite only
    if section == "Updated":
        ch = (out.get("Change") or out.get(hmap.get("change", "Change")) or "").strip()
        ev = (out.get("Evidence") or (hmap.get("evidence") and row.get(hmap["evidence"])) or "").strip()
        if ev and re.match(r"^L\d", ev) and len(ch) < 20:
            out["Change"] = ev if not ch else ch
        elif ev and ev not in ch:
            out["Change"] = f"{ch} ({ev})" if ch else ev
        out.setdefault("Change", ch or ev)
    why = (out.get("Why") or (hmap.get("why") and row.get(hmap["why"])) or "").strip()
    if section == "Added" and why:
        out["Why"] = why
    ft = (out.get("From -> To") or (hmap.get("from -> to") and row.get(hmap["from -> to"])) or "").strip()
    if section == "Status changes" and ft:
        out["From -> To"] = ft
    wi = (out.get("Work item") or (hmap.get("work item") and row.get(hmap["work item"])) or "").strip()
    if wi:
        out["Work item"] = wi
    out["ID"] = (out.get("ID") or row.get(hmap.get("id", "ID"), "")).strip()
    return out


def fill(text: str, date_iso: str) -> tuple[str, list[str]]:
    th = mc.load_thresholds()
    es = th["engagementStartDate"]
    wbs = wbs_by_id()
    acts = follow_ups(date_iso, es)
    notes: list[str] = []
    lines = text.splitlines()
    out: list[str] = []
    section = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r"^##\s+(.*?)\s*$", line)
        if m:
            section = m.group(1)
        is_header = (
            section in TARGETS
            and line.strip().startswith("|")
            and i + 1 < len(lines)
            and SEP.match(lines[i + 1].strip())
        )
        if not is_header:
            out.append(line)
            i += 1
            continue
        headers = mc.split_row(line)
        target = TARGETS[section]
        out.append(_fmt(target))
        out.append("|" + "|".join(["---"] * len(target)) + "|")
        i += 2
        while i < len(lines) and lines[i].strip().startswith("|"):
            row = _normalize_row(section, headers, _cells(headers, lines[i]))
            rid = (row.get("ID") or "").strip()
            if rid and rid != "—":
                meta = wbs.get(rid, {})
                owner = _owner_value(meta.get("Owner"))
                if rid not in wbs:
                    notes.append(f"{rid}: not found in wbs-working.md work items (Delivery owner set to Unowned)")
                row["Added on"] = _added_on(meta, es)
                row["Updated on"] = _updated_on(meta, es)
                row["Delivery owner"] = owner
                row["End"] = _field(meta.get("End"))
                if section != "Status changes":
                    row["Status"] = _field(meta.get("Status"))
                row["Follow-ups"] = "; ".join(acts.get(rid, [])) or "—"
                if len(mc.split_owners(owner)) > 1:
                    notes.append(f"{rid}: several delivery owners ({owner}); confirm a lead appears under Flags -> Unowned")
            out.append(_fmt([row.get(h, "—") or "—" for h in target]))
            i += 1
    result = "\n".join(out) + ("\n" if text.endswith("\n") else "")
    return result, notes


def check(text: str, date_iso: str) -> list[str]:
    """Warnings for the validator: missing columns, blank cells, owner differing from wbs-working."""
    owners = {k: _owner_value(v.get("Owner")) for k, v in wbs_by_id().items()}
    warns: list[str] = []
    seen: set[tuple[str, str]] = set()
    for section, target in TARGETS.items():
        rows = mc.section_table(text, section)
        hdrs = mc.table_headers(mc.section_text(text, section))
        if not hdrs:
            continue
        hdr0 = hdrs[0]
        has_delivery = "Delivery owner" in hdr0 or "Owner" in hdr0
        has_follow = "Follow-ups" in hdr0 or "Action owner" in hdr0
        missing = []
        if "Added on" not in hdr0:
            missing.append("Added on")
        if "Updated on" not in hdr0:
            missing.append("Updated on")
        if not has_delivery:
            missing.append("Delivery owner")
        if not has_follow:
            missing.append("Follow-ups")
        if missing:
            warns.append(f"{section}: missing column(s) {', '.join(missing)} (run wbs_change_owners.py fill {date_iso})")
            continue
        owner_col = "Delivery owner" if "Delivery owner" in hdr0 else "Owner"
        follow_col = "Follow-ups" if "Follow-ups" in hdr0 else "Action owner"
        es = mc.load_thresholds()["engagementStartDate"]
        ingest_d = date.fromisoformat(date_iso.split("__", 1)[0])
        ingest_lbl = mc.fmt_dd_mon(ingest_d)
        wbs = wbs_by_id()
        for r in rows:
            rid = (r.get("ID") or "").strip()
            if not rid or rid == "—":
                continue
            for col in (owner_col, follow_col):
                if not (r.get(col) or "").strip():
                    warns.append(f"{section} {rid}: empty {col} (use — or Unowned)")
            exp = owners.get(rid, "Unowned")
            got = (r.get(owner_col) or "").strip()
            if got and rid in owners and got != exp and (section, rid) not in seen:
                warns.append(f"{section} {rid}: Delivery owner {got!r} differs from wbs-working.md {exp!r}")
            seen.add((section, rid))
            if section == "Added" and rid in wbs:
                ao = _added_on(wbs[rid], es)
                if ao != "—" and ao != ingest_lbl:
                    warns.append(f"Added {rid}: Added on {ao!r} is not ingest date {ingest_lbl!r} (new rows should set Start + Last updated on ingest)")
            if section == "Updated":
                ch = (r.get("Change") or "").strip()
                ev = (r.get("Evidence") or "").strip()
                if ev and re.fullmatch(r"L[\d–\-,L\s]+", ev.replace(" ", "")):
                    warns.append(f"{section} {rid}: bare line ref in Evidence {ev!r}; merge into Change as (Lnn: quote) per plan 7.1 v6.3")
                if ch and re.fullmatch(r"L[\d–\-,L\s]+", ch.replace(" ", "")):
                    warns.append(f"{section} {rid}: Change is only a line ref; add plain-language delta (plan 7.1 v6.3)")
    return warns


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["fill", "check"])
    ap.add_argument("date", help="meeting date YYYY-MM-DD")
    ap.add_argument("--session", "--stream", default=None, help="meeting-record stream id (config: streams)")
    ap.add_argument("--live", action="store_true", help="use live files instead of .ingest-staging/DATE")
    args = ap.parse_args()
    stage_key = mc.staging_id(args.date, args.session)
    if not args.live:
        overlay = ROOT / mc.path_rel("stagingDir") / stage_key
        if not overlay.is_dir():
            print(f"error: {overlay} not found (use --live for live files)", file=sys.stderr)
            return 2
        mc.set_overlay(overlay)
    rel = mc.wbs_changes_report_rel(args.date, args.session)
    path = mc.resolve(rel)
    if not path.is_file():
        print(f"error: {rel} not found", file=sys.stderr)
        return 2
    text = path.read_text(encoding="utf-8")
    if args.cmd == "check":
        warns = check(text, args.date)
        for w in warns:
            print("warn  " + w)
        print(f"{len(warns)} warning(s)")
        return 0
    new, notes = fill(text, args.date)
    target = mc.write_target(rel)
    target.write_text(new, encoding="utf-8")
    print(f"wrote {target.relative_to(ROOT)}")
    for n in notes:
        print("note  " + n)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())