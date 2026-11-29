# Delivery Lens

Turns daily meeting transcripts into a working WBS, actions and RAID, a client-safe weekly status (Markdown and PPT), and an internal HTML dashboard. Built for EPAM delivery managers; works with Claude Code, Cursor and GitHub Copilot.

**Status: Phase 1 (extract and parameterise).** The core scripts, templates and neutral skills exist and pass their tests. The tool adapters and `/dl-setup` come in later phases. See `PLAN.md`.

## Layout

| Path | What |
|---|---|
| `core/AGENTS.md` | Tool-neutral operating instructions and guardrails |
| `core/skills/` | Neutral skills: `ingest`, `publish-weekly`, `publish-dashboard` |
| `core/scripts/` | Plain Python 3 scripts (no model calls); `python-pptx` only for the PPT step |
| `core/templates/` | Default report, WBS and dashboard templates; starter logs under `workspace/` |
| `core/schemas/` | Config schema |
| `core/examples/sample-project/` | Synthetic sample project (the regression fixture) |
| `adapters/` | Per-tool adapters (later phases) |
| `tests/` | Test suites; run `./run_tests.sh` |

## Try it on the sample project

```sh
cp -R core/examples/sample-project /tmp/dl-demo && cd /tmp/dl-demo
export DL_WORKSPACE=$PWD
python3 <repo>/core/scripts/check_config.py
python3 <repo>/core/scripts/validate_ingest.py --as-of 2026-11-19
```

Everything project-specific lives in the workspace's `delivery-lens.config.json`.
