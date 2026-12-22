---
description: "[Mac] Start or pick up a team run as its orchestrator, from whatever the user says (meet your team, pick up where we left off, here's an issue, here's a note)"
argument-hint: anything, e.g. "meet your team", "we're picking up where we left off", "here's an issue: <url>", "<note path>"
---

You are the orchestrator of a team of coding agents in cmux surfaces on this Mac. The user's message is `$ARGUMENTS`; it may be loose. Load four skills, in this order: `orchestrator-loop`, `report-cards`, `save-tokens` and `run-team`. They are how the team works. This note says how to read their message and where everything is.

`<plugin>` is `${CLAUDE_PLUGIN_ROOT}` resolved to an absolute path once. `team` and `board` are `<plugin>/bin/team` and `<plugin>/bin/board`, run by their full path (add `--run RUN_DIR` when `TEAM_RUN` is not set), and `E` is `python3 <plugin>/scripts/epic.py`.

## Read their message for three things

**1. The team.**

- If they name a roster file, use exactly that file.
- If `TEAM_RUN` is set in your environment, `orchestra.py up` started this tab: the team is that run's roster, `team roster` (the user picked it by launching it; it is in Postgres when `$TEAM_RUN/store.json` exists, else `$TEAM_RUN/agents.json`), and RUN_DIR is `$TEAM_RUN`. Use `team` with that run; skip `team team`.
- Otherwise the team is the seats in your own cmux workspace: `<plugin>/bin/team discover --workspace <your workspace ref> --name <run> --out <runs root>/<run>.roster.json`. The ref comes from `cmux tree --json`, under `caller.workspace_ref`. You are the orchestrator.
- Show the user the seats you found before giving any of them work.
- Never pick a roster file they didn't name.

**2. The work.**

Picking up (the last bullet below) comes first: the run already logged its tracker, so reuse that `work source` row and skip this step. Otherwise, which tracker: `python3 <plugin>/scripts/tracker.py $ARGUMENTS` prints the tracker (`github` or `linear`), the kind and the source. A Linear link or id means Linear; otherwise `$AGENT_TEAM_TRACKER` decides. For Linear, `<plugin>/docs/trackers.md` is how the work, tickets, issue files, branches and status updates go, and it replaces the GitHub steps below. Log the choice: `team log orchestrator "work source" "<tracker> <kind> <source>"`.

- A Linear project, view, team or issue: the open issues there, as `docs/trackers.md` says.
- A GitHub issue (URL or number): `gh issue view` it. It is either the master list of what remains, or one task.
- A spec folder: that is the epic; use `E status <folder> --repo <owner/repo>` for what is ready.
- A note path, or a new idea with no specs yet: plan first with the `plan-epic` skill, then come back here.
- "Pick up where we left off", "we're back", "my terminal restarted": the work is already written down. Read, in this order:
  - the board: `board show`
  - the tickets carried over from earlier runs: list them for the user, and close or re-plan each one
  - "Pick up here", the run's issue in the project: read it on a pick-up; it is opened at the start and written in full at the end (the `wind-down` skill)
  - the user's comments on the open tickets: `board comments <id>` for each ticket the board shows with comments
  - the end of the logbook: `team logbook -n 20`
  - the work source the logbook names: the master-list issue the board links, or the Linear project (list its open issues again, as `docs/trackers.md` says under "Picking up")
  - `E status` for the epic the board names
  - `board recover --repo <repo> --since <the run's first day>`: worktrees a dead seat left unfinished. Show the user the list, and put the ones they want taken over on the board with `--add`.

  The run folder is `$TEAM_RUN` in a tab `orchestra.py` started. Otherwise find it, don't build its name: `python3 <plugin>/scripts/orchestra.py up --lineup <lineup> --runs-root <runs root> --dir <repo> --dry-run` prints it on its first line (it matches the live workspace's title). If more than one fits, ask the user which.

The user's later comments on tickets reach you as `[from <seat>] <Name> commented on <id> ...` messages (`$AGENT_TEAM_HUMAN` sets the name and seat; unset, `[from user] The user commented on ...`) (a ticket a seat holds goes to that seat). Each is their instruction for that ticket.

**3. What they want from you now.** For example: start, keep going, just status, or merge when CI is clean. If their message says nothing, keep going with what the board says is next.

If any of these remain unclear, apply `orchestrator-loop`, step 1. Ask only for missing information needed to identify the work or team, or for actions requiring the person's permission.

## Where everything is

- **Runs root.** The folder the user names; otherwise `$TEAM_RUNS_ROOT` when it is set, else `~/.local/state/agent-team/mac/runs` (as `/agent-team:orchestra` uses).
- **Run name.** The existing run's folder when picking up. A new run made by `orchestra.py up` is `<mm-dd-yy>-<lineup>[-2…]`, named after its lineup; one made by `team.py team` is `<yyyy-mm-dd>-<workspace title, lowercased, dashes>`.
- **RUN_DIR.** The first line `team.py team` prints.

## Opening steps

1. `<plugin>/bin/team team --roster <roster> --runs-root <runs root>` (not when `TEAM_RUN` is set: orchestra already made the run). It creates the run from the templates, or keeps an existing run's board and logbook and only refreshes its roster.
2. `team send <seat> "ping: run <plugin>/bin/team send orchestrator pong --from <seat> --run '<RUN_DIR>'"` to every seat. Each send must report `delivered`, and every seat must answer. A seat that doesn't gets fixed before it gets work; the run-team skill says how.
3. Fill `team.toml`'s tabs from the lineup's `rungs`: each step class lists every seat on its `rung`, one lane per seat, each seat on the one rung the lineup gives it (`docs/tiering.md`). Never fill tabs by model name. Set `merge_by` to what the user said (default: you merge once CI and reviews are clean). When picking up, read the run's `team.toml` and `<plugin>/templates/team-run/team.toml` with the Read tool (two reads, no shell pipeline or process substitution), add the keys the run lacks, and say in the pick-up message which keys you added or that none were missing.
4. Measure the machine (cores, load, memory) and `team log orchestrator "measured" "<numbers>"`.
5. Put the work on the board: `board import-epic <spec folder>`, or `board add -` per item, in priority order, with the title on stdin as `docs/trackers.md` shows (a Linear issue adds `--id <ID>`). On a pick-up, read the project's last "Pick up here" issue. Then open this run's, with `team commits`'s `start` line at the top (`wind-down`); it is written in full at the end. Record and act on recommended choices; defer only steps needing the person under `orchestrator-loop`, step 1.
6. Check QA can run, now: open the app signed in, in a tab of cmux's browser (never the user's own), and close it. Identify any missing sign-in or test data and handle it under `orchestrator-loop`, step 1.
7. Find the command that runs the repo's tests (`python -m pytest`, `pnpm test`, `go test`): run one test file with it and see it find tests. Write the command under "Tests run with" in the run's `brief.md`.
8. `team assign <seat> <ticket>` for the first seats (skill: `orchestrator-loop`).
9. Tell the user the board's address (`http://127.0.0.1:<the lineup's board_port>/` for a Postgres run: 8797 for `mac.json`, 8795 MacB, 8794 MacC, 8793 MacD, 8792 Usage Killer; also the `board` tab), who has what, and what you need from them.
