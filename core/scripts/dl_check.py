#!/usr/bin/env python3
"""Workspace health check: config, validator, pending meeting records, optional publish pre-flight.

Usage: python dl_check.py [--target weekly|dashboard] [--as-of YYYY-MM-DD]
Exit 1 if the config or the validator reports errors. Pre-flight warnings never fail the run.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dl_common as mc  # noqa: E402


def run(script: str, *args: str) -> int:
    print(f"\n$ {script} {' '.join(args)}".rstrip())
    proc = subprocess.run([sys.executable, str(HERE / script), *args], cwd=str(mc.ROOT), capture_output=True, text=True)
    print((proc.stdout + proc.stderr).rstrip())
    return proc.returncode


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", choices=["weekly", "dashboard"])
    ap.add_argument("--as-of", metavar="YYYY-MM-DD")
    args = ap.parse_args()
    asof = ["--as-of", args.as_of] if args.as_of else []
    print(f"workspace: {mc.ROOT}")
    rc = run("check_config.py")
    if rc:
        print("\nconfig has errors: fix them first")
        return 1
    rc = run("validate_ingest.py", "--no-views", *asof)
    run("ingest_ledger.py", "missing")
    if args.target:
        run("publish_support.py", "preflight", "--target", args.target, *asof)
    return 1 if rc else 0


if __name__ == "__main__":
    sys.exit(main())
