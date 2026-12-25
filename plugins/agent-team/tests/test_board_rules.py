"""board.py's team rules: a step class's rung against the seat's, the defect-class stop and the
redesign ruling, reassignment, judged deductions on the report cards, the size limit, and the
ready check read from GitHub."""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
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
        "orchestrator": {"tab_title": "orchestrator", "role": "orchestrator", "surface": "surface:1", "model": "opus", "command": "claude"},
        "agent1": {"tab_title": "agent1", "surface": "surface:2", "model": "opus", "command": "claude"},
        "agent2": {"tab_title": "agent2", "surface": "surface:3", "model": "sonnet", "command": "claude"},
        "agent3": {"tab_title": "agent3", "surface": "surface:4", "model": "haiku", "command": "claude"},
    },
}  # fmt: skip
LINEUP = {
    "agents": {
        "orchestrator": {"model_window": "orchestrator"},
        "agent1": {"model_window": "opus"},
        "agent2": {"model_window": "sonnet"},
        "agent3": {"model_window": "haiku"},
    },
    "rungs": {"XHIGH": ["opus"], "HIGH": [], "MEDIUM": ["sonnet"], "LOW": ["haiku"]},
}
TEAM = """max_pr_lines = 100
[steps.research]
rung = "LOW"
[steps.build]
rung = "MEDIUM"
[steps.database]
rung = "XHIGH"
[steps.ruling]
tabs = ["orchestrator"]
"""


@pytest.fixture
def run(tmp_path, monkeypatch):
    for name in ("TEAM_SEAT", "TEAM_RUN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GH_REPO", "owner/repo")
    monkeypatch.setenv("BOARD_LIVE", "0")
    r = tmp_path / "run"
    r.mkdir()
    (r / "agents.json").write_text(json.dumps(ROSTER))
    (r / "lineup.json").write_text(json.dumps(LINEUP))
    (r / "team.toml").write_text(TEAM)
    return r


def b(run: Path, *argv: str) -> int:
    return board.main(["--run", str(run), *argv])


def tickets(run: Path) -> dict:
    return board.fold(board.read_events(run)[0])


def card(run: Path, seat: str) -> dict:
    events = board.read_events(run)[0]
    return board.cards(events, board.fold(events))["seats"][seat]


def test_a_seat_never_takes_a_class_above_its_rung_and_a_higher_one_may_help(
    run, capsys
):
    assert (
        b(run, "add", "guard the DML", "--class", "database", "--seat", "orchestrator")
        == 0
    )
    assert b(run, "add", "page copy", "--class", "build", "--seat", "orchestrator") == 0
    assert b(run, "take", "T1", "--seat", "agent2") == 1
    assert (
        "T1 is database work, rung XHIGH; agent2 is on MEDIUM" in capsys.readouterr().err
    )
    assert b(run, "take", "--seat", "agent2") == 0  # the first ready one it may take
    assert tickets(run)["T2"]["seat"] == "agent2"
    assert b(run, "take", "--seat", "agent3") == 1  # nothing at or below LOW is ready
    assert b(run, "take", "T1", "--seat", "agent1") == 0  # XHIGH takes XHIGH
    assert b(run, "add", "more copy", "--class", "build", "--seat", "orchestrator") == 0
    assert b(run, "put", "T1", "--done", "--seat", "agent1") == 0
    assert (
        b(run, "take", "T3", "--seat", "agent1") == 0
    )  # a higher rung may take a lower class


@pytest.mark.parametrize(
    ("reasoning", "rung"), [("xhigh", "XHIGH"), ("max", "XHIGH"), ("high", "HIGH"), (None, "HIGH")]
)
def test_a_model_on_both_top_rungs_sits_where_its_launch_effort_puts_it(run, capsys, reasoning, rung):
    lineup = json.loads(json.dumps(LINEUP))
    lineup["rungs"]["HIGH"] = ["opus"]
    if reasoning:
        lineup["agents"]["agent1"]["reasoning"] = reasoning
    (run / "lineup.json").write_text(json.dumps(lineup))
    assert board.seat_rung(run, "agent1") == rung
    assert b(run, "add", "guard the DML", "--class", "database", "--seat", "orchestrator") == 0
    if rung == "XHIGH":
        assert b(run, "take", "T1", "--seat", "agent1") == 0
    else:
        assert b(run, "take", "T1", "--seat", "agent1") == 1
        assert "rung XHIGH; agent1 is on HIGH" in capsys.readouterr().err


def test_a_model_only_on_xhigh_stays_there_whatever_its_effort(run):
    lineup = json.loads(json.dumps(LINEUP))
    lineup["agents"]["agent1"]["reasoning"] = "high"
    (run / "lineup.json").write_text(json.dumps(lineup))
    assert board.seat_rung(run, "agent1") == "XHIGH"


def test_a_class_must_be_one_of_the_runs_steps_and_only_a_chief_changes_it(run, capsys):
    assert b(run, "add", "x", "--class", "astrology", "--seat", "orchestrator") == 2
    assert "not a step class in team.toml" in capsys.readouterr().err
    assert b(run, "add", "x", "--class", "database", "--seat", "orchestrator") == 0
    assert (
        b(run, "note", "T1", "it is only copy", "--class", "build", "--seat", "agent2")
        == 1
    )
    assert tickets(run)["T1"]["class"] == "database"
    assert (
        b(
            run,
            "note",
            "T1",
            "it is only copy",
            "--class",
            "build",
            "--seat",
            "orchestrator",
        )
        == 0
    )
    assert tickets(run)["T1"]["class"] == "build"


