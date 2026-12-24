#!/usr/bin/env python3
"""minder: the script that tells seats what the run's helpers found, so that no seat watches for it.

  minder.py --run RUN_DIR [--once]

It sleeps on a named pipe (<run>/locks/minder.wake, nudge.py) and looks when nudged: a mistake or a
hold written to the board, a seat ending its turn (Stop or StopFailure). Otherwise it looks when its
clock says, worked out from the record at each look: every minute while a mistake is still to be
told, a `running` hold is on, or a seat past QUIET read busy (its own turn-end nudge comes while its
pane still reads busy); the moment the next seat holding a ticket goes quiet; and ten minutes (NAG)
at most. Where the run folder cannot hold the pipe it says so in its log and looks every minute.

At each look it tells a seat each mistake the second AI (checker.py) called out and could not tell it,
ends a `running` hold whose server is down, and tells the orchestrator about one still up ten minutes
after its hold, once, and again only when what runs there changes (a `nagged` row on the board says what
it was told). It tells the orchestrator about a seat that holds a ticket, sits idle and has written
nothing for half an hour, at the moment it crosses that and at each ten-minute look. Every ten
minutes it sends again a seat's failed-turn notice that did not land.
No model runs. The run's PRs are hooks/pr_queue.py's, which uses the GitHub helpers here (`reviewed`,
`words`, `trunk`). One minder per run; each launcher starts it, and it ends when the run's workspace is
another run's.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import board
import holds
import nudge
import pg
import store
import team

EVERY = 60  # seconds between looks while something waits on a retry, and with no wake pipe
NAG = 600  # seconds a server runs on under its hold before the orchestrator is told; the longest sleep
QUIET = 1800  # seconds a seat holding a ticket may write nothing: one sat at an account dialog for 9h45m (2026-12-12)
ROUND = 1200  # seconds to wait for the bots still reviewing: one hung for 76 minutes (2026-12-07)
RED = ("FAILURE", "ERROR")

WROTE = "... on Comment { body authorAssociation author { __typename login } }"
WORDS = (
    "query($id: ID!, $after: String) { node(id: $id) { ... on PullRequestReviewThread { path line"
    f" comments(first: 100, after: $after) {{ nodes {{ url {WROTE} }} pageInfo {{ hasNextPage endCursor }} }} }}"
    f" ... on IssueComment {{ url }} ... on PullRequestReview {{ url }} {WROTE} }} }}"
)


def insider(c: dict[str, Any]) -> bool:
    """Whether a person of the repo wrote comment `c`."""
    return (c.get("author") or {}).get("__typename") == "User" and c.get("authorAssociation") in (
        "OWNER", "MEMBER", "COLLABORATOR",
    )  # fmt: skip


def pushes(login: str, cwd: str | None) -> bool:
    """Whether `login` may push to the repo gh is asked in (admin, maintain or write): a member or
    collaborator can be read-only. False when GitHub does not say."""
    argv = ["gh", "api", f"repos/{{owner}}/{{repo}}/collaborators/{login}/permission"]
    try:
        r = subprocess.run(argv, capture_output=True, text=True, check=False, cwd=cwd, timeout=60)
        got = json.loads(r.stdout) if r.returncode == 0 else {}
    except (OSError, subprocess.SubprocessError, ValueError):
        return False
    if not isinstance(got, dict):
        return False
    return got.get("permission") in ("admin", "write") or got.get("role_name") in ("admin", "maintain", "write")


def since(when: str) -> float:
    """How many seconds ago `when` was."""
    return (datetime.now(UTC) - datetime.fromisoformat(when)).total_seconds()


def reviewed(number: int, cwd: str) -> bool:
    """Whether every review bot has finished at PR `number`'s head."""
    _, p, _ = board.whole_pr(number, cwd, None)
    return not board.unreviewed(p, lambda oid: board.commit_suites(oid, cwd, None))[0]


