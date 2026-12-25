#!/usr/bin/env python3
"""team_guard: the agent-team plugin's PreToolUse hook. It acts only inside a team run, a session
whose environment has TEAM_RUN (the launchers export it in every seat, the orchestrator's too).

There it refuses:
  - the Agent, Task and Workflow tools: the team is the network, so a seat starts no subagents;
  - the AskUserQuestion tool: team messages typed into the pane overwrite its answer;
  - a Bash command that starts a headless agent CLI (`claude -p`, `codex exec`, `cursor-agent -p`,
    `grok -p`, `gemini -p`, `pi -p`): the one local review per ticket runs through
    scripts/review.py, which this check lets pass. It reads the command line (shell_commands.py),
    so a script file that starts one is not seen;
  - a `git push` from a branch whose ticket is held by the defect-class stop (`board.py finding`),
    until the orchestrator records `board.py ruling <id> redesign`;
  - `gh pr merge` of a PR whose last `board ready` at the commit the command merges (in the repo the
    command names, when it names one) did not pass, or whose ticket is stopped or held by a regression
    audit since, and the same merge through `gh api` (a PUT on repos/OWNER/NAME/pulls/N/merge); a merge
    through `gh api graphql`, which names no PR this check can read;
  - deleting a folder that is not in a git worktree or the seat's scratch root (`<run>/scratch/<seat>/`),
    a main checkout's included, or one named by a variable this check cannot read; a forced push to main or master, or deleting it; writing over a disk; reading a private key;
  - searching the home folder, one above it or one right in it that is no repo, and, with `grep -r` or
    `find`, a checkout that has worktrees in it: every copy of every file is read, and the machine crawls;
  - `board` or `team` run through a shell variable this check cannot read (it reads one that the command's
    opening lines set to a literal: shell_commands.settled), and a shell write to
    logbook.md, whose lines `team log` writes;
  - in the orchestrator's seat, a whole diff: `gh pr diff`, `git diff` or `git show` of a commit,
    unless it carries --stat, --shortstat, --numstat, --name-only, --name-status, --quiet, -s or
    --no-patch, or names one path after `--`.
    The orchestrator approves on the For-approval block, the diff stat and review.py's count;
  - the CLI's own browser tools (mcp__claude-in-chrome__*): seats share cmux's browser;
  - `gh run watch` in any seat: the PR queue says when CI is done; and assigning TEAM_RUN while it
    is set, as `board` and `team` already read it;
  - everything a held seat could ship (scripts/holds.py): an edit, a commit, a push, a PR opened or
    merged, a ticket assigned. A seat is held until it has opened the skills for its ticket in this
    session, which this hook sees it do, and while the orchestrator or the person has it stopped.

Anything else, and anything outside a team run, passes. Every CLI a seat runs calls this hook;
calls.py reads the call and answers it. A board it cannot read lets the call pass: the board's own
commands still refuse the ticket.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from collections.abc import Iterator
from fnmatch import fnmatchcase
from itertools import count, takewhile
from pathlib import Path

import calls
import board
import holds
import pg
from lean import owner_home
from shell_commands import SHELLS, Command, Reader, Scope, expand, followed, program, shell_args, simple_commands

SUBAGENT_TOOLS = {"Agent", "Task", "Workflow"}
BROWSER_TOOLS_PREFIX = "mcp__claude-in-chrome__"  # the CLI's own browser: seats share cmux's
QUESTION_TOOLS = {"AskUserQuestion"}
EDIT_TOOLS = {"Edit", "MultiEdit", "Write", "NotebookEdit", "apply_patch"}
UNREADABLE = (board.BoardError, pg.PgError, OSError, ValueError)  # the board cannot be read
PRINT_FLAGS = {"-p", "--print"}
# CLI -> the arguments that make it headless
HEADLESS = {
    "claude": PRINT_FLAGS,
    "cursor-agent": PRINT_FLAGS,
    "grok": PRINT_FLAGS,
    "gemini": PRINT_FLAGS,
    "pi": PRINT_FLAGS,
    "codex": {"exec", "e"},
}


# git's options, before its verb, that take a value
GIT_VALUES = ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--attr-source")
GREPS, SEARCHES = {"grep", "egrep", "fgrep", "ugrep"}, {"rg", "ag", "fd"}  # with -r, and always
PATTERN = ("-e", "-f", "--regexp", "--file")  # their options that take what it looks for
# and those that take some other value (a count, a glob, a type), which differ: grep's -E and -T take none
VALUED = ("-m", "--max-count", "-A", "-B", "-C", "--context", "-d", "--include", "--exclude", "--exclude-dir")
RG_VALUED = (*VALUED, "-t", "--type", "-T", "--type-not", "-g", "--glob", "--iglob", "--max-depth", "-j",
             "--threads", "-M", "--max-columns", "-E", "--encoding", "--sort", "--sortr", "--type-add")  # fmt: skip
FD_VALUED = ("-C", "-e", "--extension", "-E", "--exclude", "-t", "--type", "-d", "--max-depth", "--min-depth",
             "--exact-depth", "-j", "--threads", "-S", "--size", "--changed-within", "--changed-before", "-c",
             "--color", "--base-directory", "--search-path", "--and", "-o", "--owner", "--format",
             "--max-results", "--batch-size", "--path-separator", "--ignore-file", "--max-buffer-time",
             "--changed-after", "--newer", "--older")  # fmt: skip
FD_EXEC = ("-x", "--exec", "-X", "--exec-batch")  # the command after them runs to its `;`
AG_VALUED = (*VALUED, "-G", "--file-search-regex", "--depth", "--ignore", "--ignore-dir")
# each search tool: its options that give what it looks for, and those that take some other value
SEARCH_OPTIONS = {"rg": (PATTERN, RG_VALUED), "fd": (("--search-path",), FD_VALUED), "ag": (("-g",), AG_VALUED)}
DISKS = tuple(f"/dev/{d}" for d in ("disk", "rdisk", "sd", "nvme", "vd", "hd", "xvd", "mmcblk", "mapper"))
# `gh pr merge`'s and `gh api`'s options that take a value, as gh's flag parser reads them: one list for
# both, since gh takes options before its verb too, and neither has a flag of the other's name that takes none
GH_VALUES = ("--repo", "--match-head-commit", "--body", "--body-file", "--subject", "--author-email",
             "--method", "--field", "--raw-field", "--header", "--input", "--jq", "--template", "--cache",
             "--hostname", "--preview")  # fmt: skip
GH_SHORT_VALUES = "RbFtAXfHqp"  # merge: -R repo, -b body, -F body file, -t subject, -A email; api: -X method, -F and -f field
MERGE_PATH = re.compile(r"(?:^|/)repos/(.*?)/?pulls/([^/?]*)/merge/?(?:\?.*)?$")  # after the API's address, if any
MERGE_MUTATIONS = ("mergePullRequest", "enablePullRequestAutoMerge")
AFTER_READY = "in its own command, after `board ready` has passed"  # the hook reads the board before the line runs
TEAM_CLIS = {"board", "team", "board.py", "team.py"}
VARIABLE = re.compile(r"\$\{?([A-Za-z_]\w*)\}?")  # $NAME or ${NAME}, the whole word


def headless(text: str) -> str | None:
    """The headless agent CLI `text` would start, as typed; None when it starts none."""
    for w, _ in simple_commands(text):
        name = Path(w[0]).name
        flags = HEADLESS.get(name)
        if flags is None:
            continue
        args = w[1:]
        if name == "codex":
            hit = bool(args) and args[0] in flags
        else:
            hit = any(a in flags or a.startswith("--print=") for a in args)
        if hit:
            return " ".join(w[:2])
    return None


def git(words: list[str]) -> tuple[list[str], list[str]]:
    """A git command line's words from its verb on, and the folders its `-C` options name."""
    rest, dirs = words[1:], []
    while rest and rest[0].startswith("-"):
        if rest[0] == "-C":
            dirs += rest[1:2]
        rest = rest[2:] if rest[0] in GIT_VALUES else rest[1:]
    return rest, dirs


