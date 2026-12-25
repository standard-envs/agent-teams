"""board.py: take one, put one; holders; needs; drops keep the place; grades and report cards; the
lock under concurrent takes; a view that fails writes nothing; epic import; worktree recovery."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import board

TELL = board.tell_orchestrator  # conftest.py stands in for it

ROSTER = {
    "run": "t",
    "transport": "cmux",
    "agents": {
        "orchestrator": {"tab_title": "orchestrator", "role": "orchestrator", "surface": "surface:1", "model": "fable", "command": "claude"},
        "agent1": {"tab_title": "agent1", "surface": "surface:2", "model": "opus", "command": "claude"},
        "agent4": {"tab_title": "agent4", "surface": "surface:3", "model": "sol", "command": "codex"},
    },
}  # fmt: skip


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.delenv("TEAM_SEAT", raising=False)
    monkeypatch.delenv("TEAM_RUN", raising=False)
    monkeypatch.setenv("GH_REPO", "owner/repo")  # tickets here have no worktree to read it from
    monkeypatch.setenv(
        "BOARD_LIVE", "0"
    )  # the live-tab tests switch it on with a fake cmux
    r = tmp_path / "run"
    r.mkdir()
    (r / "agents.json").write_text(json.dumps(ROSTER))
    return r


def b(run: Path, *argv: str) -> int:
    return board.main(["--run", str(run), *argv])


def tickets(run: Path) -> dict:
    return board.fold(board.read_events(run)[0])


def test_a_seat_holds_one_ticket_and_takes_the_first_ready_one(run, capsys):
    assert b(run, "add", "first", "--seat", "user") == 0
    assert b(run, "add", "urgent", "--prio", "1", "--seat", "user") == 0
    assert b(run, "take", "--seat", "agent1") == 0
    assert "agent1 took T2: urgent" in capsys.readouterr().out  # prio first
    assert b(run, "take", "--seat", "agent1") == 1
    assert "agent1 holds T2" in capsys.readouterr().err
    assert b(run, "take", "T2", "--seat", "agent4") == 1
    assert "T2 is taken by agent1" in capsys.readouterr().err
    assert b(run, "put", "T2", "--seat", "agent4") == 1  # not the holder
    assert b(run, "put", "T2", "PR up", "--pr", "7", "--seat", "agent1") == 0
    t = tickets(run)["T2"]
    assert (t["state"], t["seat"], t["owner"], t["pr"]) == ("review", None, "agent1", 7)
    assert b(run, "take", "--seat", "agent1") == 0  # free again, takes the next
    assert tickets(run)["T1"]["seat"] == "agent1"


def test_needs_hold_a_ticket_until_they_are_done(run, capsys):
    b(run, "add", "base", "--seat", "user")
    b(run, "add", "on top", "--needs", "T1", "--seat", "user")
    assert b(run, "add", "bad", "--needs", "T9", "--seat", "user") == 2
    b(run, "take", "--seat", "agent1")
    capsys.readouterr()
    assert b(run, "take", "--seat", "agent4") == 1
    assert "nothing is ready" in capsys.readouterr().err
    assert b(run, "take", "T2", "--seat", "agent4") == 1
    assert "waits on T1 (taken)" in capsys.readouterr().err
    b(run, "put", "T1", "--done", "--seat", "agent1")
    assert b(run, "take", "--seat", "agent4") == 0
    assert tickets(run)["T2"]["seat"] == "agent4"


def test_a_drop_keeps_the_place_and_the_next_seat_sees_the_history(run, capsys):
    b(run, "add", "slow page", "--seat", "user")
    b(run, "take", "--seat", "agent4")
    wt = run / "wt"
    wt.mkdir()
    b(
        run,
        "note",
        "T1",
        "red test written",
        "--branch",
        "eq/slow",
        "--worktree",
        str(wt),
        "--seat",
        "agent4",
    )
    assert b(run, "drop", "T1", "out of context", "--seat", "agent4") == 0
    capsys.readouterr()
    assert b(run, "take", "--seat", "agent1") == 0
    out = capsys.readouterr().out
    assert "branch: eq/slow" in out and f"worktree: {wt.resolve()}" in out
    assert "agent4: red test written" in out and "agent4: out of context" in out


def test_a_tickets_worktree_records_its_repo_which_outlives_the_folder(run, tmp_path):
    """The PR queue matches a ticket whose worktree is gone by its repo and branch."""
    b(run, "add", "slow page", "--seat", "user")
    wt = tmp_path / "wt"
    git(tmp_path, "init", "-q", "-b", "main", str(wt))
    git(wt, "remote", "add", "origin", "https://user@github.com/o/r.git")
    b(run, "note", "T1", "pushed", "--worktree", str(wt), "--seat", "agent4")
    subprocess.run(["rm", "-rf", str(wt)], check=True)
    assert tickets(run)["T1"]["repo"] == "o/r"


def test_block_human_without_needs_is_refused(run, capsys):
    b(run, "add", "a", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    assert b(run, "block", "T1", "which subset?", "--human", "--seat", "agent1") == 1
    assert "--human needs --needs" in capsys.readouterr().err
    assert tickets(run)["T1"]["state"] == "taken"


def test_block_human_with_needs_records_it_and_shows_under_needs(run):
    b(run, "add", "a", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    assert b(run, "block", "T1", "a paid trial", "--human", "--needs", "money", "--seat", "agent1") == 0
    assert board.read_events(run)[0][-1]["needs"] == "money"
    needs = board.pick_up_here(run).split("## Needs", 1)[1]
    assert "**T1** a paid trial (needs: money)" in needs


def test_plain_block_needs_no_reason(run):
    b(run, "add", "a", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    assert b(run, "block", "T1", "stuck", "--seat", "agent1") == 0
    assert tickets(run)["T1"]["state"] == "blocked"
    assert "needs" not in board.read_events(run)[0][-1]


def test_block_and_waiting_on_the_user_free_the_seat(run):
    b(run, "add", "a", "--seat", "user")
    b(run, "add", "b", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    assert b(run, "block", "T1", "needs a ruling", "--human", "--needs", "access", "--seat", "agent1") == 0
    assert tickets(run)["T1"]["state"] == "waiting"
    assert (
        b(run, "block", "T2", "later", "--seat", "agent1") == 1
    )  # open: orchestrator only
    assert b(run, "block", "T2", "later", "--seat", "orchestrator") == 0
    assert b(run, "reopen", "T1", "answered", "--seat", "agent4") == 1  # not the owner
    assert b(run, "reopen", "T1", "answered", "--seat", "agent1") == 0
    assert tickets(run)["T1"]["state"] == "open"


def github(monkeypatch, prs: dict) -> list:
    """Serve each PR to board.gh_graphql as GitHub does, two nodes a page: `prs` maps a number to
    (merged, the commit each review landed on, its files as (path, additions, deletions))."""
    calls = []

    def page(nodes: list, cursor: str | None) -> dict:
        at = int(cursor or 0)
        more = at + 2 < len(nodes)
        return {"nodes": nodes[at : at + 2], "pageInfo": {"hasNextPage": more, "endCursor": str(at + 2)}}

    def fake(variables: dict, cwd: str | None, repo: str | None) -> dict:
        calls.append(variables)
        merged, heads, files = prs[int(variables["number"])]
        reviews = [{"commit": {"oid": h}} for h in heads]
        changed = [{"path": p, "additions": a, "deletions": d} for p, a, d in files]
        pr = {"merged": merged, "reviews": page(reviews, variables.get("reviews")),
              "files": page(changed, variables.get("files"))}  # fmt: skip
        return {"data": {"repository": {"pullRequest": pr}}}

    monkeypatch.setattr(board, "gh_graphql", fake)
    return calls


def card_of(run: Path, capsys) -> dict:
    capsys.readouterr()
    assert b(run, "cards", "--json") == 0
    return json.loads(capsys.readouterr().out)


def test_a_merged_pr_is_scored_from_its_review_rounds_and_follow_ups(run, monkeypatch, capsys):
    # five reviews on three heads, over three pages; tests and lockfiles are not counted as lines
    files = [("src/x.py", 30, 10), ("tests/test_x.py", 100, 0), ("uv.lock", 500, 20)]
    github(monkeypatch, {10: (True, ["a", "a", "b", "c", "c"], files), 11: (True, ["d"], [("src/y.py", 5, 1)])})
    b(run, "add", "parent", "--seat", "user")
    b(run, "add", "the leftovers", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "10", "--seat", "agent1")
    b(run, "take", "T2", "--seat", "agent4")
    b(run, "put", "T2", "--pr", "11", "--seat", "agent4")
    assert b(run, "outcome", "T1", "--seat", "orchestrator") == 0
    t1 = tickets(run)["T1"]
    assert (t1["grade"], t1["reason"], t1["outcome"]["lines"]) == ("C", "3 rounds", 40)
    # agent4 is relaunched on another model; its ticket keeps the model it ran on
    data = json.loads((run / "agents.json").read_text())
    data["agents"]["agent4"]["model"] = "terra"
    (run / "agents.json").write_text(json.dumps(data))
    assert b(run, "outcome", "T2", "--followup-of", "T1", "--seat", "user") == 0
    got = tickets(run)
    assert (got["T1"]["grade"], got["T1"]["reason"]) == ("D", "3 rounds, 1 follow-up")
    assert (got["T2"]["grade"], got["T2"]["reason"]) == ("A", "1 round")
    assert b(run, "grade", "T1", "B", "--seat", "orchestrator") == 2
    assert "grades are computed" in capsys.readouterr().err
    assert b(run, "grade", "T1", "two heads needed a rebase", "--seat", "orchestrator") == 0
    rc = card_of(run, capsys)
    seat = rc["seats"]["agent1"]
    assert (seat["merged"], seat["mean_rounds"], seat["followups"], seat["grade"]) == (1, 3, 1, "D")
    assert seat["items"] == [{"id": "T1", "grade": "D", "reason": "3 rounds, 1 follow-up"}]
    assert rc["models"]["opus"]["grade"] == "D" and rc["models"]["sol"]["grade"] == "A"
    assert "terra" not in rc["models"]
    # merged, mean rounds, follow-ups, regressions, then the grade
    assert "| 1 | 3 | 1 | 0 | D (1) |" in (run / "board.md").read_text()


def test_only_a_chief_records_an_outcome_and_only_for_a_merged_pr(run, monkeypatch, capsys):
    github(monkeypatch, {10: (False, ["a"], [("src/x.py", 1, 0)])})
    b(run, "add", "a", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    assert b(run, "outcome", "T1", "--pr", "10", "--seat", "orchestrator") == 1  # still taken
    b(run, "put", "T1", "--done", "--seat", "agent1")
    assert b(run, "outcome", "T1", "--seat", "orchestrator") == 2  # no PR known
    assert b(run, "outcome", "T1", "--pr", "10", "--seat", "agent1") == 1  # seats do not score
    assert b(run, "outcome", "T1", "--pr", "10", "--seat", "orchestrator") == 1
    assert "not merged" in capsys.readouterr().err
    assert tickets(run)["T1"]["outcome"] is None and tickets(run)["T1"]["grade"] is None


def test_a_regression_costs_two_points_and_opens_a_hard_audit_of_the_chain(run, monkeypatch, capsys):
    github(monkeypatch, {10: (True, ["a"], [("src/x.py", 3, 0)])})
    b(run, "add", "base", "--seat", "user")
    b(run, "add", "built on it", "--needs", "T1", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "10", "--seat", "agent1")
    b(run, "outcome", "T1", "--seat", "orchestrator")
    b(run, "done", "T1", "--seat", "orchestrator")
    b(run, "take", "T2", "--seat", "agent4")
    b(run, "put", "T2", "--pr", "11", "--seat", "agent4")
    assert b(run, "regression", "T1", " ", "--seat", "agent4") == 2  # evidence is required
    assert b(run, "regression", "T2", "it broke", "--seat", "agent4") == 1  # T2 never merged
    assert b(run, "regression", "T1", "sign-in fails since the merge", "--seat", "agent4") == 0
    got = tickets(run)
    assert (got["T1"]["grade"], got["T1"]["reason"]) == ("C", "1 round, 1 regression")
    audit = got["T3"]
    assert audit["title"] == "Audit T1 and everything built on it (T2): sign-in fails since the merge"
    assert (audit["prio"], audit["class"], got["T2"]["held_by"]) == (0, "hard", "T3")
    assert "held by T3" in (run / "board.md").read_text()
    b(run, "take", "T3", "--seat", "agent1")
    b(run, "put", "T3", "--done", "--seat", "agent1")
    assert tickets(run)["T2"]["held_by"] is None


def test_a_bounced_or_dropped_attempt_scores_f_and_finishing_alone_earns_nothing(run, capsys):
    for title in ("handed on", "dropped and retaken", "bounced", "abandoned"):
        b(run, "add", title, "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "drop", "T1", "stuck", "--seat", "agent1")
    b(run, "take", "T1", "--seat", "agent4")
    b(run, "put", "T1", "--pr", "1", "--seat", "agent4")
    b(run, "take", "T2", "--seat", "agent4")
    b(run, "drop", "T2", "lunch", "--seat", "agent4")
    b(run, "take", "T2", "--seat", "agent4")  # the same seat again: that drop costs nothing
    b(run, "put", "T2", "--done", "--seat", "agent4")
    b(run, "take", "T3", "--seat", "agent1")
    b(run, "put", "T3", "--pr", "3", "--seat", "agent1")
    b(run, "reopen", "T3", "the tests were never run", "--defect", "--seat", "orchestrator")
    b(run, "take", "T4", "--seat", "agent1")
    b(run, "drop", "T4", "out of ideas", "--seat", "agent1")
    rc = card_of(run, capsys)
    one, four = rc["seats"]["agent1"], rc["seats"]["agent4"]
    assert (one["graded"], one["grade"]) == (3, "F")
    assert [i["reason"] for i in one["items"]] == [
        "dropped, taken over by agent4", "reopened after put", "dropped"]  # fmt: skip
    assert (four["done"], four["graded"], four["grade"]) == (1, 0, None)


def test_backfill_scores_every_merged_pr_once_and_lists_the_rest(run, monkeypatch, capsys):
    github(monkeypatch, {10: (True, ["a", "b"], []), 11: (True, ["c"], []), 12: (False, [], [])})
    b(run, "add", "first", "--seat", "user")
    b(run, "add", "its leftovers", "--followup-of", "T1", "--seat", "user")
    b(run, "add", "still open", "--seat", "user")
    b(run, "add", "no PR", "--seat", "user")
    for tid, seat, pr in (("T1", "agent1", "10"), ("T2", "agent4", "11"), ("T3", "agent1", "12")):
        b(run, "take", tid, "--seat", seat)
        b(run, "put", tid, "--pr", pr, "--seat", seat)
    b(run, "take", "T4", "--seat", "agent4")
    b(run, "put", "T4", "--done", "--seat", "agent4")
    assert b(run, "backfill", "--seat", "agent1") == 1
    capsys.readouterr()
    assert b(run, "backfill", "--seat", "orchestrator") == 0
    out = capsys.readouterr().out
    assert "recorded 2 outcomes" in out and "T3 (PR 12 not merged)" in out and "T4 (no PR)" in out
    got = tickets(run)
    assert got["T2"]["outcome"]["followup_of"] == "T1"
    assert (got["T1"]["grade"], got["T1"]["reason"]) == ("C", "2 rounds, 1 follow-up")
    assert b(run, "backfill", "--seat", "orchestrator") == 0
    assert "recorded 0 outcomes" in capsys.readouterr().out
    assert sum(e["op"] == "outcome" for e in board.read_events(run)[0]) == 2


def test_backfill_records_no_outcome_for_a_pr_changed_while_it_was_read(run, monkeypatch, capsys):
    github(monkeypatch, {10: (True, ["a"], [])})
    b(run, "add", "first", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "10", "--seat", "agent1")
    read = board.pr_facts

    def moved(pr: int, cwd: str | None, repo: str | None) -> dict:
        """The seat names PR 11 while backfill is reading PR 10."""
        b(run, "note", "T1", "11 replaces 10", "--pr", "11", "--seat", "agent1")
        return read(pr, cwd, repo)

    monkeypatch.setattr(board, "pr_facts", moved)
    assert b(run, "backfill", "--seat", "orchestrator") == 0
    assert "T1 (PR changed to 11 during the read)" in capsys.readouterr().out
    assert tickets(run)["T1"]["outcome"] is None


def test_outcome_records_nothing_for_a_ticket_changed_while_it_was_read(run, monkeypatch, capsys):
    github(monkeypatch, {10: (True, ["a"], [])})
    b(run, "add", "first", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "10", "--seat", "agent1")
    read = board.pr_facts

    def moved(pr: int, cwd: str | None, repo: str | None) -> dict:
        """The seat names PR 11 while outcome is reading PR 10."""
        b(run, "note", "T1", "11 replaces 10", "--pr", "11", "--seat", "agent1")
        return read(pr, cwd, repo)

    monkeypatch.setattr(board, "pr_facts", moved)
    assert b(run, "outcome", "T1", "--seat", "orchestrator") == 1
    assert "changed while PR 10 was read" in capsys.readouterr().err
    got = tickets(run)["T1"]
    assert (got["outcome"], got["pr"]) == (None, 11)


def test_outcome_needs_a_repo_when_the_ticket_has_no_worktree_here(run, monkeypatch, capsys):
    github(monkeypatch, {10: (True, ["a"], [])})
    monkeypatch.delenv("GH_REPO")
    b(run, "add", "first", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "note", "T1", "working", "--worktree", "/gone/wt", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "10", "--seat", "agent1")
    assert b(run, "outcome", "T1", "--seat", "orchestrator") == 2
    assert "pass --repo OWNER/NAME" in capsys.readouterr().err
    assert tickets(run)["T1"]["outcome"] is None
    assert b(run, "outcome", "T1", "--repo", "owner/repo", "--seat", "orchestrator") == 0


def test_a_follow_up_of_the_old_pr_is_not_charged_to_its_replacement(run, monkeypatch, capsys):
    github(monkeypatch, {10: (True, ["a"], []), 11: (True, ["b"], [])})
    b(run, "add", "first", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "10", "--seat", "agent1")
    b(run, "outcome", "T1", "--seat", "orchestrator")
    b(run, "add", "PR 10's leftovers", "--followup-of", "T1", "--seat", "user")
    assert tickets(run)["T1"]["reason"] == "1 round, 1 follow-up"
    b(run, "reopen", "T1", "redo it", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent4")
    b(run, "put", "T1", "--pr", "11", "--seat", "agent4")
    b(run, "outcome", "T1", "--seat", "orchestrator")
    t1 = tickets(run)["T1"]
    assert (t1["grade"], t1["reason"]) == ("A", "1 round")


def test_a_replacement_pr_is_backfilled_and_not_charged_the_old_prs_regression(run, monkeypatch, capsys):
    github(monkeypatch, {10: (True, ["a"], []), 11: (True, ["b"], [])})
    b(run, "add", "first", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "10", "--seat", "agent1")
    b(run, "outcome", "T1", "--seat", "orchestrator")
    b(run, "regression", "T1", "sign-in fails since the merge", "--seat", "orchestrator")
    b(run, "reopen", "T1", "redo it", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent4")
    b(run, "put", "T1", "--pr", "11", "--seat", "agent4")
    capsys.readouterr()
    assert b(run, "backfill", "--seat", "orchestrator") == 0
    assert "recorded 1 outcome" in capsys.readouterr().out
    t1 = tickets(run)["T1"]
    assert (t1["outcome"]["pr"], t1["grade"], t1["reason"]) == (11, "A", "1 round")
    four = card_of(run, capsys)["seats"]["agent4"]
    assert (four["regressions"], four["grade"]) == (0, "A")


def test_a_regression_holds_the_new_pr_of_its_reopened_ticket(run, monkeypatch):
    github(monkeypatch, {10: (True, ["a"], [])})
    b(run, "add", "base", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "10", "--seat", "agent1")
    b(run, "outcome", "T1", "--seat", "orchestrator")
    b(run, "regression", "T1", "sign-in fails since the merge", "--seat", "agent4")
    assert tickets(run)["T1"]["held_by"] is None  # its merged PR has nothing left to hold
    b(run, "reopen", "T1", "redo it", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent4")
    b(run, "put", "T1", "--pr", "12", "--seat", "agent4")
    assert tickets(run)["T1"]["held_by"] == "T2"


def test_a_merged_attempt_reopened_after_put_is_graded_f_once(run, monkeypatch, capsys):
    github(monkeypatch, {10: (True, ["a"], []), 11: (True, ["b"], [])})
    b(run, "add", "first", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "10", "--seat", "agent1")
    b(run, "outcome", "T1", "--seat", "orchestrator")
    b(run, "reopen", "T1", "it never worked", "--defect", "--seat", "orchestrator")
    one = card_of(run, capsys)["seats"]["agent1"]
    reopened = [{"id": "T1", "grade": "F", "reason": "reopened after put"}]
    assert (one["items"], one["merged"], one["grade"]) == (reopened, 0, "F")
    # the next attempt that merges is graded on its own
    b(run, "take", "T1", "--seat", "agent4")
    b(run, "put", "T1", "--pr", "11", "--seat", "agent4")
    b(run, "outcome", "T1", "--seat", "orchestrator")
    rc = card_of(run, capsys)
    assert rc["seats"]["agent1"]["items"] == reopened
    assert rc["seats"]["agent4"]["items"] == [{"id": "T1", "grade": "A", "reason": "1 round"}]


def test_the_pr_is_read_through_gh_in_the_repo_named_or_the_ticket_worktree(run, tmp_path, monkeypatch):
    log, reply, wt = tmp_path / "gh.log", tmp_path / "reply.json", tmp_path / "wt"
    wt.mkdir()
    pr = {"merged": True, "reviews": {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}},
          "files": {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}}}  # fmt: skip
    reply.write_text(json.dumps({"data": {"repository": {"pullRequest": pr}}}))
    fake = tmp_path / "bin" / "gh"
    fake.parent.mkdir()
    fake.write_text(f'#!/bin/sh\necho "${{GH_REPO:-none}}|$(pwd -P)|$*" >> {log}\ncat {reply}\n')
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake.parent}:{os.environ['PATH']}")
    monkeypatch.delenv("GH_REPO", raising=False)
    b(run, "add", "a", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "note", "T1", "here", "--worktree", str(wt), "--seat", "agent1")
    b(run, "put", "T1", "--pr", "7", "--seat", "agent1")
    assert b(run, "outcome", "T1", "--seat", "orchestrator") == 0
    assert b(run, "outcome", "T1", "--repo", "acme/widgets", "--seat", "orchestrator") == 0
    assert b(run, "outcome", "T1", "--repo", "not a repo", "--seat", "orchestrator") == 2
    first, second = log.read_text().splitlines()
    assert first.startswith(f"none|{wt.resolve()}|api graphql")
    assert second.startswith("acme/widgets|")
    for arg in ("-F owner={owner}", "-F name={repo}", "-F number=7"):
        assert arg in first and arg in second


def test_who_is_acting_must_be_known(run, capsys, monkeypatch):
    assert b(run, "add", "x") == 2
    assert "--seat" in capsys.readouterr().err
    assert b(run, "add", "x", "--seat", "ghost") == 2
    monkeypatch.setenv("TEAM_SEAT", "agent1")
    assert b(run, "add", "x") == 0
    assert board.read_events(run)[0][-1]["by"] == "agent1"
    assert b(run, "note", "T1", "two\nlines") == 2


def test_a_view_that_fails_to_build_appends_nothing(run, monkeypatch):
    b(run, "add", "a", "--seat", "user")
    before = (run / "tickets.jsonl").read_text()

    def boom(*a):
        raise RuntimeError("renderer broke")

    monkeypatch.setattr(board, "render_html", boom)
    with pytest.raises(RuntimeError):
        b(run, "take", "--seat", "agent1")
    assert (run / "tickets.jsonl").read_text() == before


def test_an_older_hand_written_board_is_kept(run):
    (run / "board.md").write_text("# Team board: efficient reads\n")
    b(run, "add", "a", "--seat", "user")
    assert (
        run / "board.before-tickets.md"
    ).read_text() == "# Team board: efficient reads\n"
    assert board.generated(run / "board.md")


def _take(run_dir: str, seat: str) -> int:
    return board.main(["--run", run_dir, "take", "--seat", seat])


def test_concurrent_takes_never_hand_one_ticket_to_two_seats(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    for i in range(3):
        assert board.main(["--run", str(run), "add", f"t{i}", "--seat", "user"]) == 0
    seats = [f"s{i}" for i in range(8)]  # no agents.json: any seat name goes
    with ProcessPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(_take, [str(run)] * 8, seats))
    assert sorted(codes) == [0, 0, 0, 1, 1, 1, 1, 1]
    held = [t["seat"] for t in board.fold(board.read_events(run)[0]).values()]
    assert len(set(held)) == 3 and None not in held


def test_the_views_show_cards_columns_and_quiet_seats(run, monkeypatch):
    b(run, "add", "slow page", "--seat", "user")
    b(run, "add", "later", "--needs", "T1", "--seat", "user")
    b(run, "take", "--seat", "agent1")
    monkeypatch.setenv("BOARD_QUIET_MIN", "0")
    assert b(run, "render") == 0
    md, page = (run / "board.md").read_text(), (run / "board.html").read_text()
    assert md.startswith("# Board, run run")
    assert "| agent1 | opus | T1" in md and "QUIET" in md
    assert "## Not ready yet (1)" in md and "waits on T1 (taken)" in md
    assert "<b>T1</b> slow page" in page and 'class="quiet"' in page
    assert "location.reload()" in page


def now_cell(run: Path, seat: str) -> str:
    """`seat`'s Now cell in the rendered board.md."""
    assert b(run, "render") == 0
    rows = (run / "board.md").read_text().splitlines()
    return next(r for r in rows if r.startswith(f"| {seat} |")).split("|")[3].strip()


