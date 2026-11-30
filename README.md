# Delivery Lens

Turns daily meeting transcripts into a working WBS, actions and RAID, a client-safe weekly status (Markdown and PPT), and an internal HTML dashboard. Built for EPAM delivery managers; works with Claude Code, Cursor and GitHub Copilot.

**Status: Phase 6 (pilot preparation).** Guide: `docs/DM-GUIDE.md`; pilot: `docs/PILOT.md`; data check: `docs/SECURITY-CHECK.md`. Core scripts, skills, the Claude Code plugin, the weekly publish path with a bundled EPAM-branded default slide, the dashboard, and own-format support (Excel/CSV/Markdown WBS and action log, report headings, PPT templates, SoW seeding) exist and pass their tests. Cursor and GitHub Copilot install by copying (`build/install_adapter.py`); see `docs/INSTALL.md`. See `PLAN.md`.

## Install

See `docs/INSTALL.md` for Claude Code, Cursor and GitHub Copilot. Claude Code in one line:

```
/plugin install delivery-lens --marketplace rajats-epam/delivery-lens
```

(Private repo: the installing user needs GitHub access.) For local development: `claude --plugin-dir adapters/claude-plugin`, then `/reload-plugins` after edits. Start with `/delivery-lens:setup` in an empty project folder. Regenerate the plugin after changing `core/` with `python3 build/build_adapters.py`.

## Layout

| Path | What |
|---|---|
| `core/AGENTS.md` | Tool-neutral operating instructions and guardrails |
| `core/skills/` | Neutral skills: `ingest`, `publish-weekly`, `publish-dashboard` |
| `core/scripts/` | Plain Python 3 scripts (no model calls); `python-pptx` only for the PPT step |
| `core/templates/` | Default report, WBS and dashboard templates; starter logs under `workspace/` |
| `core/schemas/` | Config schema |
| `core/examples/sample-project/` | Synthetic sample project (the regression fixture) |
| `adapters/claude-plugin/` | Generated Claude Code plugin (do not edit by hand) |
| `build/` | `build_adapters.py` generates the adapters from `core/`; `install_adapter.py` installs the Cursor or Copilot bundle into a workspace |
| `tests/` | Test suites; run `./run_tests.sh` |

## Try it on the sample project

```sh
cp -R core/examples/sample-project /tmp/dl-demo && cd /tmp/dl-demo
export DL_WORKSPACE=$PWD
python3 <repo>/core/scripts/check_config.py
python3 <repo>/core/scripts/validate_ingest.py --as-of 2026-11-19
```

Everything project-specific lives in the workspace's `delivery-lens.config.json`.
