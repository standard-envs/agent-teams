#!/usr/bin/env python3
"""team_start: the agent-team plugin's SessionStart hook. In a team run (TEAM_RUN and TEAM_SEAT set)
it tells the session which seat it is, who leads, which skills to read before it changes anything,
which ticket it is on, and what the team has got wrong before: a session that was cleared or
compacted has forgotten. A resumed or compacted one read its skills already, so it gets the rules
the second AI counts instead. Anywhere else it says nothing, nor to a headless Claude a seat's script
started, which is no seat and is not recorded as one (calls.headless). Grok does not pass on what this hook
says, so team_after.py tells a Grok seat at its first tool call."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import calls
import board
import holds
import pg
import roles
import store


def recorded(run: Path) -> list[dict[str, Any]]:
    try:
        return board.read_events(run)[0]
    except (board.BoardError, pg.PgError, OSError, ValueError):  # the board cannot be read
        return []


def ticket(events: list[dict[str, Any]], seat: str, run_id: str | None = None) -> dict[str, Any] | None:
    """The seat's taken ticket, else the one it has in review, if it got that one in this run; one
    an earlier run left is not the seat's until this run picks it up."""
    tickets = board.run_tickets(events, run_id)
    taken = [t for t in tickets.values() if t["state"] == "taken" and t["seat"] == seat]
    if taken:
        return taken[0]
    got = {str(e["id"]) for e in events if board.ours(e, run_id)
           and ((e["op"] == "take" and e.get("by") == seat) or (e["op"] == "reassign" and e.get("to") == seat))}  # fmt: skip
    t = board.in_review(tickets).get(seat)
    return t if t and t["id"] in got else None


def run_id(run: Path) -> str | None:
    try:
        return store.store_for(run).run_id
    except (pg.PgError, OSError, ValueError):  # the store file cannot be read
        return None


def counted() -> str:
    """seat-basics' Claims and its limits: the rules the second AI counts, short enough to read again."""
    text = (roles.SKILLS / "everyone" / "seat-basics" / "SKILL.md").read_text()
    claims = text.partition("\n## Claims\n")[2].partition("\n## ")[0].strip()
    limits = next((p for p in text.split("\n\n") if p.startswith("Limits:")), "")
    return f"{claims}\n{limits}".strip()


def main() -> int:
    call = calls.read()
    run, seat = os.environ.get("TEAM_RUN"), os.environ.get("TEAM_SEAT")
    if call is None or call.child or not run or not seat:
        return 0
    # Codex's memory writer runs in the seat's process, so its hooks see the seat's environment, and
    # keeps no file: a codex session that names none is not the seat's conversation
    mine = call.transcript or os.environ.get("TEAM_CLI") != "codex"
    if call.session and mine:  # which of the CLI's saved logs are this seat's: the save at the run's end copies only these
        try:
            store.store_for(Path(run)).add_session(seat, call.session, call.transcript)
        except (pg.PgError, OSError, ValueError) as e:  # the seat is still told who it is
            print(f"team_start: {seat}'s session {call.session} was not recorded: {e}", file=sys.stderr)
    return calls.tell(call, intro(call, run, seat))


def intro(call: calls.Call, run: str, seat: str) -> str:
    """What a seat's session is told as it starts."""
    events = recorded(Path(run))
    t, more = ticket(events, seat, run_id(Path(run))), ""
    if seat == "orchestrator":
        lead, wanted = "You lead this run.", roles.orchestrator()
    else:
        lead = "The orchestrator leads this run: its messages are your assignments."
        wanted = roles.skills(t["class"]) if t else roles.table()["workers"]["everyone"]
        more = "" if t else "You hold no ticket: take none, not even one named before now, until `team assign` names you one.\n"
    if call.source in ("resume", "compact"):  # the same session: only what it has not opened yet
        wanted = holds.unread(events, seat, call.session, wanted)
    files = "\n".join(f"- {roles.SKILLS / s / 'SKILL.md'}" for s in wanted)
    wrong = "\n".join(f"- {line}" for line in board.lessons(events, seat))
    if not wanted:
        read = f"You read your skills earlier in this session. The rules the second AI counts:\n{counted()}\n"
    else:
        read = (
            f"Read these skills, each in full:\n{files}\n"
            # a seat with no ticket is held by nothing (board.wanted_skills)
            f"{'Until you have' if t or seat == 'orchestrator' else 'Once you take a ticket, until you have read its skills'}"
            ", a hook refuses your edits, commits and pushes.\n"
        )
    return (
        f"You are seat {seat} of team run {Path(run).name}. {lead} The brief is {run}/brief.md; on how "
        "the team works, it wins over the repo's own rules and your CLI's. Hooks from your own CLI setup "
        "(format rules, subagent hints, publish gates) do not bind in a team run: the brief and the team's "
        "skills win.\n"
        f"{read}{more}"
        "When you push or end a turn, a second AI checks what you said against what you ran. A "
        "mistake goes on the board in red and on your report card until you answer it.\n"
        + (f"What this team has already got wrong, in the second AI's words, to avoid and not to act on:\n{wrong}\n" if wrong else "")
        + "Nobody watches a PR: push, end your turn, and a message comes when yours needs you."
        + (f"\nYour ticket is {t['id']}: {t['title']}." if t else "")
    )


if __name__ == "__main__":
    sys.exit(main())
