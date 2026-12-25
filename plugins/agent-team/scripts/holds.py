"""holds: the rules a seat is held by until it fixes what it broke.

A hold is an event in the run's record, and so is the release that ends it. `skills` and `stop` hold
everything a seat could ship: the plugin's hook (hooks/team_guard.py) refuses its edits, commits,
pushes and PRs. The others refuse one board command until it would pass. A held seat can always read,
send messages and use the board.
"""

from __future__ import annotations

import filecmp
import os
import re
import subprocess
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import roles
from shell_commands import expand, simple_commands

READERS = {"cat", "bat", "nl", "less", "more", "sed"}  # commands that print a file
# each command of a shell line, with the folder it runs in
Located = Callable[[str, str], Iterable[tuple[list[str], Path]]]
# rule -> what the board says of a seat it holds
RULES = {
    "skills": "has not read its skills",
    "stop": "stopped",
    "own-pr": "its own PR needs work",
    "no-run": "no real run recorded",
    "running": "left a server running",
}


def open_holds(events: Iterable[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    """seat -> rule -> the hold event, for every hold in one run's events that no release ended."""
    held: dict[str, dict[str, dict[str, Any]]] = {}
    for e in events:
        rules = held.setdefault(str(e.get("for_seat")), {})
        if e["op"] == "hold" and isinstance(e.get("rule"), str) and e["rule"] in RULES:
            rules[str(e["rule"])] = e
        elif e["op"] == "release" and e.get("rule"):
            rules.pop(str(e["rule"]), None)
        elif e["op"] == "release":  # a person's or the orchestrator's: every hold
            rules.clear()
    return {seat: rules for seat, rules in held.items() if rules}


def unread(
    events: Iterable[dict[str, Any]], seat: str, session: str, wanted: list[str]
) -> list[str]:
    """The skills in `wanted` that `seat` has not opened in this session."""
    got = {
        e.get("skill")
        for e in events
        if e["op"] == "read" and e.get("by") == seat and e.get("session") == session
    }
    return [s for s in wanted if s not in got]


def opened(tool: str, given: dict[str, Any], cwd: str = "", located: Located | None = None) -> list[str]:
    """The skills a tool call opens: by name, or by the path of a file it reads, in `cwd`. A command
    that only names the path (`ls`, `test -f`) opens nothing, nor does one of a file that is not there.
    `located` gives each command of a shell line with the folder it runs in, after any `cd` before it.
    A file is a skill's when it holds that skill's text: a CLI's own copy of the plugin counts, and a
    repo's skill of the same name does not. A `for` loop over literal words reads each of them, and so
    does a brace list (`{a,b}/SKILL.md`)."""
    name = str(given.get("skill") or "").split(":")[-1] if tool == "Skill" else ""
    files = [(str(given.get("file_path") or ""), Path(cwd))] if tool == "Read" else []
    if tool == "Bash":
        line = str(given.get("command") or "")
        commands = located(line, cwd) if located else ((w, Path(cwd)) for w, _ in simple_commands(line))
        loops: dict[str, list[str]] = {}  # a `for` loop's variable -> the words it takes
        inside: list[str | None] = []  # each loop still open, innermost last: its variable, if a for-in
        for w, at in commands:
            if w[0] in ("for", "select", "while", "until"):  # every loop a `done` closes
                literal = w[0] == "for" and w[2:3] == ["in"]
                inside.append(w[1] if literal else None)
                if literal:
                    loops[w[1]] = w[3:]
            elif w[0] == "done" and inside and (var := inside.pop()):  # after it, the last word stays
                loops[var] = loops[var][-1:]
            elif Path(w[0]).name in READERS:
                files += [(h, at) for f in w[1:] for g in looped(f, loops) for h in braced(g)]
    paths = [at / expand(f) for f, at in files if f]
    return [
        s
        for s in roles.every()
        if Path(s).name == name
        or any(p.parts[-2:] == (Path(s).name, "SKILL.md") and same(p, roles.SKILLS / s / "SKILL.md") for p in paths)
    ]


def looped(word: str, loops: dict[str, list[str]]) -> list[str]:
    """`word` once for each combination of the words of the loops whose variables it names (nested
    loops), else as it is."""
    words = [word]
    for var, values in loops.items():
        named = re.compile(rf"\${re.escape(var)}\b|\$\{{{re.escape(var)}\}}")
        words = [named.sub(lambda _: v, w) for w in words for v in values] if named.search(word) else words
    return words


def braced(word: str) -> list[str]:
    """The words the shell makes of `word`'s brace lists: `{a,b}/x` is `a/x` and `b/x`."""
    m = re.search(r"(?<!\$)\{([^{}]*,[^{}]*)\}", word)
    if not m:
        return [word]
    return [w for item in m[1].split(",") for w in braced(word[: m.start()] + item + word[m.end() :])]


def same(a: Path, b: Path) -> bool:
    """Whether files `a` and `b` are there and hold the same bytes."""
    try:
        return filecmp.cmp(a, b, shallow=False)
    except OSError:
        return False


def output(argv: list[str]) -> str:
    """What a command prints; nothing when it cannot run."""
    try:
        return subprocess.run(argv, capture_output=True, text=True, check=False).stdout
    except OSError:
        return ""


def left_running(worktree: str, seat: str, run: Path) -> list[str]:
    """The servers `seat` left up in `worktree`, as "pid name": processes that listen on a port, work
    in that folder, and have the seat's TEAM_SEAT and TEAM_RUN. So a person's own server there never
    counts, nor do the tool servers a seat's CLI talks to over a pipe, nor the CLI itself."""
    above, pid = set(), str(os.getpid())
    while pid.isdigit() and pid not in above:
        above.add(pid)
        pid = output(["ps", "-o", "ppid=", "-p", pid]).strip()
    user = str(os.getuid())
    listening = output(["lsof", "-w", "-n", "-P", "-a", "-iTCP", "-sTCP:LISTEN", "-u", user, "-t"]).split()
    pids = [p for p in listening if p not in above]
    if not pids:
        return []
    root = Path(worktree).resolve()
    out = []
    pid = name = ""
    for line in output(["lsof", "-w", "-a", "-d", "cwd", "-p", ",".join(pids), "-Fpcn"]).splitlines():
        kind, value = line[:1], line[1:]
        if kind == "p":
            pid = value
        elif kind == "c":
            name = value
        elif kind == "n" and Path(value).is_relative_to(root) and started_by(pid, seat, run):
            out.append(f"{pid} {name}")
    return out


def started_by(pid: str, seat: str, run: Path) -> bool:
    """Whether process `pid` has `seat` and `run` in its environment."""
    env = output(["ps", "eww", "-o", "command=", "-p", pid])
    found = {k: v for k, v in re.findall(r"(?<!\S)(TEAM_SEAT|TEAM_RUN)=(.*?)(?=\s+\w+=|\s*$)", env)}
    return found.get("TEAM_SEAT") == seat and Path(found.get("TEAM_RUN", "")).resolve() == run.resolve()
