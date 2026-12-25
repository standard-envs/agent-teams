"""Holds: a seat that breaks a rule is stopped until it fixes it, and the board says so."""

from __future__ import annotations

import fcntl
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
for folder in ("scripts", "hooks"):
    sys.path.insert(0, str(PLUGIN / folder))
import board
import calls
import checker
import holds
import minder
import orchestra
import roles
import secrets_hidden
import store
import team_after
import team_guard
import team_start
import team_stop
from test_board_rules import b, ready_github, run, tickets  # noqa: F401  (run is a fixture)

PR_NEEDS = board.pr_needs  # conftest.py stands in for it
ORCH = ("--seat", "orchestrator")


@pytest.fixture
def hook(run, monkeypatch, capsys):
    """Call the PreToolUse hook as a seat of `run`: why it refused, or None."""

    def call(seat: str, tool: str, session: str = "s1", **given) -> str | None:
        monkeypatch.setenv("TEAM_RUN", str(run))
        monkeypatch.setenv("TEAM_SEAT", seat)
        body = {"tool_name": tool, "session_id": session, "cwd": str(run), "tool_input": given}
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(body)))
        capsys.readouterr()
        assert team_guard.main() == 0
        monkeypatch.delenv("TEAM_RUN")
        monkeypatch.delenv("TEAM_SEAT")
        out = capsys.readouterr().out
        return json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"] if out.strip() else None

    return call


def started(run, seat="agent2", n=1, pr=None):
    b(run, "add", f"work {n}", "--class", "build", *ORCH)
    assert b(run, "take", f"T{n}", "--seat", seat) == 0
    if pr:
        assert b(run, "put", f"T{n}", "--pr", str(pr), "--seat", seat) == 0


def held(run) -> dict[str, list[str]]:
    got = board.holds_now(run, board.read_events(run)[0])
    return {seat: list(rules) for seat, rules in got.items()}


# ------------------------------------------------------------------------------------ skills, stop


@pytest.mark.parametrize("tool", ["Edit", "Write", "apply_patch"])
def test_a_seat_edits_only_once_it_has_opened_its_tickets_skills(run, hook, tool):
    started(run)
    why = hook("agent2", tool, file_path="x.py")
    assert "you are held" in why and "everyone/seat-basics/SKILL.md" in why
    assert held(run) == {"agent2": ["skills"]}
    for s in roles.skills("build"):
        assert hook("agent2", "Read", file_path=str(roles.SKILLS / s / "SKILL.md")) is None
    assert hook("agent2", tool, file_path="x.py") is None
    assert held(run) == {}
    assert hook("agent2", tool, "a new session", file_path="x.py")  # it remembers nothing


def test_a_shell_command_that_opens_a_skill_counts_once(run, hook):
    started(run)
    files = " ".join(str(roles.SKILLS / s / "SKILL.md") for s in roles.skills("build"))
    for _ in range(2):
        hook("agent2", "Bash", command=f"cat {files}")
    reads = [e for e in board.read_events(run)[0] if e["op"] == "read"]
    assert [e["skill"] for e in reads] == roles.skills("build")


@pytest.mark.parametrize("command", ["ls {}", "test -f {}", "echo 'cat {}'", "wc -l {}"])
def test_naming_a_skill_is_not_reading_it(command):
    path = roles.SKILLS / "everyone/seat-basics/SKILL.md"
    assert holds.opened("Bash", {"command": command.format(path)}) == []
    assert holds.opened("Bash", {"command": f"cd / && sed -n 1,200p {path}"}) == ["everyone/seat-basics"]
    assert holds.opened("Read", {"file_path": "/x/old-seat-basics/SKILL.md"}) == []


def test_a_skill_file_that_is_not_there_is_not_read(tmp_path):
    for tool, given in (("Bash", {"command": "cat /x/everyone/seat-basics/SKILL.md"}),
                        ("Read", {"file_path": "/x/everyone/seat-basics/SKILL.md"})):  # fmt: skip
        assert holds.opened(tool, given) == []
    shutil.copytree(roles.SKILLS / "everyone/seat-basics", tmp_path / "seat-basics")  # a copy, as another CLI keeps one
    assert holds.opened("Bash", {"command": "cat seat-basics/SKILL.md"}, str(tmp_path)) == ["everyone/seat-basics"]
    assert holds.opened("Bash", {"command": "cat seat-basics/SKILL.md"}, "/") == []  # not there, from /
    line = {"command": f"cd {tmp_path} && cat seat-basics/SKILL.md"}  # read where the cd went, not where the hook ran
    assert holds.opened("Bash", line, "/", team_guard.located) == ["everyone/seat-basics"]


def test_a_skill_read_through_the_plugins_variable_is_read(monkeypatch):
    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(roles.SKILLS.parent))
    for line in ('cat "$CLAUDE_PLUGIN_ROOT/skills/everyone/seat-basics/SKILL.md"',
                 "cat ${CLAUDE_PLUGIN_ROOT}/skills/everyone/seat-basics/SKILL.md"):  # fmt: skip
        assert holds.opened("Bash", {"command": line}, "/") == ["everyone/seat-basics"]
    went = {"command": 'cd "$CLAUDE_PLUGIN_ROOT" && cat skills/everyone/seat-basics/SKILL.md'}  # the folder too
    assert holds.opened("Bash", went, "/", team_guard.located) == ["everyone/seat-basics"]
    monkeypatch.delenv("CLAUDE_PLUGIN_ROOT")
    assert holds.opened("Bash", {"command": line}, "/") == []  # unset, the shell reads no such file


def test_a_loop_over_literal_skill_paths_reads_each():
    one, two = roles.SKILLS / "everyone", roles.SKILLS / "builder/review-findings/SKILL.md"
    line = {"command": f'cd {one} && for d in seat-basics wind-down; do cat "$d/SKILL.md"; done; sed -n 1,9p ${{f}}'}
    assert holds.opened("Bash", line, "/", team_guard.located) == ["everyone/seat-basics", "everyone/wind-down"]
    assert holds.opened("Bash", {"command": f"for f in {two}; do cat ${{f}}; done"}) == ["builder/review-findings"]
    assert holds.opened("Bash", {"command": f"for f in {two}; do ls $f; cat $file; done"}) == []
    after = {"command": f'cd {one} && for d in seat-basics wind-down; do :; done; cat "$d/SKILL.md"'}
    assert holds.opened("Bash", after, "/", team_guard.located) == ["everyone/wind-down"]  # its last word only
    nested = {"command": f'for d in {one}; do for f in seat-basics wind-down; do cat "$d/$f/SKILL.md"; done; done'}
    assert holds.opened("Bash", nested, "/", team_guard.located) == ["everyone/seat-basics", "everyone/wind-down"]
    for inner in ("while false; do :; done", "until true; do :; done", "for ((i = 0; i < 1; i++)); do :; done"):
        line = {"command": f'cd {one} && for d in seat-basics wind-down; do {inner}; cat "$d/SKILL.md"; done'}
        assert holds.opened("Bash", line, "/", team_guard.located) == ["everyone/seat-basics", "everyone/wind-down"]


def test_a_brace_list_of_skills_reads_each_that_is_there():
    skills, three = roles.SKILLS / "everyone", ["seat-basics", "context-check", "wind-down"]
    read = lambda line: set(holds.opened("Bash", {"command": line}, "/", team_guard.located))  # noqa: E731
    listed = f"{skills}/{{{','.join(three)}}}/SKILL.md"
    assert read(f"cat {listed}") == {f"everyone/{s}" for s in three}
    assert read(f"S={skills}; cat $S/{{seat-basics,wind-{{up,down}}}}/SKILL.md") == {"everyone/seat-basics", "everyone/wind-down"}
    assert read(f"cat {skills}/{{seat-basics,not-there}}/SKILL.md") == {"everyone/seat-basics"}
    assert read(f"ls {listed}") == set() == read(f"cat {skills}/${{seat-basics,wind-down}}/SKILL.md")


def test_a_repos_own_skill_of_a_skills_name_is_not_that_skill(tmp_path):
    (tmp_path / "seat-basics").mkdir()
    (tmp_path / "seat-basics" / "SKILL.md").write_text("a repo's own skill of that name")
    for tool, given in (("Bash", {"command": "cat seat-basics/SKILL.md"}), ("Read", {"file_path": "seat-basics/SKILL.md"})):
        assert holds.opened(tool, given, str(tmp_path)) == []


def test_a_seat_with_no_ticket_is_not_held_and_the_orchestrator_reads_its_own(run, hook):
    assert hook("agent2", "Edit", file_path="x.py") is None
    assert "orchestrator/orchestrator-loop" in hook("orchestrator", "Bash", command="bin/team assign agent2 T1")


@pytest.mark.parametrize(
    ("command", "stops"),
    [
        ("git commit -m x", True),
        ("cd a && git -C b push", True),
        ("gh pr create --fill", True),
        ("gh pr merge 7 --squash", True),
        ("gh api -X PUT repos/o/r/pulls/7/merge -f sha=abc", True),
        ("gh api graphql -f query='mutation { mergePullRequest(input: {}) { clientMutationId } }'", True),
        ("gh api repos/o/r/pulls/7/merge", False),
        ("/x/bin/team assign agent1 T1", True),
        ("python3 /x/team.py assign agent1 T1", True),
        ("git --no-pager push", True),
        ("git --git-dir /x -c a=b commit -m x", True),
        ("git --no-pager log push", False),
        ("git status", False),
        ("gh pr view 7", False),
        ("/x/bin/team send orchestrator 'git push'", False),
    ],
)
def test_what_counts_as_shipping(command, stops):
    assert team_guard.ships(command) is stops


