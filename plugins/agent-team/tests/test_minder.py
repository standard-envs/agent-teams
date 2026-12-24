"""minder.py: a message that must land, the quiet-seat alert, the hold prompt at a third repeat, waking
on a nudge and its clock, and a server left running told once per change."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import board
import minder
import nudge
import team
from test_board_rules import run  # noqa: F401  (run is a fixture)


def exits(monkeypatch, *codes: int) -> list[list[str]]:
    """team send stands in: each call exits with the next code."""
    calls: list[list[str]] = []
    left = iter(codes)

    def fake(argv, **kw):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, next(left), "", "")

    monkeypatch.setattr(minder.subprocess, "run", fake)
    return calls


def test_a_send_that_must_land_counts_only_a_landed_one(run, monkeypatch):
    exits(monkeypatch, team.UNSEEN, 0, team.UNSEEN)
    assert minder.send(run, "orchestrator", "x", landed=True) is False
    assert minder.send(run, "orchestrator", "x", landed=True) is True
    assert minder.send(run, "orchestrator", "x") is True  # the default is unchanged


def ago(minutes: int) -> str:
    return (datetime.now(UTC) - timedelta(minutes=minutes)).isoformat(timespec="seconds")


def board_with(run, *events) -> None:
    board.change(run, lambda _: list(events))


def taken(run, seat="agent1", minutes=31) -> None:
    add = board.event("orchestrator", "add", "T1", title="a ticket")
    take = board.event(seat, "take", "T1") | {"ts": ago(minutes)}
    board_with(run, add, take)


@pytest.fixture
def screen(monkeypatch):
    """The seat's pane: its state is set by the test, its screen ends on a dialog."""
    state = {"now": "idle"}

    class Term:
        def capture(self, target, lines):
            return "work\nThis session belongs to another account\n\n"

    monkeypatch.setattr(team, "terminal", lambda roster: Term())
    monkeypatch.setattr(team, "pane_state", lambda term, agent: state["now"])
    return state


@pytest.fixture
def sent(monkeypatch):
    out: list[tuple[str, str, bool]] = []
    went = {"ok": True}
    monkeypatch.setattr(
        minder, "send", lambda run, seat, text, by="minder", landed=False: out.append((seat, text, landed)) or went["ok"]
    )
    return out, went


def quiets(run) -> list[dict]:
    return [e for e in board.read_events(run)[0] if e["op"] == "quiet"]


def test_a_quiet_idle_seat_holding_a_ticket_is_reported_once(run, screen, sent):
    out, _ = sent
    taken(run)
    minder.quiet(run)
    assert len(out) == 1 and out[0][0] == "orchestrator" and out[0][2] is True
    assert "agent1 holds T1" in out[0][1] and "another account" in out[0][1]
    assert len(quiets(run)) == 1
    minder.quiet(run)  # nothing new written: nothing sent again
    assert len(out) == 1


@pytest.mark.parametrize("why", ["busy", "no ticket", "recent"])
def test_a_busy_free_or_recent_seat_is_not_reported(run, screen, sent, why):
    out, _ = sent
    if why == "busy":
        screen["now"] = "busy"
        taken(run)
    elif why == "recent":
        taken(run, minutes=5)
    else:
        board_with(run, board.event("agent1", "note", board.NO_TICKET, text="hi") | {"ts": ago(31)})
    minder.quiet(run)
    assert out == [] and quiets(run) == []


def test_a_report_that_did_not_land_is_tried_again(run, screen, sent):
    out, went = sent
    taken(run)
    went["ok"] = False
    minder.quiet(run)
    assert len(out) == 1 and quiets(run) == []
    went["ok"] = True
    minder.quiet(run)
    assert len(out) == 2 and len(quiets(run)) == 1


def leads(run, monkeypatch, times: int, to: str = "orchestrator") -> str:
    m = {
        "n": 4, "for_seat": "agent1", "times": times, "kind": "wrong-fact", "what": "said X.",
        "quote": "X", "proof": "", "fix": "Check X.", "told": to == "orchestrator", "lead": False, "answer": None, "about": None,
    }  # fmt: skip
    monkeypatch.setattr(board, "mistakes", lambda run, events: [m])
    monkeypatch.setattr(minder, "record", lambda *a, **k: None)
    out: list[tuple[str, str]] = []
    monkeypatch.setattr(minder, "send", lambda run, seat, text, by="minder", landed=False: out.append((seat, text)) or True)
    minder.tell(run)
    return " ".join(text for seat, text in out if seat == to)


@pytest.mark.parametrize(("times", "nth"), [(2, "2nd"), (3, "3rd"), (11, "11th"), (21, "21st")])
def test_a_repeat_is_named_to_the_orchestrator_with_no_order_to_hold(run, monkeypatch, times, nth):
    said = leads(run, monkeypatch, times)
    assert f"agent1, mistake 4 (wrong-fact, the {nth} of this kind this run): said X." in said
    assert '`board wrong 4 "<why>"`' in said and '`board hold agent1 "<why>"`' in said
    assert "Hold it, with `--mistake 4`, only when what it does next rests on this." in said
    assert "hold it now" not in said and "same mistake" not in said


