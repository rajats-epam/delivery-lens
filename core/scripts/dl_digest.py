#!/usr/bin/env python3
"""Action digests: regenerate and print the today / this-week action views. No model calls.

Usage: python dl_digest.py today|week [--as-of YYYY-MM-DD]
Runs the validator's view builder (also prints its warnings summary), then prints the view file.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dl_common as mc  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("view", choices=["today", "week"])
    ap.add_argument("--as-of", metavar="YYYY-MM-DD")
    args = ap.parse_args()
    cmd = [sys.executable, str(Path(__file__).resolve().parent / "validate_ingest.py"), "--quiet"]
    if args.as_of:
        cmd += ["--as-of", args.as_of]
    proc = subprocess.run(cmd, cwd=str(mc.ROOT), capture_output=True, text=True)
    view = mc.ROOT / mc.path_rel("views") / f"actions-{args.view}.md"
    if not view.is_file():
        print(proc.stdout + proc.stderr)
        print(f"ERROR {view} was not generated", file=sys.stderr)
        return 1
    print(view.read_text(encoding="utf-8"))
    if proc.returncode:
        print("note: the validator reported errors; run /dl-check for details", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