def test_a_seat_with_a_ticket_in_review_shows_it_instead_of_free(run, monkeypatch):
    monkeypatch.setenv("BOARD_QUIET_MIN", "0")
    b(run, "add", "slow page", "--seat", "user")
    assert now_cell(run, "agent1") == "free"
    b(run, "take", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "7", "--seat", "agent1")
    cell = now_cell(run, "agent1")
    assert cell.startswith("T1 in review (") and cell.endswith("since update)")
    page = (run / "board.html").read_text()
    assert "<b>T1</b> slow page" in page and "in review" in page
    assert 'class="quiet"' not in page and "QUIET" not in cell  # only a taken ticket goes quiet


def test_a_ticket_whose_pr_is_recorded_as_merged_is_not_in_review(run, monkeypatch):
    github(monkeypatch, {7: (True, ["a"], [("src/x.py", 3, 1)])})
    b(run, "add", "slow page", "--seat", "user")
    b(run, "take", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "7", "--seat", "agent1")
    assert now_cell(run, "agent1").startswith("T1 in review")
    assert b(run, "outcome", "T1", "--seat", "orchestrator") == 0
    assert tickets(run)["T1"]["state"] == "review"  # the outcome leaves its state alone
    assert now_cell(run, "agent1") == "free"


def test_a_ticket_put_back_done_is_not_in_review(run):
    b(run, "add", "slow page", "--seat", "user")
    b(run, "take", "--seat", "agent1")
    b(run, "put", "T1", "--done", "--seat", "agent1")
    assert now_cell(run, "agent1") == "free"