def located(text: str, cwd: str) -> Iterator[tuple[list[str], Path]]:
    """Each command in `text` but `cd` and `pushd`, and the directory it runs in: `cwd`, moved by every
    one of those before it in the same shell (a subshell's `cd` ends with it). A `cd -` is not followed."""
    here: dict[Scope, Path] = {(): Path(cwd)}
    for w, scope in simple_commands(text):
        for n in range(1, len(scope) + 1):  # a subshell starts where the shell around it is
            here.setdefault(scope[:n], here[scope[: n - 1]])
        to = [a for a in w[1:] if a not in ("--", "-L", "-P")]
        if Path(w[0]).name not in ("cd", "pushd"):
            yield w, here[scope]
        elif not to:
            here[scope] = owner_home()
        elif to[0] != "-":
            here[scope] = place(to[0] or "$()", here[scope])  # a substitution's output is not known


def place(word: str, at: Path) -> Path:
    """The path a command's `word` names in the directory `at`, or the folder whose whole content it does."""
    path = at / expand(word)
    if ".." in path.parts:  # out of where a link leads, not of where it is
        path = path.resolve()
    if path.name in ("*", ".*"):
        path = path.parent.resolve()
    return path.resolve() if word.endswith("/") else path


def push_dirs(text: str, cwd: str) -> list[str]:
    """The directory each `git push` in `text` runs in, which its own `git -C` moves too."""
    out = []
    for w, at in located(text, cwd):
        rest, dirs = git(w) if Path(w[0]).name == "git" else ([], [])
        for d in dirs:
            at = place(d, at)
        if rest[:1] == ["push"]:
            out.append(str(at))
    return out


