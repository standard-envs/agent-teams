---
description: "[Mac] Start (or top up) the agent team as tabs of one cmux workspace on this Mac, from a lineup, with the board as a tab"
argument-hint: "[repo dir] [lineup file] [--dry-run]"
---

Load the `orchestra` skill and start the team. The user's words: `$ARGUMENTS`.

- **Lineup**: the file they name. If they name none, it is `<plugin>/lineups/mac.json`, which takes its seats from `<plugin>/lineups/mac-roster.json` (Opus orchestrator at high effort, Opus, Sonnet, Haiku, three Codex, Antigravity Helium, Cursor on Grok 4.7 High, Antigravity Neon and DeepSeek Flash on pi), and you say so in one line.
- **Repo dir**: the directory they name, else the current one.
- **Runs root**: the folder they name, else `$TEAM_RUNS_ROOT` when it is set, else `~/.local/state/agent-team/mac/runs` (what `launch/mac` uses).

`<plugin>` is `${CLAUDE_PLUGIN_ROOT}` resolved to an absolute path.

1. `python3 <plugin>/scripts/orchestra.py up --lineup <lineup> --runs-root <runs root> --dir <repo> --dry-run`, and show the user the run folder and the tabs.
2. Unless they asked only for the dry run: the same command without `--dry-run`.
3. Report RUN_DIR, the board tab, and any missing tab. In the orchestrator tab, the user then starts the work with `/agent-team:start-team` and whatever they want to say.
