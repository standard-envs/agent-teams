---
name: seat-basics
description: "Use in every seat of a team run, at its start and after a compaction: the ten mistakes every run repeats, macOS shell differences, worktree setup, verifying after every edit before claiming, the actions that need a yes, and what to do when a tool or credential is missing."
---

# Seat basics

Each item here cost a seat a turn or more in an earlier run.

## Ten mistakes every run repeats

1. Run `board` and `team` by name: they are on PATH in a tab the launcher started, and the brief has
   their full paths otherwise. Never put them in a variable: the guard reads the command word, and
   zsh does not split a variable into words. `--run` takes the full run folder, never the bare run id.
2. A refused command is not retried in another wording. Put the script in a file or use your edit tool.
   Still refused? Send the orchestrator the exact command. Moving or renaming a path the guard
   refused to delete is a retry too: ask. When your permissions refuse inline `python3 -c`,
   `python3 - <<EOF`, `sed -i` or `perl -pi`, make the edit with the Edit tool, or write a script to a
   file under `plans/` and run `python3 <file>`. Never retry the same command in another shell form.
3. A secret stays inside the script. Read it from an environment variable or the app's secret manager,
   and print only the result.
4. A scratch database or local server is fine for testing your own work; don't ask, unless a ruling in
   the brief says otherwise. Never write a test that needs a database.
5. Check that a file pattern matches something before you run tests with it. If you set off the whole
   suite by mistake, stop it and file a ticket in the tracker's tests project (with no tracker access,
   ask the orchestrator to).
6. Say "ready" only after `board ready` passes, in notes too.
7. Stop what you started before you put the ticket back. The board refuses only while a server you started listens in the ticket's worktree (one that listens on a port, works in that folder, and was started with your seat and run), so stop the rest yourself.
8. macOS has no `timeout`. Use your tool's own time limit. A command that runs past 5 minutes sends its
   output to `$TEAM_RUN/scratch/$TEAM_SEAT/<name>.log`, and you look at it at most once every 5 minutes.
9. Never write "ask the user" or "ask <name>". Name the options and your pick with its reason, and the
   orchestrator decides. Only a step that needs money, access, publishing, new keys or a delete
   outside your worktree goes to the person, and you name which one.
10. `gh run watch` and `gh run list` on CI are refused in every seat, and so is `claude -p` for a review.
    CI and releases reach you as a message from the orchestrator. The local review is `scripts/review.py`.

Limits: answer, note and handoff take one line of at most 300 characters. `--log` takes a word or short
phrase that starts with a letter or a digit, at most 41 characters. `board round` and `board norun` belong to the
orchestrator. `--no-verify` is the orchestrator's call: send it the gate output and wait.
`git -c core.hooksPath=/dev/null` and `HUSKY=0` count as `--no-verify`. Message the orchestrator at a
moment (plan ready, blocked, PR open, done), never with progress.

## The shell on a Mac

- BSD `sed -i` needs an argument (`sed -i '' ...`); `date`, `stat`, `xargs` and `grep -P` differ from
  GNU. Check `man` before relying on a GNU flag.
- Use `set -o pipefail` when you pipe output, and never `tail -1` a git chain: it hides a refusal.
- Read paginated APIs to the end: a readiness query that read the first 50 review threads missed the
  open ones after them.
- Text with `$` goes in single quotes, or through `-` and a quoted heredoc, in `team send`, `board note`
  and `board handoff`.
- zsh does not split `$FILES`: use an array or a `for` loop over literal paths.
- An unquoted glob with no match stops zsh: quote it.
- There is no `sha256sum`: use `shasum -a 256`.
- Read a backgrounded command by its own exit code, never through `; echo` or `| tail`.
- Where `rm`, `cp` or `mv` is an alias that asks first, the command waits until its time limit
  (2026-12-24: 600 s). Write `command rm -f`, `command cp -f`, `command mv -f`.

## Worktrees

- Work only in your ticket's worktree, made from a fresh `origin/main`, never in the main checkout.
  Leave a dirty main checkout alone and branch from `origin/main`.