def secret(path: Path) -> bool:
    """Whether a file is a private key or the machine's own credentials."""
    home, real = owner_home().resolve(), path.resolve()
    key = real.parent == (home / ".ssh").resolve() and real.name.startswith("id_") and real.suffix != ".pub"
    held = (".ssh", ".aws", ".aws/credentials", ".claude/.env", ".claude/.credentials.json")  # a folder: all in it
    return key or real in ((home / f).resolve() for f in held)


def overwrites_main(args: list[str], at: Path) -> bool:
    """Whether `git push` with these arguments in `at` rewrites or deletes main or master."""
    short = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
    pruned = "--prune" in args  # deletes each remote branch a pattern names that has no local one
    forced = bool(set(short) & set("fd")) or any(a.startswith(("--force", "--delete", "--mirror")) for a in args)
    named = [a for a in args if not a.startswith("-")][1:]  # the first is the remote
    if (forced or pruned) and ({"--all", "--branches", "--mirror"} & set(args) or (pruned and not named)):
        return True  # with no refspec, a prune goes by the remote's configured ones
    refs = [r for r in named if forced or r.startswith(("+", ":")) or (pruned and "*" in r)]
    ends = {r.rpartition(":")[2].lstrip("+").removeprefix("refs/heads/") for r in refs}
    if ends & {"HEAD", "@"} or (forced and not named):
        ends |= current(at)
    return any(fnmatchcase(b, e) for e in ends for b in ("main", "master"))  # a pattern can take them in


def current(at: Path) -> set[str]:
    """The branch checked out in `at`, and the one a bare `git push` there goes to."""
    ask = ["for-each-ref", "--format=%(HEAD)%(refname:lstrip=2) %(push:lstrip=3)", "refs/heads"]
    r = subprocess.run(["git", "-C", str(at), *ask], capture_output=True, text=True, check=False)
    return {name for line in r.stdout.splitlines() if line.startswith("*") for name in line[1:].split()}


def deep(args: list[str]) -> bool:
    """Whether a command's options have it go through folders: -r or -R."""
    return any(a == "--recursive" or (a[:1] == "-" and a[1:2] != "-" and "r" in a.lower()) for a in args)


def starts(args: list[str]) -> list[str]:
    """The folders a `find` goes through."""
    args = [a for a in args if a not in ("-H", "-L", "-P", "--")]
    return list(takewhile(lambda a: not a.startswith(("-", "(", "!")), args)) or ["."]


def deleted(w: list[str]) -> list[str]:
    """What a command deletes whole folders of, as typed."""
    name, args = Path(w[0]).name, w[1:]
    if name == "rm" and deep(args):
        return [a for a in args if not a.startswith("-")]
    if name == "find" and ("-delete" in args or any(Path(a).name == "rm" for a in args)):
        return starts(args)
    if name == "git" and (words := git(w)[0])[:1] == ["clean"]:
        flags = [a.replace("--dry-run", "-n") for a in words if a.startswith("-")]
        dry = "n" in "".join(flags) and all(set(a[1:]) <= set("dfinqxX") for a in flags)  # none takes a value
        return [] if dry else [os.path.join(".", *git(w)[1], "")]  # each -C from the last, through a link
    return []


