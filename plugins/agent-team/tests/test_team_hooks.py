"""hooks/team_start.py, what a session is told as it starts, and hooks/team_stop.py, what keeps a
seat going as it ends its turn."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
for folder in ("scripts", "hooks"):
    sys.path.insert(0, str(PLUGIN / folder))
import board
import holds
import store
import team_start
import team_stop
from test_board_rules import b, run  # noqa: F401  (run is a fixture)

ORCH = ("--seat", "orchestrator")


@pytest.fixture
def start(run, monkeypatch, capsys):
    """What a session of `seat` is told as it starts, from `source` (startup, resume, clear, compact)."""

    def call(seat: str, source: str = "startup") -> str:
        monkeypatch.setenv("TEAM_RUN", str(run))
        monkeypatch.setenv("TEAM_SEAT", seat)
        body = {"hook_event_name": "SessionStart", "session_id": "s1", "cwd": str(run), "source": source}
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(body)))
        capsys.readouterr()
        assert team_start.main() == 0
        return json.loads(capsys.readouterr().out)["hookSpecificOutput"]["additionalContext"]

    return call




def test_a_research_ticket_in_review_needs_no_pr(run, start):
    b(run, "add", "a note", "--class", "research", *ORCH)
    b(run, "take", "T1", "--seat", "agent2")
    assert b(run, "put", "T1", "--seat", "agent2") == 0
    assert "Your ticket is T1" in start("agent2")


def test_a_resumed_seat_that_never_read_its_skills_is_given_them_again(run, start):
    b(run, "add", "work", "--class", "build", *ORCH)
    b(run, "take", "T1", "--seat", "agent2")
    again = start("agent2", "resume")  # the session ended before it opened any
    assert "SKILL.md" in again and "You read your skills earlier" not in again


def test_after_a_compaction_a_seat_is_given_the_counted_rules_not_every_skill(run, start):
    b(run, "add", "work", "--class", "build", *ORCH)
    b(run, "take", "T1", "--seat", "agent2")
    first = start("agent2")
    for skill in board.wanted_skills(board.fold(board.read_events(run)[0]), "agent2"):  # it read them all
        board.change(run, lambda _, s=skill: [board.event("agent2", "read", board.NO_TICKET, skill=s, session="s1")])
    assert "SKILL.md" in first and "Limits:" not in first
    for source in ("compact", "resume"):
        again = start("agent2", source)
        assert "SKILL.md" not in again and "Limits:" in again and "## Claims" not in again
        assert "A claim that something is absent" in again and "Your ticket is T1" in again


def earlier_run(run: Path, monkeypatch) -> list[dict]:
    """T1 taken by agent2 with PR 7 open and T2 still taken by agent3, all in run r1; the hooks now
    run in r2."""
    b(run, "add", "work", "--class", "build", *ORCH)
    b(run, "add", "more", "--class", "build", *ORCH)
    b(run, "take", "T1", "--seat", "agent2")
    b(run, "put", "T1", "--pr", "7", "--seat", "agent2")
    b(run, "take", "T2", "--seat", "agent3")
    log = [e | {"run_id": "r1"} for e in board.read_events(run)[0]]
    monkeypatch.setattr(board, "read_events", lambda r: (log, 0))
    monkeypatch.setattr(team_start, "run_id", lambda r: "r2")
    return log


def test_a_ticket_an_earlier_run_left_neither_keeps_a_seat_going_nor_is_named_to_it(run, start, monkeypatch):
    log = earlier_run(run, monkeypatch)
    monkeypatch.setattr(board, "pr_checked", lambda r, t: "2 open review threads")
    monkeypatch.setattr(holds, "left_running", lambda worktree, seat, r: [])
    assert team_stop.unfinished(run, "agent2") is None
    assert "Your ticket is" not in start("agent2") and "Your ticket is" not in start("agent3")
    log.append(board.event("orchestrator", "reassign", "T1", to="agent2") | {"run_id": "r2"})  # this run picks it up
    assert team_stop.unfinished(run, "agent2") == "PR 7 (T1) has 2 open review threads"


def ps(seat: str, worktree: Path, run: Path):
    """holds.output for `git push` running as process 41 in `worktree`, started by `seat` of `run`."""

    def output(argv: list[str]) -> str:
        if argv[:2] == ["ps", "ax"]:
            return "   41 git push -u origin fix\n   42 node server.js\n"
        if argv[0] == "lsof":
            return f"p41\nfcwd\nn{worktree}\n"
        return f"git push -u origin fix TEAM_SEAT={seat} TEAM_RUN={run} HOME=/x" if argv[-1] == "41" else ""

    return output


def test_an_open_thread_waits_while_the_seats_own_push_runs(run, monkeypatch, tmp_path):
    wt = tmp_path / "wt"
    wt.mkdir()
    b(run, "add", "work", "--class", "build", "--worktree", str(wt), *ORCH)
    b(run, "take", "T1", "--seat", "agent2")
    b(run, "put", "T1", "--pr", "7", "--seat", "agent2")
    monkeypatch.setattr(board, "pr_checked", lambda r, t: "2 open review threads")
    monkeypatch.setattr(holds, "left_running", lambda worktree, seat, r: [])
    monkeypatch.setattr(holds, "output", ps("agent2", wt, run))
    assert team_stop.unfinished(run, "agent2") is None  # its pre-push hook is still on the fix
    monkeypatch.setattr(holds, "output", ps("agent3", wt, run))  # someone else's push
    assert team_stop.unfinished(run, "agent2") == "PR 7 (T1) has 2 open review threads"


def test_only_the_pr_of_the_ticket_a_seat_holds_now_keeps_it_going(run, monkeypatch):
    b(run, "add", "a", "--class", "build", *ORCH)
    b(run, "add", "b", "--class", "build", *ORCH)
    b(run, "take", "T1", "--seat", "agent2")
    b(run, "put", "T1", "--pr", "7", "--seat", "agent2")
    monkeypatch.setattr(board, "pr_checked", lambda r, t: "2 open review threads")
    monkeypatch.setattr(holds, "left_running", lambda worktree, seat, r: [])
    assert team_stop.unfinished(run, "agent2") == "PR 7 (T1) has 2 open review threads"  # A in review
    monkeypatch.setattr(board, "pr_checked", lambda r, t: None)  # A was clear when it took B
    assert b(run, "take", "T2", "--seat", "agent2") == 0
    monkeypatch.setattr(board, "pr_checked", lambda r, t: "2 open review threads")  # threads came later
    assert team_stop.unfinished(run, "agent2") is None  # B has no PR; A's no longer keeps it going


@pytest.mark.parametrize(
    "gate_seat, gate_wt, waits",
    [("agent2", "wt", True), ("agent3", "wt", False), ("agent2", "wt-ui", False)],
)
def test_a_push_gate_counts_only_the_seats_own_in_its_worktree(run, monkeypatch, tmp_path, gate_seat, gate_wt, waits):
    wt = tmp_path / "wt"
    wt.mkdir()
    b(run, "add", "work", "--class", "build", "--worktree", str(wt), *ORCH)
    b(run, "take", "T1", "--seat", "agent2")
    b(run, "put", "T1", "--pr", "7", "--seat", "agent2")
    monkeypatch.setattr(board, "pr_checked", lambda r, t: "2 open review threads")
    monkeypatch.setattr(holds, "left_running", lambda worktree, seat, r: [])

    def output(argv: list[str]) -> str:
        if argv[:2] == ["ps", "ax"]:
            return f"   51 sh gate {tmp_path / gate_wt}/src {run}/scratch/{gate_seat}/gate.log\n"
        return f"sh gate TEAM_SEAT={gate_seat} TEAM_RUN={run} HOME=/x" if argv[-1] == "51" else ""

    monkeypatch.setattr(holds, "output", output)
    assert (team_stop.unfinished(run, "agent2") is None) is waits


def test_checks_on_a_blocked_ticket_do_not_keep_its_seat_going(run, monkeypatch):
    b(run, "add", "work", "--class", "build", *ORCH)
    b(run, "take", "T1", "--seat", "agent2")
    b(run, "put", "T1", "--pr", "7", "--seat", "agent2")
    monkeypatch.setattr(board, "pr_checked", lambda r, t: "failing checks")
    monkeypatch.setattr(holds, "left_running", lambda worktree, seat, r: [])
    assert team_stop.unfinished(run, "agent2") == "PR 7 (T1) has failing checks"  # not blocked
    ruled = [
        board.event("orchestrator", "block", "T1", text="red is ruled fine"),
        board.event("orchestrator", "reassign", "T1", to="agent2"),
    ]
    board.change(run, lambda _: ruled)
    assert team_stop.unfinished(run, "agent2") is None


def stop(run, monkeypatch, seat: str, *argv: str, body: dict | None = None) -> int:
    monkeypatch.setenv("TEAM_RUN", str(run))
    monkeypatch.setenv("TEAM_SEAT", seat)
    monkeypatch.setattr(sys, "argv", ["team_stop.py", *argv])
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(body or {"session_id": "s1", "cwd": str(run)})))
    return team_stop.main()


def test_a_failed_turn_tells_the_orchestrator_once_and_never_blocks(run, monkeypatch, capsys):
    sent: list[tuple[str, str, bool]] = []
    monkeypatch.setattr(
        team_stop.minder, "send", lambda r, seat, text, by="minder", landed=False: sent.append((seat, text, landed)) or True
    )
    body = {"error": "authentication_failed", "error_details": "This session belongs to another account"}
    assert stop(run, monkeypatch, "agent1", "--failure", body=body) == 0
    assert len(sent) == 1 and sent[0][0] == "orchestrator" and sent[0][2] is True
    assert "agent1 stopped on an error: authentication_failed: This session belongs" in sent[0][1]
    assert capsys.readouterr().out == ""  # nothing that keeps the seat going
    assert stop(run, monkeypatch, "orchestrator", "--failure", body=body) == 0
    assert len(sent) == 1


@pytest.mark.parametrize("lands", [True, False])
def test_a_failed_turns_notice_is_left_for_the_minder_only_when_it_did_not_land(run, monkeypatch, lands):
    monkeypatch.setattr(team_stop.minder, "send", lambda r, seat, text, by="minder", landed=False: lands)
    assert stop(run, monkeypatch, "agent1", "--failure", body={"error": "rate_limit"}) == 0
    left = [e for e in board.read_events(run)[0] if e["op"] == "stopped"]
    assert [e["for_seat"] for e in left] == ([] if lands else ["agent1"])


def test_the_same_todo_keeps_a_seat_going_once(run, monkeypatch, capsys):
    monkeypatch.setattr(team_stop, "check", lambda r, seat, call: None)
    todo = {"now": "PR 44 (T1) has 3 open review threads"}
    monkeypatch.setattr(team_stop, "unfinished", lambda r, seat: todo["now"])

    def blocks() -> bool:
        capsys.readouterr()
        assert stop(run, monkeypatch, "agent2") == 0
        return '"decision": "block"' in capsys.readouterr().out

    assert blocks() is True
    assert blocks() is False  # said once already
    todo["now"] = "PR 44 (T1) has 4 open review threads"
    assert blocks() is True


def test_the_orchestrator_is_kept_going_once_while_seats_are_free_beside_ready_tickets(run, monkeypatch, capsys):
    monkeypatch.setattr(team_stop, "check", lambda r, seat, call: None)
    tabs = {"orchestrator": "surface:1", "agent1": "surface:2", "agent2": "surface:3"}
    monkeypatch.setattr(board, "live_tabs", lambda r: tabs)

    def kept() -> str:
        capsys.readouterr()
        assert stop(run, monkeypatch, "orchestrator") == 0
        out = capsys.readouterr().out
        return json.loads(out)["reason"] if out else ""

    assert kept() == ""  # nothing ready
    b(run, "add", "work", "--class", "build", *ORCH)
    reason = kept()
    assert "agent1, agent2 free, 1 ticket ready" in reason and "team assign" in reason and "board block" in reason
    assert kept() == ""  # the same list a second time: it chose to stop
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "add", "more", "--class", "build", *ORCH)
    assert "agent2 free, 1 ticket ready: T2." in kept()  # a new list keeps it going again
    b(run, "block", "T2", "waits", *ORCH)
    b(run, "add", "in its place", "--class", "build", *ORCH)
    assert kept() == ""  # as many, and only the id is new
    b(run, "reopen", "T2", "go on", *ORCH)
    assert "agent2 free, 2 tickets ready: T2, T3." in kept()
    b(run, "block", "T3", "waits", *ORCH)
    b(run, "take", "T2", "--seat", "agent2")
    b(run, "add", "third", "--class", "build", *ORCH)
    assert kept() == ""  # no free seat


def test_the_orchestrator_is_kept_going_once_while_most_seats_are_free_and_nothing_is_ready(run, monkeypatch, capsys):
    monkeypatch.setattr(team_stop, "check", lambda r, seat, call: None)
    tabs = {"orchestrator": "s:1", "board": "s:2", "agent1": "s:3", "agent2": "s:4", "agent3": "s:5", "sam@vm:/srv/x": "s:6"}
    monkeypatch.setattr(board, "live_tabs", lambda r: tabs)

    def kept() -> str:
        capsys.readouterr()
        assert stop(run, monkeypatch, "orchestrator") == 0
        out = capsys.readouterr().out
        return json.loads(out)["reason"] if out else ""

    for n in range(1, 7):
        b(run, "add", f"work {n}", "--class", "build", *ORCH)
    b(run, "block", "T4", "after T1.", *ORCH)
    b(run, "block", "T5", "waits on T1 and T2", *ORCH)
    b(run, "block", "T6", "T10 is another board's; the vendor answers in 1 week", *ORCH)
    b(run, "block", "T3", "a person's word", *ORCH)
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "take", "T2", "--seat", "agent2")
    assert kept() == ""  # one of three free
    b(run, "done", "T1", *ORCH)
    reason = kept()
    assert "most seats are free and no ticket is ready (1 done so far): T4 (its wait on T1 is over). Reopen" in reason
    assert "the project's next ticket" in reason and "team assign" not in reason and "sam@vm" not in reason
    assert kept() == ""  # the same list
    b(run, "note", "T4", "still here", *ORCH)
    assert kept() == ""
    b(run, "done", "T2", *ORCH)
    assert "(2 done so far): T4 (its wait on T1 is over), T5 (its wait on T1, T2 is over). Reopen" in kept()
    b(run, "done", "T5", *ORCH)
    hold = board.event("orchestrator", "hold", board.NO_TICKET, rule="stop", for_seat="orchestrator", text="wait")
    board.change(run, lambda _: [hold])
    assert kept() == ""  # held


def test_the_free_seats_line_names_every_ready_ticket(run, monkeypatch, capsys):
    monkeypatch.setattr(team_stop, "check", lambda r, seat, call: None)
    monkeypatch.setattr(board, "live_tabs", lambda r: {"orchestrator": "surface:1", "agent1": "surface:2"})
    for n in range(7):
        b(run, "add", f"work {n}", "--class", "build", *ORCH)
    capsys.readouterr()
    assert stop(run, monkeypatch, "orchestrator") == 0
    assert "agent1 free, 7 tickets ready: T1, T2, T3, T4, T5, T6, T7." in capsys.readouterr().out


def test_a_held_orchestrator_or_an_unreadable_board_lets_the_orchestrator_stop(run, monkeypatch, capsys):
    monkeypatch.setattr(team_stop, "check", lambda r, seat, call: None)
    monkeypatch.setattr(board, "live_tabs", lambda r: {"orchestrator": "surface:1", "agent1": "surface:2"})
    b(run, "add", "work", "--class", "build", *ORCH)
    capsys.readouterr()
    assert stop(run, monkeypatch, "orchestrator") == 0 and "agent1 free" in capsys.readouterr().out
    hold = board.event("orchestrator", "hold", board.NO_TICKET, rule="stop", for_seat="orchestrator", text="wait")
    board.change(run, lambda _: [hold])
    capsys.readouterr()
    assert stop(run, monkeypatch, "orchestrator") == 0 and capsys.readouterr().out == ""

    def unreadable(r):
        raise board.BoardError("no board")

    monkeypatch.setattr(board, "read_events", unreadable)
    assert stop(run, monkeypatch, "orchestrator") == 0 and capsys.readouterr().out == ""


@pytest.mark.parametrize(
    ("entry", "folder", "child"),
    [("sdk-cli", ".claude/projects/p", True), ("sdk-ts", ".claude/projects/p", True), ("cli", ".claude/projects/p", False),
     # another CLI's seat, which inherited the variable from the terminal it was started in
     ("sdk-cli", ".codex/sessions/2026", False), ("sdk-cli", ".pi/agent/sessions/--x-.claude-worktrees-y--", False)],
)  # fmt: skip
def test_a_headless_claude_a_seats_script_started_is_no_seat(run, monkeypatch, capsys, tmp_path, entry, folder, child):
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", entry)
    monkeypatch.setenv("TEAM_RUN", str(run))
    monkeypatch.setenv("TEAM_SEAT", "agent2")
    checked, sent, recorded = [], [], []
    monkeypatch.setattr(team_stop, "check", lambda r, seat, call: checked.append(seat))
    monkeypatch.setattr(team_stop, "unfinished", lambda r, seat: "mistake 1 has no answer")
    monkeypatch.setattr(team_stop.minder, "send", lambda r, seat, text, by="minder", landed=False: sent.append(text) or True)
    monkeypatch.setattr(store.store_for(run).__class__, "add_session", lambda self, *a: recorded.append(a))
    body = {"session_id": "s1", "cwd": str(run), "transcript_path": str(tmp_path / folder / "s1.jsonl")}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(body)))
    assert team_start.main() == 0
    assert ("You are seat agent2" in capsys.readouterr().out) is not child and len(recorded) == (not child)
    assert stop(run, monkeypatch, "agent2", body=body) == 0
    assert ("mistake 1 has no answer" in capsys.readouterr().out) is not child and len(checked) == (not child)
    assert stop(run, monkeypatch, "agent2", "--failure", body=body | {"error": "rate_limit"}) == 0
    assert len(sent) == (not child)