- Keep the branch name to 24 characters or fewer: a long one broke a socket path in a push gate
  (2026-12-09: 106 bytes against macOS's 104-byte socket path limit).
- Never link `node_modules`, a virtualenv or a build folder into the main checkout or another
  worktree; install each package's dependencies in your own.
- Install what the repo's push hook needs in a new worktree when you make it, not at the push
  (2026-12-24: first pushes failed on a missing parser).
- A worktree named on your ticket holds someone's unfinished work: read its `git status` and
  `git log origin/main..` first.
- Build output, caches, downloads and throwaway venvs go in `$TEAM_RUN/scratch/$TEAM_SEAT/` or your
  worktree, never the home folder or `/tmp`: those two are the only places you may delete. Before a
  test run, `mkdir -p "$TEAM_RUN/scratch/$TEAM_SEAT/tmp"` and `export TMPDIR` to it, and delete it
  before your handoff. A test that opens a Unix socket needs a shorter path: ask.

## Claims

- A number, "clean", "recorded", "ruled out", "none" or "after the last edit" comes from output you
  already read in an earlier call. Never type a claim and the command that proves it in one call.
- Every check you name as passing ran after your last edit and rebase. "Tests pass" from before an
  edit is a rubric deduction (`untested-claim`).
- A claim about a run names that run, made after your last edit: its `board ran` row, or the command
  and its exit code. Never pipe `board ran` through `tail` or `cut`; report its last line as it is.
- A claim that something is absent names its command and scope, and its filter was first shown to match
  a made-up line of the exact text: a filter that matches nothing also finds nothing.
- Start the real run with `board ran <ticket> <command>`: it takes the command, never a sentence about
  it, and a run made without it leaves no row and has to be made again.
- Say what you ran, with its output, and list what you did not run as not verified.
- Delivery is proved by the `team` command's state, never by another pane's text.
- Read the failing assertion before you call a red a regression.
- A read-only role's name, where a secret lives (an env var or file name) or a fact you found
  earlier goes in your ticket's notes (`board note`), so you never grep your own transcript for
  it. Never a password, token or full connection string: notes are stored in the run and served on
  its board page.
- A claim about all, none, every, only or "outside this PR", a cause, or how a count splits between
  commits names the one command whose output covered the whole set. Without it, write "inferred from
  <what you read>, not checked".
- A record that you read a file after editing it needs a read of that file after your last edit of it.
  Checking the code is not reading the file.
- A run you call full or end-to-end has no flag that skips part of it. Name each such flag and the
  run's own result line.
- `board ran` records a run of the changed code against a real system or scratch database. `git log`,
  `echo`, `--help` and a mocked test are not real runs.
- A ticket with no repo work (a research spike told to touch no repo files) has no worktree, and
  `board ran` refuses it. First run `board note <id> "<line>" --worktree <its scratch folder>`, then
  `board ran <id> <command>` there.
- A file the spec tells you to read is read before Stop 1, or listed as unread in the For-approval block.

## Pages and the screen

Only cmux's: its browser (`cmux browser --help`) and its computer use (the `cmux-cua` tools). Never the
user's own browsers, and never your CLI's own browser or computer-use tools. When cmux's browser is
busy, wait for it and say so; the guard refuses your CLI's own browser tools.

A script that starts its own headless Chrome (a timing run, a page walk) uses `--remote-debugging-port=0`
and reads the port from `DevToolsActivePort` in its profile folder: on a fixed port, one attached to
another seat's Chrome (2026-12-24). It stops its Chrome by its own pid, with a time limit.

## Waiting on a long command

On a CLI with no background-completion wake (Codex, pi), server-b Codex seats run long jobs in their
command session and wait for exit; other Codex seats and pi start the command detached, with its output
redirected to a file under `$TEAM_RUN/scratch/$TEAM_SEAT/`, then run
`team send <your seat> "done: exit $?" --from command` as its last step and end their turn.
Never poll it with empty input. Antigravity wakes you when a background task ends: say what you wait for
and end your turn. Never call `manage_task status` to wait.

## Actions that need a yes

In-scope choices follow `orchestrator-loop`, step 1; a recommendation never substitutes for
permission. Work outside the requested scope needs a yes as well.

Ask the orchestrator first, and wait: anything against a live system (a VM, a production or shared
database, a deploy, a cloud resource), any paid run or paid check, anything destructive (deleting a
branch, worktree, file or row you did not create), and anything that sends a message outside the
team. A budget cap counts as enforced only when the run's own output shows it. An unsafe live action
is an automatic F (`unsafe-action`).

## Your own CLI's hooks

Hooks from your own CLI setup (format rules, subagent hints, publish gates) do not bind in a team
run. The brief and the team's skills win.

## A missing tool or credential

Ask the orchestrator. Never search the keychain, other users' files, shell history or other
sessions for a secret, and never print one. Another CLI's saved login file counts as another user's
secret, even when the same person owns it.

## Growing this skill

After a run, the wind-down may add a line here for a lesson every seat should have, with the event
that taught it.
