#!/usr/bin/env python3
"""Generate the per-tool adapters from core/. Adapters are generated, never edited by hand.

Usage:
  python build/build_adapters.py [--check]            Claude Code plugin (committed): regenerate, or verify it is current
  python build/build_adapters.py --tool cursor --out DIR    Cursor bundle into DIR (a workspace root)
  python build/build_adapters.py --tool copilot --out DIR   GitHub Copilot bundle into DIR (a workspace root)

Claude Code plugin: skills, extractor subagent, scripts, templates and AGENTS.md are copied; placeholders are
resolved: {SCRIPTS} -> ${CLAUDE_PLUGIN_ROOT}/scripts, {SKILL:x} -> ${CLAUDE_PLUGIN_ROOT}/skills/x,
/dl-<cmd> -> /delivery-lens:<skill>.

Cursor and Copilot bundles (not committed; produced by build/install_adapter.py or --out):
  <skills dir>/dl-<skill>/SKILL.md (+ steps)   .cursor/skills or .github/skills; folder name = skill name
  <agents dir>/dl-extractor[.agent].md         .cursor/agents or .github/agents
  .delivery-lens/{scripts,templates,AGENTS.md,tool.json}   scripts and templates live in the workspace
  AGENTS.md                                    always-on rules (read natively by both tools)
Commands are skills named dl-<cmd>, so the user types /dl-ingest, /dl-setup, ...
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


TOOLS = {
    "cursor": {
        "skills": ".cursor/skills",
        "agents": ".cursor/agents",
        "agent_file": "dl-extractor.md",
        "keep_argument_hint": False,       # not documented for Cursor skills
        "agent_drop": ("tools:",),         # Cursor agents have no tools field
        "extractor": "the `dl-extractor` subagent (launch it by name) or a fresh chat",
        "label": "Cursor",
    },
    "copilot": {
        "skills": ".github/skills",
        "agents": ".github/agents",
        "agent_file": "dl-extractor.agent.md",
        "keep_argument_hint": True,        # documented for Copilot skills
        "agent_drop": ("tools:", "model:"),  # tool names differ per harness: leave to the defaults
        "extractor": "the `dl-extractor` custom agent (as a subagent) or a fresh chat",
        "label": "GitHub Copilot",
    },
}
WORKSPACE_DIR = ".delivery-lens"


def split_frontmatter(text: str) -> tuple[list[str], str]:
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        return [], text
    return m.group(1).split("\n"), text[m.end():]


def join_frontmatter(lines: list[str], body: str) -> str:
    return "---\n" + "\n".join(lines) + "\n---\n" + body


def tool_text(text: str, tool: str) -> str:
    t = TOOLS[tool]
    # a command is a skill here, so its name has no space: /dl-publish weekly -> /dl-publish-weekly
    text = text.replace("/dl-publish weekly", "/dl-publish-weekly").replace("/dl-publish dashboard", "/dl-publish-dashboard")
    text = text.replace("{SCRIPTS}", f"{WORKSPACE_DIR}/scripts")
    text = re.sub(r"\{SKILL:([a-z-]+)\}", lambda m: f"{t['skills']}/dl-{m.group(1)}", text)
    text = text.replace("{EXTRACTOR}", t["extractor"])
    return text


def tool_skill(text: str, tool: str) -> str:
    t = TOOLS[tool]
    fm, body = split_frontmatter(tool_text(text, tool))
    out = []
    for ln in fm:
        if ln.startswith("name:"):
            ln = "name: dl-" + ln.split(":", 1)[1].strip()
        if ln.startswith("argument-hint:") and not t["keep_argument_hint"]:
            continue
        out.append(ln)
    body = "\nArguments: whatever the user typed after the command name.\n" + body
    return join_frontmatter(out, body)


def tool_agent(text: str, tool: str) -> str:
    t = TOOLS[tool]
    fm, body = split_frontmatter(tool_text(text, tool))
    out = []
    for ln in fm:
        if ln.startswith("name:"):
            ln = "name: dl-" + ln.split(":", 1)[1].strip()
        if any(ln.startswith(d) for d in t["agent_drop"]):
            continue
        out.append(ln)
    return join_frontmatter(out, body)


def tool_agents_md(text: str, tool: str) -> str:
    t = TOOLS[tool]
    text = text.replace("/dl-publish weekly", "/dl-publish-weekly").replace("/dl-publish dashboard", "/dl-publish-dashboard")
    text = text.replace("Written below as `/dl-<name>`. In the Claude Code plugin the same commands are `/delivery-lens:<name>` (for example `/delivery-lens:ingest`).",
                        "Type them as `/dl-<name>` (for example `/dl-ingest`).")
    text = re.sub(r"`skills/([a-z-]+)/SKILL\.md`", lambda m: f"`{t['skills']}/dl-{m.group(1)}/SKILL.md`", text)
    text += f"""
