---
name: run-team
description: "[Mac] Use when orchestrating a team of coding agents in cmux surfaces on one Mac (or tmux panes) that builds an epic's specs into merged PRs, one seat per spec: the run folder, cmux agent messages and seats by rung, on top of the three skills every orchestrator reads."
---

# Run a team from specs to merged PRs

**Read three skills first:** `orchestrator-loop`, `report-cards` and `save-tokens`. They are the job, on any machine; this one is what is particular to a Mac.

You are the orchestrator. Seats are other agent sessions in cmux surfaces of one workspace on this Mac, each titled by its seat (`agent1` to `agent12` when `orchestra.py` started them, or `opus1`, `sonnet2`, `codex1` in a workspace made by hand). You hand one spec to one seat, approve its plan and its diff at two stops, and let CI and the review bots decide each PR. The user watches every seat and the files in the run folder. This is the second half of a team run; the first half is the `plan-epic` skill.

`board` and `team` are `<plugin>/bin/board` and `<plugin>/bin/team`: run them by name in a tab `orchestra.py` started (they are on PATH there), by full path elsewhere, and never from a variable set anywhere but the command's first line. Outside such a tab (no `TEAM_RUN`), add `--run RUN_DIR`.

## The run folder

`orchestra.py up` (the `orchestra` skill) or `team.py team` creates it from `templates/team-run/`:

- The record is the run's store, reached only through `board` and `team`. With a `store.json` in the folder (every lineup here) it is the team's Postgres database, shared by its runs: the roster, board, comments, logbook, ledger and messages are rows, and the folder holds only the files below. Without one it is the folder's own `agents.json`, `tickets.jsonl` (with the views `board.md` and `board.html`), `logbook.md`, `ledger.jsonl` and `messages.jsonl`.
- The roster (`team roster`): `orchestra.py up` writes it when it starts the tabs; `discover` writes it from a workspace you started by hand.
- `brief.md`: the lane rules every seat reads before every task, with the real paths filled in. Write the user's rulings into its "This run's rulings" before the first assignment, and name the run's tickets with `board scope <id>...`, so a ticket left from an earlier run is not taken.
- The board: seats take and put tickets with `board`, and nobody edits the record or its views. The `orchestra` skill has the commands, and how the user's comments reach you.
- The logbook: one row per step, appended by every seat with `team log` and read with `team logbook`.
- `plans/`: each seat's plan (`<seat>-<spec>.md`) and diff summary (`<seat>-<spec>-diff.md`). Your ruling goes as the last line of the file.
- `team.toml`: step classes, the rung each one needs, who fills them, and `merge_by`.
- A group with its own skill folder (`skills/<group>/`, such as `skills/server-b/`) has its rungs, grading and rules there: load it first, and it wins where it is stricter than this skill.
- Report cards: `board cards`, also on the board. The run's `report-cards.md` is the rubric only. The ledger (`team ledger`, `team tally`) stays for pipeline rounds that are not tickets.

## Messaging over cmux

cmux's rule is: to reach another agent, use `cmux agent message`; never type into its terminal (docs: github.com/manaflow-ai/cmux/blob/main/docs/agent-messages.md). The receiving agent's own hooks deliver the message, so it can't land in a half-typed prompt.

**How a message arrives.**

| Seat | When it sees a message |
|---|---|
| Claude, idle | It wakes up; its hook checks about every 2 s. |
| Claude, busy | At its next step. |
| Claude, waiting on a permission, question or plan prompt | Only after that prompt is answered. |
| Codex, busy | When its turn is about to stop: the turn continues with the message. |
| Codex, idle | Only at its next prompt, because Codex hooks can't wake it. |
| Antigravity (agy), Cursor, Grok | Not in cmux's doc: `team send` types the line, and only when the seat is idle. |

Headless `claude -p` and `codex exec` never receive messages.

Seats must run Claude through cmux's wrapper: type `claude` in a cmux terminal. A session started some other way gets no hooks and never receives anything.

**Sending.** `team send <seat> "<line>"` does the right thing per seat and says what happened:

