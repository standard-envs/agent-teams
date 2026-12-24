# The Linux server

On a Linux machine the team runs as one tmux session per seat: an `orchestrator`, then `agent1` to `agent10` from `lineups/server-roster.json`. The sessions keep running when a terminal window closes or the ssh link drops, so you can start the team at the server's desktop, look in from the Mac, and come back later. The team's record (board, comments, ledger, logbook, messages, seats, the orchestrator's notes) lives in a local Postgres database and rolls from run to run. A live board is served on the server's tailnet address, so the Mac can open it too.

Paths below are relative to the `agent-team` folder of your clone of the repo at `~/Projects/agent-teams`, so start with `cd ~/Projects/agent-teams/plugins/agent-team`. That clone location is what the Mac expects (`host_repo` in `lineups/server.json`); put it elsewhere and change `host_repo` to match.

## Set up (once per machine)

1. Install what the scripts call:
   - Debian or Ubuntu, with `sudo` (the database setup uses `apt-get` and Postgres's cluster tools)
   - `tmux`, `jq`, `git`, `gh`, `/usr/bin/python3` 3.14 or newer, `zsh` at `/usr/bin/zsh`
   - `tailscale`, signed in, for the board
   - Ptyxis for the desktop view; for the `--cmux` view, `npx` and systemd
   - the agent CLIs the roster names: `claude`, `codex`, `agy`, `cursor-agent`, `pi`
2. Install agent-team and issue-lanes in Claude Code on the server, from the clone at `host_repo` (here the default):
   ```
   claude plugin marketplace add ~/Projects/agent-teams
   claude plugin install agent-team@agent-teams
   claude plugin install issue-lanes@agent-teams
   ```
   The orchestrator's slash commands come from them, and so do the hooks (the guard against subagents, headless CLIs and pushes from a stopped branch) and skills of every Claude Code and Grok seat. Codex, Pi and Antigravity seats take their hooks from the clone. To update later, see [Updating the server](#updating-the-server).
3. Set up the database:
   ```
   launch/server --setup-db
   ```
   This installs the `postgresql` package if no server is installed, with the package's default cluster turned off, so port 5432 stays free for any Postgres you already run. It then makes a cluster `agent_team` on `localhost:5433`, a role for your user with peer login over the local socket (no password anywhere), the database `agent_team`, and the tables in `schema/`. It checks before each step and prints "already" for steps it finds done, so it is safe to run again. Run it after any pull that adds a file to `schema/`.

   `AGENT_TEAM_PG_PORT` picks another port. If you use it, change `store` in `lineups/server.json` to the same port.
4. Check:
   ```
   launch/server --dry-run ~/Projects/my-repo
   ```
   This prints whether a new run would start or which run it would reconnect to, the board's URL, and what each seat would do. It changes nothing.

## Start or reconnect

**At the server's desktop**, with one Ptyxis tab per seat:

```
launch/server ~/Projects/my-repo
```

The directory is where new seats start (default: your home folder). `launch/server --cmux` opens the seats in a cmux TUI instead. The launcher also opens the board in your browser.

**From the Mac**, see [the Mac's view of the server](#the-macs-view-of-the-server) below.

Both do the same thing on the server:

- **No seat is running:** a new run. Its id is the local start time (`YYYY-MM-DD-HHMM`, with `-b`, `-c`, ... added when taken). Its scratch folder, `~/.local/state/agent-team/server/runs/<id>`, holds `store.json`, `lineup.json`, `msgs/`, and the filled-in `brief.md` and `team.toml`. `AGENT_TEAM_STATE` moves the state folder.
- **Seats are running:** each session remembers its run (the tmux option `@team-run`), so the launcher reconnects to that run and starts only the missing seats, into the same run. A running session with no `@team-run` was started some other way; the launcher reports it and leaves it out.
- **Every time:** the seats' tmux panes are written to the database (`seats`) and to the registry the orchestrator messages from, `~/.local/state/agent-team/server/agents.json`. The tmux session `board` serves the live board; it is restarted only when the run changes.

Every seat starts with `TEAM_SEAT` and `TEAM_RUN` set, so `board.py` and `team.py` need no flags inside it. A seat's CLI runs with `exec`, so when the CLI exits its session ends; run the launcher again to restart it into the same run.

`AGENT_TEAM_SERVER_LINEUP` points the launcher at another lineup file. `ORCHESTRA_TMUX` (default `/usr/bin/tmux -L default`) and `ORCHESTRA_REGISTRY` override the tmux command and the registry path.

## The Mac's view of the server

On the Mac, in a terminal inside the cmux app:

```
launch/server-from-mac --check
launch/server-from-mac --directory ~/Projects/my-repo
```

The Mac runs the plugin's scripts from the clone on the server over ssh. It needs:

- **An ssh route.** The Mac connects to the ssh host named by `ssh_host` in `lineups/server.json` (default `server`) with `BatchMode`, so key login must work without a prompt. A `Host server` block in `~/.ssh/config` is the simplest way.
- **The clone on the server** at `host_repo` (default `~/Projects/agent-teams`), with Tailscale on both machines for the board.
- **The plugins installed in Claude Code on the server**, from that clone ([Set up](#set-up-once-per-machine), step 2).


`--check` tests the ssh route, prints how many seats the server's lineup has and the board URL, and starts nothing on either machine.

Without `--check`, the Mac opens a cmux workspace titled `Orchestra` with one tab per seat. Each tab runs `ssh -tt <ssh_host>` and attaches to that seat's tmux session; the board opens in a browser pane beside them. `--directory` is a path on the server: new seats start there, and a running seat with no window in that directory gets one. Each run opens a new `Orchestra` workspace, so close the old one first.

To keep your own settings out of the shipped file, point `AGENT_TEAM_SERVER_LINEUP` on the Mac at a copy. The Mac reads only `ssh_host`, `host_repo`, `host_lineup`, `lineup` and `workspace` from it. `host_lineup` names a lineup file on the server (a `~` there expands on the server), which the server's scripts then use in place of their own `lineups/server.json`.

## Updating the server

A new version reaches the server's seats in three steps, run on the server. Pulling the clone alone updates the scripts but leaves Claude Code and Grok seats on the old hooks and skills.

1. Pull the clone at `host_repo` (here the default) and update the plugins installed from it:
   ```
   cd ~/Projects/agent-teams && git pull --ff-only
   claude plugin marketplace update agent-teams
   claude plugin update agent-team@agent-teams
   claude plugin update issue-lanes@agent-teams
   ```
   `claude plugin list` shows the installed versions; they should match `version` in the clone's `plugins/*/.claude-plugin/plugin.json`.
2. End the running seats ([Stop](#stop)). A seat keeps the hooks and skills it started with, whatever its CLI, and the launcher starts only the seats that are missing, so a seat left running stays on the old version.
3. Run the launcher again.

## Two teams on one server

A big server can run two teams at once, for example one on a product repo and one on a datasets repo, each with its own work source. The second team is a second lineup, which differs from the first in four keys:

| Key | `lineups/server.json` | `lineups/server-b.json` |
|---|---|---|
| `lineup` (the team: its run folders, its rows in the database, its registry) | `server` | `server-b` |
| `sessions` (the prefix of its tmux sessions) | none: `orchestrator`, ..., `board` | `b-`: `b-orchestrator`, ..., `b-board` |
| `board_port` | 8797 | 8796 |
| `workspace` (the cmux workspace the tabs open in) | `Orchestra` | `Orchestra B` |

The seats keep their names (`orchestrator`, `agent1`, ...) inside each team, so messages and the board work the same in both. Start the second team with its lineup, on the server or from the Mac:

```
AGENT_TEAM_SERVER_LINEUP=$PWD/lineups/server-b.json launch/server ~/Projects/datasets-repo
AGENT_TEAM_SERVER_LINEUP=~/Projects/agent-teams/plugins/agent-team/lineups/server-b.json launch/server-from-mac --directory ~/Projects/datasets-repo
```

Copy `server-b.json` and rename it for what the team does (`lineup`, `sessions`, `workspace`). Give it its own roster file if the two teams should not share models. Size the two rosters together against the machine: two teams run twice the agents.

### Server B with a Neon orchestrator

`lineups/server-b-neon.json` is server B with its roster's `neon` seat (Gemini Neon on `agy`, at high effort) as the orchestrator, by `"orchestrator": "neon"`, as MacC is on the Mac. Its `"orchestrator_env"` has agy compact the orchestrator's conversation at 800k tokens. It is the same team as `server-b.json`: the same `lineup` (so the same run folders, record, report cards and `skills/server-b/` manual), tmux sessions, board port and workspace. Start it in place of `server-b.json`, never beside it: end server B's seats first ([Stop](#stop)), since the launcher starts only the seats that are missing.

```
AGENT_TEAM_SERVER_LINEUP=$PWD/lineups/server-b-neon.json launch/server ~/Projects/datasets-repo
AGENT_TEAM_SERVER_LINEUP=~/Projects/agent-teams/plugins/agent-team/lineups/server-b-neon.json launch/server-from-mac --directory ~/Projects/datasets-repo
```

In `agy` the command is `/agent-team:agent-team-cmd-start-backlog`: every `agy` seat gets the plugin installed in its own home (the plugin's [README](../README.md) says how).

The `neon` seat is also a seat of the team (`agent9`; `agent6` on server B, which starts without the three OpenAI seats).

### Server B with a Grok orchestrator

`lineups/server-b-grok.json` is server B with its roster's `grok` seat (Grok 4.7 on `cursor-agent`, at high effort) as the orchestrator, by `"orchestrator": "grok"`. Like `server-b-neon.json`, it is the same team as `server-b.json`, with the same board, record, run folders, report cards, sessions and workspace, so it runs in place of server B and never beside it.

```
AGENT_TEAM_SERVER_LINEUP=$PWD/lineups/server-b-grok.json launch/server ~/Projects/datasets-repo
AGENT_TEAM_SERVER_LINEUP=~/Projects/agent-teams/plugins/agent-team/lineups/server-b-grok.json launch/server-from-mac --directory ~/Projects/datasets-repo
```

Grok loads the Claude Code plugin, so its slash commands include the plugin's commands, named without the plugin: type `/start-backlog`, not `/agent-team:start-backlog`. The `grok` seat is also a seat of the team (`agent8`; `agent5` on server B).

### An all-Claude heavy team on the server

`lineups/server-usage-killer.json` is the server's team with the seats of the Mac's Usage Killer: an Opus orchestrator at xhigh over ten Claude seats, three Opus at xhigh (`agent1` to `agent3`), two Opus at high (`agent4`, `agent5`), three Sonnet at xhigh (`agent6` to `agent8`), and Haiku at xhigh (`agent9`) and max (`agent10`). It lists its own `agents` in place of a roster. It is the same team as `server.json`: the same `lineup` (so the same run folders, record and report cards), tmux sessions, board port and workspace. Start it in place of `server.json`, never beside it: end that team's seats first ([Stop](#stop)). It can run beside server B.

```
AGENT_TEAM_SERVER_LINEUP=$PWD/lineups/server-usage-killer.json launch/server ~/Projects/my-repo
AGENT_TEAM_SERVER_LINEUP=~/Projects/agent-teams/plugins/agent-team/lineups/server-usage-killer.json launch/server-from-mac --directory ~/Projects/my-repo
```

The command in its orchestrator is `/agent-team:start-backlog`, as on `server.json`.

## Kick off the work

In the orchestrator seat:

```
/agent-team:start-backlog                                        # a brief.md from the lineup's templates is the work
/agent-team:start-backlog https://linear.app/<workspace>/project/<project>   # a Linear project's open issues
/agent-team:start-backlog ENG-42                                 # one Linear issue
/agent-team:start-backlog https://github.com/<owner>/<repo>/issues/123
/agent-team:start-backlog <owner>/<repo>#123
/agent-team:start-backlog 123                                    # needs handoff_repo in the run's team.toml
```

In an `agy` orchestrator, the same arguments go after `/agent-team:agent-team-cmd-start-backlog`.

The command shows the seats, the tickets carried over from earlier runs, what each seat last worked on and the orchestrator's notes, then takes the issue or the brief as the run's work. The brief is `templates/team-run/brief.md`, filled in for the run. It holds the seats' rules and no work; a lineup's `templates` folder replaces it with your own, which can name the work.

## The board

The board is at `http://<the server's tailnet name>:8797/`; `launch/server --dry-run` prints the exact URL. It is bound to the server's tailnet address only, so any device on your tailnet that can reach the server can read it, and nothing outside the tailnet can. It refuses a request that names any host other than its own address or tailnet name.

Each page load is drawn fresh from the database and reloads every 10 seconds. It shows the tickets by state, each seat's ticket and how long it has been quiet, and the report cards (grades by seat and by model). `/board.md` serves the same content as markdown. In a terminal: `board.py show` and `board.py cards`.

### Comments

Every ticket has a comments line (`add a comment`, or `N comments`). A comment is up to 2000 characters, line breaks kept. It is saved to the database, then sent with `team.py send` to one seat: the seat holding the ticket; for a ticket in review, the seat that put it there; otherwise the orchestrator. It arrives as one line:

```
[from user] The user commented on T12 (<title>): <the comment, cut at 300 characters> · all of it: board.py comments T12
```

With `AGENT_TEAM_HUMAN=Sam` it reads `[from sam] Sam commented on ...`. Set that variable in `~/.zprofile` or `~/.zshenv`: the seats start in a login shell and the board session in a non-interactive login shell, so `~/.zshrc` alone does not reach the board.

A busy seat is still sent the comment: its CLI queues the line until its current step ends. If the send fails, the page says `agent7 was not messaged: ...` and the comment stays saved. Seats see a ticket's last 10 comments when they take it, and `board.py comments T12` prints them all. From a terminal on the server, `board.py --run <run folder> --seat user comment T12 "<text>"` records one without messaging anyone (use your own seat if you set `AGENT_TEAM_HUMAN`).

**Who may post.** The server takes a comment only from a device signed in to the tailnet as the same user that runs the board (checked with `tailscale whois`), never from a tagged device, and only when the request's Host and Origin are the board's own address or tailnet name. That last check stops another website open in your browser from posting.

### After pulling a board change

The launcher restarts the board server only when the run changes, so new board code needs one manual restart:

```
launch/server --setup-db                   # applies any new schema file
tmux -L default kill-session -t =board     # the old board server; the seats keep running
launch/server                              # starts the board again
```

## Ask the database

```
psql "postgresql:///agent_team?port=5433"
```

```sql
-- what each seat last did
select distinct on (body->>'by') body->>'by' seat, body->>'id' ticket, body->>'op' op, body->>'ts' at
from events where team = 'server' order by body->>'by', n desc;

-- merged PRs per model across every run, from each ticket's last recorded outcome
select model, count(*) merged, round(avg(rounds), 1) mean_rounds
from (select distinct on (body->>'id') body->>'model' model, (body->>'rounds')::int rounds
      from events where team = 'server' and body->>'op' = 'outcome'
      order by body->>'id', n desc) o
group by 1 order by 1;

-- every comment on one ticket
select ts, by, body from comments where team = 'server' and ticket = 'T12' order by n;

-- the runs, newest first
select id, started, scratch from runs where team = 'server' order by started desc;
```

The team name is the lineup's `lineup` value (`server` here, `mac` on the Mac). Tables: `runs`; `seats` (one row per seat, with its run, model, command and tmux pane); `events` (board events, the same JSON a file run keeps in `tickets.jsonl`); `ledger`; `messages`; `logbook`; `notes` (free form, for the orchestrator); and `comments`.

## Change a model

Edit `lineups/server-roster.json` (see the README's [Lineups and rosters](../README.md#lineups-and-rosters)). A running seat keeps the model it started with. To switch it, end its session and run the launcher again; only that seat restarts, and it joins the same run:

```
tmux -L default kill-session -t =agent4
launch/server ~/Projects/my-repo
```

A seat you delete from the roster leaves the registry on the next start, but its tmux session keeps running until you kill it.

## Stop

End each seat with `tmux -L default kill-session -t =<seat>`, and the board with `=board`. `tmux -L default kill-server` ends everything on that tmux socket, including any sessions that are not the team's. The record stays in the database: the next launch starts a new run, and the open tickets are still on the board.

## When it goes wrong

- **`is Postgres set up? run launch/server --setup-db ...`:** the database is down or missing. Run `launch/server --setup-db`; `pg_lsclusters` shows the cluster.
- **`board: not served (tailscale ...)`:** Tailscale is down or has no IPv4 address. The seats still start. Bring Tailscale up and run the launcher again.
- **`<seat>: started outside the plugin; left alone`:** a session with that name was not started by this launcher. Kill it and run the launcher again.
- **`No live tmux target for: <seats>`:** a seat's session has no live pane. Run the launcher again; if it repeats, `tmux -L default attach -t =<seat>` and look.
- **"The agent registry changed during refresh":** two starts ran at once. Run it again.
- **The board does not load on the Mac:** check `tailscale status` on both machines, then `tmux -L default attach -t =board` on the server for the board server's error.
- **A `--cmux` tab shows an exited attach and is not reopened:** a known gap in `server/cmux-orchestra`. Close that tab in the cmux view and run `launch/server --cmux` again.
