# Waiting and messaging

Every turn a seat spends waiting re-reads its whole context. Wait so the wait costs nothing.

## Waits that cost nothing

- A process you started: `tail --pid=<pid> -f /dev/null` in a background command; its completion
  wakes you.
- A file that will appear or change: `inotifywait -e close_write,create <dir>` in a background
  command.
- A long command: start it in the background and let its completion wake you.
- Codex and pi have no background-completion wake. Server-b Codex seats use the command-session
  instructions in `lane-handbook.md`; other Codex seats and pi start the command detached, with its
  output to a file under your scratch root and `team send <your seat> "done: exit $?" --from command`
  as its last step. Say what you wait for, and end your turn.

## Never

- Sleep loops (`while ...; do sleep N; done`) in the foreground.
- Re-arming a monitor every time it expires. One earlier lane re-armed one 27 times; a codex lane
  made 166 wait calls in two hours.
- Watching PR checks or review threads yourself. A script does (`hooks/pr_queue.py`): it messages the
  orchestrator, who messages the seat whose PR it is.
- Polling a running command with empty input (Codex `write_stdin`): about 190 polls in run
  2026-12-15-2215.

## Messages

- One message per moment (plan ready, blocked, PR open, done), not a burst.
- Put the point in the message. If it needs more than a line, write a file under `plans/`; the
  message says what the file decides, not only "read this file".
- If a send fails on the pane lock, wait for its completion and send once more; don't send a second
  copy while the first may still land.
- A seat that cannot use `cmux agent message` replies through the board: `board note <id> "<line>"`, and
  the orchestrator reads notes each round.

## Between tickets

The orchestrator clears a seat between tickets. Everything the next ticket needs is in its spec,
the brief and its notes, never in the seat's memory of the last one.
