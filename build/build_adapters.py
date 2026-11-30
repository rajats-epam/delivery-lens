#!/usr/bin/env python3
"""Generate the per-tool adapters from core/. Adapters are generated, never edited by hand.

Usage: python build/build_adapters.py [--check]
  (no flag)  regenerate adapters/claude-plugin and .claude-plugin/marketplace.json
  --check    exit 1 if the committed adapter files differ from a fresh build (for CI / tests)

Claude Code plugin: skills, extractor subagent, scripts, templates and AGENTS.md are copied;
placeholders are resolved: {SCRIPTS} -> ${CLAUDE_PLUGIN_ROOT}/scripts, {SKILLS} -> ${CLAUDE_PLUGIN_ROOT}/skills,
/dl-<cmd> -> /delivery-lens:<skill>. Cursor and GitHub Copilot adapters come in a later phase.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CORE = REPO / "core"
PLUGIN_NAME = "delivery-lens"
VERSION = "0.2.0"
DESCRIPTION = (
    "Turns daily meeting notes into a working WBS, actions and RAID, a client-safe weekly status (Markdown and PPT) "
    "and an internal HTML dashboard."
)

# core command spelling -> Claude skill name (longest first)
CLAUDE_COMMANDS = [
    ("/dl-publish weekly", "/delivery-lens:publish-weekly"),
    ("/dl-publish dashboard", "/delivery-lens:publish-dashboard"),
    ("/dl-ingest", "/delivery-lens:ingest"),
    ("/dl-setup", "/delivery-lens:setup"),
    ("/dl-digest", "/delivery-lens:digest"),
    ("/dl-check", "/delivery-lens:check"),
    ("/dl-map", "/delivery-lens:map"),
]
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store")


def claude_text(text: str) -> str:
    for a, b in CLAUDE_COMMANDS:
        text = text.replace(a, b)
    text = text.replace("{SCRIPTS}", "${CLAUDE_PLUGIN_ROOT}/scripts").replace("{SKILLS}", "${CLAUDE_PLUGIN_ROOT}/skills")
    text = text.replace("{EXTRACTOR}", f"the `{PLUGIN_NAME}:extractor` subagent")
    text = text.replace("`AGENTS.md`", "`${CLAUDE_PLUGIN_ROOT}/AGENTS.md`")
    return text


def add_arguments_line(text: str) -> str:
    """Insert the invocation arguments right after the frontmatter."""
    m = re.match(r"(---\n.*?\n---\n)", text, re.S)
    if not m:
        return text
    return m.group(1) + "\nInvoked with arguments: `$ARGUMENTS`\n" + text[m.end():]


def build_claude(out: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    (out / ".claude-plugin").mkdir(parents=True)
    manifest = {
        "name": PLUGIN_NAME,
        "displayName": "Delivery Lens",
        "version": VERSION,
        "description": DESCRIPTION,
        "keywords": ["delivery", "wbs", "raid", "status-report", "meeting-notes"],
    }
    (out / ".claude-plugin" / "plugin.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    for src in sorted((CORE / "skills").rglob("*")):
        if not src.is_file() or "__pycache__" in src.parts:
            continue
        dst = out / "skills" / src.relative_to(CORE / "skills")
        dst.parent.mkdir(parents=True, exist_ok=True)
        text = claude_text(src.read_text(encoding="utf-8"))
        if src.name == "SKILL.md":
            text = add_arguments_line(text)
        dst.write_text(text, encoding="utf-8")

    (out / "agents").mkdir()
    for src in sorted((CORE / "agents").glob("*.md")):
        (out / "agents" / src.name).write_text(claude_text(src.read_text(encoding="utf-8")), encoding="utf-8")

    shutil.copytree(CORE / "scripts", out / "scripts", ignore=IGNORE)
    shutil.copytree(CORE / "templates", out / "templates", ignore=IGNORE)
    shutil.copy(CORE / "AGENTS.md", out / "AGENTS.md")


def marketplace_json() -> str:
    data = {
        "name": PLUGIN_NAME,
        "owner": {"name": "rajats-epam"},
        "description": "Delivery Lens plugins",
        "plugins": [
            {"name": PLUGIN_NAME, "source": "./adapters/claude-plugin", "description": DESCRIPTION}
        ],
    }
    return json.dumps(data, indent=2) + "\n"


def tree_digest(root: Path) -> dict[str, bytes]:
    """File contents by relative path, ignoring OS clutter (.DS_Store) and Python caches."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file() and p.name != ".DS_Store" and "__pycache__" not in p.parts}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    target = REPO / "adapters" / "claude-plugin"
    market = REPO / ".claude-plugin" / "marketplace.json"
    if args.check:
        with tempfile.TemporaryDirectory() as tmp:
            fresh = Path(tmp) / "claude-plugin"
            build_claude(fresh)
            same = target.is_dir() and tree_digest(fresh) == tree_digest(target)
            same = same and market.is_file() and market.read_text(encoding="utf-8") == marketplace_json()
        print("adapters up to date" if same else "adapters are stale: run python build/build_adapters.py")
        return 0 if same else 1
    build_claude(target)
    market.parent.mkdir(parents=True, exist_ok=True)
    market.write_text(marketplace_json(), encoding="utf-8")
    print(f"wrote {target.relative_to(REPO)} and {market.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
