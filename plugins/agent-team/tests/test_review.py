"""review: the one local review of a ticket's diff, driven through a fake `claude` first on PATH."""

from __future__ import annotations

import shutil
import subprocess
import stat
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import board
import review
from test_board_rules import on_master

FIXTURE = Path(__file__).parent / "fixtures" / "team-agents.json"
# Saves what it was given on stdin, as `claude -p` reads the prompt.
FAKE_CLAUDE = "#!/bin/sh\ncat > \"$FAKE_CLAUDE_ASKED\"\necho 'no defects'\n"


def test_the_reviewer_is_asked_to_end_on_a_one_line_count(tmp_path, monkeypatch):
    run, bindir, asked = tmp_path / "run", tmp_path / "bin", tmp_path / "asked"
    run.mkdir()
    bindir.mkdir()
    shutil.copy(FIXTURE, run / "agents.json")
    fake = bindir / "claude"
    fake.write_text(FAKE_CLAUDE)
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bindir}:{__import__('os').environ['PATH']}")
    monkeypatch.setenv("FAKE_CLAUDE_ASKED", str(asked))
    monkeypatch.setenv("BOARD_LIVE", "0")
    monkeypatch.setattr(board, "workdir", lambda t: str(tmp_path))
    monkeypatch.setattr(board, "git", lambda path, *a: "+x = 1\n")
    assert board.main(["--run", str(run), "--seat", "orchestrator", "add", "fix the page"]) == 0
    assert review.main(["--run", str(run), "--seat", "agent1", "T1"]) == 0
    prompt = asked.read_text()
    assert prompt.endswith("+x = 1\n")
    assert "End with one line, `N important, M nit`" in prompt
    assert (
        "Read only files needed to judge this diff from the repository at the working directory; "
        "never open data files, datasets, run folders, or anything outside that repository."
    ) in prompt


def test_the_reviewer_runs_outside_the_teams_hooks(tmp_path, monkeypatch):
    run = tmp_path / "run"
    run.mkdir()
    shutil.copy(FIXTURE, run / "agents.json")
    monkeypatch.setenv("BOARD_LIVE", "0")
    monkeypatch.setenv("TEAM_RUN", str(run))
    monkeypatch.setenv("TEAM_SEAT", "agent1")
    monkeypatch.setattr(board, "workdir", lambda t: str(tmp_path))
    monkeypatch.setattr(board, "git", lambda path, *a: "+x = 1\n")
    assert board.main(["--run", str(run), "--seat", "orchestrator", "add", "fix the page"]) == 0
    calls: list[tuple[list[str], dict]] = []
    ran = lambda argv, **kw: calls.append((argv, kw)) or subprocess.CompletedProcess(argv, 0)  # noqa: E731
    monkeypatch.setattr(review.subprocess, "run", ran)
    assert review.main(["--run", str(run), "--seat", "agent1", "T1"]) == 0
    argv, kw = calls[0]
    assert "TEAM_RUN" not in kw["env"] and "TEAM_SEAT" not in kw["env"]
    assert argv[argv.index("--tools") + 1] == "Read,Grep,Glob"  # no Bash, Edit, WebFetch or Agent
    assert "--strict-mcp-config" in argv
    assert "--restricted" in argv


def failing_reviewer(tmp_path, monkeypatch, said: str) -> tuple[Path, list[tuple[str, str]]]:
    """A run with T1 whose reviewer exits 1 saying `said` where a signed-out `claude -p` does, on
    stdout after a line on stderr, and the orchestrator's messages."""
    run, bindir = tmp_path / "run", tmp_path / "bin"
    run.mkdir(parents=True)
    bindir.mkdir()
    shutil.copy(FIXTURE, run / "agents.json")
    fake = bindir / "claude"
    fake.write_text(f"#!/bin/sh\ncat >/dev/null\necho 'proxied: your own login' >&2\necho \"{said}\"\nexit 1\n")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bindir}:{__import__('os').environ['PATH']}")
    monkeypatch.setenv("BOARD_LIVE", "0")
    monkeypatch.setattr(board, "workdir", lambda t: str(tmp_path))
    monkeypatch.setattr(board, "git", lambda path, *a: "+x = 1\n")
    told: list[tuple[str, str]] = []
    monkeypatch.delenv("TEAM_SEAT", raising=False)  # `--seat` alone names the seat
    monkeypatch.setattr(review.minder, "send", lambda run, to, text: told.append((to, text)) or True)
    assert board.main(["--run", str(run), "--seat", "orchestrator", "add", "fix the page"]) == 0
    return run, told


