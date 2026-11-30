#!/usr/bin/env python3
"""Dashboard publish checks: live data, dated snapshots, week-on-week, synced-folder guard, local-only.
Run: python tests/test_dashboard.py
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "core" / "scripts"
SAMPLE = REPO / "core" / "examples" / "sample-project"


def run(script: str, ws: Path, *args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "DL_WORKSPACE"}
    env["DL_WORKSPACE"] = str(ws)
    return subprocess.run([sys.executable, str(SCRIPTS / script), *args], cwd=str(ws), env=env,
                          capture_output=True, text=True, encoding="utf-8")


def embedded(html: str) -> dict:
    m = re.search(r"/\*DATA_START\*/\s*(.*?)\s*/\*DATA_END\*/", html, re.S)
    return json.loads(m.group(1))


class DashboardPublish(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="dl-dash-"))
        self.ws = self.tmp / "ws"
        shutil.copytree(SAMPLE, self.ws)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_build_writes_live_data_and_dated_snapshot(self) -> None:
        r = run("build_dashboard.py", self.ws, "--as-of", "2026-11-12")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        html = (self.ws / "dashboard" / "weekly-internal.html").read_text(encoding="utf-8")
        data = embedded(html)
        self.assertFalse(data["meta"]["sample"])
        self.assertEqual(data["meta"]["clientSide"], "ACME")
        self.assertEqual(data["meta"]["clientName"], "Acme")
        self.assertEqual(data["meta"]["title"], "Acme Retail Platform – Weekly Check")
        self.assertTrue((self.ws / "dashboard" / "snapshots" / "status.weekly.2026-11-12.json").is_file())
        self.assertNotIn("VitalEdge", html)

    def test_second_build_compares_to_previous_snapshot(self) -> None:
        run("build_dashboard.py", self.ws, "--as-of", "2026-11-12")
        r = run("build_dashboard.py", self.ws, "--as-of", "2026-11-19")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("2026-11-12", r.stdout)
        data = embedded((self.ws / "dashboard" / "weekly-internal.html").read_text(encoding="utf-8"))
        self.assertEqual(data["meta"]["previousSnapshotDate"], "2026-11-12")
        self.assertIn("actionsOpen", data["previous"])

    def test_dashboard_shows_internal_rows(self) -> None:
        run("build_dashboard.py", self.ws, "--as-of", "2026-11-19")
        data = embedded((self.ws / "dashboard" / "weekly-internal.html").read_text(encoding="utf-8"))
        ids = {r["id"] for r in data["raid"]}
        self.assertIn("R-002", ids)  # audience: internal row is visible in the internal dashboard

    def test_synced_folder_guard_refuses_to_write(self) -> None:
        synced = self.tmp / "OneDrive - Company" / "ws"
        synced.parent.mkdir()
        shutil.copytree(SAMPLE, synced)
        r = run("build_dashboard.py", synced, "--as-of", "2026-11-19")
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertFalse((synced / "dashboard" / "weekly-internal.html").exists())
        self.assertIn("synced", (r.stdout + r.stderr).lower())

    def test_preflight_dashboard_warns_on_synced_path(self) -> None:
        synced = self.tmp / "Dropbox" / "ws"
        synced.parent.mkdir()
        shutil.copytree(SAMPLE, synced)
        r = run("publish_support.py", synced, "preflight", "--target", "dashboard", "--as-of", "2026-11-19")
        self.assertIn("looks synced", r.stdout)

    def test_weekly_preflight_ignores_missing_progress_tracks(self) -> None:
        r = run("publish_support.py", self.ws, "preflight", "--target", "weekly", "--as-of", "2026-11-20")
        self.assertNotIn("progress-tracks", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