def test_a_taken_ticket_wins_over_one_in_review(run):
    b(run, "add", "one", "--seat", "user")
    b(run, "add", "two", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "7", "--seat", "agent1")
    assert now_cell(run, "agent1").startswith("T1 in review")
    b(run, "take", "T2", "--seat", "agent1")
    cell = now_cell(run, "agent1")
    assert cell.startswith("T2 (") and "in review" not in cell


def test_with_several_in_review_the_newest_note_shows(run, monkeypatch):
    clock = iter(f"2026-12-07T10:00:{i:02d}+00:00" for i in range(60))
    monkeypatch.setattr(board, "now", lambda: next(clock))
    for title in ("one", "two"):
        b(run, "add", title, "--seat", "user")
    for tid, pr in (("T1", "7"), ("T2", "8")):
        b(run, "take", tid, "--seat", "agent1")
        b(run, "put", tid, "--pr", pr, "--seat", "agent1")
    assert now_cell(run, "agent1").startswith("T2 in review")
    assert b(run, "note", "T1", "fixing a finding", "--seat", "agent1") == 0
    assert now_cell(run, "agent1").startswith("T1 in review")


EPIC_SPEC = "---\npr: {pr}\ntier: {tier}\nneeds: {needs}\nunblocks: []\nbranch: eq/{pr}\nstatus: {status}\n---\n# PR {pr}: spec {pr}\n"


def test_import_epic_makes_one_ticket_per_live_spec(run, capsys):
    epic_dir = run.parent / "epic"
    epic_dir.mkdir()
    for pr, tier, needs, status in (
        ("01", "0", "[]", "spec"),
        ("04a", "1", "[01]", "spec"),
        ("04b", "1", "[01]", "spec"),
        ("05", "2", "[04, '#2005']", "spec"),
        ("40", "none", "[]", "held"),
    ):
        (epic_dir / f"{pr}-x.md").write_text(
            EPIC_SPEC.format(pr=pr, tier=tier, needs=needs, status=status)
        )
    assert b(run, "import-epic", str(epic_dir), "--seat", "orchestrator") == 0
    assert "added 4 tickets from 5 specs" in capsys.readouterr().out
    t = tickets(run)
    assert sorted(t) == ["01", "04a", "04b", "05"]
    assert t["05"]["needs"] == ["04a", "04b"] and t["05"]["waits_on"] == ["#2005"]
    assert (t["04a"]["title"], t["04a"]["branch"], t["04a"]["prio"]) == (
        "spec 04a",
        "eq/04a",
        1,
    )
    assert (
        b(run, "import-epic", str(epic_dir), "--seat", "orchestrator") == 0
    )  # again: nothing new
    assert "added 0 tickets" in capsys.readouterr().out


def git(cwd: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@t",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@t",
    }
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    ).stdout


def test_recover_finds_unfinished_worktrees_and_their_last_session(
    run, tmp_path, monkeypatch, capsys
):
    origin, repo = tmp_path / "origin.git", tmp_path / "repo"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(tmp_path, "init", "-q", "-b", "main", str(repo))
    (repo / "a.txt").write_text("a\n")
    git(repo, "add", "a.txt")
    git(repo, "commit", "-qm", "base")
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "main")
    dirty, clean, ahead = (
        tmp_path / "wt-dirty",
        tmp_path / "wt-clean",
        tmp_path / "wt-ahead",
    )
    for wt, br in ((dirty, "eq/dirty"), (clean, "eq/clean"), (ahead, "eq/ahead")):
        git(repo, "worktree", "add", "-q", "-b", br, str(wt), "origin/main")
    (dirty / "b.txt").write_text("half done\n")
    (ahead / "c.txt").write_text("c\n")
    git(ahead, "add", "c.txt")
    git(ahead, "commit", "-qm", "step one")
    projects = tmp_path / "projects" / "-repo"
    projects.mkdir(parents=True)
    lines = [{"cwd": str(repo)}, {"cwd": str(dirty / "services")}]
    (projects / "sess-1.jsonl").write_text(
        "\n".join(json.dumps(x) for x in lines) + "\n"
    )
    monkeypatch.setenv("PATH", "/usr/bin:/bin")  # no gh: PR states unknown
    assert (
        b(
            run,
            "recover",
            "--repo",
            str(repo),
            "--projects",
            str(tmp_path / "projects"),
            "--json",
        )
        == 0
    )
    rows = {Path(r["worktree"]).name: r for r in json.loads(capsys.readouterr().out)}
    assert sorted(rows) == ["wt-ahead", "wt-dirty"]
    assert rows["wt-dirty"]["dirty"] == 1 and rows["wt-ahead"]["ahead"] == 1
    assert (
        rows["wt-ahead"]["pushed"] is None and rows["wt-ahead"]["pr_state"] == "unknown"
    )
    s = rows["wt-dirty"]["session"]
    assert (
        s["id"] == "sess-1"
        and s["ended_there"]
        and s["resume"] == f"cd {repo} && claude --resume sess-1"
    )
    assert rows["wt-ahead"]["session"] is None
    # --add puts a take-over ticket per worktree, once, and none for a branch already on the board
    assert b(run, "add", "Finish the dirty one", "--seat", "orchestrator") == 0
    assert (
        b(
            run,
            "note",
            "T1",
            "started",
            "--branch",
            "eq/dirty",
            "--seat",
            "orchestrator",
        )
        == 0
    )
    for _ in range(2):
        assert (
            b(
                run,
                "recover",
                "--repo",
                str(repo),
                "--projects",
                str(tmp_path / "projects"),
                "--add",
                "--seat",
                "orchestrator",
            )
            == 0
        )
    t = tickets(run)
    assert sorted(x["title"] for x in t.values()) == [
        "Finish the dirty one",
        "Take over eq/ahead",
    ]
    assert t["T2"]["prio"] == 0 and t["T2"]["worktree"]


def test_an_outside_pr_need_is_taken_only_by_name(run, capsys):
    epic_dir = run.parent / "epic"
    epic_dir.mkdir()
    for pr, tier, needs, status in (
        ("01", "0", "['#2005']", "spec"),
        ("02", "1", "[]", "spec"),
        ("40", "none", "[]", "held"),
        ("41", "2", "[40]", "spec"),
    ):
        (epic_dir / f"{pr}-x.md").write_text(
            EPIC_SPEC.format(pr=pr, tier=tier, needs=needs, status=status)
        )
    assert b(run, "import-epic", str(epic_dir), "--seat", "orchestrator") == 0
    assert "warning: 41 needs 40, which is held" in capsys.readouterr().out
    assert (
        b(run, "take", "--seat", "agent1") == 0
    )  # 01 is first by prio but waits on #2005
    assert "agent1 took 02" in capsys.readouterr().out
    assert (
        b(run, "take", "01", "--seat", "agent4") == 1
    )  # not until someone checked #2005
    assert "needs outside PR #2005" in capsys.readouterr().err
    assert tickets(run)["01"]["state"] == "open"
    assert b(run, "take", "01", "--outside-merged", "--seat", "agent4") == 0
    assert "#2005: confirmed merged by agent4" in capsys.readouterr().out
    md = (run / "board.md").read_text()
    assert (
        "01" not in md.split("## Ready to take")[1].split("##")[0]
    )  # never shown as ready


def test_seat_goes_before_or_after_the_subcommand(run):
    assert board.main(["--run", str(run), "--seat", "agent1", "add", "x"]) == 0
    assert board.main(["--run", str(run), "--seat", "agent1", "take"]) == 0
    assert tickets(run)["T1"]["seat"] == "agent1"


READS = [
    ["show"],
    ["show", "T1", "--json"],
    ["cards", "--json"],
    ["comments", "T1", "--json"],
    ["ready", "7", "--repo", "o/r"],
    ["size", "T1", "--lines", "40"],
]


@pytest.mark.parametrize("verb", READS, ids=lambda v: " ".join(v))
def test_a_read_command_takes_seat_before_or_after_the_verb(verb):
    def seat(argv: list[str]) -> str | None:
        return board.build_parser().parse_args(argv).seat

    assert seat(["--seat", "S", *verb]) == "S"  # before the verb, none after it
    assert seat([verb[0], "--seat", "S", *verb[1:]]) == "S"  # right after the verb
    assert seat([*verb, "--seat", "S"]) == "S"  # after the positional and its options
    assert seat(["--seat", "X", *verb, "--seat", "S"]) == "S"


def test_handoff_seat_still_names_whose_history(run):
    args = board.build_parser().parse_args(["--seat", "agent1", "handoff", "--seat", "agent3"])
    assert args.of == "agent3" and args.seat == "agent1"


def test_a_torn_last_line_never_swallows_the_next_event(run, capsys):
    b(run, "add", "first", "--seat", "user")
    with (run / "tickets.jsonl").open("a") as f:
        f.write('{"ts": "2026-11-18T00:00:00Z", "by": "da')  # a writer died mid-line
    assert b(run, "add", "second", "--seat", "user") == 0
    events, bad = board.read_events(run)
    assert [e["title"] for e in events if e["op"] == "add"] == ["first", "second"]
    assert bad == 1


def test_a_view_that_fails_to_write_keeps_the_event_and_says_render(
    run, monkeypatch, capsys
):
    real = board.write_atomic

    def failing(path, text):
        if path.name == "board.html":
            raise OSError(28, "No space left on device")
        real(path, text)

    monkeypatch.setattr(board, "write_atomic", failing)
    assert b(run, "add", "x", "--seat", "user") == 0
    assert "run `board.py render`, do not repeat" in capsys.readouterr().err
    assert list(tickets(run)) == ["T1"]


def test_render_keeps_a_hand_written_board(run):
    (run / "board.md").write_text("# Team board: efficient reads\n")
    assert b(run, "render") == 0
    assert (
        run / "board.before-tickets.md"
    ).read_text() == "# Team board: efficient reads\n"


def test_a_session_cwd_with_an_escaped_quote_is_decoded(tmp_path):
    p = tmp_path / "projects" / "-x"
    p.mkdir(parents=True)
    (p / "s1.jsonl").write_text(json.dumps({"cwd": '/w/a "q" b'}) + "\n")
    (s,) = board.session_cwds(tmp_path / "projects", None)
    assert s["first"] == '/w/a "q" b'