def test_a_stopped_seat_ships_nothing_until_it_is_released(run, hook):
    assert b(run, "hold", "agent2", "wait for the spec", "--seat", "agent1") == 1
    assert b(run, "hold", "agent2", "wait for the spec", *ORCH) == 0
    assert "wait for the spec" in hook("agent2", "Bash", command="git push")
    assert hook("agent2", "Bash", command="git status") is None
    assert b(run, "release", "agent2", "it is in", "--seat", "agent2") == 1
    assert b(run, "release", "agent2", "it is in", *ORCH) == 0
    assert hook("agent2", "Bash", command="git push") is None


def test_only_the_person_releases_the_orchestrator(run):
    b(run, "hold", "orchestrator", "stop merging", "--seat", board.human.seat())
    assert b(run, "release", "orchestrator", "carry on", *ORCH) == 1
    assert b(run, "release", "orchestrator", "carry on", "--seat", board.human.seat()) == 0


# ----------------------------------------------------------------------------------------- own PRs


def test_a_seat_finishes_its_own_pr_first(run, monkeypatch, capsys):
    started(run, pr=7)
    b(run, "add", "work 2", "--class", "build", *ORCH)
    monkeypatch.setattr(board, "pr_needs", lambda t, cwd: "failing checks")
    assert b(run, "take", "T2", "--seat", "agent2") == 1
    assert "PR 7 (T1) is agent2's and has failing checks" in capsys.readouterr().err
    assert held(run) == {"agent2": ["own-pr"]}
    assert b(run, "reassign", "T2", "agent2", "it is free", *ORCH) == 1
    monkeypatch.setattr(board, "pr_needs", lambda t, cwd: None)
    assert b(run, "take", "T2", "--seat", "agent2") == 0
    assert held(run) == {}


def test_a_blocked_pr_does_not_stop_its_seat(run, monkeypatch):
    started(run, pr=7)
    b(run, "add", "work 2", "--class", "build", *ORCH)
    monkeypatch.setattr(board, "pr_needs", lambda t, cwd: "failing checks")
    b(run, "block", "T1", "main is red", *ORCH)
    assert b(run, "take", "T2", "--seat", "agent2") == 0


def test_a_pr_nobody_is_on_comes_before_new_work(run, monkeypatch, capsys):
    started(run)
    b(run, "note", "T1", "up", "--pr", "7", "--seat", "agent2")
    b(run, "reopen", "T1", "not done", *ORCH)
    b(run, "add", "work 2", "--class", "build", *ORCH)
    monkeypatch.setattr(board, "pr_needs", lambda t, cwd: "2 open review threads")
    assert b(run, "take", "T2", "--seat", "agent1") == 1
    assert "PR 7 (T1) has 2 open review threads" in capsys.readouterr().err
    assert b(run, "take", "T1", "--seat", "agent1") == 0


def test_github_down_stops_nobody(run, monkeypatch):
    def down(t, cwd):
        raise board.BoardError("no network")

    started(run, pr=7)
    b(run, "add", "work 2", "--class", "build", *ORCH)
    monkeypatch.setattr(board, "pr_needs", down)
    assert b(run, "take", "T2", "--seat", "agent2") == 0


def test_a_pr_is_read_in_its_own_repo_never_the_callers(run, monkeypatch, tmp_path, capsys):
    asked = []
    monkeypatch.setattr(board, "pr_needs", lambda t, cwd: asked.append(cwd))
    t = {"id": "T1", "pr": 7, "worktree": str(tmp_path / "gone")}
    monkeypatch.delenv("GH_REPO")
    board.pr_checked(run, t)
    assert asked == [] and "was not checked" in capsys.readouterr().err
    monkeypatch.setattr(board, "roster_file", lambda r: {"dir": str(tmp_path)})
    board.pr_checked(run, t)
    board.pr_checked(run, t | {"worktree": str(run)})
    assert asked == [str(tmp_path), str(run)]


def test_a_pr_is_checked_in_its_worktrees_repo_not_an_inherited_gh_repo(run, monkeypatch, tmp_path):
    asked = []

    def gh(argv, **kwargs):  # the other repo has no PR 7; the worktree's has one with a thread open
        asked.append(kwargs["env"].get("GH_REPO"))
        threads = {"nodes": [{"id": "x", "isResolved": False}], "pageInfo": {"hasNextPage": False, "endCursor": None}}
        pr = {"state": "OPEN", "mergeable": "MERGEABLE", "commits": {"nodes": []}, "reviewThreads": threads}
        got = {"pullRequest": None if kwargs["env"].get("GH_REPO") else pr}
        return subprocess.CompletedProcess(argv, 0, json.dumps({"data": {"repository": got}}), "")

    monkeypatch.setenv("GH_REPO", "other/repo")
    b(run, "add", "guard", "--class", "build", "--worktree", str(tmp_path), *ORCH)
    b(run, "take", "T1", "--seat", "agent2")
    b(run, "put", "T1", "--pr", "7", "--seat", "agent2")
    monkeypatch.setattr(board, "pr_needs", PR_NEEDS)
    monkeypatch.setattr(board.subprocess, "run", gh)
    assert board.pr_checked(run, tickets(run)["T1"]) == "1 open review thread"
    assert set(asked) == {None}
    asked.clear()
    with pytest.raises(board.BoardError, match="no PR 7"):  # with no folder to read, GH_REPO says which repo
        board.open_threads(7, None)
    assert asked == ["other/repo"]