def words(key: str, cwd: str) -> str:
    """What the reviewers wrote in thread or comment `key`. A bot has to be installed on the repo."""
    n = (board.gh_graphql({"id": key}, cwd, None, WORDS).get("data") or {}).get("node") or {}
    said = n["comments"]["nodes"] if "comments" in n else [n]
    page = n.get("comments") or {}
    while (page.get("pageInfo") or {}).get("hasNextPage"):  # every comment of the thread, the finding first
        more = {"id": key, "after": page["pageInfo"]["endCursor"]}
        page = ((board.gh_graphql(more, cwd, None, WORDS).get("data") or {}).get("node") or {}).get("comments") or {}
        said += page.get("nodes") or []
    out = [f"{n['path']}:{n.get('line') or '?'}"] if n.get("path") else []
    may: dict[str, bool] = {}  # login -> whether it pushes, asked once here
    for c in said:
        who = c.get("author") or {}
        login = str(who.get("login"))
        if insider(c) and login not in may:
            may[login] = pushes(login, cwd)
        known = who.get("__typename") == "Bot" or (insider(c) and may[login])
        body = str(c.get("body")) if known else "(not someone who can push to this repo: leave it, and tell the orchestrator)"
        out += [f"{who.get('login')}: {body}", str(c.get("url"))]
    return "\n".join(out)


def send(run: Path, seat: str, text: str, by: str = "minder", landed: bool = False) -> bool:
    """Message a seat; whether it went. One that was not seen to land went, unless `landed` asks
    for one seen to land (a message to an idle orchestrator can stay queued)."""
    script = Path(__file__).resolve().parent / "team.py"
    argv = [sys.executable, str(script), "--run", str(run), "send", seat, "-", "--from", by]
    r = subprocess.run(argv, input=text, capture_output=True, text=True, check=False)
    if r.returncode:
        complain(f"{seat}: {(r.stderr or r.stdout).strip()}")
    return r.returncode == 0 or (r.returncode == team.UNSEEN and not landed)


def record(run: Path, op: str, text: str, **fields: Any) -> None:
    e = board.event("minder", op, board.NO_TICKET, text=text, **fields)
    board.change(run, lambda _: [e])


def owed(m: dict[str, Any]) -> list[str]:
    """Who has still to hear of mistake `m`: its seat until told, and the orchestrator at a repeat."""
    seat = str(m["for_seat"])
    lead = m["times"] > 1 and not m["lead"] and seat != "orchestrator"
    return ([] if m["told"] else [seat]) + (["orchestrator"] if lead else [])


def nth(n: int) -> str:
    """1st, 2nd, 3rd, 4th, 11th."""
    return f"{n}{'th' if n % 100 in (11, 12, 13) else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def untold(run: Path, events: list[dict[str, Any]]) -> bool:
    """Whether `tell` has a mistake still to tell a seat of the roster."""
    seats = board.roster(run)
    return any(str(m["for_seat"]) in seats and owed(m) for m in board.mistakes(run, events))