def test_an_old_merged_pr_does_not_hide_new_commits(run, tmp_path, monkeypatch, capsys):
    origin, repo, wt = tmp_path / "origin.git", tmp_path / "repo", tmp_path / "wt"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(tmp_path, "init", "-q", "-b", "main", str(repo))
    (repo / "a.txt").write_text("a\n")
    git(repo, "add", "a.txt")
    git(repo, "commit", "-qm", "base")
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "main")
    git(repo, "worktree", "add", "-q", "-b", "eq/reused", str(wt), "origin/main")
    (wt / "b.txt").write_text("b\n")
    git(wt, "add", "b.txt")
    git(wt, "commit", "-qm", "first PR")
    merged_head = git(wt, "rev-parse", "HEAD").strip()
    pr = {
        "number": 7,
        "state": "MERGED",
        "headRefName": "eq/reused",
        "headRefOid": merged_head,
    }
    monkeypatch.setattr(board, "pr_states", lambda repo: {"eq/reused": pr})
    argv = (
        "recover",
        "--repo",
        str(repo),
        "--projects",
        str(tmp_path / "none"),
        "--json",
    )
    assert b(run, *argv) == 0
    assert (
        json.loads(capsys.readouterr().out) == []
    )  # HEAD is the merged PR's head: settled
    (wt / "c.txt").write_text("c\n")
    git(wt, "add", "c.txt")
    git(wt, "commit", "-qm", "new work on the reused branch")
    assert b(run, *argv) == 0
    (row,) = json.loads(capsys.readouterr().out)
    assert (row["branch"], row["ahead"], row["pr_state"]) == ("eq/reused", 2, "merged")


def test_recover_refuses_a_base_that_is_not_a_ref(run, tmp_path, capsys):
    repo = tmp_path / "repo"
    git(tmp_path, "init", "-q", "-b", "master", str(repo))
    (repo / "a.txt").write_text("a\n")
    git(repo, "add", "a.txt")
    git(repo, "commit", "-qm", "base")
    assert (
        b(run, "recover", "--repo", str(repo), "--projects", str(tmp_path / "none"))
        == 2
    )
    assert "--base 'origin/main' is not a ref" in capsys.readouterr().err


def live(run, monkeypatch, tabs, title="Mac Orchestra", ref="workspace:9", wid=None):
    """A fake cmux whose one workspace (cmux's id `wid`, when given) has these terminal tabs, and
    a board tab."""
    surfaces = [{"title": t, "ref": r, "type": "terminal"} for t, r in tabs.items()]
    surfaces.append({"title": "board", "ref": "surface:99", "type": "browser"})
    tree = {
        "windows": [
            {
                "workspaces": [
                    {
                        "ref": ref,
                        **({"id": wid} if wid else {}),
                        "title": title,
                        "panes": [{"surfaces": surfaces}],
                    }
                ]
            }
        ]
    }
    (run.parent / "tree.json").write_text(json.dumps(tree))
    fake = run.parent / "cmux"
    fake.write_text(f"#!/bin/sh\ncat {run.parent / 'tree.json'}\n")
    fake.chmod(0o755)
    monkeypatch.setenv("ORCHESTRA_CMUX", str(fake))
    monkeypatch.setenv("BOARD_LIVE", "1")


def test_the_board_lists_the_tabs_that_are_open_and_flags_a_seat_that_left(
    run, monkeypatch, capsys
):
    (run / "agents.json").write_text(json.dumps({**ROSTER, "workspace": "workspace:9"}))
    assert b(run, "add", "one", "--seat", "user") == 0
    assert b(run, "take", "--seat", "agent4") == 0
    capsys.readouterr()
    # agent4's tab is closed and a deepseek tab was opened by hand; the board tab is no seat
    live(
        run,
        monkeypatch,
        {"orchestrator": "surface:1", "agent1": "surface:2", "deepseek": "surface:7"},
    )
    assert b(run, "show") == 0
    out = capsys.readouterr().out
    assert "Seats are the 3 tabs open now. Gone (tab closed): agent4." in out
    assert "| deepseek |" in out and "| board |" not in out
    assert "| agent4 | sol | T1 (0m since update) · SEAT GONE |" in out
    assert "agent4 (SEAT GONE: its tab is closed)" in out
    assert b(run, "render") == 0
    assert "tab closed" in (run / "board.html").read_text()


def holds_now(run):
    return board.holds_now(run, board.read_events(run)[0])


def test_a_seat_refused_a_ticket_not_its_own_holds_nobody(run, monkeypatch, capsys):
    b(run, "add", "work", "--seat", "user")
    assert b(run, "take", "T1", "--seat", "agent1") == 0
    b(run, "note", "T1", "here", "--worktree", str(run), "--seat", "agent1")
    monkeypatch.setattr(board.holds, "left_running", lambda wt, seat, r: ["41 node"] if seat == "agent1" else [])
    for command in (("drop", "T1", "x"), ("put", "T1"), ("put", "T1", "--done"), ("block", "T1", "x"), ("done", "T1")):
        capsys.readouterr()
        assert b(run, *command, "--seat", "agent4") == 1
        assert "41 node" not in capsys.readouterr().err and holds_now(run) == {}
    assert b(run, "note", "T1", "seen", "--pr", "7", "--seat", "agent4") == 0  # a note, nothing moves
    assert holds_now(run) == {} and tickets(run)["T1"]["state"] == "taken"
    assert b(run, "drop", "T1", "x", "--seat", "orchestrator") == 1  # a chief may: its seat is held
    assert list(holds_now(run)) == ["agent1"] and list(holds_now(run)["agent1"]) == ["running"]


def test_a_pr_whose_seats_tab_is_closed_comes_before_new_work(run, monkeypatch, capsys):
    (run / "agents.json").write_text(json.dumps({**ROSTER, "workspace": "workspace:9"}))
    b(run, "add", "one", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent4")
    b(run, "put", "T1", "--pr", "7", "--seat", "agent4")
    b(run, "add", "two", "--seat", "user")
    monkeypatch.setattr(board, "pr_needs", lambda t, cwd: "failing checks")
    # agent4 is still in the roster, but its tab is closed
    live(run, monkeypatch, {"orchestrator": "surface:1", "agent1": "surface:2"})
    capsys.readouterr()
    assert b(run, "take", "T2", "--seat", "agent1") == 1
    assert "PR 7 (T1) has failing checks" in capsys.readouterr().err
    # renamed by hand, its tab is still open
    live(run, monkeypatch, {"orchestrator": "surface:1", "agent1": "surface:2", "sol": "surface:3"})
    assert b(run, "take", "T2", "--seat", "agent1") == 0


def test_take_with_no_id_carries_on_with_the_pr_of_the_ticket_it_takes(run, monkeypatch):
    b(run, "add", "one", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "note", "T1", "up", "--pr", "7", "--seat", "agent1")
    b(run, "reopen", "T1", "not done", "--seat", "orchestrator")
    monkeypatch.setattr(board, "pr_needs", lambda t, cwd: "2 open review threads")
    assert b(run, "take", "--seat", "agent4") == 0
    assert tickets(run)["T1"]["seat"] == "agent4"


def test_a_run_whose_workspace_is_not_here_falls_back_to_the_roster(
    run, monkeypatch, capsys
):
    live(run, monkeypatch, {"x": "surface:1"}, title="Some other team")
    assert b(run, "show") == 0
    out = capsys.readouterr().out
    assert "the open tabs could not be read" in out and "| agent4 | sol |" in out
    assert "SEAT GONE" not in out


def test_watch_brings_the_roster_in_step_with_the_tabs(run, monkeypatch, capsys):
    data = {**ROSTER, "workspace": "workspace:1", "workspace_title": "Mac Orchestra"}
    (run / "agents.json").write_text(json.dumps(data))
    lineup = {
        "agents": {
            "agent9": {
                "cli": "pi",
                "model": "deepseek-flash",
                "model_window": "deepseek",
                "command": "pi",
            }
        }
    }
    (run / "lineup.json").write_text(json.dumps(lineup))
    # cmux restarted (a new workspace ref, new surfaces), agent4 is closed, deepseek is new
    live(
        run,
        monkeypatch,
        {
            "orchestrator": "surface:11",
            "agent1": "surface:12",
            "deepseek": "surface:13",
        },
    )
    assert b(run, "watch", "--once") == 0
    out = capsys.readouterr().out
    assert "agent4: tab closed, left the roster" in out
    assert "deepseek: new tab, joined the roster as deepseek-flash" in out
    agents = json.loads((run / "agents.json").read_text())["agents"]
    assert set(agents) == {"orchestrator", "agent1", "deepseek"}
    assert (
        agents["agent1"]["surface"] == "surface:12"
        and agents["agent1"]["model"] == "opus"
    )
    assert agents["deepseek"]["command"] == "pi"
    assert len(list(run.glob("agents.2*.json"))) == 1  # the old roster is kept
    assert "Seats are the 3 tabs open now." in (run / "board.md").read_text()
    assert b(run, "watch", "--once") == 0  # nothing changed: the roster is left alone
    assert len(list(run.glob("agents.2*.json"))) == 1


def test_a_tab_renamed_by_hand_is_still_its_seat(run, monkeypatch, capsys):
    (run / "agents.json").write_text(json.dumps({**ROSTER, "workspace": "workspace:9"}))
    assert b(run, "add", "one", "--seat", "user") == 0
    assert b(run, "take", "--seat", "agent4") == 0
    # agent4's tab was retitled sol in cmux; nobody edited agents.json
    live(
        run,
        monkeypatch,
        {"orchestrator": "surface:1", "sol": "surface:3", "agent1": "surface:2"},
    )
    assert b(run, "watch", "--once") == 0
    capsys.readouterr()
    agents = json.loads((run / "agents.json").read_text())["agents"]
    assert set(agents) == {
        "orchestrator",
        "agent1",
        "agent4",
    }  # kept, and no `sol` seat added
    assert agents["agent4"]["model"] == "sol" and not list(run.glob("agents.2*.json"))
    assert (
        b(run, "note", "T1", "still here", "--seat", "agent4") == 0
    )  # its seat name still works
    assert b(run, "show") == 0
    out = capsys.readouterr().out
    assert "in tab sol" in out and "SEAT GONE" not in out
    rows = [
        line.split("|")[1].strip() for line in out.splitlines() if line.startswith("| ")
    ]
    assert rows[1:4] == [
        "orchestrator",
        "agent4",
        "agent1",
    ]  # one row, in the tab's place
    assert "sol" not in rows[:4]


def test_an_entry_edited_to_a_new_tab_name_shows_both_names_when_both_have_tickets(
    run, monkeypatch, capsys
):
    data = json.loads(json.dumps({**ROSTER, "workspace": "workspace:9"}))
    data["agents"]["agent4"]["tab_title"] = "sol"
    (run / "agents.json").write_text(json.dumps(data))
    ts = "2026-11-20T00:0%d:00+00:00"
    (run / "tickets.jsonl").write_text(
        "".join(
            json.dumps(e) + "\n"
            for e in (
                {"op": "add", "id": "T1", "title": "one", "by": "user", "ts": ts % 0},
                {
                    "op": "take",
                    "id": "T1",
                    "by": "agent4",
                    "model": "sol",
                    "ts": ts % 1,
                },
                {"op": "add", "id": "T2", "title": "two", "by": "user", "ts": ts % 2},
                {"op": "take", "id": "T2", "by": "sol", "model": "sol", "ts": ts % 3},
            )
        )
    )
    live(
        run,
        monkeypatch,
        {"orchestrator": "surface:1", "agent1": "surface:2", "sol": "surface:3"},
    )
    assert b(run, "show") == 0
    out = capsys.readouterr().out
    assert "| sol | sol | T2" in out and "| agent4 | sol | T1" in out
    assert "in tab sol" in out and "SEAT GONE" not in out


def test_watch_rebuilds_when_tabs_are_reordered_and_survives_a_failed_write(
    run, monkeypatch, capsys
):
    (run / "agents.json").write_text(json.dumps({**ROSTER, "workspace": "workspace:9"}))
    live(
        run,
        monkeypatch,
        {"agent4": "surface:3", "orchestrator": "surface:1", "agent1": "surface:2"},
    )
    wrote, real = [], board.write_views

    def flaky(r, md, page):
        wrote.append(md)
        if len(wrote) == 1:
            raise OSError("disk full")
        real(r, md, page)

    monkeypatch.setattr(board, "write_views", flaky)
    monkeypatch.setattr(board.time, "sleep", lambda _s: None)
    polls = iter([True, True, True, False])
    monkeypatch.setattr(
        type(run), "is_dir", lambda self: next(polls) if self == run else True
    )
    assert b(run, "watch", "--every", "0") == 0
    assert (
        "watch: " in capsys.readouterr().err and len(wrote) == 2
    )  # retried, then quiet
    md = (run / "board.md").read_text()
    assert md.index("| agent4 |") < md.index(
        "| orchestrator |"
    )  # the workspace's order


def test_the_html_board_says_when_the_tabs_could_not_be_read(run, monkeypatch):
    live(run, monkeypatch, {"x": "surface:1"}, title="Some other team")
    assert b(run, "render") == 0
    assert "the open tabs could not be read" in (run / "board.html").read_text()


def test_a_new_tab_takes_its_model_from_a_lineup_written_as_a_list(
    run, monkeypatch, capsys
):
    (run / "agents.json").write_text(json.dumps({**ROSTER, "workspace": "workspace:9"}))
    lineup = {
        "agents": [
            {
                "tab_title": "agent9",
                "cli": "pi",
                "model": "deepseek-flash",
                "command": "pi",
            }
        ]
    }
    (run / "lineup.json").write_text(json.dumps(lineup))
    live(
        run,
        monkeypatch,
        {
            "orchestrator": "surface:1",
            "agent1": "surface:2",
            "agent4": "surface:3",
            "agent9": "surface:9",
        },
    )
    assert b(run, "watch", "--once") == 0
    assert (
        json.loads((run / "agents.json").read_text())["agents"]["agent9"]["model"]
        == "deepseek-flash"
    )


def test_watch_leaves_a_hand_written_board_alone(run, monkeypatch, capsys):
    (run / "agents.json").write_text(json.dumps({**ROSTER, "workspace": "workspace:9"}))
    (run / "board.md").write_text("# My own board\n")
    live(run, monkeypatch, {"orchestrator": "surface:1", "agent1": "surface:2"})
    assert b(run, "watch", "--once") == 0
    assert (run / "board.md").read_text() == "# My own board\n"
    assert not (run / "board.html").exists()
    assert (
        "agent4" not in json.loads((run / "agents.json").read_text())["agents"]
    )  # roster still synced


def test_a_stored_ref_that_now_names_another_workspace_is_not_trusted(
    run, monkeypatch, capsys
):
    data = {**ROSTER, "workspace": "workspace:9", "workspace_title": "Mac Orchestra"}
    (run / "agents.json").write_text(json.dumps(data))
    before = (run / "agents.json").read_text()
    # after a restart workspace:9 is some other workspace, and the team's is not open
    live(
        run, monkeypatch, {"notes": "surface:1", "shell": "surface:2"}, title="Scratch"
    )
    assert b(run, "watch", "--once") == 0
    assert (run / "agents.json").read_text() == before
    assert "the open tabs could not be read" in (run / "board.md").read_text()


def test_tmux_seats_are_live_by_pane_id_or_session_name(run, monkeypatch, tmp_path):
    """The server records pane ids (%N) as tmux_target, issue lanes session names: both count as live, and a
    seat whose pane and session are both gone does not."""
    fake = tmp_path / "tmux"
    fake.write_text(
        "#!/bin/sh\n"
        'case "$*" in *list-panes*) printf "orchestrator\\t%%0\\nagent1\\t%%7\\nlane-a\\t%%9\\n" ;; esac\n'
    )
    fake.chmod(0o755)
    monkeypatch.setenv("LANES_TMUX", str(fake))
    monkeypatch.setenv("BOARD_LIVE", "1")
    (run / "agents.json").write_text(json.dumps({
        "transport": "tmux", "tmux_socket": "default",
        "agents": {
            "orchestrator": {"tab_title": "orchestrator", "tmux_target": "%0"},
            "agent1": {"tab_title": "agent1", "tmux_target": "%3"},
            "agent4": {"tab_title": "agent4", "tmux_target": "%4"},
            "lane": {"tab_title": "lane", "tmux_target": "lane-a"},
        },
    }))
    assert board.live_tabs(run) == {"orchestrator": "%0", "agent1": "%3", "lane": "lane-a"}


def test_a_tmux_run_is_over_once_its_sessions_are_another_runs(run, monkeypatch, tmp_path):
    """The server marks a session with its run; issue lanes record when they made theirs."""
    fake = tmp_path / "tmux"
    monkeypatch.setenv("LANES_TMUX", str(fake))
    monkeypatch.setenv("BOARD_LIVE", "1")
    (run / "agents.json").write_text(json.dumps({
        "transport": "tmux", "tmux_socket": "default",
        "agents": {
            "agent1": {"tab_title": "agent1", "tmux_target": "%1"},
            "lane": {"tab_title": "lane", "tmux_target": "lane", "tmux_session_created": "100"},
        },
    }))

    def reading(*rows: str):
        fake.write_text("#!/bin/sh\ncat <<'END'\n" + "\n".join(rows) + "\nEND\n")
        fake.chmod(0o755)
        tabs, over = board.live_reading(run)
        return sorted(tabs), over

    ours, theirs = f"agent1\t%1\t50\t{run}", "agent1\t%1\t50\t/another/run"
    assert reading(ours, "lane\t%2\t100\t") == (["agent1", "lane"], False)
    assert reading(ours, "lane\t%2\t200\t") == (["agent1"], False)
    assert reading(theirs, "lane\t%2\t200\t") == ([], True)
    assert reading("other\t%9\t50\t") == ([], False)  # closed, and may be started again


def test_a_second_teams_seat_is_not_live_by_the_first_teams_session(run, monkeypatch, tmp_path):
    """Two teams on one server: b-agent1 closed while the first team's agent1 still runs. The
    second team's seat records its own session, so the first team's does not keep it live."""
    fake = tmp_path / "tmux"
    fake.write_text(
        "#!/bin/sh\n"
        'case "$*" in *list-panes*) printf "agent1\\t%%1\\nb-agent2\\t%%8\\n" ;; esac\n'
    )
    fake.chmod(0o755)
    monkeypatch.setenv("LANES_TMUX", str(fake))
    monkeypatch.setenv("BOARD_LIVE", "1")
    (run / "agents.json").write_text(json.dumps({
        "transport": "tmux", "tmux_socket": "default",
        "agents": {
            "agent1": {"tab_title": "agent1", "tmux_target": "%5", "tmux_session": "b-agent1"},
            "agent2": {"tab_title": "agent2", "tmux_target": "%6", "tmux_session": "b-agent2"},
        },
    }))
    assert board.live_tabs(run) == {"agent2": "%6"}  # agent2 restarted in its own session


# ---------------------------------------------------------------------------------- comments


@pytest.fixture
def prun(tmp_path, monkeypatch, pg_dsn):
    """A Postgres-backed run with the test roster and tickets T1 and T2."""
    import store

    monkeypatch.delenv("TEAM_SEAT", raising=False)
    monkeypatch.delenv("TEAM_RUN", raising=False)
    monkeypatch.setenv("BOARD_LIVE", "0")
    r = tmp_path / "prun"
    store.new_run(r, pg_dsn, "mac", "prun", tmp_path / "mac.lock").write_roster(ROSTER)
    assert b(r, "add", "first", "--seat", "user") == 0
    assert b(r, "add", "second", "--seat", "user") == 0
    return r


@pytest.mark.parametrize(
    "text, result",
    [
        ("", "empty"),
        ("  \n ", "empty"),
        ("x" * 2001, "2000"),
        ("a\x07b", "control"),
        ("line1\r\nline2\rline3", "line1\nline2\nline3"),
        ("  tab\there  ", "tab\there"),
    ],
)
def test_comment_rules(text, result):
    if result in ("empty", "2000", "control"):
        with pytest.raises(board.BoardError, match=result):
            board.clean_comment(text)
    else:
        assert board.clean_comment(text) == result


def test_a_comment_is_saved_and_read_back(prun, capsys):
    assert b(prun, "--seat", "user", "comment", "T1", "Use the newest-first sort") == 0
    capsys.readouterr()
    assert b(prun, "comments", "T1") == 0
    out = capsys.readouterr().out
    assert "user: Use the newest-first sort" in out
    assert b(prun, "comments", "T1", "--json") == 0
    got = json.loads(capsys.readouterr().out)
    assert [(c["by"], c["body"]) for c in got] == [("user", "Use the newest-first sort")]


def test_a_comment_from_stdin_keeps_its_lines(prun, monkeypatch, capsys):
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO("a\nb\n"))
    assert b(prun, "--seat", "agent1", "comment", "T2", "-") == 0
    capsys.readouterr()
    assert b(prun, "comments", "T2", "--json") == 0
    assert [c["body"] for c in json.loads(capsys.readouterr().out)] == ["a\nb"]