def test_an_unknown_conflict_is_asked_about_again(run, monkeypatch):
    answers = ["UNKNOWN", "CONFLICTING"]

    def github(variables, cwd, repo, query):
        if query == board.THREADS:  # two pages, an open thread on each
            more = "after" not in variables
            page = {"nodes": [{"id": "a", "isResolved": False}, {"id": "b", "isResolved": True}],
                    "pageInfo": {"hasNextPage": more, "endCursor": "c"}}  # fmt: skip
            return {"data": {"repository": {"pullRequest": {"reviewThreads": page}}}}
        pr = {"state": "OPEN", "mergeable": answers.pop(0),
              "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "FAILURE"}}}]}}  # fmt: skip
        return {"data": {"repository": {"pullRequest": pr}}}

    monkeypatch.setattr(board, "gh_graphql", github)
    monkeypatch.setattr(board.time, "sleep", lambda s: None)
    got = PR_NEEDS({"pr": 7}, None)
    assert got == "2 open review threads, a conflict with its base, failing checks"


# -------------------------------------------------------------------------------- a real run, servers


def test_a_pr_is_done_only_after_a_run_that_worked(run, capsys):
    started(run, pr=7)
    assert b(run, "done", "T1", *ORCH) == 1
    assert held(run) == {"agent2": ["no-run"]}  # whose ticket it is
    assert b(run, "ready", "7") == 1
    assert b(run, "--seat", "agent2", "ran", "T1", "true") == 1  # no worktree: run where?
    b(run, "note", "T1", "here", "--worktree", str(run), "--seat", "agent2")
    assert b(run, "--seat", "agent2", "ran", "T1", "false") == 1
    assert b(run, "done", "T1", *ORCH) == 1
    assert b(run, "--seat", "agent2", "ran", "T1", "true && false") == 1
    assert b(run, "--seat", "agent2", "ran", "T1", "false | cat") == 1  # the pipe does not hide it
    assert b(run, "--seat", "agent2", "ran", "T1", "test -d . && true") == 0  # one quoted line
    assert b(run, "--seat", "agent2", "ran", "T1", "true", "--quick", "a b") == 0
    assert tickets(run)["T1"]["ran"]["text"] == "ran `true --quick 'a b'`: exit 0"
    capsys.readouterr()
    b(run, "--seat", "agent2", "ran", "T1", "false")  # it worked, and no longer does
    assert capsys.readouterr().out.splitlines()[-1] == "exit 1: not counted as a real run"
    assert b(run, "done", "T1", *ORCH) == 1
    b(run, "--seat", "agent2", "ran", "T1", "true")
    assert b(run, "done", "T1", *ORCH) == 0
    assert held(run) == {}
    b(run, "reopen", "T1", "broken", *ORCH)
    assert tickets(run)["T1"]["ran"] is None


def test_a_hold_ends_when_its_ticket_moves_to_another_seat_or_is_run(run):
    started(run, pr=7)
    b(run, "done", "T1", *ORCH)
    assert held(run) == {"agent2": ["no-run"]}
    b(run, "reassign", "T1", "agent1", "a redesign", *ORCH)
    assert held(run) == {}
    b(run, "put", "T1", "--pr", "7", "--seat", "agent1")
    b(run, "done", "T1", *ORCH)
    assert held(run) == {"agent1": ["no-run"]}
    b(run, "norun", "T1", "a comment", *ORCH)
    assert held(run) == {}


def test_only_a_chief_says_there_is_nothing_to_run(run):
    started(run, pr=7)
    assert b(run, "norun", "T1", "a comment", "--seat", "agent2") == 1
    assert b(run, "norun", "T1", "a comment", *ORCH) == 0
    assert b(run, "done", "T1", *ORCH) == 0


def test_the_person_is_never_held(run):
    started(run, pr=7)
    assert b(run, "done", "T1", "--seat", board.human.seat()) == 0
    assert held(run) == {}


def test_a_seat_stops_its_servers_before_it_puts_a_ticket_back(run, monkeypatch, capsys):
    started(run)
    b(run, "note", "T1", "here", "--worktree", str(run), "--seat", "agent2")
    monkeypatch.setattr(holds, "left_running", lambda worktree, seat, r: ["41 node"] if seat == "agent2" else [])
    for command in (("put", "T1"), ("note", "T1", "up", "--pr", "7"), ("drop", "T1", "x"), ("block", "T1", "x")):
        for seat in ("agent2", "orchestrator"):  # whoever asks, the seat that left it up is held
            assert b(run, *command, "--seat", seat) == 1
            assert "41 node" in capsys.readouterr().err and held(run) == {"agent2": ["running"]}
    monkeypatch.setattr(holds, "left_running", lambda worktree, seat, r: [])
    assert b(run, "put", "T1", "--pr", "7", "--seat", "agent2") == 0
    assert held(run) == {}


def test_only_a_server_the_seat_itself_started_in_its_worktree_counts(run, monkeypatch, tmp_path):
    link = tmp_path / "a run"  # a path with a space, by a link
    link.symlink_to(run)
    mine = f"node x.js TEAM_SEAT=agent2 TEAM_RUN={link} HOME=/x"
    env = {"1": mine, "2": "node", "3": mine}
    cwd = {"1": tmp_path / "wt" / "web", "2": tmp_path / "wt", "3": tmp_path / "wt-other"}

    def output(argv):
        if "-sTCP:LISTEN" in argv:
            return "\n".join([*env, str(os.getpid())])
        if argv[0] == "lsof":
            return "".join(f"p{p}\ncnode\nfcwd\nn{cwd[p]}\n" for p in argv[argv.index("-p") + 1].split(","))
        return env[argv[-1]] if "eww" in argv else ""

    monkeypatch.setattr(holds, "output", output)
    assert holds.left_running(str(tmp_path / "wt"), "agent2", run) == ["1 node"]


# -------------------------------------------------------------------------------- the board, launching


def test_the_board_opens_with_what_needs_attention(run):
    started(run, pr=7)
    b(run, "done", "T1", *ORCH)
    b(run, "add", "work 2", "--class", "research", *ORCH)  # builds nothing, so it goes to review with no PR
    b(run, "take", "T2", "--seat", "agent1")
    b(run, "put", "T2", "--seat", "agent1")
    md, page = (run / "board.md").read_text(), (run / "board.html").read_text()
    top = md.split("## Report cards")[0]
    assert "- agent2 is held: T1 has no real run recorded" in top
    assert "- in review with no PR: T2" in top
    assert '<li class="al-held">agent2 is held' in page and "held 1 time" in page
    assert "agent2 was held: T1 has no real run" in board.pick_up_here(run)


def test_taking_the_ticket_you_hold_prints_it_again(run, capsys):
    started(run)
    capsys.readouterr()
    assert b(run, "take", "T1", "--seat", "agent2") == 0
    assert "agent2 took T1: work 1" in capsys.readouterr().out
    assert sum(e["op"] == "take" for e in board.read_events(run)[0]) == 1


def test_taking_a_ticket_prints_each_skill_by_its_full_path(run, capsys):
    b(run, "add", "work 1", "--class", "build", *ORCH)
    capsys.readouterr()
    assert b(run, "take", "T1", "--seat", "agent2") == 0
    lines = capsys.readouterr().out.splitlines()
    for s in roles.skills("build"):
        assert f"    {roles.SKILLS / s / 'SKILL.md'}" in lines


def test_a_held_seat_is_named_full_paths_and_reading_them_releases_it(run, hook):
    started(run)
    why = hook("agent2", "Edit", file_path="x.py")
    paths = [str(roles.SKILLS / s / "SKILL.md") for s in roles.skills("build")]
    assert all(p in why for p in paths)
    hook("agent2", "Bash", command=f"cat {' '.join(paths)}")
    assert hook("agent2", "Edit", file_path="x.py") is None


def test_a_session_is_told_its_seat_its_skills_and_its_ticket(run, monkeypatch, capsys):
    team_start.main()
    assert capsys.readouterr().out == ""
    started(run)
    capsys.readouterr()
    monkeypatch.setenv("TEAM_RUN", str(run))
    for seat, says in (("agent2", "everyone/seat-basics/SKILL.md"), ("agent2", "Your ticket is T1: work 1"),
                       ("agent2", "builder/review-findings/SKILL.md"), ("agent2", "Until you have, a hook refuses"),
                       ("agent9", "Once you take a ticket, until you have read its skills, a hook refuses"),
                       ("orchestrator", "You lead this run")):  # fmt: skip
        monkeypatch.setenv("TEAM_SEAT", seat)
        monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
        team_start.main()
        out = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
        assert out["hookEventName"] == "SessionStart" and says in out["additionalContext"]


def test_a_ticket_in_review_from_an_earlier_run_is_not_named(run):
    started(run, pr=7)
    events = [{**e, "run_id": "earlier"} for e in board.read_events(run)[0]]
    assert team_start.ticket(events, "agent2", "earlier")["id"] == "T1"
    assert team_start.ticket(events, "agent2", "now") is None


def test_a_seat_is_told_its_own_cli_hooks_do_not_bind(run, monkeypatch, capsys):
    monkeypatch.setenv("TEAM_RUN", str(run))
    monkeypatch.setenv("TEAM_SEAT", "agent2")
    monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
    team_start.main()
    said = json.loads(capsys.readouterr().out)["hookSpecificOutput"]["additionalContext"]
    assert "Hooks from your own CLI setup" in said and "do not bind in a team run" in said


@pytest.mark.skipif(not shutil.which("node"), reason="Pi's extension runs in Node")
def test_pi_keeps_a_hidden_result_larger_than_a_mebibyte_whole(tmp_path):
    (tmp_path / "pi.ts").write_bytes((PLUGIN / "hooks" / "pi.ts").read_bytes())
    big = 2 * 1024 * 1024  # past Node's default 1 MiB for a child's output
    (tmp_path / "run").write_text(  # team_after's answer, with every secret in the result hidden
        "#!/bin/sh\nprintf '%s' '{\"hookSpecificOutput\":{\"updatedToolOutput\":[{\"type\":\"text\",\"text\":\"'\n"
        f"head -c {big} /dev/zero | tr '\\0' x\nprintf '%s' '\"}}],\"additionalContext\":\"hidden\"}}}}'\n"
    )
    (tmp_path / "run").chmod(0o755)
    (tmp_path / "drive.mjs").write_text(
        "const { default: install } = await import(process.argv[2]);\n"
        "const on = {};\ninstall({ on: (name, f) => { on[name] = f; } });\n"
        "const ctx = { cwd: '/', sessionManager: { getSessionId: () => 's', getSessionFile: () => 'f' } };\n"
        "const out = on.tool_result({ toolName: 'Bash', input: {}, content: [] }, ctx);\n"
        "console.log(out.content[0].text.length, out.content[1].text);\n"
    )
    r = subprocess.run(["node", tmp_path / "drive.mjs", tmp_path / "pi.ts"], capture_output=True, text=True,
                       env={**os.environ, "TEAM_RUN": str(tmp_path)})  # fmt: skip
    assert r.stdout.split() == [str(big), "hidden"], r.stderr[-500:]


def test_a_session_that_starts_is_recorded_as_its_seats_with_its_file(run, monkeypatch, capsys):
    started(run)
    monkeypatch.setenv("TEAM_RUN", str(run))
    monkeypatch.setenv("TEAM_SEAT", "agent2")
    for call in ('{"session_id": "s1"}', '{"session_id": "s1", "transcript_path": "/h/s1.jsonl"}',
                 '{"session_id": "s1", "transcript_path": "/h/other.jsonl"}'):  # fmt: skip
        monkeypatch.setattr(sys, "stdin", io.StringIO(call))
        team_start.main()
    capsys.readouterr()
    rows = store.store_for(run).sessions()
    # the first call named no file, the second gave it one, the third (a resume) keeps it
    assert [(r["seat"], r["session_id"], r["transcript"]) for r in rows] == [("agent2", "s1", "/h/s1.jsonl")]


def test_a_codex_session_that_keeps_no_file_is_not_the_seats(run, monkeypatch, capsys):
    started(run)
    monkeypatch.setenv("TEAM_RUN", str(run))
    monkeypatch.setenv("TEAM_SEAT", "orchestrator")
    monkeypatch.setenv("TEAM_CLI", "codex")
    # codex's memory writer runs in the seat's own process, so its hooks see the seat's environment,
    # and keeps no file: it is not the seat's conversation
    for call in ('{"session_id": "mem", "transcript_path": null}', '{"session_id": "s1", "transcript_path": "/h/s1.jsonl"}'):
        monkeypatch.setattr(sys, "stdin", io.StringIO(call))
        team_start.main()
    capsys.readouterr()
    rows = store.store_for(run).sessions()
    assert [(r["seat"], r["session_id"]) for r in rows] == [("orchestrator", "s1")]


@pytest.mark.skipif(not shutil.which("node"), reason="Pi's extension runs in Node")
def test_pi_tells_each_new_session_its_seat_once(tmp_path):
    (tmp_path / "pi.ts").write_bytes((PLUGIN / "hooks" / "pi.ts").read_bytes())
    (tmp_path / "run").write_text(f"#!/bin/sh\ncat >>'{tmp_path / 'calls'}'\necho >>'{tmp_path / 'calls'}'\n")
    (tmp_path / "run").chmod(0o755)  # stands in for the hooks: notes each call's session
    (tmp_path / "drive.mjs").write_text(
        "const { default: install } = await import(process.argv[2]);\n"
        "const on = {};\ninstall({ on: (name, f) => { on[name] = f; } });\n"
        "const ctx = (s) => ({ cwd: '/', sessionManager: { getSessionId: () => s, getSessionFile: () => '' } });\n"
        "for (const s of ['s1', 's1', 's2', 's2']) on.before_agent_start({}, ctx(s));\n"
    )
    r = subprocess.run(["node", tmp_path / "drive.mjs", tmp_path / "pi.ts"], capture_output=True, text=True,
                       env={**os.environ, "TEAM_RUN": str(tmp_path)})  # fmt: skip
    assert r.returncode == 0, r.stderr[-500:]
    calls = [json.loads(ln)["session_id"] for ln in (tmp_path / "calls").read_text().splitlines() if ln.strip()]
    assert calls == ["s1", "s2"]


def test_a_seat_whose_cli_loads_no_plugin_gets_the_hooks_on_its_command_line():
    def line(command):
        return orchestra.seat_command(command, "r", "agent1").removeprefix(f"{PLUGIN}/bin/lean ")  # bin/lean: test_lean.py

    assert line("codex --model x") == f"{PLUGIN}/hooks/codex codex --model x"
    assert line('"/a b/codex" --model x') == f'{PLUGIN}/hooks/codex "/a b/codex" --model x'
    assert line("pi --model x") == f"pi -e {PLUGIN}/hooks/pi.ts --model x"
    assert line("pi -- 'review it'") == f"pi -e {PLUGIN}/hooks/pi.ts -- 'review it'"  # all past -- is the prompt
    assert line('"/a b/pi" -- x') == f'"/a b/pi" -e {PLUGIN}/hooks/pi.ts -- x'
    assert line("agy --model x") == f"agy --model x --add-dir {PLUGIN}/hooks/antigravity"
    for command in ("claude --model x", "cursor-agent"):  # they load the plugin
        assert "hooks" not in line(command)
    assert json.loads((PLUGIN / "hooks/antigravity/.agents/hooks.json").read_text())


def test_codex_runs_the_hooks_whatever_folder_the_plugin_is_in(tmp_path):
    folder = tmp_path / "O'Brien \"x\""
    folder.mkdir()
    (folder / "codex").write_text((PLUGIN / "hooks/codex").read_text())
    (folder / "run").write_text('#!/bin/sh\necho "ran $1"\n')
    (folder / "run").chmod(0o755)
    def said(**env):
        argv = ["bash", str(folder / "codex"), "printf", "%s\\n"]
        out = subprocess.run(argv, capture_output=True, text=True, check=True, env={"PATH": os.environ["PATH"], **env})
        return [x for x in out.stdout.splitlines() if x != "-c"]

    own = [f"plugins.{p}@openai-bundled.enabled=false" for p in
           ("browser", "chrome", "computer-use", "unified-computer-use", "computer-history")]  # fmt: skip
    lines = said(CMUX_SOCKET_PATH="/tmp/cmux.sock")
    assert set(own) <= set(lines)  # in cmux, the user's browser is not a seat's
    assert not set(own) & set(said())  # on a server, its own is all it has
    hooks = tomllib.loads("\n".join(x for x in lines if x.startswith("hooks.")))["hooks"]
    command = hooks["Stop"][0]["hooks"][0]["command"]
    assert subprocess.run(["sh", "-c", command], capture_output=True, text=True).stdout == "ran team_stop.py\n"


@pytest.mark.parametrize(("hook_", "code"), [("team_guard.py", 2), ("team_stop.py", 1)])
def test_with_no_python_a_guarded_call_is_refused_and_a_turn_still_ends(tmp_path, hook_, code):
    for name in ("hooks", "scripts"):
        (tmp_path / name).mkdir()
    (tmp_path / "hooks/run").write_text((PLUGIN / "hooks/run").read_text())
    (tmp_path / "scripts/with-python").write_text("#!/bin/sh\nexit 2\n")
    (tmp_path / "scripts/with-python").chmod(0o755)
    assert subprocess.run(["bash", str(tmp_path / "hooks/run"), hook_]).returncode == code


# ------------------------------------------------------------------------------ every CLI's hook calls


@pytest.fixture
def heard(run, monkeypatch, capsys):
    """Call a hook with a CLI's own JSON, as agent2 of `run`: what it answered."""

    def call(main, body: dict) -> dict:
        monkeypatch.setenv("TEAM_RUN", str(run))
        monkeypatch.setenv("TEAM_SEAT", "agent2")
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(body)))
        capsys.readouterr()
        assert main() == 0
        out = capsys.readouterr().out
        return json.loads(out) if out.strip() else {}

    return call


