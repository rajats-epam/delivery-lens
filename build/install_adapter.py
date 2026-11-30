#!/usr/bin/env python3
"""Install Delivery Lens into a workspace for Cursor or GitHub Copilot (Claude Code uses the plugin instead).

Usage:
  python build/install_adapter.py --tool cursor|copilot --dir WORKSPACE [--dry-run]

Generates the bundle straight from core/ (so it is never stale) and copies it into the workspace:
skills, extractor subagent, scripts and templates under .delivery-lens/, and the always-on rules merged into
AGENTS.md between delivery-lens markers. Re-running updates the installed files in place. It never deletes or
rewrites anything outside those files, and never overwrites the rest of an existing AGENTS.md.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "core" / "scripts"))
import build_adapters as ba  # noqa: E402
import dl_common as mc  # noqa: E402


def install(tool: str, workspace: Path, dry_run: bool = False) -> dict:
    t = ba.TOOLS[tool]
    with tempfile.TemporaryDirectory() as tmp:
        bundle = Path(tmp) / "bundle"
        files = ba.build_tool(tool, bundle)
        agents_md = bundle / "AGENTS.md"
        result = {"tool": tool, "workspace": str(workspace), "files": len(files), "agents_md": None, "replaced": 0, "new": 0}
        for rel in files:
            if rel == "AGENTS.md":
                continue
            dst = workspace / rel
            result["replaced" if dst.exists() else "new"] += 1
            if not dry_run:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(bundle / rel, dst)
        if dry_run:
            existing = workspace / "AGENTS.md"
            result["agents_md"] = "would be created" if not existing.exists() else "block would be added or updated"
        else:
            result["agents_md"] = mc.merge_managed_block(workspace / "AGENTS.md", agents_md.read_text(encoding="utf-8"))
    result["skills_dir"] = t["skills"]
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tool", required=True, choices=sorted(ba.TOOLS))
    ap.add_argument("--dir", required=True, help="workspace root (the project folder you open in the tool)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    ws = Path(args.dir).expanduser().resolve()
    if not ws.is_dir():
        print(f"ERROR {ws} is not a folder", file=sys.stderr)
        return 1
    if (ws / ".git").exists() is False and ws == HERE.parent:
        print("ERROR refusing to install into the product repo itself", file=sys.stderr)
        return 1
    r = install(args.tool, ws, args.dry_run)
    verb = "would install" if args.dry_run else "installed"
    print(f"{verb} Delivery Lens for {ba.TOOLS[args.tool]['label']} into {ws}")
    print(f"  files: {r['files']} ({r['new']} new, {r['replaced']} replaced); AGENTS.md: {r['agents_md']}")
    if not args.dry_run:
        print(f"  next: open the folder in {ba.TOOLS[args.tool]['label']} and run /dl-setup")
    return 0


if __name__ == "__main__":
    sys.exit(main())
