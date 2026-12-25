"""The round loop's commands: board round, handoff, finding by number, reopen's cause, tickets that
stack, and a PR that moves its ticket to review."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import board
import roles
import store
from test_board_rules import ROSTER, b, card, run, tickets  # noqa: F401  (run is a fixture)

ORCH = ("--seat", "orchestrator")


@pytest.fixture
def pr(monkeypatch):
    """What GitHub says of every PR; a test changes it in place."""
    facts = {"merged": False, "rounds": 1, "lines": 40, "head": "abc123"}
    monkeypatch.setattr(board, "pr_facts", lambda number, cwd, repo: dict(facts))
    return facts


def started(run, seat="agent2", n=1, pr=None):
    """Ticket Tn, added and taken by `seat`, with its PR when given."""
    b(run, "add", f"work {n}", "--class", "build", *ORCH)
    assert b(run, "take", f"T{n}", "--seat", seat) == 0
    if pr:
        assert b(run, "put", f"T{n}", "--pr", str(pr), "--seat", seat) == 0


def merged(run, pr, rounds, tid="T1"):
    pr.update(merged=True, rounds=rounds)
    assert b(run, "outcome", tid, *ORCH) == 0


# ---------------------------------------------------------------------------------------- rounds


def test_only_a_fix_round_lowers_the_grade(run, pr):
    started(run, pr=7)
    for cause in ("spec", "rebase", "fix", "note", "repeat"):
        assert b(run, "round", "T1", cause, "what it was about", *ORCH) == 0
    merged(run, pr, rounds=6)
    t = tickets(run)["T1"]
    assert (t["grade"], t["points"]) == ("B", 3)
    assert t["reason"] == "6 rounds (1 fix, 1 spec, 1 rebase, 1 note, 1 repeat)"


def test_a_round_is_charged_to_the_seat_that_held_the_ticket_then(run, pr):
    started(run, pr=7)
    b(run, "round", "T1", "fix", "a wrong query", *ORCH)
    b(run, "reassign", "T1", "agent1", "a redesign", *ORCH)
    b(run, "put", "T1", "--pr", "7", "--seat", "agent1")
    merged(run, pr, rounds=2)
    assert [i["grade"] for i in card(run, "agent1")["items"]] == ["A"]
    e = [e for e in board.read_events(run)[0] if e["op"] == "round"][0]
    assert (e["pr"], e["head"], e["for_seat"], e["model"]) == (7, "abc123", "agent2", "sonnet")


def test_a_round_is_refused_when_its_ticket_changes_hands_during_the_read(run, monkeypatch):
    def slow(number, cwd, repo):
        b(run, "reassign", "T1", "agent1", "a redesign", *ORCH)
        b(run, "put", "T1", "--pr", "7", "--seat", "agent1")
        return {"merged": False, "rounds": 1, "lines": 40, "head": "abc123"}

    started(run, pr=7)
    monkeypatch.setattr(board, "pr_facts", slow)
    assert b(run, "round", "T1", "fix", "a wrong query", *ORCH) == 1
    assert [e for e in board.read_events(run)[0] if e["op"] == "round"] == []


def test_a_round_nobody_recorded_costs_as_it_always_did_and_cards_names_the_pr(run, pr, capsys):
    started(run, pr=7)
    b(run, "round", "T1", "spec", "the spec was wrong", *ORCH)
    merged(run, pr, rounds=4)
    assert tickets(run)["T1"]["grade"] == "C"  # two of the three later rounds have no cause
    capsys.readouterr()
    assert b(run, "cards") == 0
    out = capsys.readouterr().out
    assert "PR 7 (T1): 2 rounds missing from the record" in out
    assert "| 7 | T1 | agent2 | merged | 4 | agent2: 1 spec |" in out


def test_an_open_pr_shows_its_rounds_and_a_clean_first_pass_is_one(run, pr, capsys):
    started(run, pr=7)
    started(run, seat="agent1", n=2, pr=8)
    b(run, "round", "T2", "fix", "a missed case", *ORCH)
    pr["rounds"] = 2
    capsys.readouterr()
    assert b(run, "cards") == 0
    out = capsys.readouterr().out
    assert "| 7 | T1 | agent2 | open | 1 | none recorded |" in out
    assert "| 8 | T2 | agent1 | open | 2 | agent1: 1 fix |" in out
    assert "PR 7 (T1): 1 round missing from the record" in out and "PR 8 (T2)" not in out
    assert "Rounds by PR" in (run / "board.html").read_text()


def test_cards_says_which_pr_github_would_not_answer_for(run, monkeypatch, capsys):
    def down(number, cwd, repo):
        raise board.BoardError("GitHub is down")

    monkeypatch.setattr(board, "pr_facts", down)
    started(run, pr=7)
    assert b(run, "round", "T1", "fix", "a missed case", *ORCH) == 0  # recorded without its head
    capsys.readouterr()
    assert b(run, "cards") == 0
    out = capsys.readouterr().out
    assert "Not compared with GitHub: PR 7 (GitHub is down)" in out and "No rounds missing" not in out


def test_only_a_chief_records_a_round_and_only_on_a_ticket_with_a_pr(run, pr, capsys):
    started(run)
    assert b(run, "round", "T1", "fix", "x", *ORCH) == 2
    b(run, "put", "T1", "--pr", "7", "--seat", "agent2")
    assert b(run, "round", "T1", "fix", "x", "--seat", "agent2") == 1


def test_undo_takes_back_the_last_round_as_an_event_of_its_own(run, pr, capsys):
    started(run, pr=7)
    b(run, "round", "T1", "spec", "the spec was wrong", *ORCH)
    for _ in range(2):  # recorded twice
        b(run, "round", "T1", "fix", "a missed case", *ORCH)
    assert b(run, "round", "T1", "--undo", "--seat", "agent2") == 1  # the orchestrator's
    capsys.readouterr()
    assert b(run, "round", "T1", "--undo", *ORCH) == 0
    assert "PR 7 is on round 3 (1 fix, 1 spec)" in capsys.readouterr().out
    assert [e["op"] for e in board.read_events(run)[0]][-4:] == ["round", "round", "round", "unround"]
    merged(run, pr, rounds=3)
    assert tickets(run)["T1"]["points"] == 3


def test_a_postgres_run_shows_its_own_grade_apart_from_all_time(tmp_path, pg_dsn, pr, monkeypatch):
    monkeypatch.setenv("BOARD_LIVE", "0")
    monkeypatch.delenv("TEAM_SEAT", raising=False)
    cards = []
    for i, name in enumerate(("one", "two"), 1):
        r = tmp_path / name
        store.new_run(r, pg_dsn, "mac", name, tmp_path / "mac.lock").write_roster(ROSTER)
        b(r, "add", "work", *ORCH)
        tid = list(tickets(r))[-1]
        b(r, "take", tid, "--seat", "agent2")
        b(r, "put", tid, "--pr", str(i), "--seat", "agent2")
        if i == 1:
            b(r, "round", tid, "fix", "a missed case", *ORCH)
        merged(r, pr, i, tid)
        events = board.read_events(r)[0]
        cards.append(board.cards(events, board.fold(events), store.store_for(r).run_id))
    second = cards[1]["seats"]["agent2"]
    assert (second["run_graded"], second["graded"]) == (1, 2)
    assert [p["this_run"] for p in cards[1]["prs"]] == [False, True]


# -------------------------------------------------------------------------------------- handoffs


def test_a_handoff_shows_under_its_ticket_and_to_the_next_seat(run, capsys):
    started(run)
    assert b(run, "handoff", "T1", "half done; tests left; run them", "--seat", "agent2") == 0
    for view in ("board.md", "board.html"):
        assert "agent2: half done; tests left; run them" in (run / view).read_text()
    b(run, "drop", "T1", "out of time", "--seat", "agent2")
    capsys.readouterr()
    b(run, "take", "T1", "--seat", "agent1")
    assert "last handoff: " in capsys.readouterr().out


def test_handoff_alone_writes_the_issue_and_names_the_tickets_with_none(run, capsys):
    started(run)
    started(run, seat="agent1", n=2)
    b(run, "add", "later", *ORCH)
    b(run, "block", "T2", "which colour?", "--human", "--needs", "access", "--seat", "agent1")
    b(run, "handoff", "T1", "half done", "--seat", "agent2")
    capsys.readouterr()
    assert b(run, "handoff") == 0
    out = capsys.readouterr().out
    assert "half done" in out and "**T3** later" in out and "**T2** which colour?" in out
    assert "No handoff yet: T2\n" in out


def test_handoff_seat_prints_that_seats_history(run, capsys):
    started(run)
    started(run, seat="agent1", n=2)
    b(run, "note", "T1", "red test written", "--seat", "agent2")
    capsys.readouterr()
    assert b(run, "handoff", "--seat", "agent2") == 0
    out = capsys.readouterr().out
    assert "T1: red test written" in out and "T2" not in out


# -------------------------------------------------------------------------------------- findings


def test_findings_are_picked_by_number_so_one_cause_keeps_one_name(run, capsys):
    started(run, pr=7)
    started(run, seat="agent1", n=2)
    assert b(run, "finding", "T1", "quoting", "--seat", "agent2") == 0  # the run's first class
    assert b(run, "finding", "T2", "Quoting of names", "--seat", "agent1") == 1
    assert "1. quoting" in capsys.readouterr().err
    assert b(run, "finding", "T2", "race", "--new", "two writers", "--seat", "agent1") == 0
    capsys.readouterr()
    assert b(run, "finding", "T2") == 0
    out = capsys.readouterr().out
    assert out.startswith("1. quoting\n2. race (1 on T2)\n")
    assert b(run, "finding", "T2", "9", "--seat", "agent1") == 2
    # a batch recorded from one listing: each number still means the class it was listed with
    assert b(run, "finding", "T1", "2", "--seat", "agent2") == 0
    assert b(run, "finding", "T2", "1", "--seat", "agent1") == 0
    assert tickets(run)["T1"]["findings"] == ["quoting", "race"]
    assert tickets(run)["T2"]["findings"] == ["race", "quoting"]
    assert b(run, "finding", "T2", "2", "--seat", "agent1") == 0
    assert tickets(run)["T2"]["stop"] == "race"


def test_a_card_shows_a_class_a_seat_has_had_on_two_tickets(run):
    started(run, pr=7)
    started(run, n=2, pr=8)
    b(run, "finding", "T1", "quoting", *ORCH)
    b(run, "finding", "T2", "1", *ORCH)
    assert card(run, "agent2")["repeats"] == {"quoting": ["T1", "T2"]}
    assert "agent2 repeats 'quoting': T1, T2" in (run / "board.md").read_text()
    e = [e for e in board.read_events(run)[0] if e["op"] == "finding"][0]
    assert (e["for_seat"], e["pr"]) == ("agent2", 7)


# ------------------------------------------------------------------------- starting and closing


def test_take_names_the_rulings_and_the_skills_for_the_ticket(run, capsys):
    b(run, "add", "look it up", "--class", "research", *ORCH)
    capsys.readouterr()
    b(run, "take", "T1", "--seat", "agent3")
    out = capsys.readouterr().out
    assert f"rulings: {run / 'brief.md'}" in out
    assert "everyone/seat-basics" in out and "research/research-brief" in out
    assert "builder/review-findings" not in out


@pytest.mark.parametrize("cls", [None, "build", "database", "qa", "research"])
def test_every_skill_a_ticket_names_is_there(cls):
    assert [s for s in roles.skills(cls) if not (roles.SKILLS / s / "SKILL.md").is_file()] == []


def test_a_named_ticket_stacks_on_one_in_review(run, capsys):
    started(run)
    b(run, "add", "on top", "--class", "build", "--needs", "T1", *ORCH)
    assert b(run, "take", "T2", "--seat", "agent1") == 1  # T1 has no PR yet
    b(run, "put", "T1", "--pr", "7", "--seat", "agent2")
    assert b(run, "take", "--seat", "agent1") == 1  # picked by itself, it still waits
    capsys.readouterr()
    assert b(run, "take", "T2", "--seat", "agent1") == 0
    assert "stacked on T1, in review: PR 7" in capsys.readouterr().out


def test_a_qa_ticket_never_stacks(run):
    (run / "team.toml").write_text("[steps.qa]\nrung = \"LOW\"\n[steps.build]\nrung = \"LOW\"\n")
    started(run, pr=7)
    b(run, "add", "check it", "--class", "qa", "--needs", "T1", *ORCH)
    assert b(run, "take", "T2", "--seat", "agent1") == 1


def test_recording_a_pr_moves_the_ticket_to_review_and_put_still_works(run):
    started(run)
    assert b(run, "note", "T1", "PR up", "--pr", "7", "--seat", "agent1") == 0
    assert tickets(run)["T1"]["state"] == "taken"  # another seat's note moves nothing
    assert b(run, "note", "T1", "PR up", "--pr", "7", "--seat", "agent2") == 0
    t = tickets(run)["T1"]
    assert (t["state"], t["owner"], t["pr"]) == ("review", "agent2", 7)
    assert b(run, "put", "T1", "--pr", "7", "--seat", "agent2") == 0
    assert b(run, "put", "T1", "--pr", "7", "--seat", "agent3") == 1
    assert tickets(run)["T1"]["state"] == "review"
    assert card(run, "agent2")["put"] == 1


def test_a_ticket_in_review_can_be_blocked_by_its_owner_or_a_chief(run):
    started(run, pr=7)
    assert b(run, "block", "T1", "waits on a ruling", "--seat", "agent1") == 1
    assert b(run, "block", "T1", "waits on a ruling", *ORCH) == 0
    assert tickets(run)["T1"]["state"] == "blocked"


@pytest.mark.parametrize("defect,grades", [((), []), (("--defect",), ["F"])])
def test_reopening_costs_the_grade_only_for_a_defect(run, defect, grades):
    started(run, pr=7)
    assert b(run, "reopen", "T1", "QA was never run", *defect, *ORCH) == 0
    assert [i["grade"] for i in card(run, "agent2")["items"]] == grades


def test_a_merged_pr_keeps_its_grade_when_its_ticket_is_reopened_for_no_defect(run, pr):
    started(run, pr=7)
    b(run, "round", "T1", "fix", "a missed case", *ORCH)
    merged(run, pr, rounds=2)
    b(run, "reopen", "T1", "more was asked for", *ORCH)
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "8", "--seat", "agent1")
    merged(run, pr, rounds=1)

    def grades(seat):
        got = card(run, seat)
        return got["merged"], [i["grade"] for i in got["items"]]

    assert (grades("agent2"), grades("agent1")) == ((1, ["B"]), (1, ["A"]))
    b(run, "reopen", "T1", "it broke", "--defect", *ORCH)  # the second attempt's own F
    assert (grades("agent2"), grades("agent1")) == ((1, ["B"]), (0, ["F"]))


def test_a_reopen_from_before_causes_is_still_an_f(run):
    started(run, pr=7)
    b(run, "reopen", "T1", "it broke", *ORCH)
    events = [{k: v for k, v in e.items() if k != "cause"} for e in board.read_events(run)[0]]
    items = board.cards(events, board.fold(events))["seats"]["agent2"]["items"]
    assert [i["grade"] for i in items] == ["F"]
