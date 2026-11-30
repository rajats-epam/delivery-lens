#!/usr/bin/env python3
"""Phase 5: Cursor and GitHub Copilot bundles and the installer.
Run: python tests/test_adapters.py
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
sys.path.insert(0, str(REPO / "build"))
sys.path.insert(0, str(REPO / "core" / "scripts"))
import build_adapters as ba  # noqa: E402
import dl_common as mc  # noqa: E402
import install_adapter as ia  # noqa: E402

SKILLS = {"setup", "ingest", "digest", "check", "map", "publish-weekly", "publish-dashboard"}


def frontmatter(text: str) -> dict[str, str]:
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert m, "no frontmatter"
    out = {}
    for ln in m.group(1).split("\n"):
        k, _, v = ln.partition(":")
        out[k.strip()] = v.strip()
    return out


class Bundles(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="dl-bundles-"))
        cls.out = {}
        for tool in ba.TOOLS:
            cls.out[tool] = cls.tmp / tool
            ba.build_tool(tool, cls.out[tool])

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_skill_folders_names_and_descriptions_follow_the_shared_rules(self) -> None:
        for tool, t in ba.TOOLS.items():
            root = self.out[tool] / t["skills"]
            self.assertEqual({p.name for p in root.iterdir()}, {f"dl-{s}" for s in SKILLS}, tool)
            for d in root.iterdir():
                fm = frontmatter((d / "SKILL.md").read_text(encoding="utf-8"))
                self.assertEqual(fm["name"], d.name, f"{tool}: name must equal the folder name")
                self.assertRegex(fm["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
                self.assertLessEqual(len(fm["name"]), 64)
                self.assertTrue(0 < len(fm["description"]) <= 1024, f"{tool} {d.name}: description length {len(fm['description'])}")

    def test_argument_hint_only_where_documented(self) -> None:
        cursor = (self.out["cursor"] / ".cursor/skills/dl-ingest/SKILL.md").read_text(encoding="utf-8")
        copilot = (self.out["copilot"] / ".github/skills/dl-ingest/SKILL.md").read_text(encoding="utf-8")
        self.assertNotIn("argument-hint", cursor)
        self.assertIn("argument-hint", copilot)

    def test_no_unresolved_placeholders_or_claude_only_syntax(self) -> None:
        bad = ("{SCRIPTS}", "{SKILL:", "{EXTRACTOR}", "${CLAUDE_PLUGIN_ROOT}", "/delivery-lens:", "$ARGUMENTS", "/dl-publish weekly", "/dl-publish dashboard")
        for tool in ba.TOOLS:
            for f in self.out[tool].rglob("*"):
                if f.is_file() and f.suffix in (".md",):
                    text = f.read_text(encoding="utf-8")
                    for token in bad:
                        self.assertNotIn(token, text, f"{tool}: {f.relative_to(self.out[tool])} contains {token}")

    def test_every_command_mentioned_is_a_real_skill(self) -> None:
        for tool, t in ba.TOOLS.items():
            names = {p.name for p in (self.out[tool] / t["skills"]).iterdir()}
            for f in self.out[tool].rglob("*.md"):
                for cmd in re.findall(r"(?<![\w./-])/(dl-[a-z-]+)", f.read_text(encoding="utf-8")):
                    self.assertIn(cmd, names, f"{tool}: {f.relative_to(self.out[tool])} mentions /{cmd}")

    def test_every_script_referenced_exists_in_the_bundle(self) -> None:
        for tool in ba.TOOLS:
            missing = []
            for f in self.out[tool].rglob("*.md"):
                for name in re.findall(r"\.delivery-lens/scripts/([\w.]+\.py)", f.read_text(encoding="utf-8")):
                    if not (self.out[tool] / ".delivery-lens/scripts" / name).is_file():
                        missing.append(f"{f.name} -> {name}")
            self.assertEqual(missing, [], tool)

    def test_extractor_agent_frontmatter_per_tool(self) -> None:
        c = (self.out["cursor"] / ".cursor/agents/dl-extractor.md").read_text(encoding="utf-8")
        g = (self.out["copilot"] / ".github/agents/dl-extractor.agent.md").read_text(encoding="utf-8")
        self.assertEqual(frontmatter(c)["name"], "dl-extractor")
        self.assertNotIn("tools:", c)
        self.assertIn("model: inherit", c)
        self.assertEqual(frontmatter(g)["name"], "dl-extractor")
        self.assertNotIn("tools:", g)
        self.assertNotIn("model:", g)
        self.assertIn(".cursor/skills/dl-ingest/steps/extract.md", c)
        self.assertIn(".github/skills/dl-ingest/steps/extract.md", g)

    def test_agents_md_points_at_this_tools_paths(self) -> None:
        c = (self.out["cursor"] / "AGENTS.md").read_text(encoding="utf-8")
        g = (self.out["copilot"] / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("`.cursor/skills/dl-ingest/SKILL.md`", c)
        self.assertIn("`.github/skills/dl-ingest/SKILL.md`", g)
        self.assertIn("Scripts: `.delivery-lens/scripts`", c)
        self.assertEqual(json.loads((self.out["cursor"] / ".delivery-lens/tool.json").read_text())["tool"], "cursor")

    def test_claude_plugin_descriptions_also_fit_the_shared_limit(self) -> None:
        for f in (REPO / "adapters/claude-plugin/skills").glob("*/SKILL.md"):
            self.assertLessEqual(len(frontmatter(f.read_text(encoding="utf-8"))["description"]), 1024, f.parent.name)


class Installer(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="dl-inst-"))
        self.ws = self.tmp / "ws"
        self.ws.mkdir()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_existing_agents_md_is_preserved_and_reinstall_is_idempotent(self) -> None:
        (self.ws / "AGENTS.md").write_text("# My own rules\n\nUse tabs.\n", encoding="utf-8")
        r = ia.install("cursor", self.ws)
        self.assertEqual(r["agents_md"], "appended")
        text = (self.ws / "AGENTS.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# My own rules\n\nUse tabs.\n"))
        self.assertEqual(text.count(mc.BLOCK_START), 1)
        before = {p: p.read_bytes() for p in self.ws.rglob("*") if p.is_file()}
        r2 = ia.install("cursor", self.ws)
        self.assertEqual(r2["agents_md"], "unchanged")
        self.assertEqual(r2["new"], 0)
        self.assertEqual(before, {p: p.read_bytes() for p in self.ws.rglob("*") if p.is_file()})

    def test_dry_run_writes_nothing(self) -> None:
        r = ia.install("copilot", self.ws, dry_run=True)
        self.assertGreater(r["files"], 20)
        self.assertEqual(list(self.ws.iterdir()), [])

    def test_unrelated_files_are_never_touched(self) -> None:
        (self.ws / ".github" / "skills" / "my-skill").mkdir(parents=True)
        (self.ws / ".github" / "skills" / "my-skill" / "SKILL.md").write_text("mine", encoding="utf-8")
        (self.ws / ".github" / "copilot-instructions.md").write_text("mine too", encoding="utf-8")
        ia.install("copilot", self.ws)
        self.assertEqual((self.ws / ".github/skills/my-skill/SKILL.md").read_text(), "mine")
        self.assertEqual((self.ws / ".github/copilot-instructions.md").read_text(), "mine too")

    def test_installed_workspace_is_self_contained_and_setup_runs_from_it(self) -> None:
        ia.install("cursor", self.ws)
        env = {k: v for k, v in os.environ.items() if k != "DL_WORKSPACE"}
        r = subprocess.run(
            [sys.executable, str(self.ws / ".delivery-lens/scripts/scaffold_workspace.py"), "--dir", str(self.ws),
             "--project", "Demo", "--client", "Demo", "--client-org", "DEMO", "--start", "2026-11-02",
             "--licence-basis", "client", "--people", "EPAM=Ann;DEMO=Cy"],
            cwd=str(self.ws), env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("AGENTS.md:", r.stdout)
        self.assertFalse((self.ws / "CLAUDE.md").exists())          # not a Claude install
        self.assertEqual((self.ws / "AGENTS.md").read_text(encoding="utf-8").count(mc.BLOCK_START), 1)
        chk = subprocess.run([sys.executable, str(self.ws / ".delivery-lens/scripts/check_config.py")],
                             cwd=str(self.ws), env=env, capture_output=True, text=True)
        self.assertEqual(chk.returncode, 0, chk.stdout)
        (self.ws / "inbox/main/2026-11-03.md").write_text("Decisions\n- Cy: share data by Friday\n", encoding="utf-8")
        init = subprocess.run([sys.executable, str(self.ws / ".delivery-lens/scripts/ingest_stage.py"), "init", "2026-11-03"],
                              cwd=str(self.ws), env=env, capture_output=True, text=True)
        self.assertEqual(init.returncode, 0, init.stdout + init.stderr)
        self.assertIn("extract-mode: inline", init.stdout)
        # the default weekly slide template ships with the install too
        self.assertTrue((self.ws / ".delivery-lens/templates/weekly-template.pptx").is_file())

    def test_cli_refuses_a_missing_folder(self) -> None:
        r = subprocess.run([sys.executable, str(REPO / "build/install_adapter.py"), "--tool", "cursor", "--dir", str(self.tmp / "nope")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("is not a folder", r.stderr)


class ManagedBlock(unittest.TestCase):
    def test_created_appended_updated_unchanged(self) -> None:
        d = Path(tempfile.mkdtemp(prefix="dl-mb-"))
        try:
            p = d / "AGENTS.md"
            self.assertEqual(mc.merge_managed_block(p, "v1"), "created")
            self.assertEqual(mc.merge_managed_block(p, "v1"), "unchanged")
            self.assertEqual(mc.merge_managed_block(p, "v2"), "updated")
            self.assertIn("v2", p.read_text())
            self.assertNotIn("v1", p.read_text())
            p.write_text("# own\n", encoding="utf-8")
            self.assertEqual(mc.merge_managed_block(p, "v1"), "appended")
            self.assertTrue(p.read_text().startswith("# own\n"))
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