def tell(run: Path) -> None:
    """Tell each seat the mistakes the second AI called out that it has not heard of. The checks and
    the watcher both do, one at a time."""
    (run / "locks").mkdir(exist_ok=True)
    with (run / "locks" / "tell.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        events, seats = board.read_events(run)[0], board.roster(run)
        called = board.mistakes(run, events)
        for m in called:
            seat = str(m["for_seat"])
            if seat not in seats:
                continue
            again = f" You have now done this {m['times']} times." if m["times"] > 1 else ""
            text = (
                f"WARNING, mistake {m['n']} ({m['kind']}): {m['what']} The line: {m['quote']!r}. {m.get('proof', '')}{again}"
                f" Do this now: {m['fix']} It is in red on the board until you answer:"
                f' `board answer {m["n"]} "<what you did, or why this is wrong; 300 characters at most>"`.'
            )
            lead = (
                f"{seat}, mistake {m['n']} ({m['kind']}, the {nth(m['times'])} of this kind this run): {m['what']}"
                f' Look at it: `board wrong {m["n"]} "<why>"` strikes a wrong call, `board hold {seat} "<why>"` stops'
                f" the seat. Hold it, with `--mistake {m['n']}`, only when what it does next rests on this."
            )
            for to in owed(m):
                said = text if to == seat else lead
                if send(run, to, " ".join(said.split()), "checker"):
                    record(run, "told", f"told mistake {m['n']}", n=m["n"], for_seat=to)


def complain(text: str) -> None:
    print(f"{datetime.now(UTC):%H:%M:%S} minder: {text}", file=sys.stderr, flush=True)


def trunk(run: Path, repo: str, ref: dict[str, Any], events: list[dict[str, Any]]) -> None:
    """Report when a repo's default branch breaks, and record that and when it passes again. Checks
    still running say nothing."""
    state = board.rollup(ref.get("target"))
    if state not in (*RED, "SUCCESS"):
        return
    was = [e for e in events if e["op"] == "trunk" and e.get("repo") == repo]
    red = state in RED
    if red == bool(was and was[-1].get("red")):
        return
    text = f"{ref['name']} {'is failing its checks' if red else 'passes its checks again'} at {ref['target']['oid'][:8]}"
    if not red or send(run, "orchestrator", f"{text}. Find which merge broke it, and give the fix to a seat."):
        record(run, "trunk", text, repo=repo, red=red)


def running(run: Path, events: list[dict[str, Any]]) -> bool:
    """Whether a seat of this run is under a `running` hold, whose server can end with no event."""
    return any("running" in rules for rules in board.holds_now(run, events).values())


def nag(run: Path) -> None:
    """End each `running` hold whose server is down. Of a server still up NAG after its hold began,
    tell the orchestrator once, and again only when what runs there changes: a `nagged` row,
    keyed by the hold, records what it was told."""
    events = board.read_events(run)[0]
    tickets, mine = board.fold(events), store.store_for(run).run_id
    for seat, rules in board.holds_now(run, events).items():
        hold = rules.get("running") or {}
        t = tickets.get(str(hold.get("about")))
        if t is None:
            continue
        up = sorted(holds.left_running(t["worktree"], seat, run)) if board.workdir(t) else []
        if not up:
            board.rule(run, seat, "running", None)
            continue
        if since(str(hold["ts"])) < NAG:
            continue
        text = f"{seat} still has this running in {t['worktree']}: {', '.join(up)}. Have it stopped."
        e = board.event("minder", "nagged", board.NO_TICKET, text=text, for_seat=seat, since=hold["ts"])
        said = [x.get("text") for x in events if x["op"] == "nagged" and board.ours(x, mine)
                and x.get("for_seat") == seat and x.get("since") == hold["ts"]]  # fmt: skip
        if said[-1:] != [e["text"]] and send(run, "orchestrator", text):
            board.change(run, lambda _: [e])


def screen(run: Path, seat: str) -> tuple[str, str]:
    """The seat's pane state (busy, idle or missing) and its screen's last non-blank line."""
    roster = team.run_roster(run)
    agent = roster.find(seat)
    term = team.terminal(roster)
    state = team.pane_state(term, agent)
    text = term.capture(agent.target, 60) if state != "missing" else None
    return state, (team.nonblank(text or "") or [""])[-1].strip()


def holders(run: Path, events: list[dict[str, Any]]) -> dict[str, tuple[str, int]]:
    """seat -> (the taken ticket of this run it holds, the index in `events` of its last act: what it
    wrote in this run, or the reassign that gave it a ticket). A seat with no act is left out."""
    mine = store.store_for(run).run_id  # a Postgres board holds every run's events
    tickets = board.run_tickets(events, mine)
    held = {str(t["seat"]): tid for tid, t in tickets.items() if t["state"] == "taken" and t["seat"]}
    last: dict[str, int] = {}
    for i, e in enumerate(events):
        if board.ours(e, mine):
            for seat in {e.get("by"), str(e.get("to")) if e["op"] == "reassign" else None} & held.keys():
                last[seat] = i
    return {seat: (held[seat], i) for seat, i in last.items()}


def crossed(run: Path, events: list[dict[str, Any]], before: datetime, at: datetime) -> set[str]:
    """The seats holding a ticket whose QUIET seconds ran out after `before`, up to `at`."""
    out = set()
    for seat, (_, i) in holders(run, events).items():
        if before < datetime.fromisoformat(str(events[i]["ts"])) + timedelta(seconds=QUIET) <= at:
            out.add(seat)
    return out


def quiet(run: Path, only: set[str] | None = None) -> set[str]:
    """Tell the orchestrator about each seat that holds a taken ticket of this run, is idle or gone,
    and has written nothing on the board for QUIET seconds since it wrote or was given the ticket: a
    dialog may be waiting for the user. Once per quiet spell, and only once the message lands. `only`
    names the seats to look at, else every one. The seats past QUIET whose pane read busy, to look
    at again."""
    events = board.read_events(run)[0]
    busy = set()
    for seat, (tid, last) in holders(run, events).items():
        if only is not None and seat not in only:
            continue
        if since(str(events[last]["ts"])) < QUIET:
            continue
        if any(e["op"] == "quiet" and e.get("for_seat") == seat and e.get("last") == last for e in events):
            continue
        try:
            state, tail = screen(run, seat)
        except team.TeamError:
            state, tail = "missing", ""
        if state not in ("idle", "missing"):
            busy.add(seat)
            continue
        mins = int(since(str(events[last]["ts"])) // 60)
        text = (
            f"{seat} holds {tid} and has written nothing for {mins} min; its screen ends: {tail or '(nothing)'}."
            " Peek it; an account, sign-in or session-copy dialog needs the user's yes."
        )
        if send(run, "orchestrator", text, landed=True):
            record(run, "quiet", f"told the orchestrator {seat} is quiet", for_seat=seat, last=last)
    return busy


def next_wait(run: Path, nag_in: float, recheck: set[str], now: datetime | None = None) -> float:
    """Seconds the minder may sleep with no nudge, worked out from the record: until its next ten-minute
    look (`nag_in`), EVERY while a retry waits (an untold mistake, a `running` hold, `recheck`: seats
    past QUIET whose pane read busy), and until the next seat holding a ticket goes quiet."""
    at = now or datetime.now(UTC)
    events = board.read_events(run)[0]
    waits = [max(1.0, nag_in)]
    if recheck or untold(run, events) or running(run, events):
        waits.append(float(EVERY))
    for _, i in holders(run, events).values():
        age = (at - datetime.fromisoformat(str(events[i]["ts"]))).total_seconds()
        if age < QUIET:
            waits.append(max(1.0, QUIET - age))
    return min(waits)


def stopped(run: Path) -> None:
    """Send again each notice of a seat's failed turn (team_stop.py --failure) that did not land."""
    events = board.read_events(run)[0]
    mine = store.store_for(run).run_id
    for i, e in enumerate(events):
        if e["op"] != "stopped" or not board.ours(e, mine):
            continue
        if any(x["op"] == "stop-told" and x.get("last") == i for x in events):
            continue
        if send(run, "orchestrator", str(e.get("text")), landed=True):
            seat = e.get("for_seat")
            record(run, "stop-told", f"told the orchestrator {seat}'s turn failed", for_seat=seat, last=i)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="minder.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--run", required=True)
    p.add_argument("--once", action="store_true", help="read once and stop")
    args = p.parse_args(argv)
    run = Path(args.run).expanduser().resolve()
    if not run.is_dir():
        print(f"minder: run folder {run} is missing", file=sys.stderr)
        return 2
    os.environ.pop("GH_REPO", None)  # gh would read that repo's PRs, whichever folder it is asked in
    (run / "locks").mkdir(exist_ok=True)
    with (run / "locks" / "minder.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print(f"{run.name}: already minded")
            return 0
        try:
            rfd, wfd = nudge.open_fifo(run, "minder")
        except OSError as e:  # no pipe can be made here: it looks every minute, as before there was one
            complain(f"no wake pipe, looking every {EVERY}s: {e}")
            rfd = wfd = None
        try:
            nagged, looked, recheck = time.monotonic(), datetime.now(UTC), set()
            while run.is_dir():
                if rfd is not None:
                    nudge.drain(rfd)  # what came before this look is in it; one during it wakes the wait below
                timeout = float(EVERY)
                try:
                    if board.live_reading(run)[1]:
                        break
                    at, due = datetime.now(UTC), time.monotonic() - nagged >= NAG
                    tell(run)
                    nag(run)
                    look = None if due else recheck | crossed(run, board.read_events(run)[0], looked, at)
                    if look is None or look:
                        recheck = quiet(run, look)
                    looked = at
                    if due:
                        stopped(run)
                        nagged = time.monotonic()
                    timeout = next_wait(run, NAG - (time.monotonic() - nagged), recheck)
                except (board.BoardError, pg.PgError, OSError) as e:  # asked again within a minute
                    complain(str(e))
                if args.once:
                    break
                if rfd is None:
                    time.sleep(min(timeout, float(EVERY)))
                else:
                    nudge.wait(rfd, timeout)
        finally:
            if rfd is not None:
                nudge.close_fifo(rfd, wfd)
    return 0


if __name__ == "__main__":
    sys.exit(main())
