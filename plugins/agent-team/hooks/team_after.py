#!/usr/bin/env python3
"""team_after: the agent-team plugin's hook for a tool call that just ran.

It hides secrets in what the tool gave back before the model reads it (scripts/secrets_hidden.py), and it
starts the second AI (scripts/checker.py) after a command that ships something, unless a headless Claude
that a seat's script started ran it (calls.headless).

Claude Code, Grok, Antigravity and Pi take a changed result, Claude Code only that of a tool that worked:
what a failed command printed is not hidden. Codex takes only a message in its place, so it gets the
hidden result as one.

Grok passes on nothing a session's start hook says, so a Grok seat is told it here, at its first tool call.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import calls
import secrets_hidden


def check(run: Path, seat: str, call: calls.Call) -> None:
    """Start the second AI on the seat's session, without waiting for it."""
    if not call.transcript or not Path(call.transcript).is_file():
        return
    script = Path(__file__).resolve().parents[1] / "scripts" / "checker.py"
    argv = [sys.executable, str(script), "--run", str(run), "--seat", seat, "--session", call.session, call.transcript]
    env = {k: v for k, v in os.environ.items() if k != "BOARD_LOCK_WAIT"}  # the hook's own time limit
    try:
        (run / "locks").mkdir(exist_ok=True)
        with (run / "locks" / "checker.log").open("a") as log:
            subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=env, start_new_session=True)
    except OSError as e:  # the hook that asked has more to do
        print(f"the second AI did not start: {e}", file=sys.stderr)


def first_call(run: Path, session: str) -> bool:
    """Whether this is the first tool call of the session: true once, as the call marks it on disk."""
    try:
        (run / "locks").mkdir(exist_ok=True)
        (run / "locks" / f"told-{session}").touch(exist_ok=False)
    except OSError:  # FileExistsError: told already
        return False
    return True


def main() -> int:
    call = calls.read()
    run, seat = os.environ.get("TEAM_RUN"), os.environ.get("TEAM_SEAT")
    if call is None or not run or not seat:
        return 0
    if call.tool == "Bash" and not call.child:
        from team_guard import ships  # only here: it loads the board

        if ships(str(call.given.get("command") or "")):
            check(Path(run), seat, call)
    clean = secrets_hidden.hide(call.result)
    told = []
    if call.grok and call.session and first_call(Path(run), call.session):
        import team_start  # only here: it loads the board

        try:
            told.append(team_start.intro(call, run, seat))
        except Exception as e:  # the hidden result still goes out; the next call tells it
            (Path(run) / "locks" / f"told-{call.session}").unlink(missing_ok=True)
            print(f"team_after: {seat} was not told who it is: {e}", file=sys.stderr)
    if clean == call.result and not told:
        return 0
    note = "A secret in this result was hidden from you. Don't print it again; read it inside the script that needs it."
    if os.environ.get("TEAM_CLI") == "codex":
        whole = clean if isinstance(clean, str) else json.dumps(clean, ensure_ascii=False)  # its exit code too
        return calls.answer({"decision": "block", "reason": f"{note}\n{whole}"})
    if call.agy:  # it takes text in place of the result, and no other note
        return calls.answer({"overwriteResult": f"{note}\n{clean}"})
    out: dict[str, object] = {"hookEventName": "PostToolUse"}
    if clean != call.result:
        out |= {"updatedToolOutput": clean}
        told.append(note)
    out["additionalContext"] = "\n\n".join(told)
    return calls.answer({"hookSpecificOutput": out})


if __name__ == "__main__":
    sys.exit(main())