def in_worktree(path: Path) -> bool:
    """Whether `path` is a git worktree or something in one, or something in a clone inside one (never
    the clone itself or its `.git`). A main checkout is none: its `.git` is a folder."""
    real = path.parent.resolve() / path.name
    marks = (p / ".git" for p in (real, *real.parents))
    mark = next((m for m in marks if m.exists()), None)
    if mark is None or real == mark:
        return False
    clone = mark.parent
    return mark.is_file() or (clone in real.parents and mark not in real.parents and in_worktree(clone.parent))


def scratch_root() -> Path:
    """This seat's scratch root, `<run>/scratch/<seat>/`."""
    return Path(os.environ["TEAM_RUN"]).resolve() / "scratch" / os.environ.get("TEAM_SEAT", "orchestrator")


def in_scratch(path: Path) -> bool:
    """Whether `path` is inside this seat's scratch root, which it may clean."""
    root = scratch_root()
    real = path.parent.resolve() / path.name
    return real == root or root in real.parents


def spot(word: str, at: Path) -> Path:
    """The folder a search of `word` in `at` takes in: with a glob (`*`, `?`, `[`, `{`) in it, the
    folder above its first globbed part, all of which the shell may fill it in with."""
    path = place(word, at)
    for i, part in enumerate(path.parts):
        if any(c in part for c in "*?[{"):
            return Path(*path.parts[:i]).resolve()
    return path


def searched(w: list[str], at: Path) -> list[Path]:
    """The folders a command searches all of."""
    name, args = Path(w[0]).name, w[1:]
    if name == "find":
        return [] if "-maxdepth" in args else [spot(a, at) for a in starts(args)]
    if not (name in SEARCHES or (name in GREPS and deep(args))):
        return []
    if name == "fd":
        return fd_searched(args, at)
    given, valued = SEARCH_OPTIONS.get(name, (PATTERN, VALUED))
    words = [a for before, a in zip(["", *args], args) if not a.startswith("-") and before not in (*given, *valued)]
    if not {*given, "--files"} & set(args):
        words = words[1:]  # the first is what it looks for
    return [p for a in words if a and (p := spot(a, at)).exists()] if words else [at]


def fd_searched(args: list[str], at: Path) -> list[Path]:
    """The folders an fd command searches: read left to right as fd does, each option taking its value
    first, so a value is never taken for an option or for `--`. It searches from its last
    --base-directory, and only in each --search-path when it has one, else in each path after what it
    looks for."""
    bases, paths, words, i, ended = [], [], [], 0, False
    while i < len(args):
        a = args[i]
        if ended or a == "-" or not a.startswith("-"):
            words.append(a)
        elif a == "--":
            ended = True
        elif a in FD_EXEC:
            i = args.index(";", i + 1) if ";" in args[i + 1 :] else len(args)
        elif a.startswith("--") and "=" in a:
            option, _, value = a.partition("=")
            bases += [value] if option == "--base-directory" else []
            paths += [value] if option == "--search-path" else []
        elif a.startswith("--"):
            if a in FD_VALUED:
                value = args[i + 1] if i + 1 < len(args) else ""
                bases += [value] if a == "--base-directory" else []
                paths += [value] if a == "--search-path" else []
                i += 1
        else:  # short flags, left to right: the first that takes a value takes the rest (-tf), else the next word
            for k, c in enumerate(a[1:], 2):
                if f"-{c}" in FD_VALUED:
                    value = a[k:] or (args[i + 1] if i + 1 < len(args) else "")
                    bases += [value] if c == "C" else []
                    i += 0 if a[k:] else 1
                    break
        i += 1
    if bases:
        at = spot(bases[-1], at)
    if paths:
        return [spot(p, at) for p in paths]
    return [p for a in words[1:] if a and (p := spot(a, at)).exists()] if words[1:] else [at]


