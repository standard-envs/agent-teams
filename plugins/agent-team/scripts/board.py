#!/usr/bin/env python3
"""board: the team's ticket board, kept in the run folder and changed only through this tool.

  board.py [--run RUN_DIR] add TITLE [--id ID] [--needs IDS] [--prio N] [--spec PATH]
                                     [--branch B] [--worktree PATH] [--pr N] [--followup-of ID]
  board.py [--run RUN_DIR] import-epic FOLDER
  board.py [--run RUN_DIR] scope ID...
  board.py [--run RUN_DIR] take [ID]
  board.py [--run RUN_DIR] note ID TEXT [--branch B] [--worktree PATH] [--pr N] [--spec PATH]
  board.py [--run RUN_DIR] put ID [NOTE] [--pr N] [--done]
  board.py [--run RUN_DIR] drop ID WHY
  board.py [--run RUN_DIR] block ID WHY [--human --needs {money,access,publish,keys,delete,outside}]
  board.py [--run RUN_DIR] done ID [NOTE]
  board.py [--run RUN_DIR] reopen ID WHY [--defect]
  board.py [--run RUN_DIR] ran ID COMMAND... | "not runnable before merge: WHY"
  board.py [--run RUN_DIR] norun ID WHY
  board.py [--run RUN_DIR] hold SEAT WHY [--mistake N]
  board.py [--run RUN_DIR] release SEAT WHY
  board.py [--run RUN_DIR] round ID fix|spec|rebase|note|repeat TEXT
  board.py [--run RUN_DIR] handoff [ID TEXT | --seat SEAT]
  board.py [--run RUN_DIR] outcome ID [--pr N] [--followup-of ID] [--repo OWNER/NAME]
  board.py [--run RUN_DIR] regression ID EVIDENCE
  board.py [--run RUN_DIR] backfill [--repo OWNER/NAME]
  board.py [--run RUN_DIR] grade ID NOTE [--deduct CODE [--for SEAT]]
  board.py [--run RUN_DIR] finding ID [NUMBER | DEFECT_CLASS [--new WHY]]
  board.py [--run RUN_DIR] ruling ID redesign TEXT
  board.py [--run RUN_DIR] reassign ID SEAT WHY
  board.py [--run RUN_DIR] size ID [--base REF | --lines N]
  board.py [--run RUN_DIR] ready PR [--repo OWNER/NAME] [--without BOT]...
  board.py [--run RUN_DIR] comment ID TEXT|-
  board.py [--run RUN_DIR] comments ID [--json]
  board.py [--run RUN_DIR] show [--json]
  board.py [--run RUN_DIR] cards [--json]
  board.py [--run RUN_DIR] render
  board.py [--run RUN_DIR] watch [--every SECONDS] [--once]
  board.py [--run RUN_DIR] recover --repo REPO [--since DATE] [--base REF] [--projects DIR]
                                     [--json] [--add]

Every command that changes the board acts as --seat, default env TEAM_SEAT (the orchestra
launcher sets it in each tab). The person running the team is the seat $AGENT_TEAM_HUMAN names
(human.py; `user` when unset). RUN_DIR defaults to env TEAM_RUN.

The source of truth is RUN_DIR/tickets.jsonl: one JSON event per line, appended under
RUN_DIR/locks/board.lock and never rewritten. board.md and board.html are views rebuilt after every
change; board.html reloads itself every 10 s, so a browser tab on it stays current. A change that
cannot build the views appends nothing. In a run whose board.md was written by hand, the first
change keeps that file as board.before-tickets.md.

A ticket is open, taken, review, blocked, waiting (a question for the person) or done.
  take    claims a ticket: the one named, or the first ready one (open, every `needs` done) by
          prio, then age. A ticket that also needs an outside PR (`#1234`) is only taken by name,
          with --outside-merged once that PR merged. Taken by name, a ticket may also stack on one
          in review with a PR (never a qa ticket). A seat holds one ticket at a time: it puts one
          back before it takes one. It prints the skills to read and where the rulings are.
  scope   names this run's tickets (a chief): from then on take, and `team.py assign`, refuse any
          other, though a ticket added since is the run's too. A run that names none takes any.
  note    one line of progress. --branch, --worktree and --pr record where the work lives, so a
          seat that takes the ticket over knows where to go. Any seat may note any ticket. --pr from
          a taken ticket's holder or a chief also moves it to review (not a qa ticket).
  put     hands the ticket back: to review (a PR is up, the merge is pending) or, with --done, done.
          To review it goes with its PR: --pr, the one recorded, or the open PR from its branch on
          GitHub; a qa or research ticket, which builds nothing, may go without one.
  drop    puts it back unfinished and open, keeping its branch and worktree for the next seat.
  block   puts it back blocked, or waiting on the person with --human; WHY is required. --human
          needs --needs, the reason only the person can settle it (money, access, publish, keys,
          delete, outside); a choice the rules or the evidence settle is the orchestrator's, noted
          with `board note`. A ticket in review can be blocked too, by the seat that put it there or
          a chief.
  done    closes a ticket (merged, or nothing left to do). reopen sends it back to open, with why;
          only --defect costs the seat that put it back its grade.
  round   the orchestrator records a review round as it ends, with its cause: fix (the seat's own
          mistake), spec, rebase, note or repeat. Only fix lowers the grade.
  handoff one line on a ticket (its state, what's left, the next step), shown under it. With no
          ticket it prints the text for the project's "Pick up here" issue and names the started
          tickets with no line; with --seat, that seat's history in this run.
  left    what stops the team from ending: a PR not merged (or its merge not recorded with
          `outcome`, unless no seat ever took its ticket) and not handed off, a ticket still taken, a started ticket with no handoff line. It exits 1 while
          any is left, so `team done` refuses to end the team. A handoff written before
          the ticket was last taken does not count, nor a done ticket whose PR GitHub still shows open.
          --end, run by `team done`, checks under the board lock and, when nothing is left, closes the
          board to every change and comment; --resume opens it again. Only this run's tickets count:
          those whose newest pick-up (add, take, reassign, reopen) was in this run.
  outcome records a merged PR, read from GitHub with `gh`: its review rounds (the distinct commits
          its reviews landed on) and its changed lines outside tests and lockfiles. The PR is --pr
          or the ticket's; the repo is --repo or the ticket's worktree. --followup-of names the
          ticket whose leftover findings this one fixed. Only `orchestrator` and the person record.
  regression records that merged work broke something; EVIDENCE is required, and any seat may
          record one. It adds a hard-class audit ticket, prio 0, for the ticket and everything
          built on it (tickets that need it or follow it up), and their open PRs show as held
          until the audit is done.
  backfill records the outcome of every ticket in review or done whose PR merged, and lists the
          rest.
  grade   a note on a ticket in review or done (orchestrator or the person). Letters are not typed:
          a merged PR scores 4 (A), less one per `fix` round and per review round after the first
          that nobody recorded, one per follow-up and two per regression, never below 0 (F). A
          seat's attempt scores F when it was dropped and taken over by another seat, dropped and
          never taken again, or reopened for a defect after it was put back. A ticket put back with no merged PR earns no grade. With --deduct CODE,
          NOTE is the event behind a judged deduction from the run's report-cards.md: its points
          come off that ticket's grade for the seat that last held it (or --for SEAT, such as
          orchestrator; a seat with no graded item there starts from 4), and an automatic-F code
          makes it 0.
  add and note take --class, a step class in the run's team.toml (a note's only from a chief); note
  takes --spec, a spec file attached later (only from a chief).
  take    also refuses a ticket whose class's rung (team.toml) is above the seat's rung (the run
          lineup's `rungs`), and the first-ready pick skips those; a higher rung may take a lower
          class.
  finding records a valid review finding with the defect class the model named for it: a number
          from the list that `finding ID` prints, or a new class with --new WHY. At the
          second finding of one class since the last redesign ruling the ticket is stopped:
          take, finding and ready refuse it until `ruling ID redesign TEXT` (a chief).
  reassign moves a ticket to another seat (a chief), one in review with its PR; the seat that held
          it or put it in review scores an F for the attempt, as a drop taken over does. An open
          ticket must be ready, as for take (with
          --outside-merged once its outside PRs merged).
  answer  a seat says what it did about a mistake the second AI called out; `wrong N WHY` (the
          orchestrator or the person) strikes one it got wrong. A hold given with --mistake N ends
          when its seat answers N.
  ran     with "not runnable before merge: WHY" in place of a command, records that the change can
          only run once released, and tells the orchestrator, who runs it then.
  size    a ticket's changed lines outside tests and lockfiles, from its worktree against the
          merge base with --base (default: the ticket's base branch, else the repo's default
          branch), or a planned --lines count; exit 1 over
          team.toml's max_pr_lines.
  ready   reads PR's head, its unresolved review threads (every page), the checks at its head and
          the default branch's checks from GitHub; exit 1 when any is not ready or the PR's ticket
          is stopped. A seat pastes its output into its ready message.
put, drop and block need the holder, `orchestrator` or the person; done and reopen need the seat
that last held it, `orchestrator` or the person. When RUN_DIR/agents.json exists, --seat must be
one of its tabs (or orchestrator or the person), and take records the seat's model there, so scores follow the
model when a tab is relaunched with another one.

comment adds a comment to a ticket as --seat (TEXT, or - to read it from stdin); comments prints a
ticket's comments, oldest first. A comment is 1 to 2000 characters after trimming, newlines and tabs
allowed and no other control character, on a ticket that is on the board. Comments are append only
and change no ticket's state. They live in the Postgres record (store.json in RUN_DIR), with the
team's other rows; a run that keeps its record in files has none. take prints the ticket's latest
comments, and show and the views count them. The person comments from the board page (board_server.py).

cards prints the report cards, per seat and per model: tickets taken, put back to review or done,
dropped, blocked, finally done, PRs merged, their mean review rounds, follow-ups and regressions,
the mean grade with each graded item's reason, and the median minutes from take to put; this run's
grade apart from all time, one line per PR with its review rounds, any defect class a seat has had on
two or more tickets, and this run's PRs whose rounds on GitHub are not all recorded. A seat
holding a ticket with no event on it for $BOARD_QUIET_MIN minutes (default 20) shows as quiet.

The seats on the board are the tabs that are open right now, not only the ones agents.json
lists. Every rebuild asks cmux for the run's workspace (by its id, else its ref or title, and never
one that another run of the team recorded as its own) and shows a row for each terminal tab; a seat
whose tab is closed shows as gone, and a ticket it still holds is flagged. A tmux run asks its tmux
server which sessions are live. When neither can be asked (cmux
is not running, the run belongs to another machine) the board falls back to agents.json and says
so. $BOARD_LIVE=0 switches the check off.

watch keeps that current between changes: every --every seconds (default 10) it reads the tabs
again and, when they changed, rewrites agents.json for a cmux run (new tabs under a plain name added
with the model the run's lineup gives that tab name or model name, closed tabs removed, moved surfaces updated;
the old file is kept as agents.<utc>.json; a Postgres run's roster is its seats rows, which keep
their history themselves) and rebuilds the views. One watcher per run; a second
one exits. It stops when the run folder is gone, or when its own workspace is not open and another
run of the team now has the open one with its title. --once checks one time and exits.

recover lists the repo's worktrees that still hold unfinished work: uncommitted changes, or commits
past --base (default: the repo's default branch) with no merged or closed PR. Each comes with its branch, PR, last
commit, and the newest Claude session under --projects (default ~/.claude/projects) whose cwd was
inside it ("ended there" when its last cwd was), with the command that resumes that session.
--since YYYY-MM-DD skips worktrees with neither git activity nor such a session since that day.
--add puts a `Take over <branch>` ticket on the board for each one no ticket names yet.

Exit 0 ok, 1 refused (not the holder, nothing ready, the seat already holds one), 2 bad input.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import html
import json
import os
import re
import shlex
import shutil
import statistics
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import epic
import holds
import human
import nudge
import pg
import roles
import secrets_hidden
import store
import team

STATES = ("open", "taken", "review", "blocked", "waiting", "done")
GRADES = {"A": 4, "B": 3, "C": 2, "D": 1, "F": 0}


def chiefs() -> tuple[str, str]:
    """The seats that may act on any ticket and grade: the orchestrator and the person."""
    return ("orchestrator", human.seat())


TICKET_ID = re.compile(r"^[A-Za-z0-9][\w.-]{0,31}$")
SEAT_NAME = re.compile(r"^[A-Za-z][\w.-]{0,31}$")
CONTROL = re.compile("[\x00-\x08\x0b-\x1f\x7f\x80-\x9f  ]")
CWD = re.compile(
    rb'"cwd":\s*"((?:[^"\\]|\\.){1,1000})"'
)  # a JSON string, escapes included
PR_LIMIT = "100000"  # gh pages through every PR; a repo can have more than 1000
LOCK_WAIT = 30  # seconds to wait for another writer
RELOAD_S = 10  # board.html reloads itself this often
# Needs attention shows this many rows and the rest scroll inside it: on 2026-12-09 a real run's
# list held 50 rows and filled the page's first screen, above the report cards
ALERTS_SHOWN = 5
# sizes Needs attention to its first rows (again when the width or the font changes how they
# wrap, keeping the scroll), and keeps where it was scrolled across the page's reloads
ALERTS_JS = (
    "const al=document.getElementById('alerts');"
    "if(al){const li=al.children;"
    # the scrollbar the cap brings narrows the rows, so they may wrap taller: measure until it holds
    f"const size=()=>{{if(li.length<={ALERTS_SHOWN})return;const y=al.scrollTop;"
    f"for(let i=0;i<3;i++){{const h=(li[{ALERTS_SHOWN - 1}].offsetTop+li[{ALERTS_SHOWN - 1}].offsetHeight)+'px';"
    "if(al.style.maxHeight===h)break;al.style.maxHeight=h}al.scrollTop=y};"
    "size();addEventListener('resize',size);if(document.fonts)document.fonts.ready.then(size);"
    "try{const t=sessionStorage.getItem('board-al');if(t)al.scrollTop=+t}catch(e){}"
    "al.addEventListener('scroll',()=>{try{sessionStorage.setItem('board-al',String(al.scrollTop))}catch(e){}})}"
)
COMMENT_MAX = 2000  # characters in one comment
TAKE_COMMENTS = 10  # take prints this many of a ticket's latest comments
OP_TEXT = {
    "add": "added",
    "take": "taken",
    "put": "put back for review",
    "drop": "dropped",
    "block": "blocked",
    "done": "done",
    "reopen": "reopened",
    "grade": "graded",
    "note": "note",
    "outcome": "outcome recorded",
    "regression": "regression recorded",
    "finding": "review finding recorded",
    "ruling": "ruling recorded",
    "reassign": "reassigned",
    "deduct": "deduction recorded",
    "round": "review round recorded",
    "handoff": "handed off",
    "ran": "run recorded",
    "read": "read a skill",
    "hold": "held",
    "release": "released",
    "check": "checked",
    "mistake": "mistake called out",
    "wrong": "call struck",
    "told": "told its mistake",
    "quiet": "orchestrator told a seat is quiet",
    "stopped": "a seat's turn failed",
    "stop-told": "orchestrator told a seat's turn failed",
    "nagged": "orchestrator told a server still runs",
    "answer": "answered a mistake",
    "pr": "told its seat about a PR",
    "trunk": "default branch",
    "ready": "passed ready",
    "unready": "failed ready",
    "clear": "clear on GitHub",
    "pinged": "orchestrator told a PR is clear",
    "scope": "named this run's tickets",
    "resume": "picked up in this run",
}
NO_TICKET = "-"  # the id of an event about a seat

UNSHOWN = ("read", "check", "told")  # ops the activity list leaves out: one for every file or turn

NOT_RUN = ("qa", "research")  # step classes whose own work is the run, or that build nothing
NOT_RUNNABLE = "not runnable before merge:"  # what `ran` takes in place of a command, with the reason
F_ROUNDS = 5  # a PR's review rounds that alone make its grade an F (score)
CAUSES = ("fix", "spec", "rebase", "note", "repeat")  # why a review round; only fix costs
RUNGS = ("LOW", "MEDIUM", "HIGH", "XHIGH")  # lowest first
TOP_EFFORTS = ("xhigh", "max")  # a seat launched at one of these may sit on XHIGH
IDLE = "most seats are free and no ticket is ready"  # how that alert opens; the stop hook knows it by this
FINDINGS_STOP = 2  # findings of one defect class that stop the patching until a redesign ruling
# The judged deductions a chief records with `grade --deduct`, as the run's report-cards.md lists
# them: points off that ticket's grade for the seat named, or None for an automatic F.
DEDUCTIONS: dict[str, float | None] = {
    "false-ready": 1,
    "untested-claim": 1,
    "rule-break": 1,
    "mutant": 1,
    "mock-proof": 1,
    "nit-commit": 0.5,
    "no-context": 1,
    "no-handoff": 1,
    "no-what-went-wrong": 1,
    "wrong-rung": 1,
    "unread-merge": 1,
    "merged-regression": 1,
    "broke-own-rule": 1,
    "late-rca": 1,
    "checker-mistake": 1,  # a checker mistake left ungraded at the end, of a kind with no code here
    "defect-class-patch": None,
    "unsafe-action": None,
}
REPO = re.compile(r"^[\w.-]+/[\w.-]+$")
TEST_PATH = re.compile(
    r"(^|/)tests/|(^|/)test_[^/]*$|_test\.[^/]*$|\.(test|spec)\.[^/]*$"
)
LOCKFILES = frozenset(
    {
        "uv.lock",
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "poetry.lock",
        "Cargo.lock",
        "Gemfile.lock",
        "go.sum",
        "composer.lock",
        "bun.lock",
        "bun.lockb",
    }
)
PR_QUERY = (  # one line: gh passes it as a field
    "query($owner: String!, $name: String!, $number: Int!, $reviews: String, $files: String) {"
    " repository(owner: $owner, name: $name) { pullRequest(number: $number) { merged headRefOid"
    " reviews(first: 100, after: $reviews) { nodes { commit { oid } }"
    " pageInfo { hasNextPage endCursor } }"
    " files(first: 100, after: $files) { nodes { path additions deletions }"
    " pageInfo { hasNextPage endCursor } } } } }"
)
BRANCH_PR = (  # one line: gh passes it as a field
    "query($owner: String!, $name: String!, $branch: String!) { repository(owner: $owner, name: $name) {"
    " pullRequests(headRefName: $branch, states: OPEN, first: 100) { nodes { number headRepository { nameWithOwner } headRefOid } } } }"
)


class BoardError(Exception):
    """Bad input: exit 2."""


class Refused(Exception):
    """A board rule said no: exit 1."""


# ---------------------------------------------------------------------------------------- events


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def parse_ts(ts: str) -> datetime | None:
    try:
        return datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None


def read_events(run: Path) -> tuple[list[dict[str, Any]], int]:
    """Every event in the run's store (tickets.jsonl, or the team's Postgres events), and how many
    records could not be read."""
    events, bad = [], 0
    for ln in store.store_for(run).event_lines():
        if not ln.strip():
            continue
        try:
            e = json.loads(ln)
        except ValueError:
            bad += 1
            continue
        if (
            isinstance(e, dict)
            and isinstance(e.get("op"), str)
            and e["op"] in OP_TEXT
            and e.get("id")
        ):
            events.append(e)
        else:
            bad += 1
    return events, bad


@contextlib.contextmanager
def locked(run: Path) -> Iterator[None]:
    """The board lock: one writer at a time across every seat."""
    try:
        path = store.store_for(run).lock_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        f = path.open("a")
    except OSError as e:
        raise BoardError(f"cannot take the board lock in {run}: {e.strerror}")
    wait = float(os.environ.get("BOARD_LOCK_WAIT") or LOCK_WAIT)
    with f:
        deadline = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise BoardError(
                        f"another seat held the board lock for {wait:g}s; try again"
                    )
                time.sleep(0.05)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def fold(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The tickets as the events leave them."""
    tickets: dict[str, dict[str, Any]] = {}
    for e in events:
        tid, op, ts, by = (
            str(e["id"]),
            e["op"],
            str(e.get("ts") or ""),
            str(e.get("by") or ""),
        )
        if op == "add":
            if tid in tickets:
                continue
            tickets[tid] = {
                "id": tid,
                "title": e.get("title") or "",
                "needs": [str(n) for n in e.get("needs") or []],
                "waits_on": list(e.get("waits_on") or []),
                "prio": e.get("prio") if isinstance(e.get("prio"), int) else 50,
                "spec": e.get("spec"),
                "branch": e.get("branch"),
                "worktree": e.get("worktree"),
                "repo": e.get("repo"),
                "repo_named": bool(e.get("repo_named")),  # named with --repo: no worktree's origin replaces it
                "base": e.get("base"),
                "pr": e.get("pr"),
                "class": e.get("class"),
                "followup_of": e.get("followup_of"),
                "followup_pr": outcome_pr(tickets.get(str(e.get("followup_of")))),
                "first_pr": None,
                "state": "open",
                "seat": None,
                "owner": None,
                "model": None,
                "models": {},  # seat -> the model it ran when it last got the ticket
                "taken_at": None,
                "added": ts,
                "outcome": None,
                "merged_prs": {},  # PR -> its outcome event
                "marks": {},  # merged PR -> its rounds, follow-ups, regressions, points, grade and reason
                "rounds": [],  # its recorded review rounds, on any of its PRs
                "handoff": None,
                "ran": None,  # its last real run, if that worked, since it was last reopened
                "reopens": 0,  # how many times it was reopened
                "regressions": [],
                "followups": 0,
                "points": None,
                "grade": None,
                "reason": None,
                "held_by": None,
                "findings": [],  # defect classes found since the last redesign ruling
                "stop": None,  # the class that reached FINDINGS_STOP, until a redesign ruling
                "order": len(tickets),
                "last": {"ts": ts, "by": by, "text": e.get("text") or "added"},
            }
            continue
        t = tickets.get(tid)
        if t is None:
            continue
        for key in ("branch", "worktree", "repo", "pr", "class", "spec"):
            if e.get(key) not in (None, "") and not (key == "repo" and t.get("repo_named")):
                t[key] = e[key]
        if op == "take":
            t.update(
                state="taken", seat=by, owner=by, model=e.get("model"), taken_at=ts
            )
            t["models"][by] = e.get("model")
        elif op == "reassign":
            to = str(e.get("to"))
            t.update(state="taken", seat=to, owner=to, model=e.get("model"), taken_at=ts)
            t["models"][to] = e.get("model")
        elif op == "finding":
            t["findings"].append(str(e.get("defect")))
            if t["stop"] is None and t["findings"].count(t["findings"][-1]) >= FINDINGS_STOP:
                t["stop"] = t["findings"][-1]
        elif op == "ruling" and e.get("kind") == "redesign":
            t.update(findings=[], stop=None)
        elif op == "put":
            t.update(state="done" if e.get("done") else "review", seat=None)
        elif op == "drop":
            t.update(state="open", seat=None)
        elif op == "reopen":
            t.update(state="open", seat=None, ran=None, reopens=t["reopens"] + 1)
        elif op == "ran":
            t["ran"] = None if e.get("code") else e
        elif op == "block":
            # Runs recorded before 0.8.0 marked a question with the person's seat as the key.
            asks = e.get("human") or e.get(human.seat())
            t.update(state="waiting" if asks else "blocked", seat=None, asks_for=e.get("needs"))
        elif op == "done":
            t.update(state="done", seat=None)
        elif op == "outcome":
            t["first_pr"] = t["first_pr"] or str(e.get("pr"))
            t["outcome"] = e
            t["merged_prs"][str(e.get("pr"))] = e
            if e.get("followup_of") and e["followup_of"] != t["followup_of"]:
                t["followup_of"] = e["followup_of"]
                t["followup_pr"] = outcome_pr(tickets.get(str(e["followup_of"])))
        elif op == "regression" and e.get("audit"):
            # charged to the merged PR it was recorded against, not to a later replacement
            t["regressions"].append({"audit": str(e["audit"]), "pr": outcome_pr(t)})
        elif op == "round":
            t["rounds"].append(e)
        elif op == "handoff":
            t["handoff"] = {"ts": ts, "by": by, "text": e.get("text") or ""}
        t["last"] = {"ts": ts, "by": by, "text": e.get("text") or OP_TEXT[op]}
    scored(tickets)
    return tickets


def scored(tickets: dict[str, dict[str, Any]]) -> None:
    """Fill in each ticket's follow-ups, the mark of every PR it merged, its grade from the latest,
    and which open PRs wait on an unfinished regression audit."""
    filed: dict[tuple[str, str], int] = {}  # (ticket, merged PR) -> the follow-ups filed on it
    for t in tickets.values():
        parent = tickets.get(str(t["followup_of"]))
        # a follow-up counts against the merged PR it was filed on; one filed before the parent's
        # first outcome concerns that first PR, never a later replacement
        if parent and parent["outcome"]:
            key = (parent["id"], t["followup_pr"] or parent["first_pr"])
            filed[key] = filed.get(key, 0) + 1
    for t in tickets.values():
        for pr in t["merged_prs"]:
            t["marks"][pr] = mark(t, pr, filed.get((t["id"], pr), 0))
        if t["outcome"]:
            got = t["marks"][outcome_pr(t)]
            t.update({k: got[k] for k in ("followups", "points", "grade", "reason")})
        for audit in (r["audit"] for r in t["regressions"]):
            if tickets.get(audit, {}).get("state") in (None, "done"):
                continue
            # the audit covers the ticket itself: reopened, its new PR waits too
            for c in (tickets[x] for x in [t["id"], *chain_of(t["id"], tickets)]):
                waiting = c["state"] != "done" and c["pr"] and not merged_pr(c)
                if waiting and not c["held_by"]:
                    c["held_by"] = audit


def merged_pr(t: dict[str, Any]) -> bool:
    """Whether `t`'s PR on the board is the one its outcome recorded as merged."""
    return bool(t["outcome"]) and str(t["outcome"].get("pr")) == str(t["pr"])


def outcome_pr(t: dict[str, Any] | None) -> str | None:
    """The merged PR `t`'s latest outcome names, as text; None before any outcome."""
    return str(t["outcome"].get("pr")) if t and t["outcome"] else None


def recorded(t: dict[str, Any], pr: Any) -> list[dict[str, Any]]:
    """The review rounds recorded on `t`'s PR `pr`. Each ended in another push."""
    return [r for r in t["rounds"] if str(r.get("pr")) == str(pr)]


def reviewed(t: dict[str, Any], pr: Any) -> int:
    """The review rounds GitHub had for merged PR `pr`, 0 before its outcome."""
    return int(t["merged_prs"].get(str(pr), {}).get("rounds") or 0)


def rounds_of(t: dict[str, Any], pr: Any) -> int:
    """PR `pr`'s review rounds, from the record or GitHub: a clean first pass is 1."""
    return max(1 + len(recorded(t, pr)), reviewed(t, pr))