def test_a_comment_on_a_missing_ticket_is_refused(prun, capsys):
    import store

    assert b(prun, "--seat", "user", "comment", "T9", "hello") == 2
    assert "no ticket 'T9'" in capsys.readouterr().err
    assert store.store_for(prun).comments() == []


def test_a_comment_on_a_file_run_says_it_needs_postgres(run, capsys):
    b(run, "add", "one", "--seat", "user")
    assert b(run, "--seat", "user", "comment", "T1", "hello") == 2
    assert "comments need the Postgres record" in capsys.readouterr().err


def test_a_seat_not_in_the_roster_cannot_comment(prun, capsys):
    assert b(prun, "--seat", "agent9", "comment", "T1", "hello") == 2
    assert "is not in the run's roster" in capsys.readouterr().err


def test_a_seat_that_takes_its_own_ticket_from_an_earlier_run_picks_it_up_for_this_run(prun, tmp_path, pg_dsn):
    """A ticket a seat still holds, or has in review, from an earlier run on the team's store is
    history to a new run until that seat takes it again; then the new run has it, its state as it was."""
    import store

    assert b(prun, "take", "T1", "--seat", "agent1") == 0
    assert b(prun, "take", "T2", "--seat", "agent4") == 0
    assert b(prun, "put", "T2", "--pr", "7", "--seat", "agent4") == 0
    later = tmp_path / "later"
    store.new_run(later, pg_dsn, "mac", "later", tmp_path / "mac.lock").write_roster(ROSTER)

    def has() -> dict[str, str]:
        return {k: t["state"] for k, t in board.run_tickets(board.read_events(later)[0], "later").items()}

    assert has() == {}
    assert b(later, "take", "T1", "--seat", "agent1") == 0
    assert b(later, "take", "T2", "--seat", "agent4") == 0
    assert has() == {"T1": "taken", "T2": "review"}
    assert set(board.run_tickets(board.read_events(prun)[0], "prun")) == set()  # the earlier run let them go


def test_take_shows_the_tickets_comments(prun, capsys):
    b(prun, "--seat", "user", "comment", "T1", "Read the spec's last section\nthen start")
    capsys.readouterr()
    assert b(prun, "take", "T1", "--seat", "agent1") == 0
    out = capsys.readouterr().out
    assert "  comments:" in out
    assert "user: Read the spec's last section\n      then start" in out


def test_take_names_where_older_comments_are(prun, capsys):
    for i in range(12):
        b(prun, "--seat", "user", "comment", "T1", f"note {i}")
    capsys.readouterr()
    assert b(prun, "take", "T1", "--seat", "agent1") == 0
    out = capsys.readouterr().out
    assert "note 1\n" not in out and "note 2" in out and "note 11" in out
    assert "(2 earlier: board.py comments T1)" in out


@pytest.mark.parametrize(
    "state, seat, owner, expected",
    [
        ("taken", "agent3", None, "agent3"),
        ("review", None, "agent2", "agent2"),
        ("open", None, "agent2", "orchestrator"),
        ("blocked", None, "agent2", "orchestrator"),
        ("waiting", None, "agent2", "orchestrator"),
        ("done", None, "agent2", "orchestrator"),
        ("taken", "agent9", None, "orchestrator"),  # not in the roster
    ],
)
def test_recipient(state, seat, owner, expected):
    t = {"state": state, "seat": seat, "owner": owner}
    assert board.recipient(t, ["orchestrator", "agent2", "agent3"]) == expected


def test_show_counts_comments(prun, capsys):
    b(prun, "--seat", "user", "comment", "T1", "one")
    b(prun, "--seat", "agent1", "comment", "T1", "two")
    b(prun, "--seat", "user", "comment", "T2", "three")
    capsys.readouterr()
    assert b(prun, "show") == 0
    lines = capsys.readouterr().out.splitlines()
    assert any("**T1** first" in ln and ln.endswith("· 2 comments") for ln in lines)
    assert any("**T2** second" in ln and ln.endswith("· 1 comment") for ln in lines)
    assert any("the record is Postgres" in ln for ln in lines)


def test_watch_keeps_a_postgres_runs_seats_in_step(tmp_path, monkeypatch, pg_dsn, capsys):
    import store

    monkeypatch.delenv("TEAM_SEAT", raising=False)
    r = tmp_path / "prun"
    data = {**ROSTER, "workspace": "workspace:1", "workspace_title": "Mac Orchestra"}
    store.new_run(r, pg_dsn, "mac", "prun", tmp_path / "mac.lock").write_roster(data)
    live(r, monkeypatch, {"orchestrator": "surface:11", "agent1": "surface:12"})
    assert b(r, "watch", "--once") == 0
    assert "agent4: tab closed, left the roster" in capsys.readouterr().out
    agents = store.store_for(r).roster_data()["agents"]
    assert set(agents) == {"orchestrator", "agent1"}
    assert agents["agent1"]["surface"] == "surface:12"
    assert not list(r.glob("agents*.json"))


