# agent-team

When you put several coding agents on one change (a few Claude Code sessions, a couple of Codex ones, Gemini, Cursor), the hard part is keeping track: who is on which piece, which PR is waiting on review, what a crashed session left half done, which model is actually doing good work. agent-team gives that team a shape. One agent is the orchestrator, every other agent is a seat with a known model, and they all share a board of tickets, a message channel and a logbook.

![The board page during a Mac run: tickets taken, waiting on the user, and scores by model](../../docs/media/board-tickets.png)

It runs in three setups:

| Setup | Where the seats run | What a seat is | Start it with |
|---|---|---|---|
| Mac | your Mac | a tab of one cmux workspace, `Mac Orchestra` | `launch/mac` |
| Linux server | a Linux machine, viewed from its desktop or from the Mac | a tmux session | `launch/server`, `launch/server-from-mac` |
| Issue lanes | your Mac | a cmux local-tmux session with its own tab, workspace `Issue Lanes` | `launch/lanes` (with the issue-lanes plugin) |

A fourth team, Alert Triage, is the issue-lanes engine with its own lineup (`launch/alert-triage`).

The deeper setup pages are [docs/mac.md](docs/mac.md) and [docs/server.md](docs/server.md).

## How it works

1. **A launcher starts the seats.** It reads a lineup (which tabs, which workspace, where the record lives) and a roster (which model and command each seat runs). It types each seat's start line and nothing else. Run again, it starts only the seats that are missing and leaves running ones alone, so the same command also brings a team back.
2. **You kick off the orchestrator.** In the `orchestrator` tab you type a slash command with what you want done. The orchestrator turns it into tickets, hands them out by model, approves plans and PRs on their `## For approval` block, diff stat and review count, and grades what comes back.
3. **Seats work through the board.** A seat takes a ticket, writes a plan and waits for approval, builds in its own worktree, opens a PR and puts the ticket back for review. `board.py` and `team.py` know which seat and run they are in from `TEAM_SEAT` and `TEAM_RUN`, which the launcher sets in every tab.
4. **The record stays.** The board, comments, logbook, ledger and messages live in Postgres and roll from run to run. Without Postgres they live in the run folder as files. Either way a restart loses nothing but the agents' conversations.

## Before you run it

The shipped rosters start every agent CLI with its permission prompts off:

- `claude --dangerously-skip-permissions`
- `codex --dangerously-bypass-approvals-and-sandbox`
- `agy --dangerously-skip-permissions`
- `cursor-agent --yolo`

Each seat's `command` in the roster is yours to edit. The agents run with your own credentials (your CLI logins, your `gh` token, your git identity) in the repo you start them in.

## Requirements

