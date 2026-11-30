#!/usr/bin/env python3
"""Create a Delivery Lens workspace: config, folders, starter logs, WBS skeleton, format files.

Run by /dl-setup after the interview. No model calls. Refuses to overwrite an existing config.

Usage:
  python scaffold_workspace.py --dir PATH --project "Acme Retail Platform" --client Acme \
      --client-org ACME --start 2026-10-12 --weeks 8 --licence-basis client \
      --people "EPAM=Alex,Sam;ACME=Chris,Dana" [--internal-org EPAM] [--stream-id main] \
      [--stream-path "inbox/main/{date}.md"] [--source-type meeting-notes] \
      [--note-headings "Decisions,Open questions"] [--nda-ref REF] [--dm "Name"]
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

CORE = Path(__file__).resolve().parent.parent
TEMPLATES = CORE / "templates"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_config as cc  # noqa: E402
import dl_common as mc  # noqa: E402


def parse_people(raw: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for part in filter(None, (p.strip() for p in raw.split(";"))):
        org, _, names = part.partition("=")
        out[org.strip()] = [n.strip() for n in names.split(",") if n.strip()]
    return out


def week_range(start: date, n: int) -> str:
    a = start + timedelta(days=7 * (n - 1))
    b = a + timedelta(days=6)
    if a.month == b.month:
        return f"{a.day}–{b.day} {b.strftime('%b')} {b.year}"
    return f"{a.day} {a.strftime('%b')}–{b.day} {b.strftime('%b')} {b.year}"


def wbs_skeleton(project: str, start: date, weeks: int, stream_path: str) -> str:
    rows = "\n".join(
        f"| W{i} | — | {week_range(start, i)} | {week_range(start, i)} | Not started | — |" for i in range(1, weeks + 1)
    )
    return f"""# WBS working

Work-item ledger for {project}. Frozen baseline: `plan/wbs-baseline.md`.

- **Evidence through:** `{stream_path.format(date="YYYY-MM-DD")}` (none yet)
- **As of:** {start.strftime('%d %B %Y').lstrip('0')} (engagement week 1)

## Week rollup

| Week | Title | Baseline dates | Forecast dates | Status | Why |
|---|---|---|---|---|---|
{rows}

## Work items