def test_watch_outlives_a_postgres_outage(tmp_path, monkeypatch, pg_dsn, capsys):
    import pg
    import store

    monkeypatch.delenv("TEAM_SEAT", raising=False)
    r = tmp_path / "prun"
    data = {**ROSTER, "workspace": "workspace:1", "workspace_title": "Mac Orchestra"}
    store.new_run(r, pg_dsn, "mac", "prun", tmp_path / "mac.lock").write_roster(data)
    live(r, monkeypatch, {"orchestrator": "surface:11", "agent1": "surface:12"})
    calls, real = [], board.sync_roster

    def flaky(run, tabs):
        calls.append(run)
        if len(calls) == 1:
            raise pg.PgError("could not connect to server")  # Postgres restarting
        return real(run, tabs)

    monkeypatch.setattr(board, "sync_roster", flaky)
    monkeypatch.setattr(board.time, "sleep", lambda _s: None)
    polls = iter([True, True, True, False])
    monkeypatch.setattr(type(r), "is_dir", lambda self: next(polls) if self == r else True)
    assert b(r, "watch", "--every", "0") == 0
    assert "watch: could not connect to server" in capsys.readouterr().err and len(calls) == 2
    assert set(store.store_for(r).roster_data()["agents"]) == {"orchestrator", "agent1"}


def test_watch_outlives_a_postgres_outage_at_the_roster_read(
    tmp_path, monkeypatch, pg_dsn, capsys, own_sleep
):
    import pg
    import store

    monkeypatch.delenv("TEAM_SEAT", raising=False)
    r = tmp_path / "prun"
    data = {**ROSTER, "workspace": "workspace:9", "workspace_title": "Mac Orchestra"}
    store.new_run(r, pg_dsn, "mac", "prun", tmp_path / "mac.lock").write_roster(data)
    live(r, monkeypatch, {"orchestrator": "surface:11", "agent1": "surface:12"})
    calls, real = [], board.roster_file

    def flaky(run):
        calls.append(run)
        if len(calls) == 1:  # the first read of the first poll: live_tabs asks for the roster
            raise pg.PgError("could not connect to server")
        return real(run)

    monkeypatch.setattr(board, "roster_file", flaky)
    slept: list[float] = []
    own_sleep(board, slept.append)
    # two polls: the one Postgres refused, then one that syncs; the run "goes" after the second
    monkeypatch.setattr(type(r), "is_dir", lambda self: len(slept) < 2 if self == r else True)
    assert b(r, "watch", "--every", "0") == 0
    assert "watch: could not connect to server" in capsys.readouterr().err
    assert set(store.store_for(r).roster_data()["agents"]) == {"orchestrator", "agent1"}


def page(run: Path, **kw) -> str:
    return board.views(run, board.read_events(run)[0], **kw)[1]


def test_needs_attention_is_last_and_counts_its_rows(run):
    for n in range(7):
        b(run, "add", f"t{n}", "--seat", "user")
        b(run, "take", f"T{n + 1}", "--seat", "agent1")
        b(run, "block", f"T{n + 1}", "needs a ruling", "--human", "--needs", "access", "--seat", "agent1")
    html = page(run)
    assert "<h2>Needs attention <span>7</span></h2>" in html
    assert html.index("<h2>Report cards") < html.index("<h2>Activity") < html.index("<h2>Needs attention")
    box = html[html.index('<ul class="alerts" id="alerts">') :]
    assert box[: box.index("</ul>")].count("<li ") == 7


def test_what_waits_on_the_person_comes_first_with_its_whole_question(run, capsys):
    ask = "which of the two accounts pays for the trial? " + "x" * 240
    b(run, "add", "a", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "block", "T1", ask, "--human", "--needs", "money", "--seat", "agent1")
    capsys.readouterr()
    assert b(run, "show") == 0
    for view, mark in ((page(run), "<h2>"), (capsys.readouterr().out, "## ")):
        top = view[: view.index(f"{mark}Report cards")]
        assert f"{mark}Waiting on the user" in top and f"{ask} (needs: money)" in top
        assert view.count(f"{mark}Waiting on the user") == 1  # moved, not repeated among the columns


def test_a_note_on_a_ticket_that_waits_on_the_person_keeps_the_question(run, capsys):
    b(run, "add", "a", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "block", "T1", "which account pays?", "--human", "--needs", "money", "--seat", "agent1")
    assert b(run, "note", "T1", "the research is in", "--seat", "agent1") == 0
    assert "T1 waits on the user: which account pays? (needs: money)" in page(run)
    assert "**T1** which account pays? (needs: money)" in board.pick_up_here(run)
    capsys.readouterr()
    assert b(run, "show", "T1") == 0
    assert "note: the research is in" in capsys.readouterr().out


def test_the_file_view_has_no_comment_box(run):
    b(run, "add", "one", "--seat", "user")
    html = page(run)
    assert "<form" not in html and 'id="t-T1"' in html and "record: tickets.jsonl" in html


def test_the_server_view_has_a_box_on_every_ticket(prun):
    html = page(prun, server=True)
    assert html.count('action="/comment"') == 2 and html.count('method="post"') == 2
    assert 'name="id" value="T1"' in html and 'name="id" value="T2"' in html
    assert '<textarea name="text" maxlength="2000" required' in html
    assert "record: Postgres" in html


def test_a_comment_is_escaped_and_keeps_its_line_breaks(prun):
    b(prun, "--seat", "user", "comment", "T1", "<script>alert(1)</script>\nsecond")
    html = page(prun, server=True)
    assert "&lt;script&gt;alert(1)&lt;/script&gt;\nsecond" in html
    assert "<script>alert" not in html
    assert ".cm-body{white-space:pre-wrap" in html


def test_the_summary_counts_comments(prun):
    b(prun, "--seat", "user", "comment", "T1", "one")
    b(prun, "--seat", "agent1", "comment", "T1", "two")
    html = page(prun, server=True)
    t1 = html[html.index('id="t-T1"') : html.index('id="t-T2"')]
    t2 = html[html.index('id="t-T2"') :]
    assert "<summary>2 comments</summary>" in t1
    assert "<summary>add a comment</summary>" in t2.split("</details>")[0]


def test_a_notice_is_shown_once_escaped(prun):
    html = page(prun, server=True, notice="saved <b>")
    assert html.count("saved &lt;b&gt;") == 1 and "saved <b>" not in html
    assert 'class="notice"' not in page(prun, server=True)


def test_after_a_post_the_page_opens_that_tickets_comments(prun):
    # the 303 lands on /?said=...#t-ID; the new comment is in that card's folded list
    html = page(prun, server=True)
    script = html[html.index("<script>") :]
    opens = "const cm=at.querySelector('details.cm');if(cm)cm.open=true;"
    assert opens in script
    assert script.index(opens) < script.index("history.replaceState")  # before the hash is gone


def test_the_page_waits_to_reload_while_a_comment_is_being_written(prun, run):
    html = page(prun, server=True)
    script = html[html.index("<script>") :]
    assert "function busy()" in script and "details.cm[open]" in script
    assert "document.activeElement" in script and "t.value.trim()" in script
    assert script.index("if(busy())") < script.index("location.reload()")
    assert f"const RELOAD={board.RELOAD_S * 1000}" in script
    assert "history.replaceState(null,'',location.pathname)" in script
    b(run, "add", "one", "--seat", "user")
    assert "function busy()" not in page(run)  # a file run's page keeps its plain reload


def test_the_recorded_workspace_id_picks_the_teams_workspace(run, monkeypatch):
    data = {**ROSTER, "workspace": "workspace:9", "workspace_id": "ID-MINE",
            "workspace_title": "Mac Orchestra"}
    (run / "agents.json").write_text(json.dumps(data))

    def ws(ref, wid, tab, surf):
        return {"ref": ref, "id": wid, "title": "Mac Orchestra",
                "panes": [{"surfaces": [{"title": tab, "ref": surf, "type": "terminal"}]}]}

    # after a cmux restart another workspace of the same title holds the recorded ref
    tree = {"windows": [{"workspaces": [ws("workspace:9", "ID-OTHER", "agent1", "surface:1"),
                                        ws("workspace:5", "ID-MINE", "orchestrator", "surface:7")]}]}
    (run.parent / "tree.json").write_text(json.dumps(tree))
    fake = run.parent / "cmux"
    fake.write_text(f"#!/bin/sh\ncat {run.parent / 'tree.json'}\n")
    fake.chmod(0o755)
    monkeypatch.setenv("ORCHESTRA_CMUX", str(fake))
    monkeypatch.setenv("BOARD_LIVE", "1")
    assert board.live_tabs(run) == {"orchestrator": "surface:7"}


def second_run(run, name, wid):
    """Another run of the team beside `run`, whose roster recorded this workspace id."""
    other = run.parent / name
    other.mkdir()
    data = {**ROSTER, "workspace_id": wid, "workspace_title": "Mac Orchestra"}
    (other / "agents.json").write_text(json.dumps(data))
    return other


def test_a_run_never_reads_the_tabs_of_a_workspace_another_run_recorded(run, monkeypatch):
    data = {**ROSTER, "workspace_id": "ID-OLD", "workspace_title": "Mac Orchestra"}
    (run / "agents.json").write_text(json.dumps(data))
    newer = second_run(run, "newer", "ID-NEW")
    # the older run's workspace was closed and a newer run opened one with the same title
    live(run, monkeypatch, {"orchestrator": "surface:7"}, wid="ID-NEW")
    assert board.live_tabs(run) is None
    assert board.live_tabs(newer) == {"orchestrator": "surface:7"}


def test_a_workspace_only_renumbered_is_still_found_by_its_title(run, monkeypatch):
    data = {**ROSTER, "workspace_id": "ID-OLD", "workspace_title": "Mac Orchestra"}
    (run / "agents.json").write_text(json.dumps(data))
    second_run(run, "elsewhere", "ID-ELSEWHERE")  # its workspace is not the one that is open
    live(run, monkeypatch, {"orchestrator": "surface:7"}, wid="ID-RENUMBERED")
    assert board.live_tabs(run) == {"orchestrator": "surface:7"}


class Polled(Exception):
    """The watcher went back to sleep: it did not end."""


@pytest.fixture
def end_at_sleep(own_sleep):
    def sleep(seconds):
        raise Polled()

    own_sleep(board, sleep)


def test_a_watcher_ends_when_another_run_owns_the_workspace_with_its_title(
    run, monkeypatch, capsys, end_at_sleep
):
    data = {**ROSTER, "workspace_id": "ID-OLD", "workspace_title": "Mac Orchestra"}
    (run / "agents.json").write_text(json.dumps(data))
    second_run(run, "newer", "ID-NEW")
    live(run, monkeypatch, {"orchestrator": "surface:7", "agent9": "surface:8"}, wid="ID-NEW")
    before = (run / "agents.json").read_text()
    assert b(run, "watch") == 0  # returns; a watcher that kept polling would raise Polled
    assert (run / "agents.json").read_text() == before
    assert "another run" in capsys.readouterr().out


def test_a_watcher_whose_workspace_is_only_closed_keeps_watching(run, monkeypatch, end_at_sleep):
    data = {**ROSTER, "workspace_id": "ID-OLD", "workspace_title": "Mac Orchestra"}
    (run / "agents.json").write_text(json.dumps(data))
    second_run(run, "newer", "ID-NEW")
    live(run, monkeypatch, {"x": "surface:1"}, title="Some other team", wid="ID-NEW")
    with pytest.raises(Polled):
        b(run, "watch")


def test_the_apps_own_cmux_reads_the_tabs_when_no_command_is_set(run, monkeypatch):
    (run / "agents.json").write_text(json.dumps({**ROSTER, "workspace_title": "Mac Orchestra"}))
    live(run, monkeypatch, {"orchestrator": "surface:7"}, wid="ID-X")
    # `cmux` on PATH may be an older install: the app hands every surface the path of its own
    monkeypatch.setenv("CMUX_BUNDLED_CLI_PATH", os.environ["ORCHESTRA_CMUX"])
    monkeypatch.delenv("ORCHESTRA_CMUX")
    bindir = run.parent / "old"
    bindir.mkdir()
    (bindir / "cmux").write_text("#!/bin/sh\necho 'unknown resource scope' >&2\nexit 1\n")
    (bindir / "cmux").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bindir}:{os.environ['PATH']}")
    assert board.live_tabs(run) == {"orchestrator": "surface:7"}


def test_every_card_on_a_live_page_has_a_comment_box(prun):
    # past a column's first 20, the rest fold under "N more", each still with its box
    for i in range(22):
        assert b(prun, "add", f"later {i}", "--needs", "T1", "--seat", "user") == 0
    html = page(prun, server=True)
    assert html.count("<form") == 24 and all(f'id="t-T{n}"' in html for n in range(1, 25))
    assert html.count('<details class="more"><summary>and 2 more</summary>') == 1
    assert "more in board.md" not in html


def test_landing_on_a_folded_card_opens_its_fold_and_an_open_fold_holds_the_reload(prun):
    script = page(prun, server=True)
    script = script[script.index("<script>") :]
    opens = "const more=at.closest('details.more');if(more)more.open=true;"
    assert opens in script and script.index(opens) < script.index("at.scrollIntoView")
    assert "details.cm[open],details.more[open]" in script


