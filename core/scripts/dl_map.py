#!/usr/bin/env python3
"""Own-format support: map a delivery manager's WBS / action log / report / PPT to Delivery Lens' standard.

Usage (run from the workspace root, or set DL_WORKSPACE):
  dl_map.py inspect FILE [--sheet S] [--header-row N] [--section TITLE]
  dl_map.py propose --artefact wbs|actions FILE [--sheet S] [--header-row N] [--section T] [--write]
  dl_map.py validate [--artefact wbs|actions]
  dl_map.py status
  dl_map.py import --artefact wbs|actions [--apply] [--as-baseline]
  dl_map.py export --artefact wbs|actions [--apply]
  dl_map.py export-all [--apply]                 (used after an ingest is applied)
  dl_map.py ppt-inspect TEMPLATE.pptx
  dl_map.py ppt-propose TEMPLATE.pptx [--write]
  dl_map.py report-render REPORT.md [--out FILE]

The DM's file must live inside the workspace (copy it in). Mapping files are written to
plan/formats/<artefact>.mapping.json. import and export are dry runs unless --apply is given.
Exit 1 on errors.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dl_common as mc  # noqa: E402
import dl_formats as fm  # noqa: E402


def rel_in_workspace(p: str) -> str:
    path = Path(p).resolve()
    try:
        return path.relative_to(mc.ROOT).as_posix()
    except ValueError:
        raise fm.FormatError(f"{p} is outside the workspace {mc.ROOT}: copy the file into the workspace first")


def source_from_args(a) -> dict:
    path = Path(a.file)
    fmt = fm.detect_format(path)
    if not fmt:
        raise fm.FormatError(f"unsupported file type {path.suffix!r} (supported: .xlsx, .csv, .md)")
    src: dict = {"path": rel_in_workspace(a.file), "format": fmt}
    if fmt == "xlsx":
        if a.sheet:
            src["sheet"] = a.sheet
        src["headerRow"] = a.header_row
    if fmt == "md" and a.section:
        src["section"] = a.section
    return src


def cmd_sync(a, direction: str) -> int:
    arts = [a.artefact] if getattr(a, "artefact", None) else [x["artefact"] for x in fm.sync_status()]
    rc = 0
    for art in arts:
        try:
            if direction == "import":
                res = fm.sync_import(art, apply=a.apply, as_baseline=getattr(a, "as_baseline", False))
            else:
                res = fm.sync_export(art, apply=a.apply)
        except fm.FormatError as e:
            print(f"ERROR {art}: {e}")
            rc = 1
            continue
        print("\n".join(res.lines()))
    return rc


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def src_args(p):
        p.add_argument("file")
        p.add_argument("--sheet")
        p.add_argument("--header-row", type=int, default=1)
        p.add_argument("--section")

    p = sub.add_parser("inspect"); src_args(p)
    p = sub.add_parser("propose"); src_args(p)
    p.add_argument("--artefact", required=True, choices=list(fm.CANON)); p.add_argument("--write", action="store_true")
    p = sub.add_parser("validate"); p.add_argument("--artefact", choices=list(fm.CANON))
    sub.add_parser("status")
    p = sub.add_parser("import"); p.add_argument("--artefact", required=True, choices=list(fm.CANON))
    p.add_argument("--apply", action="store_true"); p.add_argument("--as-baseline", action="store_true")
    p = sub.add_parser("export"); p.add_argument("--artefact", required=True, choices=list(fm.CANON)); p.add_argument("--apply", action="store_true")
    p = sub.add_parser("export-all"); p.add_argument("--apply", action="store_true")
    p = sub.add_parser("ppt-inspect"); p.add_argument("template")
    p = sub.add_parser("ppt-propose"); p.add_argument("template"); p.add_argument("--write", action="store_true")
    p = sub.add_parser("report-render"); p.add_argument("report"); p.add_argument("--out")
    a = ap.parse_args()

    try:
        if a.cmd == "inspect":
            print(json.dumps(fm.inspect_source(source_from_args(a)), indent=2, ensure_ascii=False, default=str))
        elif a.cmd == "propose":
            src = source_from_args(a)
            out = fm.propose_mapping(a.artefact, src)
            errs, warns = fm.validate_mapping(a.artefact, out["mapping"])
            out["validation"] = {"errors": errs, "warnings": warns}
            print(json.dumps(out, indent=2, ensure_ascii=False))
            if a.write:
                if errs:
                    print("ERROR not written: the proposed mapping has errors", file=sys.stderr)
                    return 1
                dst = fm.mapping_path(a.artefact)
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(json.dumps(out["mapping"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                print(f"wrote {dst.relative_to(mc.ROOT)}", file=sys.stderr)
        elif a.cmd == "validate":
            rc = 0
            for art in ([a.artefact] if a.artefact else list(fm.CANON)):
                m = fm.load_mapping(art)
                if m is None:
                    print(f"{art}: no mapping (default format in use)")
                    continue
                errs, warns = fm.validate_mapping(art, m)
                for w in warns:
                    print(f"WARN  {art}: {w}")
                for e in errs:
                    print(f"ERROR {art}: {e}")
                    rc = 1
                if not errs:
                    print(f"{art}: mapping ok")
            return rc
        elif a.cmd == "status":
            rows = fm.sync_status()
            if not rows:
                print("no mappings: default formats in use")
            for r in rows:
                hint = {"dm-file-changed": "  -> run import (dry-run first)", "never-synced": "  -> run import --apply to start"}.get(r["state"], "")
                print(f"{r['artefact']}: {r['state']} ({r['file']}){hint}")
        elif a.cmd == "import":
            return cmd_sync(a, "import")
        elif a.cmd == "export":
            return cmd_sync(a, "export")
        elif a.cmd == "export-all":
            return cmd_sync(a, "export")
        elif a.cmd in ("ppt-inspect", "ppt-propose"):
            import dl_pptmap as pm  # noqa: WPS433
            return pm.run(a)
        elif a.cmd == "report-render":
            import dl_pptmap as pm  # noqa: WPS433
            return pm.render_report_cmd(a)
    except (fm.FormatError, FileNotFoundError, ValueError) as e:
        print(f"ERROR {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
