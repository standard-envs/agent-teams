# Lane handbook

Read this before your first task. Each line here was a failed call in an earlier run.

## Shell

- The Bash tool on the server runs zsh. A variable holding a command is not word-split: write the
  command out, or use an array. A glob that matches nothing is an error: quote it or check first.
- Don't name a shell helper after an existing alias (`g`, `gs`, `ll`, ...).
- `cp`, `mv` and `rm` are aliased to `-i` here and hang unattended commands; use `/bin/cp -f`, `/bin/mv -f` and `/bin/rm -f` on your own files.
- Codex seats run long jobs in their own command session and wait for exit. A bare `nohup ... &` job started from a command dies; for other Codex and pi seats, see the detached completion-message method in `waiting-and-messaging.md` under “Waits that cost nothing.”
- Quote every argument that holds spaces, `#`, `*`, `?` or brackets.
- Keep `set -o pipefail`, and write a read-only pipeline so its normal end is not an error: `sed -n
  1,20p` in place of `head -20` (head closes the pipe, and the command before it exits 141), and
  `grep x || [ $? -eq 1 ]` where no match is an answer (a real grep error, exit 2, still fails).

## The team commands

- `team assign` clears a seat's session; don't use it while that seat has a running job. Message the seat and let it `board take`.
- `board block` locks a ticket until the orchestrator reopens it; send questions by message instead.
- `board` and `team` are the absolute paths the brief gives you. Don't search for them; there may be
  more than one copy on the machine, and only the brief's is current. A shell variable holding that
  path (`B=...; $B show`) is the same mistake: write the path out every time.
- Pass the run as the full folder path (`--run <run folder>`), never the bare run id, or rely on
  `TEAM_RUN` in a launcher seat.
- Board notes, answers and handoffs are capped at 300 characters. Longer text goes in a file under
  the run's `plans/`, and the note names the file.
- Every real run starts as `board ran <ticket> <command>`, so it is recorded the first time; never
  run it again only to record it.
- `board --help` and `board <command> --help` list exact arguments; read them before guessing.
- `board take <id>` before you touch a ticket, every time, including after a restart. Never work a ticket
  you do not hold.

## Git

- Check the default branch before branching: `git remote set-head origin --auto && git symbolic-ref --short refs/remotes/origin/HEAD`.
  Not every repo uses `main`.
- Worktrees go under the repo's `.worktrees/`.
- Never write in another seat's worktree or folder.

## Database

- The database CLI runs one statement per call.

## Reports

Message the orchestrator at four moments, one line each, in single quotes:

- plan ready: `plan ready <ticket> <plans/ file>`
- blocked: `blocked <ticket>: <what you need>`
- PR open: `PR open <ticket> <URL>`
- done: `done <ticket>`

## After a compaction

Re-read the brief's "This run's rulings" section and your ticket's notes before the next step.
