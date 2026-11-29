#!/usr/bin/env python3
"""Ingest ledger: idempotency, catch-up and token gate. No model calls.

Ledger file: paths.ledger in the workspace config (one JSON object per line).

Fields: date, session (transcript stream id; default stream from config), sourceFile, sha256, processedAtUtc, mode (dry-run|save), filesTouched[].
First five non-legacy save ingests also record: summaryLines, actionsRowsRead,
wbsRowsRead, tokenCheck (pass|fail), tokenFailReasons[].

Commands:
  status DATE                  new | unchanged | changed (hash vs last save entry)
  missing [--through DATE]     dates needing ingest, oldest -> newest (catch-up list)
  append --date D --mode M ... write a ledger entry
  backfill --through DATE      one-time: legacy save entries for transcripts ingested before the ledger
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dl_common as mc  # noqa: E402

ROOT = mc.ROOT
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _session_key(entry: dict) -> str:
    return str(entry.get("session") or mc.default_session())


def last_save(rows: list[dict], d: str, session: str | None = None) -> dict | None:
    session = session or mc.default_session()
    saves = [
        r for r in rows
        if r.get("date") == d and _session_key(r) == session and str(r.get("mode")) == "save"
    ]
    return saves[-1] if saves else None


def date_state(d: str, rows: list[dict] | None = None, session: str | None = None) -> dict:
    if rows is None:
        rows, _ = mc.read_ledger()
    try:
        sid = mc.normalize_session(session)
    except ValueError as e:
        return {"date": d, "session": session, "state": "error", "error": str(e)}
    tp = mc.ingest_transcript_path(d, sid)
    base = {"date": d, "session": sid, "sourceFile": mc.ingest_source_file(d, sid)}
    if not tp.is_file():
        return {**base, "state": "no-transcript"}
    sha = sha256_file(tp)
    prior = last_save(rows, d, sid)
    if prior is None:
        return {**base, "state": "new", "sha256": sha}
    if prior.get("sha256") == sha:
        return {**base, "state": "unchanged", "sha256": sha, "legacy": bool(prior.get("legacy"))}
    return {**base, "state": "changed", "sha256": sha, "priorSha256": prior.get("sha256")}


def pending_dates(through: str | None = None) -> list[dict]:
    rows, _ = mc.read_ledger()
    out = []
    for d, sid in mc.list_transcript_slots():
        if through and d > through:
            continue
        st = date_state(d, rows, sid)
        if st["state"] in ("new", "changed"):
            out.append(st)
    return out


# ------------------------------------------------------------ row counts


def count_active_actions() -> int:
    text = mc.read_text(mc.path_rel("actions"))
    tables = mc.parse_tables_from(text)
    if not tables:
        return 0
    return sum(
        1 for r in tables[0]
        if (r.get("ID") or "").startswith("ACT-") and not mc.is_closed(r.get("Status", ""))
    )


def count_active_raid() -> int:
    text = mc.read_text(mc.path_rel("raid"))
    n = 0
    for sec in ("Risks", "Assumptions", "Issues", "Dependencies"):
        for r in mc.section_table(text, sec):
            if r.get("ID") and not mc.is_closed(r.get("Status", "")):
                n += 1
    return n


def count_active_wbs() -> int:
    text = mc.read_text(mc.path_rel("wbsWorking"))
    return sum(
        1 for r in mc.section_table(text, "Work items")
        if r.get("ID") and (r.get("Status") or "").strip().lower() not in ("done", "closed")
    )


def summary_lines(d: str, session: str | None = None) -> int | None:
    p = mc.resolve(mc.summary_report_rel(d, session))
    if not p.is_file():
        return None
    return len(p.read_text(encoding="utf-8").splitlines())


# ------------------------------------------------------------ append


def token_gate_applies(rows: list[dict], th: dict) -> bool:
    n = sum(1 for r in rows if r.get("mode") == "save" and not r.get("legacy"))
    return n < int(th.get("tokenGateSaveIngests", 5))


def build_entry(
    d: str,
    mode: str,
    files: list[str],
    *,
    session: str | None = None,
    summary_lines_n: int | None = None,
    actions_rows: int | None = None,
    wbs_rows: int | None = None,
    note: str | None = None,
    legacy: bool = False,
) -> dict:
    th = mc.load_thresholds()
    rows, _ = mc.read_ledger()
    sid = mc.normalize_session(session)
    tp = mc.ingest_transcript_path(d, sid)
    entry: dict = {
        "date": d,
        "session": sid,
        "sourceFile": mc.ingest_source_file(d, sid),
        "sha256": sha256_file(tp) if tp.is_file() else None,
        "processedAtUtc": utc_now(),
        "mode": mode,
        "filesTouched": sorted(files),
    }
    if legacy:
        entry["legacy"] = True
    if note:
        entry["note"] = note
    if mode == "save" and not legacy and token_gate_applies(rows, th):
        caps = th["tokenCaps"]
        sl = summary_lines_n if summary_lines_n is not None else summary_lines(d, sid)
        ar = actions_rows if actions_rows is not None else count_active_actions()
        wr = wbs_rows if wbs_rows is not None else count_active_wbs()
        reasons = []
        if sl is None:
            reasons.append("summary file missing")
        elif sl > caps["summaryLinesMax"]:
            reasons.append(f"summaryLines {sl} > {caps['summaryLinesMax']}")
        if ar > caps["actionsRowsReadMax"]:
            reasons.append(f"actionsRowsRead {ar} > {caps['actionsRowsReadMax']}")
        if wr > caps["wbsRowsReadMax"]:
            reasons.append(f"wbsRowsRead {wr} > {caps['wbsRowsReadMax']}")
        entry.update(
            {
                "summaryLines": sl,
                "actionsRowsRead": ar,
                "wbsRowsRead": wr,
                "tokenCheck": "fail" if reasons else "pass",
            }
        )
        if reasons:
            entry["tokenFailReasons"] = reasons
    return entry


def append_entry(entry: dict) -> None:
    path = mc.ledger_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


# ------------------------------------------------------------ backfill

LEGACY_NOTE = "backfill: meeting record ingested before the ledger existed; hash is of the file at backfill time"


def backfill(through: str) -> int:
    """Mark meeting records dated <= through as already ingested (legacy), for adopting a project mid-stream."""
    rows, _ = mc.read_ledger()
    done = {(r.get("date"), _session_key(r)) for r in rows if r.get("mode") == "save"}
    n = 0
    for d, sid in mc.list_transcript_slots():
        if d > through or (d, sid) in done:
            continue
        e = build_entry(
            d, "save",
            [mc.path_rel("wbsWorking"), mc.path_rel("actions"), mc.path_rel("raid"), mc.path_rel("unconfirmed")],
            session=sid, note=LEGACY_NOTE, legacy=True,
        )
        append_entry(e)
        print(f"backfilled {d} ({sid})")
        n += 1
    if not n:
        print("nothing to backfill")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status")
    s.add_argument("date")
    s.add_argument("--session", "--stream", default=None, help="meeting-record stream id (config: streams)")
    m = sub.add_parser("missing")
    m.add_argument("--through")
    a = sub.add_parser("append")
    a.add_argument("--date", required=True)
    a.add_argument("--mode", required=True, choices=["dry-run", "save"])
    a.add_argument("--files", nargs="*", default=[])
    a.add_argument("--summary-lines", type=int)
    a.add_argument("--actions-rows-read", type=int)
    a.add_argument("--wbs-rows-read", type=int)
    a.add_argument("--note")
    a.add_argument("--session", "--stream", default=None)
    bf = sub.add_parser("backfill")
    bf.add_argument("--through", required=True, help="YYYY-MM-DD: mark meeting records up to this date as already ingested")
    args = ap.parse_args()

    if args.cmd == "status":
        print(json.dumps(date_state(args.date, session=args.session), indent=2))
    elif args.cmd == "missing":
        for st in pending_dates(args.through):
            sid = st.get("session", mc.default_session())
            print(f"{st['date']}\t{sid}\t{st['state']}")
    elif args.cmd == "append":
        e = build_entry(
            args.date, args.mode, args.files,
            session=args.session,
            summary_lines_n=args.summary_lines, actions_rows=args.actions_rows_read,
            wbs_rows=args.wbs_rows_read, note=args.note,
        )
        append_entry(e)
        print(json.dumps(e, ensure_ascii=False))
    elif args.cmd == "backfill":
        return backfill(args.through)
    return 0


if __name__ == "__main__":
    sys.exit(main())