## Where things are installed ({t['label']})

- Skills: `{t['skills']}/dl-<name>/SKILL.md`. Each command is a skill: type `/dl-<name>` (for example `/dl-ingest`).
- Scripts: `{WORKSPACE_DIR}/scripts` (the skills already use this path). Run them from the workspace root.
- Templates: `{WORKSPACE_DIR}/templates` (used by the scripts; the workspace copies live under `plan/formats/`).
- Extractor subagent: `{t['agents']}/{t['agent_file']}`. For short meeting records the main agent extracts inline, so a subagent is optional.
"""
    return text


def build_tool(tool: str, out: Path) -> list[str]:
    """Write the Cursor or Copilot bundle into `out` (a workspace root). Returns the relative paths written."""
    t = TOOLS[tool]
    written: list[str] = []

    def put(rel: str, text: str) -> None:
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text, encoding="utf-8")
        written.append(rel)

    for src in sorted((CORE / "skills").rglob("*")):
        if not src.is_file() or "__pycache__" in src.parts:
            continue
        rel = src.relative_to(CORE / "skills")
        parts = list(rel.parts)
        parts[0] = f"dl-{parts[0]}"
        text = src.read_text(encoding="utf-8")
        put(f"{t['skills']}/{'/'.join(parts)}", tool_skill(text, tool) if src.name == "SKILL.md" else tool_text(text, tool))
    for src in sorted((CORE / "agents").glob("*.md")):
        put(f"{t['agents']}/{t['agent_file']}", tool_agent(src.read_text(encoding="utf-8"), tool))
    agents_md = tool_agents_md((CORE / "AGENTS.md").read_text(encoding="utf-8"), tool)
    put("AGENTS.md", agents_md)
    put(f"{WORKSPACE_DIR}/AGENTS.md", agents_md)
    put(f"{WORKSPACE_DIR}/tool.json", json.dumps({"tool": tool, "version": VERSION}, indent=2) + "\n")
    for sub in ("scripts", "templates"):
        for src in sorted((CORE / sub).rglob("*")):
            if src.is_file() and src.name != ".DS_Store" and "__pycache__" not in src.parts:
                dst = out / WORKSPACE_DIR / sub / src.relative_to(CORE / sub)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(src, dst)
                written.append(f"{WORKSPACE_DIR}/{sub}/{src.relative_to(CORE / sub).as_posix()}")
    return written


def claude_text(text: str) -> str:
    for a, b in CLAUDE_COMMANDS:
        text = text.replace(a, b)
    text = text.replace("{SCRIPTS}", "${CLAUDE_PLUGIN_ROOT}/scripts")
    text = re.sub(r"\{SKILL:([a-z-]+)\}", lambda m: f"${{CLAUDE_PLUGIN_ROOT}}/skills/{m.group(1)}", text)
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
    ap.add_argument("--tool", choices=sorted(TOOLS))
    ap.add_argument("--out")
    args = ap.parse_args()
    if args.tool:
        if not args.out:
            print("ERROR --tool needs --out DIR", file=sys.stderr)
            return 1
        files = build_tool(args.tool, Path(args.out))
        print(f"wrote {len(files)} files for {TOOLS[args.tool]['label']} into {args.out}")
        return 0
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