def test_a_seat_told_of_a_mistake_gets_the_limit_of_its_answer(run, monkeypatch):
    assert "300 characters at most" in leads(run, monkeypatch, 1, to="agent1")


def test_a_seat_given_its_ticket_by_reassign_is_reported(run, screen, sent):
    out, _ = sent
    add = board.event("orchestrator", "add", "T1", title="a ticket")
    given = board.event("orchestrator", "reassign", "T1", to="agent1") | {"ts": ago(31)}
    board_with(run, add, given)
    minder.quiet(run)
    assert len(out) == 1 and "agent1 holds T1" in out[0][1]


def test_a_ticket_an_earlier_run_left_is_not_reported(run, screen, sent, monkeypatch):
    out, _ = sent
    add = board.event("orchestrator", "add", "T1", title="a ticket") | {"run_id": "before"}
    take = board.event("agent1", "take", "T1") | {"ts": ago(31), "run_id": "before"}
    board_with(run, add, take)
    monkeypatch.setattr(minder.store.FileStore, "run_id", "now")
    minder.quiet(run)
    assert out == []


def test_a_failed_turns_notice_that_did_not_land_is_sent_until_it_does(run, sent):
    out, went = sent
    board_with(run, board.event("minder", "stopped", board.NO_TICKET, for_seat="agent1", text="agent1 stopped"))
    went["ok"] = False
    minder.stopped(run)
    assert [t for _, t, _ in out] == ["agent1 stopped"]
    went["ok"] = True
    minder.stopped(run)
    minder.stopped(run)  # told: not sent again
    assert len(out) == 2 and [e["op"] for e in board.read_events(run)[0]][-1] == "stop-told"


# ------------------------------------------------------------------- waking on nudges, and its clock


def mistake(run, seat="agent1", kind="untested-claim") -> None:
    wrong = {"kind": kind, "what": "It ran no tests.", "quote": "All tests pass.", "fix": "Run them."}
    board_with(run, board.event("checker", "mistake", board.NO_TICKET, for_seat=seat, text="x", **wrong))


def running_hold(run, worktree: Path, minutes: int = 11) -> dict:
    add = board.event("orchestrator", "add", "T1", title="a ticket")
    take = board.event("agent1", "take", "T1", worktree=str(worktree))
    hold = board.event("agent1", "hold", board.NO_TICKET, rule="running", for_seat="agent1", about="T1", text="up")
    hold |= {"ts": ago(minutes)}
    board_with(run, add, take, hold)
    return hold


def test_the_minder_looks_again_at_once_when_nudged_even_mid_pass(run, monkeypatch):
    passes, second, third, stop = [], threading.Event(), threading.Event(), threading.Event()

    def look(r):
        passes.append(time.monotonic())
        if len(passes) == 2:
            nudge.nudge(r, "minder", b"t")  # mid-pass: the next wait must not sleep through it
            second.set()
        elif len(passes) == 3:
            third.set()

    monkeypatch.setattr(minder, "tell", look)
    for name in ("nag", "stopped"):
        monkeypatch.setattr(minder, name, lambda r: None)
    monkeypatch.setattr(minder, "quiet", lambda r, only=None: set())
    monkeypatch.setattr(minder, "next_wait", lambda *a, **k: 600.0)
    monkeypatch.setattr(minder.board, "live_reading", lambda r: (None, stop.is_set()))
    t = threading.Thread(target=minder.main, args=(["--run", str(run)],), daemon=True)
    t.start()
    try:
        deadline = time.monotonic() + 1.0
        while not (nudge.fifo_path(run, "minder").exists() and passes):
            assert time.monotonic() < deadline, "the minder made no pipe, or did not look once"
            time.sleep(0.01)
        nudge.nudge(run, "minder", b"t")
        assert second.wait(0.5), "a nudge did not wake the minder"
        assert third.wait(0.5), "a nudge during a pass was lost"
    finally:
        stop.set()
        nudge.nudge(run, "minder", b"t")
        t.join(timeout=1.0)
    assert not t.is_alive()


def test_a_minder_that_cannot_make_its_pipe_says_so_and_looks_every_minute(run, monkeypatch):
    nudge.fifo_path(run, "minder").mkdir(parents=True)  # the run folder cannot hold the pipe there
    said, slept, passes = [], [], [0]

    def over(r):
        passes[0] += 1
        return None, passes[0] > 3

    for name in ("tell", "nag", "stopped"):
        monkeypatch.setattr(minder, name, lambda r: None)
    monkeypatch.setattr(minder, "quiet", lambda r, only=None: set())
    monkeypatch.setattr(minder, "next_wait", lambda *a, **k: 600.0)
    monkeypatch.setattr(minder, "complain", said.append)
    monkeypatch.setattr(minder.time, "sleep", slept.append)
    monkeypatch.setattr(minder.board, "live_reading", over)
    assert minder.main(["--run", str(run)]) == 0
    assert len(said) == 1 and "no wake pipe" in said[0]
    assert slept == [float(minder.EVERY)] * 3


