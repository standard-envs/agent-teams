"""review: the one local review of a ticket's diff, driven through a fake `claude` first on PATH."""

from __future__ import annotations

import shutil
import subprocess
import stat
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import board
import review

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