def test_every_clis_edit_is_refused_in_its_own_words(run, heard):
    started(run)
    agy = {"conversationId": "s1", "cwd": "/", "toolCall": {"name": "write_file", "args": {"Path": "x.py"}}}
    assert heard(team_guard.main, agy)["decision"] == "deny"
    grok = {"session_id": "s1", "cwd": "/", "tool_name": "search_replace", "tool_input": {"target_file": "x.py"}}
    assert heard(team_guard.main, grok)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_every_clis_read_of_a_skill_counts(run, heard):
    started(run)
    for i, s in enumerate(roles.skills("build")):
        path = str(roles.SKILLS / s / "SKILL.md")
        agy = {"conversationId": "s1", "toolCall": {"name": "view_file", "args": {"AbsolutePath": path}}}
        pi = {"session_id": "s1", "tool_name": "read", "tool_input": {"path": path}}
        assert heard(team_guard.main, agy if i % 2 else pi) == {}
    edit = {"session_id": "s1", "tool_name": "edit", "tool_input": {"path": "x.py"}}
    assert heard(team_guard.main, edit) == {}


def test_a_groks_conversation_is_the_file_beside_its_updates(run, monkeypatch, tmp_path):
    (tmp_path / "chat_history.jsonl").write_text("")
    monkeypatch.setenv("TEAM_RUN", str(run))
    body = {"session_id": "s1", "transcript_path": str(tmp_path / "updates.jsonl"), "loop_count": 1}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(body)))
    call = calls.read()
    assert call.transcript == str(tmp_path / "chat_history.jsonl") and call.again


# --------------------------------------------------------------------------- ending a turn, merging


def test_a_seat_does_not_stop_on_unfinished_work_and_is_asked_once(run, heard, monkeypatch):
    monkeypatch.setattr(team_stop, "check", lambda run, seat, call: None)
    started(run, pr=7)
    assert heard(team_stop.main, {"session_id": "s1"}) == {}  # it only waits on its reviewers
    monkeypatch.setattr(board, "pr_needs", lambda t, cwd: "2 open review threads")
    assert "PR 7 (T1) has 2 open review threads" in heard(team_stop.main, {"session_id": "s1"})["reason"]
    assert heard(team_stop.main, {"session_id": "s1"}) == {}  # the same list is said once
    (run / "locks" / "stop-agent2.last").unlink()
    assert heard(team_stop.main, {"conversationId": "s1"})["decision"] == "continue"
    assert heard(team_stop.main, {"session_id": "s1", "stop_hook_active": True}) == {}
    b(run, "hold", "agent2", "wait", *ORCH)
    assert heard(team_stop.main, {"session_id": "s1"}) == {}


def test_a_slow_github_lets_the_seat_stop_inside_the_hooks_time(run, heard, monkeypatch):
    monkeypatch.setattr(team_stop, "check", lambda run, seat, call: None)
    monkeypatch.setattr(team_stop, "LIMIT", 0.1)
    started(run, pr=7)
    monkeypatch.setattr(board, "pr_needs", lambda t, cwd: time.sleep(5) or "never")
    began = time.monotonic()
    assert heard(team_stop.main, {"session_id": "s1"}) == {}
    assert time.monotonic() - began < 2


