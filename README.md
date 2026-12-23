# agent-teams

![CodeRabbit Pull Request Reviews](https://img.shields.io/coderabbit/prs/github/davidbzyk/agent-teams?utm_source=oss&utm_medium=github&utm_campaign=davidbzyk%2Fagent-teams&labelColor=171717&color=FF570A&link=https%3A%2F%2Fcoderabbit.ai&label=CodeRabbit+Reviews)

Run a mixed team of coding agents on one large change, or on a queue of GitHub or Linear issues, without losing track of who is doing what.

Running subagents with minimal visibility doesn't always end well. Keeping them coordinated is the hard part: who holds which ticket, which seat went quiet an hour ago, whose PR is waiting on review, and which model actually did the work well. These two Claude Code plugins give the team a shared board, a message path between seats, and a record of every run. One orchestrator seat assigns the work and merges the PRs. You can switch tabs in cmux to see what they are up to. The orchestrator grades each agent so you can keep track of who does what best.

[![The demo at four times speed: a Mac team of eleven seats in one cmux workspace, then the same view of a Linux server's team](docs/media/agent-teams-demo.gif)](docs/media/agent-teams-demo.mp4)

▶ **[Watch the full 50-second demo](docs/media/agent-teams-demo.mp4)**: a Mac team of eleven seats in one cmux workspace, then the same view of a Linux server's team. Parts of the recording are blurred.

| The live board | Tickets and grades |
|---|---|
| ![The live board: seats, what each one holds, and report cards per seat](docs/media/board.png) | ![The board during a Mac run: tickets taken, questions waiting on the user, and scores by model](docs/media/board-tickets.png) |

## What's in it

| Plugin | What it does |
|---|---|
| [`agent-team`](plugins/agent-team) | Plans a large change as an epic of one-PR specs (question-and-answer rounds, a recommendation on every question), then builds it with a team of seats. Seats run as tabs of one cmux workspace on a Mac, or as tmux sessions on a Linux server you watch from the Mac. Includes the board, report cards, messages and recovery tools. |
| [`issue-lanes`](plugins/issue-lanes) | Carries GitHub issues to ready-to-merge PRs, one issue per lane, each lane a cmux local-tmux session on one Mac. Lanes check that the issue still happens, plan, build, open the PR and carry it through review. They never merge. |

The seats can be any mix of Claude Code, Codex, Antigravity (`agy`), Cursor's agent (`cursor-agent`), Grok and pi. Each seat's model and command come from a roster file you edit.

## How it works

```
lineup.json ──> roster.json ──> seats (one tab or tmux session each)
                                  │
            orchestrator ─ board.py take/put/block ─┤
                                  │                 │
                         team.py send (messages)    store: Postgres or files
                                  │                 │
                                  └──> live board page (comments go to the seat holding the ticket)
```

- A **lineup** names the machine, the roster and where the run's record lives. A **roster** lists each seat's CLI, model, reasoning level and start command.
- Every seat starts with `TEAM_SEAT` and `TEAM_RUN` set. Seats take and put back tickets with `board.py`, and message each other with `team.py send`.
- The **board** is a page drawn from the run's record on every request. It shows each seat's ticket, how long since its last update, and report cards per seat and per model. On a Postgres run, every ticket has a comment box, and a comment is delivered to the seat holding that ticket.
- A run folder keeps the brief, the messages, the plans and the logbook, so a dead session can be restarted into the same run and a lost worktree can be recovered.
- When the work is done, the orchestrator runs `team done`. Every seat and helper is stopped, and the run is saved as one checked folder under `~/.local/share/agent-team-runs/<lineup>/`: each seat's CLI session logs, the run folder, and the board's rows. This is the layout a Rex lane is saved in, so a skill-refinement loop such as trace-to-skill reads every team's runs the same way. See [How a team ends, and what is saved](plugins/agent-team/README.md#how-a-team-ends-and-what-is-saved).

## Requirements

- macOS with the cmux terminal app for the Mac and issue-lanes setups. Linux with tmux for the server setup.
- Python 3.14 or newer. The scripts use only the standard library.
- Postgres (the `psql` client, plus a server where the run's record lives) for the board's comment boxes and the server setup. Without a `store` in the lineup, a run keeps its record in files.
- `git` and the GitHub CLI `gh`, signed in.
- The agent CLIs your roster names. Drop the seats for any CLI you don't have.
- [Tailscale](https://tailscale.com), only if you want to open the board from another machine.

## Install

On each Mac that runs a team:

1. Install the plugins in Claude Code. The seats' slash commands, such as `/agent-team:start-team` and `/issue-lanes:start-team`, come from them.
   ```
   /plugin marketplace add davidbzyk/agent-teams
   /plugin install agent-team@agent-teams
   /plugin install issue-lanes@agent-teams
   ```
   Install them in Claude Code only, never in Antigravity (`agy plugin install`) or Codex (`codex plugin add`). Both run an installed plugin's hooks, and the launchers already give every `agy` and `codex` seat the team's hooks from the clone, so each hook would run twice: two second-AI checks per shipping command, two session starts per seat. Each `agy` seat gets the plugin installed in its own home, its hooks left out.
2. Clone the repo. The quick starts below run the launchers from the clone's root.
   ```
   git clone https://github.com/davidbzyk/agent-teams
   cd agent-teams
   ```
   To skip the clone, start a team from Claude Code instead: `/agent-team:orchestra` or `/issue-lanes:lanes`.

To update, pull the clone and update both plugins (`/plugin`, or `claude plugin marketplace update agent-teams` then `claude plugin update agent-team@agent-teams` and `claude plugin update issue-lanes@agent-teams`). Claude Code and Grok seats load the installed plugins when they start, Codex, Pi and Antigravity seats load their hooks from the clone, and the launchers start only missing seats, so stop the running team first, then start it again. A Linux server needs the same, on the server; see [the server guide](plugins/agent-team/docs/server.md#updating-the-server).

## Start a team

Each team is one lineup file and one launcher. Teams with different workspaces and board ports run side by side on the same machine. Run the launcher in a terminal inside cmux, from the root of your clone, then type the command in the team's `orchestrator` tab:

| Team | Lineup | Workspace | Board | In the orchestrator tab |
|---|---|---|---|---|
| Mac | `agent-team/lineups/mac.json` | `Mac Orchestra` | `127.0.0.1:8797` | `/agent-team:start-team` |
| MacB, a second Mac team | `agent-team/lineups/mac-b.json` | `Mac Trace To Skill` | `127.0.0.1:8795` | `/agent-team:start-team` |
| MacC, a Mac team with a Neon orchestrator | `agent-team/lineups/mac-c.json` | `Mac C` | `127.0.0.1:8794` | the start prompt in the agent-team README |
| MacD, a Mac team with an Astra orchestrator | `agent-team/lineups/mac-d.json` | `Mac D` | `127.0.0.1:8793` | the start prompt in the agent-team README |
| Usage Killer, an all-Claude heavy Mac team | `agent-team/lineups/mac-usage-killer.json` | `Usage Killer` | `127.0.0.1:8792` | `/agent-team:start-team` |
| Issue lanes | `issue-lanes/lineups/lanes.json` | `Issue Lanes` | tailnet, port 8799 | `/issue-lanes:start-team` |
| Alert triage | `agent-team/lineups/alert-triage.json` | `Alert Triage` | tailnet, port 8798 | `/issue-lanes:start-team`, naming its lineup (below) |
| Linux server | `agent-team/lineups/server.json` | `Orchestra` | tailnet, port 8797 | `/agent-team:start-backlog` |
| An all-Claude heavy team on the Linux server, in place of its team | `agent-team/lineups/server-usage-killer.json` | `Orchestra` | tailnet, port 8797 | `/agent-team:start-backlog` |
| Linux server B | `agent-team/lineups/server-b.json` | `Orchestra B` | tailnet, port 8796 | `/agent-team:start-backlog` |
| Linux server B with a Neon orchestrator, in place of server B | `agent-team/lineups/server-b-neon.json` | `Orchestra B` | tailnet, port 8796 | the start prompt in the agent-team `docs/server.md` |
| Linux server B with a Grok orchestrator, in place of server B | `agent-team/lineups/server-b-grok.json` | `Orchestra B` | tailnet, port 8796 | the start prompt in the agent-team `docs/server.md` |

Every Mac team keeps its record in Postgres, in the database its lineup's `store` names. Run `plugins/agent-team/launch/mac --setup-db` once before the first start of the Mac team, issue lanes or alert triage: it makes the `agent_team` database they share. MacB, MacC, MacD and Usage Killer have their own, `agent_team_b`, `agent_team_c`, `agent_team_d` and `agent_team_usage_killer`, each made by its own `--setup-db` (below).

```
# Mac
plugins/agent-team/launch/mac ~/Projects/my-repo

# MacB: the Mac launcher pointed at the second lineup (its own database, so --setup-db once)
AGENT_TEAM_MAC_LINEUP=plugins/agent-team/lineups/mac-b.json plugins/agent-team/launch/mac --setup-db
AGENT_TEAM_MAC_LINEUP=plugins/agent-team/lineups/mac-b.json plugins/agent-team/launch/mac ~/Projects/my-repo

# MacC: the same, with its own lineup and database
AGENT_TEAM_MAC_LINEUP=plugins/agent-team/lineups/mac-c.json plugins/agent-team/launch/mac --setup-db
AGENT_TEAM_MAC_LINEUP=plugins/agent-team/lineups/mac-c.json plugins/agent-team/launch/mac ~/Projects/my-repo

# MacD: the same, with an Astra orchestrator
AGENT_TEAM_MAC_LINEUP=plugins/agent-team/lineups/mac-d.json plugins/agent-team/launch/mac --setup-db
AGENT_TEAM_MAC_LINEUP=plugins/agent-team/lineups/mac-d.json plugins/agent-team/launch/mac ~/Projects/my-repo

# Usage Killer: the same, ten Claude seats under an Opus xhigh orchestrator
AGENT_TEAM_MAC_LINEUP=plugins/agent-team/lineups/mac-usage-killer.json plugins/agent-team/launch/mac --setup-db
AGENT_TEAM_MAC_LINEUP=plugins/agent-team/lineups/mac-usage-killer.json plugins/agent-team/launch/mac ~/Projects/my-repo

# Issue lanes
plugins/agent-team/launch/lanes --dir ~/Projects/my-repo

# Alert triage (write "The job" in plugins/agent-team/templates/alert-triage/brief.md first)
plugins/agent-team/launch/alert-triage --dir ~/Projects/my-repo
# then, in its orchestrator tab, name the lineup, or start-team picks up the issue lanes instead:
#   /issue-lanes:start-team lineup <clone>/plugins/agent-team/lineups/alert-triage.json, <what to triage>

# Linux server, on the server (or plugins/agent-team/launch/server-from-mac from the Mac)
plugins/agent-team/launch/server ~/Projects/my-repo

# The all-Claude heavy team on the Linux server, in place of the team above
AGENT_TEAM_SERVER_LINEUP=plugins/agent-team/lineups/server-usage-killer.json plugins/agent-team/launch/server ~/Projects/my-repo

# Linux server B, on the server
AGENT_TEAM_SERVER_LINEUP=plugins/agent-team/lineups/server-b.json plugins/agent-team/launch/server ~/Projects/my-repo
```

Every launcher takes `--dry-run`, which shows what would start and starts nothing. Running a launcher again tops up its team: it reopens missing tabs and starts only the seats that are gone. To run a team of your own, copy a lineup and give it a new `lineup` name, `workspace` and `board_port` (and a new `store` or `sessions` prefix where the lineup has one), then point the launcher at it the same way. The `lineup` name is the team's identity in the record and the server's registry, so two teams that share it share their tickets and messages.

## Quick start: a team on one large change (one Mac)

In a terminal inside cmux, from the root of your clone:

1. Edit `plugins/agent-team/lineups/mac-roster.json` so it lists only the CLIs and models you have.
2. Once per Mac, install Postgres and create the run database. To keep the record in files instead, see [running on files](plugins/agent-team/docs/mac.md#running-on-files-instead).
   ```
   brew install postgresql@18 && brew link --force postgresql@18 && brew services start postgresql@18
   plugins/agent-team/launch/mac --setup-db
   ```
3. See what would start, then start it:
   ```
   plugins/agent-team/launch/mac --dry-run ~/Projects/my-repo   # the tabs and the board URL; starts nothing
   plugins/agent-team/launch/mac ~/Projects/my-repo             # start, or top up a running team
   ```
4. In the `orchestrator` tab, run `/agent-team:start-team` and say what you want built.

## Quick start: issue lanes (one Mac)

In a terminal inside cmux, from the root of your clone:

1. Edit `plugins/issue-lanes/lineups/lanes-roster.json` so it lists only the CLIs and models you have.
2. See what would start, then start it:
   ```
   plugins/agent-team/launch/lanes --dry-run --dir ~/Projects/my-repo   # each seat's command; starts nothing
   plugins/agent-team/launch/lanes --dir ~/Projects/my-repo             # start, or reopen missing tabs
   ```
3. In the `orchestrator` tab, run `/issue-lanes:start-team` and say which issues to work, for example `/issue-lanes:start-team work the bugs label`.

Set `AGENT_TEAM_HUMAN` to your name so the board says "Waiting on Sam" instead of "Waiting on the user".

The [agent-team README](plugins/agent-team/README.md) covers the Linux server team, alert triage, lineups and rosters, the board, and recovery. The [issue-lanes README](plugins/issue-lanes/README.md) covers the issue lanes.

## Settings

Settings are plain environment variables, all optional. [.env.example](.env.example) lists every one with its default. Nothing reads that file, so copy the lines you want into `~/.zshenv`, which reaches your terminal and every seat. The one exception is your CLI API proxy's address and key, which go in the repo's own `.env` (gitignored) and are read at every launch.

| Variable | What it changes |
|---|---|
| `AGENT_TEAM_HUMAN` | Your name on the board and in questions. Your seat is the name in lowercase. Default: `user`. |
| `AGENT_TEAM_TRACKER` | Where the work comes from when your words name no link: `github` (issues, the default) or `linear` (through the Linear MCP server). A Linear or GitHub link in the start command always wins. See [trackers](plugins/agent-team/docs/trackers.md). |
| `AGENT_TEAM_MAC_LINEUP` | The lineup `launch/mac` uses, if you keep your own outside the repo. |
| `AGENT_TEAM_SERVER_LINEUP` | The lineup the server scripts use. A lineup's `host_lineup` key gives its path on the server. |
| `TEAM_RUNS_ROOT` | Where run folders go on a Mac (default `~/.local/state/agent-team/mac/runs`) and for issue lanes and alert triage (default `~/.local/state/agent-team/lanes/runs`). |
| `AGENT_TEAM_STATE` | The Linux server's state folder; its runs go under `<state>/server/runs`. Default: `~/.local/state/agent-team`. |
| `AGENT_TEAM_SAVED` | Where `team done` saves a finished run. Default: `~/.local/share/agent-team-runs`. |
| `AGENT_TEAM_CONVERT` | A command that turns a folder of session logs into ATIF, as a Rex lane's `LANE_CONVERT` (trace-to-skill's `convert`). `team done` runs it on each CLI's log folder in the saved run, as `<command> <folder> --all --out <saved run>/atif/<folder without dots and slashes>` (`.gemini/antigravity-cli/brain` goes to `atif/geminiantigravity-clibrain`), before `AGENT_TEAM_AFTER_SAVE`. Unset by default: nothing is converted. |
| `AGENT_TEAM_SAVED_DB` | A psql database, such as `lanes`, whose `saved` table gets one row per saved run, as a Rex lane's: its trigger wakes trace-to-skill's refinement loop on `run_saved`. Read from the environment, else the repo's `.env`. Unset by default: no row. See [how a team ends](plugins/agent-team/README.md#how-a-team-ends-and-what-is-saved). |
| `AGENT_TEAM_PUBLISH` | An ssh host, such as the Mac trace-to-skill runs on, that each saved run is copied to (its own `~/.local/share/agent-team-runs/<team>/`); the `AGENT_TEAM_SAVED_DB` row then goes into that host's database. Read from the environment, else the repo's `.env`. Unset by default: a run stays where it was saved. |
| `AGENT_TEAM_AFTER_SAVE` | A command `team done` runs once a run is saved, with the saved folder as its last argument, for example to start a refinement. Unset by default: nothing runs. |
| `AGENT_TEAM_PROXY_ENV` | A file holding `LANE_PROXY` (your own CLI API proxy's address) and `LANE_PROXY_KEY` (its key), as a Rex lanes' `.env` holds them, read in place of the repo's own `.env`. When either holds them and the proxy answers, every seat's CLI goes through that proxy for its own process alone (a seat whose proxy does not answer starts on its own login and says why), so a team spends the proxy's tokens and none of your logins' limits. See [the proxy](plugins/agent-team/README.md#your-own-cli-api-proxy). Unset by default: the repo's `.env` is read, and with no proxy in it each CLI uses its own login. |
| `AGENT_TEAM_PYTHON` | A Python 3.14 or newer for the scripts to try first, when a seat's own `python3` is older. |
| `AGENT_TEAM_PG_PORT` | Linux server only: the port of its `agent_team` Postgres cluster. Default: `5433`. |
| `AGENT_TEAM_PSQL` | The `psql` to run, if Homebrew's `postgresql@18` is not linked onto your `PATH`. Default: `psql`. |
| `AGENT_TEAM_DIR`, `ISSUE_LANES_DIR` | Where each plugin finds the other, if neither the repo layout nor the plugin cache does. |

## Before you run it

- **The shipped rosters start every agent CLI with its permission prompts off** (`claude --dangerously-skip-permissions`, `codex --dangerously-bypass-approvals-and-sandbox`, `agy --dangerously-skip-permissions`, `cursor-agent --yolo`). Each seat's `command` in the roster is yours to change. Agents run as you, with your credentials, in the repo you point them at.
- **The board listens on the network.** On the Mac it binds to 127.0.0.1 unless the lineup's `board_bind` changes it. The Linux server and the issue lanes serve on the machine's Tailscale address. Anyone your tailnet lets reach that machine can read the board. Only devices of the tailnet user running the board can post comments. See [SECURITY.md](SECURITY.md).

## Repository layout

```
.claude-plugin/marketplace.json   the marketplace both plugins install from
plugins/agent-team/               the team plugin: scripts, launchers, lineups, skills, tests
plugins/issue-lanes/              the issue-lanes plugin
docs/media/                       the screenshots and demo video
AGENTS.md                         the rules for coding agents working here (CLAUDE.md imports it)
```

## Contributing

Bug reports and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first. Report security problems privately as [SECURITY.md](SECURITY.md) describes, not in public issues.

## License

[MIT](LICENSE)
