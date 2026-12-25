# issue-lanes

Carry a list of GitHub issues to ready-to-merge PRs in parallel, one issue per lane, on one Mac. An orchestrator builds the queue from what you name (an issue, a label, a master-list issue), hands each lane one issue, and grades the result. Each lane checks the bug still happens, plans, builds, opens the PR and carries it through review. Lanes never merge; you or the orchestrator do.

It runs on agent-team's engine (the board, messages, logbook and report cards), so install both:

```
/plugin marketplace add davidbzyk/agent-teams
/plugin install agent-team@agent-teams
/plugin install issue-lanes@agent-teams
```

## Start the lanes

In a terminal inside the cmux app, from the root of your clone of the repo (`cd agent-teams`):

```
plugins/agent-team/launch/lanes --dry-run --dir ~/Projects/my-repo   # each seat's command; starts nothing
plugins/agent-team/launch/lanes --dir ~/Projects/my-repo
```

`--dir` defaults to the current directory. `/issue-lanes:lanes` does the same from inside Claude Code. The launcher runs `scripts/lanes_up.py`, which finds agent-team beside it in a clone or in the plugin cache (`lanes_up.py --agent-team` prints the folder; `AGENT_TEAM_DIR` overrides it).

To watch lanes that run on another Mac, start them there first, then run `plugins/agent-team/launch/lanes --view-from <host>` in this Mac's cmux, where `<host>` is that Mac's ssh name. It opens a workspace of its own, `Issue Lanes (<host>)`, with a tab per running seat, each attached over ssh with `cmux local-tmux attach <seat> --headless`, and shows the board page in the board tab when that Mac serves it. It starts, types into and closes nothing, so closing the view only detaches. Run it again to replace the view, for example after this Mac restarts. Seats are always started on their own Mac, where they have its logins.

You get the `Issue Lanes` workspace: `orchestrator`, `lane1` to `lane10`, `watch` (a Haiku seat that keeps an eye on the machine and the board) and `board`. Each seat is a `cmux local-tmux` session with its own tab, so it keeps running when the tab closes or cmux quits. Run the launcher again to reopen missing tabs; it types nothing into a seat that is already running. Then, in the orchestrator tab:

```
/issue-lanes:start-team work the bugs label
```

or a master-list issue URL, or `pick up where we left off`. `/issue-lanes:start-lanes` is the same command.

The Codex seat on XHIGH and HIGH is GPT-6.3 Astra at high effort (`lane4` here, the `astra` tab in alert triage), where GPT-6.2 Sol sat before. A running seat keeps the model it was started with until `--fresh` restarts it. An alert-triage team started before the change runs Sol in a tab named `sol`, which the new lineup no longer lists: a top-up stops and names it, and `--fresh --run <that run>` closes it with the rest. A plain `--fresh` starts a new run that has no record of it and leaves it running, so close it with `cmux local-tmux close triage-sol`. The same holds for any seat a lineup of your own drops.