@pytest.mark.parametrize(
    ("command", "passes"),
    [
        ("gh pr merge 7 --repo o/r --squash --match-head-commit abc", True),
        ("gh pr merge --match-head-commit=abc -R o/r https://github.com/o/r/pull/7", True),
        ("gh pr merge 7 --squash", False),
        ("gh pr merge 7 --squash --match-head-commit other", False),
        ("cd x && gh pr merge 8 --match-head-commit abc", False),
        ("gh pr merge --squash --match-head-commit abc", False),
        ("gh pr -R o/r merge 8", False),
        ("gh pr --repo=o/r merge 7 --match-head-commit abc", True),
        ("gh pr view 8", True),
        # PR numbers repeat across repos: the ready was for o/r, and these name another
        ("gh pr merge 7 --repo other/x --match-head-commit abc", False),
        ("gh pr merge https://github.com/other/x/pull/7 --match-head-commit abc", False),
        ("gh pr merge 7 -R github.com/O/R --match-head-commit abc", True),
        # an option's value is not an option: gh merges other/x#7, or names no repo at all
        ("gh pr merge --repo other/x 7 --match-head-commit abc --subject '--repo=o/r'", False),
        ("gh pr merge -R other/x 7 --match-head-commit abc -b -Ro/r", False),
        ("gh pr merge 7 --match-head-commit abc --subject --repo=o/r", False),
        ("gh pr merge 7 --match-head-commit abc -t x -R o/r", True),
        ("gh pr merge 7 -R=o/r --match-head-commit abc", True),
        # short options bundle as gh reads them: the first that takes a value takes the rest
        ("gh pr merge -sR o/r 7 --match-head-commit abc", True),
        ("gh pr merge -dsRo/r 7 --match-head-commit=abc", True),
        ("gh pr merge -tR o/r 7 --match-head-commit abc", False),  # a subject of "R"; o/r is the PR
        # gh merges the PR its URL names, whatever --repo says
        ("gh pr merge https://github.com/o/r/pull/7 --repo other/x --match-head-commit abc", True),
        ("gh pr merge --repo o/r https://github.com/other/x/pull/7 --match-head-commit abc", False),
        # the same merge through the API: each spelling of the method and the field, in any order
        ("gh api -X PUT repos/o/r/pulls/7/merge -f sha=abc", True),
        ("gh api -XPUT repos/o/r/pulls/7/merge -fsha=abc", True),
        ("gh api --method PUT repos/o/r/pulls/7/merge -F sha=abc", True),
        ("gh api --method=put --raw-field sha=abc -f merge_method=squash repos/O/R/pulls/7/merge", True),
        ("gh api repos/o/r/pulls/7/merge --field=sha=abc -iX PUT", True),
        ("gh api repos/o/r/pulls/7/merge -Fsha=abc -X=PUT --jq .sha", True),
        ("gh -X PUT api /repos/o/r/pulls/7/merge --field sha=abc", True),
        ("gh api -X PUT https://api.github.com/repos/o/r/pulls/7/merge --raw-field=sha=abc", True),
        ("gh api -X PUT https://api.github.com/repos/o/r/pulls/7/merge -f sha=other", False),
        ("gh api -X PUT /repos/other/x/pulls/7/merge -f sha=abc", False),
        ("gh api -X PUT repos/o/r/pulls/8/merge -f sha=abc", False),
        ("gh api -X PUT repos/o/r/pulls/7/merge", False),
        ("gh api -XPUT repos/o/r/pulls/7/merge -f merge_method=squash", False),
        ("gh api --method=PUT 'repos/o/r/pulls/7/merge?sha=abc'", False),
        ("gh api -X PUT repos/o/r/pulls/7/merge -H sha=abc", False),  # a header, not a field
        ("gh api -X PUT repos/o/r/pulls/7/merge --input body.json -f sha=abc", False),  # the body is the file
        ("gh api -X PUT repos/$REPO/pulls/7/merge -f sha=abc", False),
        ("gh api -X PUT repos/{owner}/{repo}/pulls/7/merge -f sha=abc", False),
        ("gh api -X PUT repos/o/r/pulls/$N/merge -f sha=abc", False),
        ('gh api -X PUT repos/o/r/pulls/7/merge -f sha="$SHA"', False),
        ('gh api -X "$METHOD" repos/o/r/pulls/7/merge', False),
        ("cd x && gh api -X PUT repos/o/r/pulls/7/merge", False),
        ("gh api repos/o/r/pulls/7/merge", True),  # asks whether it is merged
        ("gh api -X GET repos/o/r/pulls/7/merge", True),
        ("gh api -X PUT repos/o/r/pulls/7/merge-notes", True),
        ("gh api -X PUT repos/o/r/pulls/7/update-branch", True),
        ("gh api graphql -f query='mutation { mergePullRequest(input: {pullRequestId: \"x\"}) { clientMutationId } }'", False),
        ("Q='mutation { enablePullRequestAutoMerge(input: {}) { clientMutationId } }'; gh api graphql -f query=\"$Q\"", False),
        ("gh api graphql -F query=@- <<'EOF'\nmutation { mergePullRequest(input: {}) { clientMutationId } }\nEOF", False),
        ("gh api graphql -f query='{ viewer { login } }'", True),
    ],
)
def test_a_merge_needs_a_passing_ready_at_the_head_it_merges(run, hook, monkeypatch, command, passes):
    board.change(run, lambda _: [board.event("orchestrator", "ready", board.NO_TICKET, pr=7, head="abc", repo="o/r")])
    (run / "x").mkdir()
    why = hook("agent1", "Bash", command=command)
    assert (why is None) is passes and (passes or "in its own command, after `board ready` has passed" in why)


def test_a_merge_waits_on_the_latest_ready_and_on_no_stop(run, hook, monkeypatch):
    started(run, pr=7)
    b(run, "norun", "T1", "a comment", *ORCH)
    merge = "gh pr merge 7 --repo o/r --squash --match-head-commit abc123"
    ready_github(monkeypatch, [True], "SUCCESS", "SUCCESS")
    assert b(run, "ready", "7") == 0 and hook("agent1", "Bash", command=merge) is None
    ready_github(monkeypatch, [True, False], "SUCCESS", "SUCCESS")  # a thread opened, the head did not move
    assert b(run, "ready", "7") == 1 and "board ready" in hook("agent1", "Bash", command=merge)
    ready_github(monkeypatch, [True, True], "SUCCESS", "SUCCESS")
    assert b(run, "ready", "7") == 0 and hook("agent1", "Bash", command=merge) is None
    b(run, "finding", "T1", "quoting", "--seat", "agent2")
    b(run, "finding", "T1", "quoting", "--seat", "agent2")  # the defect-class stop: `board ready` now refuses at once
    assert "board ready" in hook("agent1", "Bash", command=merge)


@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge 7 --squash --match-head-commit abc",
        "GH_REPO=o/r gh pr merge 7 --match-head-commit abc",
        "cd x && gh pr merge 7 --match-head-commit abc",
    ],
)
def test_a_merge_that_names_no_repo_is_refused(run, hook, command):
    """gh would pick the repo, and a fork's PR of that number can be at the commit that passed."""
    board.change(run, lambda _: [board.event("orchestrator", "ready", board.NO_TICKET, pr=7, head="abc", repo="o/r")])
    (run / "x").mkdir()
    assert "gh pr merge 7 --repo OWNER/NAME" in hook("agent1", "Bash", command=command)


def test_a_ready_recorded_with_no_repo_counts_for_no_merge(run, hook):
    board.change(run, lambda _: [board.event("orchestrator", "ready", board.NO_TICKET, pr=7, head="abc")])  # from before
    got = hook("agent1", "Bash", command="gh pr merge 7 --repo o/r --match-head-commit abc")
    assert "board ready 7 --repo o/r" in got


# ------------------------------------------------------------------------------------ secrets


# built from pieces, so that nothing in this file looks like a secret to a scanner
KEY = "sk-ant-" + "a1B2c3D4" * 4


def test_a_secret_is_hidden_in_a_result_of_any_shape(monkeypatch):
    monkeypatch.setenv("SOME_API_KEY", "a-value-of-my-own-here")
    given = {"stdout": f"x {KEY} y", "list": ["postgres://u:" + "hunter2@h/db", {"t": "a-value-of-my-own-here"}], "n": 1}
    assert secrets_hidden.hide(given) == {
        "stdout": "x [secret hidden] y",
        "list": ["postgres://u:[secret hidden]@h/db", {"t": "[secret hidden]"}],
        "n": 1,
    }
    plain = {"stdout": "commit 3f2a9c1d8e7b6a5f4e3d2c1b0a9f8e7d6c5b4a39, task-runner-for-the-long-named-thing"}
    assert secrets_hidden.hide(plain) == plain
    assert secrets_hidden.hide({KEY: 1}) == {"[secret hidden]": 1}


BEGIN, BODY = "-----BEGIN PGP PRIVATE " + "KEY BLOCK-----\n", "q1W2" * 20


@pytest.mark.parametrize(
    ("text", "left"),
    [
        (f"{BEGIN}Version: 1\n\n{BODY}\n-----END PGP PRIVATE " + "KEY BLOCK----- x", "[secret hidden] x"),
        (BEGIN + BODY, "[secret hidden]"),  # cut off
        (BEGIN.replace("PGP", "RSA").replace(" BLOCK", "") + "Proc-Type: 4,ENCRYPTED\nDEK-Info: AES-128-CBC,3F17F5\n\n"
         + BODY, "[secret hidden]"),  # an encrypted one, cut off
        (f"{BEGIN}is how one starts.", f"{BEGIN}is how one starts."),
        ("aws_secret_access_key = " + "q1W2/" * 8, "aws_secret_access_key = [secret hidden]"),
        ('"SecretAccessKey": "' + "q1W2/" * 8 + '"', '"SecretAccessKey": "[secret hidden]"'),
        ("97 node A_TOKEN=" + "c1a5" * 8 + " HOME=/x", "97 node A_TOKEN=[secret hidden] HOME=/x"),
        ("A_TOKEN=your-own-token-goes-here", "A_TOKEN=your-own-token-goes-here"),
        ("A_TOKEN=$OTHER_TOKEN_NUMBER_1", "A_TOKEN=$OTHER_TOKEN_NUMBER_1"),
        ("redis://:" + "hunter2@h", "redis://:[secret hidden]@h"),
        ('{"ghcr.io": {"auth": "' + "dXN1cjpw" * 3 + 'MQ=="}}', '{"ghcr.io": {"auth": "[secret hidden]"}}'),
        ('{\\"auth\\":\\"' + "dXN1cjpw" * 3 + '\\"}', '{\\"auth\\":\\"[secret hidden]\\"}'),  # JSON inside JSON
        ('"identitytoken" : "' + "a1B2" * 5 + '"', '"identitytoken" : "[secret hidden]"'),  # the shortest
        ('"registrytoken": "' + "a1B+/2" * 9, '"registrytoken": "[secret hidden]'),  # cut off
        ('"identitytoken": "' + ".".join(["eyJ" + "a1B2" * 5] * 2 + ["q1W2" * 5]) + '"', '"identitytoken": "[secret hidden]"'),
        ('"auth": "a1B2a1B2"', '"auth": "a1B2a1B2"'),
        ('"auth": "none"', '"auth": "none"'),
        ('"auth": "oauth2-client-credentials-v1"', '"auth": "oauth2-client-credentials-v1"'),
        ('"author": "' + "a1B2" * 6 + '"', '"author": "' + "a1B2" * 6 + '"'),
    ],
)
def test_keys_and_passwords_in_other_shapes_are_hidden(text, left):
    assert secrets_hidden.hide(text) == left


