#!/usr/bin/env python3
"""End-to-end test of stage -> validate -> apply -> ledger idempotency in an isolated temp copy of
the synthetic sample project (core/examples/sample-project). Run: python tests/test_ingest_flow.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "core" / "scripts"
SAMPLE = REPO / "core" / "examples" / "sample-project"
DATE = "2026-11-18"

SUMMARY = f"""# Ingest summary — {DATE}
Source: inbox/main/{DATE}.md

## Decisions
- DEC candidate | line L3 | audience internal | decided by Sam | test decision

## Actions (ingest)
| Owner | Due | Line | Audience | Side | Text |
|---|---|---|---|---|---|
| Sam | — | L1 | internal | EPAM | test action |

## WBS signals
- WS2.1 | line L1 | progressed | test

## RAID / dependencies
- type I | line L1 | audience internal | side EPAM | test issue

## Evidence stated
- test evidence | line L1

## Uncertainties
- none | line L1 | none
"""


class IngestFlow(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="dl-e2e-"))
        shutil.rmtree(self.root)
        shutil.copytree(SAMPLE, self.root, ignore=shutil.ignore_patterns("__pycache__"))
        (self.root / "archive" / "logs").mkdir(parents=True, exist_ok=True)
        self.env = {**os.environ, "DL_WORKSPACE": str(self.root)}

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def run_py(self, script: str, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPTS / script), *args],
            cwd=str(self.root), env=self.env, capture_output=True, text=True, encoding="utf-8",
        )

    def ledger(self) -> list[dict]:
        p = self.root / "logs" / "ingest-ledger.jsonl"
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]

    def test_apply_is_idempotent_and_logs_token_gate(self) -> None:
        r = self.run_py("ingest_stage.py", "init", DATE)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)  # new transcript
        stage = self.root / ".ingest-staging" / DATE
        (stage / "reports" / "daily" / f"{DATE}-ingest-summary.md").write_text(SUMMARY, encoding="utf-8")

        before = 0
        r = self.run_py("ingest_stage.py", "apply", DATE, "--no-commit")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rows = self.ledger()
        self.assertEqual(len(rows), before + 1)
        last = rows[-1]
        self.assertEqual(last["mode"], "save")
        self.assertEqual(last["tokenCheck"], "pass")  # small sample logs stay under the caps
        self.assertEqual(last["summaryLines"], len(SUMMARY.splitlines()))
        self.assertTrue((self.root / "reports" / "daily" / f"{DATE}-ingest-summary.md").is_file())
        self.assertTrue((self.root / "logs" / "views" / "actions-today.md").is_file())
        self.assertFalse(stage.exists())

        # re-run same hash: no duplicate work
        st = json.loads(self.run_py("ingest_ledger.py", "status", DATE).stdout)
        self.assertEqual(st["state"], "unchanged")
        r = self.run_py("ingest_stage.py", "init", DATE)
        self.assertEqual(r.returncode, 2)

        # corrected transcript -> changed hash
        t = self.root / "inbox" / "main" / f"{DATE}.md"
        t.write_text(t.read_text(encoding="utf-8") + "\n- corrected line\n", encoding="utf-8")
        st = json.loads(self.run_py("ingest_ledger.py", "status", DATE).stdout)
        self.assertEqual(st["state"], "changed")
        miss = self.run_py("ingest_ledger.py", "missing").stdout.split()
        self.assertIn(DATE, miss)

    def test_validator_blocks_bad_staged_rows(self) -> None:
        self.run_py("ingest_stage.py", "init", DATE, "--force")
        stage = self.root / ".ingest-staging" / DATE
        (stage / "reports" / "daily" / f"{DATE}-ingest-summary.md").write_text(SUMMARY, encoding="utf-8")
        actions = stage / "logs" / "actions.md"
        text = actions.read_text(encoding="utf-8")
        # duplicate ID + side contradicting owner org + bad audience
        bad = "| ACT-001 | dup | Chris | EPAM | public | 19 Nov 2026 | — | Open | — | — | — | inbox/main/2026-11-18.md | x |\n"
        marker = "\n| ACT-002 |"
        actions.write_text(text.replace(marker, "\n" + bad.rstrip("\n") + marker, 1), encoding="utf-8")
        r = self.run_py("validate_ingest.py", "--staging", DATE)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("duplicated", r.stdout)
        self.assertIn("must be internal|client", r.stdout)
        self.assertIn("Side EPAM but owner", r.stdout)
        r = self.run_py("ingest_stage.py", "apply", DATE, "--no-commit")
        self.assertEqual(r.returncode, 1)  # gate holds on validator errors
        self.assertNotIn("dup |", (self.root / "logs" / "actions.md").read_text(encoding="utf-8"))

    def test_wbs_changes_get_owner_columns(self) -> None:
        f = self.root / "reports" / "daily" / f"{DATE}-wbs-changes.md"
        f.write_text(
            f"# WBS changes - {DATE}\nSource: x\n\n## Updated\n| ID | Work item | Change |\n|---|---|---|\n"
            "| WS2.1 | Integration service | Slip: End moved to 22 Nov (L10: Sam confirmed merge window). |\n"
            "| WS9.9 | Ghost item | Discussed only; no WBS edit. |\n\n"
            "## Added\n| ID | Work item | Why |\n|---|---|---|\n\n"
            "## Status changes\n| ID | From -> To |\n|---|---|\n| WS2.1 | Planned -> In progress |\n\n## Flags\n",
            encoding="utf-8",
        )
        before = self.run_py("wbs_change_owners.py", "check", DATE, "--live")
        self.assertIn("missing column", before.stdout)
        r = self.run_py("wbs_change_owners.py", "fill", DATE, "--live")
        self.assertEqual(r.returncode, 0, r.stderr)
        text = f.read_text(encoding="utf-8")
        self.assertIn("| ID | Work item | Added on | Updated on | Delivery owner | End | Status | Change | Follow-ups |", text)
        self.assertIn("Sam", text)
        self.assertIn("ACT-", text)
        self.assertIn("| WS9.9 | Ghost item | — | — | Unowned |", text)
        self.assertIn("| ID | Added on | Updated on | Delivery owner | End | From -> To | Follow-ups |", text)
        again = self.run_py("wbs_change_owners.py", "fill", DATE, "--live")  # idempotent
        self.assertEqual(f.read_text(encoding="utf-8"), text, again.stdout)
        after = self.run_py("wbs_change_owners.py", "check", DATE, "--live")
        self.assertIn("0 warning(s)", after.stdout)
        f.write_text(text.replace("| Sam |", "|  |", 1), encoding="utf-8")
        blank = self.run_py("wbs_change_owners.py", "check", DATE, "--live")
        self.assertIn("empty Delivery owner", blank.stdout)

    def test_archive_dry_run_then_apply_keeps_ids_resolvable(self) -> None:
        r = self.run_py("archive_closed.py", "--month", "2026-11")
        self.assertIn("Dry-run", r.stdout)
        r = self.run_py("archive_closed.py", "--month", "2026-11", "--apply")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.root / "archive" / "logs" / "actions-2026-11.md").is_file())
        v = self.run_py("validate_ingest.py", "--no-views")
        self.assertEqual(v.returncode, 0, v.stdout)  # archived IDs still resolve; no reuse errors
        self.assertNotIn("unknown ID ACT-003", v.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