def too_wide(path: Path, copies: bool) -> bool:
    """Whether a search of all of `path` takes in far more than a repo; with `copies`, one that reads the
    worktrees in a checkout too."""
    path = path.resolve()
    # yours, and an agy seat's own (bin/lean), a mirror of yours made of links that a search follows
    for home in {owner_home().resolve(), Path.home().resolve()}:
        if home.is_relative_to(path) or (path.parent == home and path.is_dir() and not (path / ".git").exists()):
            return True
    trees = (".worktrees", ".claude/worktrees")
    return copies and any((path / d).is_dir() or path.match(d) for d in trees)


def never(text: str, cwd: str) -> str | None:
    """Why no seat may run a command line; None when one may."""
    for w, at in located(text, cwd):
        name, args = Path(w[0]).name, w[1:]
        for word in deleted(w):
            path = place(word, at)
            if not word or "$" in str(path):
                return "deleting a folder only a variable names is refused in a team run: type its path"
            if not in_worktree(path) and not in_scratch(path):
                return (
                    f"deleting {path} is refused in a team run: a seat deletes folders only in a git worktree"
                    f" or its scratch root {scratch_root()}. Put scratch output there next time"
                )
        for path in searched(w, at):
            if too_wide(path, False):
                return f"searching all of {path} is refused in a team run. Search your worktree, or a folder you name"
            if name not in SEARCHES and too_wide(path, True):
                return (
                    f"searching all of {path} is refused in a team run: it holds worktrees, so every copy is read:"
                    " use `rg` or `git grep`, which skip them"
                )
        if name == "git" and (words := git(w)[0])[:1] == ["push"]:
            repo = at
            for d in git(w)[1]:
                repo = place(d, repo)
            if overwrites_main(words[1:], repo):
                return "a forced push to the main branch is refused in a team run"
        onto = [a.removeprefix("of=") for a in args if name in (">", "tee") or a.startswith("of=")]
        if name == "cp":  # where it writes: the last word, or its target folder
            to = [a for a in args if not a.startswith("-")][-1:]
            onto = [v for b, a in zip(["", *args], args) for v in [a.partition("=")[2] if "=" in a else a]
                    if b in ("-t", "--target-directory") or a.startswith("--target-directory=")] or to
        if name.startswith("mkfs") or any(a.startswith(DISKS) for a in onto):
            return "writing over a disk is refused in a team run"
        if name not in ("ls", "stat", "ssh", "ssh-add", "ssh-keygen"):
            keyed = name in ("scp", "sftp")  # its `-i` names a key it signs in with
            for before, a in zip(["", *args], args):
                a = a.partition("=")[2] if a.startswith("--") else a  # --file=VALUE
                if a and not a.startswith("-") and not (keyed and before == "-i") and secret(place(a, at)):
                    return f"reading {place(a, at)} is refused in a team run"
    return None


def bypassed(text: str) -> str | None:
    """Why a command line goes around the team's own CLIs; None when it does not. This guard reads a
    command by its name, so it does not see `board` or `team` held in a variable it cannot read, and
    the logbook is written only by `team log`."""
    values: dict[str, str] = {}  # what each variable holds so far, in the order the commands run
    for w, _ in followed(text, (), count(), values):  # one at a time; past `env "$B"`, into `bash -c`
        run = w[:2] if Path(w[0]).name.startswith("python") else w[:1]  # or python3 $B
        for m in filter(None, map(VARIABLE.fullmatch, run)):
            if any(Path(expand(p)).name in TEAM_CLIS for p in values.get(m[1], os.environ.get(m[1], "")).split()):
                return "running `board` or `team` through a variable is refused: type `board` or `team` by name, as they are on PATH"
        if (w[0] == ">" or Path(w[0]).name == "tee") and any(Path(expand(a)).name == "logbook.md" for a in w[1:]):
            return "writing logbook.md from the shell is refused: use `team log` (team log SEAT EVENT DETAIL)"
    return None


STAT_FLAGS = ("--stat", "--shortstat", "--numstat", "--name-only", "--name-status")
NO_DIFF = {"--quiet", "-s", "--no-patch"}  # whole words: -S<text> is a search, which prints the diff
SETTERS = ("export", "declare", "typeset", "local", "readonly")