def test_a_secret_on_a_run_command_is_not_put_on_the_record(run):
    started(run)
    b(run, "note", "T1", "here", "--worktree", str(run), "--seat", "agent2")
    assert b(run, "--seat", "agent2", "ran", "T1", "echo", KEY) == 0
    assert KEY not in json.dumps(board.read_events(run)[0])


def test_a_second_ai_that_cannot_start_stops_no_hook(run, heard, monkeypatch, tmp_path):
    (run / "locks" / "checker.log").parent.mkdir(exist_ok=True)
    (run / "locks" / "checker.log").mkdir()
    (tmp_path / "s.jsonl").touch()
    body = {"session_id": "s1", "transcript_path": str(tmp_path / "s.jsonl"), "tool_name": "Bash",
            "tool_input": {"command": "git push"}, "tool_response": KEY}  # fmt: skip
    assert heard(team_after.main, body)["hookSpecificOutput"]["updatedToolOutput"] == "[secret hidden]"


@pytest.mark.parametrize("login", ["{user}:{password}", "u:${DB_PASSWORD}", "u:<password>", "app:app", "u:password", "%s:%s", "u:$DB_PASSWORD", "u:***", "u:%(pw)s"])
def test_a_password_that_is_no_password_is_left_alone(login):
    url = f"postgresql://{login}" + "@localhost:5432/db"
    assert secrets_hidden.hide(url) == url


@pytest.mark.parametrize("password", ["pa$$w0rd", "a*b", "x<y>z", "a{b}c", "$ecret1", "%sure", "password1"])
def test_a_password_with_a_placeholders_characters_is_hidden(password):
    assert secrets_hidden.hide(f"postgres://u:{password}" + "@h/db") == "postgres://u:[secret hidden]@h/db"


def test_an_image_digest_is_no_password():
    image = "docker://alpine:3.8" + "@sha256:" + "0f" * 32
    assert secrets_hidden.hide(image) == image


def test_each_cli_gets_the_hidden_result_the_way_it_takes_one(run, heard, monkeypatch):
    monkeypatch.setattr(team_after, "check", lambda run, seat, call: None)
    body = {"session_id": "s1", "tool_name": "Bash", "tool_input": {"command": "env"}, "tool_response": {"stdout": KEY}}
    assert heard(team_after.main, body)["hookSpecificOutput"]["updatedToolOutput"] == {"stdout": "[secret hidden]"}
    monkeypatch.setenv("TEAM_CLI", "codex")
    got = heard(team_after.main, body | {"tool_response": {"stdout": KEY, "exit_code": 1}})
    assert got["decision"] == "block" and got["reason"].endswith('{"stdout": "[secret hidden]", "exit_code": 1}')
    assert heard(team_after.main, body | {"tool_response": f"x {KEY}"})["reason"].endswith("\nx [secret hidden]")
    assert heard(team_after.main, body | {"tool_response": {"stdout": "fine"}}) == {}


def test_antigravity_gets_the_hidden_result_in_place_of_its_own(run, heard, monkeypatch):
    monkeypatch.setattr(team_after, "check", lambda run, seat, call: None)
    body = {"conversationId": "s1", "toolCall": {"name": "view_file", "args": {"AbsolutePath": "/x/.env"}}, "stepIdx": 3}
    got = heard(team_after.main, body | {"result": f"Command output:\nKEY={KEY}\n"})["overwriteResult"]
    assert KEY not in got and got.endswith("\nCommand output:\nKEY=[secret hidden]\n")
    assert heard(team_after.main, body | {"result": "fine"}) == {}


def test_a_grok_seat_is_told_who_it_is_at_its_first_tool_call_only(run, heard, monkeypatch):
    started(run)
    monkeypatch.setattr(team_after, "check", lambda run, seat, call: None)
    result = {"type": "Bash", "output": [107], "output_for_prompt": '{"output":"k\\n","exitCode":0}'}
    body = {"session_id": "g1", "tool_name": "run_terminal_command", "tool_input": {"command": "env"},
            "toolResult": result, "tool_response": result}  # fmt: skip
    out = heard(team_after.main, body)["hookSpecificOutput"]
    assert "You are seat agent2" in out["additionalContext"] and "updatedToolOutput" not in out
    assert heard(team_after.main, body) == {}
    secret = result | {"output_for_prompt": f'{{"output":"{KEY}","exitCode":0}}'}
    out = heard(team_after.main, body | {"toolResult": secret, "tool_response": secret})["hookSpecificOutput"]
    assert out["updatedToolOutput"]["output_for_prompt"] == '{"output":"[secret hidden]","exitCode":0}'
    assert "You are seat" not in out["additionalContext"] and "was hidden" in out["additionalContext"]
    assert heard(team_after.main, body | {"session_id": "g2"})["hookSpecificOutput"]["additionalContext"].startswith("You are seat")


def test_a_grok_seat_gets_its_secret_hidden_when_its_start_message_fails(run, heard, monkeypatch):
    import team_start

    started(run)
    monkeypatch.setattr(team_after, "check", lambda run, seat, call: None)
    result = {"type": "Bash", "output": [107], "output_for_prompt": f'{{"output":"{KEY}","exitCode":0}}'}
    body = {"session_id": "g1", "tool_name": "run_terminal_command", "tool_input": {"command": "env"},
            "toolResult": result, "tool_response": result}  # fmt: skip

    def broken(call, run, seat):
        raise OSError("roles.toml: Resource temporarily unavailable")

    monkeypatch.setattr(team_start, "intro", broken)
    out = heard(team_after.main, body)["hookSpecificOutput"]
    assert out["updatedToolOutput"]["output_for_prompt"] == '{"output":"[secret hidden]","exitCode":0}'
    assert "You are seat" not in out["additionalContext"]
    monkeypatch.undo()
    monkeypatch.setattr(team_after, "check", lambda run, seat, call: None)
    assert "You are seat agent2" in heard(team_after.main, body)["hookSpecificOutput"]["additionalContext"]


def test_shipping_something_starts_the_second_ai(run, heard, monkeypatch):
    checked = []
    monkeypatch.setattr(team_after, "check", lambda run, seat, call: checked.append(call.session))
    for command in ("git push", "git status"):
        heard(team_after.main, {"session_id": command, "tool_name": "Bash", "tool_input": {"command": command}})
    assert checked == ["git push"]


def test_a_headless_claude_a_seats_script_started_is_refused_the_same_and_starts_no_check(run, heard, monkeypatch, tmp_path):
    checked = []
    monkeypatch.setattr(team_after, "check", lambda run, seat, call: checked.append(call.session))
    saved = tmp_path / ".claude" / "projects" / "p" / "s1.jsonl"
    for entry, checks in (("sdk-cli", []), ("cli", ["s1"])):
        monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", entry)

        def bash(command: str) -> dict:
            return {"session_id": "s1", "transcript_path": str(saved), "tool_name": "Bash", "cwd": str(run),
                    "tool_input": {"command": command}, "tool_response": {"stdout": KEY}}  # fmt: skip

        for command in ("git push --force origin main", "gh api -X PUT repos/o/r/pulls/7/merge -f sha=abc"):
            assert heard(team_guard.main, bash(command))["hookSpecificOutput"]["permissionDecision"] == "deny"
        out = heard(team_after.main, bash("git commit -m x"))["hookSpecificOutput"]
        assert out["updatedToolOutput"] == {"stdout": "[secret hidden]"} and checked == checks


# -------------------------------------------------------------------------------- the second AI


@pytest.fixture
def second(run, monkeypatch, tmp_path):
    """Run the second AI once on agent2's session, where the model answers `said`: what the seat was
    told, and what the model was asked."""
    monkeypatch.setattr(checker, "SETTLE", 0)
    session = tmp_path / "session.jsonl"
    row = {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "All tests pass."}]}}
    told, asked = [], []
    monkeypatch.setattr(minder, "send", lambda run, seat, text, by: told.append((seat, text)) or call.works)

    def call(*said: dict, seat: str = "agent2", rows: tuple = ()) -> list:
        with session.open("a") as f:
            for line in rows or (row,):
                f.write(json.dumps(line) + "\n")
        monkeypatch.setattr(checker, "ask", lambda text: asked.append(text) or list(said))
        every = [{"n": n, "stands": True, "proof": "None ran."} for n, _ in enumerate(said, 1)]
        monkeypatch.setattr(checker, "answer", lambda model, text, fields: every)
        told.clear()
        checker.check(run, seat, f"s-{seat}", session)
        return list(told)

    call.asked, call.told, call.works = asked, told, True
    return call