def test_an_idle_minder_sleeps_until_its_next_clock_and_no_longer(run):
    at = datetime.now(UTC)
    assert minder.next_wait(run, 600.0, set(), at) == 600.0
    assert minder.next_wait(run, 0.2, set(), at) == 1.0
    assert minder.next_wait(run, 600.0, {"agent1"}, at) == float(minder.EVERY)  # a busy seat past quiet


def test_an_untold_mistake_keeps_the_minder_on_its_one_minute_clock(run):
    mistake(run)
    assert minder.next_wait(run, 600.0, set(), datetime.now(UTC)) == float(minder.EVERY)
    mistake(run, seat="gone", kind="no-plan")  # a seat the roster does not name is never told: no clock for it
    told = board.event("minder", "told", board.NO_TICKET, n=1, for_seat="agent1", text="told mistake 1")
    board_with(run, told)
    assert minder.next_wait(run, 600.0, set(), datetime.now(UTC)) == 600.0


def test_a_running_hold_keeps_the_minder_on_its_one_minute_clock(run, tmp_path):
    running_hold(run, tmp_path)
    assert minder.next_wait(run, 600.0, set(), datetime.now(UTC)) == float(minder.EVERY)


def test_the_minder_wakes_when_a_seat_holding_a_ticket_goes_quiet(run):
    taken(run, minutes=25)
    at = datetime.fromisoformat(board.read_events(run)[0][-1]["ts"]) + timedelta(minutes=25)
    assert minder.next_wait(run, 600.0, set(), at) == pytest.approx(minder.QUIET - 25 * 60)


def test_a_seat_that_crossed_quiet_since_the_last_look_is_looked_at(run):
    taken(run, minutes=31)
    now = datetime.now(UTC)
    assert minder.crossed(run, board.read_events(run)[0], now - timedelta(minutes=2), now) == {"agent1"}
    assert minder.crossed(run, board.read_events(run)[0], now - timedelta(seconds=10), now) == set()


def test_a_busy_seat_past_quiet_is_named_for_another_look_and_only_named_seats_are_looked_at(run, screen, sent):
    out, _ = sent
    taken(run)
    screen["now"] = "busy"
    assert minder.quiet(run) == {"agent1"}
    screen["now"] = "idle"
    assert minder.quiet(run, {"agent2"}) == set() and out == []
    assert minder.quiet(run, {"agent1"}) == set() and len(out) == 1


# ------------------------------------------------------------------------ a server left running


@pytest.fixture
def up(monkeypatch):
    """What runs in the held seat's worktree, as holds.left_running would find it."""
    now = {"list": ["41 node"]}
    monkeypatch.setattr(minder.holds, "left_running", lambda wt, seat, r: list(now["list"]))
    return now


def nags(out) -> list[str]:
    return [text for _, text, _ in out if "still has this running" in text]


def test_a_server_left_running_is_told_once_and_again_only_when_what_runs_changes(run, tmp_path, sent, up):
    out, _ = sent
    running_hold(run, tmp_path)
    minder.nag(run)
    minder.nag(run)
    assert nags(out) == [f"agent1 still has this running in {tmp_path}: 41 node. Have it stopped."]
    up["list"] = ["41 node", "57 vite"]
    minder.nag(run)
    minder.nag(run)
    assert len(nags(out)) == 2 and "57 vite" in nags(out)[1]
    up["list"] = []
    minder.nag(run)
    assert len(nags(out)) == 2
    assert "running" not in board.holds_now(run, board.read_events(run)[0]).get("agent1", {})


def test_a_server_is_not_told_before_its_hold_is_ten_minutes_old(run, tmp_path, sent, up):
    out, _ = sent
    running_hold(run, tmp_path, minutes=2)
    minder.nag(run)
    assert nags(out) == []


def test_a_reminder_that_did_not_go_is_tried_again(run, tmp_path, sent, up):
    out, went = sent
    running_hold(run, tmp_path)
    went["ok"] = False
    minder.nag(run)
    went["ok"] = True
    minder.nag(run)
    minder.nag(run)
    assert len(nags(out)) == 2


def test_a_new_hold_on_the_same_server_is_told_again(run, tmp_path, sent, up):
    out, _ = sent
    running_hold(run, tmp_path, minutes=30)
    minder.nag(run)
    release = board.event("orchestrator", "release", board.NO_TICKET, rule="running", for_seat="agent1", text="x")
    hold = board.event("agent1", "hold", board.NO_TICKET, rule="running", for_seat="agent1", about="T1", text="up")
    board_with(run, release, hold | {"ts": ago(11)})
    minder.nag(run)
    assert len(nags(out)) == 2
