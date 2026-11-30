#!/usr/bin/env python3
"""Phase 2 checks: workspace scaffold, extract-mode and size caps, digest/check helpers, Claude plugin build.
Run: python tests/test_phase2.py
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
PLUGIN = REPO / "adapters" / "claude-plugin"


def run(script: str, *args: str, cwd: Path, env_ws: Path | None = None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "DL_WORKSPACE"}
    if env_ws:
        env["DL_WORKSPACE"] = str(env_ws)
    return subprocess.run([sys.executable, str(SCRIPTS / script), *args], cwd=str(cwd), env=env,
                          capture_output=True, text=True, encoding="utf-8")


class Scaffold(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="dl-p2-"))
        self.ws = self.tmp / "ws"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def scaffold(self, *extra: str) -> subprocess.CompletedProcess:
        return run("scaffold_workspace.py", "--dir", str(self.ws), "--project", "Demo Co", "--client", "Demo",
                   "--client-org", "DEMO", "--start", "2026-11-02", "--weeks", "6", "--licence-basis", "client",
                   "--people", "EPAM=Ann,Bo;DEMO=Cy", *extra, cwd=self.tmp)

    def test_scaffold_creates_valid_workspace(self) -> None:
        r = self.scaffold("--note-headings", "Decisions,Open questions")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for rel in ("delivery-lens.config.json", "logs/actions.md", "logs/raid.md", "logs/unconfirmed.md",
                    "plan/wbs-working.md", "plan/wbs-baseline.md", "plan/formats/wbs-template.md",
                    "AGENTS.md", "CLAUDE.md", ".gitignore", "inbox/main"):
            self.assertTrue((self.ws / rel).exists(), rel)
        cfg = json.loads((self.ws / "delivery-lens.config.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["extract"]["noteHeadings"], ["Decisions", "Open questions"])
        self.assertEqual(cfg["streams"]["streams"]["main"]["sourceType"], "meeting-notes")
        self.assertEqual(run("check_config.py", cwd=self.ws).returncode, 0)
        self.assertEqual(run("validate_ingest.py", "--no-views", cwd=self.ws).returncode, 0)
        self.assertIn("W6", (self.ws / "plan/wbs-working.md").read_text(encoding="utf-8"))

    def test_refuses_to_overwrite_and_rejects_bad_licence(self) -> None:
        self.assertEqual(self.scaffold().returncode, 0)
        r = self.scaffold()
        self.assertEqual(r.returncode, 1)
        self.assertIn("refusing to overwrite", r.stderr)
        r = run("scaffold_workspace.py", "--dir", str(self.tmp / "other"), "--project", "X", "--client", "X",
                "--client-org", "X", "--start", "2026-11-02", "--licence-basis", "none", cwd=self.tmp)
        self.assertNotEqual(r.returncode, 0)

    def test_extract_mode_inline_for_short_and_warning_when_over_cap(self) -> None:
        self.assertEqual(self.scaffold().returncode, 0)
        note = self.ws / "inbox/main/2026-11-03.md"
        note.write_text("Decisions\n- Cy: share data by Friday\n", encoding="utf-8")
        r = run("ingest_stage.py", "init", "2026-11-03", cwd=self.ws)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("extract-mode: inline", r.stdout)
        self.assertNotIn("WARN", r.stdout)
        run("ingest_stage.py", "discard", "2026-11-03", cwd=self.ws)
        note.write_text("word " * 4500, encoding="utf-8")
        r = run("ingest_stage.py", "init", "2026-11-03", "--force", cwd=self.ws)
        self.assertIn("WARN", r.stdout)
        self.assertIn("extract-mode: subagent", r.stdout)


class Helpers(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="dl-p2h-"))
        self.ws = self.tmp / "ws"
        shutil.copytree(SAMPLE, self.ws)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_digest_today_and_week(self) -> None:
        r = run("dl_digest.py", "today", "--as-of", "2026-11-19", cwd=self.ws)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Actions — today (2026-11-19)", r.stdout)
        self.assertIn("ACT-001", r.stdout)  # overdue
        r = run("dl_digest.py", "week", "--as-of", "2026-11-19", cwd=self.ws)
        self.assertIn("this week", r.stdout)

    def test_check_passes_on_sample_and_fails_without_licence(self) -> None:
        r = run("dl_check.py", "--as-of", "2026-11-19", cwd=self.ws)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("check_config.py", r.stdout)
        cfg_path = self.ws / "delivery-lens.config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["dataPolicy"]["licenceBasis"] = ""
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        r = run("dl_check.py", cwd=self.ws)
        self.assertEqual(r.returncode, 1)
        self.assertIn("licenceBasis", r.stdout)

    def test_unknown_source_type_is_a_config_error(self) -> None:
        cfg_path = self.ws / "delivery-lens.config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["streams"]["streams"]["main"]["sourceType"] = "podcast"
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        r = run("check_config.py", cwd=self.ws)
        self.assertEqual(r.returncode, 1)
        self.assertIn("sourceType", r.stdout)


class ClaudePlugin(unittest.TestCase):
    def test_generated_adapter_is_up_to_date(self) -> None:
        r = subprocess.run([sys.executable, str(REPO / "build" / "build_adapters.py"), "--check"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_manifest_and_marketplace(self) -> None:
        m = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(m["name"], "delivery-lens")
        mk = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(mk["plugins"][0]["name"], m["name"])
        self.assertTrue((REPO / mk["plugins"][0]["source"]).is_dir())

    def test_skills_have_frontmatter_and_no_unresolved_placeholders(self) -> None:
        names = set()
        for f in list(PLUGIN.glob("skills/*/SKILL.md")) + list(PLUGIN.glob("agents/*.md")):
            text = f.read_text(encoding="utf-8")
            fm = re.match(r"---\n(.*?)\n---\n", text, re.S)
            self.assertIsNotNone(fm, f)
            self.assertRegex(fm.group(1), r"(?m)^name: \S+")
            self.assertRegex(fm.group(1), r"(?m)^description: \S+")
            ident = f.parent.name if f.name == "SKILL.md" else f.stem
            self.assertEqual(fm.group(1).split("name:")[1].split("\n")[0].strip(), ident, f"{f}: name must equal the folder/file name (it becomes the command)")
            names.add(ident)
        self.assertEqual(names, {"setup", "ingest", "digest", "check", "map", "publish-weekly", "publish-dashboard", "extractor"})
        for f in list(PLUGIN.glob("skills/**/*.md")) + list(PLUGIN.glob("agents/*.md")):
            text = f.read_text(encoding="utf-8")
            for token in ("{SCRIPTS}", "{SKILLS}", "{EXTRACTOR}", "/dl-"):
                self.assertNotIn(token, text, f"{f.relative_to(REPO)} contains {token}")

    def test_every_script_referenced_by_a_skill_exists(self) -> None:
        missing = []
        for f in PLUGIN.glob("skills/**/*.md"):
            for name in re.findall(r"CLAUDE_PLUGIN_ROOT\}/scripts/([\w.]+\.py)", f.read_text(encoding="utf-8")):
                if not (PLUGIN / "scripts" / name).is_file():
                    missing.append(f"{f.relative_to(REPO)} -> {name}")
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
