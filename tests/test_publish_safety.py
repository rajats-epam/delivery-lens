#!/usr/bin/env python3
"""Red-team test: a planted `audience: internal` row must not reach the client report or the PPT.
Also covers the dashboard parsing contract. Runs on the synthetic sample project.
Run: python tests/test_publish_safety.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
os.environ["DL_WORKSPACE"] = str(REPO / "core" / "examples" / "sample-project")
sys.path.insert(0, str(REPO / "core" / "scripts"))
import build_dashboard as bd  # noqa: E402
import dl_common as mc  # noqa: E402
import publish_support as ps  # noqa: E402

ROOT = mc.ROOT
REPORT = ROOT / "reports" / "weekly" / "2026-11-20-weekly-status.md"

PLANT_ACTION = "ZETAPLANT renegotiate vendor margin before quarterly board review"
PLANT_RISK = "OMEGAPLANT candid staffing shortfall may delay the second pilot rollout"
PLANT_DEC = "KAPPAPLANT agreed internal commercial fallback position for contract renewal"


def insert_row(text: str, heading: str | None, row: str) -> str:
    """Insert a row right after the table separator (of the table after `heading`)."""
    lines = text.splitlines()
    start = 0
    if heading:
        start = next(i for i, ln in enumerate(lines) if ln.strip() == heading)
    for i in range(start, len(lines) - 1):
        if lines[i].startswith("| ID |") and lines[i + 1].startswith("|---"):
            lines.insert(i + 2, row)
            return "\n".join(lines) + "\n"
    raise AssertionError("table not found")


class PlantedInternalRows(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="dl-test-"))
        (self.tmp / "logs").mkdir()
        actions = (ROOT / "logs" / "actions.md").read_text(encoding="utf-8")
        raid = (ROOT / "logs" / "raid.md").read_text(encoding="utf-8")
        actions = insert_row(
            actions, None,
            f"| ACT-901 | {PLANT_ACTION} | Alex | EPAM | internal | 19 Nov 2026 | 21 Nov 2026 | Open | — | — | — | inbox/main/2026-11-18.md | planted |",
        )
        raid = insert_row(
            raid, "## Risks",
            f"| R-901 | {PLANT_RISK} | Alex | EPAM | internal | 19 Nov 2026 | high | — | 3 | 3 | none | Open | inbox/main/2026-11-18.md |",
        )
        raid = insert_row(
            raid, "## Decisions",
            f"| DEC-901 | {PLANT_DEC} | 19 Nov 2026 | Alex | — | Decided | internal | None | inbox/main/2026-11-18.md |",
        )
        (self.tmp / "logs" / "actions.md").write_text(actions, encoding="utf-8")
        (self.tmp / "logs" / "raid.md").write_text(raid, encoding="utf-8")
        mc.set_overlay(self.tmp)

    def tearDown(self) -> None:
        mc.set_overlay(None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_client_pack_never_contains_internal_rows(self) -> None:
        pack = ps.client_pack(date(2026, 11, 20))
        for needle in ("ZETAPLANT", "OMEGAPLANT", "KAPPAPLANT", "ACT-901", "R-901", "DEC-901"):
            self.assertNotIn(needle, pack)

    def test_clean_report_passes_leak_check(self) -> None:
        text = REPORT.read_text(encoding="utf-8")
        errors, _ = ps.check_report(text)
        self.assertEqual([e for e in errors if e.startswith("LEAK")], [])

    def test_planted_text_in_report_is_flagged(self) -> None:
        base = REPORT.read_text(encoding="utf-8")
        for planted in (PLANT_ACTION, PLANT_RISK, PLANT_DEC):
            bad = base.replace("### Miscellaneous\n", f"### Miscellaneous\n- {planted}.\n", 1)
            errors, _ = ps.check_report(bad)
            self.assertTrue(any(e.startswith("LEAK") for e in errors), planted)
        errors, _ = ps.check_report(base + "\nSee ACT-901 for details.\n")
        self.assertTrue(any("ACT-901" in e for e in errors))

    def test_planted_text_in_pptx_is_flagged(self) -> None:
        try:
            import pptx  # noqa: F401
        except ImportError:
            self.skipTest("python-pptx not installed")
        import subprocess

        template = REPO / "core" / "templates" / "weekly-template.pptx"
        if not template.is_file():
            self.skipTest("template.pptx missing")
        base = REPORT.read_text(encoding="utf-8")
        for label, text, expect_leak in (
            ("clean", base, False),
            ("planted", base.replace("### Miscellaneous\n", f"### Miscellaneous\n- {PLANT_ACTION}.\n", 1), True),
        ):
            md = self.tmp / f"{label}.md"
            out = self.tmp / f"{label}.pptx"
            md.write_text(text, encoding="utf-8")
            r = subprocess.run(
                [sys.executable, str(REPO / "core" / "scripts" / "fill_weekly_pptx.py"),
                 "--template", str(template), "--report", str(md), "--out", str(out)],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            errors, _ = ps.check_report(text, ps.pptx_text_of(out))
            leaks = [e for e in errors if e.startswith("LEAK (pptx)")]
            self.assertEqual(bool(leaks), expect_leak, f"{label}: {errors}")

    def test_dashboard_shows_internal_rows_but_report_pack_does_not(self) -> None:
        payload, _, _ = bd.collect(date(2026, 11, 20))
        self.assertIn("ACT-901", {a["id"] for a in payload["actions"]})  # dashboard is the internal triage view
        self.assertNotIn("ACT-901", ps.client_pack(date(2026, 11, 20)))


class ParsingContract(unittest.TestCase):
    ES = date(2026, 10, 12)

    def test_plan_week(self) -> None:
        for raw, want in (("W4-W6", (4, 6)), ("W4–W6", (4, 6)), ("W4 to W6", (4, 6)), ("W4", (4, 4))):
            self.assertEqual(mc.parse_plan_weeks(raw), want, raw)
        self.assertIsNone(mc.parse_plan_weeks("—"))

    def test_x_of_y(self) -> None:
        self.assertEqual(mc.parse_x_of_y("2 of ~8"), (2, 8))
        self.assertEqual(mc.parse_x_of_y("1 of 1"), (1, 1))
        self.assertEqual(mc.parse_x_of_y("—"), (0, 0))
        self.assertIsNone(mc.parse_x_of_y("lots"))

    def test_dates(self) -> None:
        self.assertEqual(mc.parse_date("19 Nov", self.ES), date(2026, 11, 19))
        self.assertEqual(mc.parse_date("2 Jan", self.ES), date(2027, 1, 2))  # rollover
        self.assertEqual(mc.parse_date("~18 Nov 2026", self.ES), date(2026, 11, 18))
        self.assertEqual(mc.parse_date("2026-11-19", self.ES), date(2026, 11, 19))
        self.assertIsNone(mc.parse_date("This week", self.ES))
        self.assertIsNone(mc.parse_date("TBD", self.ES))

    def test_unparseable_wbs_row_is_skipped_and_reported(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="dl-test-"))
        try:
            (tmp / "plan").mkdir()
            head = "| ID | Work item | Workstream | Owner | Plan week | Start | End | Status | x of y | Evidence | Dependency | Notes | Last updated |\n" + "|---|" * 12 + "---|\n"
            good = "| WS9.1 | Good row | Pilots | A | W4-W6 | 2 Nov | TBD | In progress | 2 of ~8 | e | d | n | 19 Nov |\n"
            bad = "| WS9.2 | Bad row | Pilots | A | later | 2 Nov | 5 Nov | In progress | 1 of 2 | e | d | n | 19 Nov |\n"
            (tmp / "plan" / "wbs-working.md").write_text("## Work items\n\n" + head + good + bad, encoding="utf-8")
            mc.set_overlay(tmp)
            skips = bd.Skips()
            rows = bd.parse_wbs(mc.load_thresholds(), skips)
        finally:
            mc.set_overlay(None)
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertEqual([r["id"] for r in rows], ["WS9.1"])
        self.assertEqual((rows[0]["baseFrom"], rows[0]["baseTo"], rows[0]["done"], rows[0]["total"]), (4, 6, 2, 8))
        self.assertTrue(rows[0].get("endTbd"))
        self.assertEqual([(s["id"], s["column"]) for s in skips.rows], [("WS9.2", "Plan week")])


if __name__ == "__main__":
    unittest.main(verbosity=2)
