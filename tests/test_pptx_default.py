#!/usr/bin/env python3
"""Default weekly PPT template: bundled fallback, workspace override, title, RAG tiles, structure.
Run: python tests/test_pptx_default.py   (skips if python-pptx is not installed)
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    from pptx import Presentation
except ImportError:  # pragma: no cover
    Presentation = None

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "core" / "scripts" / "fill_weekly_pptx.py"
SAMPLE = REPO / "core" / "examples" / "sample-project"
BUNDLED = REPO / "core" / "templates" / "weekly-template.pptx"


def fill(ws: Path, *args: str, workspace: bool = True) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "DL_WORKSPACE"}
    if workspace:
        env["DL_WORKSPACE"] = str(ws)
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=str(ws), env=env, capture_output=True, text=True)


@unittest.skipIf(Presentation is None, "python-pptx not installed")
class DefaultTemplate(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="dl-ppt-"))
        self.ws = self.tmp / "ws"
        shutil.copytree(SAMPLE, self.ws)
        self.report = "reports/weekly/2026-11-20-weekly-status.md"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_bundled_default_exists_and_has_expected_structure(self) -> None:
        self.assertTrue(BUNDLED.is_file())
        slide = Presentation(str(BUNDLED)).slides[0]
        texts = [sh.text_frame.text for sh in slide.shapes if sh.has_text_frame]
        self.assertTrue(any(t.startswith("Key accomplishments this week") for t in texts))
        self.assertTrue(any(t.startswith("Planned for next week") for t in texts))

    def test_no_template_given_uses_bundled_default_and_project_name(self) -> None:
        out = self.ws / "reports" / "weekly" / "out.pptx"
        r = fill(self.ws, "--report", self.report, "--out", str(out))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("(bundled default)", r.stdout)
        texts = " | ".join(sh.text_frame.text for sh in Presentation(str(out)).slides[0].shapes if sh.has_text_frame)
        self.assertIn("Acme Retail Platform", texts)
        self.assertIn("Dependency on Acme (Go to Green)", texts)

    def test_out_defaults_next_to_report(self) -> None:
        r = fill(self.ws, "--report", self.report)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.ws / "reports" / "weekly" / "2026-11-20-weekly-status.pptx").is_file())

    def test_works_without_any_workspace_config(self) -> None:
        bare = self.tmp / "bare"
        bare.mkdir()
        shutil.copy(self.ws / self.report, bare / "r.md")
        r = fill(bare, "--report", "r.md", workspace=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("(bundled default)", r.stdout)

    def test_workspace_template_overrides_bundled(self) -> None:
        dst = self.ws / "plan" / "formats" / "weekly-template.pptx"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(BUNDLED, dst)
        r = fill(self.ws, "--report", self.report, "--out", str(self.tmp / "o.pptx"))
        self.assertIn("(workspace)", r.stdout)
        r = fill(self.ws, "--report", self.report, "--out", str(self.tmp / "o2.pptx"), "--template", str(BUNDLED))
        self.assertIn("(given)", r.stdout)

    def test_rag_tiles_follow_the_report(self) -> None:
        out = self.tmp / "o.pptx"
        fill(self.ws, "--report", self.report, "--out", str(out))
        xml = Presentation(str(out)).slides[0].shapes._spTree.xml
        fills = re.findall(r'srgbClr val="(2CD094|F5B400|E5484D|8A94A6)"', xml)
        self.assertIn("F5B400", fills)   # Amber (Overall, Schedule)
        self.assertIn("2CD094", fills)   # Green (Scope)
        self.assertNotIn("E5484D", fills)

    def test_missing_explicit_template_is_a_clear_error(self) -> None:
        r = fill(self.ws, "--report", self.report, "--template", str(self.tmp / "nope.pptx"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Template not found", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
