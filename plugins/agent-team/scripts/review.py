#!/usr/bin/env python3
"""review: the one local review of a ticket's diff before its first push, by Sonnet with no tool
that starts other agents.

  review.py [--run RUN_DIR] [--seat SEAT] TICKET [--base REF] [--again WHY]

It diffs the ticket's worktree against the merge base with --base (default: the ticket's base branch,
else the repo's default branch, board.default_base), records a `local review` note on the board, and
runs `claude -p --model sonnet` on the diff, outside the team's hooks (no TEAM_RUN or TEAM_SEAT), with only the tools that read files and no MCP server: the
diff is untrusted text, so the reviewer reads, and never runs a command or acts as the seat. The review prints to stdout. A ticket gets one local review: a
rebase does not call for another. When the code changed after the review, --again WHY runs one more
and records why. After that, CI and the review bots on GitHub review each push.

When the run's team.toml sets `review_command` (a shell command, written by the orchestrator), or
`review_commands` for the seat's CLI (`claude`, `codex`, ...), that command runs in the ticket's worktree in place of `claude -p`: a repo's pre-push hook can then get
the receipt its own review command writes. It is sent no diff (stdin is empty; it reads its own);
`--base` only feeds the empty-diff check. Its output goes to the seat, and the note and exit codes
below are the same.

The plugin's team hook refuses other headless agent CLIs in a team run; this script is the way
through for this one review. RUN_DIR defaults to env TEAM_RUN and SEAT to env TEAM_SEAT.
A review is recorded only when the reviewer exits 0, so a failed one can be run again; a failed one
leaves a `local review failed` note on the ticket and tells the orchestrator.
Exit 0 reviewed, 1 refused (already reviewed), 2 bad input, else the reviewer's own exit code.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import board
import minder
import secrets_hidden

MODEL = "sonnet"
TOOLS = "Read,Grep,Glob"  # the only tools it has: no shell, edit, web, agent or MCP tool
PROMPT = (
    "Review this diff before it is pushed. Report only real defects: bugs, regressions, missing "
    "negative cases, tests that prove nothing, unsafe actions. For each one give the file and "
    "line, what goes wrong and with which input, and name its defect class in a few words. Say "
    "plainly when you find nothing. Mark each one important or nit. End with one line, `N "
    "important, M nit`, with your counts. Do not start other agents. Read only files needed to judge "
    "this diff from the repository at the working directory; never open data files, datasets, run "
    "folders, or anything outside that repository. The diff:\n\n"
)


def review_command(run: Path, seat: str) -> str | None:
    """The run's own review command for `seat`: its CLI's, else the one for every CLI."""
    settings = board.team_settings(run)
    per_cli = settings.get("review_commands")
    row = board.roster(run).get(seat, {})
    first = (str(row.get("command") or "").split() or [str(row.get("cli") or "")])[0]
    own = per_cli.get(Path(first).name) if isinstance(per_cli, dict) else None
    for command in (own, settings.get("review_command")):
        if isinstance(command, str) and command.strip():
            return command
    return None


def failed(run: Path, seat: str, tid: str, code: int, said: str) -> None:
    """A failed reviewer (a usage limit, no login) as a note on the ticket, with no `review` flag so
    it can run again, and a message to the orchestrator, so it rules once for the run."""
    last = next((line.strip() for line in reversed(said.splitlines()) if line.strip()), "no message")
    text = secrets_hidden.hide(f"local review failed: the reviewer exited {code}: {last}")
    try:
        text = board.one_line(board.CONTROL.sub(" ", text)[:300], "note")
        board.change(run, lambda _: [board.event(seat, "note", tid, text=text)])
    except board.BoardError as e:
        print(f"review: the failure was not recorded: {e}", file=sys.stderr)
        return
    if seat != "orchestrator":
        minder.send(run, "orchestrator", f"{seat}: {tid} {text}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="review.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--run")
    p.add_argument("--seat")
    p.add_argument("ticket")
    p.add_argument("--base")
    p.add_argument(
        "--again", metavar="WHY", help="the code changed since the last review"
    )
    args = p.parse_args(argv)
    run_s = args.run or os.environ.get("TEAM_RUN")
    try:
        if not run_s:
            raise board.BoardError("which run? pass --run RUN_DIR or set TEAM_RUN")
        run = Path(run_s).expanduser().resolve()
        seat = board.seat_of(args, run)
        events, _ = board.read_events(run)
        t = board.ticket(board.fold(events), args.ticket)
        done = [e for e in events if e["id"] == t["id"] and e.get("review")]
        if done and not args.again:
            raise board.Refused(
                f"{t['id']} had its local review ({done[-1].get('ts')}); CI and the review bots "
                "take it from here. --again WHY only when the code changed since"
            )
        wt = board.workdir(t)
        if not wt:
            raise board.BoardError(f"{t['id']} has no worktree on this machine")
        base = board.default_base(wt, t) if args.base is None else args.base
        diff = board.git(wt, "diff", "--merge-base", base)
        if diff is None:
            raise board.BoardError(f"git could not diff {wt} against {base}")
        if not diff.strip():
            raise board.BoardError(f"{t['id']} has no changes against {base}")
        why = board.one_line(args.again, "why") if args.again else None
        command = review_command(run, seat)
        by = "the run's review_command" if command else MODEL
        text = f"local review by {by}" + (f", again: {why}" if why else "")
    except board.Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    except board.BoardError as e:
        print(f"review: {e}", file=sys.stderr)
        return 2
    try:
        if command:
            r = subprocess.run(
                command, shell=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, cwd=wt, check=False,
            )
        else:
            r = subprocess.run(
                # through your CLI API proxy, as every seat's claude goes (bin/proxied)
                [str(Path(__file__).resolve().parents[1] / "bin" / "proxied"), "claude", "-p",
                 "--model", MODEL, "--tools", TOOLS, "--strict-mcp-config", "--restricted"],
                input=PROMPT + diff,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                cwd=wt,
                env={k: v for k, v in os.environ.items() if k not in ("TEAM_RUN", "TEAM_SEAT")},
                check=False,
            )
    except OSError as e:
        print(f"review: the reviewer did not start ({e}); nothing recorded", file=sys.stderr)
        return 2
    # one stream, as Claude says why it stopped on stdout and other CLIs on stderr
    print(r.stdout or "", end="", flush=True)
    if r.returncode != 0:
        print(
            f"review: the reviewer exited {r.returncode}; nothing recorded, so run it again"
            + ("" if command else " (built-in review needs Claude Code 2.1.248 or later for --restricted)"),
            file=sys.stderr,
        )
        failed(run, seat, t["id"], r.returncode, r.stdout or "")
        return r.returncode
    try:
        board.change(
            run, lambda _: [board.event(seat, "note", t["id"], text=text, review=True)]
        )
    except board.BoardError as e:
        print(f"review: reviewed, but the board did not record it: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