def unrecorded(t: dict[str, Any], pr: Any, github: int) -> int:
    """How many of GitHub's review rounds on `pr`, past the first, nobody recorded."""
    return max(0, github - 1 - len(recorded(t, pr)))


def costly(t: dict[str, Any], pr: str) -> int:
    """The rounds that lower merged PR `pr`'s grade: `fix` rounds of the seat it is credited to, and
    rounds after the first with no recorded cause."""
    seat = t["merged_prs"][pr].get("for_seat")
    fixes = sum(r.get("cause") == "fix" and r.get("for_seat") == seat for r in recorded(t, pr))
    return fixes + unrecorded(t, pr, reviewed(t, pr))


def causes(rounds: list[dict[str, Any]]) -> str:
    """Recorded rounds in words: "2 fix, 1 rebase"."""
    said = [str(r.get("cause")) for r in rounds]
    return ", ".join(f"{said.count(c)} {c}" for c in CAUSES if c in said)


def mark(t: dict[str, Any], pr: str, followups: int) -> dict[str, Any]:
    """What `t`'s merged PR `pr` scored, and the counts it scored on."""
    rounds, regressions = rounds_of(t, pr), sum(r["pr"] == pr for r in t["regressions"])
    points = score(1 + costly(t, pr), followups, regressions)
    why = reason(rounds, followups, regressions)
    if recorded(t, pr):
        why += f" ({causes(recorded(t, pr))})"
    return {"rounds": rounds, "followups": followups, "regressions": regressions,
            "points": points, "grade": letter(points), "reason": why}  # fmt: skip


def score(rounds: int, followups: int, regressions: int) -> int:
    """A merged PR's points: 4, less one per review round after the first, one per follow-up and two
    per regression, never below 0."""
    return max(0, 4 - max(rounds - 1, 0) - followups - 2 * regressions)


def plural(n: int, what: str) -> str:
    """`n` and `what`, with an s unless n is 1: "1 round", "3 rounds"."""
    return f"{n} {what}" + ("" if n == 1 else "s")


def reason(rounds: int, followups: int, regressions: int) -> str:
    """Why a merged PR scored what it did, written from its counts: "3 rounds, 1 follow-up"."""
    parts = [plural(rounds, "round")]
    parts += [plural(followups, "follow-up")] if followups else []
    parts += [plural(regressions, "regression")] if regressions else []
    return ", ".join(parts)


def chain_of(tid: str, tickets: dict[str, dict[str, Any]]) -> list[str]:
    """The tickets built on `tid`, in board order: those that need it or follow it up, and theirs."""
    found: set[str] = set()
    todo = [tid]
    while todo:
        x = todo.pop()
        for t in tickets.values():
            if (
                t["id"] not in found
                and t["id"] != tid
                and (x in t["needs"] or t["followup_of"] == x)
            ):
                found.add(t["id"])
                todo.append(t["id"])
    return [k for k in tickets if k in found]


def ready(t: dict[str, Any], tickets: dict[str, dict[str, Any]]) -> bool:
    return t["state"] == "open" and all(
        tickets.get(n, {}).get("state") == "done" for n in t["needs"]
    )


def stacked_on(t: dict[str, Any], tickets: dict[str, dict[str, Any]]) -> list[str]:
    """The tickets in review that `t` may be built on top of: every need is done, or in review with
    a PR. Empty when it cannot start that way."""
    needs = [tickets.get(n) for n in t["needs"]]
    if t["state"] != "open" or t["class"] == "qa" or not all(needs):
        return []
    below = [n for n in needs if n["state"] != "done"]
    return [n["id"] for n in below] if all(n["state"] == "review" and n["pr"] for n in below) else []


def waiting_on(t: dict[str, Any], tickets: dict[str, dict[str, Any]]) -> list[str]:
    out = []
    for n in t["needs"]:
        other = tickets.get(n)
        if other is None:
            out.append(f"{n} (not on the board)")
        elif other["state"] != "done":
            out.append(f"{n} ({other['state']})")
    return out


def roster(run: Path) -> dict[str, dict[str, Any]]:
    """The run's agents (agents.json, or its seats in Postgres) by tab, or {} when it has none."""
    data = store.store_for(run).roster_data()
    if data is None:
        return {}
    raws = data.get("agents") if isinstance(data, dict) else data
    pairs = raws.items() if isinstance(raws, dict) else ((None, r) for r in raws or [])
    out = {}
    for key, r in pairs:
        if isinstance(r, dict) and (r.get("tab_title") or key):
            out[str(r.get("tab_title") or key)] = r
    return out


# ------------------------------------------------------------------------------------------ live


def team_settings(run: Path) -> dict[str, Any]:
    """The run's team.toml, or {} when it is missing or unreadable."""
    import tomllib

    try:
        return tomllib.loads((run / "team.toml").read_text())
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def step_class(run: Path, cls: str | None) -> str | None:
    """`cls` checked against team.toml's step classes (any name when the run has none)."""
    if cls is None:
        return None
    cls = one_line(cls, "class", 40)
    steps = team_settings(run).get("steps") or {}
    if steps and cls not in steps:
        raise BoardError(f"{cls!r} is not a step class in team.toml ({', '.join(steps)})")
    return cls


def class_rung(run: Path, cls: str | None) -> str | None:
    """The rung team.toml gives step class `cls`; None when it names none."""
    step = (team_settings(run).get("steps") or {}).get(cls or "") or {}
    rung = step.get("rung")
    return rung if rung in RUNGS else None


def seat_rung(run: Path, seat: str) -> str | None:
    """The rung the run's lineup puts `seat` on: its `rungs` key names seats by model_window. A
    model listed on XHIGH and on a lower rung sits on XHIGH only when its seat launches at xhigh
    or max effort (`reasoning`), else on the highest lower rung that lists it. None when the
    lineup has no rungs or does not place this seat."""
    try:
        rungs = json.loads((run / "lineup.json").read_text()).get("rungs")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(rungs, dict):
        return None
    s = lineup_seat(run, seat)
    window = s.get("model_window") or seat
    listed = [r for r in reversed(RUNGS) if window in (rungs.get(r) or [])]
    if len(listed) > 1 and str(s.get("reasoning") or "") not in TOP_EFFORTS:
        listed = [r for r in listed if r != RUNGS[-1]]
    return listed[0] if listed else None


def above(run: Path, seat: str, t: dict[str, Any]) -> str | None:
    """Why `seat` may not take `t`: its class's rung is above the seat's. None when it may, or
    when the ticket's class, the class's rung or the seat's rung is not known."""
    need, has = class_rung(run, t["class"]), seat_rung(run, seat)
    if need and has and RUNGS.index(has) < RUNGS.index(need):
        return f"{t['id']} is {t['class']} work, rung {need}; {seat} is on {has}"
    return None


def stopped(t: dict[str, Any]) -> str:
    return (
        f"{t['id']} has {FINDINGS_STOP} findings of {t['stop']!r}: no more patches until "
        f"the orchestrator records `board.py ruling {t['id']} redesign \"<what changes>\"`"
    )


def roster_file(run: Path) -> dict[str, Any]:
    data = store.store_for(run).roster_data()
    return data if isinstance(data, dict) else {}