def notes(run: Path) -> list[dict]:
    return [e for e in board.read_events(run)[0] if e["op"] == "note" and e["id"] == "T1"]


def test_a_failed_reviewer_leaves_a_note_and_can_run_again(tmp_path, monkeypatch, capsys):
    run, told = failing_reviewer(tmp_path, monkeypatch, "You've hit your weekly limit")
    assert review.main(["--run", str(run), "--seat", "agent1", "T1"]) == 1
    [note] = notes(run)
    assert note["text"] == "local review failed: the reviewer exited 1: You've hit your weekly limit"
    assert not note.get("review")
    assert told == [("orchestrator", f"agent1: T1 {note['text']}")]
    assert "weekly limit" in capsys.readouterr().out  # the seat still sees it
    assert review.main(["--run", str(run), "--seat", "agent1", "T1"]) == 1
    assert "already" not in capsys.readouterr().err and len(notes(run)) == 2


def test_the_orchestrators_own_failed_review_is_not_sent_to_it(tmp_path, monkeypatch):
    run, told = failing_reviewer(tmp_path, monkeypatch, "You've hit your weekly limit")
    assert review.main(["--run", str(run), "--seat", "orchestrator", "T1"]) == 1
    assert len(notes(run)) == 1 and told == []  # it has the reviewer's words on its own screen


def test_a_failed_reviewers_note_hides_a_secret(tmp_path, monkeypatch):
    run, told = failing_reviewer(tmp_path, monkeypatch, "bad key sk-ant-" + "a1" * 15)
    assert review.main(["--run", str(run), "--seat", "agent1", "T1"]) == 1
    [note] = notes(run)
    assert "[secret hidden]" in note["text"] and "sk-ant-" not in note["text"]
    assert "sk-ant-" not in told[0][1]


def test_a_failed_review_is_recorded_whatever_the_option_order(tmp_path, monkeypatch):
    for n, argv in enumerate((["--seat", "agent1", "T1"], ["T1", "--seat", "agent1"])):
        run, told = failing_reviewer(tmp_path / str(n), monkeypatch, "You've hit your weekly limit")
        assert review.main(["--run", str(run), *argv]) == 1
        assert [e["by"] for e in notes(run)] == ["agent1"] and len(told) == 1


@pytest.mark.parametrize("argv", [
    ["--seat", "agent1", "T1"], ["T1", "--seat", "agent1"], ["T1", "--seat", "agent1", "--base", "origin/dev"],
    ["--base", "origin/dev", "--seat", "agent1", "T1"],
])  # fmt: skip
def test_the_review_reads_the_diff_against_the_repos_default_branch_unless_told(tmp_path, monkeypatch, argv):
    run, real, asked = tmp_path / "run", subprocess.run, []
    run.mkdir()
    shutil.copy(FIXTURE, run / "agents.json")
    monkeypatch.setenv("BOARD_LIVE", "0")
    repo = str(on_master(tmp_path))
    assert board.main(["--run", str(run), "--seat", "orchestrator", "add", "x", "--worktree", repo]) == 0

    def ran(cmd, **kw):
        if "claude" not in cmd:
            return real(cmd, **kw)
        asked.append(kw["input"])
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(review.subprocess, "run", ran)
    assert review.main(["--run", str(run), *argv]) == 0
    assert "app.py" in asked[0] and ("dev.py" in asked[0]) is ("--base" in argv)
