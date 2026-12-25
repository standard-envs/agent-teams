# The Mac

On a Mac the team runs as tabs of one cmux workspace, `Mac Orchestra`: an `orchestrator` tab, `agent1` to `agent10` from `lineups/mac-roster.json`, and a `board` tab. Start it with `launch/mac`. By default the team's record (board, comments, ledger, logbook, messages, seats) lives in a local Postgres database, `agent_team`, and rolls from run to run, and the board is a live page this Mac serves at `http://127.0.0.1:8797/`. Without Postgres the team runs on files in its run folder.

Paths below are relative to the `agent-team` folder of your clone of the repo, so start with `cd agent-teams/plugins/agent-team`. Run every command in a terminal inside the cmux app: a seat started from an ssh shell cannot use cmux's messaging.

## Set up (once per Mac)

1. Install the [cmux](https://github.com/manaflow-ai/cmux) app, `python3` 3.14 or newer (the macOS system Python is older; Homebrew's works), `git`, `gh`, and the agent CLIs the roster names: `claude`, `codex`, `agy`, `cursor-agent`, `pi`. The launcher refuses to start when one is missing; see the README on [dropping a CLI](../README.md#drop-a-cli-you-dont-have).
2. A Postgres server on this Mac's local socket:
   ```
   brew install postgresql@18 && brew link --force postgresql@18 && brew services start postgresql@18
   ```
   Homebrew installs `postgresql@18` keg-only, so the link step is what puts `psql` on your `PATH`. If you would rather not link it, set `AGENT_TEAM_PSQL` to its full path (`$(brew --prefix postgresql@18)/bin/psql`).
3. The database:
   ```
   launch/mac --setup-db
   ```
   This creates `agent_team` (owned by you, reached over the local socket, no password) and applies `schema/`. Run again, it prints `database agent_team: already there` and brings the schema up to date, so it is also the step after a pull that adds a schema file.
4. Check:
   ```
   launch/mac --dry-run ~/Projects/my-repo
   ```
   This prints the run it would use, the board's URL and each tab's command. It changes nothing.

### Running on files instead

The lineup's `store` key is what puts the record in Postgres. Leave it out and the run keeps everything in its folder (`agents.json`, `tickets.jsonl`, `board.md`, `board.html`, `logbook.md`, `ledger.jsonl`, `messages.jsonl`), and the `board` tab opens `board.html` from disk. A file run has no comment boxes. To try it, copy `lineups/mac.json` to `lineups/mac-files.json` in the same folder, delete its `store` line, and start with:

```
AGENT_TEAM_MAC_LINEUP=$PWD/lineups/mac-files.json launch/mac ~/Projects/my-repo
```

## Start or reconnect

```
launch/mac ~/Projects/my-repo
```

The argument is the repo every seat starts in (default: the current directory). `/agent-team:orchestra ~/Projects/my-repo` does the same from inside Claude Code.

- **No `Mac Orchestra` workspace:** a new run named after its lineup, `<mm-dd-yy>-<lineup>` under the runs root (`12-12-26-mac-b` for `lineups/mac-b.json`), then `-2`, `-3`, ... when that name is taken by a folder or by a run in the database. The runs root is `$TEAM_RUNS_ROOT`, else `~/.local/state/agent-team/mac/runs`. On Postgres the folder is scratch: `store.json` (which database, team and run), `lineup.json`, `msgs/`, and the filled-in templates.
- **The workspace is open:** the run that recorded cmux's id for it, even after a rename. Only missing tabs start, matched by title. A running tab keeps its model; a lineup that changes it is refused.
- **Every time:** the seats are written to the database, a watcher keeps the roster in step with the open tabs (one whose title is not a plain name, such as a shell's `user@host:path`, does not join; its log is `<run>/locks/watch.log`), and the board server is started for this run, or restarted if it served another, before the board tab opens.

Each tab runs `export TEAM_SEAT=<tab> TEAM_RUN=<run folder> PATH=<plugin>/bin:"$PATH"; <command>`, so `board` and `team` work by name, in its own shell. The CLI is not `exec`'d, so if it exits the tab keeps a shell, and up-arrow then Enter starts it again.

`AGENT_TEAM_MAC_LINEUP` points the launcher at another lineup file.

## Moving from files to Postgres

If you ran the team on files first, give its lineup a `store` and `launch/mac` starts the next new run on Postgres:

- **A `Mac Orchestra` workspace still open on a file run** stays on files, and the launcher says so: `note: <run> keeps its record in files; a new Mac Orchestra workspace starts on Postgres`. To move over, close the workspace (that ends every seat), then run `launch/mac`.
- **The new Postgres run starts empty.** File runs are not copied into the database; their folders stay where they are, and you can delete them.

## The board and comments

The board at `http://127.0.0.1:8797/` is bound to this Mac only, unless you change `board_bind` (and `board_port`) in `lineups/mac.json`. It answers only to its own names (`127.0.0.1`, `localhost`), so a website that points some other name at this Mac cannot read it.

Each page load is drawn fresh from the database. The page reloads itself every 10 seconds, except while a comment box is open or holds text, or a column's `and N more` is open. `/board.md` serves the same content as markdown. In a terminal: `board.py show` and `board.py cards`; from a shell outside the team's tabs, add `--run <run folder>`.

Every ticket has a comments line (`add a comment`, or `N comments`). Done and Not ready yet show their newest 20 cards; the rest are under `and N more` at the foot of the column. Open the line, write, and press **Add comment**:

- The comment (up to 2000 characters, line breaks kept) is saved to the database first.
- Then one seat gets it as a message: the seat holding the ticket; for a ticket in review, the seat that put it there; otherwise the orchestrator. It arrives as `[from user] The user commented on T12 (<title>): <the comment, cut at 300 characters> · all of it: board.py comments T12`. Set `AGENT_TEAM_HUMAN` to put your name there (see the README's [person setting](../README.md#the-person-running-the-team)).
- The page comes back at that ticket and says who was messaged, or why not (`agent3 was not messaged: ...`). The comment stays saved either way.

Seats see a ticket's last 10 comments when they take it, and `board.py comments T12` prints all of them (`--json` for the rows). From your own terminal, `board.py --run <run folder> --seat user comment T12 "<text>"` (`-` reads stdin) records one without messaging anyone; use your own seat if you set `AGENT_TEAM_HUMAN`.

**Who may post.** On 127.0.0.1 the board takes comments only from this Mac, and only when the request's Host and Origin are the board's own address, so another website open in your browser cannot post. If you set `board_bind` to this Mac's tailnet address, it takes comments from devices signed in to the tailnet as your user instead, never from tagged devices; that check needs the `tailscale` command on the PATH, or its path in `BOARD_TAILSCALE`.

## The server, seen from the Mac

`launch/server-from-mac` opens the Linux server's seats as tabs of a cmux workspace titled `Orchestra`, attached over ssh, with the server's board beside them. The seats and the record stay on the server; the Mac keeps no run folder. Setup and options are in [server.md](server.md#the-macs-view-of-the-server).

## After a reboot

The board server and the watcher do not come back by themselves. Run `launch/mac` again with the same repo: tabs that are open are left alone, and both start.

If cmux brought the tabs back as plain shells, rerun each start line with up-arrow and Enter. If the tabs are fine but messages reach no one (cmux gave the tabs new ids), refresh the roster:

```
python3 scripts/orchestra.py roster --run <run folder>
```

If you closed the whole workspace, the launcher cannot tell which run it belonged to and starts a new one. On Postgres nothing is lost, since the board, logbook and comments belong to the team. A file run would start empty, so name the old one: `launch/mac ~/Projects/my-repo --run <run folder name>`.

## Ask the database

```
psql postgresql:///agent_team
```

```sql
-- every comment on one ticket
select ts, by, body from comments where team = 'mac' and ticket = 'T12' order by n;

-- the tickets with the most comments
select ticket, count(*) from comments where team = 'mac' group by 1 order by 2 desc;

-- what each seat last did
select distinct on (body->>'by') body->>'by' seat, body->>'id' ticket, body->>'op' op, body->>'ts' at
from events where team = 'mac' order by body->>'by', n desc;

-- merged PRs per model across every run, from each ticket's last recorded outcome
select model, count(*) merged, round(avg(rounds), 1) mean_rounds
from (select distinct on (body->>'id') body->>'model' model, (body->>'rounds')::int rounds
      from events where team = 'mac' and body->>'op' = 'outcome'
      order by body->>'id', n desc) o
group by 1 order by 1;

-- the runs, newest first
select id, started, scratch from runs where team = 'mac' order by started desc;
```

The tables are described in [server.md](server.md#ask-the-database).

## When it goes wrong

- **`... (is Postgres set up? ... launch/mac --setup-db on a Mac)`:** psql's own error comes first and says which: the server is down (`brew services start postgresql@18`), or the database is missing (`launch/mac --setup-db`).
- **`no Postgres server answers ...`** (from `launch/mac --setup-db`): the server is down: `brew services start postgresql@18`.
- **"Access denied - only processes started inside cmux can connect":** the launcher ran in an ssh shell or another terminal. Run it inside the cmux app.
- **The board tab cannot connect:** the board server is not running, usually after a reboot. Run `launch/mac`. Its log is `<run>/locks/board-server.log`.
- **`port 8797 is taken by another program; set board_port in the lineup`:** change `board_port` in `lineups/mac.json`, close the `board` tab, and run `launch/mac`; it reopens the tab on the new port.
- **The board has no comment boxes:** that run keeps its record in files (the board's header says `record: tickets.jsonl`). See [Moving from files to Postgres](#moving-from-files-to-postgres).