| ID | Work item | Workstream | Owner | Plan week | Start | End | Status | x of y | Evidence | Dependency | Notes | Last updated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", required=True)
    ap.add_argument("--project", required=True)
    ap.add_argument("--client", required=True, help="client display name")
    ap.add_argument("--client-org", required=True, help="client org id used in the Side column, e.g. ACME")
    ap.add_argument("--internal-org", default="EPAM")
    ap.add_argument("--internal-name", default=None)
    ap.add_argument("--start", required=True, help="engagement start date YYYY-MM-DD (week 1 Monday)")
    ap.add_argument("--weeks", type=int, default=8)
    ap.add_argument("--licence-basis", required=True, choices=["client", "epam-with-nda"])
    ap.add_argument("--nda-ref", default="")
    ap.add_argument("--people", default="", help='"EPAM=Alex,Sam;ACME=Chris" (org id = names)')
    ap.add_argument("--dm", default="")
    ap.add_argument("--stream-id", default="main")
    ap.add_argument("--stream-label", default="Daily stand-up")
    ap.add_argument("--stream-path", default=None, help="path template with {date}; default inbox/<stream-id>/{date}.md")
    ap.add_argument("--source-type", default="meeting-notes", choices=list(mc.SOURCE_TYPES))
    ap.add_argument("--note-headings", default="", help="comma list of headings found in the DM's sample note")
    args = ap.parse_args()

    root = Path(args.dir).resolve()
    cfg_file = root / mc.CONFIG_NAME
    if cfg_file.exists():
        print(f"ERROR {cfg_file} already exists; refusing to overwrite", file=sys.stderr)
        return 1
    try:
        start = date.fromisoformat(args.start)
    except ValueError:
        print("ERROR --start must be YYYY-MM-DD", file=sys.stderr)
        return 1
    if start.weekday() != 0:
        print(f"note: {args.start} is not a Monday; weeks are counted from this date")
    stream_path = args.stream_path or f"inbox/{args.stream_id}/{{date}}.md"
    if "{date}" not in stream_path:
        print("ERROR --stream-path must contain {date}", file=sys.stderr)
        return 1

    config = {
        "project": {"name": args.project, "client": args.client, "deliveryManager": args.dm},
        "dataPolicy": {"licenceBasis": args.licence_basis, "ndaReference": args.nda_ref},
        "orgs": {
            "internal": {"id": args.internal_org, "name": args.internal_name or args.internal_org},
            "client": {"id": args.client_org, "name": args.client},
        },
        "people": parse_people(args.people),
        "calendar": {"engagementStart": args.start, "totalWeeks": args.weeks},
        "streams": {
            "defaultStream": args.stream_id,
            "catchUpOrder": [args.stream_id],
            "streams": {
                args.stream_id: {
                    "label": args.stream_label,
                    "pathTemplate": stream_path,
                    "reportSuffix": "",
                    "sourceType": args.source_type,
                }
            },
        },
        "claimsToAvoid": [],
    }
    if args.note_headings.strip():
        config["extract"] = {"noteHeadings": [h.strip() for h in args.note_headings.split(",") if h.strip()]}

    d = mc.DEFAULT_CONFIG["paths"]
    for sub in (
        Path(stream_path.format(date="x")).parent,
        Path("plan/formats"), Path(d["views"]), Path(d["reportsDaily"]), Path(d["reportsWeekly"]),
        Path(d["archiveDir"]) / "logs", Path(d["dashboardDir"]),
    ):
        (root / sub).mkdir(parents=True, exist_ok=True)

    cfg_file.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for rel in ("logs/actions.md", "logs/raid.md", "logs/unconfirmed.md"):
        src = TEMPLATES / "workspace" / rel
        text = src.read_text(encoding="utf-8").replace("inbox/main/", stream_path.split("{date}")[0])
        (root / rel).write_text(text, encoding="utf-8")
    (root / d["wbsWorking"]).write_text(wbs_skeleton(args.project, start, args.weeks, stream_path), encoding="utf-8")
    (root / d["wbsBaseline"]).write_text(
        f"# WBS baseline (frozen)\n\n{args.project}. Paste the agreed baseline here (from the SoW or plan). "
        "Do not edit after approval without a DEC- decision.\n", encoding="utf-8")
    (root / d["ledger"]).write_text("", encoding="utf-8")
    for name in ("wbs-template.md", "weekly-status-template.md"):
        shutil.copy(TEMPLATES / name, root / "plan/formats" / name)
    shutil.copy(TEMPLATES / "weekly-dashboard-template.html", root / "plan/formats" / "weekly-dashboard-template.html")
    if (CORE / "AGENTS.md").is_file():
        how = mc.merge_managed_block(root / "AGENTS.md", (CORE / "AGENTS.md").read_text(encoding="utf-8"))
        print(f"AGENTS.md: {how} (delivery-lens block only; the rest of the file is untouched)")
        tool_file = CORE / "tool.json"
        tool = json.loads(tool_file.read_text(encoding="utf-8")).get("tool") if tool_file.is_file() else "claude"
        if tool == "claude" and not (root / "CLAUDE.md").exists():
            (root / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
    (root / ".gitignore").write_text(
        "# local-only: never commit or sync\ndashboard/*.html\ndashboard/snapshots/\ndashboard/status.weekly.previous.json\n"
        ".ingest-staging/\nlogs/dry-run/\n", encoding="utf-8")

    errs, warns = cc.check(mc._deep_merge(mc.DEFAULT_CONFIG, config))
    print(f"created workspace at {root}")
    for w in warns:
        print(f"WARN  {w}")
    for e in errs:
        print(f"ERROR {e}")
    print("next: put the first meeting record at", stream_path.format(date="YYYY-MM-DD"), "then /dl-ingest YYYY-MM-DD --dry-run")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