def test_the_file_page_still_points_past_its_first_20_to_board_md(run):
    assert b(run, "add", "first", "--seat", "user") == 0
    for i in range(22):
        assert b(run, "add", f"later {i}", "--needs", "T1", "--seat", "user") == 0
    html = page(run)
    assert "and 2 more in board.md" in html and 'class="more"' not in html


def test_agent_team_human_names_the_person_who_answers_and_grades(run, monkeypatch, capsys):
    monkeypatch.setenv("AGENT_TEAM_HUMAN", "Sam")
    b(run, "add", "a", "--seat", "sam")
    b(run, "add", "b", "--seat", "sam")
    b(run, "take", "T1", "--seat", "agent1")
    assert b(run, "block", "T1", "which sort?", "--human", "--needs", "access", "--seat", "agent1") == 0
    assert "T1: waiting on Sam (which sort?)" in capsys.readouterr().out
    assert tickets(run)["T1"]["state"] == "waiting"
    assert "## Waiting on Sam" in (run / "board.md").read_text()
    b(run, "take", "T2", "--seat", "agent4")
    b(run, "put", "T2", "--done", "--seat", "agent4")
    assert b(run, "grade", "T2", "clean", "--seat", "user") != 0  # `user` is no one's seat now
    assert b(run, "grade", "T2", "clean", "--seat", "sam") == 0