- A Claude seat, or a busy Codex seat, gets `cmux agent message <surface> --from orchestrator --json -- "<line>"`. After a few seconds `team send` reads the message's state:
  - `delivered` or `read`: fine.
  - `queued` at an idle seat: exits 3 (it was sent; don't send it again). Its Claude isn't running through the wrapper, or a prompt is waiting on a human. `team peek` it.
  - `failed`: exits 1 with the reason, for example messages turned off for that seat.
- An idle Codex seat, or another harness, gets the line typed: pasted, then Enter as its own call, then its screen read again. `(typed, but it still looks idle)` means `team peek` it; in the Mac run two typed tasks sat unsent for two hours.
- `team send` to a Codex seat re-checks a message that is still queued. After a send that says queued, run one `team inbox <seat>` check: only if that message is still `queued` and `team peek <seat>` shows it idle, type the message. That is one check, not polling.
- The spec goes in the assignment message, never in a second message.
- `team clear <seat>` types `/clear` (`/new` for Codex), because a slash command can't travel as a message. It refuses a busy seat and your own surface; the Mac run typed `/clear` into the orchestrator's own prompt three times. Codex's `/new` and agy's `/clear` open a menu: `clear` presses Enter on it only when the row it wants is highlighted, and otherwise exits 1 `did not finish`, so `team peek` the seat.

**Without `team`.** The raw commands:

- `cmux agent message <surface|workspace> --from <name> -- "<text>"`: the text goes as a plain argument after `--`. Never use the stdin `-` form, which delivered empty messages in the Mac run.
- `cmux agent message --reply-to <id> -- "<text>"` takes no target. It fails once the sender's surface has closed, so address a surface instead.
- `cmux agent inbox --surface <ref> [--state queued|delivered|read|failed]` shows messages and their state; `team inbox [seat]` prints counts per seat, or one seat's latest messages.
- `cmux agent messages status <ref>` shows whether a seat receives messages.

**Your replies arrive the same way.** A seat's message wakes you, so never poll and never sleep-wait. Send the work, end your turn, and read replies as they come. Use `team status`, `team inbox` or `team peek` only when a seat has been silent for a long time.

**Before the first task,** `team send <seat> "ping: reply with <plugin>/bin/team send orchestrator pong --from <seat> --run '<RUN_DIR>'. Take no ticket, including one named in your start text, until a message whose text, or the file it points to, starts 'Your ticket is' and names one: that message is your assignment, and you then run 'board take <ticket>' yourself."` to every seat: one told only to reply looks for a way. Each send must say `delivered`, and each seat must answer. Count the pongs from the full `team inbox`, not its tail. A seat that doesn't answer is fixed before it gets work.

Anything longer than a line goes in a file under `plans/`, and the line names it. `team send` does this itself for text with a newline or over 600 characters.

## Seats by rung

Every seat sits on one rung, named in the lineup's `rungs` key; Opus, Neon and Astra are listed on XHIGH and HIGH both, and the seat's launch effort picks (xhigh or max is XHIGH). `docs/tiering.md` has the ladder, and `team.toml` has the step classes (research, mechanical, build, hard, database, review, qa, ruling) and the rung each needs. Assign a ticket to a seat on its class's rung, then by that seat's card for the class. A higher-rung seat may take a ticket when its own rung is busy; a lower one never does, and `board take` refuses it. Hand it over with `team assign <seat> <ticket>`.

Keep as many seats busy as the machine allows. Measure cores, load and memory at the start and before adding seats, and log the numbers.

## Keeping the user oriented

- Start every status reply with the board's address (the live board's URL, `http://127.0.0.1:8797/` on the Mac, or `board.html` in a run on files; also the `board` tab), then what changed. In the Mac run the user asked "where is the current board?" and "is anyone doing anything?".
- The board shows each seat's ticket, its last note and its age, and flags a quiet seat. Free seats show as free, so an idle team is visible. Read it instead of asking seats for status.
- Record and act on the recommended pick for in-scope choices; only steps needing the person's
  own action or explicit permission go to waiting, following `orchestrator-loop`, step 1.
- The user's comments on tickets arrive as `[from <seat>] <Name> commented on <id> ...` messages (`$AGENT_TEAM_HUMAN` sets the name and seat; unset, `[from user] The user commented on ...`), to you or to the seat holding the ticket. A comment is their instruction for that ticket; act on the ones sent to you, and read `board comments <id>` for the whole text.
- The board is the run's record while it runs. The project's "Pick up here" issue is opened at the start with where the repo stood and written in full at the end (`wind-down`). Point the user at the board, not at a handoff.

## No subagents, for you either

The team is the network. Never start a subagent, workflow, agent team or headless agent CLI, in your own session or by approving a plan that names one. A second look is a review step on another seat. In a team run the plugin's hook refuses Agent, Task and Workflow, and headless `claude -p`, `codex exec` and the other seats' CLIs, except the one local review per ticket.

## Cleanup

A seat that finishes stops its servers, and nothing it started keeps running; leftover worktree processes ate memory and CPU in the Mac run. You own the list of what is still up (the `wind-down` skill). A seat removes its own worktree only after its PR merges.

## Never

- Merge `main` into a branch: rebase onto `origin/main`.
- Deploy beyond what merging to `main` already does, delete what a seat did not create, or read `.env`.
- Replace a seat on your own: a replacement is a proposal to the user.
- Keep a rule you set during a run only in the run folder. A rule that should last goes into the plugin as a PR (the `wind-down` skill).