def sets_run(text: str) -> bool:
    """Whether a command in `text` assigns TEAM_RUN, judged by where the word sits: before the program
    it runs (after `env` too), or as an argument of export, declare and the like (after `builtin` too),
    in this shell or one it starts. An argument of any other program (`grep TEAM_RUN=`, a quoted
    string) and a heredoc body do not."""
    read: list[Command] = []
    Reader(text, read, count()).commands(())
    for words, _ in read:
        cmd = program(words)
        prefix = words[: len(words) - len(cmd)]
        while cmd[:1] == ["builtin"]:
            cmd = cmd[1:]
        setter = cmd[:1] and cmd[0] in SETTERS
        if any(w.startswith("TEAM_RUN=") for w in prefix + (cmd[1:] if setter else [])):
            return True
        nested = " ".join(cmd[1:]) if cmd[:1] == ["eval"] else ""
        if cmd and Path(cmd[0]).name in SHELLS:
            flags, rest = shell_args(cmd[1:])
            nested = rest[0] if "c" in flags and rest else ""
        if nested and sets_run(nested):
            return True
    return False


def orchestrator_reads(text: str) -> str | None:
    """Why `text` is refused for reading too much or repeating the run's setup; None when it is not."""
    if os.environ.get("TEAM_RUN") and sets_run(text):
        return f"TEAM_RUN is already set to {os.environ['TEAM_RUN']}; type `board` and `team` by name"
    for w, _ in simple_commands(text):
        name = Path(w[0]).name
        verb = no_repo(w[1:]) if name == "gh" else git(w)[0] if name == "git" else []
        if verb[:2] == ["run", "watch"] and name == "gh":
            return "`gh run watch` is refused in a team run: the PR queue tells you when CI is done"
        if os.environ.get("TEAM_SEAT") != "orchestrator":
            continue
        whole = (name == "gh" and verb[:2] == ["pr", "diff"]) or (name == "git" and verb[:1] in (["diff"], ["show"]))
        if not whole or any(a.startswith(STAT_FLAGS) or a in NO_DIFF for a in verb):
            continue
        if "--" in verb and len(verb) - verb.index("--") == 2:  # one named path
            continue
        named = [a for a in verb[1:] if not a.startswith("-")]
        # files at a rev and no commit: `rev:path` with both parts, never `:/message` (a commit)
        if verb[:1] == ["show"] and named and all(all(a.partition(":")[::2]) for a in named):
            continue
        return (
            f"`{name} {' '.join(verb[:2])}` is refused in the orchestrator's seat: the orchestrator approves on the "
            "For-approval block, the diff stat and review.py's count; read one flagged file with "
            "`-- <path>`, or add a review ticket for another seat"
        )
    return None


def no_repo(words: list[str]) -> list[str]:
    """A gh command's words without the repo it names, which may stand before its verb."""
    out, rest = [], list(words)
    while rest:
        word = rest.pop(0)
        if word in ("-R", "--repo"):
            rest = rest[1:]
        elif not word.startswith(("-R", "--repo=")):
            out.append(word)
    return out


def ships(text: str) -> bool:
    """Whether a command line commits, pushes, opens or merges a PR, or assigns a ticket."""
    for w, _ in simple_commands(text):
        name, rest = Path(w[0]).name, w[1:]
        if name == "git" and git(w)[0][:1] in (["commit"], ["push"]):
            return True
        if name == "gh" and no_repo(rest)[:2] == ["pr", "create"]:
            return True
        if any(Path(x).name in ("team", "team.py") for x in w[:2]) and "assign" in rest:  # or python3 team.py
            return True
    return bool(merges(text))


def saw(run: Path, seat: str, session: str, skills: list[str]) -> None:
    """Record the skills `seat` just opened, once a session each."""
    with board.locked(run):
        new = holds.unread(board.read_events(run)[0], seat, session, skills)
        rows = [
            board.event(seat, "read", board.NO_TICKET, skill=s, session=session, text=f"read {s}")
            for s in new
        ]
        if rows:
            board.store.store_for(run).append_events(rows)