def test_a_question_recorded_before_0_8_0_still_waits_on_the_person(run, monkeypatch):
    # Before 0.8.0 a block event marked a question with the person's seat as its key.
    monkeypatch.setenv("AGENT_TEAM_HUMAN", "Sam")
    ts = "2026-11-20T00:0%d:00+00:00"
    events = [
        {"op": "add", "id": "T1", "title": "one", "by": "sam", "ts": ts % 0},
        {"op": "take", "id": "T1", "by": "agent1", "model": "opus", "ts": ts % 1},
        {"op": "block", "id": "T1", "by": "agent1", "text": "which?", "sam": True, "ts": ts % 2},
    ]  # fmt: skip
    (run / "tickets.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    assert tickets(run)["T1"]["state"] == "waiting"


def test_the_page_sends_no_referrer_with_its_font_request(run):
    # the board's address (a tailnet name on a server) must not reach the font host
    assert b(run, "render") == 0
    page = (run / "board.html").read_text()
    links = re.findall(r"<link [^>]*https?://[^>]*>", page)
    assert links and all('referrerpolicy="no-referrer"' in link for link in links)
    assert '<meta name="referrer"' not in page  # a page-wide policy would null the comment Origin


def test_a_title_from_outside_is_read_from_stdin_and_never_reaches_the_shell(run, tmp_path):
    """A Linear title is someone else's text: passed as `-` in a quoted heredoc, `$(...)` in it
    stays text."""
    script = Path(board.__file__)
    line = (f"{sys.executable} {script} --run {run} add --id ENG-42 --seat user - <<'TITLE'\n"
            "Fix $(touch pwned) and `touch pwned2`\nTITLE\n")
    got = subprocess.run(["/bin/sh", "-c", line], cwd=tmp_path, capture_output=True, text=True,
                         env={**os.environ, "BOARD_LIVE": "0"})
    assert got.returncode == 0, got.stderr
    assert tickets(run)["ENG-42"]["title"] == "Fix $(touch pwned) and `touch pwned2`"
    assert not (tmp_path / "pwned").exists() and not (tmp_path / "pwned2").exists()


def test_a_run_names_its_tickets_and_take_leaves_the_rest(run, capsys):
    b(run, "add", "this run's", "--seat", "user")
    b(run, "add", "an earlier run's", "--prio", "1", "--seat", "user")
    assert b(run, "scope", "T1", "--seat", "agent1") == 1  # only a chief
    assert b(run, "scope", "T9", "--seat", "orchestrator") == 2  # not on the board
    assert b(run, "scope", "T1", "--seat", "orchestrator") == 0
    capsys.readouterr()
    assert b(run, "take", "T2", "--seat", "agent1") == 1
    assert "T2 is not one of this run's tickets" in capsys.readouterr().err
    assert b(run, "take", "--seat", "agent1") == 0  # T2 comes first by prio, but is not this run's
    assert tickets(run)["T1"]["seat"] == "agent1"
    b(run, "add", "added since", "--seat", "orchestrator")
    assert b(run, "take", "T3", "--seat", "agent4") == 0


def test_a_runs_scope_holds_in_that_run_only(prun, tmp_path, capsys):
    import store

    assert b(prun, "scope", "T1", "--seat", "orchestrator") == 0
    assert b(prun, "take", "T2", "--seat", "agent1") == 1
    later = tmp_path / "later"
    store.new_run(later, store.store_for(prun).dsn, "mac", "later", tmp_path / "mac.lock").write_roster(ROSTER)
    assert b(later, "take", "T2", "--seat", "agent1") == 0  # the next run named none


def pr(number: int, head_repo: str = "acme/app", head: str = "abc") -> dict:
    """One open PR's node as BRANCH_PR reads it: its number, the repo its branch is in, its head commit."""
    return {"number": number, "headRepository": {"nameWithOwner": head_repo}, "headRefOid": head}


def by_branch(monkeypatch, prs: dict, origin: str = "acme/app") -> list:
    """Answer board.gh_graphql's question for a branch's open PRs as GitHub does: `prs` maps a branch
    to its PR's number, or to its PRs' nodes. Each question is kept as (branch, repo asked)."""
    asked = []

    def fake(variables: dict, cwd: str | None, repo: str | None, query: str = board.PR_QUERY) -> dict:
        asked.append((variables["branch"], repo))
        got = prs.get(variables["branch"], [])
        nodes = [pr(got)] if isinstance(got, int) else got
        return {"data": {"repository": {"pullRequests": {"nodes": nodes}}}}

    monkeypatch.setattr(board, "gh_graphql", fake)
    monkeypatch.setattr(board, "slug", lambda path: origin)  # the repo the worktree pushes to
    # a ticket with a branch has its worktree checked out at abc, its branch's tip left at old, and
    # nothing left running in it
    monkeypatch.setattr(board, "workdir", lambda t: "/wt" if t["branch"] else None)
    monkeypatch.setattr(board, "ask", lambda argv: ("abc\n" if argv[-1] == "HEAD" else "old\n") if "rev-parse" in argv else None)
    monkeypatch.setattr(board.holds, "left_running", lambda *_: [])
    return asked


def test_a_pr_is_found_only_from_a_worktree_at_its_head_and_the_refusal_says_why(run, monkeypatch, capsys):
    by_branch(monkeypatch, {"fix-a": [pr(12, head="other")]})
    b(run, "add", "one", "--branch", "fix-a", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    capsys.readouterr()
    assert b(run, "put", "T1", "--seat", "agent1") == 1  # its head is not this worktree's commit
    assert "PR #12 from fix-a is not at your worktree's commit abc: push it" in capsys.readouterr().err
    monkeypatch.setattr(board, "workdir", lambda t: None)
    assert b(run, "put", "T1", "--seat", "agent1") == 1  # no worktree, so no commit to match
    assert "no worktree on this machine" in capsys.readouterr().err
    assert tickets(run)["T1"]["pr"] is None


def test_a_ticket_goes_to_review_with_its_pr(run, monkeypatch, capsys):
    asked = by_branch(monkeypatch, {"fix-a": 12})
    b(run, "add", "named", "--branch", "fix-a", "--seat", "user")
    b(run, "add", "no branch", "--seat", "user")
    b(run, "add", "no PR yet", "--branch", "fix-c", "--seat", "user")
    b(run, "add", "a research note", "--class", "research", "--seat", "user")
    for tid, seat in (("T1", "agent1"), ("T2", "agent4")):
        b(run, "take", tid, "--seat", seat)
    assert b(run, "put", "T1", "--seat", "agent1") == 0  # its branch's open PR
    assert (tickets(run)["T1"]["state"], tickets(run)["T1"]["pr"]) == ("review", 12)
    capsys.readouterr()
    assert b(run, "put", "T2", "--seat", "agent4") == 1
    assert "`board put T2 --pr <number>`" in capsys.readouterr().err
    assert tickets(run)["T2"]["state"] == "taken"
    assert b(run, "put", "T2", "--pr", "13", "--seat", "agent4") == 0
    b(run, "take", "T3", "--seat", "agent1")
    assert b(run, "put", "T3", "--seat", "agent1") == 1
    assert "no open PR from branch fix-c" in capsys.readouterr().err
    assert b(run, "put", "T3", "--done", "--seat", "agent1") == 0  # nothing to merge
    b(run, "take", "T4", "--seat", "agent4")
    assert b(run, "put", "T4", "--seat", "agent4") == 0  # a research ticket builds nothing
    assert asked == [("fix-a", None), ("fix-c", None)]


def test_a_fork_pr_from_a_branch_of_the_same_name_is_not_taken(run, monkeypatch):
    fork, ours = pr(99, "stranger/app"), pr(12)  # the same branch name and commit, from someone's fork
    by_branch(monkeypatch, {"fix-a": [fork], "fix-b": [fork, ours]})
    b(run, "add", "one", "--branch", "fix-a", "--seat", "user")
    b(run, "add", "two", "--branch", "fix-b", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "take", "T2", "--seat", "agent4")
    assert b(run, "put", "T1", "--seat", "agent1") == 1 and tickets(run)["T1"]["pr"] is None
    assert b(run, "put", "T2", "--seat", "agent4") == 0 and tickets(run)["T2"]["pr"] == 12


def test_a_pr_from_the_tickets_own_fork_is_found_on_the_repo_it_names(run, monkeypatch):
    asked = by_branch(monkeypatch, {"fix-a": [pr(31, "me/app")]}, origin="me/app")  # pushed to a fork
    b(run, "add", "one", "--branch", "fix-a", "--repo", "acme/app", "--class", "build", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent1")
    assert b(run, "put", "T1", "--seat", "agent1") == 0 and tickets(run)["T1"]["pr"] == 31
    assert asked == [("fix-a", "acme/app")]  # its PR is on the repo it names, not on the fork


def test_two_prs_from_one_branch_at_its_commit_are_named_not_guessed(run, monkeypatch, capsys):
    by_branch(monkeypatch, {"fix-a": [pr(12), pr(13)]})  # one branch, opened against two bases
    b(run, "add", "one", "--branch", "fix-a", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    capsys.readouterr()
    assert b(run, "put", "T1", "--seat", "agent1") == 1 and tickets(run)["T1"]["pr"] is None
    assert "2 open PRs come from fix-a at this commit" in capsys.readouterr().err


def test_put_on_a_blocked_ticket_says_who_reopens_it(run, capsys):
    b(run, "add", "one", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "block", "T1", "stuck", "--seat", "agent1")
    capsys.readouterr()
    assert b(run, "put", "T1", "--pr", "7", "--seat", "agent1") == 1
    said = capsys.readouterr().err  # a seat's own reopen would be refused
    assert "the orchestrator reopens it" in said and "team send orchestrator" in said and "board reopen" not in said
    assert b(run, "put", "T1", "--pr", "7", "--seat", "orchestrator") == 1
    assert '`board reopen T1 "<why>"`' in capsys.readouterr().err


def test_a_line_over_the_limit_is_refused_with_its_length_and_the_fix(run, capsys):
    b(run, "add", "one", "--seat", "user")
    assert b(run, "note", "T1", "x" * 412, "--seat", "agent1") == 2
    err = capsys.readouterr().err
    assert "note is 412 characters, over 300" in err and "put the detail in a file and give its path" in err



def test_left_names_what_stops_the_team_ending_until_each_is_done(run, monkeypatch, capsys):
    github(monkeypatch, {10: (True, ["a"], [("src/x.py", 3, 1)])})
    monkeypatch.setattr(board, "pr_state", lambda run, t: "CLOSED")  # PR 11, once T2 is done
    b(run, "add", "merged", "--seat", "user")
    b(run, "add", "pr open", "--seat", "user")
    b(run, "add", "in hand", "--seat", "user")
    b(run, "add", "never started", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "10", "--seat", "agent1")
    b(run, "outcome", "T1", "--seat", "orchestrator")
    b(run, "take", "T2", "--seat", "agent4")
    b(run, "put", "T2", "--pr", "11", "--seat", "agent4")
    b(run, "block", "T2", "waits on a ruling", "--seat", "agent4")
    b(run, "take", "T3", "--seat", "agent1")
    capsys.readouterr()
    assert b(run, "left") == 1
    out = capsys.readouterr().out
    assert "PR 11 (T2) has no merge recorded" in out and "T3 is taken by agent1" in out
    assert "T2 has no handoff" in out and "T3 has no handoff" in out
    assert "T1" not in out and "T4" not in out  # merged and recorded; never started
    b(run, "drop", "T3", "out of time", "--seat", "agent1")
    b(run, "handoff", "T2", "blocked; ruling; rerun review", "--seat", "agent4")
    b(run, "handoff", "T3", "red test; the fix; next seat", "--seat", "agent1")
    b(run, "done", "T2", "PR closed", "--seat", "user")  # the person may close it unrun
    capsys.readouterr()
    assert b(run, "left") == 0
    assert "nothing left" in capsys.readouterr().out


def test_left_lets_an_open_pr_handed_off_to_the_next_run_be_carried_over(run, capsys):
    b(run, "add", "pr in review", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "12", "--seat", "agent1")
    capsys.readouterr()
    assert b(run, "left") == 1
    assert "PR 12 (T1) has no merge recorded" in capsys.readouterr().out  # with no handoff, it is left
    b(run, "handoff", "T1", "in review; two findings open; fix and push", "--seat", "agent1")
    capsys.readouterr()
    assert b(run, "left") == 0  # handed off: the next run picks it up, so it is not closed to end this one
    assert b(run, "reassign", "T1", "agent4", "agent1 is out of turns", "--seat", "orchestrator") == 0
    capsys.readouterr()
    assert b(run, "left") == 1  # taken again, the old handoff no longer covers it
    assert "PR 12 (T1) has no merge recorded" in capsys.readouterr().out


def test_left_needs_a_handoff_for_work_reopened_after_its_merge(run, monkeypatch, capsys):
    github(monkeypatch, {10: (True, ["a"], [("src/x.py", 3, 1)])})
    b(run, "add", "merged once", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "10", "--seat", "agent1")
    b(run, "outcome", "T1", "--seat", "orchestrator")
    b(run, "done", "T1", "--seat", "user")
    b(run, "reopen", "T1", "it broke the page", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent4")
    b(run, "block", "T1", "waits on a ruling", "--seat", "agent4")
    capsys.readouterr()
    assert b(run, "left") == 1
    assert "T1 has no handoff" in capsys.readouterr().out


def test_left_refuses_when_a_board_record_cannot_be_read(run, capsys):
    b(run, "add", "anything", "--seat", "user")
    with (run / "tickets.jsonl").open("a") as f:
        f.write("{not json\n")
    capsys.readouterr()
    assert b(run, "left") != 0
    assert "1 board record could not be read" in capsys.readouterr().err


def test_left_needs_a_new_handoff_once_handed_off_work_is_taken_again(run, monkeypatch, capsys):
    monkeypatch.setattr(board, "now", lambda: "2026-01-01T10:00:00+00:00")  # all in one second
    b(run, "add", "slow page", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "handoff", "T1", "blocked on a ruling; the ruling; rerun", "--seat", "agent1")
    b(run, "block", "T1", "waits on a ruling", "--seat", "agent1")
    capsys.readouterr()
    assert b(run, "left") == 0
    b(run, "reopen", "T1", "ruled", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent4")
    b(run, "block", "T1", "a different blocker", "--seat", "agent4")
    capsys.readouterr()
    assert b(run, "left") == 1
    assert "T1 has no handoff" in capsys.readouterr().out


@pytest.mark.parametrize(
    "state, says", [("OPEN", "is still open"), ("MERGED", "merged with no outcome recorded"), (None, "could not be read")]
)
def test_left_holds_a_done_ticket_whose_pr_is_not_closed(run, monkeypatch, capsys, state, says):
    monkeypatch.setattr(board, "pr_state", lambda run, t: state)
    b(run, "add", "gave up", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "12", "--seat", "agent1")
    b(run, "done", "T1", "abandoned", "--seat", "user")
    capsys.readouterr()
    assert b(run, "left") == 1
    assert f"PR 12 (T1) {says}" in capsys.readouterr().out


def test_left_lets_a_split_ticket_nobody_took_end_once_its_pr_merged(run, monkeypatch, capsys):
    # a seat builds a ticket split off the one it holds, never taking it; the orchestrator closes it
    monkeypatch.setattr(board, "pr_state", lambda run, t: "MERGED")
    b(run, "add", "PR 1 of 2, split off", "--seat", "user")
    b(run, "note", "T1", "PR 1 open", "--pr", "12", "--seat", "agent1")
    b(run, "done", "T1", "PR 12 merged", "--seat", "user")
    capsys.readouterr()
    assert b(run, "left") == 0  # nobody put it back, so there is no attempt to grade
    assert b(run, "outcome", "T1", "--seat", "user") == 1  # still the case: no seat to credit


def test_left_end_closes_the_board_to_changes_only_when_nothing_is_left(run, capsys):
    b(run, "add", "in hand", "--seat", "user")
    b(run, "take", "T1", "--seat", "agent1")
    assert b(run, "left", "--end", "--seat", "user") == 1
    assert not board.ended_marker(run).exists()
    b(run, "drop", "T1", "out of time", "--seat", "agent1")
    b(run, "handoff", "T1", "red test; the fix; next seat", "--seat", "agent1")
    capsys.readouterr()
    assert b(run, "left", "--end", "--seat", "user") == 0
    assert b(run, "take", "T1", "--seat", "agent4") == 1
    assert "the team has ended" in capsys.readouterr().err


def test_a_pr_with_no_known_repo_is_unreadable_not_read_from_the_callers_checkout(run, monkeypatch):
    monkeypatch.delenv("GH_REPO")
    monkeypatch.setattr(board, "gh_graphql", lambda *a: pytest.fail("asked GitHub with no repo"))
    assert board.pr_state(run, {"pr": 12, "worktree": None, "repo": ""}) is None


def test_left_refuses_a_run_folder_that_is_missing(tmp_path, capsys):
    assert b(tmp_path / "gone", "left", "--end", "--seat", "user") != 0
    assert "is missing" in capsys.readouterr().err  # agent-team refuses a missing run folder before any command
    assert not (tmp_path / "gone").exists()


def test_left_counts_only_tickets_this_run_picked_up():
    old = {"op": "take", "id": "T1", "run_id": "r1"}
    new = [{"op": "add", "id": "T2", "run_id": "r2"}, {"op": "reopen", "id": "T3", "run_id": "r2"}]
    mine, _ = board.run_attempts([{"op": "add", "id": "T1", "run_id": "r1"}, old, *new], "r2")
    assert mine == {"T2", "T3"}


def test_a_comment_is_refused_once_the_team_has_ended(run, monkeypatch):
    saved = []
    monkeypatch.setattr(board, "pg_store", lambda run: type("S", (), {"append_comment": lambda *a: saved.append(a)})())
    b(run, "add", "anything", "--seat", "user")
    b(run, "left", "--end", "--seat", "user")
    with pytest.raises(board.BoardError, match="the team has ended"):
        board.add_comment(run, "user", "T1", "one more thing")
    assert not saved
    assert b(run, "left", "--resume", "--seat", "user") == 0
    board.add_comment(run, "user", "T1", "one more thing")
    assert len(saved) == 1


def test_left_end_closes_only_its_own_run(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BOARD_LIVE", "0")
    runs = []
    for name in ("first", "second"):
        r = tmp_path / name
        r.mkdir()
        (r / "agents.json").write_text(json.dumps(ROSTER))
        runs.append(r)
    lock = tmp_path / "team" / "board.lock"  # a Postgres team's runs share one lock
    lock.parent.mkdir()
    real = board.store.store_for

    class SharedLock:
        def __init__(self, run):
            self.real = real(run)

        def __getattr__(self, name):
            return getattr(self.real, name)

        def lock_path(self):
            return lock

    monkeypatch.setattr(board.store, "store_for", SharedLock)
    assert b(runs[0], "left", "--end", "--seat", "user") == 0
    assert (runs[0] / "ended").exists()
    assert b(runs[1], "add", "next run's work", "--seat", "user") == 0
    assert not (tmp_path / "team" / "ended").exists()


def test_only_the_orchestrator_or_the_person_ends_the_board_and_only_once(run, capsys):
    b(run, "add", "anything", "--seat", "user")
    assert b(run, "left", "--end", "--seat", "agent1") != 0
    assert not board.ended_marker(run).exists()
    assert b(run, "left", "--end", "--seat", "orchestrator") == 0
    capsys.readouterr()
    assert b(run, "left", "--end", "--seat", "orchestrator") != 0
    assert "already closed" in capsys.readouterr().err
    assert b(run, "left", "--resume", "--seat", "agent1") != 0
    assert board.ended_marker(run).exists()


def test_a_pr_whose_named_worktree_is_gone_is_unreadable(run, monkeypatch, tmp_path):
    monkeypatch.setattr(board, "gh_graphql", lambda *a: pytest.fail("asked GitHub about another repo's PR"))
    assert board.pr_state(run, {"pr": 12, "worktree": str(tmp_path / "removed"), "repo": ""}) is None


def test_a_handoff_counts_only_after_the_last_reopen_and_only_from_this_run():
    events = [
        {"op": "add", "id": "T1", "run_id": "r1"},
        {"op": "take", "id": "T1", "run_id": "r1"},
        {"op": "handoff", "id": "T1", "run_id": "r1"},
        {"op": "reopen", "id": "T1", "run_id": "r2"},
    ]
    mine, handed = board.run_attempts(events, "r2")
    assert mine == {"T1"} and handed == set()
    late = {"op": "handoff", "id": "T1", "run_id": "r1"}  # an earlier run's, written after
    assert board.run_attempts([*events, late], "r2")[1] == set()
    assert board.run_attempts([*events, {**late, "run_id": "r2"}], "r2")[1] == {"T1"}


def test_left_will_not_end_and_reopen_in_one_call(run):
    with pytest.raises(SystemExit):
        b(run, "left", "--end", "--resume", "--seat", "user")
    assert not board.ended_marker(run).exists()


def test_left_counts_a_ticket_this_run_resumed_and_needs_its_handoff():
    events = [
        {"op": "add", "id": "T1", "run_id": "r1"},
        {"op": "take", "id": "T1", "run_id": "r1"},
        {"op": "handoff", "id": "T1", "run_id": "r1"},
        {"op": "resume", "id": "T1", "run_id": "r2"},  # the seat takes its own ticket again in a new run
    ]
    assert board.run_attempts(events, "r2") == ({"T1"}, set())
    assert board.run_attempts([*events, {"op": "handoff", "id": "T1", "run_id": "r2"}], "r2")[1] == {"T1"}


@pytest.mark.parametrize("worktree", [None, "removed"])
def test_a_pr_is_read_on_the_repo_its_ticket_names(run, monkeypatch, tmp_path, worktree):
    monkeypatch.delenv("GH_REPO")
    asked = []

    def gh(variables, cwd, repo, query):
        asked.append(repo)
        return {"data": {"repository": {"pullRequest": {"state": "OPEN"}}}}

    monkeypatch.setattr(board, "gh_graphql", gh)
    t = {"pr": 42, "worktree": worktree and str(tmp_path / worktree), "repo": "upstream/app"}
    assert board.pr_state(run, t) == "OPEN"
    assert asked == ["upstream/app"]


def test_a_spec_is_attached_later_by_a_chief_only(run, tmp_path, capsys):
    spec = tmp_path / "T1.md"
    spec.write_text("the plan")
    b(run, "add", "a", "--seat", "user")
    assert b(run, "note", "T1", "spec", "--spec", str(spec), "--seat", "agent1") == 1
    assert tickets(run)["T1"]["spec"] is None
    assert b(run, "note", "T1", "spec", "--spec", str(spec), "--seat", "orchestrator") == 0
    assert tickets(run)["T1"]["spec"] == str(spec.resolve())


def test_adding_a_ticket_twice_names_the_spec_note(run, capsys):
    b(run, "add", "a", "--id", "STA-1", "--seat", "user")
    capsys.readouterr()
    assert b(run, "add", "a", "--id", "STA-1", "--seat", "user") == 2
    assert "--spec PATH" in capsys.readouterr().err


def test_a_hold_notice_comes_from_the_minder(run, monkeypatch):
    started: list[list[str]] = []
    monkeypatch.setenv("TEAM_SEAT", "agent1")
    monkeypatch.setattr(board.subprocess, "Popen", lambda argv, **kw: started.append(argv))
    TELL(run, "agent1", "agent1 is held: x")
    assert started and started[0][-2:] == ["--from", "minder"]


def mistake(seat: str, kind: str) -> dict:
    m = {"kind": kind, "what": f"a {kind}.", "quote": "q", "fix": "f"}
    return board.event("checker", "mistake", board.NO_TICKET, for_seat=seat, text=f"{kind}: a {kind}.", **m)


def test_the_handoff_lists_each_seats_checker_mistakes_but_not_the_struck(run):
    called = [mistake("agent1", "wrong-fact"), mistake("agent1", "left-undone"), mistake("agent1", "struck-kind")]
    board.change(run, lambda _: called)
    assert b(run, "wrong", "3", "not a mistake", "--seat", "orchestrator") == 0
    wrong = board.pick_up_here(run).split("## What went wrong", 1)[1].split("##", 1)[0]
    assert "agent1: 2 checker mistakes" in wrong
    assert "wrong-fact x1" in wrong and "left-undone x1" in wrong and "struck-kind" not in wrong
    assert "unanswered: 1, 2" in wrong