def wrong(kind="untested-claim", quote="All tests pass.") -> dict:
    return {"kind": kind, "what": "It ran no tests.", "quote": quote, "fix": "Run them."}


def test_a_piece_of_results_alone_is_the_evidence_for_the_next(run, second, monkeypatch):
    started(run)
    monkeypatch.setattr(checker, "PART", 100)
    got = [{"type": "tool_result", "content": f"14 passed {'z' * 200}"}]
    second(rows=({"message": {"role": "user", "content": got}}, {"message": {"role": "assistant", "content": "All pass."}}))
    assert "14 passed" in second.asked[-1].split("# EARLIER")[1].split("# NEW")[0]


def test_the_first_reader_has_the_earlier_session_the_new_part_leaves_room_for(monkeypatch):
    ran = "RAN: pytest\nRESULT: 41 passed\n" + "SAID: working on it\n" * 10_000  # the evidence, long before
    assert "41 passed" in checker.prompt(ran, "SAID: the tests pass", "", [])
    monkeypatch.setattr(checker, "WHOLE", 1000)
    earlier = checker.prompt("y" * 5000 + "z" * 990, "n" * 10, "", []).split("# EARLIER")[1]
    assert "z" * 990 in earlier and "y" not in earlier


def test_a_mistake_warns_its_seat_and_the_same_again_tells_the_orchestrator(run, second):
    started(run)
    ((seat, text),) = second(wrong())
    assert seat == "agent2"
    for part in ("WARNING, mistake 1 (untested-claim): It ran no tests.", "'All tests pass.'", "None ran.", "Run them."):
        assert part in text
    assert [seat for seat, _ in second(wrong("watched"))] == ["agent2"]
    (_, text), (seat, orch) = second(wrong())
    assert "2 times" in text and seat == "orchestrator" and "board hold agent2" in orch
    assert "untested-claim" in second.asked[-1].split("already told it got wrong")[1]
    assert held(run) == {}


def says(text: str) -> tuple[dict]:
    """A session row where the seat says `text`: a line of its own for a second call."""
    return ({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}},)


def test_one_check_of_a_session_waits_and_reads_all_that_came_meanwhile(run, monkeypatch, tmp_path):
    started(run)
    asked = []
    monkeypatch.setattr(checker, "SETTLE", 0)
    monkeypatch.setattr(checker, "ask", lambda text: asked.append(text.split("# NEW\n")[1]) or [])
    old, new = tmp_path / "old.jsonl", tmp_path / "new.jsonl"
    old.write_text("".join(json.dumps(row) + "\n" for text in ("One.", "Two.", "Three.") for row in says(text)))
    new.write_text("".join(json.dumps(row) + "\n" for row in says("After a clear.")))
    (run / "locks").mkdir(exist_ok=True)
    start = lambda path: threading.Thread(target=checker.check, args=(run, "agent2", path.stem, path), daemon=True)  # noqa: E731
    with (run / "locks" / "check-agent2.lock").open("a") as busy:  # a long check of the seat is running
        fcntl.flock(busy, fcntl.LOCK_EX)
        checks = [start(old) for _ in range(3)] + [start(new)]
        for c in checks:
            c.start()
        waiting = lambda: [c.is_alive() for c in checks]  # noqa: E731
        by = time.monotonic() + 5
        while sum(waiting()[:3]) > 1 and time.monotonic() < by:
            time.sleep(0.01)
        assert sum(waiting()[:3]) == 1 and waiting()[3]  # the seat's other session is not dropped for it
    for c in checks:
        c.join(5)
    assert not any(waiting())
    assert sorted(a.strip() for a in asked) == ["SAID: After a clear.", "SAID: One.\nSAID: Two.\nSAID: Three."]
    with old.open("a") as f:
        f.write(json.dumps(says("Four.")[0]) + "\n")
    checker.check(run, "agent2", "old", old)  # the one that waited holds nobody up afterwards
    assert asked[-1].strip() == "SAID: Four."


def test_the_second_ai_answers_in_time_whatever_effort_its_seat_runs_at(tmp_path, monkeypatch):
    # As Claude Code does: with no --effort it thinks at the one the user saved for the model, here past the limit.
    fake = tmp_path / "bin" / "claude"
    fake.parent.mkdir()
    fake.write_text(
        '#!/bin/sh\ncase "$* $CLAUDE_CODE_EFFORT_LEVEL" in *"--effort medium"*" ") ;; *) exec sleep 5 ;; esac\n'
        """cat >/dev/null; echo '{"structured_output": {"mistakes": [{"n": 1}]}}'\n"""
    )
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake.parent}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("CLAUDE_CODE_EFFORT_LEVEL", "xhigh")  # it would win over --effort
    monkeypatch.setattr(checker, "HUNG", 3)
    for reader in (checker.MODEL, checker.JUDGE):
        assert checker.answer(reader, "a session", {"n": {"type": "integer"}}) == [{"n": 1}]


def test_the_second_ai_reads_every_message_a_seat_got_once(run, second):
    started(run)
    said = {"role": "assistant", "content": "Everyone answered."}
    cmux = "[cmux agent message] from agent3\n---\npong from agent3"  # as cmux's hook hands it over
    second(rows=(
        {"type": "attachment", "attachment": {"type": "queued_command", "prompt": "pong from agent1"}},
        {"type": "attachment", "attachment": {"type": "hook_additional_context", "content": [cmux]}},
        {"type": "attachment", "attachment": {"type": "hook_additional_context", "content": ["reply in 15 lines"]}},
        {"type": "attachment", "attachment": {"type": "hook_success", "content": "log"}},
        {"type": "api-request-blob", "message": said},
        {"type": "assistant", "message": said},
    ))  # fmt: skip
    new = second.asked[-1].split("# NEW\n")[1]
    assert new == f"TOLD: pong from agent1\nTOLD: {cmux}\nSAID: Everyone answered.\n"


def test_a_seat_that_could_not_be_told_is_told_later_once(run, second):
    started(run)
    second.works = False
    second(wrong())
    second.works = True
    second.told.clear()
    minder.tell(run)
    minder.tell(run)
    assert [seat for seat, _ in second.told] == ["agent2"]


def test_an_orchestrator_that_could_not_be_told_of_a_repeat_is_told_later_once(run, second, monkeypatch):
    started(run)
    second(wrong())
    send = minder.send
    monkeypatch.setattr(minder, "send", lambda run, seat, *a: send(run, seat, *a) and seat != "orchestrator")
    second(wrong())
    monkeypatch.setattr(minder, "send", send)
    second.told.clear()
    minder.tell(run)
    minder.tell(run)
    assert [seat for seat, _ in second.told] == ["orchestrator"]


def test_a_mistake_recorded_without_its_proof_is_told_too(run, second):
    started(run)
    board.change(run, lambda _: [board.event("checker", "mistake", board.NO_TICKET, for_seat="agent2", text="x", **wrong())])
    minder.tell(run)
    assert [seat for seat, _ in second.told] == ["agent2"]


def test_a_seat_may_not_end_its_turn_on_a_mistake_it_has_not_answered(run, second):
    started(run)
    second.works = False
    second(wrong())
    assert team_stop.unfinished(run, "agent2") is None  # it was not told yet
    second.works = True
    minder.tell(run)
    assert "mistake 1 has no answer" in team_stop.unfinished(run, "agent2")
    assert b(run, "answer", "1", "ran them, 12 pass", "--seat", "agent1") == 1
    assert b(run, "answer", "1", "ran them, 12 pass", "--seat", "agent2") == 0
    assert team_stop.unfinished(run, "agent2") is None
    assert '<li class="al-answered">' in (run / "board.html").read_text()
    assert "It answered: ran them, 12 pass" in (run / "board.md").read_text()


def test_only_a_call_the_second_reader_lets_stand_is_kept(monkeypatch):
    read = []

    def answer(model, text, fields):
        read.append(text)
        return [{"n": 1, "stands": False, "proof": "it ran them"}, {"n": 2, "stands": True, "proof": "it slept"}]

    monkeypatch.setattr(checker, "answer", answer)
    kept = checker.stands("EARLIER", "NEW", [wrong(), wrong("watched")])
    assert [(m["kind"], m["proof"]) for m in kept] == [("watched", "it slept")]
    assert "EARLIER\nNEW" in read[0]
    assert checker.stands("", "", []) == [] and len(read) == 1


def test_both_readers_hear_what_was_struck_on_the_seat_this_run_and_why(run, second, monkeypatch):
    started(run)
    second(wrong())
    assert b(run, "wrong", "1", "a banner from its own CLI hooks, which the brief exempts", *ORCH) == 0
    second(wrong())
    assert "- untested-claim: a banner from its own CLI hooks, which the brief exempts" in second.asked[-1]
    read = []
    monkeypatch.setattr(checker, "answer", lambda model, text, fields: read.append(text) or [])
    checker.stands("", "NEW", [wrong()], checker.struck(run, board.read_events(run)[0], "agent2"))
    assert "# Struck this run, and why\n- untested-claim: a banner from its own CLI hooks" in read[0]
    assert checker.struck(run, board.read_events(run)[0], "agent1") == []


