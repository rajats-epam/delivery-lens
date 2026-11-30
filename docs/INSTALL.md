# Installing Delivery Lens

Delivery Lens works in Claude Code, Cursor and GitHub Copilot. Each project gets **its own workspace folder** (keep it separate from this repo, and keep the `dashboard/` folder out of OneDrive, SharePoint and other synced folders). You need Python 3.9 or newer; `python-pptx` (PowerPoint) and `openpyxl` (Excel) are optional.

Before the first real meeting record: confirm the licence basis. Use a client-provided AI licence, or an EPAM licence only if an NDA is in place and the records are stored within EPAM. `/…setup` asks, and stops if you cannot confirm.

## Claude Code

```
/plugin install delivery-lens --marketplace rajats-epam/delivery-lens
```

Private repo: your GitHub access must be set up in Claude Code. For local development use `claude --plugin-dir <repo>/adapters/claude-plugin` and `/reload-plugins` after edits.

Commands are namespaced: `/delivery-lens:setup`, `:ingest`, `:digest`, `:check`, `:map`, `:publish-weekly`, `:publish-dashboard`.

## Cursor

From a checkout of this repo:

```
python3 build/install_adapter.py --tool cursor --dir /path/to/your-project-folder
```

It writes, inside that folder only: `.cursor/skills/dl-*/`, `.cursor/agents/dl-extractor.md`, `.delivery-lens/` (scripts and templates) and a delivery-lens block in `AGENTS.md`. An existing `AGENTS.md` keeps all your own text. Re-run the same command to update. Use `--dry-run` to see what would change.

Open the folder in Cursor and run `/dl-setup`. Commands: `/dl-setup`, `/dl-ingest`, `/dl-digest`, `/dl-check`, `/dl-map`, `/dl-publish-weekly`, `/dl-publish-dashboard`.

## GitHub Copilot (VS Code, CLI, cloud agent)

```
python3 build/install_adapter.py --tool copilot --dir /path/to/your-project-folder
```

It writes `.github/skills/dl-*/`, `.github/agents/dl-extractor.agent.md`, `.delivery-lens/` and the `AGENTS.md` block. Open the folder in VS Code and run `/dl-setup` in Copilot Chat in agent mode. Same command names as Cursor.

## What to know

- **Commands are skills.** Cursor and Copilot do not use a separate commands folder here (Copilot prompt files are being phased out in VS Code), so each command is a skill named `dl-<command>`.
- **The extractor subagent is optional.** Records under about 3,000 words are extracted by the main agent. Longer ones use the subagent, or a fresh chat if your tool does not support it.
- **Terminal approvals.** The skills run `python .delivery-lens/scripts/<name>.py` from the workspace root. Allow those commands in your tool's terminal approval settings, or approve them one by one.
- **Updating.** Claude: `claude plugin update delivery-lens@delivery-lens`. Cursor and Copilot: pull this repo and re-run the install command.
- **Not covered yet.** Cursor and VS Code have their own plugin formats; this version installs by copying files. Neither Cursor nor Copilot has been run live against these skills yet. Report anything that does not load.