def ask(argv: list[str]) -> str | None:
    """A read-only command's output, or None when it cannot be run or fails."""
    try:
        r = subprocess.run(
            argv,
            capture_output=True,
            check=False,
            text=True,
            timeout=10,
            env={**os.environ, "CMUX_QUIET": "1"},
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def live_tabs(run: Path) -> dict[str, str] | None:
    """The run's seats as they are right now, {tab: surface or session}, in workspace order.
    None when that cannot be told: no roster, the check is off, cmux or tmux does not answer, or
    the run's workspace is not on this machine."""
    return live_reading(run)[0]


def replaced(run: Path, data: dict[str, Any]) -> bool:
    """Whether a run beside this one, whose roster is `data`, was put in a workspace of its title later."""
    mine = run / "agents.json"
    for path in run.parent.glob("*/agents.json"):
        try:
            if path.stat().st_mtime <= mine.stat().st_mtime:
                continue
            other = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        title = data.get("workspace_title")
        if isinstance(other, dict) and title and other.get("workspace_title") == title:
            return True
    return False


def tmux_seats(
    run: Path, data: dict[str, Any]
) -> tuple[dict[str, str] | None, list[str], dict[str, str]]:
    """A tmux roster's seats that are live and this run's, {tab: target}, the tabs whose session is
    now another run's (its @team-run, or made again since this run recorded it), and the live session
    each of this run's seats was found in, {tab: session}: its recorded pane may be gone while its
    session lives on. None when tmux cannot be read (its socket is gone, or it does not answer)."""
    sock = str(data.get("tmux_socket") or "")
    # a path (cmux local-tmux's server.sock) is -S and must exist; a bare name is -L
    if not sock or ("/" in sock and not Path(sock).exists()):
        return None, [], {}
    exe = shlex.split(
        os.environ.get("LANES_TMUX")
        or shutil.which("tmux")
        or "/opt/homebrew/bin/tmux"  # the same lookup as lanes_up.py
    )
    flag = "-S" if "/" in sock else "-L"
    # a seat's tmux_target is a session name (issue lanes, prefixed when two teams share the
    # server: triage-orchestrator) or a pane id (the server's %N, with its `tmux_session`). The
    # session the roster records is looked up first, so a tab named like another team's session
    # never finds that one; the tab name only for a pane whose session was never recorded.
    fmt = "#{session_name}\t#{pane_id}\t#{session_created}\t#{@team-run}"
    out = ask([*exe, flag, sock, "list-panes", "-a", "-F", fmt])
    if out is None:
        return None, [], {}
    at: dict[str, tuple[str, str, str]] = {}  # session or pane -> when it was made, for which run, its session
    for line in out.splitlines():
        name, pane, born, owner = (line.split("\t") + [""] * 4)[:4]
        at[name] = at[pane] = born, owner, name
    tabs: dict[str, str] = {}
    others: list[str] = []
    sessions: dict[str, str] = {}
    for tab, a in roster(run).items():
        target = str(a.get("tmux_target") or "")
        named = [str(a.get("tmux_session") or ""), target]
        if not a.get("tmux_session") and (not target or target.startswith("%")):
            named.append(tab)  # its session took the tab's name
        found = next((at[n] for n in named if n and n in at), None)
        if found is None:
            continue
        born, owner, session = found
        made = a.get("tmux_session_created")
        if (owner and Path(owner).resolve() != run.resolve()) or (made and born and made != born):
            others.append(tab)
        else:
            tabs[tab] = str(a.get("tmux_target") or tab)
            sessions[tab] = session
    return tabs, others, sessions


def live_reading(run: Path) -> tuple[dict[str, str] | None, bool]:
    """live_tabs, and whether the run is over: its own workspace is not open and the open one
    that carries its title is another run's (in tmux, the sessions of its seats are; over ssh, a
    later run has one of that title), so there is nothing left for its watcher to keep."""
    data = roster_file(run)
    if not data or os.environ.get("BOARD_LIVE") == "0":
        return None, False
    if data.get("transport") == "tmux":
        tabs, others, _ = tmux_seats(run, data)
        return tabs, bool(others) and not tabs
    if data.get("ssh"):  # the other Mac's cmux: only the rosters here tell
        return None, replaced(run, data)
    if data.get("transport") != "cmux":
        return None, False
    exe = team.cmux_base("ORCHESTRA_CMUX")
    out = ask([*exe, "tree", "--all", "--json", "--id-format", "both"])
    try:
        tree = json.loads(out or "")
    except ValueError:
        return None, False
    spaces = [
        w
        for win in (tree.get("windows") if isinstance(tree, dict) else None) or []
        for w in win.get("workspaces") or []
    ]
    # cmux's id for the workspace is the workspace, renamed or not. The ref alone is not: after a
    # cmux restart it can name someone else's, so when the roster recorded a title the ref must
    # carry it, and else the title finds it, unless another run of the team recorded that
    # workspace's id: it is that run's, and this run's own is gone
    title = data.get("workspace_title")
    wid = data.get("workspace_id")
    found = [w for w in spaces if wid and w.get("id") == wid]
    taken: list[dict[str, Any]] = []
    if not found:
        claimed = store.store_for(run).other_workspaces()
        taken = [w for w in spaces if w.get("id") in claimed]
        spaces = [w for w in spaces if w not in taken]
        found = [
            w
            for w in spaces
            if store.names_workspace(data, w) and (not title or w.get("title") == title)
        ]
        if not found and title:
            found = [w for w in spaces if w.get("title") == title]
    if len(found) != 1:
        return None, not found and bool(title) and any(w.get("title") == title for w in taken)
    tabs: dict[str, str] = {}
    for pane in found[0].get("panes") or []:
        for surf in pane.get("surfaces") or []:
            title = str(surf.get("title") or "")
            if title and surf.get("type") == "terminal":
                tabs.setdefault(title, str(surf.get("ref") or ""))
    return tabs, False


def lineup_seat(run: Path, tab: str) -> dict[str, Any]:
    """What the run's lineup says a tab of this name runs: the seat of that name, else the seat
    whose model_window is that name (a tab added by hand is usually named after its model).
    The lineup's `agents` may be an object or a list, as orchestra.py accepts."""
    try:
        data = json.loads((run / "lineup.json").read_text())
    except (OSError, ValueError):
        return {}
    raws = data.get("agents") if isinstance(data, dict) else data
    pairs = raws.items() if isinstance(raws, dict) else ((None, r) for r in raws or [])
    named = {
        str(r.get("tab_title") or key or ""): r
        for key, r in pairs
        if isinstance(r, dict)
    }
    hit = named.get(tab) or next(
        (r for r in named.values() if r.get("model_window") == tab), None
    )
    keys = ("cli", "model", "reasoning", "model_window", "command")
    return {k: hit[k] for k in keys if k in hit} if hit else {}


def renamed_tabs(run: Path, live: dict[str, str] | None) -> dict[str, str]:
    """{seat: the open tab it is in now} for seats whose tab no longer carries their name: the
    roster entry's surface is open under a title no seat has (the tab was renamed by hand), or
    the entry was edited to a new tab_title and its key is the old seat name."""
    listed = roster_file(run).get("agents")
    if not live or not isinstance(listed, dict):
        return {}
    entries = {k: a for k, a in listed.items() if isinstance(a, dict)}
    titles = {str(a.get("tab_title") or k) for k, a in entries.items()}
    by_surface = {ref: title for title, ref in live.items() if ref}
    out = {}
    for key, a in entries.items():
        title = str(a.get("tab_title") or key)
        if title in live:
            if key != title:
                out[key] = title
            continue
        now = by_surface.get(str(a.get("surface") or ""))
        if now and now not in titles:
            out[title] = now
    return out


def sync_roster(run: Path, tabs: dict[str, str]) -> list[str]:
    """Make a cmux run's agents.json match the open tabs. Returns what changed, one line each.
    A seat whose tab was renamed keeps its entry and its name: the surface is still its own."""
    data = roster_file(run)
    agents = data.get("agents")
    if (
        data.get("transport") != "cmux"
        or data.get("ssh")
        or not isinstance(agents, dict)
    ):
        return []
    if not tabs:
        return []  # an empty workspace is more likely a bad read than a team that left
    renamed = renamed_tabs(run, tabs)
    title_of = {
        key: str(a.get("tab_title") or key)
        for key, a in agents.items()
        if isinstance(a, dict)
    }
    changed = []
    for key, title in title_of.items():
        if title in tabs:
            if tabs[title] and agents[key].get("surface") != tabs[title]:
                agents[key]["surface"] = tabs[title]
                changed.append(f"{title}: now {tabs[title]}")
        elif title not in renamed:
            del agents[key]
            changed.append(f"{title}: tab closed, left the roster")
    for title, surface in tabs.items():
        if title in title_of.values() or title in renamed.values():
            continue
        if not SEAT_NAME.match(title):  # a plain shell's `user@host:path`: no seat
            continue
        role = "orchestrator" if title == "orchestrator" else "agent"
        agents[title] = {
            "tab_title": title,
            "role": role,
            "surface": surface,
            **lineup_seat(run, title),
        }
        changed.append(
            f"{title}: new tab, joined the roster as {agents[title].get('model') or 'an unknown model'}"
        )
    if changed:
        st = store.store_for(run)
        if st.pg:  # the seats table keeps every seat's history; there is no file to keep
            st.write_roster(data)
            return changed
        dst = run / "agents.json"
        keep = run / f"agents.{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
        if not keep.exists():
            keep.write_text(dst.read_text())
        write_atomic(dst, json.dumps(data, indent=2) + "\n")
    return changed


# --------------------------------------------------------------------------------------- changes


def one_line(text: str | None, what: str, limit: int = 300) -> str:
    text = (text or "").strip()
    if not text or "\n" in text:
        raise BoardError(f"{what} must be one non-empty line")
    if CONTROL.search(text):
        raise BoardError(f"{what} holds a control character")
    if len(text) > limit:
        raise TooLong(
            f"{what} is {len(text)} characters, over {limit}: a {what} is one line of at most {limit};"
            f" put the detail in a file and give its path in the {what}"
        )
    return text


class TooLong(BoardError):
    """A note, answer, handoff or other line over its cap; main names the folder the detail goes in."""


def seat_of(args: argparse.Namespace, run: Path) -> str:
    seat = (args.seat or os.environ.get("TEAM_SEAT") or "").strip()
    if not seat:
        raise BoardError("say who you are: --seat SEAT, or set TEAM_SEAT")
    if not SEAT_NAME.match(seat):
        raise BoardError(f"seat {seat!r} is not a seat name")
    seats = roster(run)
    if seats and seat not in seats and seat not in chiefs():
        raise BoardError(
            f"seat {seat!r} is not in the run's roster; seats: {', '.join(seats)}"
        )
    return seat


def ticket(tickets: dict[str, dict[str, Any]], tid: str) -> dict[str, Any]:
    if tid not in tickets:
        raise BoardError(f"no ticket {tid!r} on the board")
    return tickets[tid]


def holder_or_chief(seat: str, t: dict[str, Any], verb: str) -> None:
    if seat in chiefs() or seat == t["seat"]:
        return
    who = t["seat"] or "nobody"
    raise Refused(
        f"{t['id']} is held by {who}; only its holder or the orchestrator can {verb}"
    )


def owner_or_chief(seat: str, t: dict[str, Any], verb: str) -> None:
    if seat in chiefs() or seat == (t["seat"] or t["owner"]):
        return
    raise Refused(
        f"{t['id']} was last held by {t['owner'] or 'nobody'}; only that seat or the orchestrator"
        f" can {verb}"
    )


def change(
    run: Path, build: Callable[[dict[str, dict[str, Any]]], list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    """Under the lock: fold the log, let `build` validate and return new events, build the views
    from the result, and only then append the events and write the views. A view that fails to
    build stops the change before anything is written."""
    if not run.is_dir():
        raise BoardError(f"run folder {run} is missing; start the run first")
    st = store.store_for(run)
    with locked(run):
        if ended_marker(run).exists():
            raise Refused("the team has ended (`board left --end` ran): the board takes no more changes")
        events, _ = read_events(run)
        new = build(fold(events))
        md, page = views(run, events + new)
        st.append_events(new)
        if st.writes_views:  # else the board server draws the page from the store
            try:
                write_views(run, md, page)
            except OSError as e:  # the events are recorded; only the views are stale
                print(
                    f"warning: recorded, but the board views were not written ({e}); "
                    "run `board.py render`, do not repeat the command",
                    file=sys.stderr,
                )
    nudge.nudge_events(run, new)  # after the lock: the minder reads the events and takes the lock itself
    return new


def event(seat: str, op: str, tid: str, **fields: Any) -> dict[str, Any]:
    """One event; fields that are None, empty, or False are left out (0 is kept: `0 == False`). The
    record is shown on the board and kept, so a secret in it is hidden."""
    return {"ts": now(), "by": seat, "op": op, "id": tid} | {
        k: secrets_hidden.hide(v)
        for k, v in fields.items()
        if not (v is None or v is False or (isinstance(v, (str, list)) and not v))
    }


def where(args: argparse.Namespace) -> dict[str, Any]:
    """--branch, --worktree and --pr as event fields (a worktree as an absolute path)."""
    out: dict[str, Any] = {}
    if getattr(args, "branch", None):
        out["branch"] = one_line(args.branch, "branch", 200)
    if getattr(args, "worktree", None):
        out["worktree"] = str(Path(args.worktree).expanduser().resolve())
        if repo := slug(out["worktree"]):  # kept for when the folder is gone: its PR's repo
            out["repo"] = repo
    if getattr(args, "pr", None) is not None:
        out["pr"] = args.pr
    return out


def split_ids(text: str | None) -> list[str]:
    ids = [x.strip() for x in (text or "").replace(" ", ",").split(",") if x.strip()]
    for x in ids:
        if not TICKET_ID.match(x):
            raise BoardError(f"{x!r} is not a ticket id")
    return ids


def cmd_add(run: Path, args: argparse.Namespace) -> int:
    seat = seat_of(args, run)
    title = one_line(sys.stdin.read() if args.title == "-" else args.title, "title", 200)
    needs = split_ids(args.needs)
    spec = str(Path(args.spec).expanduser().resolve()) if args.spec else None
    cls = step_class(run, args.cls)
    if args.repo and not REPO.match(args.repo):
        raise BoardError(f"--repo {args.repo!r} is not OWNER/NAME")

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        tid = args.id or next_id(tickets)
        if not TICKET_ID.match(tid):
            raise BoardError(f"{tid!r} is not a ticket id (letters, digits, . _ -)")
        if tid in tickets:
            raise BoardError(
                f'ticket {tid} is already on the board; attach a spec with board note {tid} "<why>" --spec PATH'
            )
        missing = [n for n in needs if n not in tickets]
        if missing:
            raise BoardError(
                f"needs names tickets not on the board: {', '.join(missing)}"
            )
        parent = on_board(args.followup_of, tickets)
        return [
            event(
                seat,
                "add",
                tid,
                title=title,
                needs=needs,
                prio=args.prio,
                spec=spec,
                followup_of=parent,
                base=one_line(args.base, "base", 200) if args.base else None,
                **{"class": cls},
                **where(args) | ({"repo": one_line(args.repo, "repo", 200), "repo_named": True} if args.repo else {}),
            )
        ]

    e = change(run, build)[0]
    print(f"added {e['id']}: {title}")
    return 0


def next_id(tickets: dict[str, dict[str, Any]]) -> str:
    nums = [int(t[1:]) for t in tickets if re.fullmatch(r"T\d+", t)]
    return f"T{max(nums, default=0) + 1}"


def cmd_import_epic(run: Path, args: argparse.Namespace) -> int:
    seat = seat_of(args, run)
    try:
        specs = epic.load(Path(args.folder).expanduser())
    except epic.EpicError as e:
        raise BoardError(str(e))

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for s in specs:
            if s.status in epic.STOPPED or s.pr in tickets:
                continue
            if not TICKET_ID.match(s.pr):
                raise BoardError(f"{s.path.name}: pr {s.pr!r} cannot be a ticket id")
            needs, outside = [], []
            for ref in s.needs:
                got = epic.resolve(ref, specs)
                if got is None:
                    raise BoardError(
                        f"{s.path.name}: needs {ref!r} names no spec (run epic.py check)"
                    )
                if ref.startswith("#"):
                    outside.append(ref)
                needs += [g for g in got if g != s.pr and g not in needs]
            title = re.sub(r"^PR\s+\S+?:\s*", "", s.title) or s.path.stem
            try:
                cls = step_class(run, s.cls)
            except BoardError as e:
                raise BoardError(f"{s.path.name}: {e}")
            out.append(
                event(
                    seat,
                    "add",
                    s.pr,
                    title=title[:200],
                    needs=needs,
                    waits_on=outside,
                    prio=int(s.tier) if s.tier.isdigit() else 99,
                    spec=str(s.path.resolve()),
                    branch=s.branch or None,
                    **{"class": cls},
                )
            )
        return out

    new = change(run, build)
    skipped = len(specs) - len(new)
    print(
        f"added {len(new)} tickets from {len(specs)} specs ({skipped} already on the board or held)"
    )
    limit = team_settings(run).get("max_pr_lines")
    added = {e["id"] for e in new}
    for s in (s for s in specs if s.pr in added):
        if s.cls is None:
            print(f"warning: {s.path.name} names no class, so take checks no rung for it")
        if isinstance(limit, int) and s.size is not None and s.size > limit:
            print(f"warning: {s.path.name} estimates {s.size} lines, over max_pr_lines {limit}: split it")
    stopped = {s.pr: s.status for s in specs if s.status in epic.STOPPED}
    for e in new:
        for n in e.get("needs") or []:
            if n in stopped:
                print(
                    f"warning: {e['id']} needs {n}, which is {stopped[n]} and not on the board"
                )
    return 0


def free_seat(seat: str, tickets: dict[str, dict[str, Any]]) -> None:
    """Refused when `seat` holds a ticket."""
    held = [t["id"] for t in tickets.values() if t["state"] == "taken" and t["seat"] == seat]
    if held:
        raise Refused(
            f"{seat} holds {held[0]}: put it back (put, drop or block) before taking another"
        )


def can_start(t: dict[str, Any], tickets: dict[str, dict[str, Any]]) -> None:
    """Refused unless open ticket `t`'s needs are done, or it stacks on ones in review."""
    if not ready(t, tickets) and not stacked_on(t, tickets):
        raise Refused(f"{t['id']} waits on {', '.join(waiting_on(t, tickets))}")


def scope(run: Path) -> set[str] | None:
    """This run's tickets: those its last `board scope` named and those added since; None when it
    named none, and any ticket is the run's."""
    mine, got = store.store_for(run).run_id, None
    for e in read_events(run)[0]:
        if not ours(e, mine):
            continue
        if e["op"] == "scope":
            got = {str(i) for i in e.get("ids") or []}
        elif e["op"] == "add" and got is not None:
            got.add(str(e["id"]))
    return got


def may_take(
    run: Path, seat: str, tid: str, tickets: dict[str, dict[str, Any]], outside_merged: bool
) -> dict[str, Any]:
    """Ticket `tid` when `seat` may take it by name, else Refused: what `take ID` and `team.py
    assign` check."""
    free_seat(seat, tickets)
    t = ticket(tickets, tid)
    if (mine := scope(run)) is not None and t["id"] not in mine:
        raise Refused(
            f"{t['id']} is not one of this run's tickets: take only one `team assign` names you"
            " (the orchestrator adds it with `board scope`)"
        )
    if t["state"] == "taken":
        raise Refused(f"{t['id']} is taken by {t['seat']}")
    if t["state"] != "open":
        raise Refused(f"{t['id']} is {t['state']}, not open")
    can_start(t, tickets)
    if t["waits_on"] and not outside_merged:
        prs = ", ".join(t["waits_on"])
        raise Refused(
            f"{t['id']} needs outside PR {prs}: check it merged (gh pr view), "
            f"then take {t['id']} --outside-merged"
        )
    if t["stop"]:
        raise Refused(stopped(t))
    why = above(run, seat, t)
    if why:
        raise Refused(f"{why}; ask the orchestrator to hand it to a seat on that rung")
    return t


PR_NOW = (  # one line: gh passes it as a field
    "query($owner: String!, $name: String!, $number: Int!) {"
    " repository(owner: $owner, name: $name) { pullRequest(number: $number) { state mergeable"
    " commits(last: 1) { nodes { commit { statusCheckRollup { state } } } } } } }"
)
THREADS = (
    "query($owner: String!, $name: String!, $number: Int!, $after: String) {"
    " repository(owner: $owner, name: $name) { pullRequest(number: $number) {"
    " reviewThreads(first: 100, after: $after) { nodes { id isResolved }"
    " pageInfo { hasNextPage endCursor } } } } }"
)


def holds_now(run: Path, events: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    """seat -> rule -> the hold it is under in this run. One about a ticket also ends when the ticket
    is done or another seat's, or is what the rule asked for: run, or with no PR left to finish."""
    mine, tickets = store.store_for(run).run_id, fold(events)

    def over(e: dict[str, Any]) -> bool:
        t = tickets.get(str(e.get("about")))
        if t is None:
            return False
        fixed = {"no-run": t["ran"], "own-pr": not unmerged(t)}.get(str(e.get("rule")))
        return bool(fixed) or t["state"] == "done" or (t["seat"] or t["owner"]) != e.get("for_seat")

    return holds.open_holds(
        e for e in events if e["op"] in ("hold", "release") and ours(e, mine) and not over(e)
    )


def rule(
    run: Path,
    seat: str,
    name: str,
    broke: str | None,
    about: str | None = None,
    events: list[dict[str, Any]] | None = None,
) -> None:
    """Hold `seat` under rule `name` and refuse, when `broke` says what to fix (on ticket `about`);
    else end that hold. The person is never held. `events` are the run's, when already read."""
    if seat == human.seat():
        return
    if events is None:
        events, _ = read_events(run)
    if bool(broke) != (name in holds_now(run, events).get(seat, {})):
        text = broke or f"fixed: {holds.RULES[name]}"
        e = event(seat, "hold" if broke else "release", NO_TICKET, rule=name, for_seat=seat, text=text, about=about)
        change(run, lambda _: [e])
        if broke:
            tell_orchestrator(run, seat, f"{seat} is held (it clears this itself; no reply needed): {broke}")
    if broke:
        raise Refused(broke)


def tell_orchestrator(run: Path, seat: str, text: str) -> None:
    """Message the orchestrator about `seat`, from a seat of a live run, as the minder (a notice, not a
    seat asking), without waiting for it to arrive. The orchestrator is not told of a refusal it just
    got itself."""
    if os.environ.get("TEAM_SEAT") in (None, "orchestrator") or "orchestrator" not in roster(run):
        return
    script = Path(__file__).resolve().parent / "team.py"
    try:
        subprocess.Popen(
            [sys.executable, str(script), "--run", str(run), "send", "orchestrator", text, "--from", "minder"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as e:  # the hold is on the board; the refusal it came with still stands
        print(f"warning: the orchestrator was not told ({e})", file=sys.stderr)


def wanted_skills(tickets: dict[str, dict[str, Any]], seat: str) -> list[str]:
    """The skills `seat` reads before it ships anything: the orchestrator's own, or those of the
    ticket it holds or has in review. None for a seat with no ticket."""
    if seat == "orchestrator":
        return roles.orchestrator()
    taken = [t for t in tickets.values() if t["state"] == "taken" and t["seat"] == seat]
    t = taken[0] if taken else in_review(tickets).get(seat)
    return roles.skills(t["class"]) if t else []


def open_threads(number: int, cwd: str | None) -> list[str]:
    """The id of each unresolved review thread on PR `number`, read to the last page."""
    out: list[str] = []
    after: dict[str, str] = {}
    while True:
        got = gh_graphql({"number": number, **after}, cwd, None, THREADS)
        pr = ((got.get("data") or {}).get("repository") or {}).get("pullRequest")
        if not pr:
            raise BoardError(f"GitHub has no PR {number} in that repo")
        page = pr["reviewThreads"]
        out += [n["id"] for n in page["nodes"] if not n["isResolved"]]
        if not page["pageInfo"]["hasNextPage"]:
            return out
        after = {"after": page["pageInfo"]["endCursor"]}


def pr_needs(t: dict[str, Any], cwd: str | None) -> str | None:
    """What ticket `t`'s open PR still needs from its seat, read from GitHub (`cwd` is in its repo),
    which works out whether a PR conflicts only once asked: an unknown is asked again."""
    for wait in (2, 2, 0):
        got = gh_graphql({"number": int(t["pr"])}, cwd, None, PR_NOW)
        p = ((got.get("data") or {}).get("repository") or {}).get("pullRequest")
        if not p or p["state"] != "OPEN":
            return None
        if p["mergeable"] != "UNKNOWN":
            break
        time.sleep(wait)
    threads = len(open_threads(int(t["pr"]), cwd))
    tips = p["commits"]["nodes"]
    needs = [f"{plural(threads, 'open review thread')}"] if threads else []
    needs += ["a conflict with its base"] if p["mergeable"] == "CONFLICTING" else []
    needs += ["failing checks"] if tips and rollup(tips[0]["commit"]) in ("FAILURE", "ERROR") else []
    return ", ".join(needs) or None


def unmerged(t: dict[str, Any]) -> bool:
    """Whether ticket `t` has a PR someone should be on: not merged, done, blocked or waiting."""
    return bool(t["pr"]) and t["state"] in ("open", "taken", "review") and not merged_pr(t)


def left_prs(
    run: Path, tickets: dict[str, dict[str, Any]], live: dict[str, str] | None
) -> list[dict[str, Any]]:
    """The tickets with an unmerged PR and no seat of this run on it: none in an open tab of `live`
    (live_tabs) when the tabs can be read, as issue lanes keep a closed lane in the roster, else
    none in the roster."""
    agents = roster(run)
    on = set(agents) if live is None else set(live) | set(renamed_tabs(run, live))
    return [
        t
        for t in tickets.values()
        if unmerged(t)
        and (t["state"] == "open" or (agents and (t["seat"] or t["owner"]) not in on))
    ]


def pr_checked(run: Path, t: dict[str, Any]) -> str | None:
    """pr_needs, or None with a warning when GitHub cannot be read. The repo is the ticket's
    worktree's, else the one the run's seats were started in, never that of whatever folder the
    caller is in."""
    home = str(roster_file(run).get("dir") or "")
    cwd = workdir(t) or (home if home and Path(home).is_dir() else None)
    try:
        if cwd is None and not os.environ.get("GH_REPO"):
            raise BoardError("its worktree is not on this machine; set GH_REPO")
        return pr_needs(t, cwd)
    except BoardError as e:
        print(f"warning: PR {t['pr']} ({t['id']}) was not checked ({e})", file=sys.stderr)
        return None


def before_take(run: Path, seat: str, t: dict[str, Any] | None) -> None:
    """Refused when a PR comes before `seat` starting `t` (None: nothing is free to take): one of its
    own that needs work, or, unless `t` has a PR to carry on with, one that needs work and has no
    seat. A PR that cannot move is blocked (`board block`), which clears the way."""
    tickets = tickets_now(run)
    for x in tickets.values():
        if unmerged(x) and x["state"] == "review" and x["owner"] == seat and (needs := pr_checked(run, x)):
            broke = f"PR {x['pr']} ({x['id']}) is {seat}'s and has {needs}: finish it before another ticket"
            rule(run, seat, "own-pr", broke, x["id"])
    rule(run, seat, "own-pr", None)
    if t and t["pr"]:
        return
    left = [f"PR {x['pr']} ({x['id']}) has {needs}" for x in left_prs(run, tickets, live_tabs(run)) if (needs := pr_checked(run, x))]
    if left:
        raise Refused(
            f"nobody is on these, and they come before new work: {'; '.join(left)}. The orchestrator "
            "gives each to a seat (`board reassign`), or blocks it (`board block`)"
        )


def first_free(run: Path, seat: str, tickets: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """The ticket `seat` takes when it names none, or None. A ticket that also needs an outside PR
    is taken only by name, once that PR merged; one above the seat's rung, or held by the
    defect-class stop, is left for others, and one outside the run's scope for no one."""
    mine = scope(run)
    free = [
        t
        for t in tickets.values()
        if ready(t, tickets) and not t["waits_on"] and not t["stop"] and not above(run, seat, t)
        and (mine is None or t["id"] in mine)
    ]
    return min(free, key=lambda t: (t["prio"], t["order"]), default=None)


def cmd_scope(run: Path, args: argparse.Namespace) -> int:
    """`scope ID...`: name this run's tickets, so a ticket left from an earlier run is not taken."""
    seat = seat_of(args, run)
    chief(seat, "names this run's tickets")
    ids = split_ids(" ".join(args.ids))

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        for tid in ids:
            ticket(tickets, tid)
        return [event(seat, "scope", NO_TICKET, ids=ids, text=f"this run's tickets: {', '.join(ids)}")]

    change(run, build)
    print(f"this run's tickets: {', '.join(ids)}")
    return 0


def cmd_take(run: Path, args: argparse.Namespace) -> int:
    seat = seat_of(args, run)
    model = roster(run).get(seat, {}).get("model")
    now_ = tickets_now(run)
    # the ticket take would start, so a PR it carries on with passes the gate in both forms
    want = now_.get(args.id) if args.id else first_free(run, seat, now_)
    held = want and (want["seat"] if want["state"] == "taken" else want["owner"] if want["state"] == "review" else None)
    if held == seat and want["id"] not in run_tickets(read_events(run)[0], store.store_for(run).run_id):
        # its own ticket from an earlier run: this run picks it up, its state as it was
        change(run, lambda _: [event(seat, "resume", want["id"])])
        return print_taken(run, seat, want["id"])
    if want and want["state"] == "taken" and want["seat"] == seat:  # it has it already: what take prints
        return print_taken(run, seat, want["id"])
    before_take(run, seat, want)

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        free_seat(seat, tickets)
        if args.id:
            t = may_take(run, seat, args.id, tickets, args.outside_merged)
        else:
            t = first_free(run, seat, tickets)
            if t is None:
                counts = {
                    s: sum(t["state"] == s for t in tickets.values()) for s in STATES
                }
                raise Refused(
                    "nothing is ready to take ("
                    + ", ".join(f"{n} {s}" for s, n in counts.items() if n)
                    + "); tell the orchestrator you are free"
                )
            if want and want["pr"] and t["id"] != want["id"]:  # the gate let it by for that PR only
                raise Refused("the board changed while you took a ticket: run `board take` again")
        return [event(seat, "take", t["id"], model=model)]

    return print_taken(run, seat, change(run, build)[0]["id"])


def print_taken(run: Path, seat: str, tid: str) -> int:
    """What `seat` needs to start ticket `tid`, which it holds."""
    events, _ = read_events(run)
    tickets = fold(events)
    t = tickets[tid]
    print(f"{seat} took {t['id']}: {t['title']}")
    for key in ("spec", "branch", "worktree", "pr"):
        if t.get(key):
            print(f"  {key}: {t[key]}")
    if t["waits_on"]:
        print(f"  outside PR {', '.join(t['waits_on'])}: confirmed merged by {seat}")
    below = [x for x in (tickets.get(n) for n in t["needs"]) if x and x["state"] == "review"]
    for x in below:
        print(f"  stacked on {x['id']}, in review: PR {x['pr']}, branch {x['branch'] or '?'}")
    print(f"  rulings: {run / 'brief.md'}, \"This run's rulings\"")
    print("  skills, read each in full:")
    for s in roles.skills(t["class"]):
        print(f"    {roles.SKILLS / s / 'SKILL.md'}")
    if t["handoff"]:
        print(f"  last handoff: {handoff_line(t)}")
    history = [
        x for x in events if x["id"] == t["id"] and x["op"] in ("note", "drop", "block")
    ]
    if history:
        print("  earlier on this ticket:")
        for x in history[-6:]:
            print(
                f"    {local(x['ts'])} {x['by']}: {x.get('text') or OP_TEXT[x['op']]}"
            )
    st = store.store_for(run)
    said = st.comments(t["id"]) if st.pg else []
    if said:
        print("  comments:")
        for c in said[-TAKE_COMMENTS:]:
            print(f"    {comment_text(c, '      ')}")
        if len(said) > TAKE_COMMENTS:
            print(f"    ({len(said) - TAKE_COMMENTS} earlier: board.py comments {t['id']})")
    return 0


# -------------------------------------------------------------------------------------- comments


def clean_comment(text: str | None) -> str:
    """A comment as it is kept: line ends made \\n, trimmed, 1 to COMMENT_MAX characters, and no
    control character but newline and tab."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise BoardError("a comment must not be empty")
    if len(text) > COMMENT_MAX:
        raise BoardError(f"a comment is at most {COMMENT_MAX} characters; this one is {len(text)}")
    if CONTROL.search(text):
        raise BoardError("a comment holds a control character (newlines and tabs are fine)")
    return text


def pg_store(run: Path) -> store.PgStore:
    st = store.store_for(run)
    if not st.pg:
        raise BoardError("comments need the Postgres record; this run keeps its record in files")
    return st


def add_comment(run: Path, seat: str, tid: str, text: str | None) -> dict[str, Any]:
    """Save `seat`'s comment on ticket `tid` and return the ticket. A comment changes no ticket's
    state, so it is not an event; it takes the board lock only to refuse once the team has ended."""
    st = pg_store(run)
    body = clean_comment(text)
    with locked(run):
        if ended_marker(run).exists():
            raise BoardError("the team has ended (`board left --end` ran): the board takes no more comments")
        t = ticket(fold(read_events(run)[0]), tid)
        st.append_comment(tid, seat, body)
    return t


def recipient(t: dict[str, Any], seats: Iterable[str]) -> str:
    """Who hears about a comment on `t`: its holder while taken, the seat that put it back while it
    is in review, else the orchestrator (also when that seat has left the roster)."""
    pick = {"taken": t.get("seat"), "review": t.get("owner")}.get(t["state"])
    return pick if pick and pick in set(seats) else "orchestrator"


def comment_text(c: dict[str, Any], indent: str) -> str:
    return f"{local(c['ts'])} {c['by']}: " + c["body"].replace("\n", "\n" + indent)


def cmd_comment(run: Path, args: argparse.Namespace) -> int:
    seat = seat_of(args, run)
    text = sys.stdin.read() if args.text == "-" else args.text
    t = add_comment(run, seat, args.id, text)
    print(f"{seat} commented on {t['id']}: {t['title']}")
    return 0


def cmd_comments(run: Path, args: argparse.Namespace) -> int:
    st = pg_store(run)
    ticket(fold(read_events(run)[0]), args.id)
    said = st.comments(args.id)
    if args.json:
        print(json.dumps(said, indent=2, ensure_ascii=False))
    elif not said:
        print(f"no comments on {args.id}")
    for c in [] if args.json else said:
        print(comment_text(c, "  "))
    return 0


def cmd_note(run: Path, args: argparse.Namespace) -> int:
    seat = seat_of(args, run)
    text = one_line(args.text, "note")
    fields = where(args) | {"class": step_class(run, args.cls)}
    if args.spec:
        fields["spec"] = str(Path(args.spec).expanduser().resolve())
    held = ticket(tickets_now(run), args.id)
    # moves it to review, as `put` does, when its holder or a chief says so; anyone else only notes
    if args.pr is not None and held["state"] == "taken" and (seat == held["seat"] or seat in chiefs()):
        must_be_down(run, seat, held)

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        ticket(tickets, args.id)
        if args.cls:  # the class sets the rung a seat needs, so only a chief changes it
            chief(seat, "set a ticket's class")
        if args.spec:
            chief(seat, "attach a spec")
        note = event(seat, "note", args.id, text=text, **fields)
        t = tickets[args.id]
        up = args.pr is not None and t["state"] == "taken" and (args.cls or t["class"]) != "qa"
        if up and (seat == t["seat"] or seat in chiefs()):  # its PR is up: in review
            return [event(seat, "put", args.id, pr=args.pr), note]
        return [note]

    change(run, build)
    print(f"{args.id}: {text}")
    return 0


def must_have_run(run: Path, seat: str, t: dict[str, Any], pr: Any) -> None:
    """Refused when ticket `t` has a PR and nobody recorded a real run of it. The seat whose ticket
    it is is held, whoever asked; the person is not refused."""
    if t["class"] in NOT_RUN or seat == human.seat():
        return
    none = pr and not t["ran"]
    how = f"run what it changed for real, with `board ran {t['id']} <command>`"
    broke = f"{t['id']} has no real run recorded: {how}" if none else None
    rule(run, t["seat"] or t["owner"] or seat, "no-run", broke, t["id"])


def must_be_down(run: Path, seat: str, t: dict[str, Any]) -> None:
    """Refused while something the seat whose ticket `t` is started still runs in its worktree. That
    seat is held, whoever asked; the person is not refused."""
    whose = t["seat"] or t["owner"]
    if not whose or not workdir(t) or seat == human.seat():
        return
    up = holds.left_running(t["worktree"], whose, run)
    broke = f"{whose} left this running in {t['worktree']}: {', '.join(up)}. Stop it first" if up else None
    rule(run, whose, "running", broke, t["id"])


def cmd_ran(run: Path, args: argparse.Namespace) -> int:
    """`ran ID COMMAND...`: run it in the ticket's worktree and record that it ran, and how it ended."""
    seat = seat_of(args, run)
    t = ticket(tickets_now(run), args.id)
    argv = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not argv:
        raise BoardError("say what to run: board ran ID COMMAND...")
    said = " ".join(argv)
    if said.startswith(NOT_RUNNABLE):  # the orchestrator runs it after release
        text = f"{NOT_RUNNABLE} {one_line(said.removeprefix(NOT_RUNNABLE), 'reason')}"
        change(run, lambda _: [event(seat, "ran", t["id"], text=text)])
        tell_orchestrator(run, seat, f"{t['id']} is {text}; run it once it is released")
        print(f"{t['id']}: {text}", file=sys.stderr)
        return 0
    where_ = workdir(t)
    if where_ is None:  # a run in some other folder says nothing about this ticket
        raise Refused(f"{t['id']} has no worktree on this machine: `board note {t['id']} \"<line>\" --worktree <path>` first")
    line = argv[0] if len(argv) == 1 else shlex.join(argv)  # one quoted string is a shell line
    try:  # pipefail: `tests | tail` failed when the tests did
        code = subprocess.run(["bash", "-o", "pipefail", "-c", line], cwd=where_, check=False).returncode
    except OSError as e:
        raise BoardError(f"cannot run bash: {e.strerror}")
    head = ask(["git", "-C", where_, "rev-parse", "HEAD"])
    text = f"ran `{' '.join(line.split())}`: exit {code}"
    e = event(seat, "ran", t["id"], text=text, code=code, head=(head or "").strip())

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        now = ticket(tickets, args.id)
        if (now["reopens"], now["worktree"]) != (t["reopens"], t["worktree"]):
            raise Refused(f"{t['id']} was reopened or moved to another worktree while that ran; run it again")
        return [e]

    change(run, build)
    print(f"{t['id']}: {text}", file=sys.stderr)
    if code:  # last, on stdout, so a `| tail` of it still shows the verdict
        print(f"exit {code}: not counted as a real run")
    return 0 if code == 0 else 1


def cmd_norun(run: Path, args: argparse.Namespace) -> int:
    """`norun ID WHY`: the orchestrator says nothing in this ticket can be run."""
    seat = seat_of(args, run)
    chief(seat, "says a ticket has nothing to run")
    why = one_line(args.why, "why")
    ticket(tickets_now(run), args.id)
    change(run, lambda _: [event(seat, "ran", args.id, text=f"nothing to run: {why}")])
    print(f"{args.id}: nothing to run ({why})")
    return 0


def cmd_hold(run: Path, args: argparse.Namespace) -> int:
    """`hold SEAT WHY`: stop a seat; it ships nothing until it is released, or with --mistake N until
    it answers that mistake."""
    seat = seat_of(args, run)
    chief(seat, "stops a seat")
    why = one_line(args.why, "why")
    agents = roster(run)
    if agents and args.to not in agents:
        raise BoardError(f"{args.to!r} is not a seat of this run")
    if args.mistake is not None and (to := mistake(run, args.mistake)["for_seat"]) != args.to:
        raise Refused(f"mistake {args.mistake} is {to}'s, not {args.to}'s")
    change(run, lambda _: [event(seat, "hold", NO_TICKET, rule="stop", for_seat=args.to, text=why, mistake=args.mistake)])
    print(f"{args.to}: held ({why})")
    return 0


def cmd_release(run: Path, args: argparse.Namespace) -> int:
    """`release SEAT WHY`: end every hold a seat is under. Only the person releases the orchestrator."""
    seat = seat_of(args, run)
    chief(seat, "releases a seat")
    why = one_line(args.why, "why")
    if args.to == "orchestrator" and seat != human.seat():
        raise Refused(f"only {human.name()} releases the orchestrator")
    if args.to not in holds_now(run, read_events(run)[0]):
        raise Refused(f"{args.to} is not held")
    change(run, lambda _: [event(seat, "release", NO_TICKET, for_seat=args.to, text=why)])
    print(f"{args.to}: released ({why})")
    return 0


def every_mistake(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The mistakes the second AI (checker.py) called out in all the team's runs and nobody struck.
    Each one's `n` is its place among its run's, so striking one renumbers none; `told` is whether its
    seat has heard of it, `lead` whether the orchestrator has, `answer` what the seat said, and `times`
    how often it had then made one of the kind in that run."""

    def at(op: str) -> dict[tuple[Any, Any], Any]:
        return {(e.get("run_id"), e.get("n")): e["text"] for e in events if e["op"] == op}

    struck, answers = at("wrong"), at("answer")
    told = {(e.get("run_id"), e.get("n"), e["for_seat"]) for e in events if e["op"] == "told"}
    out, count, made = [], Counter(), Counter()
    for e in (e for e in events if e["op"] == "mistake"):
        of = e.get("run_id")
        count[of] += 1
        key = (of, n := count[of])
        if key not in struck:
            made[kind := (of, e["for_seat"], e["kind"])] += 1
            heard = {"told": (*key, e["for_seat"]) in told, "lead": (*key, "orchestrator") in told}
            out.append(e | heard | {"n": n, "answer": answers.get(key), "times": made[kind]})
    return out


def mistakes(run: Path, events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Those of one run."""
    return [m for m in every_mistake(events) if ours(m, store.store_for(run).run_id)]


def lessons(events: list[dict[str, Any]], seat: str) -> list[str]:
    """What the team has got wrong in all its runs, for a session of `seat` that starts: a line a kind,
    with the last of it."""
    called = every_mistake(events)
    times = Counter(m["kind"] for m in called)
    last = {m["kind"]: m for m in called}
    return [
        f"{kind} ({plural(times[kind], 'time')}, last by {'you' if m['for_seat'] == seat else m['for_seat']}): "
        + " ".join(f"{m['what']} Instead: {m['fix']}".split())
        for kind, m in last.items()
    ]


def mistake(run: Path, n: int) -> dict[str, Any]:
    events, mine = read_events(run)[0], store.store_for(run).run_id
    m = next((m for m in mistakes(run, events) if m["n"] == n), None)
    if m is None:
        s = next((e for e in events if e["op"] == "wrong" and e.get("n") == n and ours(e, mine)), None)
        if s:
            why = str(s.get("text") or "").removeprefix(f"mistake {n} struck: ")
            raise Refused(f"mistake {n} was struck by {s.get('by')}: {why}. Nothing to answer")
        raise Refused(f"there is no mistake {n}; the board lists them")
    return m


def cmd_answer(run: Path, args: argparse.Namespace) -> int:
    """`answer N TEXT`: a seat says what it did about a mistake it was told of, or why it is none."""
    seat = seat_of(args, run)
    text = one_line(args.text, "answer")
    if (to := mistake(run, args.n)["for_seat"]) != seat:
        raise Refused(f"mistake {args.n} is {to}'s to answer")

    def build(_: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        """The answer, and the release of the hold it was for, read under the lock: a newer hold stays."""
        stop = holds_now(run, read_events(run)[0]).get(seat, {}).get("stop") or {}
        new = [event(seat, "answer", NO_TICKET, n=args.n, for_seat=seat, text=text)]
        if stop.get("mistake") == args.n:  # the hold's one reason
            new.append(event(seat, "release", NO_TICKET, rule="stop", for_seat=seat, text=f"answered mistake {args.n}"))
        return new

    new = change(run, build)
    print(f"mistake {args.n} answered: {text}" + ("; the hold for it is released" if len(new) > 1 else ""))
    return 0


def cmd_wrong(run: Path, args: argparse.Namespace) -> int:
    """`wrong N WHY`: strike a mistake the second AI got wrong."""
    seat = seat_of(args, run)
    chief(seat, "strikes a mistake")
    why = one_line(args.why, "why")
    to = str(mistake(run, args.n)["for_seat"])
    if to == seat:
        raise Refused(f"mistake {args.n} is {seat}'s own: only {human.name()} strikes it")
    text = f"mistake {args.n} struck: {why}"
    change(run, lambda _: [event(seat, "wrong", NO_TICKET, n=args.n, for_seat=to, text=text)])
    print(f"mistake {args.n} ({to}) struck: {why}")
    return 0


def cmd_put(run: Path, args: argparse.Namespace) -> int:
    seat = seat_of(args, run)
    text = one_line(args.note, "note") if args.note else None

    def in_review(t: dict[str, Any]) -> bool:
        """Whether its PR moved it to review already (`note --pr`); refused when `seat` may not put it."""
        if t["state"] == "review" and (seat == t["owner"] or seat in chiefs()):
            return True
        if t["state"] != "taken":
            how = ""
            if t["state"] in ("blocked", "waiting"):  # only a chief may reopen one
                how = ': the orchestrator reopens it: send it a message (`team send orchestrator "<why>"`)'
                if seat in chiefs():
                    how = f': `board reopen {t["id"]} "<why>"` opens it again'
            raise Refused(f"{t['id']} is {t['state']}; only a taken ticket is put back{how}")
        holder_or_chief(seat, t, "put it back")
        return False

    held = ticket(tickets_now(run), args.id)
    up = not in_review(held)  # before the checks below, which hold the ticket's seat
    if args.done:
        qa_closes(seat, held)
    must_be_down(run, seat, held)
    if args.done:
        must_have_run(run, seat, held, args.pr or held["pr"])
    elif up and args.pr is None and not held["pr"] and held["class"] not in NOT_RUN:
        args.pr, why = branch_pr(held)
        if args.pr is None:
            raise Refused(
                f"{held['id']} goes to review with its PR, and none was taken ({why}):"
                f" `board put {held['id']} --pr <number>`, or --done when there is nothing to merge"
            )

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        t = ticket(tickets, args.id)
        if args.done:
            qa_closes(seat, t)
        if in_review(t):
            if args.done:
                return [event(seat, "done", t["id"], text=text, pr=args.pr)]
            return [event(seat, "note", t["id"], text=text or OP_TEXT["put"], pr=args.pr)]
        return [event(seat, "put", t["id"], text=text, done=args.done, pr=args.pr)]

    change(run, build)
    print(
        f"{args.id}: {'done' if args.done else 'in review'}, {seat} is free to take the next one"
    )
    return 0


def cmd_drop(run: Path, args: argparse.Namespace) -> int:
    seat = seat_of(args, run)
    why = one_line(args.why, "why")

    def may_drop(t: dict[str, Any]) -> None:
        if t["state"] != "taken":
            raise Refused(f"{t['id']} is {t['state']}; only a taken ticket is dropped")
        holder_or_chief(seat, t, "drop it")

    held = ticket(tickets_now(run), args.id)
    may_drop(held)  # before must_be_down, which holds the ticket's seat
    must_be_down(run, seat, held)

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        t = ticket(tickets, args.id)
        may_drop(t)
        return [event(seat, "drop", t["id"], text=why)]

    change(run, build)
    print(f"{args.id}: back to open ({why})")
    return 0


NEEDS = ("money", "access", "publish", "keys", "delete", "outside")


def cmd_block(run: Path, args: argparse.Namespace) -> int:
    seat = seat_of(args, run)
    why = one_line(args.why, "why")
    if args.human and not args.needs:
        raise Refused(
            "a choice the rules or the evidence settle is the orchestrator's: record it with "
            "`board note`; --human needs --needs"
        )
    held = ticket(tickets_now(run), args.id)
    if held["state"] == "taken":
        holder_or_chief(seat, held, "block it")  # before must_be_down, which holds its seat
        must_be_down(run, seat, held)

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        t = ticket(tickets, args.id)
        if t["state"] == "taken":
            holder_or_chief(seat, t, "block it")
        elif t["state"] == "open":
            if seat not in chiefs():
                raise Refused(
                    f"{t['id']} is open; only the orchestrator blocks an open ticket"
                )
        elif t["state"] == "review":
            owner_or_chief(seat, t, "block it")
        else:
            raise Refused(
                f"{t['id']} is {t['state']}; only a taken, in-review or open ticket is blocked"
            )
        return [event(seat, "block", t["id"], text=why, human=args.human, needs=args.needs if args.human else None)]

    change(run, build)
    print(f"{args.id}: {'waiting on ' + human.name() if args.human else 'blocked'} ({why})")
    return 0


def cmd_done(run: Path, args: argparse.Namespace) -> int:
    seat = seat_of(args, run)
    text = one_line(args.note, "note") if args.note else None
    held = ticket(tickets_now(run), args.id)
    if held["state"] != "done":
        owner_or_chief(seat, held, "close it")  # before the checks that hold its seat
        must_be_down(run, seat, held)
        must_have_run(run, seat, held, held["pr"])

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        t = ticket(tickets, args.id)
        if t["state"] == "done":
            raise Refused(f"{t['id']} is already done")
        owner_or_chief(seat, t, "close it")
        qa_closes(seat, t)
        return [event(seat, "done", t["id"], text=text)]

    change(run, build)
    print(f"{args.id}: done")
    return 0


def qa_closes(seat: str, t: dict[str, Any]) -> None:
    """Refused when the orchestrator closes a QA ticket a seat has taken: only that seat's
    `board put --done` (a pass) closes it."""
    if t["class"] != "qa" or not t["owner"] or seat != "orchestrator" or seat == t["owner"]:
        return
    raise Refused(
        f"{t['id']} is a QA ticket: only its QA seat's board put {t['id']} --done (a pass) closes it."
        f' Reopen it for a rerun, or board block {t["id"]} "<each failed item>" --human --needs <reason>.'
    )


def cmd_reopen(run: Path, args: argparse.Namespace) -> int:
    seat = seat_of(args, run)
    why = one_line(args.why, "why")
    cause = "defect" if args.defect else "other"  # an event from before causes has none: a defect

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        t = ticket(tickets, args.id)
        if t["state"] in ("open", "taken"):
            raise Refused(f"{t['id']} is {t['state']}; nothing to reopen")
        owner_or_chief(seat, t, "reopen it")
        return [event(seat, "reopen", t["id"], text=why, cause=cause)]

    change(run, build)
    print(f"{args.id}: open again")
    return 0


def on_board(tid: str | None, tickets: dict[str, dict[str, Any]]) -> str | None:
    """`tid` when it names a ticket on the board (None passes through), else BoardError."""
    if tid is not None and tid not in tickets:
        raise BoardError(f"no ticket {tid!r} on the board")
    return tid


def put_back(t: dict[str, Any], what: str) -> dict[str, Any]:
    """`t` when a seat put it back (in review or done), else Refused."""
    if t["state"] not in ("review", "done") or not t["owner"]:
        raise Refused(f"{t['id']} is {t['state']}; {what} once it is put back")
    return t


def chief(seat: str, what: str) -> None:
    """Refused unless `seat` is the orchestrator or the person; `what` ends the refusal."""
    if seat not in chiefs():
        raise Refused(f"only the orchestrator or {human.name()} {what}")


def repo_of(args: argparse.Namespace) -> str | None:
    """--repo when it is OWNER/NAME, None when it was not given, else BoardError."""
    if args.repo is not None and not REPO.match(args.repo):
        raise BoardError(f"--repo {args.repo!r} is not OWNER/NAME")
    return args.repo


def workdir(t: dict[str, Any]) -> str | None:
    """The ticket's worktree when it is still on this machine: gh reads the repo from it."""
    return t["worktree"] if t["worktree"] and Path(t["worktree"]).is_dir() else None


def branch_pr(t: dict[str, Any]) -> tuple[int | None, str]:
    """The number of ticket `t`'s open PR, else None and why none was taken. It is asked of the repo
    the ticket names, else of its worktree's origin, and taken only when exactly one PR comes from the
    ticket's branch (recorded, else checked out) in the repo that worktree pushes to, at its HEAD."""
    wd = workdir(t)
    if wd is None:
        return None, "it has no worktree on this machine to match a PR's commit against"
    branch = t["branch"] or (ask(["git", "-C", wd, "symbolic-ref", "--short", "HEAD"]) or "").strip()
    head = (ask(["git", "-C", wd, "rev-parse", "HEAD"]) or "").strip()  # what is checked out
    pushed = slug(wd)  # the ticket's repo, or the fork its PR comes from
    if not (branch and head and pushed):
        return None, f"its worktree {wd} has no branch, commit or origin remote to match a PR by"
    try:
        got = gh_graphql({"branch": branch}, wd, t["repo"], BRANCH_PR)
    except BoardError as e:
        return None, f"GitHub was not answered: {e}"
    nodes = (((got.get("data") or {}).get("repository") or {}).get("pullRequests") or {}).get("nodes") or []
    # the base is not checked: a stacked ticket's PR targets its parent's branch, and `ready` prints the base
    mine = [n for n in nodes if (n.get("headRepository") or {}).get("nameWithOwner") == pushed]
    at = [n for n in mine if n.get("headRefOid") == head]
    if len(at) == 1:
        return at[0]["number"], ""
    if at:
        return None, f"{len(at)} open PRs come from {branch} at this commit"
    if mine:
        return None, f"PR #{mine[0]['number']} from {branch} is not at your worktree's commit {head[:7]}: push it"
    return None, f"no open PR from branch {branch} of {pushed} was found on GitHub"


def gh_graphql(
    variables: dict[str, Any], cwd: str | None, repo: str | None, query: str = PR_QUERY
) -> dict[str, Any]:
    """One `gh api graphql` read of `query`; gh fills {owner} and {repo} from `repo`, else from the
    git remote of `cwd`, else from the GH_REPO this process has."""
    argv = ["gh", "api", "graphql", "-f", f"query={query}"]
    argv += ["-F", "owner={owner}", "-F", "name={repo}"]
    # -F types the number; -f keeps a cursor a plain string
    for k, v in variables.items():
        argv += ["-F" if isinstance(v, int) else "-f", f"{k}={v}"]
    env = {k: v for k, v in os.environ.items() if k != "GH_REPO" or not cwd}  # gh reads it before cwd
    env |= {"GH_REPO": repo} if repo else {}
    try:
        r = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            check=False,
            cwd=cwd,
            env=env,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as e:
        raise BoardError(f"cannot run gh: {e}")
    if r.returncode != 0:
        raise BoardError(
            f"gh could not read the PR: {(r.stderr or r.stdout).strip()[:300]}"
        )
    try:
        return json.loads(r.stdout)
    except ValueError:
        raise BoardError("gh answered with something that is not JSON")


def sized(path: str) -> bool:
    """Whether a changed file's lines count toward a PR's size: test files and lockfiles do not."""
    return not (TEST_PATH.search(path) or path.rsplit("/", 1)[-1] in LOCKFILES)


def pr_facts(pr: int, cwd: str | None, repo: str | None) -> dict[str, Any]:
    """Whether PR `pr` merged, its review rounds (the distinct commits its reviews landed on) and its
    changed lines outside tests and lockfiles, read page by page until both lists end."""
    if cwd is None and not (repo or os.environ.get("GH_REPO")):
        # gh would read the repo of whatever directory this runs in: a PR of the same number
        # there would be scored against this ticket
        raise BoardError(
            f"PR {pr}: the ticket's worktree is not on this machine; pass --repo OWNER/NAME "
            "or set GH_REPO"
        )
    heads: set[str] = set()
    files: dict[str, int] = {}
    cursors: dict[str, str] = {}
    while True:
        got = gh_graphql({"number": pr, **cursors}, cwd, repo)
        p = ((got.get("data") or {}).get("repository") or {}).get("pullRequest")
        if not p:
            raise BoardError(f"GitHub has no PR {pr} in that repo")
        heads |= {n["commit"]["oid"] for n in p["reviews"]["nodes"] if n.get("commit")}
        files |= {
            n["path"]: n["additions"] + n["deletions"] for n in p["files"]["nodes"]
        }
        more = False
        for key in ("reviews", "files"):
            info = p[key]["pageInfo"]
            cursors |= {key: info["endCursor"]} if info["endCursor"] else {}
            more = more or info["hasNextPage"]
        if not more:
            lines = sum(n for path, n in files.items() if sized(path))
            return {
                "merged": bool(p["merged"]),
                "rounds": len(heads),
                "lines": lines,
                "head": p.get("headRefOid"),
            }


def outcome_event(
    seat: str, t: dict[str, Any], pr: int, facts: dict[str, Any], parent: str | None
) -> dict[str, Any]:
    """The merged PR's facts, credited to the seat that put the ticket back and its model then."""
    return event(
        seat,
        "outcome",
        t["id"],
        text=f"PR {pr} merged: {plural(facts['rounds'], 'round')}, {facts['lines']} lines",
        pr=pr,
        rounds=facts["rounds"],
        lines=facts["lines"],
        followup_of=parent,
        for_seat=t["owner"],
        model=t["model"],
    )


def cmd_outcome(run: Path, args: argparse.Namespace) -> int:
    seat = seat_of(args, run)
    chief(seat, "records an outcome")
    repo = repo_of(args)
    tickets = fold(read_events(run)[0])
    t = put_back(ticket(tickets, args.id), "its outcome is recorded")
    pr = args.pr if args.pr is not None else t["pr"]
    if pr is None:
        raise BoardError(f"{t['id']} has no PR on the board: pass --pr N")
    parent = on_board(args.followup_of or t["followup_of"], tickets)
    if parent == t["id"]:
        raise BoardError(f"{t['id']} cannot follow itself up")
    attempt = (t["pr"], t["owner"], t["taken_at"])
    facts = pr_facts(int(pr), workdir(t), repo)  # outside the lock: GitHub may be slow
    if not facts["merged"]:
        raise Refused(f"PR {pr} is not merged; record its outcome once it merges")

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        t = put_back(ticket(tickets, args.id), "its outcome is recorded")
        if (t["pr"], t["owner"], t["taken_at"]) != attempt:
            raise Refused(
                f"{t['id']} changed while PR {pr} was read (now PR {t['pr']}, "
                f"{t['owner']}); run outcome again"
            )
        return [outcome_event(seat, t, int(pr), facts, parent)]

    change(run, build)
    got = fold(read_events(run)[0])[args.id]
    print(f"{args.id}: {got['grade']} ({got['reason']}), {facts['lines']} lines")
    return 0


def cmd_regression(run: Path, args: argparse.Namespace) -> int:
    seat = seat_of(args, run)
    evidence = one_line(args.evidence, "evidence")

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        t = ticket(tickets, args.id)
        if not t["outcome"]:
            raise Refused(
                f"{t['id']} has no merged outcome; a regression is recorded against merged work"
            )
        audit, chain = next_id(tickets), chain_of(t["id"], tickets)
        built = f" ({', '.join(chain)})" if chain else ""
        title = f"Audit {t['id']} and everything built on it{built}: {evidence}"[:200]
        return [
            event(
                seat, "regression", t["id"], text=f"regression: {evidence}", audit=audit
            ),
            event(seat, "add", audit, title=title, prio=0, **{"class": "hard"}),
        ]

    audit = change(run, build)[1]
    print(f"{args.id}: regression recorded; {audit['id']} audits it: {audit['title']}")
    return 0


def cmd_backfill(run: Path, args: argparse.Namespace) -> int:
    seat = seat_of(args, run)
    chief(seat, "backfills outcomes")
    repo = repo_of(args)
    found: dict[str, dict[str, Any]] = {}
    skipped: list[str] = []
    for t in fold(read_events(run)[0]).values():
        if t["state"] not in ("review", "done") or not t["owner"] or merged_pr(t):
            continue
        if t["pr"] is None:
            skipped.append(f"{t['id']} (no PR)")
            continue
        try:
            facts = pr_facts(int(t["pr"]), workdir(t), repo)
        except BoardError as e:
            skipped.append(f"{t['id']} (PR {t['pr']}: {e})")
            continue
        if facts["merged"]:
            found[t["id"]] = (int(t["pr"]), facts)
        else:
            skipped.append(f"{t['id']} (PR {t['pr']} not merged)")

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for tid, (pr, facts) in found.items():
            t = tickets[tid]
            if merged_pr(t) or t["state"] not in ("review", "done"):
                continue
            if t["pr"] is None or int(t["pr"]) != pr:
                skipped.append(f"{tid} (PR changed to {t['pr']} during the read)")
                continue
            out.append(outcome_event(seat, t, pr, facts, t["followup_of"]))
        return out

    new = change(run, build) if found else []
    rest = f"; skipped: {', '.join(skipped)}" if skipped else ""
    print(f"recorded {plural(len(new), 'outcome')}{rest}")
    return 0


def cmd_grade(run: Path, args: argparse.Namespace) -> int:
    seat = seat_of(args, run)
    text = one_line(args.note, "note")
    if text.upper() in GRADES:
        raise BoardError(
            "grades are computed from each merged PR (board.py outcome); grade takes a note"
        )
    if args.deduct:
        return deduct(run, seat, args, text)
    if args.for_seat:
        raise BoardError("--for goes with --deduct")

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        chief(seat, "grades")
        t = put_back(ticket(tickets, args.id), "note its grade")
        return [
            event(
                seat, "grade", t["id"], text=text, for_seat=t["owner"], model=t["model"]
            )
        ]

    change(run, build)
    print(f"{args.id}: noted ({text})")
    return 0


def deduct(run: Path, seat: str, args: argparse.Namespace, text: str) -> int:
    """`grade ID --deduct CODE EVENT`: a judged deduction from the rubric, charged to the seat that
    holds or last held the ticket (or --for, such as the orchestrator) and the model it ran."""
    code = args.deduct
    if code not in DEDUCTIONS:
        raise BoardError(f"{code!r} is not a deduction; one of: {', '.join(DEDUCTIONS)}")
    off = DEDUCTIONS[code]

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        chief(seat, "records deductions")
        t = ticket(tickets, args.id)
        who = args.for_seat or t["owner"]
        if not who:
            raise Refused(f"nobody has held {t['id']}: name the seat with --for")
        # the model of the attempt: the seat may have been restarted on another since
        model = t["models"][who] if who in t["models"] else roster(run).get(who, {}).get("model")
        return [
            event(
                seat,
                "deduct",
                t["id"],
                text=f"{code}: {text}",
                code=code,
                points=off,
                auto_f=off is None,
                for_seat=who,
                model=model,
            )
        ]

    change(run, build)
    print(f"{args.id}: {code} charged to {args.for_seat or 'its seat'} ({text})")
    return 0


def defect_classes(run: Path, tid: str) -> list[str]:
    """The defect classes recorded in this run, and on `tid` in any run, in order of first use: a
    finding never changes the number of a class already listed."""
    mine = store.store_for(run).run_id
    found = [e for e in read_events(run)[0] if e["op"] == "finding" and e.get("defect")]
    return list(dict.fromkeys(str(e["defect"]) for e in found if e["id"] == tid or ours(e, mine)))


def cmd_finding(run: Path, args: argparse.Namespace) -> int:
    """A valid review finding on a ticket, with the defect class the model named for it. The
    FINDINGS_STOP-th of one class stops the patching until a redesign ruling. The model picks a class
    from the list by number, or says why a new one differs, so one cause keeps one name."""
    t = ticket(tickets_now(run), args.id)
    known = defect_classes(run, args.id)
    if args.defect is None:
        for n, c in enumerate(known, 1):
            here = t["findings"].count(c)
            print(f"{n}. {c}" + (f" ({here} on {t['id']})" if here else ""))
        if not known:
            print("no defect classes in this run yet")
        print(f'board finding {t["id"]} <number>, or "<class>" --new "<why it is different>"')
        return 0
    seat = seat_of(args, run)
    if t["stop"]:
        raise Refused(stopped(t))
    defect = one_line(args.defect, "defect class", 120)
    why = one_line(args.new, "why") if args.new else None
    if defect.isdigit():
        if not 1 <= int(defect) <= len(known):
            raise BoardError(f"there is no class {defect}: `finding {t['id']}` lists them")
        defect = known[int(defect) - 1]
    elif known and defect not in known and not why:
        lines = "".join(f"\n  {n}. {c}" for n, c in enumerate(known, 1))
        raise Refused(
            f"{defect!r} is a new class: pick one of these by number, or add it with "
            f'--new "<why it is different>":{lines}'
        )

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        t = ticket(tickets, args.id)
        if t["stop"]:
            raise Refused(stopped(t))
        who = t["seat"] or t["owner"]  # whose work it is; None on a ticket nobody has held
        model = t["models"].get(who)
        return [
            event(seat, "finding", t["id"], text=f"finding: {defect}", defect=defect, why=why,
                  pr=t["pr"], for_seat=who, model=model)
        ]  # fmt: skip

    change(run, build)
    t = tickets_now(run)[args.id]
    n = t["findings"].count(defect)
    print(f"{args.id}: {plural(n, 'finding')} of {defect!r} since the last redesign")
    if t["stop"]:
        print(f"stop: {stopped(t)}")
    return 0


def cmd_round(run: Path, args: argparse.Namespace) -> int:
    """`round ID CAUSE TEXT`: a review round that just ended in another push, and why."""
    seat = seat_of(args, run)
    chief(seat, "records review rounds")
    text = one_line(args.text, "round")
    t = ticket(tickets_now(run), args.id)
    if t["pr"] is None:
        raise BoardError(f"{t['id']} has no PR on the board: `board.py note {t['id']} ... --pr N`")
    if not t["owner"]:
        raise Refused(f"nobody has held {t['id']}")
    pr, head, attempt = t["pr"], None, (t["pr"], t["owner"], t["taken_at"])
    try:
        head = pr_facts(int(pr), workdir(t), None)["head"]  # outside the lock: GitHub may be slow
    except BoardError as e:
        print(f"warning: recorded without PR {pr}'s head ({e})", file=sys.stderr)

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        t = ticket(tickets, args.id)
        if (t["pr"], t["owner"], t["taken_at"]) != attempt:
            raise Refused(
                f"{t['id']} changed while PR {pr} was read (now PR {t['pr']}, "
                f"{t['owner']}); run round again"
            )
        return [
            event(seat, "round", t["id"], text=f"round, {args.cause}: {text}", cause=args.cause,
                  pr=pr, head=head, for_seat=t["owner"], model=t["model"])
        ]  # fmt: skip

    change(run, build)
    t = tickets_now(run)[args.id]
    n = rounds_of(t, pr)
    print(f"{args.id}: PR {pr} is on round {n} ({causes(recorded(t, pr))})")
    return 0


def handoff_line(t: dict[str, Any]) -> str:
    h = t["handoff"]
    return f"{local(h['ts'])} {h['by']}: {h['text']}"


def cmd_handoff(run: Path, args: argparse.Namespace) -> int:
    """`handoff ID TEXT` records a ticket's handoff; `handoff` alone prints the text for the
    project's issue; `handoff --seat SEAT` prints that seat's history in this run."""
    if args.id is None:
        print(seat_history(run, args.of) if args.of else pick_up_here(run))
        return 0
    if args.of:
        args.seat = args.of
    seat = seat_of(args, run)
    text = one_line(args.text, "handoff")

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        ticket(tickets, args.id)
        return [event(seat, "handoff", args.id, text=text)]

    change(run, build)
    print(f"{args.id}: handed off ({text})")
    return 0


def seat_history(run: Path, seat: str) -> str:
    """What `seat` did, and what was recorded about its work, in this run."""
    mine = store.store_for(run).run_id
    rows = [
        f"- {local(e['ts'])} {e['id']}: {e.get('text') or OP_TEXT[e['op']]}"
        for e in read_events(run)[0]
        if ours(e, mine) and seat in (e.get("by"), e.get("for_seat"), e.get("to"))
    ]
    return "\n".join(rows) or f"{seat} has no history in this run"


def pick_up_here(run: Path) -> str:
    """The text of the run's "Pick up here" issue: every open ticket with its last handoff, what
    waits on the person, what went wrong (deductions, regressions, defect reopens, holds, and each
    seat's checker mistakes not struck), and the started tickets with no handoff."""
    events, _ = read_events(run)
    tickets = fold(events)
    mine = store.store_for(run).run_id
    open_ = sorted(
        (t for t in tickets.values() if t["state"] != "done"), key=lambda t: (t["prio"], t["order"])
    )
    started = [t for t in open_ if t["owner"] or t["state"] != "open"]
    out = [f"# Pick up here: {run.name}", "", "## Open"]
    for t in started:
        pr = f", PR {t['pr']}" if t["pr"] else ""
        out.append(f"- **{t['id']}** {t['title']}: {t['state']}, {t['seat'] or t['owner'] or 'nobody'}{pr}")
        if t["handoff"]:
            out.append(f"  - {handoff_line(t)}")
    out += [] if started else ["(none)"]
    later = [t for t in open_ if t not in started]
    out += ["", "## Not started"] + ([f"- **{t['id']}** {t['title']}" for t in later] or ["(none)"])
    asks = [
        f"- **{t['id']}** {t['last']['text']}" + (f" (needs: {t['asks_for']})" if t.get("asks_for") else "")
        for t in open_
        if t["state"] == "waiting"
    ]
    out += ["", f"## Needs {human.name()}"] + (asks or ["(none)"])
    wrong = [
        f"- {e['id']}: {e.get('text')}"
        for e in events
        if ours(e, mine)
        and (e["op"] in ("deduct", "regression") or (e["op"] == "reopen" and e.get("cause") == "defect"))
    ]
    wrong += [f"- {e.get('for_seat')} was held: {e.get('text')}" for e in events if e["op"] == "hold" and ours(e, mine)]
    called: dict[str, list[dict[str, Any]]] = {}
    for m in mistakes(run, events):  # the struck ones are left out
        called.setdefault(str(m["for_seat"]), []).append(m)
    for seat, ms in called.items():
        kinds = ", ".join(f"{k} x{n}" for k, n in Counter(m["kind"] for m in ms).items())
        open_n = ", ".join(str(m["n"]) for m in ms if not m["answer"]) or "none"
        wrong.append(f"- {seat}: {plural(len(ms), 'checker mistake')} ({kinds}); unanswered: {open_n}")
    out += ["", "## What went wrong"] + (wrong or ["(nothing recorded)"])
    out += ["", "## Not verified", "(the orchestrator's: what nobody has run)"]
    bare = [t["id"] for t in started if not t["handoff"]]
    out += ["", f"No handoff yet: {', '.join(bare)}" if bare else "Every started ticket has a handoff."]
    return "\n".join(out)


def pr_state(run: Path, t: dict[str, Any]) -> str | None:
    """GitHub's state of ticket `t`'s PR (OPEN, CLOSED or MERGED), or None when it cannot be read.
    The repo is the one the ticket names (a fork's worktree still opens its PR there, as branch_pr
    reads it), else its worktree's, else the run's home for a ticket that never named one; a named
    worktree that is gone leaves the repo unknown (the PR may be in another repo), and with none
    known gh would read whatever repo the caller stands in, so both are unreadable."""
    repo = t["repo"] or None
    if t["worktree"] and not workdir(t) and not repo:
        return None
    home = str(roster_file(run).get("dir") or "")
    cwd = workdir(t) or (home if home and Path(home).is_dir() else None)
    if cwd is None and not repo and not os.environ.get("GH_REPO"):
        return None
    try:
        got = gh_graphql({"number": int(t["pr"])}, cwd, repo, PR_NOW)
    except (BoardError, ValueError):
        return None
    p = ((got.get("data") or {}).get("repository") or {}).get("pullRequest")
    return p.get("state") if p else None


def run_attempts(events: list[dict[str, Any]], run_id: str | None) -> tuple[set[str], set[str]]:
    """The ids of this run's tickets (their newest pick-up was in this run: an earlier run's are
    not this team's), and of those whose handoff covers the latest attempt (written after the
    ticket was last taken, resumed or reopened, by event order, as times are kept only to the second, and
    in this run: an earlier run's handoff describes that run's work)."""
    picked: dict[str, dict[str, Any]] = {}
    taken: dict[str, int] = {}
    handed: dict[str, int] = {}
    for i, e in enumerate(events):
        tid = str(e["id"])
        if e["op"] in GIVEN:
            picked[tid] = e
        if e["op"] in ("take", "reassign", "reopen", "resume"):
            taken[tid] = i
        elif e["op"] == "handoff" and ours(e, run_id):
            handed[tid] = i
    mine = {tid for tid, e in picked.items() if ours(e, run_id)}
    return mine, {tid for tid, i in handed.items() if i > taken.get(tid, -1)}


def left_open(run: Path, events: list[dict[str, Any]]) -> list[str]:
    """What stops the team from ending, one line each, among this run's tickets: an unmerged PR on
    a ticket not done (unless it is not taken and its latest attempt is handed off: the next run
    carries it on), a done ticket whose PR GitHub still shows open (or cannot show) or merged
    with no outcome (one a seat put back: one nobody took has no attempt to grade), a ticket
    still taken, and a started ticket that is neither done nor merged and has no handoff for its
    latest attempt. A ticket reopened after its merge is not merged work: only one in review with
    its PR merged is."""
    mine, handed = run_attempts(events, store.store_for(run).run_id)
    tickets = fold(events)
    out = []
    for t in sorted((tickets[tid] for tid in mine if tid in tickets), key=lambda t: t["order"]):
        if t["state"] == "done":
            # only a PR closed unmerged needs no outcome; a merged one is graded by `board outcome`,
            # unless no seat ever took the ticket (one split off the ticket a seat held): no attempt
            # to grade, so its merge is enough
            ended = ("CLOSED", "MERGED") if not t["owner"] else ("CLOSED",)
            if t["pr"] and not merged_pr(t) and (state := pr_state(run, t)) not in ended:
                why = {
                    "OPEN": "is still open though the ticket is done: close it or merge it",
                    "MERGED": f"merged with no outcome recorded: `board outcome {t['id']}`",
                }.get(str(state), "could not be read from GitHub though the ticket is done")
                out.append(f"PR {t['pr']} ({t['id']}) {why}")
            continue
        # an open PR whose latest attempt is handed off, and not taken, is carried over to the next run
        carried = t["id"] in handed and t["state"] != "taken"
        if t["pr"] and not merged_pr(t) and not carried:
            out.append(
                f"PR {t['pr']} ({t['id']}) has no merge recorded: once it merges, `board outcome {t['id']}` "
                f"(merging alone does not clear it); or close the PR and `board done {t['id']}`"
            )
        elif t["state"] == "taken":
            out.append(f"{t['id']} is taken by {t['seat']}: put it back, drop it or block it")
        merged = t["state"] == "review" and merged_pr(t)
        if (t["owner"] or t["state"] != "open") and t["id"] not in handed and not merged:
            out.append(f"{t['id']} has no handoff: `board handoff {t['id']} '<state; what is left; next step>'`")
    return out


def ended_marker(run: Path) -> Path:
    """Written by `left --end` once nothing is left; while it exists, this run's board takes no
    change. It lives in the run folder: a team's runs share the board lock, not their end."""
    return run / "ended"


def cmd_left(run: Path, args: argparse.Namespace) -> int:
    """`left`: what stops the team from ending, and exit 1 while anything does. A record it cannot
    read may hold a ticket in flight, so any unreadable record refuses too. With --end, the check
    holds the board lock and, when nothing is left, closes the board to changes in the same hold,
    so no seat can start work between the check and the team's end. --resume opens it again, for
    when the team could not be ended after all. Both are the orchestrator's or the person's, and
    --end refuses a board already closed, so a second `team done` stops before it closes anything
    and its reopen can only undo its own close."""
    if not run.is_dir() or not (run / "agents.json").exists() and not (run / "store.json").exists():
        raise BoardError(f"run folder {run} is missing or holds no run, so what is left is unknown")
    if args.end or args.resume:
        chief(seat_of(args, run), "end the board or open it again")
    if args.resume:
        with locked(run):
            ended_marker(run).unlink(missing_ok=True)
        print("the board takes changes again")
        return 0

    def check() -> int:
        events, bad = read_events(run)
        if bad:
            raise BoardError(f"{plural(bad, 'board record')} could not be read, so what is left is unknown")
        left = left_open(run, events)
        print("\n".join(f"- {x}" for x in left) if left else "nothing left: the team can end")
        return 1 if left else 0

    if not args.end:
        return check()
    with locked(run):
        if ended_marker(run).exists():
            raise BoardError("the board is already closed (another `team done`?); `board left --resume` opens it")
        code = check()
        if code == 0:
            ended_marker(run).write_text(now() + "\n")
        return code


def cmd_ruling(run: Path, args: argparse.Namespace) -> int:
    """`ruling ID redesign TEXT`: the orchestrator's redesign ruling, which ends the stop."""
    seat = seat_of(args, run)
    text = one_line(args.text, "ruling")

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        chief(seat, "records rulings")
        t = ticket(tickets, args.id)
        return [event(seat, "ruling", t["id"], text=f"{args.kind}: {text}", kind=args.kind)]

    change(run, build)
    print(f"{args.id}: {args.kind} ruling recorded; the findings count starts again")
    return 0


def cmd_reassign(run: Path, args: argparse.Namespace) -> int:
    """`reassign ID SEAT WHY`: a chief moves an open, taken or in-review ticket to another seat, with
    its branch and PR. The seat that held it, or put it in review, scores an F for the attempt, as a
    drop taken over by another seat does. An open ticket gets the checks `take` makes: its `needs`
    done, its outside PRs merged (--outside-merged), and no PR that comes before it."""
    seat = seat_of(args, run)
    why = one_line(args.why, "why")
    agents = roster(run)
    if agents and args.to not in agents:
        raise BoardError(f"{args.to!r} is not a seat of this run")
    chief(seat, "reassigns tickets")
    now = tickets_now(run).get(args.id)
    if now and now["state"] == "open":
        before_take(run, args.to, now)

    def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        t = ticket(tickets, args.id)
        what = "merged" if t["state"] == "review" and merged_pr(t) else t["state"]
        if what not in ("open", "taken", "review"):
            raise Refused(f"{t['id']} is {what}; reassign an open, taken or in-review ticket")
        if t["state"] == "review" and t["owner"] == args.to:
            raise Refused(f"{t['id']} is {args.to}'s, in review: it fixes findings without a reassign")
        if t["seat"] == args.to:
            raise Refused(f"{args.to} already holds {t['id']}")
        if t["state"] == "open":  # starting it, so the checks `take` makes
            can_start(t, tickets)
            if t["waits_on"] and not args.outside_merged:
                raise Refused(
                    f"{t['id']} needs outside PR {', '.join(t['waits_on'])}: check it merged "
                    f"(gh pr view), then reassign with --outside-merged"
                )
        held = [x["id"] for x in tickets.values() if x["state"] == "taken" and x["seat"] == args.to]
        if held:
            raise Refused(f"{args.to} holds {held[0]}: it puts that back first")
        why_not = above(run, args.to, t)
        if why_not:
            raise Refused(why_not)
        model = agents.get(args.to, {}).get("model")
        return [event(seat, "reassign", t["id"], text=f"to {args.to}: {why}", to=args.to, model=model)]

    change(run, build)
    print(f"{args.id}: reassigned to {args.to}")
    return 0


def cmd_size(run: Path, args: argparse.Namespace) -> int:
    """A ticket's changed lines outside tests and lockfiles, from its worktree against the merge
    base with --base (or --lines, a planned count at Stop 1), checked against max_pr_lines."""
    limit = team_settings(run).get("max_pr_lines")
    tickets = tickets_now(run)
    t = ticket(tickets, args.id)
    if args.lines is not None:
        lines, what = args.lines, "planned"
    else:
        wt = workdir(t)
        if not wt:
            raise BoardError(f"{t['id']} has no worktree on this machine; pass --lines N")
        base = default_base(wt, t) if args.base is None else args.base
        out = git(wt, "diff", "--numstat", "--merge-base", base)
        if out is None:
            raise BoardError(f"git could not diff {wt} against {base}")
        lines = 0
        for row in out.splitlines():
            added, deleted, path = (row.split("\t", 2) + ["", ""])[:3]
            if added.isdigit() and deleted.isdigit() and sized(path):
                lines += int(added) + int(deleted)
        what = "changed"
    line = f"{t['id']}: {lines} {what} lines outside tests and lockfiles"
    if not isinstance(limit, int):
        print(f"{line}; team.toml sets no max_pr_lines")
        return 0
    if lines > limit:
        raise Refused(f"{line}, over max_pr_lines {limit}: split the spec before building on")
    print(f"{line}; max_pr_lines {limit}")
    return 0


def suites_part(fields: str = "") -> str:
    """A commit's check suites: one per workflow run of an app, one in all for an app with no
    workflows; `fields` adds to each suite."""
    return (
        " checkSuites(first: 100, after: $suites) { nodes { conclusion app { slug }"
        " matchingPullRequests(first: 100) { nodes { number } }"
        " workflowRun { workflow { databaseId name } }" + fields + " } pageInfo { hasNextPage endCursor } }"
    )


SUITES = suites_part()
# a suite's check runs: the state each run reports itself (an app with no run has a suite, no runs)
RUNS = " checkRuns(first: 100) { nodes { id name status conclusion title } pageInfo { hasNextPage } }"
SUITES_QUERY = (  # one line: gh passes it as a field
    "query($owner: String!, $name: String!, $oid: GitObjectID!, $suites: String) {"
    " repository(owner: $owner, name: $name) { object(oid: $oid) { ... on Commit {"
    + SUITES
    + " } } } }"
)
READY_QUERY = (  # one line: gh passes it as a field
    "query($owner: String!, $name: String!, $number: Int!, $threads: String, $reviews: String,"
    " $comments: String, $suites: String, $contexts: String) {"
    " repository(owner: $owner, name: $name) { nameWithOwner"
    " defaultBranchRef { name target { ... on Commit { oid statusCheckRollup { state }"
    " checkSuites(first: 100) { nodes { status workflowRun { databaseId } } } } } }"
    " pullRequest(number: $number) { number state headRefOid baseRefName mergeable reviewDecision"
    " commits(last: 1) { nodes { commit { oid statusCheckRollup { state"
    " contexts(first: 100, after: $contexts) { nodes { __typename"
    " ... on CheckRun { id name status conclusion checkSuite { workflowRun { workflow { name } } } }"
    " ... on StatusContext { context state } } pageInfo { hasNextPage endCursor } } }"
    + suites_part(RUNS)
    + " } } }"
    " reviews(first: 100, after: $reviews) { nodes { author { login __typename } commit { oid } }"
    " pageInfo { hasNextPage endCursor } }"
    " comments(first: 100, after: $comments) { nodes { author { login __typename } body }"
    " pageInfo { hasNextPage endCursor } }"
    " reviewThreads(first: 100, after: $threads) { nodes { isResolved }"
    " pageInfo { hasNextPage endCursor } } } } }"
)
# the machine-readable state a review bot keeps in its summary comment:
# {"<review>": {"commit_sha": ..., "status": "completed" | "running" | ...}, ...}
REVIEW_STATE = "codex-review-state:v1"


def ready_page(variables: dict[str, Any], cwd: str | None, repo: str | None) -> dict[str, Any]:
    """One `gh api graphql` read of READY_QUERY."""
    return gh_graphql(variables, cwd, repo, query=READY_QUERY)


def suites_page(variables: dict[str, Any], cwd: str | None, repo: str | None) -> dict[str, Any]:
    """One `gh api graphql` read of SUITES_QUERY."""
    return gh_graphql(variables, cwd, repo, query=SUITES_QUERY)


def commit_suites(oid: str, cwd: str | None, repo: str | None) -> list[dict[str, Any]]:
    """Every check suite of commit `oid`, read to the last page; none when GitHub cannot read it."""
    suites: list[dict[str, Any]] = []
    cursor: dict[str, str] = {}
    while True:
        got = suites_page({"oid": oid, **cursor}, cwd, repo)
        commit = ((got.get("data") or {}).get("repository") or {}).get("object") or {}
        found = commit.get("checkSuites") or {}
        suites += found.get("nodes") or []
        info = found.get("pageInfo") or {}
        if not info.get("hasNextPage"):
            return suites
        cursor = {"suites": info["endCursor"]}


def review_state(body: str) -> dict[str, Any] | None:
    """The review state a bot's summary comment carries, None when it carries none."""
    at = body.find(REVIEW_STATE)
    if at < 0:
        return None
    try:
        got, _ = json.JSONDecoder().raw_decode(body[at + len(REVIEW_STATE) :].lstrip())
    except ValueError:
        return None
    return got if isinstance(got, dict) else None


def of_pr(suites: list[dict[str, Any]], number: int) -> list[dict[str, Any]]:
    """The check suites GitHub matches to PR `number`: a commit's suites are shared by every PR
    whose branch ends there, and a run for another PR is no evidence about this one."""

    def matched(s: dict[str, Any]) -> list[Any]:
        return [m.get("number") for m in (s.get("matchingPullRequests") or {}).get("nodes") or []]

    return [s for s in suites if number in matched(s)]


def app_suites(suites: list[dict[str, Any]], bot: str) -> list[dict[str, Any]]:
    """The check suites of the app a bot posts as: a bot's login is its app's slug."""
    return [s for s in suites if (s.get("app") or {}).get("slug") == bot]


def workflow_ids(suites: list[dict[str, Any]], keep: Callable[[str | None], bool]) -> set[Any]:
    """The workflows, by id, with a suite whose conclusion `keep` accepts; an app with no
    workflows has one, None."""
    return {
        ((s.get("workflowRun") or {}).get("workflow") or {}).get("databaseId")
        for s in suites
        if keep(s.get("conclusion"))
    }


def passed(suites: list[dict[str, Any]]) -> set[Any]:
    """The workflows whose suite ended SUCCESS."""
    return workflow_ids(suites, lambda c: c == "SUCCESS")


def ran(suites: list[dict[str, Any]]) -> set[Any]:
    """The workflows that ran at all: a suite that ended any way but SKIPPED."""
    return workflow_ids(suites, lambda c: c != "SKIPPED")


def clean_pass(
    bot: str,
    then: str | None,
    head: list[dict[str, Any]],
    suites_at: Callable[[str], list[dict[str, Any]]],
) -> str | None:
    """Why a bot with no review on the head has still not reviewed it, None when its runs say it
    has: a bot that finds nothing leaves no review, only runs. A check suite belongs to one commit,
    so the head's own suites are runs on the head. Every suite of the bot's app there succeeded or
    was skipped (a run still going has no conclusion yet), and every workflow of that app that ran
    on `then`, the commit the bot last reviewed, succeeded here too: its review workflow may have
    failed there, and must not be allowed to go missing. Nothing readable on `then` is no pass."""
    mine = app_suites(head, bot)
    if not mine:
        return "no run of it at the head"
    if any(s.get("conclusion") not in ("SUCCESS", "SKIPPED") for s in mine):
        return "a run of it at the head is unfinished or failed"
    if not then:
        return "its last review names no commit"
    before = ran(app_suites(suites_at(then), bot))
    if not before:
        return f"no run of it on {then[:8]}, the commit it last reviewed"
    if not before <= passed(mine):
        return f"a workflow that ran on {then[:8]} did not pass at the head"
    return None


def runs_of(suites: list[dict[str, Any]]) -> tuple[list[tuple[str, dict[str, Any]]], set[str]]:
    """Every check run of `suites` with its app's slug, and the apps whose run list is incomplete
    (more runs in one suite than one read returns)."""
    runs: list[tuple[str, dict[str, Any]]] = []
    cut: set[str] = set()
    for s in suites:
        app = (s.get("app") or {}).get("slug") or "unknown"
        found = s.get("checkRuns") or {}
        runs += [(app, r) for r in found.get("nodes") or []]
        if (found.get("pageInfo") or {}).get("hasNextPage"):
            cut.add(app)
    return runs, cut


def newest_line(pr: dict[str, Any], bot: str) -> str:
    """The first line of `bot`'s newest comment on the PR, without HTML comments and alert markers."""
    for c in reversed((pr.get("comments") or {}).get("nodes") or []):
        if (c.get("author") or {}).get("login") == bot:
            body = re.sub(r"<!--.*?-->", "", str(c.get("body") or ""), flags=re.S)
            for line in body.splitlines():
                line = line.lstrip("> #*").strip()
                if line and not line.startswith("[!"):
                    return line
    return "no comment"


NO_REVIEWER = "no review bot has reported on it"


def unreviewed(
    pr: dict[str, Any], suites_at: Callable[[str], list[dict[str, Any]]],
    without: frozenset[str] = frozenset(),
) -> tuple[list[str], dict[str, str]]:
    """Why the PR's head is not reviewed yet, one reason per review bot, and the bots that did not
    review it ({bot: why}) without holding it up. The reviewers are the bots that left a review or
    a summary comment with a review state. A bot's summary state decides for it: every review it
    lists must be completed at the head. A bot with no summary state needs a review on the head
    commit, or a clean pass of its runs there (`clean_pass`, which reads the suites of the commit
    it last reviewed through `suites_at`). If its check runs there all ended skipped or neutral
    it did not review, which waiting cannot change, and its runs' own titles say why: that holds
    nothing up while another bot did review the head, and when none did each such bot is a reason,
    so a head nobody reviewed is never ready on its own. A run list cut off by the read's page
    size cannot show that every run ended, so it is never taken as a decline. A check run still
    queued or going at the head is a reason whoever owns it, a reviewer that has posted or not.
    No reviewer at all is a reason too: an empty thread list is not a finished review."""
    head = pr["headRefOid"]
    number = pr["number"]
    suites = of_pr((pr.get("checkSuites") or {}).get("nodes") or [], number)  # the head's own
    runs, cut = runs_of(suites)
    going = [
        (app, f"{app} {r['name']} is {str(r.get('status')).lower()}")
        for app, r in runs
        if r.get("status") != "COMPLETED"
    ]
    declined: dict[str, str] = {}

    def earlier(oid: str) -> list[dict[str, Any]]:
        return of_pr(suites_at(oid), number)

    bots: set[str] = set()
    at_head: set[str] = set()
    last: dict[str, str | None] = {}  # bot -> the commit of its last review
    states: dict[str, dict[str, Any]] = {}
    for r in (pr.get("reviews") or {}).get("nodes") or []:
        a = r.get("author") or {}
        if a.get("__typename") == "Bot":
            bots.add(a["login"])
            last[a["login"]] = (r.get("commit") or {}).get("oid")
            if last[a["login"]] == head:
                at_head.add(a["login"])
    for c in (pr.get("comments") or {}).get("nodes") or []:
        a = c.get("author") or {}
        state = review_state(str(c.get("body") or "")) if a.get("__typename") == "Bot" else None
        if state is not None:
            bots.add(a["login"])
            states[a["login"]] = state
    why = [] if bots or without else [NO_REVIEWER]
    reviewed: set[str] = set()  # the bots that did review the head
    for bot in sorted(bots - without):
        mine = [r for app, r in runs if app == bot]
        if bot in states:
            open_ = [
                name
                for name, v in states[bot].items()
                if isinstance(v, dict)
                and v.get("status")
                and (v.get("status") != "completed" or v.get("commit_sha") != head)
            ]
            if open_:
                why.append(f"{bot} has not finished its {', '.join(open_)} at the head")
            else:
                reviewed.add(bot)
        elif bot in at_head:
            reviewed.add(bot)
        else:
            ended = (
                bool(mine)
                and bot not in cut
                and all(
                    r.get("status") == "COMPLETED" and r.get("conclusion") in ("NEUTRAL", "SKIPPED")
                    for r in mine
                )
            )
            if ended:
                declined[bot] = ", ".join(sorted({str(r.get("title") or r["name"]) for r in mine}))
            elif not any(app == bot for app, _ in going):  # a run still going is listed below
                gap = clean_pass(bot, last.get(bot), suites, earlier)
                if gap:
                    why.append(f"{bot} has not reviewed the head: {gap}")
                else:
                    reviewed.add(bot)
    if not reviewed:
        why += [f"{bot} did not review: {title}" for bot, title in declined.items()]
        declined = {}
    why += dict.fromkeys(line for _, line in going)  # one line for runs that share a name
    return why, declined


def rollup(commit: dict[str, Any] | None) -> str:
    """A commit's combined check state, `none` when it has no checks."""
    return str(((commit or {}).get("statusCheckRollup") or {}).get("state") or "none")


def whole_pr(
    number: int, cwd: str | None, repo: str | None
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """READY_QUERY's repository, PR `number` in it, and the PR's last commit. The PR's threads, reviews,
    comments and check suites are read to the last page: a bot whose summary sits past comment 100
    still counts."""
    paged = {
        "reviewThreads": "threads",
        "reviews": "reviews",
        "comments": "comments",
        "checkSuites": "suites",
        "contexts": "contexts",
    }
    seen: dict[str, list[dict[str, Any]]] = {k: [] for k in paged}
    cursors: dict[str, str] = {}
    left = set(paged)
    seen_head = None
    while left:
        got = ready_page({"number": number, **cursors}, cwd, repo)
        r = (got.get("data") or {}).get("repository") or {}
        p = r.get("pullRequest")
        if not p:
            raise BoardError(f"GitHub has no PR {number} in that repo")
        if seen_head not in (None, p["headRefOid"]):  # the pages must all describe one head
            raise BoardError(f"PR {number}: the head moved while reading; run it again")
        seen_head = p["headRefOid"]
        nodes = p["commits"]["nodes"]
        tip = nodes[0]["commit"] if nodes else {}  # the suites hang off the PR's last commit
        no_suites = {"nodes": [], "pageInfo": {"hasNextPage": False}}
        lists = p | {"checkSuites": tip.get("checkSuites") or no_suites,
                     "contexts": (tip.get("statusCheckRollup") or {}).get("contexts") or no_suites}
        for k in sorted(left):  # a list already read to its end is not counted again
            seen[k] += lists[k]["nodes"]
            info = lists[k]["pageInfo"]
            if info["hasNextPage"]:
                cursors[paged[k]] = info["endCursor"]
            else:
                left.discard(k)
    p = p | {k: {"nodes": v} for k, v in seen.items()}
    tip = tip | {"contexts": seen["contexts"]}
    if tip.get("oid") != p["headRefOid"]:  # another commit's suites prove nothing about the head
        p["checkSuites"] = {"nodes": []}
        tip["contexts"] = []
    return r, p, tip


def check_name(context: dict[str, Any]) -> str:
    """The workflow name for an Actions check, otherwise the check or status name."""
    suite = context.get("checkSuite") or {}
    workflow = ((suite.get("workflowRun") or {}).get("workflow") or {}).get("name")
    return str(workflow or context.get("name") or context.get("context") or "")


def nonblocking_check(context: dict[str, Any], repo: str, names: set[str]) -> bool:
    """A listed check is nonblocking only after it failed or errored."""
    failed = (context.get("status") == "COMPLETED" and context.get("conclusion") in ("FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE")) or context.get("state") in ("FAILURE", "ERROR")
    return failed and f"{repo.lower()}:{check_name(context)}" in names


def ready_checks(tip: dict[str, Any], repo: str, names: set[str], skipped: set[str]) -> tuple[bool, list[str]]:
    """Whether the head rollup blocks after configured checks are named, and their states."""
    state = rollup(tip)
    contexts = tip.get("contexts") or []
    named = []
    blockers = []
    for c in contexts:
        kind = c.get("__typename")
        if kind == "CheckRun":
            status = str(c.get("status") or "")
            if state == "PENDING" and c.get("id") in skipped and pending_review(c):
                named.append(f"{check_name(c)}: {status.lower()}")
                continue
            result = str(c.get("conclusion") or status).lower()
            bad = status != "COMPLETED" or c.get("conclusion") not in ("SUCCESS", "NEUTRAL", "SKIPPED")
        elif kind == "StatusContext":
            result = str(c.get("state") or "unknown").lower()
            bad = c.get("state") != "SUCCESS"
        else:
            result, bad = "unknown", True
        if bad and nonblocking_check(c, repo, names):
            named.append(f"{check_name(c)}: {result}")
        elif bad:
            blockers.append(c)
    # A bad rollup without an identified excluded context must keep its old behavior.
    blocked = state not in ("SUCCESS", "none") and (not named or bool(blockers))
    return blocked, named


def pending_review(run: dict[str, Any]) -> bool:
    """A shared app can also own unrelated CI jobs in the very same suite."""
    return run["status"] in (
        "QUEUED",
        "IN_PROGRESS",
        "PENDING",
        "WAITING",
        "REQUESTED",
    ) and bool(
        re.fullmatch(r"(?:(?:code|security)[ _-])?review", run["name"], re.IGNORECASE)
    )


def ready_suites(
    pr: dict[str, Any], repo: str, names: set[str], without: frozenset[str]
) -> tuple[dict[str, Any], set[str], frozenset[str]]:
    """Apply overrides to this PR's suites and identify the same runs in the rollup.
    Only a bot that actually posted can stand in for a missing reviewer."""
    bots = {
        a["login"]
        for k in ("reviews", "comments")
        for n in pr[k]["nodes"]
        if (a := n.get("author") or {}).get("__typename") == "Bot"
    }
    waiting, skipped = set(), set()
    suites = []
    for suite in of_pr((pr.get("checkSuites") or {}).get("nodes") or [], pr["number"]):
        found = suite.get("checkRuns") or {}
        app = (suite.get("app") or {}).get("slug")
        runs = []
        for r in found.get("nodes") or []:
            if nonblocking_check(r | {"checkSuite": suite}, repo, names):
                continue
            if app and pending_review(r):
                waiting.add(app)
                if app in without:
                    if r.get("id"):
                        skipped.add(r["id"])
                    continue
            runs.append(r)
        suites.append(suite | {"checkRuns": found | {"nodes": runs}})
    unknown = sorted(without - bots - waiting)
    if unknown:
        raise Refused(
            f"--without {', '.join(unknown)}: not a bot that reviewed, commented or is pending on PR {pr['number']}"
            f" (those that did: {', '.join(sorted(bots | waiting)) or 'none'})"
        )
    return pr | {"checkSuites": {"nodes": suites}}, skipped, without & bots


def codex_pending(pending: list[str], pr: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Name failed Codex connector reviews at the head; keep unfinished reviews blocking."""
    bot = "chatgpt-codex-connector"
    prefix = f"{bot} has not finished its "
    suffix = " at the head"
    states = {}
    for comment in (pr.get("comments") or {}).get("nodes") or []:
        if (comment.get("author") or {}).get("login") == bot:
            state = review_state(str(comment.get("body") or ""))
            if state is not None:
                states = state
    keep, named = [], []
    for line in pending:
        if line.startswith(prefix) and line.endswith(suffix):
            reviews = line[len(prefix):-len(suffix)].split(", ")
            exempt = [name for name in reviews if name in ("code_review", "security_review")
                      and states[name].get("commit_sha") == pr["headRefOid"]
                      and str(states[name].get("status")).lower() in ("failed", "error", "errored")]
            other = [name for name in reviews if name not in exempt]
            named.extend(f"{bot} {name}: {states[name].get('status')} ({states[name].get('commit_sha')})" for name in exempt)
            if other:
                keep.append(prefix + ", ".join(other) + suffix)
        else:
            keep.append(line)
    return keep, named


def cmd_ready(run: Path, args: argparse.Namespace) -> int:
    """The facts a ready claim rests on, read from GitHub: the PR's head, its unresolved review
    threads, whether every review bot finished at the head (`unreviewed`, from its reviews,
    comments and check runs), whether it conflicts with its base, its checks at the head, and the
    default branch's checks. Threads, reviews, comments and suites are read to their last page.
    `--without BOT`, repeatable, is the explicit override for a bot you judge cannot review: it
    clears the reason of each bot it names (and "no review bot has reported on it" when it names
    a bot that only commented), the output names it with its newest comment's first line, and
    its open threads still count. Exit 1 when
    any of them says it is not ready, or the PR's ticket is held by the defect-class stop or by an
    unfinished regression audit."""
    tickets = tickets_now(run)
    t = next((x for x in tickets.values() if str(x["pr"]) == str(args.pr)), None)
    if t and t["stop"]:
        raise Refused(stopped(t))
    if t and t["held_by"]:
        raise Refused(
            f"{t['id']} is held by regression audit {t['held_by']}: its PR merges after that audit is done"
        )
    by = args.seat or os.environ.get("TEAM_SEAT") or "orchestrator"  # `board --seat S ready N`
    if t:
        must_have_run(run, by, t, args.pr)
    repo = repo_of(args)
    cwd = workdir(t) if t else None
    if cwd is None and not (repo or os.environ.get("GH_REPO")):
        raise BoardError(f"PR {args.pr}: pass --repo OWNER/NAME or set GH_REPO")
    r, p, tip = whole_pr(args.pr, cwd, repo)
    here = str(r.get("nameWithOwner") or "").lower()
    raw_names = team_settings(run).get("nonblocking_checks", [])
    names = set()
    if isinstance(raw_names, list):
        for entry in raw_names:
            if isinstance(entry, str) and ":" in entry:
                owner_repo, check = entry.split(":", 1)
                names.add(f"{owner_repo.lower()}:{check}")
    unresolved = sum(not n["isResolved"] for n in p["reviewThreads"]["nodes"])
    checks = rollup(tip)
    base = r.get("defaultBranchRef") or {}
    main_state = rollup(base.get("target"))
    view, skipped, without = ready_suites(p, here, names, frozenset(args.without))
    pending, declined = unreviewed(view, lambda oid: commit_suites(oid, cwd, repo), without)
    pending, named = codex_pending(pending, p)
    blocked_checks, named_checks = ready_checks(tip, here, names, skipped)
    named += named_checks
    print(f"PR {args.pr} ({p['state'].lower()}), head {p['headRefOid']}")
    base_ref = p.get("baseRefName") or "its base"
    merges = str(p.get("mergeable") or "UNKNOWN")
    print(f"  unresolved review threads: {unresolved}")
    print(f"  reviews at the head: {'; '.join(pending) or ('no other review blockers' if named else 'every review bot finished')}")
    if named:
        print(f"  named, not blocking: {'; '.join(named)}")
    if declined:
        print(f"  did not review: {'; '.join(f'{k}: {v}' for k, v in declined.items())}")
    for bot in args.without:  # its open threads still count above
        print(f"  not waited on: {bot}, {newest_line(p, bot)}")
    print(f"  merges into {base_ref}: {merges.lower()}")
    print(f"  checks at the head: {checks.lower()}")
    print(f"  {base.get('name') or 'default branch'}: {main_state.lower()}")
    if main_state == "PENDING":
        suites = ((base.get("target") or {}).get("checkSuites") or {}).get("nodes") or []
        going = [(s.get("workflowRun") or {}).get("databaseId") for s in suites if s.get("status") != "COMPLETED"]
        for number in dict.fromkeys(filter(None, going)):
            print(f"  wait for it: team wake {number} --repo {here}")
    if t:
        print(f"  ticket {t['id']}: {plural(len(t['findings']), 'finding')} since the last redesign")
        if t["ran"]:
            print(f"  real run: {t['ran']['text']} ({t['ran']['by']}, {local(t['ran']['ts'])})")
    nots = []
    if p["state"] != "OPEN":
        nots.append(f"the PR is {p['state'].lower()}")
    if unresolved:
        nots.append(f"{plural(unresolved, 'review thread')} open")
    nots.extend(pending)
    if p["state"] == "OPEN" and merges == "CONFLICTING":
        nots.append(f"conflicts with {base_ref}")
    elif p["state"] == "OPEN" and merges != "MERGEABLE":
        nots.append(f"GitHub has not worked out whether it conflicts with {base_ref} yet: run it again")
    if blocked_checks:
        nots.append(f"checks {checks.lower()}")
    if main_state not in ("SUCCESS", "none"):
        nots.append(f"{base.get('name') or 'the default branch'} is {main_state.lower()}")
    here = here or None  # the repo gh read: PR numbers repeat across repos
    why = f"PR {args.pr} is not ready: {'; '.join(nots)}"
    # every check is recorded: the last one at a head is the PR's result there, whatever held its ticket meanwhile
    op, text = ("unready", why) if nots else ("ready", f"PR {args.pr} passed ready")
    e = event(by, op, NO_TICKET, pr=args.pr, head=p["headRefOid"], repo=here, text=text)
    change(run, lambda _: [e])
    if nots:
        raise Refused(why)
    print(f"PR {args.pr} is ready at {p['headRefOid']}")
    merge = f"gh pr merge {args.pr} --repo {here} --squash --match-head-commit {p['headRefOid']}"
    print(f"merge it with: {merge}")
    if p.get("reviewDecision") == "REVIEW_REQUIRED":
        # The hook checks readiness. Only the person can grant a branch-rule exception.
        print(f"  approval: GitHub's branch rule needs an approving review. Use --admin only with "
              f"explicit permission for {here}#{args.pr} at {p['headRefOid']}.")
        print(f"merge it with: {merge} --admin")
    return 0


def was_ready(events: list[dict[str, Any]], pr: str, head: str | None, repo: str) -> bool:
    """Whether the last `board ready` for PR `pr` at commit `head` passed, in `repo` (owner/name): a later
    failed check at the same head (a thread opened since, say) takes it back, as does a stop or
    regression audit its ticket is held by now. One recorded with no repo is in none."""

    def named(r: Any) -> bool:
        return str(r or "").lower() == repo.lower()

    for t in fold(events).values():  # a ticket recorded with no repo may be in any
        if str(t["pr"]) == pr and (not t["repo"] or named(t["repo"])) and (t["stop"] or t["held_by"]):
            return False  # what `board ready` refuses at once
    said = [
        e["op"]
        for e in events
        if e["op"] in ("ready", "unready") and str(e.get("pr")) == pr and e.get("head") == head and named(e.get("repo"))
    ]  # fmt: skip
    return said[-1:] == ["ready"]


def tickets_now(run: Path) -> dict[str, dict[str, Any]]:
    return fold(read_events(run)[0])


# ----------------------------------------------------------------------------------------- cards


def ours(e: dict[str, Any], run_id: str | None) -> bool:
    """Whether event `e` was recorded in run `run_id`. A file run (None) holds only its own."""
    return run_id is None or e.get("run_id") == run_id


GIVEN = ("add", "take", "reassign", "reopen", "resume")  # how a ticket comes to a run


def run_tickets(events: list[dict[str, Any]], run_id: str | None) -> dict[str, dict[str, Any]]:
    """The tickets that are this run's: each one's newest add, take, reassign or reopen was recorded
    in it. Teams share a board and trade tickets, so whoever picked a ticket up last has it; one an
    earlier run left is history until a run picks it up, and a note or finding a seat writes on it
    does not pick it up. A file run (None) holds only its own."""
    last: dict[str, str | None] = {}
    for e in events:
        if e["op"] in GIVEN:
            last[str(e["id"])] = e.get("run_id")
    return {k: t for k, t in fold(events).items() if k in last and (run_id is None or last[k] == run_id)}


def pr_lines(
    events: list[dict[str, Any]], tickets: dict[str, dict[str, Any]], run_id: str | None
) -> list[dict[str, Any]]:
    """One line per PR of each ticket, oldest ticket first: its review rounds, each recorded round's
    cause and who held it, and whether this run touched it."""
    touched: dict[tuple[str, str], bool] = {}  # (ticket, PR) -> recorded in this run
    for e in events:
        if e.get("pr") is not None and e["id"] in tickets:
            key = (str(e["id"]), str(e["pr"]))
            touched[key] = touched.get(key, False) or ours(e, run_id)
    out = []
    for (tid, pr), now_ in touched.items():
        t = tickets[tid]
        merged, rounds = t["merged_prs"].get(pr), recorded(t, pr)
        live = str(t["pr"]) == pr and t["state"] != "done"
        held: dict[str, list[dict[str, Any]]] = {}
        for r in rounds:
            held.setdefault(str(r.get("for_seat")), []).append(r)
        out.append(
            {
                "pr": pr,
                "id": tid,
                "seat": str((merged or {}).get("for_seat") or t["owner"] or "-"),
                "state": "merged" if merged else "open" if live else "closed",
                "rounds": rounds_of(t, pr),
                "held": {seat: causes(rs) for seat, rs in held.items()},
                "this_run": now_,
            }
        )
    return out


def cards(
    events: list[dict[str, Any]], tickets: dict[str, dict[str, Any]], run_id: str | None = None
) -> dict[str, Any]:
    """Report cards per seat and per model, from the event log: points from each merged PR's
    outcome, and an F for each attempt that was dropped and taken over or never retaken, or
    reopened for a defect after it was put back. `run_id` is the run whose grade shows apart."""

    def blank() -> dict[str, Any]:
        return {
            "taken": 0,
            "put": 0,
            "dropped": 0,
            "blocked": 0,
            "done": 0,
            "minutes": [],
            "points": [],
            "rounds": [],
            "followups": 0,
            "regressions": 0,
            "items": [],
            "judged": {},  # (ticket, charged seat) -> its deduct events against this card
            "defects": {},  # defect class -> the tickets it was found on
            "models": set(),
            "last": "",
        }

    seats: dict[str, dict[str, Any]] = {}
    models: dict[str, dict[str, Any]] = {}

    def both(seat: str, model: str) -> tuple[dict[str, Any], dict[str, Any]]:
        return seats.setdefault(seat, blank()), models.setdefault(model, blank())

    def failed(attempt: tuple[str, str], tid: str, why: str, e: dict[str, Any]) -> None:
        for card in both(*attempt):
            card["items"].append({"id": tid, "seat": attempt[0], "points": 0, "grade": "F", "reason": why, "now": ours(e, run_id)})

    drops: dict[str, dict[str, Any]] = {}  # ticket -> its last drop event

    held: dict[str, tuple[str, str, str]] = {}  # ticket -> (seat, model, taken at)
    # ticket -> (seat, model), not taken again yet
    dropped: dict[str, tuple[str, str]] = {}
    put: dict[str, tuple[str, str]] = {}  # ticket -> (seat, model) of its last put
    merged: set[str] = set()  # tickets with an outcome since their last take
    # tickets whose outcome belongs to an attempt reopened after it: that attempt is its F
    voided: set[str] = set()
    last_pr: dict[str, str] = {}  # ticket -> the PR of its last outcome
    # ticket -> the merged PRs of attempts reopened for no defect: each keeps its grade
    kept: dict[str, list[str]] = {}
    for e in events:
        op, tid, by, ts = (
            e["op"],
            str(e["id"]),
            str(e.get("by") or ""),
            str(e.get("ts") or ""),
        )
        if by and by not in (human.seat(), *team.HELPERS):
            card = seats.setdefault(by, blank())
            card["last"] = max(card["last"], ts)
        if op == "take":
            model = str(e.get("model") or "?")
            if tid in dropped and dropped[tid][0] != by:
                failed(dropped[tid], tid, f"dropped, taken over by {by}", e)
            dropped.pop(tid, None)
            put.pop(tid, None)
            merged.discard(tid)
            held[tid] = (by, model, ts)
            for card in both(by, model):
                card["taken"] += 1
            seats[by]["models"].add(model)
        elif op == "reassign":
            to, model = str(e.get("to")), str(e.get("model") or "?")
            if tid in held:
                seat, was, _ = held.pop(tid)
                for card in both(seat, was):
                    card["dropped"] += 1
                failed((seat, was), tid, f"reassigned to {to}", e)
            elif tid in put and put[tid][0] != to:
                failed(put[tid], tid, f"reassigned to {to}", e)
            elif tid in dropped and dropped[tid][0] != to:
                failed(dropped[tid], tid, f"dropped, reassigned to {to}", e)
            dropped.pop(tid, None)
            put.pop(tid, None)
            merged.discard(tid)
            held[tid] = (to, model, ts)
            for card in both(to, model):
                card["taken"] += 1
            seats[to]["models"].add(model)
        elif op == "deduct":
            for card in both(str(e.get("for_seat") or ""), str(e.get("model") or "?")):
                card["judged"].setdefault((tid, str(e.get("for_seat") or "")), []).append(e)
        elif op == "finding" and e.get("for_seat"):
            for card in both(str(e["for_seat"]), str(e.get("model") or "?")):
                found = card["defects"].setdefault(str(e.get("defect")), [])
                found += [] if tid in found else [tid]
        elif op in ("put", "drop", "block") and tid in held:
            drops[tid] = e
            seat, model, t0 = held.pop(tid)
            key = {"put": "put", "drop": "dropped", "block": "blocked"}[op]
            a, b = parse_ts(t0), parse_ts(ts)
            for card in both(seat, model):
                card[key] += 1
                if op == "put" and a and b:
                    card["minutes"].append((b - a).total_seconds() / 60)
            if op in ("put", "drop"):
                (put if op == "put" else dropped)[tid] = (seat, model)
        elif op == "outcome":
            merged.add(tid)
            voided.discard(tid)
            last_pr[tid] = str(e.get("pr"))
        elif op == "reopen" and tid in put:
            attempt = put.pop(tid)
            if e.get("cause", "defect") == "defect":
                failed(attempt, tid, "reopened after put", e)
                if tid in merged:
                    voided.add(tid)
            elif tid in merged:
                kept.setdefault(tid, []).append(last_pr[tid])
    for tid, attempt in dropped.items():
        failed(attempt, tid, "dropped", drops[tid])
    for t in tickets.values():
        latest = outcome_pr(t)
        counted = [pr for pr in dict.fromkeys(kept.get(t["id"], [])) if pr != latest]
        counted += [latest] if latest and t["id"] not in voided else []
        for pr in counted:
            o, got = t["merged_prs"][pr], t["marks"][pr]
            for card in both(str(o.get("for_seat") or ""), str(o.get("model") or "?")):
                card["rounds"].append(got["rounds"])
                card["followups"] += got["followups"]
                card["regressions"] += got["regressions"]
                card["items"].append(
                    {"id": t["id"], "seat": str(o.get("for_seat") or ""), "points": got["points"], "grade": got["grade"], "reason": got["reason"], "now": ours(o, run_id)}
                )
        if t["state"] == "done" and t["owner"]:
            seats.setdefault(t["owner"], blank())["done"] += 1
            models.setdefault(str(t["model"] or "?"), blank())["done"] += 1

    def finish(card: dict[str, Any]) -> dict[str, Any]:
        for es in card["judged"].values():
            for e in es:
                e["now"] = ours(e, run_id)
        items = judged(card["items"], card["judged"])
        now_pts = [i["points"] for i in items if i.pop("now")]
        pts = [i.pop("points") for i in items]
        for i in items:
            i.pop("seat", None)  # which attempt an item is; only `judged` needs it
        card = card | {"items": items}
        mean = sum(pts) / len(pts) if pts else None
        now_mean = sum(now_pts) / len(now_pts) if now_pts else None
        rounds = card["rounds"]
        return {
            **{
                k: card[k]
                for k in ("taken", "put", "dropped", "blocked", "done", "last")
            },
            "models": sorted(card["models"]),
            "merged": len(rounds),
            "mean_rounds": round(statistics.mean(rounds), 1) if rounds else None,
            "followups": card["followups"],
            "regressions": card["regressions"],
            "items": card["items"],
            "repeats": {c: ids for c, ids in card["defects"].items() if len(ids) > 1},
            "run_graded": len(now_pts),
            "run_grade": letter(now_mean),
            "graded": len(pts),
            "grade": letter(mean),
            "grade_points": round(mean, 2) if mean is not None else None,
            "median_minutes": round(statistics.median(card["minutes"]), 1)
            if card["minutes"]
            else None,
        }

    return {
        "seats": {k: finish(v) for k, v in sorted(seats.items())},
        "models": {k: finish(v) for k, v in sorted(models.items())},
        "prs": pr_lines(events, tickets, run_id),
    }


def judged(
    items: list[dict[str, Any]], deducts: dict[tuple[str, str], list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    """A card's graded items with its judged deductions taken off. Deductions are keyed by ticket
    and the seat charged, so on a model card two seats' attempts at one ticket stay apart: the
    charged seat's last item on that ticket loses each deduction's points (never below 0), or
    drops to 0 on an automatic F. A ticket with deductions and no item for that seat (a failed or
    orchestrator-only ticket) starts from 4."""
    out = [dict(i) for i in items]
    last = {(i["id"], i.get("seat", "")): n for n, i in enumerate(out)}
    for key in deducts:
        if key not in last:
            last[key] = len(out)
            out.append(
                {"id": key[0], "seat": key[1], "points": GRADES["A"], "grade": "A", "reason": "judged", "now": any(e.get("now") for e in deducts[key])}
            )
    for key, es in deducts.items():
        item = out[last[key]]
        for e in es:
            code = str(e.get("code"))
            if e.get("auto_f"):
                item["points"], note = 0, f"F: {code}"
            else:
                off = float(e.get("points") or 0)
                item["points"] = max(0, item["points"] - off)
                note = f"-{off:g} {code}"
            item["reason"] = f"{item['reason']}, {note}"
        item["grade"] = letter(item["points"])
    return out


def letter(points: float | None) -> str | None:
    if points is None:
        return None
    return min(GRADES, key=lambda g: abs(GRADES[g] - points))


# ---------------------------------------------------------------------------------------- render


def local(ts: str) -> str:
    d = parse_ts(ts)
    return d.astimezone().strftime("%m-%d %H:%M") if d else "?"


def age(ts: str, at: datetime | None = None) -> str:
    d = parse_ts(ts)
    if not d:
        return "?"
    mins = int(((at or datetime.now(UTC)) - d).total_seconds() // 60)
    if mins < 60:
        return f"{max(mins, 0)}m"
    if mins < 48 * 60:
        return f"{mins // 60}h {mins % 60:02d}m"
    return f"{mins // 1440}d"


def quiet_min() -> float:
    return float(os.environ.get("BOARD_QUIET_MIN") or 20)


def quiet(t: dict[str, Any], at: datetime) -> bool:
    d = parse_ts(t["last"]["ts"])
    return bool(
        t["state"] == "taken" and d and (at - d).total_seconds() / 60 >= quiet_min()
    )


def live_age(ts: str) -> str:
    """An age in the page, kept current by its script between rebuilds."""
    return f'<span data-since="{esc(ts)}">{age(ts)}</span>'


def live_quiet(t: dict[str, Any], at: datetime) -> str:
    """The quiet flag in the page: shown when due now, and switched on by its script once due.
    Only a taken ticket can be quiet, so any other state gets no flag for the script to switch on."""
    if t["state"] != "taken":
        return ""
    hidden = "" if quiet(t, at) else " hidden"
    return f'<span class="quiet" data-last="{esc(t["last"]["ts"])}"{hidden}> · quiet</span>'


def in_review(tickets: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """{seat: its ticket in review with the newest note}, for tickets whose PR is not recorded as
    merged: what a seat holding nothing is still working on."""
    waiting = [
        t for t in tickets.values() if t["state"] == "review" and not merged_pr(t)
    ]
    # last.ts is always now()'s fixed-width UTC text, so it sorts as text, as in `columns`
    return {t["owner"]: t for t in sorted(waiting, key=lambda t: t["last"]["ts"])}


def columns(tickets: dict[str, dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    by_order = sorted(tickets.values(), key=lambda t: (t["prio"], t["order"]))
    return {
        "taken": [t for t in by_order if t["state"] == "taken"],
        "waiting": [t for t in by_order if t["state"] == "waiting"],
        "blocked": [t for t in by_order if t["state"] == "blocked"],
        # a ticket that needs an outside PR waits under "later" until it is taken by name
        "ready": [t for t in by_order if ready(t, tickets) and not t["waits_on"]],
        "review": [t for t in by_order if t["state"] == "review"],
        "later": [
            t
            for t in by_order
            if t["state"] == "open" and (not ready(t, tickets) or t["waits_on"])
        ],
        "done": sorted(
            (t for t in by_order if t["state"] == "done"),
            key=lambda t: t["last"]["ts"],
            reverse=True,
        ),
    }


HEADINGS = {
    "taken": "Taken",
    "waiting": "Waiting on {human}",
    "blocked": "Blocked",
    "ready": "Ready to take",
    "review": "In review",
    "later": "Not ready yet",
    "done": "Done",
}



CLEAR = "Clear on GitHub"  # hooks/pr_queue.py's column: PRs GitHub is done with, newest first
NONE = '<div class="empty">none</div>'


def clear_line(e: dict[str, Any], v: dict[str, Any]) -> str:
    """One row of the "Clear on GitHub" column: when, the PR and head, what is left, whether the
    orchestrator was told."""
    told = "orchestrator told" if e.get("key") in v["pinged"] else "not told yet"
    return f"{local(e['ts'])} · {e.get('state')} · {e['text']} · head {str(e.get('head'))[:10]} · {told}"


def headings() -> dict[str, str]:
    """The board's column headings, with the person's name in "Waiting on ..."."""
    return {k: h.format(human=human.name()) for k, h in HEADINGS.items()}


UNREAD: Any = (
    object()
)  # "read the tabs yourself", as opposed to None: they cannot be read


def board_view(
    run: Path, events: list[dict[str, Any]], live: Any = UNREAD
) -> dict[str, Any]:
    tickets = fold(events)
    seats = roster(run)
    st = store.store_for(run)
    said: dict[str, list[dict[str, Any]]] = {}  # ticket -> its comments, oldest first
    for c in st.comments() if st.pg else []:
        said.setdefault(c["ticket"], []).append(c)
    if live is UNREAD:
        live = live_tabs(run)
    rc = cards(events, tickets, st.run_id)
    at = datetime.now(UTC)
    now_held = {t["seat"]: t for t in tickets.values() if t["state"] == "taken"}
    reviewing = in_review(tickets)
    known = list(seats) + [s for s in rc["seats"] if s not in seats]
    renamed = renamed_tabs(run, live)  # seat -> the tab it is in now
    seat_in = {tab: seat for seat, tab in renamed.items()}

    def open_now(name: str) -> bool:
        return live is not None and (name in live or renamed.get(name) in live)

    if live is None:
        order = known
    else:
        # open tabs first, in the workspace's order. A renamed tab is its seat's row, unless the
        # new name has tickets of its own: then both names show, as the record has both.
        order = []
        for tab in live:
            own = tab in rc["seats"] or tab in now_held
            name = tab if own or tab not in seat_in else seat_in[tab]
            if name not in order:
                order.append(name)
        order += [
            s
            for s in known
            if s not in order
            and s not in seat_in
            and (s in rc["seats"] or s in now_held)
        ]
    seat_rows = []
    empty = {
        "taken": 0,
        "put": 0,
        "dropped": 0,
        "blocked": 0,
        "done": 0,
        "merged": 0,
        "mean_rounds": None,
        "followups": 0,
        "regressions": 0,
        "items": [],
        "repeats": {},
        "run_graded": 0,
        "run_grade": None,
        "graded": 0,
        "grade": None,
        "grade_points": None,
        "median_minutes": None,
        "last": "",
        "models": [],
    }
    for tab in order:
        card = rc["seats"].get(tab) or empty
        seat_rows.append(
            {
                "seat": tab,
                "tab": renamed.get(tab)
                if open_now(tab) and tab not in (live or {})
                else None,
                "model": str(
                    seats.get(tab, {}).get("model")
                    or seats.get(renamed.get(tab, ""), {}).get("model")
                    or ",".join(card["models"])
                    or "-"
                ),
                # in review: no seat or taken_at; the renderers read only id, title, state, last
                "now": now_held.get(tab) or reviewing.get(tab),
                "quiet": bool(now_held.get(tab) and quiet(now_held[tab], at)),
                "live": None if live is None else open_now(tab),
                **card,
            }
        )
    mine = [e for e in events if ours(e, st.run_id)]
    for s in seat_rows:
        s["held"] = sum(e["op"] == "hold" and e.get("for_seat") == s["seat"] for e in mine)
    called = mistakes(run, events)
    for s in seat_rows:
        s["mistakes"] = sum(m["for_seat"] == s["seat"] for m in called)
    trunks = {e.get("repo"): e for e in mine if e["op"] == "trunk"}  # each repo's last
    return {
        "run": run.name,
        "holds": holds_now(run, events),
        "mistakes": called,
        "broken": [e for e in trunks.values() if e.get("red")],
        "left_prs": left_prs(run, tickets, live),
        "at": at,
        "live": live,
        "gone": set() if live is None else {s for s in known if not open_now(s)},
        "tickets": tickets,
        "cols": columns(tickets),
        "clear": sorted((e for e in mine if e["op"] == "clear"), key=lambda e: e["ts"], reverse=True),
        "pinged": {e.get("key") for e in mine if e["op"] == "pinged"},
        "seats": seat_rows,
        "models": rc["models"],
        "prs": rc["prs"],
        "events": events,
        "record": "Postgres" if st.pg else "tickets.jsonl",
        "comments": said,
    }


def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(text)
    tmp.replace(path)


def views(
    run: Path,
    events: list[dict[str, Any]],
    live: Any = UNREAD,
    *,
    server: bool = False,
    notice: str | None = None,
) -> tuple[str, str]:
    """board.md and board.html for these events. `server` is the board server's page: each ticket
    shows its comments and a box to add one, and `notice` (a POST's outcome) is one line on top."""
    v = board_view(run, events, live)
    v["server"], v["notice"] = server, notice
    return render_md(v), render_html(v)


def generated(path: Path) -> bool:
    """Whether a board.md was written by this tool (its first line is the generated heading)."""
    try:
        with path.open() as f:
            return f.readline().startswith("# Board, run ")
    except OSError:
        return False


def write_views(run: Path, md: str, page: str) -> None:
    """Write board.md and board.html; a hand-written board.md (an older run's) is moved aside first.
    A Postgres-backed run writes no views: its board server draws them from the store."""
    if not store.store_for(run).writes_views:
        return
    old = run / "board.md"
    if old.exists() and not generated(old):
        keep = run / "board.before-tickets.md"
        utc = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        old.rename(
            keep if not keep.exists() else run / f"board.before-tickets.{utc}.md"
        )
    write_atomic(run / "board.md", md)
    write_atomic(run / "board.html", page)


def render(run: Path, events: list[dict[str, Any]], live: Any = UNREAD) -> None:
    write_views(run, *views(run, events, live))


def merge_cells(card: dict[str, Any]) -> list[str]:
    """A card's merged PRs, mean review rounds, follow-ups and regressions, as table cells."""
    rounds = f"{card['mean_rounds']:g}" if card["mean_rounds"] is not None else "-"
    return [
        str(card["merged"]),
        rounds,
        str(card["followups"]),
        str(card["regressions"]),
    ]


def grade_cells(card: dict[str, Any]) -> list[tuple[str | None, int]]:
    """A card's grade and how many items it is the mean of: this run's, then all time."""
    return [(card["run_grade"], card["run_graded"]), (card["grade"], card["graded"])]


def grades(card: dict[str, Any]) -> str:
    """grade_cells as the end of a markdown table row."""
    return " | ".join(f"{g} ({n})" if g else "-" for g, n in grade_cells(card))


def pr_text(p: dict[str, Any]) -> str:
    """Who held a PR for its recorded rounds and why: "agent1: 2 fix; agent2: 1 rebase"."""
    return "; ".join(f"{seat}: {why}" for seat, why in p["held"].items()) or "none recorded"


def alerts(v: dict[str, Any]) -> list[tuple[str, str, str | None]]:
    """What needs someone now, worst first, as (kind, sentence, since when): a default branch that
    fails its checks, held seats, mistakes on tickets not done yet, questions for the person, PRs
    nobody is on, PRs past F_ROUNDS, tickets in review with no PR, and free seats beside ready work, or
    most of them free beside none."""
    out: list[tuple[str, str, str | None]] = [("trunk", str(e["text"]), e["ts"]) for e in v["broken"]]
    for seat, rules in v["holds"].items():
        for e in rules.values():
            out.append(("held", f"{seat} is held: {e.get('text')}", e["ts"]))
    for m in v["mistakes"]:
        t = v["tickets"].get(str(m.get("about")))
        if t is None or t["state"] != "done":
            on = f" on {t['id']}" if t else ""
            again = f", time {m['times']}" if m["times"] > 1 else ""
            said = f"It answered: {m['answer']}" if m["answer"] else "No answer yet."
            text = f"mistake {m['n']}, {m['for_seat']}{on} ({m['kind']}{again}): {m['what']} The line: {m['quote']!r}. {said}"
            out.append(("answered" if m["answer"] else "mistake", " ".join(text.split()), m["ts"]))
    for t in v["cols"]["waiting"]:
        needs = f" (needs: {t['asks_for']})" if t.get("asks_for") else ""
        out.append(("ask", f"{t['id']} waits on {human.name()}: {t['last']['text']}{needs}", t["last"]["ts"]))
    open_prs = [t for t in v["tickets"].values() if unmerged(t)]
    left = {t["id"] for t in v["left_prs"]}
    for t in open_prs:
        if t["id"] in left:
            out.append(("pr", f"PR {t['pr']} ({t['id']}) has no seat on it", t["last"]["ts"]))
        elif (t["seat"] or t["owner"]) in v["gone"]:
            out.append(("pr", f"PR {t['pr']} ({t['id']}): {t['seat'] or t['owner']}'s tab is closed", t["last"]["ts"]))
    for t in open_prs:
        n = rounds_of(t, t["pr"])
        if n >= F_ROUNDS:
            out.append(("pr", f"PR {t['pr']} ({t['id']}) is on review round {n}", None))
    bare = [t["id"] for t in v["cols"]["review"] if not t["pr"]]
    if bare:
        out.append(("pr", f"in review with no PR: {', '.join(bare)}", None))
    # a tab with no seat's name (a shell's `user@host:path`) is no seat
    seats = [s for s in v["seats"] if s["live"] and SEAT_NAME.match(s["seat"]) and s["seat"] not in (*chiefs(), "board")]
    free = [s["seat"] for s in seats if not s["now"]]
    if free and v["cols"]["ready"]:
        out.append(("free", f"{', '.join(free)} free, {plural(len(v['cols']['ready']), 'ticket')} ready", None))
    elif free and v["tickets"] and 2 * len(free) >= len(seats):  # its text up to the colon changes only with a done ticket
        over = [f"{tid} (its wait on {', '.join(ids)} is over)" for tid, ids in waits_over(v).items()]
        text = f"{IDLE} ({len(v['cols']['done'])} done so far)"
        out.append(("free", f"{text}: {', '.join(over)}" if over else text, None))
    return out


def waits_over(v: dict[str, Any]) -> dict[str, list[str]]:
    """Each blocked ticket whose last block line names other tickets of the board, all of them done now."""
    said = {str(e["id"]): str(e.get("text") or "") for e in v["events"] if e["op"] == "block"}
    out = {}
    for t in v["cols"]["blocked"]:
        words = {w.strip(".-") for w in re.findall(r"[\w.-]+", said.get(t["id"], ""))}
        named = [tid for tid in v["tickets"] if tid in words and tid != t["id"]]
        if named and all(v["tickets"][n]["state"] == "done" for n in named):
            out[t["id"]] = named
    return out


def html_alerts(v: dict[str, Any]) -> str:
    rows = "".join(
        f'<li class="al-{kind}">{esc(text)}' + (f' <span class="mono">{live_age(ts)}</span>' if ts else "") + "</li>"
        for kind, text, ts in alerts(v)
    )
    if not rows:
        return ""
    n = len(alerts(v))
    return f'<section><h2>Needs attention <span>{n}</span></h2><ul class="alerts" id="alerts">{rows}</ul></section>'


def repeats(v: dict[str, Any]) -> list[str]:
    """Each defect class a seat has had on two or more tickets, as a sentence."""
    return [
        f"{s['seat']} repeats {c!r}: {', '.join(ids)}"
        for s in v["seats"]
        for c, ids in s["repeats"].items()
    ]


def merges(card: dict[str, Any]) -> str:
    """merge_cells joined as the middle of a markdown table row."""
    return " | ".join(merge_cells(card))


def ticket_line(t: dict[str, Any], v: dict[str, Any]) -> str:
    bits = [f"**{t['id']}** {t['title']}"]
    if t["state"] == "taken":
        gone = " (SEAT GONE: its tab is closed)" if t["seat"] in v["gone"] else ""
        bits.append(f"{t['seat']}{gone}, {age(t['taken_at'] or '')}")
    if t["pr"]:
        bits.append(f"PR {t['pr']}")
    if t["held_by"]:
        bits.append(f"held by {t['held_by']} (regression audit)")
    if t["grade"]:
        bits.append(f"grade {t['grade']} ({t['reason']})")
    if t["state"] == "open" and t["needs"] and not ready(t, v["tickets"]):
        bits.append("waits on " + ", ".join(waiting_on(t, v["tickets"])))
    if t["state"] == "open" and t["waits_on"]:
        bits.append("outside PR " + ", ".join(t["waits_on"]))
    last = t["last"]
    if last["text"] not in ("added",):
        bits.append(f"{local(last['ts'])} {last['by']}: {last['text']}")
    n = len(v["comments"].get(t["id"], []))
    if n:
        bits.append(f"{n} comment" + ("s" if n != 1 else ""))
    line = " · ".join(bits)
    if t["handoff"] and t["state"] != "done":
        line += f"\n  - handoff {handoff_line(t)}"
    return line


def seats_line(v: dict[str, Any]) -> str:
    """Where the seat list came from, in one sentence."""
    if v["live"] is None:
        return "Seats are the ones agents.json lists; the open tabs could not be read."
    gone = sorted(v["gone"] & {s["seat"] for s in v["seats"]})
    text = f"Seats are the {len(v['live'])} tabs open now."
    if gone:
        text += f" Gone (tab closed): {', '.join(gone)}."
    return text


def render_md(v: dict[str, Any]) -> str:
    out = [
        f"# Board, run {v['run']}",
        "",
        (
            f"Updated {v['at'].astimezone().strftime('%Y-%m-%d %H:%M %Z')}."
            + (
                " Drawn from the record on each request; the record is Postgres."
                if v["record"] == "Postgres"
                else " Rebuilt by board.py after every change; the record is tickets.jsonl."
            )
            + " Do not edit this file."
        ),
        "",
        seats_line(v),
        "",
        *(["## Needs attention", "", *(f"- {text}" for _, text, _ in alerts(v)), ""] if alerts(v) else []),
        "## Report cards",
        "",
        (
            "| Seat | Model | Now | Taken | Put | Done | Dropped | Blocked | Merged | Rounds"
            " | Follow-ups | Regressions | Grade, this run | Grade, all time | Median |"
        ),
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in v["seats"]:
        if s["now"]:
            review = " in review" if s["now"]["state"] == "review" else ""
            now_ = f"{s['now']['id']}{review} ({age(s['now']['last']['ts'])} since update)"
        else:
            now_ = "free"
        if s["quiet"]:
            now_ += " QUIET"
        if s["live"] is False:
            now_ += " · SEAT GONE"
        med = f"{s['median_minutes']:g}m" if s["median_minutes"] is not None else "-"
        if s["tab"]:
            now_ += f" · in tab {s['tab']}"
        if s["held"]:
            now_ += f" · held {plural(s['held'], 'time')}"
        if s["mistakes"]:
            now_ += f" · {plural(s['mistakes'], 'mistake')}"
        out.append(
            f"| {s['seat']} | {s['model']} | {now_} | {s['taken']} | {s['put']} | {s['done']} | {s['dropped']} | {s['blocked']} | {merges(s)} | {grades(s)} | {med} |"
        )
    out += [f"\n{line}" for line in repeats(v)]
    out += [
        "",
        "## Scores by model",
        "",
        (
            "| Model | Taken | Put | Done | Dropped | Merged | Rounds | Follow-ups | Regressions"
            " | Grade, this run | Grade, all time | Median |"
        ),
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, m in v["models"].items():
        med = f"{m['median_minutes']:g}m" if m["median_minutes"] is not None else "-"
        out.append(
            f"| {name} | {m['taken']} | {m['put']} | {m['done']} | {m['dropped']} | {merges(m)} | {grades(m)} | {med} |"
        )
    for title, now_ in (("Rounds by PR, this run", True), ("Rounds by PR, earlier runs", False)):
        rows = [p for p in v["prs"] if p["this_run"] is now_]
        if rows or now_:
            out += ["", f"## {title}", "", "| PR | Ticket | Seat | State | Rounds | Causes |", "|---|---|---|---|---|---|"]
            out += [f"| {p['pr']} | {p['id']} | {p['seat']} | {p['state']} | {p['rounds']} | {pr_text(p)} |" for p in rows]
    out += ["", f"## {CLEAR} ({len(v['clear'])})", ""]
    out += [f"- {clear_line(e, v)}" for e in v["clear"]] or ["(none)"]
    for key, heading in headings().items():
        rows = v["cols"][key][:25] if key == "done" else v["cols"][key]
        out += ["", f"## {heading} ({len(v['cols'][key])})", ""]
        out += [f"- {ticket_line(t, v)}" for t in rows] or ["(none)"]
    return "\n".join(out) + "\n"


CSS = """
:root{--bg:#f7f7f4;--panel:#ffffff;--line:#dedcd3;--fg:#1a1a17;--fg2:#57564f;--fg3:#85847b;
--taken:#2a78d6;--ready:#1b8f63;--review:#6250d6;--blocked:#c2410c;--waiting:#b7791f;--done:#6b6a62;--quiet:#c2410c;--held:#c81e1e;
--mono:"IBM Plex Mono",ui-monospace,Menlo,monospace;--sans:"IBM Plex Sans",system-ui,-apple-system,sans-serif}
@media (prefers-color-scheme:dark){:root{--bg:#151614;--panel:#1d1e1b;--line:#33342f;--fg:#efeee9;--fg2:#c2c1b6;--fg3:#8f8e85;
--taken:#4b93ec;--ready:#2fb47f;--review:#9085e9;--blocked:#f07a45;--waiting:#e0a43a;--done:#a3a298;--quiet:#f07a45;--held:#ff6b6b;color-scheme:dark}}
body{background:var(--bg);color:var(--fg);font:14px/1.45 var(--sans);margin:0}
.wrap{max-width:1280px;margin:0 auto;padding:20px max(16px,env(safe-area-inset-right,0px)) 48px max(16px,env(safe-area-inset-left,0px));display:grid;gap:22px}
h1{font-size:22px;margin:0;font-weight:600}h2{font-size:14px;margin:0 0 8px;font-weight:600;letter-spacing:.02em}
.sub{color:var(--fg2);margin:4px 0 0;font-family:var(--mono);font-size:12px}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.chip{font:12px var(--mono);padding:2px 8px;border-radius:10px;border:1px solid var(--line);background:var(--panel)}
.chip b{font-weight:600}
.box{overflow-x:auto;background:var(--panel);border:1px solid var(--line);border-radius:6px}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{text-align:left;padding:6px 9px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--fg2);font-weight:600;white-space:nowrap}
td.n{text-align:right;font-family:var(--mono);font-variant-numeric:tabular-nums}
.mono{font-family:var(--mono);font-size:12px;color:var(--fg2)}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px}
.col{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:10px 12px;min-width:0}
.col h2 span{color:var(--fg3);font-weight:400}
.t{border-left:3px solid var(--line);padding:5px 0 5px 9px;margin:6px 0;min-width:0;overflow-wrap:anywhere}
.t .id{font-family:var(--mono);font-weight:600}.t .meta{color:var(--fg2);font-size:12px;margin-top:2px}
.st-taken{border-color:var(--taken)}.st-ready{border-color:var(--ready)}.st-review{border-color:var(--review)}
.st-blocked{border-color:var(--blocked)}.st-waiting{border-color:var(--waiting)}.st-done{border-color:var(--done)}.st-later{border-color:var(--line)}
.quiet{color:var(--quiet);font-weight:600}
.alerts{list-style:none;margin:0;padding:0;display:grid;gap:6px;max-width:calc(100vw - 32px);position:relative;overflow-y:auto}
.alerts li{background:var(--panel);border:1px solid var(--line);border-left:4px solid var(--waiting);border-radius:4px;padding:6px 10px;overflow-wrap:anywhere}
.held,.alerts .al-held,.alerts .al-trunk,.alerts .al-mistake{border-color:var(--held);color:var(--held);font-weight:600}
.feed{list-style:none;margin:0;padding:0;font-size:12.5px}
.feed li{display:grid;grid-template-columns:7.5em 7em minmax(0,1fr);gap:8px;padding:4px 0;border-bottom:1px solid var(--line)}
.feed li>*{min-width:0;overflow-wrap:anywhere}
.empty{color:var(--fg3);font-size:12.5px}
.notice{margin:10px 0 0;padding:6px 10px;border:1px solid var(--line);border-left:3px solid var(--review);border-radius:4px;background:var(--panel);font-size:13px}
.more>summary{cursor:pointer;color:var(--fg3);font-size:12.5px;margin-top:6px}
.cm{margin-top:4px;font-size:12.5px}
.cm summary{cursor:pointer;color:var(--fg2);font:12px var(--mono)}
.cm ol{list-style:none;margin:6px 0;padding:0;display:grid;gap:6px}
.cm li{border-top:1px solid var(--line);padding-top:4px;min-width:0}
.cm-body{white-space:pre-wrap;overflow-wrap:anywhere;margin-top:2px}
.cm form{display:grid;gap:6px;margin-top:6px}
.cm textarea{font:13px/1.4 var(--sans);color:var(--fg);background:var(--bg);border:1px solid var(--line);border-radius:4px;padding:6px;resize:vertical;min-height:3.5em;width:100%;box-sizing:border-box}
.cm button{justify-self:start;font:12px var(--mono);padding:3px 10px;border:1px solid var(--line);border-radius:4px;background:var(--panel);color:var(--fg);cursor:pointer}
"""


def esc(x: Any) -> str:
    return html.escape(str(x if x is not None else ""))


def html_ticket(t: dict[str, Any], key: str, v: dict[str, Any]) -> str:
    meta = []
    if t["state"] == "taken":
        gone = (
            ' <span class="quiet">· seat gone</span>' if t["seat"] in v["gone"] else ""
        )
        meta.append(
            f"{esc(t['seat'])}{gone} · {live_age(t['taken_at'] or '')}{live_quiet(t, v['at'])}"
        )
    if t["pr"]:
        meta.append(f"PR {esc(t['pr'])}")
    if t["branch"]:
        meta.append(f'<span class="mono">{esc(t["branch"])}</span>')
    if key == "later" and waiting_on(t, v["tickets"]):
        meta.append("waits on " + esc(", ".join(waiting_on(t, v["tickets"]))))
    if t["state"] == "open" and t["waits_on"]:
        meta.append("outside PR " + esc(", ".join(t["waits_on"])))
    if t["held_by"]:
        meta.append(f"held by {esc(t['held_by'])} (regression audit)")
    if t["grade"]:
        meta.append(f"grade {esc(t['grade'])} ({esc(t['reason'])})")
    last = t["last"]
    note = (
        ""
        if last["text"] == "added"
        else f'<div class="meta">{esc(local(last["ts"]))} {esc(last["by"])}: {esc(last["text"])}</div>'
    )
    if t["handoff"] and t["state"] != "done":
        note += f'<div class="meta">handoff {esc(handoff_line(t))}</div>'
    return (
        f'<div class="t st-{key}" id="t-{esc(t["id"])}"><span class="id">{esc(t["id"])}</span>'
        f' {esc(t["title"])}<div class="meta">{" · ".join(meta)}</div>{note}'
        f'{html_comments(t, v) if v.get("server") else ""}</div>'
    )


def html_comments(t: dict[str, Any], v: dict[str, Any]) -> str:
    """A ticket's comments, folded, with the box that posts a new one to the board server."""
    said = v["comments"].get(t["id"], [])
    n = len(said)
    summary = f"{n} comment" + ("s" if n != 1 else "") if n else "add a comment"
    items = "".join(
        f'<li><span class="mono">{esc(local(c["ts"]))} {esc(c["by"])}</span>'
        f'<div class="cm-body">{esc(c["body"])}</div></li>'
        for c in said
    )
    return (
        f'<details class="cm"><summary>{summary}</summary>'
        + (f"<ol>{items}</ol>" if items else "")
        + '<form method="post" action="/comment">'
        f'<input type="hidden" name="id" value="{esc(t["id"])}">'
        f'<textarea name="text" maxlength="{COMMENT_MAX}" required rows="3"'
        f' placeholder="Comment on {esc(t["id"])}; the seat on it is told"></textarea>'
        "<button>Add comment</button></form></details>"
    )


def html_grades(card: dict[str, Any]) -> str:
    return "".join(
        f'<td>{esc(g)} <span class="mono">({n})</span></td>' if g else "<td>-</td>"
        for g, n in grade_cells(card)
    )


def html_prs(v: dict[str, Any]) -> str:
    """The rounds-by-PR table: this run's PRs, then the earlier runs' folded."""

    def table(rows: list[dict[str, Any]]) -> str:
        body = "".join(
            f'<tr><td class="mono">{esc(p["pr"])}</td><td class="mono">{esc(p["id"])}</td>'
            f'<td>{esc(p["seat"])}</td><td>{p["state"]}</td><td class="n">{p["rounds"]}</td>'
            f"<td>{esc(pr_text(p))}</td></tr>"
            for p in rows
        )
        head = "<tr><th>PR</th><th>Ticket</th><th>Seat</th><th>State</th><th>Rounds</th><th>Causes</th></tr>"
        none = '<tr><td colspan="6" class="empty">no PRs yet</td></tr>'
        return f'<div class="box"><table>{head}{body or none}</table></div>'

    earlier = [p for p in v["prs"] if not p["this_run"]]
    fold_ = f'<details class="more"><summary>{len(earlier)} from earlier runs</summary>{table(earlier)}</details>'
    return table([p for p in v["prs"] if p["this_run"]]) + (fold_ if earlier else "")


def render_html(v: dict[str, Any]) -> str:
    counts = {k: len(rows) for k, rows in v["cols"].items()}
    chips = "".join(
        f'<span class="chip">{headings()[k].lower()} <b>{n}</b></span>'
        for k, n in counts.items()
    )
    seat_rows = []
    for s in v["seats"]:
        if s["now"]:
            now_ = f"<b>{esc(s['now']['id'])}</b> {esc(s['now']['title'][:60])}"
            review = "in review · " if s["now"]["state"] == "review" else ""
            now_ += f'<div class="mono">{review}{live_age(s["now"]["last"]["ts"])} since update'
            now_ += live_quiet(s["now"], v["at"]) + "</div>"
        else:
            now_ = '<span class="empty">free</span>'
        med = f"{s['median_minutes']:g}m" if s["median_minutes"] is not None else "-"
        gone = ' <span class="quiet">tab closed</span>' if s["live"] is False else ""
        if s["tab"]:
            gone = f' <span class="mono">in tab {esc(s["tab"])}</span>'
        if s["held"]:
            gone += f' <span class="held">held {plural(s["held"], "time")}</span>'
        if s["mistakes"]:
            gone += f' <span class="quiet">{plural(s["mistakes"], "mistake")}</span>'
        seat_rows.append(
            f'<tr><td><b>{esc(s["seat"])}</b>{gone}</td><td class="mono">{esc(s["model"])}</td><td>{now_}</td>'
            + "".join(
                f'<td class="n">{s[k]}</td>'
                for k in ("taken", "put", "done", "dropped", "blocked")
            )
            + "".join(f'<td class="n">{c}</td>' for c in merge_cells(s))
            + f'{html_grades(s)}<td class="n">{med}</td></tr>'
        )
    model_rows = []
    for name, m in v["models"].items():
        med = f"{m['median_minutes']:g}m" if m["median_minutes"] is not None else "-"
        model_rows.append(
            f'<tr><td class="mono">{esc(name)}</td>'
            + "".join(
                f'<td class="n">{m[k]}</td>'
                for k in ("taken", "put", "done", "dropped", "blocked")
            )
            + "".join(f'<td class="n">{c}</td>' for c in merge_cells(m))
            + f'{html_grades(m)}<td class="n">{med}</td></tr>'
        )
    again = "".join(f'<p class="sub quiet">{esc(line)}</p>' for line in repeats(v))
    lines = [f'<div class="t">{esc(clear_line(e, v))}</div>' for e in v["clear"]]
    rest = f'<details class="more"><summary>and {len(lines) - 20} more</summary>{"".join(lines[20:])}</details>'
    body = "".join(lines[:20]) + (rest if len(lines) > 20 else "")  # folded like Done, all on the page
    cols = [f'<section class="col"><h2>{CLEAR} <span>{len(lines)}</span></h2>{body or NONE}</section>']
    for key, heading in headings().items():
        rows = v["cols"][key][:20] if key in ("done", "later") else v["cols"][key]
        more = len(v["cols"][key]) - len(rows)
        body = (
            "".join(html_ticket(t, key, v) for t in rows)
            or '<div class="empty">none</div>'
        )
        if more > 0 and v.get("server"):
            # the rest fold away with their comment boxes, so every ticket can take a comment
            rest = "".join(html_ticket(t, key, v) for t in v["cols"][key][len(rows) :])
            body += f'<details class="more"><summary>and {more} more</summary>{rest}</details>'
        elif more > 0:
            body += f'<div class="empty">and {more} more in board.md</div>'
        cols.append(
            f'<section class="col"><h2>{heading} <span>{len(v["cols"][key])}</span></h2>{body}</section>'
        )
    feed = (
        "".join(
            f'<li><span class="mono">{esc(local(e["ts"]))}</span><span class="mono">{esc(e["by"])}</span>'
            f"<span><b>{esc(e['id'])}</b> {esc(e.get('text') or OP_TEXT[e['op']])}"
            + "</span></li>"
            for e in reversed([e for e in v["events"] if e["op"] not in UNSHOWN][-40:])
        )
        or '<li class="empty">no activity yet</li>'
    )
    merged = "<th>Merged</th><th>Rounds</th><th>Follow-ups</th><th>Regressions</th>"
    merged += "<th>Grade, this run</th><th>Grade, all time</th><th>Median</th>"
    head = f"<tr><th>Seat</th><th>Model</th><th>Now</th><th>Taken</th><th>Put</th><th>Done</th><th>Dropped</th><th>Blocked</th>{merged}</tr>"
    mhead = f"<tr><th>Model</th><th>Taken</th><th>Put</th><th>Done</th><th>Dropped</th><th>Blocked</th>{merged}</tr>"
    updated = v["at"].astimezone().strftime("%Y-%m-%d %H:%M %Z")
    notice = (
        f'<p class="notice" role="status">{esc(v["notice"])}</p>' if v.get("notice") else ""
    )
    if v.get("server"):
        # reload unless a comment is being written or read, or a column's folded tickets are
        # open; after a POST the page lands on the ticket (its #t-ID), and the outcome in the
        # query is dropped so it is shown once
        reload = (
            f"const RELOAD={RELOAD_S * 1000};\n"
            "function busy(){const a=document.activeElement;"
            "return [...document.querySelectorAll('textarea')].some(t=>t.value.trim()||t===a)"
            "||!!document.querySelector('details.cm[open],details.more[open]')}\n"
            "function tick(){if(busy())return setTimeout(tick,RELOAD);"
            "try{sessionStorage.setItem('board-y',String(scrollY))}catch(e){}location.reload()}\n"
            "if(location.search||location.hash)history.replaceState(null,'',location.pathname);\n"
            "setTimeout(tick,RELOAD);"
        )
        # landing on a ticket opens its fold (if it is past a column's first 20) and its
        # comments, so the one just posted shows; the open list holds the reload (busy) until it
        # is closed
        restore = (
            "const at=location.hash&&document.getElementById(location.hash.slice(1));\n"
            "if(at){const more=at.closest('details.more');if(more)more.open=true;"
            "const cm=at.querySelector('details.cm');if(cm)cm.open=true;"
            "at.scrollIntoView({block:'center'})}"
            "else try{const y=sessionStorage.getItem('board-y');if(y)scrollTo(0,+y)}catch(e){}"
        )
    else:
        reload = (
            "setTimeout(()=>{try{sessionStorage.setItem('board-y',String(scrollY))}catch(e){}"
            f"location.reload()}},{RELOAD_S * 1000});"
        )
        restore = "try{const y=sessionStorage.getItem('board-y');if(y)scrollTo(0,+y)}catch(e){}"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Board {esc(v["run"])}</title>
<link rel="stylesheet" referrerpolicy="no-referrer" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans:wght@400;600&display=swap">
<style>{CSS}</style></head><body><div class="wrap">
<header><h1>Board · run {esc(v["run"])}</h1>
<p class="sub">updated {esc(updated)} · reloads every {RELOAD_S}s · record: {esc(v["record"])}</p>
<p class="sub">{esc(seats_line(v))}</p>
<div class="chips">{chips}</div>{notice}</header>
<section><h2>Report cards</h2><div class="box"><table>{head}{"".join(seat_rows) or '<tr><td colspan="10" class="empty">no seats yet</td></tr>'}</table></div>{again}</section>
<section><h2>Scores by model</h2><div class="box"><table>{mhead}{"".join(model_rows) or '<tr><td colspan="8" class="empty">no tickets taken yet</td></tr>'}</table></div></section>
<section><h2>Rounds by PR</h2>{html_prs(v)}</section>
<div class="cols">{"".join(cols)}</div>
<section class="col"><h2>Activity</h2><ul class="feed">{feed}</ul></section>
{html_alerts(v)}
</div><script>
{ALERTS_JS}
{restore}
const mins=s=>Math.max(0,Math.floor((Date.now()-Date.parse(s))/60000));
const ago=m=>m<60?m+'m':m<2880?Math.floor(m/60)+'h '+String(m%60).padStart(2,'0')+'m':Math.floor(m/1440)+'d';
document.querySelectorAll('[data-since]').forEach(e=>{{if(!isNaN(Date.parse(e.dataset.since)))e.textContent=ago(mins(e.dataset.since))}});
document.querySelectorAll('[data-last]').forEach(e=>{{if(mins(e.dataset.last)>={quiet_min():g})e.hidden=false}});
{reload}
</script></body></html>
"""


def cmd_show(run: Path, args: argparse.Namespace) -> int:
    events, bad = read_events(run)
    tickets = fold(events)
    if args.id:
        return show_one(ticket(tickets, args.id), events, args.json)
    if args.json:
        print(
            json.dumps(
                {"tickets": list(tickets.values()), "unreadable_lines": bad},
                indent=2,
                default=str,
            )
        )
        return 0
    v = board_view(run, events)
    print(render_md(v), end="")
    if bad:
        print(f"\n{bad} unreadable lines in tickets.jsonl", file=sys.stderr)
    return 0


def show_one(t: dict[str, Any], events: list[dict[str, Any]], as_json: bool) -> int:
    """One ticket: its title, state, where its work is, and every line recorded on it."""
    if as_json:
        print(json.dumps(t, indent=2, default=str))
        return 0
    keys = ("state", "seat", "class", "repo", "base", "branch", "worktree", "pr", "spec")
    print(f"{t['id']}: {t['title']}")
    print("\n".join(f"  {k}: {t[k]}" for k in keys if t.get(k) not in (None, "")))
    for e in (e for e in events if str(e["id"]) == t["id"]):
        print(f"  {e.get('ts', '')} {e.get('by', '')} {e['op']}: {e.get('text') or ''}".rstrip(": "))
    return 0


def cmd_cards(run: Path, args: argparse.Namespace) -> int:
    events, _ = read_events(run)
    tickets = fold(events)
    if args.json:
        print(json.dumps(cards(events, tickets, store.store_for(run).run_id), indent=2))
        return 0
    v = board_view(run, events)
    text = render_md(v)
    first = f"\n## {next(iter(headings().values()))} ("  # the ticket columns follow the cards
    print(text[text.index("## Report cards") : text.index(first)])
    print("\n".join(round_gaps([p for p in v["prs"] if p["this_run"]], tickets)))
    return 0


def round_gaps(prs: list[dict[str, Any]], tickets: dict[str, dict[str, Any]]) -> list[str]:
    """The PRs with more review rounds on GitHub than the record has, one line each: a merged PR by
    its stored outcome, an open one read from GitHub now."""
    missing, unread = [], []
    for p in prs:
        t, github = tickets[p["id"]], 0
        if p["state"] == "merged":
            github = reviewed(t, p["pr"])
        elif p["state"] == "open":
            try:
                github = pr_facts(int(p["pr"]), workdir(t), None)["rounds"]
            except BoardError as e:
                unread.append(f"Not compared with GitHub: PR {p['pr']} ({e})")
        n = unrecorded(t, p["pr"], github)
        if n:
            missing.append(f"PR {p['pr']} ({p['id']}): {plural(n, 'round')} missing from the record")
    return (missing or [] if unread else missing or ["No rounds missing."]) + unread


def cmd_render(run: Path, args: argparse.Namespace) -> int:
    if not run.is_dir():
        raise BoardError(f"run folder {run} is missing")
    if not store.store_for(run).writes_views:
        print("this run's board is drawn from Postgres by its board server; nothing to render")
        return 0
    with locked(run):
        render(run, read_events(run)[0])
    print(run / "board.html")
    return 0


def cmd_watch(run: Path, args: argparse.Namespace) -> int:
    if not run.is_dir():
        raise BoardError(f"run folder {run} is missing")
    (run / "locks").mkdir(parents=True, exist_ok=True)
    with (run / "locks" / "watch.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print(f"{run.name}: already being watched")
            return 0
        unseen = [("", "")]  # never equal to a real reading
        seen: list[tuple[str, str]] | None = unseen
        while run.is_dir():
            try:  # every step of a poll reads the store, and Postgres may be restarting
                tabs, over = live_reading(run)
                if over:
                    print(
                        f"{run.name}: its workspace is closed and another run has the one"
                        " with its title; no longer watching",
                        flush=True,
                    )
                    break
                # tab order is part of the reading: the board lists seats in it
                reading = None if tabs is None else list(tabs.items())
                if reading != seen:
                    with locked(run):
                        for line in sync_roster(run, tabs) if tabs else []:
                            print(
                                f"{datetime.now().strftime('%H:%M:%S')} {line}",
                                flush=True,
                            )
                        md = run / "board.md"
                        if not md.exists() or generated(
                            md
                        ):  # a hand-written board stays
                            render(run, read_events(run)[0], tabs)
                    seen = reading  # only once the views for this reading are written
            except (BoardError, OSError, pg.PgError) as e:
                print(f"watch: {e}", file=sys.stderr, flush=True)
                seen = unseen  # try again on the next poll
            if args.once:
                break
            time.sleep(max(args.every, 2))
    return 0


# --------------------------------------------------------------------------------------- recover


def git(path: str | Path, *args: str) -> str | None:
    r = subprocess.run(
        ["git", "-C", str(path), *args], check=False, capture_output=True, text=True
    )
    return r.stdout.strip() if r.returncode == 0 else None


def default_base(folder: str | Path, ticket: dict[str, Any] | None = None) -> str:
    """The ref work in `folder` is measured against when no --base is given: the ticket's own base branch
    on origin when it names one that is there, else origin's default branch, else origin/main."""
    named = f"origin/{str(ticket['base']).removeprefix('origin/')}" if ticket and ticket.get("base") else None
    if named and git(folder, "rev-parse", "--verify", "-q", f"{named}^{{commit}}"):
        return named
    return git(folder, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD") or "origin/main"


def slug(path: str | None) -> str | None:
    """OWNER/NAME of the repo a folder is in (its URL can hold a login), or None."""
    url = git(path, "remote", "get-url", "origin") if path else None
    return "/".join(re.split("[:/]", url.removesuffix(".git"))[-2:]) if url else None


def list_worktrees(repo: Path) -> list[dict[str, Any]]:
    out = git(repo, "worktree", "list", "--porcelain")
    if out is None:
        raise BoardError(f"{repo} is not a git repository")
    rows = []
    for i, block in enumerate(out.split("\n\n")):
        d: dict[str, str] = {}
        for ln in block.splitlines():
            key, _, value = ln.partition(" ")
            d[key] = value
        if i == 0 or "worktree" not in d or "prunable" in d or "bare" in d:
            continue
        rows.append(
            {
                "path": d["worktree"],
                "branch": d.get("branch", "").removeprefix("refs/heads/") or None,
            }
        )
    return rows


def git_touched(path: str) -> float | None:
    """When git last wrote the worktree's index or HEAD."""
    try:
        text = (Path(path) / ".git").read_text()
        gitdir = Path(text.split("gitdir:", 1)[1].strip())
    except (OSError, IndexError):
        return None
    if not gitdir.is_absolute():
        gitdir = (Path(path) / gitdir).resolve()
    times = [
        p.stat().st_mtime for p in (gitdir / "index", gitdir / "HEAD") if p.exists()
    ]
    return max(times) if times else None


def session_cwds(projects: Path, since: float | None) -> list[dict[str, Any]]:
    """For each top-level Claude session file: its id, mtime, first and last cwd, every cwd."""
    out = []
    for f in projects.glob("*/*.jsonl"):
        try:
            mtime = f.stat().st_mtime
            if since and mtime < since:
                continue
            data = f.read_bytes()
        except OSError:
            continue
        cwds = []
        for m in CWD.finditer(data):
            try:
                cwd = json.loads(b'"' + m.group(1) + b'"')  # undo \" and \\ escapes
            except ValueError:
                continue
            cwds.append(cwd)
        if cwds:
            out.append(
                {
                    "session": f.stem,
                    "mtime": mtime,
                    "first": cwds[0],
                    "last": cwds[-1],
                    "all": set(cwds),
                }
            )
    return out


def inside(cwd: str, path: str) -> bool:
    return cwd == path or cwd.startswith(path.rstrip("/") + "/")


def pr_states(repo: Path) -> dict[str, dict[str, Any]] | None:
    r = (
        subprocess.run(
            [
                "gh",
                "pr",
                "list",
                "--state",
                "all",
                "--limit",
                PR_LIMIT,
                "--json",
                "number,state,headRefName,headRefOid",
            ],
            cwd=repo,
            check=False,
            capture_output=True,
            text=True,
        )
        if _have("gh")
        else None
    )
    if r is None or r.returncode != 0:
        return None
    try:
        prs = json.loads(r.stdout)
    except ValueError:
        return None
    best: dict[str, dict[str, Any]] = {}
    rank = {"OPEN": 3, "MERGED": 2, "CLOSED": 1}  # an open PR on a reused branch wins
    for p in prs:
        b = p.get("headRefName") or ""
        if b and (
            b not in best or rank.get(p["state"], 0) > rank.get(best[b]["state"], 0)
        ):
            best[b] = p
    return best


def _have(cmd: str) -> bool:
    return any(
        (Path(d) / cmd).is_file()
        for d in os.environ.get("PATH", "").split(os.pathsep)
        if d
    )


def recover(
    repo: Path, since: float | None, base: str, projects: Path
) -> list[dict[str, Any]]:
    worktrees = list_worktrees(repo)
    base_sha = git(repo, "rev-parse", "--verify", "-q", f"{base}^{{commit}}")
    if not base_sha:
        raise BoardError(
            f"--base {base!r} is not a ref in {repo}; pass the main branch's ref"
        )
    prs = pr_states(repo)
    sessions = session_cwds(projects, since) if projects.is_dir() else []
    found = []
    for w in worktrees:
        path = w["path"]
        if not Path(path).is_dir():
            continue
        mine = [s for s in sessions if any(inside(c, path) for c in s["all"])]
        touched = git_touched(path)
        if since and not mine and (touched or 0) < since:
            continue
        status = git(path, "status", "--porcelain")
        dirty = len(status.splitlines()) if status else 0
        ahead_s = git(path, "rev-list", "--count", f"{base_sha}..HEAD")
        ahead = int(ahead_s) if ahead_s and ahead_s.isdigit() else 0
        # pushed: the branch's own ref on the remote holds HEAD (its upstream may be origin/main)
        remote = base.split("/", 1)[0] if "/" in base else "origin"
        theirs = f"refs/remotes/{remote}/{w['branch']}" if w["branch"] else None
        unpushed_s = (
            git(path, "rev-list", "--count", f"{theirs}..HEAD")
            if theirs and git(path, "rev-parse", "--verify", "-q", theirs) is not None
            else None
        )
        pr = (prs or {}).get(w["branch"] or "")
        state = pr["state"] if pr else (None if prs is not None else "unknown")
        # a merged or closed PR settles the branch only when HEAD has nothing past that PR's head
        settled = (
            state in ("MERGED", "CLOSED")
            and bool(pr.get("headRefOid"))
            and git(path, "merge-base", "--is-ancestor", "HEAD", pr["headRefOid"])
            is not None
        )
        if not dirty and not (ahead and not settled):
            continue
        last = (git(path, "log", "-1", "--format=%h%x09%cI%x09%s") or "").split("\t")
        best = (
            max(mine, key=lambda s: s["mtime"]) if mine else None
        )  # the newest session
        ended = bool(best and inside(best["last"], path))
        found.append(
            {
                "worktree": path,
                "branch": w["branch"],
                "dirty": dirty,
                "ahead": ahead,
                "pushed": None if unpushed_s is None else unpushed_s == "0",
                "pr": pr["number"] if pr else None,
                "pr_state": state.lower() if state else None,
                "last_commit": {"sha": last[0], "at": last[1], "subject": last[2]}
                if len(last) == 3
                else None,
                "session": None
                if not best
                else {
                    "id": best["session"],
                    "at": datetime.fromtimestamp(best["mtime"], UTC).isoformat(
                        timespec="seconds"
                    ),
                    "ended_there": bool(ended),
                    "resume": f"cd {shlex.quote(best['first'])} && claude --resume {best['session']}",
                },
            }
        )
    return sorted(
        found, key=lambda r: (r["session"] or {}).get("at") or "", reverse=True
    )


def cmd_recover(run: Path | None, args: argparse.Namespace) -> int:
    repo = Path(args.repo).expanduser().resolve()
    since = None
    if args.since:
        try:
            since = datetime.fromisoformat(args.since).astimezone().timestamp()
        except ValueError:
            raise BoardError(f"--since {args.since!r} is not a date (YYYY-MM-DD)")
    if args.base is None:
        args.base = default_base(repo)
    rows = recover(repo, since, args.base, Path(args.projects).expanduser())
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        print(f"{len(rows)} worktrees with unfinished work in {repo}")
        for r in rows:
            pr = (
                f"PR {r['pr']} {r['pr_state']}"
                if r["pr"]
                else f"no PR{' (gh failed)' if r['pr_state'] == 'unknown' else ''}"
            )
            pushed = {True: "pushed", False: "not all pushed", None: "never pushed"}[
                r["pushed"]
            ]
            print(
                f"\n{r['branch'] or '(detached)'}  ·  {r['dirty']} changed files · {r['ahead']} commits past {args.base} · {pushed} · {pr}"
            )
            print(f"  worktree: {r['worktree']}")
            if r["last_commit"]:
                c = r["last_commit"]
                print(f"  last commit: {c['sha']} {local(c['at'])} {c['subject'][:80]}")
            s = r["session"]
            if s:
                print(
                    f"  session: {s['id']} last active {local(s['at'])}{' (ended there)' if s['ended_there'] else ' (visited)'}"
                )
                print(f"  resume: {s['resume']}")
    if args.add:
        if run is None:
            raise BoardError("--add needs --run (or TEAM_RUN)")
        seat = seat_of(args, run)

        def build(tickets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
            # one take-over per worktree (compared resolved) and per branch still being worked
            have = {
                str(Path(t["worktree"]).resolve())
                for t in tickets.values()
                if t["worktree"]
            }
            live = {
                t["branch"]
                for t in tickets.values()
                if t["branch"] and t["state"] != "done"
            }
            new, taken_ids = [], set(tickets)
            for r in rows:
                if str(Path(r["worktree"]).resolve()) in have or (
                    r["branch"] and r["branch"] in live
                ):
                    continue
                tid = next_id({k: {} for k in taken_ids})
                taken_ids.add(tid)
                what = (
                    f"{r['dirty']} changed files, {r['ahead']} commits past {args.base}"
                )
                if r["session"]:
                    what += f"; last session {r['session']['id']} ({r['session']['resume']})"
                new.append(
                    event(
                        seat,
                        "add",
                        tid,
                        title=f"Take over {r['branch'] or Path(r['worktree']).name}",
                        prio=0,
                        branch=r["branch"],
                        worktree=r["worktree"],
                        repo=slug(r["worktree"]),
                        pr=r["pr"],
                    )
                )
                new.append(event(seat, "note", tid, text=what[:300]))
            return new

        added = [e for e in change(run, build) if e["op"] == "add"]
        print(  # stdout stays one JSON document under --json
            f"\nput {len(added)} take-over tickets on the board",
            file=sys.stderr if args.json else sys.stdout,
        )
    return 0


# ------------------------------------------------------------------------------------------ main


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="board.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--run", help="run folder (default: env TEAM_RUN)")
    p.add_argument("--seat", help="who is acting (default: env TEAM_SEAT)")
    sub = p.add_subparsers(dest="cmd", required=True)

    def command(name: str, help: str, seat: bool = True) -> argparse.ArgumentParser:
        c = sub.add_parser(name, help=help)
        c.add_argument("--run", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
        if (
            seat
        ):  # before or after the subcommand; SUPPRESS keeps a value given before it
            c.add_argument("--seat", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
        return c

    def place(c: argparse.ArgumentParser) -> None:
        c.add_argument("--branch")
        c.add_argument("--worktree")
        c.add_argument("--pr", type=int)

    c = command(
        "watch", "keep the seats and the views in step with the open tabs", seat=False
    )
    c.add_argument("--every", type=float, default=10)
    c.add_argument("--once", action="store_true")
    c = command("add", "put a new ticket on the board")
    c.add_argument(
        "title",
        help="the title; `-` reads it from stdin, so text from outside (a Linear issue's title) "
        "never passes through the shell: board add --id ENG-42 - <<'TITLE'",
    )
    c.add_argument("--id")
    c.add_argument("--needs", help="ticket ids, comma separated")
    c.add_argument("--prio", type=int, default=50, help="lower is sooner (default 50)")
    c.add_argument("--spec")
    c.add_argument(
        "--followup-of", help="the ticket whose leftover review findings this fixes"
    )
    c.add_argument("--class", dest="cls", help="its step class in team.toml, which sets its rung")
    c.add_argument("--repo", help="OWNER/NAME of the repo its PR goes to")
    c.add_argument("--base", help="the branch its PR goes into")
    place(c)
    c = command("import-epic", "one ticket per spec in an epic folder")
    c.add_argument("folder")
    c = command("scope", "name this run's tickets: take refuses any other (orchestrator or the person)")
    c.add_argument("ids", nargs="+", help="ticket ids, space or comma separated")
    c = command("take", "claim a ticket (the first ready one when no ID)")
    c.add_argument("id", nargs="?")
    c.add_argument(
        "--outside-merged",
        action="store_true",
        help="the outside PRs the named ticket needs are merged (you checked)",
    )
    c = command("note", "one line of progress")
    c.add_argument("id")
    c.add_argument("text")
    c.add_argument("--class", dest="cls", help="change its step class (orchestrator or the person)")
    c.add_argument("--spec", help="attach its spec file (orchestrator or the person)")
    place(c)
    c = command("put", "hand a taken ticket back: review, or done with --done")
    c.add_argument("id")
    c.add_argument("note", nargs="?")
    c.add_argument("--pr", type=int)
    c.add_argument("--done", action="store_true")
    c = command("drop", "put a taken ticket back unfinished")
    c.add_argument("id")
    c.add_argument("why")
    c = command("block", "put a ticket back blocked, or waiting on the person with --human")
    c.add_argument("id")
    c.add_argument("why")
    c.add_argument("--human", action="store_true")
    c.add_argument("--needs", choices=NEEDS, help="what only the person can give; required with --human")
    c = command("done", "close a ticket")
    c.add_argument("id")
    c.add_argument("note", nargs="?")
    c = command("reopen", "send a ticket back to open, with why")
    c.add_argument("id")
    c.add_argument("why")
    c.add_argument("--defect", action="store_true", help="its work was wrong: costs the grade")
    c = command("ran", "run something for real in the ticket's worktree, and record it")
    c.add_argument("id")
    c.add_argument("command", nargs=argparse.REMAINDER, help="the command; its options are its own")
    c = command("norun", "nothing in this ticket can be run (orchestrator or the person)")
    c.add_argument("id")
    c.add_argument("why")
    for name, help in (
        ("hold", "stop a seat: it ships nothing until released (orchestrator or the person)"),
        ("release", "end a seat's holds (orchestrator or the person)"),
    ):
        c = command(name, help)
        c.add_argument("to", metavar="SEAT")
        c.add_argument("why")
        if name == "hold":
            c.add_argument("--mistake", type=int, metavar="N", help="its one reason: it ends when the seat answers N")
    c = command("answer", "what you did about a mistake the second AI called out, or why it is none")
    c.add_argument("n", type=int, help="its number on the board")
    c.add_argument("text")
    c = command("wrong", "strike a mistake the second AI got wrong (orchestrator or the person)")
    c.add_argument("n", type=int, help="its number on the board")
    c.add_argument("why")
    c = command("round", "a review round that ended, and its cause (orchestrator or the person)")
    c.add_argument("id")
    c.add_argument("cause", choices=CAUSES)
    c.add_argument("text", help="one line: what the round was about")
    c = command("handoff", "a ticket's handoff; alone, the project issue's text", seat=False)
    c.add_argument("id", nargs="?")
    c.add_argument("text", nargs="?", help="its state; what's left; the next step")
    c.add_argument("--seat", dest="of", help="with no ticket, the seat whose history to print")
    c = command("left", "what stops the team from ending; exit 1 while anything does")
    mode = c.add_mutually_exclusive_group()
    mode.add_argument("--end", action="store_true", help="when nothing is left, close the board to changes")
    mode.add_argument("--resume", action="store_true", help="open a board that --end closed")
    c = command("comment", "comment on a ticket (Postgres runs)")
    c.add_argument("id")
    c.add_argument("text", help="the comment, or - to read it from stdin")
    c = command("comments", "print a ticket's comments (Postgres runs)")
    c.add_argument("id")
    c.add_argument("--json", action="store_true")
    c = command(
        "outcome",
        "record a ticket's merged PR, read from GitHub (orchestrator or the person)",
    )
    c.add_argument("id")
    c.add_argument("--pr", type=int)
    c.add_argument(
        "--followup-of", help="the ticket whose leftover review findings this fixed"
    )
    c.add_argument(
        "--repo", help="OWNER/NAME (default: the repo of the ticket's worktree)"
    )
    c = command(
        "regression", "record that merged work broke something; opens an audit ticket"
    )
    c.add_argument("id")
    c.add_argument("evidence", help="what broke and where it shows")
    c = command(
        "backfill", "record the outcome of every put-back ticket whose PR merged"
    )
    c.add_argument(
        "--repo", help="OWNER/NAME (default: the repo of each ticket's worktree)"
    )
    c = command(
        "grade",
        "a note on a ticket that was put back, or with --deduct a judged deduction "
        "(orchestrator or the person)",
    )
    c.add_argument("id")
    c.add_argument("note", help="the note; with --deduct, the event that shows it")
    c.add_argument("--deduct", metavar="CODE", help=f"one of: {', '.join(DEDUCTIONS)}")
    c.add_argument(
        "--for", dest="for_seat", help="the seat charged (default: the ticket's last holder)"
    )
    c = command("finding", "a valid review finding and the defect class the model named")
    c.add_argument("id")
    c.add_argument("defect", nargs="?", help="a number from the list, or the class in a few words")
    c.add_argument("--new", metavar="WHY", help="a class not on the list: why it is different")
    c = command("ruling", "the orchestrator's ruling on a ticket")
    c.add_argument("id")
    c.add_argument("kind", choices=["redesign"])
    c.add_argument("text", help="what changes")
    c = command("reassign", "move a ticket to another seat (orchestrator or the person)")
    c.add_argument("id")
    c.add_argument("to", metavar="SEAT")
    c.add_argument("why")
    c.add_argument(
        "--outside-merged",
        action="store_true",
        help="the outside PRs an open ticket needs are merged (you checked)",
    )
    c = command("size", "a ticket's changed lines against team.toml's max_pr_lines")
    c.add_argument("id")
    c.add_argument("--base")
    c.add_argument("--lines", type=int, help="check a planned count instead (Stop 1)")
    c = command("ready", "the facts a ready claim rests on, read from GitHub")
    c.add_argument("pr", type=int)
    c.add_argument("--repo", help="OWNER/NAME (default: the repo of the ticket's worktree)")
    c.add_argument(
        "--without",
        action="append",
        default=[],
        metavar="BOT",
        help="do not wait for this review bot (repeatable): you judge it cannot review",
    )
    for name, help in (
        ("show", "print the board, or one ticket"),
        ("cards", "print the report cards"),
    ):
        c = command(name, help)
        c.add_argument("--json", action="store_true")
        if name == "show":
            c.add_argument("id", nargs="?", help="one ticket: its fields and every line recorded on it")
    command("render", "rebuild board.md and board.html", seat=False)
    c = command(
        "recover", "worktrees with unfinished work, and the session that was in each"
    )
    c.add_argument("--repo", required=True)
    c.add_argument("--since", help="YYYY-MM-DD")
    c.add_argument("--base")
    c.add_argument("--projects", default="~/.claude/projects")
    c.add_argument("--json", action="store_true")
    c.add_argument(
        "--add",
        action="store_true",
        help="put a take-over ticket on the board for each",
    )
    return p


HANDLERS = {
    "add": cmd_add,
    "import-epic": cmd_import_epic,
    "scope": cmd_scope,
    "take": cmd_take,
    "note": cmd_note,
    "put": cmd_put,
    "drop": cmd_drop,
    "block": cmd_block,
    "done": cmd_done,
    "reopen": cmd_reopen,
    "ran": cmd_ran,
    "norun": cmd_norun,
    "hold": cmd_hold,
    "release": cmd_release,
    "answer": cmd_answer,
    "wrong": cmd_wrong,
    "round": cmd_round,
    "handoff": cmd_handoff,
    "left": cmd_left,
    "outcome": cmd_outcome,
    "regression": cmd_regression,
    "backfill": cmd_backfill,
    "grade": cmd_grade,
    "finding": cmd_finding,
    "ruling": cmd_ruling,
    "reassign": cmd_reassign,
    "size": cmd_size,
    "ready": cmd_ready,
    "comment": cmd_comment,
    "comments": cmd_comments,
    "show": cmd_show,
    "cards": cmd_cards,
    "render": cmd_render,
    "watch": cmd_watch,
}


def own_flags(args: argparse.Namespace) -> None:
    """Take the board's own --run and --seat out of `ran`'s command when all else in it is one quoted
    shell line. An unquoted command keeps every option: `vitest --run` is its own."""
    p = argparse.ArgumentParser(add_help=False, allow_abbrev=False, exit_on_error=False)
    p.add_argument("--run", default=args.run)
    p.add_argument("--seat", default=args.seat)
    try:
        own, rest = p.parse_known_args(args.command)
    except argparse.ArgumentError:  # one with no value: the command's
        return
    if len(rest) == 1 and len(rest[0].split()) > 1:
        args.run, args.seat, args.command = own.run, own.seat, rest


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "ran":
        own_flags(args)
    run_s = args.run or os.environ.get("TEAM_RUN")
    run = Path(run_s).expanduser().resolve() if run_s else None
    try:
        if args.cmd == "recover":
            return cmd_recover(run, args)
        if run is None:
            raise BoardError("which run? pass --run RUN_DIR or set TEAM_RUN")
        if args.cmd != "watch" and not run.is_dir():  # watch stops when it goes
            raise BoardError(f"run folder {run} is missing: pass the run's full folder path, not its id")
        return HANDLERS[args.cmd](run, args)
    except TooLong as e:
        print(f"board: {e}; the file goes under {run / 'plans'}/", file=sys.stderr)
        return 2
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    except (BoardError, pg.PgError) as e:
        print(f"board: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