def held(run: Path, seat: str, session: str) -> str | None:
    """Why `seat` may ship nothing now; None when it may."""
    events = board.read_events(run)[0]
    left = holds.unread(events, seat, session, board.wanted_skills(board.fold(events), seat))
    files = ", ".join(str(board.roles.SKILLS / s / "SKILL.md") for s in left)
    broke = None
    if left:
        broke = (
            f"read these in full (your read tool, cat, or a for loop over literal paths), "
            f"then carry on: {files}"
        )
    try:
        board.rule(run, seat, "skills", broke, events=events)
    except board.Refused as e:
        return str(e)
    stop = board.holds_now(run, events).get(seat, {}).get("stop")
    if stop is None:
        return None
    who = board.human.name() if seat == "orchestrator" else "the orchestrator"
    return f"{stop.get('text')} (stopped by {stop['by']}; {who} ends it with `board release {seat} \"<why>\"`)"


def merges(text: str) -> list[tuple[str, str, str | None]]:
    """The PR number, the commit and the repo of each merge in `text`, by `gh pr merge` or `gh api`: ""
    for a number or commit it does not name, and None for a repo it does not. `gh pr merge` names the
    repo (owner/name) in its PR's URL, else in -R/--repo; `gh api` in its path. A GraphQL merge names
    none of the three. Words are read once, as gh reads them: an option's value (a --subject of
    `--repo=o/r`, say) is not an option."""
    out = []
    for w, _ in simple_commands(text):
        if Path(w[0]).name != "gh":
            continue
        given, words, rest = [], [], list(w[1:])  # its options with a value, and its other words
        while rest:
            word = rest.pop(0)
            if word.startswith("--") and word != "--":  # --name, --name=value or --name value
                name, eq, value = word.partition("=")
                if name in GH_VALUES:
                    given.append((name, value if eq else rest.pop(0) if rest else ""))
            elif word.startswith("-") and len(word) > 1:  # short options bundled: -s, -sR o/r, -Ro/r, -R=o/r
                at = next((i for i, c in enumerate(word) if i and c in GH_SHORT_VALUES), 0)
                if at:
                    value = word[at + 1 :].removeprefix("=") or (rest.pop(0) if rest else "")
                    given.append((f"-{word[at]}", value))
            elif word != "--":
                words.append(word)
        if words[:2] == ["pr", "merge"]:
            out.append(pr_merge(given, words[2:]))
        elif words[:1] == ["api"] and (merge := api_merge(given, words[1:], text)):
            out.append(merge)
    return out


def pr_merge(given: list[tuple[str, str]], words: list[str]) -> tuple[str, str, str | None]:
    """The PR, the commit and the repo a `gh pr merge` names."""
    named = dict(given)  # the last of an option given twice, as gh reads it
    repo = [v for k, v in given if k in ("-R", "--repo")][-1:]
    pr = words[-1].rstrip("/").rpartition("/")[2] if words else ""
    urls = [w.partition("/pull/")[0] for w in words if "/pull/" in w]  # names its repo, whatever --repo says
    name = (urls or repo or [""])[-1]
    return pr, named.get("--match-head-commit", ""), "/".join(name.lower().split("/")[-2:]) or None  # past a HOST/


def api_merge(given: list[tuple[str, str]], words: list[str], text: str) -> tuple[str, str, str | None] | None:
    """The PR, the commit and the repo a `gh api` call merges; None when it merges none."""
    if [w.rpartition("/")[2] for w in words[:1]] == ["graphql"]:  # its query may be in a variable or a heredoc
        return ("", "", None) if any(m in text for m in MERGE_MUTATIONS) else None
    path = MERGE_PATH.search(words[0]) if words else None
    method = ([v for k, v in given if k in ("-X", "--method")] or [""])[-1]
    if not path or not (method.upper() == "PUT" or "$" in method):
        return None
    fields = [v for k, v in given if k in ("-f", "-F", "--field", "--raw-field")]
    shas = [v.partition("=")[2] for v in fields if v.startswith("sha=")]
    if any(k == "--input" for k, _ in given):  # the body is that file, and the fields go in the address
        shas = []
    repo = path[1].lower()  # one gh or the shell fills in names none: {owner}/{repo}, $REPO
    return path[2], shas[-1] if shas else "", None if not repo or set(repo) & set("${:") else repo


