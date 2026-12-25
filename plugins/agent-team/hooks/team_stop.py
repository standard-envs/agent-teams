#!/usr/bin/env python3
"""team_stop: the agent-team plugin's hook for a seat about to end its turn.

It starts the second AI on what the seat just did (scripts/checker.py), which the seat does not wait
for. And it keeps the seat going, once a turn, while the open PR of the ticket it holds now needs work
(the one it has taken, else one it put in review; unless a push of its own runs there, whose pre-push
hook is still on it), a server it started for
a ticket in review still runs, or it has not answered a mistake; the same list keeps it going once,
not at every stop. A held seat may always stop. Checks on a ticket with an open `board block` are
the orchestrator's ruling, not the seat's work.

The orchestrator it keeps going, the same once per list, while the board shows live seats free beside
ready tickets (its free-seats line), or most of them free with nothing ready, unless the orchestrator
is held.

With --failure (the StopFailure hook: a turn ended on an account, auth or API error) it tells the
orchestrator which seat stopped and why, and never keeps the seat going. A message that does not land
is left on the board, and the minder sends it again until it does.

A headless Claude that a seat's script started is not the seat (calls.headless): it is not checked, kept
going or reported.

Either way it nudges the minder (scripts/nudge.py), which looks again at once.
"""

from __future__ import annotations

import json
import os
import re
import signal
import sys
from pathlib import Path

import calls
import board
import holds
import minder
import nudge
import pg
import team_start
from team_after import check
from team_guard import git

# seconds the PR reads may take: a gh read waits up to 60, and every CLI gives this hook 30 in all
LIMIT = 20


class Late(Exception):
    """GitHub was too slow to answer inside the hook's time."""


def late(*_: object) -> None:
    raise Late


def pushing(worktree: str, seat: str, run: Path) -> bool:
    """Whether a `git push` that `seat` started (its TEAM_SEAT and TEAM_RUN) runs in `worktree` now,
    or its push gate still does (a process `seat` started whose command line names the worktree and
    the run)."""
    root = Path(worktree).resolve()
    procs = [line.split(None, 1) for line in holds.output(["ps", "ax", "-o", "pid=,command="]).splitlines()]
    gates = [p[0] for p in procs if len(p) == 2 and names(p[1], root) and names(p[1], run)]
    if any(holds.started_by(pid, seat, run) for pid in gates):
        return True
    pids = [p[0] for p in procs if len(p) == 2 and Path(p[1].split()[0]).name == "git" and git(p[1].split())[0][:1] == ["push"]]
    if not pids:
        return False
    pid = ""
    for line in holds.output(["lsof", "-w", "-a", "-d", "cwd", "-p", ",".join(pids), "-Fpn"]).splitlines():
        if line[:1] == "p":
            pid = line[1:]
        elif line[:1] == "n" and Path(line[1:]).is_relative_to(root) and holds.started_by(pid, seat, run):
            return True
    return False


def names(command: str, path: Path) -> bool:
    """Whether `command` names `path` whole, or a path inside it: not a longer name it only starts."""
    return re.search(re.escape(str(path)) + r"""(?![^/\s'"])""", command) is not None


def blocked(events: list[dict], tid: str) -> bool:
    """Whether ticket `tid` has a `board block` since it was last taken or reopened."""
    last = [e["op"] for e in events if str(e["id"]) == tid and e["op"] in ("take", "reopen", "block")]
    return bool(last) and last[-1] == "block"


def failed(seat: str, run: Path) -> int:
    """Tell the orchestrator that `seat`'s turn ended on an error; it does not go on by itself."""
    try:
        raw = json.load(sys.stdin)
    except ValueError:
        raw = {}
    raw = raw if isinstance(raw, dict) else {}
    if calls.headless(str(raw.get("transcript_path") or "")):
        return 0
    kind = str(raw.get("error") or raw.get("error_type") or "error")
    said = str(raw.get("error_details") or raw.get("error_message") or raw.get("last_assistant_message") or "")
    if seat == "orchestrator":
        return 0
    text = (
        f"{seat} stopped on an error: {kind}: {' '.join(said.split())[:200]}. It will not continue by itself;"
        " if it is an account or sign-in prompt, ask the user."
    )
    try:
        if minder.send(run, "orchestrator", text, "minder", landed=True):
            return 0
    except OSError:
        pass
    os.environ.setdefault("BOARD_LOCK_WAIT", "10")  # inside the hook's own time limit
    try:  # the minder sends it again until it lands
        board.change(run, lambda _: [board.event("minder", "stopped", board.NO_TICKET, for_seat=seat, text=text)])
    except (board.BoardError, pg.PgError, OSError):
        pass
    return 0