| What | Mac and issue lanes | Linux server |
|---|---|---|
| OS and terminal | macOS with the [cmux](https://github.com/manaflow-ai/cmux) app | Debian or Ubuntu with `tmux`; Ptyxis for the desktop view |
| Python | `python3` 3.14 or newer on your PATH (the macOS system Python is too old) | `/usr/bin/python3` 3.14 or newer |
| Record | Homebrew `postgresql@18` and `psql` for every Mac lineup (issue lanes and alert triage too), or [files](docs/mac.md#running-on-files-instead) | Postgres, installed by `launch/server --setup-db` (needs `sudo` and `apt-get`) |
| Board | served on 127.0.0.1; issue lanes serve theirs on the tailnet when Tailscale runs | Tailscale, since the board is served on the tailnet only |
| Other tools | `git`, `gh` (logged in); `tmux` for issue lanes and alert triage, which type into their sessions with it | `git`, `gh`, `jq`, `lsof` (to see the servers a seat left up), `zsh` at `/usr/bin/zsh`; `ssh` from the Mac for the Mac view |
| Agent CLIs | whichever the roster names: `claude`, `codex`, `agy`, `cursor-agent`, `pi` | the same |

The scripts use only the Python standard library. Postgres is reached through `psql`. The Mac and lanes launchers refuse to start when a roster names a CLI that is not on your PATH; [drop it from the lineup](#drop-a-cli-you-dont-have) first.

## Install

In Claude Code:

```
/plugin marketplace add davidbzyk/agent-teams
/plugin install agent-team@agent-teams
/plugin install issue-lanes@agent-teams
```

Installing them gives you the slash commands (`/agent-team:start-team`, `/agent-team:start-backlog`, `/agent-team:plan-epic`, `/agent-team:orchestra`, `/issue-lanes:lanes`, `/issue-lanes:start-team`). Install them on every machine whose orchestrator you will talk to, the server included.

The launchers are plain scripts. Run them from a clone of the repo:

```
git clone https://github.com/davidbzyk/agent-teams.git ~/Projects/agent-teams
cd ~/Projects/agent-teams/plugins/agent-team
```

Every command below runs from that folder. The installed copy works too (Claude Code keeps it under `~/.claude/plugins/cache/agent-teams/agent-team/<version>/`), and `launch/lanes` finds issue-lanes in either layout. Set `ISSUE_LANES_DIR` or `AGENT_TEAM_DIR` to point one plugin at the other by hand.

## Quick start

The commands below run from this plugin's folder in your clone: `cd agent-teams/plugins/agent-team`.

### Mac

In a terminal inside the cmux app:

```
launch/mac --setup-db                     # once: the Postgres database (see docs/mac.md, or run on files)
launch/mac --dry-run ~/Projects/my-repo   # the run, each tab's command and the board URL; starts nothing
launch/mac ~/Projects/my-repo             # start, or top up a running team
```

The argument is the repo every seat starts in (default: the current directory). You get the `Mac Orchestra` workspace with an `orchestrator` tab, `agent1` to `agent10`, and a `board` tab on `http://127.0.0.1:8797/`. In the orchestrator tab:

```
/agent-team:start-team meet your team
```

or `here's an issue: <url>`, a note's path, or `pick up where we left off`. `/agent-team:orchestra ~/Projects/my-repo` starts the same team from inside Claude Code.

A new run is named after its lineup and the day: `12-12-26-mac` for `lineups/mac.json`, `12-12-26-mac-b` for `lineups/mac-b.json`. A second run of one lineup that day is `-2`, `-3`. A launch into a workspace that already has a run picks that run up instead. Runs started on another Mac, and issue lanes, are named after their host.

### A second Mac team (MacB)

`lineups/mac-b.json` is a second Mac team that runs beside the first: the same roster, its own `Mac Trace To Skill` workspace, its own database (`agent_team_b`) and a board on `http://127.0.0.1:8795/`. Point `launch/mac` at it:

```
AGENT_TEAM_MAC_LINEUP=lineups/mac-b.json launch/mac --setup-db                     # once: its database
AGENT_TEAM_MAC_LINEUP=lineups/mac-b.json launch/mac --dry-run ~/Projects/my-repo
AGENT_TEAM_MAC_LINEUP=lineups/mac-b.json launch/mac ~/Projects/my-repo
```

Then `/agent-team:start-team` in its orchestrator tab, as above. Without the variable, `launch/mac` starts or tops up the first team. A run is matched to its team by workspace and each team keeps its own database, so the two never pick up each other's run or tickets.

### A Mac team with a Neon orchestrator (MacC)

`lineups/mac-c.json` is a third Mac team: the same roster, with its `neon` seat (Gemini Neon on `agy`, at high effort) as the orchestrator, by the lineup's `"orchestrator": "neon"`. Its `"orchestrator_env"` sets environment variables for the orchestrator seat alone (put in front of its command with `env`, on the Mac and the server launchers; its values are written into the run folder's `lineup.json` like every seat's command, so never put a secret in it, as [SECURITY.md](../../SECURITY.md) says of run folders): here `AGY_CLI_AUTO_COMPACT_OVERRIDE=800K`, so agy compacts the orchestrator's conversation at 800k tokens (agy's `/context` shows it). That value is the maintainer's setting for this team, set 2026-12-11; without it agy shows only "Auto-compact at server default", with no number. It has its own `Mac C` workspace, database (`agent_team_c`) and board on `http://127.0.0.1:8794/`. Start it as MacB, with `lineups/mac-c.json`:

```
AGENT_TEAM_MAC_LINEUP=lineups/mac-c.json launch/mac --setup-db                     # once: its database
AGENT_TEAM_MAC_LINEUP=lineups/mac-c.json launch/mac --dry-run ~/Projects/my-repo
AGENT_TEAM_MAC_LINEUP=lineups/mac-c.json launch/mac ~/Projects/my-repo
```

In `agy` the command is `/agent-team:agent-team-cmd-start-team`: every `agy` seat gets the plugin installed in its own home at each start (`agy plugin install`), each command as a skill, without the hooks `agy` converts from Claude's, since its hooks come from `--add-dir hooks/antigravity`.

The Neon seat on the roster is also a seat of this team (`agent9`); leave it out with `"without": ["neon"]` in the lineup.

### A Mac team with an Astra orchestrator (MacD)

`lineups/mac-d.json` is a fourth Mac team: the same roster, with its `astra` seat (GPT-6.3 Astra on `codex`, at high effort) as the orchestrator, by the lineup's `"orchestrator": "astra"`. It has its own `Mac D` workspace, database (`agent_team_d`) and board on `http://127.0.0.1:8793/`. Start it as MacC, with `lineups/mac-d.json`:

```
AGENT_TEAM_MAC_LINEUP=lineups/mac-d.json launch/mac --setup-db                     # once: its database
AGENT_TEAM_MAC_LINEUP=lineups/mac-d.json launch/mac --dry-run ~/Projects/my-repo
AGENT_TEAM_MAC_LINEUP=lineups/mac-d.json launch/mac ~/Projects/my-repo
```

`codex` has no plugin installed, since its hooks come from `hooks/codex` and an installed copy would run them a second time, so give the orchestrator the command's file as its first message, with `<plugin>` as the plugin folder's absolute path:

```
Read <plugin>/commands/start-team.md and follow it as the orchestrator. <plugin> is the plugin folder. My message: meet your team
```

The Astra seat is also a builder seat of this team (`agent4`). With Sol gone from the roster, each MacD builder from `agent4` on sits one seat lower than before (`agent5` was Astra and is now Terra), so a MacD started before that change is restarted as a new run, not topped up in place: a ticket held under a seat name would otherwise pass to the model that seat now runs.

### An all-Claude heavy team (Usage Killer)

`lineups/mac-usage-killer.json` is a fifth Mac team, for work worth a lot of Claude usage: an Opus orchestrator at xhigh over ten Claude seats, three Opus at xhigh (`agent1` to `agent3`), two Opus at high (`agent4`, `agent5`), three Sonnet at xhigh (`agent6` to `agent8`), and Haiku at xhigh (`agent9`) and max (`agent10`). It lists its own `agents`, since a roster holds each model once, so change its models in the lineup itself. It has its own `Usage Killer` workspace, database (`agent_team_usage_killer`) and board on `http://127.0.0.1:8792/`. Start it as MacB, with `lineups/mac-usage-killer.json`:

```
AGENT_TEAM_MAC_LINEUP=lineups/mac-usage-killer.json launch/mac --setup-db                     # once: its database
AGENT_TEAM_MAC_LINEUP=lineups/mac-usage-killer.json launch/mac --dry-run ~/Projects/my-repo
AGENT_TEAM_MAC_LINEUP=lineups/mac-usage-killer.json launch/mac ~/Projects/my-repo
```

Then `/agent-team:start-team` in its orchestrator tab.

### Linux server, viewed from the Mac

On the server, once, with the clone at `~/Projects/agent-teams`:

```
launch/server --setup-db                      # Postgres cluster on port 5433, database and schema
launch/server --dry-run ~/Projects/my-repo    # new run or reconnect, the board URL, each seat
```

The repo path you give becomes the run's repo, the one the PR queue watches. On a reconnect with no path (here, `launch/server-from-mac` without `--directory`), the run keeps the repo it has.

On the Mac, in a terminal inside the cmux app:

```
launch/server-from-mac --check                          # tests the ssh route; starts nothing
launch/server-from-mac --directory ~/Projects/my-repo   # a path on the server
```

`--check` reads the server's lineup and board address over ssh and starts nothing on either machine. The second command opens an `Orchestra` workspace with one tab per seat, each attached to its tmux session over ssh, and the board beside them. The Mac reaches the server as the ssh host `server` (add a `Host server` entry to `~/.ssh/config`, with key login) and expects the clone at `~/Projects/agent-teams` there. Change either in `lineups/server.json` (`ssh_host`, `host_repo`). At the server's own desktop, `launch/server ~/Projects/my-repo` opens Ptyxis tabs instead.

In the orchestrator tab: `/agent-team:start-backlog` to work a `brief.md` the lineup's `templates` supplies, `/agent-team:start-backlog <Linear project URL>` to work a Linear project, or `/agent-team:start-backlog <issue URL>` to work a GitHub issue. Details in [docs/server.md](docs/server.md); trackers in [docs/trackers.md](docs/trackers.md).

### Issue lanes

In a terminal inside the cmux app:

```
launch/lanes --dry-run --dir ~/Projects/my-repo
launch/lanes --dir ~/Projects/my-repo
```

`--dir` defaults to the current directory. In the orchestrator tab: `/issue-lanes:start-team work the bugs label` (or a master-list issue URL, or `pick up where we left off`). See [../issue-lanes/README.md](../issue-lanes/README.md).

### Alert triage

Write the "The job" section of `templates/alert-triage/brief.md` first: what the team does each round, what counts as done, and what it never touches. Until you do, the seats ask the orchestrator before starting anything. Then, inside cmux:

```
launch/alert-triage --dry-run --dir ~/Projects/my-repo
launch/alert-triage --dir ~/Projects/my-repo
```

It opens the `Alert Triage` workspace: `orchestrator`, `opus`, `sonnet`, `haiku`, `astra`, `terra`, `luna`, `deepseek`, `grok` and `board`. Its sessions are named `triage-<seat>`, so it can run beside the issue lanes on the same Mac, and its board uses port 8798. Its seats and models are listed in `lineups/alert-triage.json` itself, so the rosters do not affect it.

In its orchestrator tab, name the lineup when you start the work: `/issue-lanes:start-team lineup <this folder>/lineups/alert-triage.json, <what to triage>`. Without it, `start-team` reads the issue lanes' lineup and coordinates their seats instead of the `triage-*` ones.

### Plan a big change first

`/agent-team:plan-epic <note>` works on any machine. It turns your note into an epic: a README and one spec per PR, with rounds of questions for you, each carrying a recommendation. When the specs are settled, `board.py import-epic <epic folder>` puts one ticket per spec on the board.

## The person running the team

Set your name once, in the shell profile of every machine that runs a team:

```
export AGENT_TEAM_HUMAN="Sam"
```

- Your seat on the board is the name in lower case (`sam`). Like the orchestrator, that seat may act on any ticket and grade.
- The orchestrator takes recommended in-scope decisions, records why on the ticket and tracker, and moves on. Steps needing your own action or explicit permission are recorded in the board's waiting column and in the end-of-run "Pick up here"; `board.py block <id> "<step>" --human --needs <money|access|publish|keys|delete|outside>` puts the unfinished step in the waiting column without holding a seat.
- Your comments reach seats as `[from sam] Sam commented on T12 ...`.
- In an epic, a spec's questions for you go under any `## For ...` heading. The template writes `## For the user`; you may put your name there instead. `epic.py questions` gathers the open ones, and `epic.py` JSON lists them under `for_human`.

Unset, the seat is `user` and the text says "the user". The board server and the seats read the variable when they start, so restart them after changing it.

## Lineups and rosters

Each setup reads a lineup, and the lineup names a roster:

| Setup | Lineup | Roster |
|---|---|---|
| Mac | `lineups/mac.json` (or `$AGENT_TEAM_MAC_LINEUP`) | `lineups/mac-roster.json` |
| MacB | `lineups/mac-b.json`, through `$AGENT_TEAM_MAC_LINEUP` | `lineups/mac-roster.json` |
| MacC | `lineups/mac-c.json`, through `$AGENT_TEAM_MAC_LINEUP` | `lineups/mac-roster.json`, with its `neon` seat as the orchestrator |
| MacD | `lineups/mac-d.json`, through `$AGENT_TEAM_MAC_LINEUP` | `lineups/mac-roster.json`, with its `astra` seat as the orchestrator |
| Usage Killer | `lineups/mac-usage-killer.json`, through `$AGENT_TEAM_MAC_LINEUP` | none: it lists its own `agents` |
| Linux server | `lineups/server.json` (or `$AGENT_TEAM_SERVER_LINEUP`) | `lineups/server-roster.json` |
| Linux server, all-Claude heavy team | `lineups/server-usage-killer.json`, through `$AGENT_TEAM_SERVER_LINEUP`, in place of `server.json` ([docs/server.md](docs/server.md#an-all-claude-heavy-team-on-the-server)) | none: it lists its own `agents` |
| Linux server B | `lineups/server-b.json`, through `$AGENT_TEAM_SERVER_LINEUP` | `lineups/server-roster.json` |
| Linux server B, Neon orchestrator | `lineups/server-b-neon.json`, through `$AGENT_TEAM_SERVER_LINEUP`, in place of `server-b.json` ([docs/server.md](docs/server.md#server-b-with-a-neon-orchestrator)) | `lineups/server-roster.json`, with its `neon` seat as the orchestrator |
| Linux server B, Grok orchestrator | `lineups/server-b-grok.json`, through `$AGENT_TEAM_SERVER_LINEUP`, in place of `server-b.json` ([docs/server.md](docs/server.md#server-b-with-a-grok-orchestrator)) | `lineups/server-roster.json`, with its `grok` seat as the orchestrator |
| Issue lanes | `../issue-lanes/lineups/lanes.json` | `../issue-lanes/lineups/lanes-roster.json` |
| Alert triage | `lineups/alert-triage.json` | none: it lists its own `agents` |

A roster has an `orchestrator` and a list of `seats`. Each entry has `cli`, `model`, `reasoning`, `model_window` (a short name for tab labels) and `command`. Seats are named by position: `agent1`, `agent2`, ... (`lane1`, ... for the lanes). A lineup's `"orchestrator": "<model_window>"` makes that roster seat the orchestrator in place of the roster's own. The shipped rosters put a Claude orchestrator over Claude, Codex, Antigravity (`agy`), Grok and DeepSeek-on-`pi` seats; `--dry-run` shows exactly what a launcher would start.

### Change a model

Edit the seat's `model` and `reasoning`. The `command` must start with the seat's `cli` and write them as `{model}` and `{reasoning}`, which the launcher fills in; a command that spells out a model or effort is refused. An `agy` seat has no effort flag, so its `{reasoning}` sits inside the model name (`gemini-4-neon-{reasoning}`).

A running seat keeps the model it started with. Restart it to switch:

| Setup | Restart one seat |
|---|---|
| Mac | close its tab, then run `launch/mac <repo>` |
| Issue lanes, alert triage | `cmux local-tmux close <session>`, then run the launcher |
| Linux server | `tmux -L default kill-session -t =<seat>`, then run `launch/server` |

A launcher run over a changed seat (Mac, Linux server, issue lanes and alert triage alike) stops with `agent4 runs 'gpt-6.2-sol (high)', the lineup asks for ...` so the board never records the wrong model. A recorded seat still running that the lineup no longer lists stops it the same way (`agent11 runs 'deepseek-flash (max)', the lineup no longer has it`), so it is closed by hand, not left running outside the roster; for issue lanes and alert triage, `--fresh --run <run>` closes it with the rest.

### Drop a CLI you don't have

Add `without` to the lineup, naming seats by `model_window`:

```json
{"lineup": "mac", "roster": "mac-roster.json", "without": ["grok", "deepseek"], ...}
```

Or delete the seat from the roster. Either way the later seats move up a number, so do it before the first start, or restart the whole team afterwards.

### Add a seat or a tab

Add new seats at the **end** of `seats`, so no one is renumbered. An extra tab that reuses a roster seat's model goes in the lineup as `"extra": {"watch": "haiku"}`, as the lanes do. A lineup may skip the roster and list its own `"agents": {"<tab>": {...}}`, as alert triage and the two Usage Killer lineups do; a lineup with both is refused.

Other lineup keys: `orchestrator` (the roster seat that orchestrates, in place of the roster's own), `orchestrator_env` (environment variables put in front of the orchestrator's command alone, on the Mac and server launchers; never a secret, since it is written to the run folder), `seat` (the seats' name prefix, default `agent`), `workspace` (the cmux title), `store` (a Postgres DSN; without one the record is files), `board_port`, `board_bind`, `templates` (a folder whose files replace the run templates, such as `brief.md`; a `<name>.add.md` there is added to the end of `<name>.md` instead), `paths`, `sessions` (a session-name prefix for a second local-tmux team), and for the server `ssh_host`, `host_repo` and `host_lineup`.

### QA on released work

After a merge releases, a seat on MEDIUM or higher that did not build the change checks it on the running app. Close the build ticket at merge and keep a separate QA ticket and tracker issue open until QA passes. Record failures and checks not run, file fixes against the same issue, and ask for any user-provided access as soon as the work is planned. Changes with nothing running to check close at merge with a reason. The `live-qa` skill describes the QA step.

### Group skills and rungs

A group is one team with its own operating manual: `skills/<group>/SKILL.md` and its `references/`, where `<group>` is the lineup's name (the run's `store.json` `team`). `/agent-team:start-backlog` loads that skill first when it exists; a group without one, such as `server`, starts as it always has. `server-b` is the first group with a skill.

Every lineup lists its seats by rung in its `rungs` key, from `XHIGH` down to `LOW`. Opus, Neon and Astra are listed on XHIGH and HIGH, and the effort a seat launches at picks between them (xhigh or max sits on XHIGH, lower on HIGH); every other seat is on one rung. So the lanes a team starts are fixed, and moving a top seat between XHIGH and HIGH is an effort change in the roster:

```json
{"lineup": "server-b", "rungs": {"XHIGH": ["opus", "neon", "astra"], "HIGH": ["opus", "neon", "astra"], "MEDIUM": ["sonnet", "terra", "deepseek", "grok", "helium"], "LOW": ["haiku", "luna"]}, ...}
```

Seats are named by `model_window`. The orchestrator assigns each ticket to a seat on its step class's rung, then by grade within the rung; when that rung is busy a higher-rung seat may take it, never a lower one. It proposes moving a seat up or down a rung from its grades between runs; you make the change by editing `rungs`. The seat `grok` runs Grok 4.7 through `cursor-agent`. In the run's `team.toml`, each step class names a `rung` instead of a model. New runs default hard, database and review to HIGH; existing runs keep their own settings. A defect-class stop does not by itself change a ticket's class or rung. `docs/tiering.md` explains the rungs for every team, and the group's `references/grading.md` the grades.

Every roster starts its seats without a tool that starts other agents: Claude seats run with `--disallowedTools Agent,Workflow` and Codex seats with `-c agents.enabled=false`. Antigravity (`agy`) has no such switch, so for its seats the hook below is the guard. The one local review per ticket is `scripts/review.py <id>`; the built-in review marks each finding important or nit and ends on `N important, M nit`. The built-in Claude review uses `--restricted` in the ticket worktree, confining its file tools there; its prompt also asks it to avoid data files, datasets and run folders. Claude Code 2.1.248 or later is required for the built-in `--restricted` review. When the run's `team.toml` sets `review_command` (a shell command; only the orchestrator writes that file), review.py runs it in the ticket's worktree in place of the built-in Sonnet review, so a repo whose pre-push hook wants the receipt its own review command writes gets it. The command is sent no diff and reads its own; `--base` only feeds review.py's empty-diff check. `review_commands` names one per CLI (`codex = "..."`), which comes first.

## What the plugin enforces

### Hooks

Hooks are scripts a seat's CLI runs at set moments, so a rule does not depend on the seat remembering it. They act only in a session with `TEAM_RUN` set, which the launchers export in every seat; anywhere else they do nothing. The plugin needs no other plugin or skill. A headless Claude that a seat's script starts (`claude -p`) inherits that variable: it gets the refusals and the hidden secrets, but no seat, ticket, warning or check, and is not saved as the seat's session.

| When | What happens | File |
| --- | --- | --- |
| A session starts, or is cleared or compacted | The seat is told its name, who leads, which skills to read (until it has, it is held, and the refusal names each unread skill by its full SKILL.md path), which ticket it has, and what the team has already got wrong (with Postgres, in its earlier runs too) | `hooks/team_start.py` |
| Before a tool runs | Refused: in the orchestrator's seat, a whole diff (`gh pr diff`, `git diff`, `git show` without `--stat`, `--name-only` or a single path after `--`); in every seat, `gh run watch` (the PR queue reports CI; `team wake` follows a release) and setting `TEAM_RUN` again; a subagent or workflow; a headless agent CLI (`claude -p`, `codex exec` and the like); a push past the defect-class stop; `gh pr merge` of a commit whose last `board ready` did not pass, or whose ticket is stopped or held by a regression audit since (in the repo the PR URL or `--repo` names), and a merge that names no repo, since gh would pick it from `GH_REPO`, `gh repo set-default` or a remote and a fork's PR of that number can be at the same commit; anything a held seat could ship; deleting a folder that is not in a git worktree; a forced push to main or master, or a `git push --prune` that could delete it (with `--all`, `--branches` or `--mirror`, a pattern refspec, or none); writing to a disk (`>` or `<>`); reading a private key (`~/.ssh/id_*`, or `~/.ssh` and `~/.aws` whole) or the machine's AWS or Claude credentials; a search (`grep -r`, `rg`, `find` without `-maxdepth`) of the home folder or above, or with `grep -r` or `find` without `-maxdepth` of a checkout with worktrees in it. It is for slips: a seat set on getting around it can, and the orchestrator holds it. | `hooks/team_guard.py` |
| After a tool runs | Keys, tokens, passwords and the logins in a Docker client config are hidden in the result before the model reads it (in Claude Code, not in what a failed command printed). A commit, a push, a PR opened or a ticket assigned starts the second AI | `hooks/team_after.py` |
| A seat is about to end its turn | It is sent back, once for the same list, if its PR has open threads, a conflict or failing checks (not on a blocked ticket), a server it started is still up, or a warning has no answer. The orchestrator is sent back the same way while live seats are free beside ready tickets, with those tickets named, and while at least half of the live seats are free and nothing is ready, with each blocked ticket whose named tickets are all done, unless it is held. The second AI starts | `hooks/team_stop.py` |
| A seat's turn fails (an account, auth or API error; Claude Code's StopFailure) | The orchestrator is told which seat stopped and why; a notice that does not land is left on the board, and the minder sends it again until it does; the seat is never kept going. This, like every Stop, nudges the minder to look at once | `hooks/team_stop.py --failure` |

The merge check reads `gh api` too: `gh api -X PUT repos/OWNER/NAME/pulls/N/merge -f sha=<head>` passes only when that `sha` passed `board ready`, and a merge through `gh api graphql` is refused. While the default branch is pending, `board ready` prints `wait for it: team wake <run id> --repo <owner/name>` for each of its unfinished runs. In the orchestrator's seat, `--shortstat`, `--numstat`, `--name-status`, `--quiet`, `-s` and `--no-patch` pass as `--stat` does, since none of them prints a diff.

Every check reads a variable that the command's opening lines set to a literal (`S=<path>; rm -rf "$S/case"`, `export` too), in that shell only. A variable set twice, by a loop, `read` or `$(...)`, after another command such as `cd`, or used in a subshell, `bash -c` or `eval` stays unread, and a delete through it is refused. The guard also refuses `board` or `team` run through a variable it cannot read (type the name: they are on PATH) and a raw write to `logbook.md` (use `team log`). In a clone inside a worktree a seat may delete anything but the clone itself and its `.git`. The delete refusal names the seat's scratch root, where a seat may delete, and it refuses the CLI's own browser tools (`mcp__claude-in-chrome__*`): seats use cmux's.

Each CLI gets them its own way, and the launchers do it. Nothing is installed.

| CLI | How it gets the hooks | What it lacks |
| --- | --- | --- |
| Claude Code | with the plugin | hiding secrets in what a failed command printed: it takes a changed result only from a tool that worked |
| Codex | `hooks/codex` adds them to its launch line, with `--dangerously-bypass-hook-trust` unless cmux's own `codex` adds it | |
| Grok (`cursor-agent`) | it loads the Claude Code plugin, matching its own tools to the plugin's Claude Code names | the message at the start of a session: Grok passes on nothing a start hook says, so the seat gets it with its first tool's result, and not again after a compaction |
| Antigravity (`agy`) | `--add-dir hooks/antigravity` | |
| Pi | `-e hooks/pi.ts` | |

They have been tried in real Claude Code and Codex sessions; in Grok 2.0.15 and Antigravity 1.5.29, the start message and the hidden secrets (in a command's output and a file read). The rest, and Pi, are written from each CLI's documentation and not yet tried.

A secret is recognised by the form its issuer gives it (Anthropic, OpenAI, GitHub, AWS, Google, Slack, Stripe and others), as a login in a Docker client config (`auth`, `identitytoken` or `registrytoken`), as the password in a connection string (not a placeholder there, such as `{password}`), as the value in `SOME_TOKEN=value`, or as the value of one of the machine's own variables named `..._KEY`, `..._TOKEN`, `..._SECRET` or `..._PASSWORD`. In those last two it has at least 16 characters: a shorter one could be part of an ordinary word. Any other password looks like any other word, and is not hidden.

### The second AI

`scripts/checker.py` reads what a seat said against what it ran, and calls out its mistakes: tests it says pass and did not run, a change it says works and never ran, a "ready" that isn't, skipped checks, feedback ignored and others. It also records when you or the orchestrator had to correct a seat. One check records a kind once. `skills/mistakes.toml` lists them, each with what it is and what it is not; edit that file to change what is looked for. Haiku does the reading, through your CLI API proxy as a seat does (on your own Claude login when none is set; see CLI API proxy), in the background: the seat never waits, and one check takes one to three minutes, at medium effort whatever you have saved for the model. While one runs, one more waits for it at most, and reads everything said by then. A mistake counts only when the line it quotes is really in the session, and Sonnet, which reads more of the session and looks for what makes the call wrong, lets it stand. When it gets no answer (no login, a usage limit), it tells the orchestrator once, until an answer comes.

Each one is saved with the run's record (Postgres, on a Postgres run), listed on the board under "Needs attention" until its ticket is done (one on no ticket, until the run ends), and counted beside the seat's name. The seat gets a warning at once: what it did, the line it said, what shows it, and what to do now. A seat that cannot take the message is tried again each minute. The warning stays red until the seat answers it with `board answer <number> "<what it did>"`, and a worker that ends its turn without answering is sent back, once. The same kind again goes to the orchestrator too, which strikes a wrong call, or holds the seat when what it does next rests on the mistake. On a Postgres run a mistake outlives its run: every session that starts is told what the team has got wrong so far, a line for each kind. None of this holds a seat: `board hold` does.

It can be wrong. `board wrong <number> "<why>"` (the orchestrator or the person) strikes a call; both readers are told each kind struck on the seat this run and why, and do not raise it again for that reason, and `board answer` on a struck number says who struck it and why. To see what it would say about a session you have: `scripts/checker.py --try <session file>` records nothing. On a Postgres run, every call is a row: `psql <the lineup's store> -v team=<team>`, then

```sql
select body->>'ts' as at, body->>'for_seat' as seat, body->>'kind' as kind, body->>'what' as what,
       body->>'quote' as line, body->>'proof' as proof, body->>'fix' as fix
from events where team = :'team' and body->>'op' = 'mistake' order by n desc;
```

### Watching PRs

No seat watches a PR. `hooks/pr_queue.py`, a script with no AI in it, reads the open PRs of the repo (`TEAM_REPO=OWNER/NAME`, else the repo the run was started in, found again at each read), and of every other repo a PR of one of the run's tickets is on (the ticket's `--repo`, else its worktree's repo), once a minute. Each PR on one of the run's tickets (from when its number is on the ticket: teams that share a repo do not watch each other's PRs), opened by the repo's own people (owner, member or collaborator: a stranger's PR is not watched), that GitHub is done with at its head (every check finished and every review bot reviewed, or a check failed, or a conflict) is written to the board's "Clear on GitHub" column with the time, and a second step messages the orchestrator about each row it has not been told, with the open threads' text, and records that it did. A review bot that never reviews holds a PR up for twenty minutes after its head was committed at most, and a repo with no checks for five. A bot whose checks at the head all ended skipped or neutral did not review, and holds nothing up when another bot reviewed the head. A new row is written when the head, the state or the open threads change. Each row records its repo, and only the rows of the repo watched now are compared or sent, so a run moved to another repo gets no news of the old one's PRs. The orchestrator passes the message to the seat. So a seat pushes and ends its turn. Its log is the run's `locks/pr_queue.log`.

The open threads' text is passed on whole, every reply of a thread, and only when a bot installed on the repo or a person who can push to it (admin, maintain or write: a member or collaborator can be read-only, and GitHub not saying counts as no) wrote it, because what reaches a seat instructs it, and anyone can comment on a public repo. When the default branch breaks, the orchestrator hears it too. `scripts/minder.py`, also with no AI in it, tells a seat each mistake the second AI called out, and the orchestrator about a server a seat left running (once, ten minutes after the hold began, and again only when what runs there changes) and about a seat that holds a ticket, sits idle and has written nothing on the board for 30 minutes (with its screen's last line, once per quiet spell, sent until it lands). It sleeps on a named pipe, the run's `locks/minder.wake`, and looks at once when the board gets a mistake or a hold, or a seat ends its turn (the Stop hook, and Claude Code's StopFailure); otherwise every minute while a mistake is untold, a server is held or a quiet seat read busy, at the moment the next seat goes quiet, and every ten minutes at most. Where no pipe can be made, it says so in `locks/minder.log` and looks every minute. Each launcher starts both.

### Holds

A seat that breaks one of these rules is held until it fixes it. A hold is recorded on the board, shown in red under "Needs attention" at the bottom of the page, counted beside the seat's name, sent to the orchestrator, and listed under "What went wrong" in `board handoff`. A held seat can always read, send messages and use the board.

| Rule | What is refused | How it ends |
| --- | --- | --- |
| Read your skills | edits, commits, pushes, opening or merging a PR, `team assign` | the hook sees the seat open each skill its ticket names, in this session |
| Stopped by the orchestrator or the person (`board hold <seat> "<why>"`) | the same | `board release <seat> "<why>"`; only the person releases the orchestrator. A hold given with `--mistake <n>` also ends when the seat answers that mistake |
| Finish your own PR | a new ticket, while a PR of the seat's in review has open threads, a conflict or failing checks | the PR is clean, or its ticket is blocked |
| Done means run | `done`, `put --done` and `ready` on a ticket with a PR and no real run | `board ran <id> <command>`, run in the ticket's worktree, works; `board ran <id> "not runnable before merge: <why>"` records a change that can only run after release; or the orchestrator records `board norun <id> "<why>"` |
| No servers left up | `put`, `note --pr`, `drop`, `block` and `done`, while a server the seat started listens in the ticket's worktree | it is stopped |

A PR that needs work and has no seat on it also comes before any new ticket.

The hook also refuses the multiple-choice question tool (`AskUserQuestion`), whose answer team messages typed into the pane overwrite, so a seat asks in plain text, and it lets a seat delete inside its own scratch root, `<run folder>/scratch/<seat>/`. The hook reads commands and edit tools: a file changed by a shell command is not refused, but its commit and push are. What a script file does when a seat runs it is not read, and not refused. Only `rm -r`, `find` and `git clean` are read as deleting a folder. A board or a GitHub that cannot be read refuses nothing.

### Assigning, handing off and reopening

Seats run the board and the messages as `bin/board` and `bin/team`, which find a Python that is new enough whatever CLI runs them.

- `team assign <seat> <ticket>` checks that the seat may take the ticket, shows the ticket's class and rung, clears the seat, and sends one message with the brief, the ticket's full title, class, repo and base, and each skill for its role as its full SKILL.md path (`skills/roles.toml`); for a lineup with its own skill, also that skill's `references/lane-handbook.md` and `references/no-subagents.md`. It refuses a ticket with no class and lists the seat's unanswered mistakes. `team send ... --log "<event>"` sends a message and logs it; the event is a word or short phrase that starts with a letter or a digit. A message a busy pane queues prints `queued, not delivered`. `team send` never refuses a busy seat, since every CLI queues what comes in during a turn. In a cmux workspace on this Mac, Claude, and a busy Codex, get a cmux message; every other seat (agy, Grok and Cursor, and every seat over tmux, cmux-tui or a `cmux ssh` tab) gets the line typed into its prompt, which its CLI queues for after its current step. Into agy's empty prompt the line goes with cmux's `--force`, since cmux takes that prompt for an open dialog; a draft in it is never typed over, and the send is refused. `--force` on send is no longer needed. A send never goes into the sender's own tab, except from a helper: `team wake`, or `--from command`, which a seat's detached command uses as its last step to wake its own seat on a CLI with no background-completion wake (Codex, pi). When another sender holds the pane's lock for the whole wait, the message goes to a file under `msgs/`, a note on the seat's ticket names it, and send exits 4, which the minder and the PR queue count as not sent and try again. A message to a busy Codex seat that is still queued when its pane is idle is typed into the pane, so it can arrive twice if cmux delivers its copy later.
- `board add "<title>" --class <class> --repo <OWNER/NAME> --base <branch>` puts a ticket on the board with the repo and base branch its PR goes to; a repo named this way stays when a worktree with another origin (a fork) is recorded on the ticket later. `board show <ticket>` prints one ticket and every line recorded on it. `--run` and `--seat` may come before or after the subcommand, reads (`show`, `cards`, `comments`, `ready` and `size`) included, though `watch` and `render` take `--seat` only before it and `handoff --seat` names another seat; and `--run` is the full run folder: a missing folder is refused, reads included. A line over 300 characters is refused with the run's `plans/` folder, where its detail goes. `board ran <id> "<one quoted shell line>"` takes them on either side of the line too, while an unquoted command keeps every option it is given. `board ran` ends with `exit N: not counted as a real run` when the command failed.

- `board take <ticket>` by name also starts a ticket on top of one in review. `board note <ticket> "<line>" --pr <n>` moves a ticket to review. `board put <ticket>` to review needs `--pr <n>`, a PR already recorded, or the one open PR from the ticket's branch at its worktree's commit, asked of the repo the ticket names (else its worktree's origin) and pushed from that worktree's own repo, so a stranger's fork with a branch of the same name is never taken; when none is taken, the refusal says why (not pushed, no worktree, two PRs from one branch); qa and research tickets need none.
- `board scope <id>...` (the orchestrator or the person) names this run's tickets: from then on `board take` and `team assign` refuse any other, so a ticket left from an earlier run is not taken. Tickets added later count as the run's.
- A fresh launch starts on nothing. Teams that share a board trade tickets: a ticket is the run's whose newest `add`, `take`, `reassign` or `reopen` was recorded in it, and a note or finding on it does not pick it up. Until a run picks a ticket up, the PR queue does not watch its PR, the Stop hook does not keep a seat going on it, and a seat's start text does not name it. Once another run takes a ticket, this run lets it go. A run with no ticket yet is not told that main is failing its checks either. To carry on with earlier work, say `pick up where we left off`, or reassign or reopen the ticket; a seat that still holds a ticket from an earlier run, or has it in review, picks it up for this run with `board take <ticket>`, its state as it was.
- A seat's start text names a ticket in review only when the seat got it in this run; a seat holding nothing is told to take none until `team assign` names one. After a resume or a compaction it lists only the skills that session has not opened, and once it has read them all, prints seat-basics' Claims and Limits instead.
- `board handoff <ticket> "<state; what's left; next step>"` is shown under the ticket. `board handoff` alone prints the text for the project's "Pick up here" issue (its "What went wrong" lists each seat's checker mistakes, by kind) and names the started tickets with no handoff; `--seat <seat>` prints a seat's history. The orchestrator writes it once, at the end of the run.
- `board note <ticket> "<why>" --spec <path>` (the orchestrator or the person) attaches a spec to a ticket already on the board; `team assign` names it in its message.
- `team inbox <seat> --full` prints each message whole, not cut at 70 characters.
- `team clear <seat>`, and `team assign`, which clears the seat, refuse a seat that holds a ticket, or has one in review, with no `board handoff` since it took it; `--no-handoff "<why>"` clears it anyway and logs why.
- The orchestrator's `board done` and `board put --done` refuse a QA ticket a seat has taken: only that seat's `board put --done`, a pass, closes it. A failed one is reopened for a rerun or blocked for the person.
- `board reopen <ticket> "<why>"` sends a ticket back. Add `--defect` when the work was wrong: only that costs the grade.

### Grades, the defect-class stop and the toolkit

The orchestrator records each review round as it ends, with its cause: `board round <id> fix|spec|rebase|note|repeat "<line>"`. Only a `fix` round lowers a grade; a round on GitHub that nobody recorded costs what it always did. The report cards show every PR's rounds and causes, this run's grade apart from all time, and any defect class a seat has had on two or more tickets. `board cards` also lists the PRs whose rounds are missing from the record.

A ticket's grade is measured from its merged PR (`board.py outcome`), then judged deductions come off it, each with its event (`board.py grade <id> "<event>" --deduct <code>`); the codes are in the run's `report-cards.md`, and the orchestrator has a card of its own. For each valid review finding the seat records its defect class (`board.py finding <id>` lists the run's classes, and the seat picks one by number or adds one with `--new "<why it is different>"`); at the second finding of one class the ticket stops until the orchestrator records `board.py ruling <id> redesign "<what changes>"`, and the redesign lands in the same PR. There is no review-round limit. `board.py ready <pr>` and `board.py size <id>` check a PR before merge and a spec before it is built. `size`, `recover` and `scripts/review.py` measure against `--base`, by default the ticket's base branch, else the repo's default branch (`origin/HEAD`), else `origin/main`.

`board.py ready <pr>` reads the PR's head, its unresolved review threads, whether every review bot finished at the head, whether it conflicts with its base branch, its checks and the default branch's checks, and exits 1 with what is not ready. The run's `team.toml` may list `nonblocking_checks = ["owner/repo:workflow name"]`: an Actions workflow is identified by workflow name, other checks by check name, and the repo must match; a failed or errored listed check is printed under `named, not blocking`. Failed or errored `code_review` and `security_review` from `chatgpt-codex-connector` at the head are named there too; running or stale reviews and pending checks still block. Other checks, review bots and open threads still count, and this setting does not change the PR queue. Every check is recorded with the repo it read, and the last one at a head is the PR's result there: a later failure takes back a pass, a failure while its ticket was stopped included. It acts as `--seat` (before or after `ready`), else `TEAM_SEAT`, else the orchestrator. When the head moves while it reads, it stops with an error (exit 2) and asks to be run again. A review bot finished at the head when its summary comment says so, or it left a review on the head commit, or it left no review because it found nothing and its check suites say so: every suite of its app that GitHub matches to the PR succeeded or was skipped at the head, and every workflow of that app that ran (was not skipped) on the commit the bot last reviewed succeeded at the head too, so a review workflow that failed there on findings cannot go missing now. A failed run, no run, or nothing readable on that older commit refuses. Any other check run still queued or running at the head holds the PR, whoever owns it and whether or not it has posted yet. A bot whose check runs at the head all ended skipped or neutral (out of credits, rate limited) did not review, and waiting cannot change that. While another bot did review the head, `ready` prints `did not review: <bot>: <the run's own title>` and does not hold the PR for it. When no bot reviewed the head, each such bot is a reason (`<bot> did not review: <title>`), so a head nobody reviewed is never ready on its own. A run list longer than one read returns is never taken as a decline. A bot that leaves no check run when it cannot review, only a comment, still holds the PR, and so does a PR where every bot only commented (`no review bot has reported on it`). `--without <bot>` (repeatable) is the explicit override: it clears the reason of each bot it names, and clears `no review bot has reported on it` when it names a bot that only commented. For queued or running checks named `review`, `code review` or `security review` (spaces, hyphens and underscores work), it also accepts the app slug before the app comments. Only those runs matched to the PR are skipped in the check rollup. Other jobs from the same app still count. Skipping a check alone cannot clear the missing-reviewer message. It prints `not waited on: <bot>, <the first line of its newest comment>` (`no comment` when it left none), refuses a name that is neither a bot on the PR nor one it waits on, and leaves that bot's open threads counted. When nothing is left, it prints the line to merge with: `gh pr merge <pr> --repo <OWNER/NAME> --squash --match-head-commit <head>`, which merges only the head it checked. When GitHub's branch rule still needs an approving review (`reviewDecision` is `REVIEW_REQUIRED`), the PR stays ready, and it also prints `approval: ...` and the same line with `--admin`, for use only with explicit permission to bypass that rule for this repository, PR and head commit. The hook checks readiness. It cannot grant permission.

Seats read their skills by path, whatever their CLI. The skills are sorted by who reads them: `skills/everyone`, `skills/builder`, `skills/qa`, `skills/research` and `skills/orchestrator`. `skills/roles.toml` says which ones each role and step class reads, and `board take` names a ticket's.

## The board and comments

| Setup | Board | Who can read it | Comments |
|---|---|---|---|
| Mac | `http://127.0.0.1:8797/`, the `board` tab | this Mac only (unless `board_bind` changes it) | yes |
| Linux server | `http://<server's tailnet name>:8797/` | devices on your tailnet | yes |
| Issue lanes | `http://<Mac's tailnet name>:8799/`, or `http://127.0.0.1:8799/` without Tailscale, and `board.py show` in the `board` tab | devices on your tailnet, or this Mac alone | yes |
| Alert triage | the same, on port 8798 | the same | yes |

Issue lanes or alert triage with `store` taken out of their lineup keep their board in the run folder, with no comments. With Tailscale it is at `/board.html` on the tailnet address, served with the whole run folder ([SECURITY.md](../../SECURITY.md)); without Tailscale nothing is served, and the `board` tab shows it with `board.py show`.

The board shows tickets by state (Taken, Waiting on <your name>, Blocked, Ready to take, In review, Not ready yet, Done), each seat's ticket and how long it has been quiet, report cards per seat and per model, and each PR's review rounds. It reloads every 10 seconds, and restarts itself when the plugin's scripts change. In a terminal: `board.py --run <run folder> show` and `board.py --run <run folder> cards`.

On a Postgres board, every ticket has a comment box. A comment (up to 2000 characters) is saved first, then sent as one line to the seat holding the ticket, the seat that put it in review, or else the orchestrator. If the seat cannot be messaged, the page says why and the comment stays saved. Seats see a ticket's last 10 comments when they take it.

Who may post: a board bound to 127.0.0.1 takes comments from that machine only. A board on a tailnet address takes them only from devices signed in as the same tailnet user that runs the board, never from tagged devices. Every post must also come from the board's own page (its Host and Origin are the board's address or tailnet name), so another website open in your browser cannot post.

The board follows the open tabs: a watcher (`board.py watch`, started by each launcher) rereads the tabs every 10 seconds, adds new ones, and marks a closed seat that still holds a ticket `SEAT GONE` so the orchestrator can reassign it. It never reads a workspace that another run of the team recorded as its own, and it ends by itself when its run's workspace is closed and another run has opened one with the same title; the launcher starts a watcher again for the next run.

## Recovery and restarts

| What happened | Mac | Issue lanes, alert triage | Linux server |
|---|---|---|---|
| A tab closed | that seat ends | the seat keeps running | the seat keeps running |
| cmux, Ptyxis or ssh quit | every seat ends | seats keep running | seats keep running |
| The machine rebooted | every seat ends | every seat ends | every seat ends |
| The board, tickets and roster | kept | kept | kept |

The fix is the same everywhere: run the launcher again with the same arguments. It finds the run, starts what is missing, and restarts the board server.

On a Mac, the launcher makes a new workspace with the orchestrator's tab only, then adds each other tab and the board in its own cmux call: one call that carried every tab often lost its reply (`Socket closed before reply`). When cmux still drops the socket on the call that makes the workspace, the launcher looks for the workspace and asks again when it is not there, up to three tries. A launch that still fails stops the board server it started, so the port is free for the next try; one that fails after the workspace is made is finished by running the same command again, which adds only the missing tabs.

- **Mac:** if cmux restored the tabs as plain shells, the launcher sees them as present. Press up-arrow and Enter in each to rerun its start line. If only messaging broke (cmux gave the tabs new ids), run `python3 scripts/orchestra.py roster --run <run folder>`.
- **Issue lanes:** seats you restarted by hand get back into the roster with `launch/lanes --roster`.
- **Linux server:** a seat whose CLI exits ends its session; the launcher restarts it into the same run.

A restarted seat is a fresh CLI with an empty conversation. Tell the orchestrator `pick up where we left off`; it reads the board and reassigns. `board.py recover --repo <repo> --since <date>` lists worktrees a dead session left with unfinished work, so a seat can take one over. To resume a conversation instead, use the CLI's own picker (`claude --resume`, `codex resume`). Avoid `claude --continue`: every seat starts in the same directory, so the most recent conversation there is usually another seat's. The orchestrator's conversation is the one most worth resuming, since it holds the plan.

## Your own CLI API proxy

Put `LANE_PROXY` (the proxy's address, by its full name on your network) and `LANE_PROXY_KEY` (its key) in the repo's own `.env` (gitignored), as a Rex lanes' `.env` holds them, and every seat on every setup starts through that proxy, as a Rex lane's do. Every launch reads that file, as `./lane` reads a Rex lanes' `.env`, so a launcher's shell that was started before you set it up still sends every seat there. A launch from the plugin Claude Code installed reads the `.env` of the marketplace's own checkout, the clone you added. `AGENT_TEAM_PROXY_ENV` names another file in its place. The team then spends the proxy's tokens, not your logins' limits.

Each seat's command starts with `bin/proxied`, which reads the file as the seat starts, so the key is never typed into a tab. The two one-shot `claude -p` calls a run makes, the mistake checker's (`scripts/checker.py`) and the local review's (`scripts/review.py`), start through it too, so they are charged to the proxy and not your own login. It sends the CLI to the proxy for that process alone and leaves your own CLI settings as they are:

| CLI | How it reaches the proxy |
|---|---|
| Claude | `ANTHROPIC_BASE_URL` and `ANTHROPIC_AUTH_TOKEN`, with `ANTHROPIC_API_KEY` and `CLAUDE_CODE_OAUTH_TOKEN` dropped |
| Codex | a model provider given with `-c` on its command line, its key in `LANE_PROXY_KEY` |
| Antigravity | `--settings '{"modelProvider": "gemini"}'`, `GOOGLE_GEMINI_BASE_URL` and `GEMINI_API_KEY`, its model as `gemini-api://<model>` |
| Grok (`cursor-agent`) | its own `GROK_HOME`, `.homes/<run>/<seat>/.grok` beside the run folder: a `config.toml` holding only one model table for the seat's model and effort, so nothing of your own Grok config (its keys among it) is copied. Its sessions are saved with the run when the team ends |
| pi | its own agent folder (`PI_CODING_AGENT_DIR`, which every pi version reads), `.homes/<run>/<seat>/.pi/agent` beside the run folder: the lean `settings.json` (see Lean seats) and a `models.json` naming the proxy for the model's provider, with that provider's `models` and `api` from yours and its key given as `$LANE_PROXY_KEY` for pi to read from the seat's env, so no key is written there. Its sessions stay in `~/.pi/agent/sessions/` |

The seat homes are under the run's `scratch/`, which is never saved, and the save finds a Grok seat's sessions there and keeps them at `.grok/agent-host/…`, as anywhere else. When the file names no proxy or the proxy does not list its models within 5 seconds, the seat starts on your own login. Either way its first line says which (`proxied: your CLI API proxy`, or `proxied: your own login: <why>`).

The proxy must list every model the roster names. A proxy older than a model answers `unknown provider for model <model>`: add the model to its list (or update the proxy) before you start a team on it, and again whenever an update changes the shipped rosters.

## Lean seats

Every seat on every setup starts lean, as a Rex lane's agent does in its fresh VM home. Its command starts with `bin/lean`, inside `bin/proxied` when the proxy is set, and the seat loads only the agent-team plugin, the Linear MCP server (`https://mcp.linear.app/mcp`) and the repo's own instruction files and skills: none of your other plugins, skills (`~/.agents/skills` above all), hooks, memory, instruction files or MCP servers. It keeps the CLI's own system prompt, your login (linked, never copied), its session logs where they are written today, and every flag of the roster's command. The orchestrator starts lean too.

Claude loads the plugin itself, by flags. Codex, Antigravity, Grok and pi each read `~/.agents/skills` whatever their settings say, so each starts in one kind of `HOME`, as a Rex lane's agents do: `<home>/<cli>` (`codex`, `agy`, `grok` or `pi`), a mirror of your home made of links but for `.agents`, whose `skills/` holds a link to each of the team plugin's skill folders alone (as a Rex lane's image links them), and for the CLI's own folders below. `TEAM_OWNER_HOME` tells the team's hooks and scripts your real home. What the CLI runs gets your `HOME` back, so git's `includeIf "gitdir:~/..."` and every other tool read your home as before: the mirror's own `.zshenv` and `.bash_profile` set it and then read yours (each CLI runs commands in your shell: zsh reads `.zshenv` in every shell, bash `.bash_profile` in a login shell), and pi, whose commands run in a bash that reads neither, gets the same line as its `shellCommandPrefix`. A large `~/.agents/skills` of yours had stopped Codex's startup scan at its limit, with the team's skills unread.

Each CLI's files are made at every start in the seat's home, `.homes/<run>/<seat>` beside the run folder:

| CLI | How it starts lean |
|---|---|
| Claude | `--setting-sources project --settings <home>/claude-settings.json --plugin-dir <plugin> --strict-mcp-config --mcp-config <home>/claude-mcp.json`, added as it starts so the typed launch line stays short. The settings file (only you can read it) holds `skipDangerousModePermissionPrompt`, `autoMemoryEnabled: false`, `ENABLE_CLAUDEAI_MCP_SERVERS=false`, `claudeMdExcludes` for your `~/.claude/CLAUDE.md` and `rules/`, and your own `env`, `attribution`, `includeCoAuthoredBy`, `cleanupPeriodDays` and `autoCompactWindow`. Your Keychain login and `~/.claude/projects` are as they are. The folder the seat starts in is marked trusted in your `~/.claude.json` (`hasTrustDialogAccepted`), as answering yes to Claude Code's trust question does, so a run started in a folder you never opened Claude in (such as `~`) does not stop on it; trusting `~` trusts every folder under it |
| Codex | its own `CODEX_HOME`, `<home>/.codex`: a `config.toml` with apps, plugins and memories off, Linear, and trust for the worktree and its checkout; `auth.json` (and its locks) and `sessions` are links to yours. `hooks/codex` adds `--dangerously-bypass-hook-trust` (cmux's own `codex` adds it itself, and Codex refuses it twice): the new home holds no trust for the team's hooks, and outside cmux Codex would ask. That runs the repo's own Codex hooks without review too, as [SECURITY.md](../../SECURITY.md) says |
| Antigravity (`agy`) | no flag or variable moves its config folder, so its `HOME` holds `.gemini` too: `antigravity-cli` is a link to yours (login, settings, session logs), `config/mcp_config.json` names Linear alone, and `config/plugins/agent-team` is the team plugin, installed at each start by `agy plugin install` (its skills, and its commands as skills, in `agy`'s menu), without the `hooks.json` it converts from Claude's |
| Grok (`cursor-agent`) | its own `GROK_HOME`, `<home>/.grok`: after the proxy's model table, a `config.toml` with Claude and Cursor compatibility, workflows, subagents and updates off, Linear, and the team plugin (`plugins/agent-team`, a link) the one plugin on. Its `HOME` holds none of your `.claude` or `.cursor` either: Grok loads your Claude plugins and skills from there whatever its compatibility settings say. Off the proxy, `auth.json` and `agent-host/projects` and `sessions` are links to yours. Grok writes a file over a link to its MCP sign-ins, so each Grok seat signs in to Linear on its own |
| pi | its agent folder (the proxy's, else `<home>/.pi/agent`): `settings.json` with Rex's settings, the `shellCommandPrefix` above and your `compaction`, `mcp.json` naming Linear, and `mcp-auth.json`, a link to yours even before your first sign-in. Off the proxy, `auth.json` and `models.json` are links to yours, and its sessions stay in `~/.pi/agent/sessions/` |

Its first line says which way it started (`lean: the team plugin and Linear alone`, or `lean: your own setup: <why>`). A pi seat with no Linear sign-in prints a second line, `lean: pi is not signed in to Linear`, with the commands to run once. Outside a team run (no `TEAM_RUN` or `TEAM_SEAT`), or when the seat's home cannot be made, the command starts as it is.

## How a team ends, and what is saved

**Usually you do nothing.** At the end of its wind-down the orchestrator runs `team done`, the local twin of a cloud lane's `lane-done`. It takes no arguments and only the orchestrator may run it. It runs `board left --end` first. That lists every PR not merged (or merged with no `board outcome`, unless no seat ever took its ticket, such as one split off the ticket a seat held) whose ticket is taken or has no handoff for its latest attempt (an open PR that is handed off is carried over to the next run), every ticket still taken, and every started ticket with no handoff, and refuses while any is left. When nothing is, it closes the run's board to changes and starts `team end` on its own, which:

1. Waits 30 seconds (`TEAM_END_WAIT`) for last words.
2. Stops the run's helpers (board watcher, minder, PR queue, board server, second AI, `team wake` watches) and closes its seats. A cmux team's workspace is closed, unpinned first if you pinned it (cmux will not close a pinned workspace), unless a run that took it later (launched into it after this run did) has not ended; an older run whose roster still names it does not keep it open. A tmux team (Linux server, issue lanes, alert triage) has the tmux session each seat is found in killed whole, with any windows the seat opened in it, even when the pane it recorded is gone, and a lanes workspace is closed. A seat whose tmux session a later run has made again is left alone, and so is the lanes workspace it sits in. When tmux answers but cannot list the sessions, the seats are named in `not_closed` and the lanes workspace stays open; when there is no tmux server, nothing runs and nothing is reported. A run whose seats record names no seat (its launch never wrote one) still has every tmux session the server launcher marked as its own (`@team-run`) killed. Seats in `cmux ssh` tabs on another Mac are left for you to close. Worktrees and unpushed work stay on disk.
3. Saves the run, checked file by file, as `~/.local/share/agent-team-runs/<team>/<date>-<time>-<id>/` (or `AGENT_TEAM_SAVED`). `<team>` is the lineup's name and `<id>` is the first 8 characters of the orchestrator's newest session id. This is a Rex lane's layout. trace-to-skill reads it from the plugin's `se.toml`: point its workflow for this folder at `<repo>/plugins/agent-team/se.toml` on its Sources page, and its refinement loop takes in each saved run.
4. Runs `AGENT_TEAM_CONVERT` on each CLI's log folder in the saved run when that is set, as a Rex lane's `LANE_CONVERT` does: `<command> <log folder> --all --out <saved folder>/atif/<log folder without dots and slashes>`, with its output in the saved folder's `convert.log`. A folder it cannot convert is named in `end.log`, and the save stands.
5. Announces the run as a Rex lane is announced, when the repo's `.env` (or the environment) says where. With `AGENT_TEAM_SAVED_DB` (a psql database, as a Rex lanes' `LANE_DB`, such as `lanes`), it adds the run's row to that database's `saved` table, whose trigger wakes trace-to-skill's refinement loop on `run_saved` (trace-to-skill's `sql/run_saved.sql` makes the table). With `AGENT_TEAM_PUBLISH` (an ssh host, such as the Mac trace-to-skill runs on), it first copies the run to that host's `~/.local/share/agent-team-runs/<team>/`, moved into place in one rename, and the row goes into that host's database, written by its login shell with its own `AGENT_TEAM_PSQL` (else `psql`). So a Linux server team sets both, and its runs reach trace-to-skill on the Mac within seconds of their end; a Mac team sets only `AGENT_TEAM_SAVED_DB`. A publish that fails is named in `end.log` and the save stands: `team publish <saved folder>` tries again, and announces a run already there again without copying it twice.
6. Runs `AGENT_TEAM_AFTER_SAVE <saved folder>` when that is set, for example to start a refinement. `team end` runs with the orchestrator seat's environment, so set it in `~/.zshenv`, as every setting is. Its failure is written to `end.log`, and the save stands.

Anything step 2 could not close does not stop the save. The notification gives how many things were left open, and each is named in `end.log` (`team end: not closed: …`) and in `run.json`'s `not_closed`, and is left for you to close.

It runs on the machine the team runs on: a Mac team saves on that Mac, a Linux server team on the server. A Postgres team needs the `sessions` table (schema 005): run `launch/mac --setup-db` or `launch/server --setup-db` once after updating the plugin. If the save fails you get a notification, and `<run folder>/locks/end.log` says why. The logs are still where the CLIs wrote them, so `team end` (with `TEAM_RUN` set or `--run <run folder>`, from a shell that is not a seat) tries again. The same command ends a team whose orchestrator is gone, and saves an old run whose seats a later run has taken over (it closes nothing of theirs). A launch after `team done` never picks the ended run up again: it starts a new run.

Each launch makes the team's folder of saved runs (`~/.local/share/agent-team-runs/<team>/`, or under `AGENT_TEAM_SAVED`), owner-only and empty until the first save, so a reader of saved runs such as trace-to-skill can list the team before any run of it ends.

A saved run holds:

| Path | What |
|---|---|
| `.claude/projects/…`, `.codex/sessions/…`, `.gemini/…`, `.pi/…`, `.grok/…` | each seat's CLI sessions, at their paths under your home: a Claude session with its subagents, and an Antigravity or Grok session's whole folder. Grok 2.0's unified host names no file to its hooks, so its session is found by id under `.grok/agent-host/`, with its conversation (`projects/…/agent-transcripts/<id>/`) and the rest of it, tool results included (`sessions/<id>/`). These are only the sessions the run recorded: the SessionStart hook writes each seat's session id and log file to the record (`sessions`), and a log outside the CLIs' session folders is not copied |
| `missing-sessions` | sessions the run recorded whose CLI wrote no file (one started and never used). A codex session that names no file is not recorded at all: it is codex's memory writer, which runs inside the seat's process but is not the seat's conversation |
| `.local/state/agent-team/…/runs/<run>/` | the run folder: brief, plans, handoffs, messages, but never `scratch/`, the seats' throwaway space of clones, caches and build output (without the database address, which can hold a password: `store.json` is left out, every JSON file there, such as `lineup.json` and the older `lineup.<utc>.json`, is kept without its `store`, and the run's address is blanked in any other file that holds it) |
| `board/<table>.jsonl` | a Postgres run's board: the team's events and notes, and this run's messages, logbook, ledger, comments, sessions and seats |
| `files.sha256` | every file's checksum, taken as it was read |
| `run.json` | `workflow` and `lane` (the team), `run`, `session` (the orchestrator's), `host`, `repo`, `store` (a Postgres run's team and run), `started_at`, `saved_at`, `seats`: each seat's CLI, model and copied sessions with their file and sha256, `not_closed`: what was still open when the run was copied, whose logs may have gone on, `commits`: where the repo started and ended (below), and `issue`: the "Pick up here" issue as the orchestrator last kept it (`url`, `at`, `text`), or null |
| `DONE` | written last, once the copy is checked: a reader takes only a run that has it |

`commits` is `{"start": ..., "end": ...}`, as a cloud lane's `lane-commits` records it. Each reading has `at` (UTC), `repo` (owner/name, and nothing else of the remote's address, which can carry a login or token), `remote` (the default branch on GitHub at that moment, from `git ls-remote --symref origin HEAD`: `ref` and `sha`, or `error` when GitHub could not be read) and `checkout` (the run's own clone: `path`, `sha`, `branch`, and `dirty` when it held changes not committed). `start` is taken by the launch (`launch/mac`, `launch/server`, `launch/server-from-mac`, `launch/lanes`, `launch/alert-triage`) in the folder the seats start in, before any seat starts, and kept in the run folder's `commits/start.json`; a top-up or a relaunch of the same run keeps the first. `end` is taken by `team done` once `board left` names nothing (and by `team commits end`, which the orchestrator runs for the issue's last update), or by the save when the run ended without it. A reading that could not be taken is null, or names its `error` (in its own words: nothing git printed goes in, since the reading is published in the issue); it never stops a launch, a run or a save. A run of the work is `start.checkout.sha` to `end.remote.sha`, and `git log --first-parent <start>..<end>` lists what merged in between. `team commits` prints both readings as one line each, for the top of "Pick up here"; `team issue <link>`, with the issue's text on stdin, keeps that text for the save each time the orchestrator writes the issue (a Linear issue is read only through the seat's own sign-in, so the save cannot fetch it).
| `atif/`, `convert.log` | with `AGENT_TEAM_CONVERT` set, each CLI's sessions as ATIF and the converter's output, written after `DONE` and not in `files.sha256` |

Only you can read the folder, since a log can hold anything an agent printed.

To stop a team yourself: close the `Mac Orchestra` workspace. For the lanes, closing a tab only hides a seat; end each with `cmux local-tmux close <session>` (`cmux local-tmux list` shows them), or use `launch/lanes --fresh` to end them all and start over in a new run folder. On the server, `tmux -L default kill-session -t =<seat>` per seat and `=board`. Ctrl-b then d detaches from a tmux seat without stopping it.

## Files

| Path | What it is |
|---|---|
| `launch/mac`, `launch/server`, `launch/server-from-mac`, `launch/lanes`, `launch/alert-triage` | the launchers; each takes `--dry-run` (server-from-mac takes `--check`) |
| `lineups/` | the lineups and rosters above |
| `scripts/orchestra.py` | starts a lineup as cmux tabs (`up`); rereads tab ids (`roster`) |
| `bin/board`, `bin/team`, `scripts/with-python` | `board.py` and `team.py` on Python 3.14 or newer |
| `bin/proxied`, `scripts/proxy.py` | a seat's CLI through your own CLI API proxy, when the repo's `.env` (or the file `AGENT_TEAM_PROXY_ENV` names) holds it |
| `bin/lean`, `scripts/lean.py` | a seat's CLI started lean: the team plugin, Linear and the repo's own files alone (see Lean seats) |
| `scripts/board.py` | the board: watch, add, import-epic, scope, take, note, put, drop, block, done, reopen, ran, norun, hold, release, answer, wrong, round, handoff, left, comment, comments, outcome, regression, backfill, grade, finding, ruling, reassign, size, ready, show, cards, render, recover |
| `scripts/review.py` | the one local review of a ticket's diff before its first push (built-in Sonnet with only Read, Grep and Glob and no MCP server, outside the team's hooks; or the run's `review_command` or `review_commands`); a reviewer that exits non-zero leaves a `local review failed` note on the ticket and tells the orchestrator |
| `scripts/issue_images.py` | a GitHub issue's attached images for Stop 0, saved to a private temp folder: it reads the issue with `gh` and fetches only GitHub's own attachments, so no link from an issue is typed into a shell |
| `hooks/`, `scripts/shell_commands.py`, `scripts/secrets_hidden.py` | the team-run hooks, for every CLI |
| `scripts/holds.py` | the rules a seat is held by |
| `scripts/checker.py`, `scripts/transcript.py`, `skills/mistakes.toml` | the second AI, how it reads each CLI's sessions, and the mistakes it looks for |
| `hooks/pr_queue.py` | watches the repo's PRs, writes each one GitHub is done with to the board, and tells the orchestrator |
| `scripts/minder.py` | tells seats the mistakes the second AI called out, and the orchestrator about servers left running and quiet seats; wakes on a nudge |
| `scripts/nudge.py` | the minder's wake pipe, `locks/minder.wake`: a mistake or hold on the board, and a seat ending its turn, nudge it |
| `scripts/team.py` | the seats: roster, status, send, assign, clear, peek, inbox, log, logbook, ledger, commits, issue, done, end, wake, tally, discover, init, team |
| `scripts/ending.py` | how a team ends: `team done` and `team end`, the kept "Pick up here" text (`team issue`), and the saved run |
| `scripts/commits.py` | where the repo stood when the run started and ended (`team commits`, run.json's `commits`) |
| `scripts/wake.py` | `team wake <run number>`: a watch on its own reads a GitHub Actions run the PR queue does not (a release, a deploy) once a minute, and messages the seat that asked when it ends, with each job's result (`apply: success, gateway: failure`), sending again each minute until it lands (30 tries, then a board note); `team end` stops it |
| `scripts/epic.py` | an epic's specs: list, check, questions, status |
| `scripts/board_server.py` | the live board and its comment box |
| `scripts/store.py`, `scripts/pg.py`, `scripts/teamrun.py` | the record in files or Postgres, schema migrations, server runs |
| `scripts/human.py` | reads `AGENT_TEAM_HUMAN` |
| `server/` | the Linux server's starter, views, Mac layout and `setup-db` |
| `schema/` | the Postgres tables |
| `templates/team-run/`, `templates/epic/`, `templates/alert-triage/` | what a new run, an epic and the Alert Triage run start from |
| `commands/`, `skills/` | the slash commands, and the skills by who reads them; `skills/roles.toml` and `scripts/roles.py` say which |

## Troubleshooting

| What you see | Why | What to do |
|---|---|---|
| "Access denied - only processes started inside cmux can connect" | the team was started from an ssh shell | start it from a terminal inside that Mac's cmux app |
| `<seat>: pane surface:N is missing` from `team.py send`, on one seat only | an older cmux install comes before the app's on that seat's `PATH` | nothing: the scripts use the app's own binary (`$CMUX_BUNDLED_CLI_PATH`) unless `$TEAM_CMUX` or `$ORCHESTRA_CMUX` is set |
| `did not finish` from `team.py clear`, exit 1 | Codex's `/new` and Antigravity's `/clear` open a menu; `clear` presses Enter on it once, and only when the row it wants is highlighted at the end of the screen | `team.py peek <seat>`, then pick the row yourself |
| `not on PATH: cursor-agent` | the roster names a CLI this machine lacks | [drop it](#drop-a-cli-you-dont-have) |
| `<seat> runs '<old>', the lineup asks for '<new>'` | the roster changed under a running seat | restart that seat ([above](#change-a-model)) |
| `unknown provider for model <model>` in a seat | your CLI API proxy does not list the model the roster names | add it to the proxy ([above](#your-own-cli-api-proxy)), or [change the model](#change-a-model) |
| `is Postgres set up? ...` | the database is down or missing | `launch/mac --setup-db` or `launch/server --setup-db` |
| `port 8797 is taken by another program; set board_port in the lineup` | something else holds the port | change `board_port`, close the `board` tab, run the launcher |
| `board: not served (tailscale ...)` on the server | Tailscale is down; the seats still start | bring Tailscale up, run the launcher again |
| Two of every lane | sessions from an earlier lineup or prefix are still running | close them with `cmux local-tmux close`, then start |
| "The server did not return an orchestrator tab first." | the server's clone is old or missing | pull the clone at `host_repo` on the server |
| `No live tmux target for: <seats>` on the server | a seat's session has no live pane | run the launcher again; if it repeats, attach to that seat and look |
| "The agent registry changed during refresh" | two starts ran at once | run it again |
| A slash command or a Claude or Grok seat's hooks act like an older version | the installed plugin is older than your clone, or the seat started before the update | update it from `/plugin`, then end the seat and start it again; on a server, see [Updating the server](docs/server.md#updating-the-server) |
| A Codex, Pi or Antigravity seat's hooks act like an older version | the seat started before the clone was pulled | pull the clone, then end the seat and start it again |

## Tests

```
uv run --with pytest pytest -q tests
```

Run it in this folder (and in `../issue-lanes`). The tests put fake `tmux`, `cmux`, `scp` and `gh` first on `PATH`, so nothing reaches a real terminal or GitHub. The Postgres tests make a throwaway cluster and skip when no Postgres server is installed.