When an update changes a model in the roster, lanes and alert-triage seats already running keep the old one until `--fresh` restarts them, and a CLI API proxy must list the new one first ([agent-team README](../agent-team/README.md#your-own-cli-api-proxy)). The Gemini lane runs `gemini-helium-high`, named with no `4`, unlike `gemini-4-neon-high`.

Requirements: macOS with cmux, `tmux`, `python3` 3.14 or newer, `gh` logged in, and the CLIs in `lineups/lanes-roster.json` (`claude`, `codex`, `agy`, `cursor-agent`, `pi`). Postgres is needed while the lineup has a `store` (it does by default); without one the record stays in the run folder's files. The roster starts the CLIs with their permission prompts off (`claude --dangerously-skip-permissions`, `codex --dangerously-bypass-approvals-and-sandbox`, `agy --dangerously-skip-permissions`, `cursor-agent --yolo`). Each seat's `command` is yours to edit, and the lanes run with your own credentials in the repo you give them. Changing models and restarting seats work as in [agent-team's README](../agent-team/README.md#lineups-and-rosters).

## Runs and the board

Runs live under `$TEAM_RUNS_ROOT`, else `~/.local/state/agent-team/lanes/runs`. The record is in Postgres, in the same database as the Mac team's (the lineup's `store`); make it once per Mac with `plugins/agent-team/launch/mac --setup-db`. The orchestrator records and acts on recommended in-scope choices; a lane only defers steps needing your own action or explicit permission with `--human`, freeing the seat. The `board` tab runs `board.py show` every 15 seconds, and serves the live board, where you can comment on any ticket, at `http://<this Mac's tailnet name>:8799/` for any device on your tailnet, or at `http://127.0.0.1:8799/` without Tailscale. Take `store` out of the lineup to keep the record in the run folder's files instead, with no comments. Switch either way with `--fresh`: it ends the running seats and their workspace, then starts every seat on the new run. Without it, a switch to Postgres is refused when the run it would take up keeps its record in files, as is a start on a new Postgres run while seats run on another, and a switch to files leaves the seats still running on the Postgres run while the ones it starts go on the new one.

New runs default hard, database and review work to HIGH in `team.toml`; existing runs keep their own settings. A defect-class stop still requires a redesign ruling, but does not by itself change the issue's class or rung.

| Option | What it does |
|---|---|
| `--fresh` | ends every seat's session and the workspace, then starts the lineup in a new run folder (the old one is kept) |
| `--roster` | starts nothing; rewrites the roster from the seats that are running, for seats you restarted by hand |
| `--run`, `--runs-root`, `--workspace`, `--lineup` | override the defaults |

Lanes end the way every team does: at the end of its wind-down the orchestrator runs `team done`, which ends every lane's session and closes the workspace. It then saves the run, every lane's session logs and the board's rows under `~/.local/share/agent-team-runs/<lineup>/`, where a skill-refinement loop reads them. agent-team's README has the details: [How a team ends, and what is saved](../agent-team/README.md#how-a-team-ends-and-what-is-saved).

## QA after release

After a release, a MEDIUM-or-higher lane other than the builder checks the change on the running app. The build ticket closes at merge, but the QA ticket and tracker issue stay open until QA passes; changes with nothing running to check close at merge with a recorded reason, as described in [agent-team's QA section](../agent-team/README.md#qa-on-released-work). For an existing run without the `qa` class, first copy the template's `[steps.qa]` block into its `team.toml`.

## Files

| Path | What it is |
|---|---|
| `lineups/lanes.json`, `lineups/lanes-roster.json` | the lanes' lineup and models |
| `scripts/lanes_up.py` | starts the seats (also used by agent-team's `launch/alert-triage`) |
| `scripts/pr_round.py` | compact PR review rounds |
| `../agent-team/bin/board`, `../agent-team/bin/team` | the board and messages, shared with agent-team; its README lists the commands |
| `skills/run-lanes` | how the orchestrator runs the lanes: queue, seats by rung, the defect-class stop, memory limits on a 16 GB Mac, grading |
| `templates/lanes/brief.add.md` | added to the end of agent-team's seat brief, which each lane reads before every issue: the `PR` helper for review threads and this Mac's limits: serial test gates, the UI token, nothing left running, a scratch folder per lane |

## pr_round.py

A lane spends its calls on fixes, so its review rounds go through one small tool that shells out to `gh`. Every command takes `--repo OWNER/REPO` (default: the current repo). Exit codes: 0 ok, 1 a GitHub call failed, 2 bad input.

- `pr_round.py threads 12` lists unresolved review threads one per line (`--all` for every thread, `--out FILE` or `--json` for the full JSON).
- `pr_round.py apply 12 plan.json` posts replies and resolves threads from a plan of `{"thread_id", "root_comment_id", "body" or "body_file", "resolve"}` entries. The plan is checked against the PR's real threads before any write, `body_file` must stay inside the plan's folder, threads already resolved are skipped, and it refuses to run while you have a pending review. `--dry-run` makes no calls.
- `pr_round.py status 12` is the PR in at most eight lines: state, merge state, review decision, head, unresolved threads, check counts, and the failing and pending checks.

## Tests

```
uv run --with pytest pytest -q tests
```

Run it in this folder. The tests run against fake `gh`, `cmux`, `tmux` and `tailscale` commands; nothing reaches GitHub or a real terminal.