def not_ready(run: Path, text: str) -> str | None:
    """Why a merge in `text` is refused; None when there is none, or it passed. A merge must name its
    repo: gh would pick one from GH_REPO, `gh repo set-default` or a remote, which no reading of the
    line can be sure of, and a fork's PR of that number can be at the same commit."""
    for pr, head, repo in merges(text):
        n = pr if pr.isdigit() else "<n>"
        if not repo:
            return (
                f"merge refused: name the PR's repo, as `board ready {n}` prints it: "
                f"`gh pr merge {n} --repo OWNER/NAME --squash --match-head-commit <the head it prints>`, {AFTER_READY}"
            )
        if not pr.isdigit() or not board.was_ready(board.read_events(run)[0], pr, head, repo):
            return (
                f"merge refused: PR {n} of {repo} has not passed `board ready` at {head or 'a commit you name'}. Run `board ready "
                f"{n} --repo {repo}`, then the merge it prints, {AFTER_READY}"
            )
    return None


def stopped_branch(run: Path, cwd: str) -> str | None:
    """The board's refusal when the branch checked out in `cwd` belongs to a stopped ticket."""
    r = subprocess.run(
        ["git", "-C", cwd, "symbolic-ref", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    branch = r.stdout.strip()
    if r.returncode != 0 or not branch:
        return None
    for t in board.tickets_now(run).values():
        if t["branch"] == branch and t["stop"]:
            return board.stopped(t)
    return None


def main() -> int:
    call = calls.read()
    if call is None:
        return 0
    run, tool, session = os.environ["TEAM_RUN"], call.tool, call.session
    if tool in SUBAGENT_TOOLS:
        return calls.deny(
            call,
            f"{tool} is off in a team run: the team is the network. Hand the work to a seat "
            "through the orchestrator, or do it in this session.",
        )
    if tool.startswith(BROWSER_TOOLS_PREFIX):
        return calls.deny(
            call,
            "your CLI's own browser is refused in a team run: use cmux's browser (cmux browser --help),"
            " and wait for it if another seat has it",
        )
    if tool in QUESTION_TOOLS:
        return calls.deny(
            call,
            f"{tool} is off in a team run: team messages typed into this pane overwrite its answer. "
            "Ask in plain text, once, with your recommendation, and put the question on the board.",
        )
    text = str(call.given.get("command") or "") if tool == "Bash" else ""
    why = never(text, call.cwd)
    if tool in EDIT_TOOLS or tool == "Read":
        path = place(str(call.given.get("file_path") or ""), Path(call.cwd))
        why = f"opening {path} is refused in a team run" if secret(path) else None
    if tool in ("Grep", "Glob"):
        path = place(str(call.given.get("path") or call.given.get("file_path") or "."), Path(call.cwd))
        why = f"searching all of {path} is refused in a team run. Search your worktree" if too_wide(path, False) else None
        why = f"opening {path} is refused in a team run" if secret(path) else why
    if why:
        chief = os.environ.get("TEAM_SEAT", "orchestrator") == "orchestrator"
        return calls.deny(call, f"{why}. If the work needs it, ask {board.human.name() if chief else 'the orchestrator'}.")
    why = bypassed(text) or orchestrator_reads(text)
    if why:
        return calls.deny(call, why)
    seat = os.environ.get("TEAM_SEAT")
    os.environ.setdefault("BOARD_LOCK_WAIT", "10")  # inside the hook's own time limit
    if seat:
        try:
            skills = holds.opened(tool, call.given, call.cwd, located) if tool in ("Read", "Skill", "Bash") else []
            if skills:
                saw(Path(run), seat, session, skills)
            why = None
            if tool in EDIT_TOOLS or ships(text):
                why = held(Path(run), seat, session)
        except UNREADABLE:
            why = None
        if why:
            return calls.deny(call, f"you are held: {why}")
    if tool != "Bash":
        return 0
    cli = headless(text)
    if cli:
        return calls.deny(
            call,
            f"`{cli}` starts a headless agent, which a team run does not use. The one local "
            "review per ticket is `python3 <plugin>/scripts/review.py <ticket>`.",
        )
    why = None
    try:
        why = not_ready(Path(run), text)
        for where in push_dirs(text, call.cwd):
            held_by = stopped_branch(Path(run), where)
            why = why or (f"push refused: {held_by}" if held_by else None)
    except UNREADABLE:  # what it refused before that still is
        pass
    return calls.deny(call, why) if why else 0


if __name__ == "__main__":
    sys.exit(main())