def test_the_second_finding_of_one_class_stops_the_ticket_until_a_redesign_ruling(
    run, capsys
):
    b(run, "add", "guard", "--class", "build", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent2")
    assert b(run, "finding", "T1", "SQL text matched by regex", "--seat", "agent2") == 0
    new = ("--new", "a slow query, not a wrong match")
    assert b(run, "finding", "T1", "missing index", *new, "--seat", "agent2") == 0
    assert tickets(run)["T1"]["stop"] is None  # two classes, one finding each
    assert b(run, "finding", "T1", "SQL text matched by regex", "--seat", "agent2") == 0
    assert (
        "stop: T1 has 2 findings of 'SQL text matched by regex'"
        in capsys.readouterr().out
    )
    assert b(run, "finding", "T1", "missing index", "--seat", "agent2") == 1  # stopped
    b(run, "drop", "T1", "stopped", "--seat", "agent2")
    capsys.readouterr()
    assert b(run, "take", "T1", "--seat", "agent2") == 1
    assert "no more patches until the orchestrator records" in capsys.readouterr().err
    assert (
        b(run, "ruling", "T1", "redesign", "track quoted values", "--seat", "agent2")
        == 1
    )
    assert (
        b(
            run,
            "ruling",
            "T1",
            "redesign",
            "track quoted values",
            "--seat",
            "orchestrator",
        )
        == 0
    )
    t = tickets(run)["T1"]
    assert (t["stop"], t["findings"]) == (None, [])
    assert t["class"] == "build"
    assert b(run, "take", "T1", "--seat", "agent2") == 0


def test_reassigning_a_dropped_ticket_keeps_the_dropped_attempts_f(run):
    b(run, "add", "guard", "--class", "build", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent2")
    assert b(run, "drop", "T1", "out of time", "--seat", "agent2") == 0
    assert b(run, "reassign", "T1", "agent1", "dropped", "--seat", "orchestrator") == 0
    reasons = [(i["grade"], i["reason"]) for i in card(run, "agent2")["items"]]
    assert reasons == [("F", "dropped, reassigned to agent1")]


def test_a_reassigned_ticket_moves_to_the_new_seat_and_fails_the_old_attempt(
    run, capsys
):
    b(run, "add", "guard", "--class", "build", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent2")
    assert b(run, "reassign", "T1", "agent1", "twelve rounds", "--seat", "agent2") == 1
    assert b(run, "reassign", "T1", "agent3", "cheaper", "--seat", "orchestrator") == 1
    assert "agent3 is on LOW" in capsys.readouterr().err
    assert (
        b(run, "reassign", "T1", "agent1", "twelve rounds", "--seat", "orchestrator")
        == 0
    )
    t = tickets(run)["T1"]
    assert (t["state"], t["seat"], t["owner"], t["model"]) == (
        "taken",
        "agent1",
        "agent1",
        "opus",
    )
    old = card(run, "agent2")
    assert old["items"] == [
        {"id": "T1", "grade": "F", "reason": "reassigned to agent1"}
    ]
    assert card(run, "agent1")["taken"] == 1


def test_deductions_come_off_the_measured_grade_and_an_automatic_f_is_zero(
    run, monkeypatch, capsys
):
    monkeypatch.setattr(
        board,
        "pr_facts",
        lambda pr, cwd, repo: {"merged": True, "rounds": 1, "lines": 40},
    )
    b(run, "add", "guard", "--class", "build", "--pr", "7", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent2")
    b(run, "put", "T1", "--pr", "7", "--seat", "agent2")
    assert b(run, "outcome", "T1", "--seat", "orchestrator") == 0
    assert card(run, "agent2")["grade"] == "A"
    assert (
        b(run, "grade", "T1", "event-1", "--deduct", "false-ready", "--seat", "agent2")
        == 1
    )
    assert (
        b(run, "grade", "T1", "event-1", "--deduct", "vibes", "--seat", "orchestrator")
        == 2
    )
    assert (
        b(
            run,
            "grade",
            "T1",
            "event-1",
            "--deduct",
            "false-ready",
            "--seat",
            "orchestrator",
        )
        == 0
    )
    assert (
        b(
            run,
            "grade",
            "T1",
            "event-2",
            "--deduct",
            "nit-commit",
            "--seat",
            "orchestrator",
        )
        == 0
    )
    c = card(run, "agent2")
    assert (c["grade_points"], c["items"][0]["reason"]) == (
        2.5,
        "1 round, -1 false-ready, -0.5 nit-commit",
    )
    assert (
        b(
            run,
            "grade",
            "T1",
            "event-3",
            "--deduct",
            "defect-class-patch",
            "--seat",
            "orchestrator",
        )
        == 0
    )
    assert card(run, "agent2")["grade"] == "F"
    # the orchestrator's own card: a judged item from 4
    assert (
        b(
            run,
            "grade",
            "T1",
            "event-4",
            "--deduct",
            "wrong-rung",
            "--for",
            "orchestrator",
            "--seat",
            "orchestrator",
        )
        == 0
    )
    o = card(run, "orchestrator")
    assert o["items"] == [{"id": "T1", "grade": "B", "reason": "judged, -1 wrong-rung"}]


def test_size_checks_a_planned_count_and_a_worktree_against_max_pr_lines(
    run, tmp_path, capsys
):
    repo = tmp_path / "repo"
    repo.mkdir()
    git = lambda *a: subprocess.run(
        ["git", "-C", str(repo), *a], check=True, capture_output=True
    )
    git("init", "-q", "-b", "main")
    git(
        "-c",
        "user.email=a@b",
        "-c",
        "user.name=a",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "base",
    )
    (repo / "app.py").write_text("x = 1\n" * 60)
    (repo / "tests").mkdir()
    (repo / "tests" / "test_app.py").write_text("y = 1\n" * 500)
    git("add", "-A")
    b(run, "add", "page", "--worktree", str(repo), "--seat", "orchestrator")
    assert b(run, "size", "T1", "--base", "main") == 0
    assert (
        "T1: 60 changed lines outside tests and lockfiles; max_pr_lines 100"
        in capsys.readouterr().out
    )
    (repo / "app.py").write_text("x = 1\n" * 160)
    assert b(run, "size", "T1", "--base", "main") == 1
    assert "over max_pr_lines 100: split the spec" in capsys.readouterr().err
    assert b(run, "size", "T1", "--lines", "90") == 0


def on_master(tmp_path: Path) -> Path:
    """A clone whose default branch is master, one 10-line file past it, and past origin/dev another 5."""
    repo = tmp_path / "clone"
    repo.mkdir()

    def git(*a: str) -> None:
        who = ("-c", "user.email=a@b", "-c", "user.name=a")
        subprocess.run(["git", "-C", str(repo), *who, *a], check=True, capture_output=True)

    git("init", "-q", "-b", "work")
    git("commit", "-q", "--allow-empty", "-m", "base")
    git("update-ref", "refs/remotes/origin/dev", "HEAD")
    (repo / "dev.py").write_text("x = 1\n" * 5)
    git("add", "-A")
    git("commit", "-q", "-m", "on master")
    git("update-ref", "refs/remotes/origin/master", "HEAD")
    git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/master")
    (repo / "app.py").write_text("x = 1\n" * 10)
    git("add", "-A")
    return repo


def test_size_measures_against_the_tickets_base_else_the_repos_default_branch(run, tmp_path, capsys):
    repo = str(on_master(tmp_path))
    for title, base in (("one", ()), ("two", ("--base", "dev")), ("three", ("--base", "gone"))):
        assert b(run, "add", title, "--worktree", repo, *base, "--seat", "orchestrator") == 0

    def lines(*argv: str) -> int:
        capsys.readouterr()
        assert b(run, *argv) == 0
        return int(capsys.readouterr().out.split()[1])

    assert (lines("size", "T1"), lines("size", "T2"), lines("size", "T3")) == (10, 15, 10)
    dev, master = ("--base", "origin/dev"), ("--base", "origin/master")
    for before, after in ((("--seat", "agent1"), ()), ((), ("--seat", "agent1"))):
        assert lines(*before, "size", "T1", *after) == 10 and lines(*before, "size", *after, "T2") == 15
        assert lines(*before, "size", *dev, "T1", *after) == lines(*before, "size", "T1", *after, *dev) == 15
        assert lines(*before, "size", "T2", *master, *after) == 10


def test_recover_counts_commits_past_the_repos_default_branch(run, tmp_path, capsys):
    repo, wt = on_master(tmp_path), tmp_path / "wt"
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", str(wt), "origin/master"], check=True)
    (wt / "half.py").write_text("x = 1\n")
    assert b(run, "recover", "--repo", str(repo), "--projects", str(tmp_path / "none")) == 0
    assert "1 changed files · 0 commits past origin/master" in capsys.readouterr().out


SPEC = "---\npr: {pr}\ntier: 0\n{extra}needs: []\nunblocks: []\nbranch: eq/{pr}\nstatus: spec\n---\n# PR {pr}: spec\n"


def test_import_epic_records_each_specs_class_and_warns_on_size(run, capsys):
    epic_dir = run.parent / "epic"
    epic_dir.mkdir()
    for pr, extra in (
        ("01", "class: database\nsize: 80\n"),
        ("02", "class: build\nsize: 400\n"),
        ("03", ""),
    ):
        (epic_dir / f"{pr}-x.md").write_text(SPEC.format(pr=pr, extra=extra))
    assert b(run, "import-epic", str(epic_dir), "--seat", "orchestrator") == 0
    out = capsys.readouterr().out
    assert "02-x.md estimates 400 lines, over max_pr_lines 100: split it" in out
    assert "03-x.md names no class" in out and "01-x.md" not in out
    t = tickets(run)
    assert (t["01"]["class"], t["02"]["class"], t["03"]["class"]) == (
        "database",
        "build",
        None,
    )
    assert b(run, "take", "01", "--seat", "agent2") == 1  # database work stays on XHIGH
    (epic_dir / "04-x.md").write_text(SPEC.format(pr="04", extra="class: astrology\n"))
    assert b(run, "import-epic", str(epic_dir), "--seat", "orchestrator") == 2
    assert "04-x.md: 'astrology' is not a step class" in capsys.readouterr().err


BOT = {"login": "review-bot", "__typename": "Bot"}


def summary(**reviews: tuple[str, str]) -> dict:
    """A bot's summary comment carrying its review state, {review: (commit, status)}."""
    state = {k: {"commit_sha": sha, "status": st} for k, (sha, st) in reviews.items()}
    return {"author": BOT, "body": f"<!-- {board.REVIEW_STATE} {json.dumps(state)} -->\nSummary"}


def paged(items: list, at: str | None) -> dict:
    """Two of `items` from cursor `at`, the way GitHub pages a connection."""
    start = int(at or 0)
    return {"nodes": items[start : start + 2], "pageInfo": {"hasNextPage": start + 2 < len(items), "endCursor": str(start + 2)}}  # fmt: skip


def suite(
    workflow: int | None,
    conclusion: str | None = "SUCCESS",
    app: str = "review-bot",
    prs: tuple[int, ...] = (7,),
    runs: tuple[dict, ...] = (),
    more_runs: bool = False,
) -> dict:
    """A check suite as READY_QUERY reads it: one workflow run of an app, or the app's own single
    suite when `workflow` is None, matched to the PRs `prs`, with its check runs `runs` (and
    `more_runs` when a page cut them off). A run still going has no conclusion."""
    run = {"workflow": {"databaseId": workflow}} if workflow else None
    matched = {"nodes": [{"number": n} for n in prs]}
    got = {"conclusion": conclusion, "app": {"slug": app}, "matchingPullRequests": matched, "workflowRun": run}  # fmt: skip
    if runs or more_runs:
        got["checkRuns"] = {"nodes": list(runs), "pageInfo": {"hasNextPage": more_runs}}
    return got


def check_run(
    status: str = "COMPLETED",
    conclusion: str | None = "SUCCESS",
    title: str | None = None,
    name: str = "review",
) -> dict:
    """A check run as READY_QUERY reads it: its own state, and the title its app gives it."""
    return {"name": name, "status": status, "conclusion": conclusion, "title": title}


def ready_github(
    monkeypatch,
    threads: list[bool],
    checks: str,
    main: str,
    reviews: list | None = None,
    comments: list | None = None,
    suites: list | None = None,
    past: dict | None = None,
    tip: str = "abc123",
    then_head: str | None = None,
    mergeable: str = "MERGEABLE",
    merges_into: str = "main",
    contexts: list | None = None,
    decision: str | None = None,
    main_suites: list | None = None,
) -> list:
    """Serve READY_QUERY the way GitHub does, two of each list (threads, reviews, comments, check
    suites) a page, each paged by its own cursor, and the suites of an older commit from `past`
    ({oid: suites}; a commit not in it reads as null). By default one bot has reviewed the head.
    With `then_head`, a push lands after the first read and every later one sees that head. The
    PR merges into `merges_into`, and GitHub says `mergeable` about it and `decision` of its reviews."""
    calls = []
    if reviews is None:
        reviews = [{"author": BOT, "commit": {"oid": "abc123"}}]

    def older(variables: dict, cwd, repo) -> dict:
        calls.append(variables)
        if variables["oid"] not in (past or {}):
            return {"data": {"repository": {"object": None}}}
        got = paged(past[variables["oid"]], variables.get("suites"))
        return {"data": {"repository": {"object": {"checkSuites": got}}}}

    monkeypatch.setattr(board, "suites_page", older)

    def fake(variables: dict, cwd, repo) -> dict:
        calls.append(variables)

        def page(items: list, cursor: str) -> dict:
            return paged(items, variables.get(cursor))

        head = then_head if then_head and len(calls) > 1 else "abc123"
        commit = {"oid": head if then_head else tip, "statusCheckRollup": {"state": checks, "contexts": page(contexts or [], "contexts")}, "checkSuites": page(suites or [], "suites")}  # fmt: skip
        pr = {
            "number": 7,
            "state": "OPEN",
            "headRefOid": head,
            "baseRefName": merges_into,
            "mergeable": mergeable,
            "reviewDecision": decision,
            "commits": {"nodes": [{"commit": commit}]},
            "reviews": page(reviews, "reviews"),
            "comments": page(comments or [], "comments"),
            "reviewThreads": page([{"isResolved": r} for r in threads], "threads"),
        }
        base = {
            "name": "main",
            "target": {"oid": "def", "statusCheckRollup": {"state": main}, "checkSuites": {"nodes": main_suites or []}},
        }
        return {"data": {"repository": {"nameWithOwner": "O/R", "defaultBranchRef": base, "pullRequest": pr}}}  # fmt: skip

    monkeypatch.setattr(board, "ready_page", fake)
    return calls


def workflow_check(workflow: str, conclusion: str | None, status: str = "COMPLETED") -> dict:
    """A GitHub Actions check run in the rollup."""
    return {"__typename": "CheckRun", "name": "review", "status": status, "conclusion": conclusion,
            "checkSuite": {"workflowRun": {"workflow": {"name": workflow}}}}


def test_ready_names_a_configured_check_failure_without_blocking(run, monkeypatch, capsys):
    (run / "team.toml").write_text('nonblocking_checks = ["o/r:Code review"]\n' + TEAM)
    ready_github(monkeypatch, [], "FAILURE", "SUCCESS", contexts=[workflow_check("Code review", "FAILURE")])
    assert b(run, "ready", "7") == 0
    assert "named, not blocking: Code review" in capsys.readouterr().out


def test_ready_matches_configured_repo_case_insensitively_but_not_check_name(run, monkeypatch, capsys):
    (run / "team.toml").write_text('nonblocking_checks = ["O/R:Code review"]\n' + TEAM)
    ready_github(monkeypatch, [], "FAILURE", "SUCCESS", contexts=[workflow_check("Code review", "FAILURE")])
    assert b(run, "ready", "7") == 0
    capsys.readouterr()
    ready_github(monkeypatch, [], "FAILURE", "SUCCESS", contexts=[workflow_check("code review", "FAILURE")])
    assert b(run, "ready", "7") == 1
    assert "checks failure" in capsys.readouterr().err


def test_ready_blocks_running_codex_connector_review_and_names_failed_review(run, monkeypatch, capsys):
    connector = {**summary(code_review=("abc123", "running"), security_review=("abc123", "failed")),
                 "author": {"login": "chatgpt-codex-connector", "__typename": "Bot"}}
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", comments=[connector])
    assert b(run, "ready", "7") == 1
    out, err = capsys.readouterr()
    assert "code_review" in err and "security_review" not in err
    assert "named, not blocking:" in out and "security_review: failed" in out


def test_ready_names_failed_codex_connector_reviews_without_blocking(run, monkeypatch, capsys):
    connector = {**summary(code_review=("abc123", "failed"), security_review=("abc123", "error")),
                 "author": {"login": "chatgpt-codex-connector", "__typename": "Bot"}}
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", comments=[connector])
    assert b(run, "ready", "7") == 0
    out = capsys.readouterr().out
    assert "code_review: failed" in out and "security_review: error" in out


def test_ready_keeps_other_connector_review_types_blocking(run, monkeypatch, capsys):
    connector = {**summary(code_review=("old", "completed"), other_review=("abc123", "running")),
                 "author": {"login": "chatgpt-codex-connector", "__typename": "Bot"}}
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", comments=[connector])
    assert b(run, "ready", "7") == 1
    out, err = capsys.readouterr()
    assert "code_review" in err and "other_review" in err


@pytest.mark.parametrize("status,conclusion,rollup", [("COMPLETED", "FAILURE", "FAILURE")])
def test_ready_still_blocks_other_checks_with_a_named_check(run, monkeypatch, capsys, status, conclusion, rollup):
    (run / "team.toml").write_text('nonblocking_checks = ["o/r:Code review"]\n' + TEAM)
    contexts = [workflow_check("Code review", conclusion, status),
                {"__typename": "StatusContext", "context": "deploy", "state": rollup}]
    ready_github(monkeypatch, [], rollup, "SUCCESS", contexts=contexts)
    assert b(run, "ready", "7") == 1
    out, err = capsys.readouterr()
    assert "named, not blocking: Code review" in out and f"checks {rollup.lower()}" in err


def test_ready_blocks_a_queued_configured_check_and_other_threads_and_reviews(run, monkeypatch, capsys):
    (run / "team.toml").write_text('nonblocking_checks = ["o/r:Code review"]\n' + TEAM)
    queued = workflow_check("Code review", None, "IN_PROGRESS")
    running = suite(1, None, app="github-actions", runs=(check_run("IN_PROGRESS", None),))
    running["workflowRun"]["workflow"]["name"] = "Code review"
    connector = {**summary(code_review=("abc123", "running")),
                 "author": {"login": "chatgpt-codex-connector", "__typename": "Bot"}}
    other = {**summary(security_review=("abc123", "running")), "author": SECOND}
    ready_github(monkeypatch, [False], "PENDING", "SUCCESS", comments=[connector, other], suites=[running], contexts=[queued])
    assert b(run, "ready", "7") == 1
    out, err = capsys.readouterr()
    assert "named, not blocking:" not in out
    assert "1 review thread open" in err and "second-bot has not finished" in err
    assert "github-actions review is in_progress" in err and "checks pending" in err


def test_ready_pages_contexts_and_does_not_exempt_a_different_repo(run, monkeypatch, capsys):
    (run / "team.toml").write_text('nonblocking_checks = ["other/r:Code review"]\n' + TEAM)
    contexts = [workflow_check("passed", "SUCCESS"), workflow_check("passed2", "SUCCESS"),
                workflow_check("Code review", "FAILURE")]
    calls = ready_github(monkeypatch, [], "FAILURE", "SUCCESS", contexts=contexts)
    assert b(run, "ready", "7") == 1
    assert any(c.get("contexts") == "2" for c in calls)
    assert "checks failure" in capsys.readouterr().err


def test_ready_does_not_attribute_a_bad_rollup_without_a_named_context(run, monkeypatch, capsys):
    (run / "team.toml").write_text('nonblocking_checks = ["o/r:Code review"]\n' + TEAM)
    ready_github(monkeypatch, [], "FAILURE", "SUCCESS")
    assert b(run, "ready", "7") == 1
    assert "checks failure" in capsys.readouterr().err


def test_ready_reads_every_thread_page_and_says_what_is_not_ready(
    run, monkeypatch, capsys
):
    calls = ready_github(
        monkeypatch, [True, True, True, False, True], "PENDING", "SUCCESS"
    )
    assert b(run, "ready", "7") == 1
    out, err = capsys.readouterr()
    assert len(calls) == 3  # the open thread was on the second page
    assert "unresolved review threads: 1" in out and "head abc123" in out
    assert "not ready: 1 review thread open; checks pending" in err
    ready_github(monkeypatch, [True] * 5, "SUCCESS", "SUCCESS")
    assert b(run, "ready", "7") == 0
    assert "PR 7 is ready at abc123" in capsys.readouterr().out


def test_ready_names_the_wake_for_each_run_a_pending_main_waits_on(run, monkeypatch, capsys):
    going, ended, app = (
        {"status": status, "workflowRun": number and {"databaseId": number}}
        for status, number in (("IN_PROGRESS", 101), ("COMPLETED", 102), ("QUEUED", None))
    )
    ready_github(monkeypatch, [True], "SUCCESS", "PENDING", main_suites=[ended, going, going, app])
    assert b(run, "ready", "7") == 1
    out, err = capsys.readouterr()
    assert [line.strip() for line in out.splitlines() if "team wake" in line] == ["wait for it: team wake 101 --repo o/r"]
    assert "main is pending" in err
    ready_github(monkeypatch, [True], "SUCCESS", "SUCCESS", main_suites=[ended, going])
    assert b(run, "ready", "7") == 0
    assert "team wake" not in capsys.readouterr().out
    query = board.READY_QUERY
    assert query.count("{") == query.count("}") and "status workflowRun { databaseId }" in query


@pytest.mark.parametrize("words", [
    "--run RUN --seat agent2 ran T1 LINE", "--seat=agent2 --run=RUN ran T1 LINE", "ran --run RUN --seat agent2 T1 LINE",
    "ran --seat=agent2 --run=RUN T1 LINE", "ran T1 LINE --run RUN --seat agent2", "ran T1 LINE --seat agent2 --run RUN",
    "ran T1 LINE --run=RUN --seat=agent2", "ran T1 LINE --seat=agent2 --run RUN", "--seat agent2 ran T1 LINE --run RUN",
    "--run RUN ran T1 LINE --seat agent2", "ran --run RUN T1 LINE --seat agent2", "ran T1 --seat agent2 LINE --run RUN",
    "ran T1 --run RUN --seat=agent2 LINE", "--seat agent1 --run OTHER ran T1 LINE --run RUN --seat agent2",
])  # fmt: skip
def test_ran_takes_the_boards_flags_in_any_order_round_a_quoted_line(run, monkeypatch, tmp_path, words):
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.setenv("TEAM_RUN", str(other))  # a named run wins over the tab's own
    b(run, "add", "work", "--worktree", str(run), "--seat", "orchestrator")
    put = {"RUN": str(run), "OTHER": str(other), "LINE": "test -d . && true", "--run=RUN": f"--run={run}"}
    assert board.main([put.get(w, w) for w in words.split()]) == 0
    ran = tickets(run)["T1"]["ran"]
    assert (ran["text"], ran["by"]) == ("ran `test -d . && true`: exit 0", "agent2")
    assert board.read_events(other)[0] == []


def test_ran_leaves_an_unquoted_command_its_own_options(run, tmp_path):
    b(run, "add", "work", "--worktree", str(run), "--seat", "orchestrator")
    for said in (["true", "--seat", "x"], ["true", "--run"], ["true", "--run", "src/a b", "--seat=y"], ["true", "a b", "--run", "z"]):
        assert b(run, "--seat", "agent2", "ran", "T1", *said) == 0
        ran = tickets(run)["T1"]["ran"]
        assert (ran["text"], ran["by"]) == (f"ran `{shlex.join(said)}`: exit 0", "agent2")
    assert b(run, "--seat", "agent2", "ran", "T1", "true && true", "--run", str(tmp_path / "none")) == 2  # no such run


LINK = {"author": {"login": "tracker", "__typename": "Bot"}, "body": "Linked to ENG-1"}
HUMAN = {"login": "someone", "__typename": "User"}


@pytest.mark.parametrize(
    ("reviews", "comments", "why"),
    [
        ([], [LINK], "no review bot has reported on it"),
        ([{"author": HUMAN, "commit": {"oid": "abc123"}}], [], "no review bot has reported"),
        ([{"author": BOT, "commit": {"oid": "old"}}], [], "review-bot has not reviewed the head"),
        (
            [{"author": BOT, "commit": {"oid": "abc123"}}],
            [summary(code=("abc123", "completed"), security=("abc123", "running"))],
            "review-bot has not finished its security at the head",
        ),
        ([], [summary(code=("old", "completed"))], "review-bot has not finished its code"),
    ],
)
def test_ready_needs_every_review_bot_finished_at_the_head(
    run, monkeypatch, capsys, reviews, comments, why
):
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", reviews, comments)
    assert b(run, "ready", "7") == 1
    assert why in capsys.readouterr().err


def test_ready_takes_a_bots_completed_summary_at_the_head_with_no_review(
    run, monkeypatch, capsys
):
    done = summary(code=("abc123", "completed"), security=("abc123", "completed"))
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", [], [done, LINK])
    assert b(run, "ready", "7") == 0
    assert "every review bot finished" in capsys.readouterr().out


EARLIER = [{"author": BOT, "commit": {"oid": "old"}}]  # the bot's only review is on an older commit
NOT_REVIEWED = "review-bot has not reviewed the head"


@pytest.mark.parametrize(
    ("head", "then"),
    [
        ([suite(1), suite(2)], [suite(1), suite(2)]),
        ([suite(1), suite(2), suite(3, "SKIPPED"), suite(4, "SKIPPED")], [suite(1), suite(2)]),
        ([suite(1), suite(2)], [suite(1), suite(2), suite(3, "SKIPPED")]),  # skipped there: not owed
        ([suite(1), suite(2), suite(3)], [suite(1), suite(2)]),  # a new workflow that passes is fine
        ([suite(None)], [suite(None)]),  # an app with no workflows has one suite of its own
        ([suite(1), suite(7, "FAILURE", app="other-bot")], [suite(1)]),  # another app's run is not its
        ([suite(1, prs=(7, 8)), suite(2)], [suite(1), suite(2)]),  # a suite its PR shares with another
        ([suite(1), suite(2)], [suite(1), suite(2, "FAILURE")]),  # its review failed there, passes here
        ([suite(1)], [suite(1, "FAILURE")]),  # the one workflow failed there and passes here
    ],
)
def test_ready_takes_a_bots_clean_pass_at_the_head(run, monkeypatch, capsys, head, then):
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", EARLIER, suites=head, past={"old": then})
    assert b(run, "ready", "7") == 0
    assert "every review bot finished" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("head", "past", "why"),
    [
        ([suite(1), suite(2, None)], {"old": [suite(1), suite(2)]}, "unfinished or failed"),  # still going
        ([suite(1), suite(2, "FAILURE")], {"old": [suite(1), suite(2)]}, "unfinished or failed"),
        ([suite(1), suite(2, "NEUTRAL")], {"old": [suite(1), suite(2)]}, "unfinished or failed"),
        # the failed run sits on the second page of the head's suites
        ([suite(1), suite(2), suite(3, "FAILURE")], {"old": [suite(1), suite(2)]}, "unfinished or failed"),
        # two workflows passed on the commit it reviewed, one of them is missing at the head
        ([suite(1)], {"old": [suite(1), suite(2)]}, "did not pass at the head"),
        ([suite(1), suite(2, "SKIPPED")], {"old": [suite(1), suite(2)]}, "did not pass at the head"),
        # its review workflow failed on the commit it reviewed (findings): missing or skipped now
        ([suite(1)], {"old": [suite(1), suite(2, "FAILURE")]}, "did not pass at the head"),
        ([suite(1), suite(2, "SKIPPED")], {"old": [suite(1), suite(2, "FAILURE")]}, "did not pass at the head"),  # fmt: skip
        ([suite(1)], {"old": [suite(2, "FAILURE")]}, "did not pass at the head"),
        # the workflow missing at the head sits on the second page of the older commit's suites
        ([suite(1)], {"old": [suite(1), suite(9, "SKIPPED"), suite(2)]}, "did not pass at the head"),
        ([suite(1, app="other-bot")], {"old": [suite(1)]}, "no run of it at the head"),
        # a run for another PR that shares the head commit is no evidence about this PR
        ([suite(1, prs=(8,))], {"old": [suite(1)]}, "no run of it at the head"),
        ([suite(1), suite(2, prs=(8,))], {"old": [suite(1), suite(2)]}, "did not pass at the head"),
        ([suite(1)], {"old": [suite(1, prs=(8,))]}, "no run of it on old"),
        ([], {"old": [suite(1)]}, "no run of it at the head"),
        ([suite(1)], {}, "no run of it on old"),  # the older commit cannot be read
        ([suite(1)], {"old": [suite(1, "SKIPPED")]}, "no run of it on old"),  # nothing ran there
    ],
)
def test_ready_refuses_a_bot_whose_runs_do_not_make_a_clean_pass(
    run, monkeypatch, capsys, head, past, why
):
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", EARLIER, suites=head, past=past)
    assert b(run, "ready", "7") == 1
    assert f"{NOT_REVIEWED}: " in (err := capsys.readouterr().err) and why in err


def test_ready_takes_no_suites_of_another_commit_for_the_head(run, monkeypatch, capsys):
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", EARLIER, suites=[suite(1)], past={"old": [suite(1)]}, tip="other")  # fmt: skip
    assert b(run, "ready", "7") == 1
    assert "no run of it at the head" in capsys.readouterr().err


def test_ready_refuses_when_the_head_moves_between_pages(run, monkeypatch, capsys):
    three = [suite(1), suite(2), suite(3)]  # two pages of suites
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", EARLIER, suites=three, past={"old": three}, then_head="def456")  # fmt: skip
    assert b(run, "ready", "7") == 2
    assert "the head moved while reading; run it again" in capsys.readouterr().err


def test_ready_reads_no_older_commit_for_a_bot_that_reviewed_the_head(run, monkeypatch, capsys):
    calls = ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", suites=[suite(1)], past={"old": [suite(1)]})  # fmt: skip
    assert b(run, "ready", "7") == 0
    assert not [c for c in calls if "oid" in c]


def test_ready_refuses_a_pr_whose_ticket_is_stopped(run, monkeypatch, capsys):
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS")
    b(run, "add", "guard", "--pr", "7", "--seat", "orchestrator")
    b(run, "finding", "T1", "quoting", "--seat", "agent2")
    b(run, "finding", "T1", "quoting", "--seat", "agent2")
    capsys.readouterr()
    assert b(run, "ready", "7") == 1
    assert "T1 has 2 findings of 'quoting'" in capsys.readouterr().err


def test_ready_reads_every_page_of_reviews_and_comments(run, monkeypatch, capsys):
    other = {**summary(code=("abc123", "running")), "author": {"login": "summary-bot", "__typename": "Bot"}}  # fmt: skip
    old = {"author": BOT, "commit": {"oid": "old"}}
    head = {"author": BOT, "commit": {"oid": "abc123"}}
    # review-bot's head review and summary-bot's running summary both sit on a later page
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", [old, old, head], [LINK, LINK, LINK, other])
    assert b(run, "ready", "7") == 1
    err = capsys.readouterr().err
    assert "summary-bot has not finished its code at the head" in err
    assert "review-bot" not in err


def test_ready_refuses_a_pr_held_by_an_unfinished_regression_audit(run, monkeypatch, capsys):
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS")
    monkeypatch.setattr(board, "pr_facts", lambda pr, cwd, repo: {"merged": True, "rounds": 1, "lines": 40})  # fmt: skip
    b(run, "add", "base", "--class", "build", "--seat", "orchestrator")
    b(run, "add", "on top", "--class", "build", "--needs", "T1", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent2")
    b(run, "put", "T1", "--pr", "6", "--seat", "agent2")
    b(run, "outcome", "T1", "--seat", "orchestrator")
    b(run, "done", "T1", "--seat", "orchestrator")
    b(run, "take", "T2", "--seat", "agent2")
    b(run, "put", "T2", "--pr", "7", "--seat", "agent2")
    b(run, "regression", "T1", "sign-in fails since the merge", "--seat", "agent2")
    assert tickets(run)["T2"]["held_by"] == "T3"
    capsys.readouterr()
    assert b(run, "ready", "7") == 1
    assert "T2 is held by regression audit T3" in capsys.readouterr().err
    b(run, "take", "T3", "--seat", "agent1")
    b(run, "put", "T3", "--done", "--seat", "agent1")
    b(run, "norun", "T2", "a comment", "--seat", "orchestrator")
    assert b(run, "ready", "7") == 0


def passed(run: Path, repo: str = "o/r") -> bool:
    return board.was_ready(board.read_events(run)[0], "7", "abc123", repo)


def test_a_ready_counts_for_its_repo_and_a_later_failure_at_that_head_takes_it_back(run, monkeypatch, capsys):
    ready_github(monkeypatch, [True], "SUCCESS", "SUCCESS")
    assert b(run, "ready", "7") == 0 and passed(run)
    assert "gh pr merge 7 --repo o/r --squash --match-head-commit abc123" in capsys.readouterr().out
    assert not passed(run, "other/x")  # PR 7 of another repo
    ready_github(monkeypatch, [True, False], "SUCCESS", "SUCCESS")  # a thread opened, the head did not move
    assert b(run, "ready", "7") == 1 and not passed(run)
    ready_github(monkeypatch, [True, True], "SUCCESS", "SUCCESS")
    assert b(run, "ready", "7") == 0 and passed(run)
    old = board.event("orchestrator", "ready", board.NO_TICKET, pr=8, head="abc123")  # recorded with no repo
    board.change(run, lambda _: [old])
    assert not board.was_ready(board.read_events(run)[0], "8", "abc123", "o/r")


def test_a_check_that_fails_while_the_ticket_is_stopped_still_takes_back_its_pass(run, monkeypatch, capsys):
    b(run, "add", "guard", "--pr", "7", "--seat", "orchestrator")
    b(run, "norun", "T1", "a comment", "--seat", "orchestrator")
    ready_github(monkeypatch, [True], "SUCCESS", "SUCCESS")
    assert b(run, "ready", "7") == 0 and passed(run)
    ready_github(monkeypatch, [True, False], "SUCCESS", "SUCCESS")
    read = board.ready_page

    def stopped_meanwhile(*args):  # T1 is stopped while a check that finds a thread reads GitHub
        if not tickets(run)["T1"]["stop"]:
            b(run, "finding", "T1", "quoting", "--seat", "agent2")
            b(run, "finding", "T1", "quoting", "--seat", "agent2")
        return read(*args)

    monkeypatch.setattr(board, "ready_page", stopped_meanwhile)
    assert b(run, "ready", "7") == 1 and tickets(run)["T1"]["stop"]
    b(run, "ruling", "T1", "redesign", "track quoted values", "--seat", "orchestrator")
    assert not tickets(run)["T1"]["stop"] and not passed(run)  # the stop is lifted, the thread is still open


def test_ready_acts_as_the_seat_it_is_given(run, monkeypatch):
    b(run, "add", "one", "--class", "build", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "put", "T1", "--pr", "7", "--seat", "agent1")
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS")
    assert b(run, "--seat", board.human.seat(), "ready", "7") == 0  # the person is not refused
    assert board.holds_now(run, board.read_events(run)[0]) == {}
    assert board.read_events(run)[0][-1]["by"] == board.human.seat()
    assert b(run, "ready", "7") == 1  # the orchestrator is: no run recorded
    assert "agent1" in board.holds_now(run, board.read_events(run)[0])


def test_a_regression_audit_takes_back_an_earlier_pass_while_it_is_open(run, monkeypatch):
    monkeypatch.setattr(board, "pr_facts", lambda pr, cwd, repo: {"merged": True, "rounds": 1, "lines": 40})  # fmt: skip
    b(run, "add", "base", "--class", "build", "--seat", "orchestrator")
    b(run, "add", "on top", "--class", "build", "--needs", "T1", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent2")
    b(run, "put", "T1", "--pr", "6", "--seat", "agent2")
    b(run, "outcome", "T1", "--seat", "orchestrator")
    b(run, "done", "T1", "--seat", "orchestrator")
    b(run, "take", "T2", "--seat", "agent2")
    b(run, "put", "T2", "--pr", "7", "--seat", "agent2")
    b(run, "norun", "T2", "a comment", "--seat", "orchestrator")
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS")
    assert b(run, "ready", "7") == 0 and passed(run)
    assert b(run, "regression", "T1", "sign-in fails since the merge", "--seat", "agent2") == 0
    assert tickets(run)["T2"]["held_by"] == "T3" and not passed(run)  # the head did not move
    b(run, "take", "T3", "--seat", "agent1")
    b(run, "put", "T3", "--done", "--seat", "agent1")
    assert passed(run)  # the audit is done: the pass at that head stands again
    b(run, "finding", "T2", "quoting", "--seat", "agent2")
    b(run, "finding", "T2", "quoting", "--seat", "agent2")
    assert tickets(run)["T2"]["stop"] and not passed(run)  # the defect-class stop


@pytest.mark.parametrize(
    ("mergeable", "into", "code", "says"),
    [
        ("CONFLICTING", "main", 1, "is not ready: conflicts with main"),
        ("CONFLICTING", "parent-branch", 1, "is not ready: conflicts with parent-branch"),
        ("UNKNOWN", "main", 1, "is not ready: GitHub has not worked out whether it conflicts with main yet"),
        ("MERGEABLE", "main", 0, "merges into main: mergeable"),
    ],
)
def test_ready_says_when_the_pr_conflicts_with_its_base(
    run, monkeypatch, capsys, mergeable, into, code, says
):
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", mergeable=mergeable, merges_into=into)
    assert b(run, "ready", "7") == code
    out, err = capsys.readouterr()
    assert says in (out if code == 0 else err)


@pytest.mark.parametrize(
    ("runs", "says"),
    [
        ((check_run(conclusion="NEUTRAL", title="Rate limited"),), "review-bot: Rate limited"),
        ((check_run(conclusion="SKIPPED", title="No credits"),), "review-bot: No credits"),
        ((check_run(conclusion="SKIPPED", name="deep"), check_run(conclusion="NEUTRAL", title="Rate limited")), "review-bot: Rate limited, deep"),  # fmt: skip
    ],
)
def test_ready_does_not_wait_for_a_bot_whose_runs_all_ended_skipped_or_neutral(
    run, monkeypatch, capsys, runs, says
):
    reviews = EARLIER + [{"author": SECOND, "commit": {"oid": "abc123"}}]  # another bot reviewed the head
    head = [suite(None, "NEUTRAL", runs=runs)]
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", reviews, suites=head, past={"old": [suite(None)]})  # fmt: skip
    assert b(run, "ready", "7") == 0
    assert f"did not review: {says}" in capsys.readouterr().out


SECOND = {"login": "second-bot", "__typename": "Bot"}
SECOND_DONE = {"author": SECOND, "body": summary(code=("abc123", "completed"))["body"]}
RATE_LIMITED = (check_run(conclusion="NEUTRAL", title="Rate limited"),)
NO_CREDITS = (check_run(conclusion="SKIPPED", title="No credits"),)
BESIDE = {  # how a second bot reviewed the head: (its reviews, its comments, its suites at the head, then)
    "a review on the head": ([{"author": SECOND, "commit": {"oid": "abc123"}}], [], [], []),
    "a completed summary": ([], [SECOND_DONE], [], []),
    "a clean pass": ([{"author": SECOND, "commit": {"oid": "old"}}], [], [suite(1, app="second-bot")], [suite(1, app="second-bot")]),  # fmt: skip
}


@pytest.mark.parametrize("how", list(BESIDE))
def test_ready_lets_a_decline_pass_beside_a_bot_that_reviewed_the_head_however_it_did(
    run, monkeypatch, capsys, how
):
    reviews, comments, at_head, then = BESIDE[how]
    head = [suite(None, "NEUTRAL", runs=RATE_LIMITED)] + at_head
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", EARLIER + reviews, comments, suites=head, past={"old": [suite(None)] + then})  # fmt: skip
    assert b(run, "ready", "7") == 0
    assert "did not review: review-bot: Rate limited" in capsys.readouterr().out


def declined_both(monkeypatch) -> None:
    """Two bots, each with every run skipped or neutral at the head and no review on it."""
    reviews = EARLIER + [{"author": SECOND, "commit": {"oid": "old"}}]
    head = [suite(None, "NEUTRAL", runs=RATE_LIMITED), suite(None, "SKIPPED", app="second-bot", runs=NO_CREDITS)]  # fmt: skip
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", reviews, suites=head)


def test_ready_refuses_a_head_no_bot_reviewed_and_names_each_bot_that_declined(run, monkeypatch, capsys):
    declined_both(monkeypatch)
    assert b(run, "ready", "7") == 1
    out, err = capsys.readouterr()
    assert "review-bot did not review: Rate limited" in err
    assert "second-bot did not review: No credits" in err
    assert "  did not review:" not in out


def test_ready_without_clears_the_decline_of_each_bot_it_names(run, monkeypatch, capsys):
    declined_both(monkeypatch)
    assert b(run, "ready", "7", "--without", "review-bot") == 1  # only one of the two is named
    err = capsys.readouterr().err
    assert "second-bot did not review: No credits" in err and "review-bot did not review" not in err
    declined_both(monkeypatch)
    assert b(run, "ready", "7", "--without", "review-bot", "--without", "second-bot") == 0
    out = capsys.readouterr().out
    assert "not waited on: review-bot" in out and "not waited on: second-bot" in out


def test_ready_without_clears_no_review_bot_for_a_bot_that_only_commented(run, monkeypatch, capsys):
    comment = {"author": BOT, "body": "Out of credits"}
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", [], [comment])
    assert b(run, "ready", "7") == 1  # not named: a head nobody reviewed is not ready
    assert "no review bot has reported on it" in capsys.readouterr().err
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", [], [comment])
    assert b(run, "ready", "7", "--without", "review-bot") == 0
    assert "not waited on: review-bot, Out of credits" in capsys.readouterr().out


def test_ready_never_takes_a_cut_off_run_list_as_a_decline(run, monkeypatch, capsys):
    reviews = EARLIER + [{"author": SECOND, "commit": {"oid": "abc123"}}]
    head = [suite(None, "NEUTRAL", runs=RATE_LIMITED, more_runs=True)]  # more runs than one read returns
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", reviews, suites=head, past={"old": [suite(None)]})  # fmt: skip
    assert b(run, "ready", "7") == 1
    err = capsys.readouterr().err
    assert "review-bot has not reviewed the head" in err and "did not review" not in err


def test_ready_still_counts_a_bot_with_a_run_that_passed_as_a_clean_pass(run, monkeypatch, capsys):
    head = [suite(1, "SUCCESS", runs=(check_run(), check_run(conclusion="SKIPPED", name="again")))]
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", EARLIER, suites=head, past={"old": [suite(1)]})  # fmt: skip
    assert b(run, "ready", "7") == 0
    assert "did not review" not in capsys.readouterr().out


def test_ready_still_waits_for_a_bot_with_a_failed_run_beside_a_skipped_one(run, monkeypatch, capsys):
    head = [suite(1, "FAILURE", runs=(check_run(conclusion="SKIPPED", name="again"), check_run(conclusion="FAILURE")))]  # fmt: skip
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", EARLIER, suites=head, past={"old": [suite(1)]})  # fmt: skip
    assert b(run, "ready", "7") == 1
    assert "unfinished or failed" in capsys.readouterr().err


@pytest.mark.parametrize("status", ["QUEUED", "IN_PROGRESS"])
def test_ready_waits_for_any_check_run_still_going_whoever_owns_it(run, monkeypatch, capsys, status):
    going = suite(None, None, app="other-bot", runs=(check_run(status, None, name="scan"),))
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", suites=[suite(1), going])  # the bot reviewed the head
    assert b(run, "ready", "7") == 1
    assert f"other-bot scan is {status.lower()}" in capsys.readouterr().err


def test_ready_names_a_reviewer_that_is_still_running_once(run, monkeypatch, capsys):
    going = [suite(n, None, runs=(check_run("IN_PROGRESS", None),)) for n in (1, 2)]  # two runs, one name
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", EARLIER, suites=going, past={"old": [suite(1)]})  # fmt: skip
    assert b(run, "ready", "7") == 1
    err = capsys.readouterr().err
    assert err.count("review-bot review is in_progress") == 1
    assert "unfinished or failed" not in err


def test_ready_puts_no_cap_on_the_runs_of_a_suite(run, monkeypatch, capsys):
    long_suite = suite(2, runs=(check_run(),), more_runs=True)  # the bot that reviewed the head, over 100 runs
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", suites=[suite(1), long_suite])
    assert b(run, "ready", "7") == 0
    assert "more check runs" not in capsys.readouterr().err


QUIET = [suite(None, None)]  # an app's one suite, queued: it has never started a run
PAST = {"old": [suite(1)]}


def test_ready_without_stops_waiting_for_a_named_bot_and_quotes_its_newest_comment(run, monkeypatch, capsys):
    older = {"author": BOT, "body": "old news"}
    newest = {"author": BOT, "body": "<!-- id -->\n> [!WARNING]\n## Out of reviews\nmore"}
    later = {"author": {"login": "tracker", "__typename": "Bot"}, "body": "another bot, later"}
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", EARLIER, [older, newest, later], suites=QUIET, past=PAST)  # fmt: skip
    assert b(run, "ready", "7") == 1  # without the flag it still waits
    assert "unfinished or failed" in capsys.readouterr().err
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", EARLIER, [older, newest, later], suites=QUIET, past=PAST)  # fmt: skip
    assert b(run, "ready", "7", "--without", "review-bot") == 0
    assert "not waited on: review-bot, Out of reviews" in capsys.readouterr().out


def test_ready_without_quotes_the_whole_first_line_of_a_long_comment(run, monkeypatch, capsys):
    long_line = "Out of reviews this month, " + "and the reason goes on " * 20
    comment = {"author": BOT, "body": long_line + "\nsecond line"}
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", EARLIER, [comment], suites=QUIET, past=PAST)
    assert b(run, "ready", "7", "--without", "review-bot") == 0
    assert f"not waited on: review-bot, {long_line.strip()}\n" in capsys.readouterr().out


def test_ready_without_repeats_and_says_when_a_bot_left_no_comment(run, monkeypatch, capsys):
    second = {"login": "second-bot", "__typename": "Bot"}
    reviews = EARLIER + [{"author": second, "commit": {"oid": "old"}}]
    suites = [suite(None, None), suite(None, None, app="second-bot")]
    past = {"old": [suite(1), suite(1, app="second-bot")]}
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", reviews, suites=suites, past=past)
    assert b(run, "ready", "7", "--without", "review-bot", "--without", "second-bot") == 0
    out = capsys.readouterr().out
    assert "not waited on: review-bot, no comment" in out
    assert "not waited on: second-bot, no comment" in out


def test_ready_refuses_a_without_that_names_no_bot_on_the_pr(run, monkeypatch, capsys):
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS")
    assert b(run, "ready", "7", "--without", "typo-bot") == 1
    assert "--without typo-bot: not a bot that reviewed, commented or is pending on PR 7 (those that did: review-bot)" in capsys.readouterr().err  # fmt: skip


def test_ready_without_does_not_skip_that_bots_open_threads(run, monkeypatch, capsys):
    ready_github(monkeypatch, [False], "SUCCESS", "SUCCESS", EARLIER, suites=QUIET, past=PAST)
    assert b(run, "ready", "7", "--without", "review-bot") == 1
    err = capsys.readouterr().err
    assert "1 review thread open" in err and "unfinished" not in err


def test_reassigning_an_open_ticket_needs_what_take_needs(run, capsys):
    b(run, "add", "base", "--class", "build", "--seat", "orchestrator")
    b(run, "add", "on top", "--class", "build", "--needs", "T1", "--seat", "orchestrator")
    assert b(run, "reassign", "T2", "agent2", "idle", "--seat", "orchestrator") == 1
    assert "T2 waits on T1" in capsys.readouterr().err
    assert tickets(run)["T2"]["state"] == "open"
    b(run, "take", "T1", "--seat", "agent1")
    b(run, "put", "T1", "--done", "--seat", "agent1")
    assert b(run, "reassign", "T2", "agent2", "idle", "--seat", "orchestrator") == 0


def test_a_model_card_charges_a_deduction_to_the_attempt_it_was_charged_to(run, monkeypatch):
    roster = json.loads(json.dumps(ROSTER))
    roster["agents"]["agent4"] = {**roster["agents"]["agent1"], "tab_title": "agent4", "surface": "surface:5"}  # fmt: skip
    (run / "agents.json").write_text(json.dumps(roster))
    lineup = json.loads(json.dumps(LINEUP))
    lineup["agents"]["agent4"] = {"model_window": "opus"}
    (run / "lineup.json").write_text(json.dumps(lineup))
    monkeypatch.setattr(board, "pr_facts", lambda pr, cwd, repo: {"merged": True, "rounds": 1, "lines": 40})  # fmt: skip
    b(run, "add", "guard", "--class", "build", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent1")
    assert b(run, "reassign", "T1", "agent4", "stalled", "--seat", "orchestrator") == 0
    assert b(run, "grade", "T1", "event-1", "--deduct", "unsafe-action", "--for", "agent1", "--seat", "orchestrator") == 0  # fmt: skip
    b(run, "put", "T1", "--pr", "7", "--seat", "agent4")
    assert b(run, "outcome", "T1", "--seat", "orchestrator") == 0
    events = board.read_events(run)[0]
    got = board.cards(events, board.fold(events))
    grades = lambda c: [i["grade"] for i in c["items"]]
    assert (grades(got["seats"]["agent1"]), grades(got["seats"]["agent4"])) == (["F"], ["A"])
    assert grades(got["models"]["opus"]) == ["F", "A"]


def test_a_redesign_hands_a_ticket_in_review_to_another_seat_with_its_pr(run, monkeypatch, capsys):
    monkeypatch.setattr(board, "pr_facts", lambda pr, cwd, repo: {"merged": True, "rounds": 1, "lines": 40})  # fmt: skip
    b(run, "add", "guard", "--class", "build", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent2")
    b(run, "put", "T1", "--pr", "7", "--seat", "agent2")
    b(run, "finding", "T1", "quoting", "--seat", "agent2")
    b(run, "finding", "T1", "quoting", "--seat", "agent2")
    b(run, "ruling", "T1", "redesign", "one pass", "--seat", "orchestrator")
    assert b(run, "reassign", "T1", "agent2", "again", "--seat", "orchestrator") == 1
    assert "T1 is agent2's, in review" in capsys.readouterr().err
    assert b(run, "reassign", "T1", "agent1", "redesign", "--seat", "orchestrator") == 0
    t = tickets(run)["T1"]
    assert (t["state"], t["seat"], t["owner"], str(t["pr"])) == ("taken", "agent1", "agent1", "7")
    assert b(run, "put", "T1", "--pr", "7", "--seat", "agent1") == 0
    assert b(run, "outcome", "T1", "--seat", "orchestrator") == 0
    grades = lambda seat: [(i["grade"], i["reason"]) for i in card(run, seat)["items"]]
    assert grades("agent2") == [("F", "reassigned to agent1")]
    assert [g for g, _ in grades("agent1")] == ["A"]
    assert b(run, "reassign", "T1", "agent2", "late", "--seat", "orchestrator") == 1
    assert "T1 is merged" in capsys.readouterr().err
    b(run, "reopen", "T1", "redo it", "--seat", "orchestrator")  # still names its merged PR
    assert b(run, "reassign", "T1", "agent2", "regressed", "--seat", "orchestrator") == 0


@pytest.mark.parametrize("end", [("block", "stuck"), ("block", "which?", "--human", "--needs", "access"), ("put", "--done")])
def test_a_blocked_waiting_or_done_ticket_is_reopened_before_a_reassign(run, end):
    b(run, "add", "guard", "--class", "build", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent2")
    assert b(run, end[0], "T1", *end[1:], "--seat", "agent2") == 0
    assert b(run, "reassign", "T1", "agent1", "move", "--seat", "orchestrator") == 1
    assert b(run, "reopen", "T1", "move it", "--seat", "orchestrator") == 0
    assert b(run, "reassign", "T1", "agent1", "move", "--seat", "orchestrator") == 0


def test_a_deduction_is_charged_to_the_model_that_made_the_attempt(run):
    b(run, "add", "guard", "--class", "build", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent2")
    b(run, "reassign", "T1", "agent1", "stalled", "--seat", "orchestrator")
    roster = json.loads(json.dumps(ROSTER))
    roster["agents"]["agent2"]["model"] = "haiku"  # restarted on another model
    (run / "agents.json").write_text(json.dumps(roster))
    assert b(run, "grade", "T1", "event-1", "--deduct", "unsafe-action", "--for", "agent2", "--seat", "orchestrator") == 0  # fmt: skip
    events = board.read_events(run)[0]
    models = board.cards(events, board.fold(events))["models"]
    assert [i["grade"] for i in models["sonnet"]["items"]] == ["F"]
    assert "haiku" not in models


def test_a_refusal_stands_when_the_orchestrator_cannot_be_told(run, monkeypatch, capsys):
    def no_process(*args, **kwargs):
        raise OSError("out of processes")

    monkeypatch.setenv("TEAM_SEAT", "agent2")
    monkeypatch.setattr(board, "tell_orchestrator", TELL)
    monkeypatch.setattr(board.subprocess, "Popen", no_process)
    with pytest.raises(board.Refused, match="T1 has no real run"):
        board.rule(run, "agent2", "no-run", "T1 has no real run recorded", "T1")
    assert "the orchestrator was not told (out of processes)" in capsys.readouterr().err
    assert list(board.holds_now(run, board.read_events(run)[0])) == ["agent2"]


def test_a_run_that_ends_after_its_ticket_was_reopened_is_not_recorded(run, tmp_path, capsys):
    b(run, "add", "guard", "--class", "build", "--worktree", str(tmp_path), "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent2")
    b(run, "put", "T1", "--pr", "7", "--seat", "agent2")
    reopen = shlex.join([sys.executable, board.__file__, "--run", str(run), "--seat", "orchestrator", "reopen", "T1", "redo"])
    assert b(run, "--seat", "agent2", "ran", "T1", f"{reopen} >/dev/null") == 1  # reopened while it ran
    assert "T1 was reopened or moved to another worktree while that ran" in capsys.readouterr().err
    assert tickets(run)["T1"]["ran"] is None
    b(run, "take", "T1", "--seat", "agent1")
    assert b(run, "--seat", "agent1", "ran", "T1", "true") == 0  # the new attempt's own run counts
    assert tickets(run)["T1"]["ran"]["by"] == "agent1"


def test_a_ticket_names_its_repo_and_base_and_shows_alone(run, capsys):
    assert b(run, "add", "fix the loader", "--class", "build", "--repo", "acme/app", "--base", "dev",
             "--seat", "orchestrator") == 0  # fmt: skip
    assert (tickets(run)["T1"]["repo"], tickets(run)["T1"]["base"]) == ("acme/app", "dev")
    assert b(run, "add", "y", "--repo", "not a repo", "--seat", "orchestrator") == 2
    b(run, "note", "T1", "started on the loader", "--seat", "orchestrator")
    capsys.readouterr()
    assert b(run, "show", "T1") == 0
    out = capsys.readouterr().out
    assert out.startswith("T1: fix the loader\n") and "  base: dev" in out and "started on the loader" in out


def test_add_takes_repo_and_a_worktree_with_its_own_origin_together(run, tmp_path, monkeypatch):
    monkeypatch.setattr(board, "slug", lambda path: "acme/fork")
    assert b(run, "add", "z", "--class", "build", "--worktree", str(tmp_path), "--repo", "acme/app",
             "--seat", "orchestrator") == 0  # fmt: skip
    assert tickets(run)["T1"]["repo"] == "acme/app"


def test_a_named_repo_outlives_a_fork_worktree_recorded_later(run, tmp_path, monkeypatch):
    monkeypatch.setattr(board, "slug", lambda path: "acme/fork")
    b(run, "add", "named", "--class", "build", "--repo", "acme/app", "--seat", "orchestrator")
    b(run, "add", "unnamed", "--class", "build", "--seat", "orchestrator")
    for tid in ("T1", "T2"):
        assert b(run, "note", tid, "in my fork", "--worktree", str(tmp_path), "--seat", "orchestrator") == 0
    assert (tickets(run)["T1"]["repo"], tickets(run)["T2"]["repo"]) == ("acme/app", "acme/fork")


def test_run_and_seat_may_follow_the_subcommand(run, monkeypatch, capsys):
    monkeypatch.chdir(run)
    assert board.main(["add", "x", "--run", str(run), "--seat", "orchestrator"]) == 0
    assert board.main(["show", "--run", str(run)]) == 0


def test_a_bare_run_id_is_refused_on_a_read(run, capsys):
    assert board.main(["--run", run.name, "show"]) == 2
    assert "pass the run's full folder path" in capsys.readouterr().err


def test_a_line_over_the_cap_names_the_folder_its_detail_goes_in(run, capsys):
    b(run, "add", "x", "--seat", "orchestrator")
    assert b(run, "note", "T1", "y" * 301, "--seat", "orchestrator") == 2
    assert f"the file goes under {run / 'plans'}/" in capsys.readouterr().err

def held(run: Path) -> dict:
    return {seat: list(rules) for seat, rules in board.holds_now(run, board.read_events(run)[0]).items()}


def test_a_change_that_cannot_run_before_merge_says_why_and_counts_as_its_run(run, capsys):
    b(run, "add", "deploy step", "--class", "build", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent2")
    b(run, "put", "T1", "--pr", "7", "--seat", "agent2")
    assert b(run, "done", "T1", "--seat", "orchestrator") == 1
    assert held(run) == {"agent2": ["no-run"]}
    assert b(run, "--seat", "agent2", "ran", "T1", "not runnable before merge:") == 2  # a reason
    said = "not runnable before merge: it needs the deployed worker"
    assert b(run, "--seat", "agent2", "ran", "T1", said) == 0  # no worktree needed: nothing runs
    assert tickets(run)["T1"]["ran"]["text"] == said
    assert b(run, "done", "T1", "--seat", "orchestrator") == 0 and held(run) == {}


def called(run: Path, seat: str) -> None:
    """A mistake the second AI called out for `seat`, as checker.py records one."""
    m = {"kind": "untested-claim", "what": "It ran no tests.", "quote": "All pass.", "fix": "Run them."}
    board.change(run, lambda _: [board.event("checker", "mistake", board.NO_TICKET, for_seat=seat, text="x", **m)])


def test_answering_the_one_mistake_a_hold_was_for_releases_it(run, capsys):
    called(run, "agent2")
    called(run, "agent3")
    assert b(run, "hold", "agent2", "answer mistake 2", "--mistake", "2", "--seat", "orchestrator") == 1  # agent3's
    assert b(run, "hold", "agent2", "answer mistake 1", "--mistake", "1", "--seat", "orchestrator") == 0
    assert b(run, "hold", "agent3", "wait for the spec", "--seat", "orchestrator") == 0
    assert b(run, "answer", "1", "ran them, 12 pass", "--seat", "agent2") == 0
    assert b(run, "answer", "2", "ran them too", "--seat", "agent3") == 0
    assert held(run) == {"agent3": ["stop"]}  # a hold with another reason stays


def test_an_answer_leaves_a_hold_given_while_it_was_written(run, monkeypatch):
    called(run, "agent2")
    assert b(run, "hold", "agent2", "answer mistake 1", "--mistake", "1", "--seat", "orchestrator") == 0
    real, raced = board.change, []

    def racing(r: Path, build):  # the orchestrator holds agent2 again, for another reason, just before
        if not raced:
            again = board.event("orchestrator", "hold", board.NO_TICKET, rule="stop", for_seat="agent2", text="wait")
            raced.append(real(r, lambda _: [again]))
        return real(r, build)

    monkeypatch.setattr(board, "change", racing)
    assert b(run, "answer", "1", "ran them, 12 pass", "--seat", "agent2") == 0
    assert held(run) == {"agent2": ["stop"]}


def test_a_checker_mistake_of_a_kind_with_no_code_is_deducted(run, monkeypatch):
    monkeypatch.setattr(board, "pr_facts", lambda pr, cwd, repo: {"merged": True, "rounds": 1, "lines": 40})
    b(run, "add", "guard", "--class", "build", "--pr", "7", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent2")
    b(run, "put", "T1", "--pr", "7", "--seat", "agent2")
    assert b(run, "outcome", "T1", "--seat", "orchestrator") == 0
    assert b(run, "grade", "T1", "mistake 3 (wrong-fact)", "--deduct", "checker-mistake", "--seat", "orchestrator") == 0
    assert card(run, "agent2")["items"][0]["reason"] == "1 round, -1 checker-mistake"


def qa_ticket(run: Path) -> None:
    (run / "team.toml").write_text(TEAM + '[steps.qa]\nrung = "LOW"\n')
    b(run, "add", "check the page", "--class", "qa", "--seat", "orchestrator")
    assert b(run, "take", "T1", "--seat", "agent3") == 0


def test_the_orchestrator_cannot_close_a_qa_ticket_its_seat_failed(run, capsys):
    qa_ticket(run)
    assert b(run, "block", "T1", "FAIL: 2 of 5 filters", "--seat", "agent3") == 0
    capsys.readouterr()
    assert b(run, "done", "T1", "--seat", "orchestrator") == 1
    err = capsys.readouterr().err
    assert "only its QA seat's board put T1 --done" in err and "Reopen" in err and "board block T1" in err
    assert tickets(run)["T1"]["state"] != "done"


@pytest.mark.parametrize("in_review", [False, True])
def test_the_orchestrator_cannot_put_a_qa_ticket_done_either(run, capsys, in_review):
    qa_ticket(run)
    if in_review:
        assert b(run, "put", "T1", "FAIL: 2 of 5 filters", "--seat", "agent3") == 0
    capsys.readouterr()
    assert b(run, "put", "T1", "--done", "--seat", "orchestrator") == 1
    assert "only its QA seat's board put T1 --done" in capsys.readouterr().err
    assert tickets(run)["T1"]["state"] == ("review" if in_review else "taken")


def test_its_qa_seat_closes_it_from_review_too(run):
    qa_ticket(run)
    assert b(run, "put", "T1", "first pass", "--seat", "agent3") == 0
    assert b(run, "put", "T1", "--done", "--seat", "agent3") == 0
    assert tickets(run)["T1"]["state"] == "done"


def test_its_qa_seats_pass_closes_it(run):
    qa_ticket(run)
    assert b(run, "put", "T1", "--done", "--seat", "agent3") == 0
    assert tickets(run)["T1"]["state"] == "done"


def test_closing_a_ticket_that_is_not_qa_is_unchanged(run):
    b(run, "add", "notes", "--class", "research", "--seat", "orchestrator")
    b(run, "take", "T1", "--seat", "agent3")
    assert b(run, "done", "T1", "--seat", "orchestrator") == 0


MERGE = "gh pr merge 7 --repo o/r --squash --match-head-commit abc123"


@pytest.mark.parametrize("decision", ["REVIEW_REQUIRED", "APPROVED", None])
def test_ready_prints_an_admin_merge_when_the_branch_rule_needs_an_approval(run, monkeypatch, capsys, decision):
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", decision=decision)
    assert b(run, "ready", "7") == 0 and passed(run)
    out = capsys.readouterr().out
    assert f"merge it with: {MERGE}\n" in out
    needs = decision == "REVIEW_REQUIRED"
    assert ("approval: GitHub's branch rule needs an approving review" in out) is needs
    assert (f"merge it with: {MERGE} --admin\n" in out) is needs


def test_the_merge_guard_takes_the_admin_line_only_at_the_head_that_passed(run, monkeypatch):
    sys.path.insert(0, str(SCRIPTS.parent / "hooks"))
    import team_guard

    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", decision="REVIEW_REQUIRED")
    assert b(run, "ready", "7") == 0
    assert team_guard.not_ready(run, f"{MERGE} --admin") is None
    assert "has not passed `board ready`" in team_guard.not_ready(run, f"{MERGE.replace('abc123', 'fff999')} --admin")


def test_ready_without_names_a_bot_whose_review_check_is_only_queued(run, monkeypatch, capsys):
    run_check = check_run("QUEUED", None) | {"id": "R1"}
    queued = suite(2, None, app="github-actions", runs=(run_check,))
    context = workflow_check("Code review", None, "QUEUED") | {"id": "R1"}
    ready_github(monkeypatch, [], "PENDING", "SUCCESS", suites=[suite(1), queued], contexts=[context])
    assert b(run, "ready", "7") == 1
    assert "github-actions review is queued" in capsys.readouterr().err
    assert b(run, "ready", "7", "--without", "github-actions") == 0
    assert "not waited on: github-actions, no comment" in capsys.readouterr().out
    assert b(run, "ready", "7", "--without", "typo-bot") == 1
    assert "--without typo-bot: not a bot" in capsys.readouterr().err


def test_ready_without_a_queued_bot_still_counts_its_threads(run, monkeypatch, capsys):
    queued = suite(None, None, app="github-actions", runs=(check_run("QUEUED", None),))
    ready_github(monkeypatch, [False], "SUCCESS", "SUCCESS", suites=[suite(1), queued])
    assert b(run, "ready", "7", "--without", "github-actions") == 1
    assert "1 review thread open" in capsys.readouterr().err


def test_ready_without_cannot_name_a_word_from_a_reason(run, monkeypatch, capsys):
    """An empty review list cannot supply a bot identity."""
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", reviews=[])
    assert b(run, "ready", "7", "--without", "no") == 1
    assert "--without no: not a bot" in capsys.readouterr().err
    assert not passed(run)


@pytest.mark.parametrize("other", [None, "test", "failure", "another PR"])
def test_ready_without_only_skips_the_matching_pending_review(run, monkeypatch, other):
    """Only the matching review run may be skipped, even for a shared app."""
    queued = check_run("IN_PROGRESS", None, name="code-review") | {"id": "R1"}
    contexts = [
        workflow_check("Code review", None, "IN_PROGRESS")
        | {"id": "R1", "name": "code-review"}
    ]
    suites = [suite(1), suite(2, None, app="github-actions", runs=(queued,))]
    if other:
        name = "code-review" if other == "another PR" else "test"
        status, result = (
            ("COMPLETED", "FAILURE") if other == "failure" else ("QUEUED", None)
        )
        check = check_run(status, result, name=name) | {"id": "R2"}
        suites.append(
            suite(
                3,
                result,
                app="github-actions",
                prs=(8,) if other == "another PR" else (7,),
                runs=(check,),
            )
        )
        contexts.append(
            workflow_check("CI", result, status) | {"id": "R2", "name": name}
        )
    ready_github(
        monkeypatch,
        [],
        "FAILURE" if other == "failure" else "PENDING",
        "SUCCESS",
        suites=suites,
        contexts=contexts,
    )
    assert b(run, "ready", "7", "--without", "github-actions") == int(other is not None)


def test_ready_scopes_bypass_permission_to_the_checked_head(run, monkeypatch, capsys):
    """The command's guidance must keep a one-off exception local to this PR."""
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", decision="REVIEW_REQUIRED")
    assert b(run, "ready", "7") == 0
    assert "explicit permission for o/r#7 at abc123" in capsys.readouterr().out


@pytest.mark.parametrize(
    "app, name, prs",
    [("", "review", (7,)), ("ci", "build", (7,)), ("ci", "review", (8,))],
)
def test_ready_without_requires_a_review_app_on_this_pr(
    run, monkeypatch, capsys, app, name, prs
):
    """A missing slug, another PR or a plain CI job supplies no review identity."""
    queued = suite(
        2, None, app=app, prs=prs, runs=(check_run("QUEUED", None, name=name),)
    )
    ready_github(monkeypatch, [], "PENDING", "SUCCESS", suites=[queued])
    assert b(run, "ready", "7", "--without", app or "unknown") == 1
    assert "not a bot" in capsys.readouterr().err


def test_ready_without_a_check_alone_does_not_supply_a_reviewer(
    run, monkeypatch, capsys
):
    """A pending review app is not evidence that any bot has posted."""
    queued = suite(2, None, app="ci", runs=(check_run("QUEUED", None),))
    ready_github(monkeypatch, [], "SUCCESS", "SUCCESS", reviews=[], suites=[queued])
    assert b(run, "ready", "7", "--without", "ci") == 1
    assert "no review bot has reported" in capsys.readouterr().err