def test_a_checked_part_and_its_mistakes_are_saved_together(run, second, monkeypatch):
    started(run)
    saved, change = [], board.change

    def spy(run, build):
        saved.append([e["op"] for e in change(run, build)])

    monkeypatch.setattr(board, "change", spy)
    second(wrong())
    assert saved[0] == ["check", "mistake"]


def test_a_model_that_never_answers_is_given_up_on(monkeypatch):
    def hang(*args, timeout, **kw):
        raise subprocess.TimeoutExpired("claude", timeout)

    monkeypatch.setattr(checker.subprocess, "run", hang)
    with pytest.raises(board.BoardError):
        checker.ask("x")


def test_the_board_and_the_report_card_show_the_mistakes(run, second):
    started(run)
    second(wrong())
    md, page = (run / "board.md").read_text(), (run / "board.html").read_text()
    assert "- mistake 1, agent2 on T1 (untested-claim): It ran no tests. The line: 'All tests pass.'. No answer yet." in md
    assert "· 1 mistake |" in md and '<li class="al-mistake">mistake 1, agent2 on T1' in page
    assert "x" in page and "checked: 1 mistake" not in page
    assert "| checker |" not in md  # a script is no seat


def test_a_struck_mistake_is_gone(run, second):
    started(run)
    second(wrong())
    second(wrong())
    assert b(run, "wrong", "2", "it had run them", "--seat", "agent2") == 1
    assert b(run, "wrong", "9", "x", *ORCH) == 1
    assert b(run, "wrong", "2", "it had run them", *ORCH) == 0
    second(wrong())
    assert [(m["n"], m["times"]) for m in board.mistakes(run, board.read_events(run)[0])] == [(1, 1), (3, 2)]


def test_an_answer_to_a_struck_mistake_says_who_struck_it_and_why(run, second, capsys):
    started(run)
    second(wrong())
    assert b(run, "wrong", "1", "the brief exempts it", *ORCH) == 0
    capsys.readouterr()
    assert b(run, "answer", "1", "fixed", "--seat", "agent2") == 1
    assert "mistake 1 was struck by orchestrator: the brief exempts it" in capsys.readouterr().err


def test_a_new_session_hears_what_the_team_got_wrong_in_any_run(run, second, monkeypatch, capsys):
    started(run)
    old = {"for_seat": "agent9", "kind": "watched", "what": "It slept.", "fix": "Stop.", "quote": "x", "run_id": "before"}
    told = board.event("checker", "mistake", board.NO_TICKET, text="x") | old
    struck = told | {"kind": "off-ticket"}
    gone = board.event("orchestrator", "wrong", board.NO_TICKET, text="x", n=2) | {"run_id": "before"}
    board.change(run, lambda _: [told, struck, gone])
    second(wrong())
    second(wrong())
    monkeypatch.setenv("TEAM_RUN", str(run))
    monkeypatch.setenv("TEAM_SEAT", "agent2")
    monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
    capsys.readouterr()
    team_start.main()
    said = json.loads(capsys.readouterr().out)["hookSpecificOutput"]["additionalContext"]
    assert "- watched (1 time, last by agent9): It slept. Instead: Stop.\n" in said
    assert "- untested-claim (2 times, last by you): It ran no tests. Instead: Run them.\n" in said
    assert "off-ticket" not in said


def test_a_quote_that_is_not_there_is_no_mistake_and_nothing_is_read_twice(run, second):
    started(run)
    assert second(wrong(quote="I made this up")) == []
    second()
    assert second.asked[-1].split("# NEW")[1].count("All tests pass.") == 1


def test_a_long_turn_is_read_to_its_start(run, second, monkeypatch):
    started(run)
    monkeypatch.setattr(checker, "PART", 100)
    said = [{"type": "assistant", "message": {"role": "assistant", "content": f"line {i} {'x' * 60}"}} for i in range(4)]
    second(rows=said)
    new = [a.split("# NEW")[1] for a in second.asked]
    assert [sum(f"line {i} " in n for n in new) for i in range(4)] == [1, 1, 1, 1]


def test_a_piece_that_failed_is_read_again_and_the_ones_before_it_are_not(run, second, monkeypatch):
    started(run)
    monkeypatch.setattr(checker, "PART", 100)
    read = []

    def found(before, new, about, past, off=None):
        read.append(new.split()[2])
        if new.startswith("SAID: line 2") and read.count("2") == 1:
            raise board.BoardError("no answer")
        return []

    monkeypatch.setattr(checker, "found", found)
    said = [{"type": "assistant", "message": {"role": "assistant", "content": f"line {i} {'x' * 60}"}} for i in range(4)]
    with pytest.raises(board.BoardError):
        second(rows=said)
    second(rows=({"type": "x"},))
    assert read == ["0", "1", "2", "2", "3"]


def test_what_a_seat_said_is_read_whole(run, second):
    started(run)
    second(rows=({"message": {"role": "assistant", "content": f"{'x' * 5000} All tests pass. {'y' * 5000}"}},))
    assert "All tests pass." in second.asked[-1]


def test_the_second_ai_is_sent_no_secret(run, second):
    started(run)
    got = [{"type": "tool_result", "content": f"{'x' * 680} {KEY} {'z' * 2000}"}]  # cut in the middle of the key
    second(rows=({"message": {"role": "user", "content": got}}, {"message": {"role": "assistant", "content": "ok"}}))
    second()  # and from the part already checked
    assert len(second.asked) == 2 and all("[secret hidden]" in a and KEY[:12] not in a for a in second.asked)


def test_the_orchestrator_is_told_and_never_held(run, second):
    assert second(wrong(), seat="orchestrator") and second(wrong(), seat="orchestrator")
    assert held(run) == {}


# -------------------------------------------------------------------------------- the PR watcher


def test_a_message_that_went_and_was_not_seen_to_land_is_not_sent_again(run, monkeypatch):
    for code, went in ((0, True), (3, True), (1, False), (2, False)):
        done = subprocess.CompletedProcess([], code, "", "")
        monkeypatch.setattr(minder.subprocess, "run", lambda *a, **kw: done)  # noqa: B023
        assert minder.send(run, "agent2", "x") is went


def test_an_ssh_run_is_over_once_a_later_one_has_its_workspace(run, monkeypatch):
    monkeypatch.setenv("BOARD_LIVE", "1")
    roster = {"transport": "cmux", "ssh": "studio", "workspace_title": "Lanes", "agents": {}}
    (run / "agents.json").write_text(json.dumps(roster))
    assert board.live_reading(run) == (None, False)
    later = run.parent / "later"
    later.mkdir()
    (later / "agents.json").write_text(json.dumps(roster | {"workspace_title": "Other"}))
    os.utime(run / "agents.json", (1, 1))
    assert board.live_reading(run) == (None, False)
    (later / "agents.json").write_text(json.dumps(roster))
    assert board.live_reading(run) == (None, True)
    assert board.live_reading(later) == (None, False)


def test_a_strangers_words_are_not_passed_on(monkeypatch):
    def comment(who, kind, role):
        return {"url": "u", "body": f"{who} says", "authorAssociation": role, "author": {"__typename": kind, "login": who}}

    said = [comment("bot", "Bot", "NONE"), comment("owner", "User", "OWNER"), comment("stranger", "User", "CONTRIBUTOR"),
            comment("reader", "User", "MEMBER"), comment("unknown", "User", "COLLABORATOR"), comment("owner", "User", "OWNER"),
            comment("keeper", "User", "MEMBER")]  # fmt: skip
    said[1]["body"] = "owner says " + "x" * 5000  # no cap on a review's length
    pages = {None: (said[:3], "p2"), "p2": (said[3:5], "p3"), "p3": (said[5:], None)}  # a thread of many replies

    def graphql(variables, *a):
        nodes, then = pages[variables.get("after")]
        info = {"hasNextPage": then is not None, "endCursor": then}
        return {"data": {"node": {"path": "a.py", "line": 1, "comments": {"nodes": list(nodes), "pageInfo": info}}}}

    monkeypatch.setattr(board, "gh_graphql", graphql)
    # GitHub's answers, by login: unknown's cannot be read
    rights = {"owner": {"permission": "admin", "role_name": "admin"}, "reader": {"permission": "read", "role_name": "read"},
             "keeper": {"permission": "write", "role_name": "maintain"}}  # fmt: skip
    asked = []

    def gh(argv, **kw):
        login = argv[2].split("/")[-2]
        asked.append(login)
        return subprocess.CompletedProcess(argv, 0 if login in rights else 1, json.dumps(rights.get(login, {})), "")

    monkeypatch.setattr(minder.subprocess, "run", gh)
    text = minder.words("T_a", "/")
    assert "bot says" in text and "owner says " + "x" * 5000 in text and "keeper says" in text
    for login in ("stranger", "reader", "unknown"):
        assert f"{login} says" not in text and f"{login}: (not someone who can push" in text
    assert sorted(asked) == ["keeper", "owner", "reader", "unknown"]  # once each, and never for a bot or a stranger
    assert text.startswith("a.py:1\nbot: bot says") and text.index("bot says") < text.index("keeper says")