def unfinished(run: Path, seat: str) -> str | None:
    """What `seat` still has to do before it stops; None when it may."""
    events = board.read_events(run)[0]
    if seat in board.holds_now(run, events):
        return None
    todo = [
        f'mistake {m["n"]} has no answer ({m["what"]} {m["fix"]} Then `board answer {m["n"]} "<what you did>"`)'
        for m in board.mistakes(run, events)
        if m["for_seat"] == seat and m["told"] and not m["answer"]
    ]
    mine = [
        t
        for t in board.run_tickets(events, team_start.run_id(run)).values()  # not one another run picked up
        if (t["seat"] or t["owner"]) == seat and t["state"] in ("taken", "review")
    ]
    taken = any(t["state"] == "taken" for t in mine)  # once it holds a new ticket, an earlier PR is not its
    for t in mine:
        held = (t["state"] == "taken" or not taken) and not blocked(events, t["id"])
        mid_push = board.workdir(t) and pushing(t["worktree"], seat, run)  # its pre-push hook is on it
        if held and t["pr"] and board.unmerged(t) and not mid_push and (needs := board.pr_checked(run, t)):
            todo.append(f"PR {t['pr']} ({t['id']}) has {needs}")
        up = holds.left_running(t["worktree"], seat, run) if t["state"] == "review" and board.workdir(t) else []
        if up:
            todo.append(f"still running in {t['worktree']}: {', '.join(up)}")
    return "; ".join(todo) or None


def idle(run: Path) -> str | None:
    """The board's free-seats line and the ready tickets ("agent2, agent3 free, 2 tickets
    ready: T4, T9"), or its line for most seats free and nothing ready, as it is; None when there is
    neither or the orchestrator is held."""
    events = board.read_events(run)[0]
    if "orchestrator" in board.holds_now(run, events):
        return None
    view = board.board_view(run, events)
    line = next((text for kind, text, _ in board.alerts(view) if kind == "free"), None)
    if not line or line.startswith(board.IDLE):
        return line
    return f"{line}: {', '.join(t['id'] for t in view['cols']['ready'])}"


def main() -> int:
    run, seat = os.environ.get("TEAM_RUN"), os.environ.get("TEAM_SEAT")
    try:
        return turn_end(run, seat)
    finally:
        if run and seat:  # the minder looks again: a server stopped, a message the seat can take now
            nudge.nudge(Path(run), "minder", b"t")


def turn_end(run: str | None, seat: str | None) -> int:
    if "--failure" in sys.argv[1:]:
        return failed(seat, Path(run)) if run and seat else 0
    call = calls.read()
    if call is None or call.child or not run or not seat:
        return 0
    os.environ.setdefault("BOARD_LOCK_WAIT", "10")  # inside the hook's own time limit
    check(Path(run), seat, call)
    if call.again:
        return 0
    signal.signal(signal.SIGALRM, late)
    signal.setitimer(signal.ITIMER_REAL, LIMIT)
    try:
        todo = idle(Path(run)) if seat == "orchestrator" else unfinished(Path(run), seat)
    except (board.BoardError, pg.PgError, OSError, ValueError, Late):  # the board or GitHub cannot be read
        return 0
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    last = Path(run) / "locks" / f"stop-{seat}.last"
    if not todo:
        last.unlink(missing_ok=True)
        return 0
    said = todo.partition(":")[0] if seat == "orchestrator" else todo  # a changed ticket id alone is no news
    try:
        if last.read_text() == said:  # said once already: the seat chose to stop on it
            return 0
    except OSError:
        pass
    try:
        last.parent.mkdir(exist_ok=True)
        last.write_text(said)
    except OSError:
        pass
    if seat == "orchestrator" and todo.startswith(board.IDLE):
        return calls.keep_going(
            call,
            f"Not finished: {todo}. Reopen each blocked ticket whose wait is over, add the project's next ticket"
            " that waits on nothing, or stop if the run is ending.",
        )
    if seat == "orchestrator":
        return calls.keep_going(
            call,
            f"Not finished: {todo}. Give each free seat a ticket with `team assign`, split a piece a free seat's"
            " rung can take, or `board block` each ready ticket with why no free seat can take it. Then stop.",
        )
    return calls.keep_going(call, f"Not finished: {todo}. Do it now. If you are waiting for an answer, say whose, and stop.")


if __name__ == "__main__":
    sys.exit(main())
