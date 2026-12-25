"""shell_commands: the simple commands a Bash command line runs, read in one pass.

Quoted text, comments, redirections, arithmetic and here-document bodies are not commands, except that
a file redirected from or to is one of its own: `<` or `>`, and the file. What is inside `$(...)`, backticks, `<(...)` or a subshell is, and so is text the line hands to a shell:
`bash -c '...'`, `eval '...'`, a here-document or a here-string. A wrapper (`env`, `timeout 60`,
`xargs`) is read as the command it starts.

Nothing is run, and a substitution's output reads as "". A variable that the text's opening lines set to a
literal reads as that value in the outer shell's commands (`settled`); any other stays as written.
So a script file's contents and what a pipe feeds a shell are not seen.
A `while` or `until` loop is also given as its keyword alone, so a reader can pair each `done`.
"""

from __future__ import annotations

import os
import re
from collections import Counter
from collections.abc import Iterator
from itertools import count, takewhile
from pathlib import Path

Scope = tuple[int, ...]  # the subshells a command runs in, outermost first; () is the shell itself
Command = tuple[list[str], Scope]

SHELLS = {"bash", "dash", "sh", "zsh"}
KEYWORDS = {"!", "{", "if", "then", "elif", "else", "while", "until", "do"}
LOOPS = ("while", "until")  # keywords that open a loop a `done` closes, as `for` and `select` do
ASSIGNED = re.compile(r"([A-Za-z_]\w*)=(.*)", re.DOTALL)  # NAME=value, as typed
# a command that starts the command in its arguments -> its options that take a value
WRAPPERS: dict[str, set[str]] = {
    "caffeinate": {"-t", "-w"},
    "command": set(),
    "env": {"-u", "--unset", "-C", "--chdir"},
    "exec": {"-a"},
    "nice": {"-n", "--adjustment"},
    "nohup": set(),
    "setsid": set(),
    "stdbuf": {"-i", "-o", "-e"},
    "sudo": {"-u", "--user", "-g", "--group", "-D", "--chdir"},
    "time": {"-f", "-o"},
    "timeout": {"-k", "--kill-after", "-s", "--signal"},
    "xargs": {"-a", "-d", "-E", "-I", "-L", "-n", "-P", "-s"},
}
WORD_ENDS = " \t\n;|&<>()"
REDIRECT = re.compile(r"<<<|<<-?|&>>?|>>|[<>]&|<>|>\||[<>]")
NAMED = re.compile(r"\$(?:\{([A-Za-z_]\w*)\}|([A-Za-z_]\w*)(?![\w:\[]))")  # ${NAME} or $NAME, not zsh's $NAME:h or $NAME[1]
LITERAL = re.compile(r"[^\s$*?\[{\\]+")  # a value the shell puts in as it is
# commands that set or unset the variables they name; `export` does when it is given a value
SETS = {"builtin", "declare", "function", "getopts", "let", "local", "mapfile", "read", "readarray", "readonly",
        "typeset", "unset", "vared"}  # fmt: skip
BACKTICKS = re.compile(r"`((?:\\.|[^`\\])*)`?", re.DOTALL)
ANSI_QUOTED = re.compile(r"\$'((?:\\.|[^'\\])*)'?", re.DOTALL)


def expand(word: str) -> str:
    """`word` as the shell expands it before reading a path: its variables (this process shares the
    seat's environment), then a leading `~`. One it cannot know stays as typed."""
    return os.path.expanduser(os.path.expandvars(word))



def simple_commands(text: str) -> list[Command]:
    """Each simple command in `text` as (words, scope), in the order the shell starts them, with
    leading assignments, wrappers and keywords dropped."""
    return list(followed(text, (), count()))


def filled(word: str, known: dict[str, str]) -> str:
    """`word` with each variable in `known` replaced by its value."""
    return NAMED.sub(lambda m: known.get(m[1] or m[2], m[0]), word)


def sets(words: list[str]) -> list[str]:
    """The variables a simple command may set, by the name each word starts with."""
    cmd = program(words)
    given, name = words[: len(words) - len(cmd)], cmd[0] if cmd else ""
    if name in ("for", "select"):
        given += cmd[1:2]
    elif name == "export":
        given += [w for w in cmd[1:] if "=" in w]
    elif name in SETS or (name == "printf" and "-v" in cmd):
        given += cmd[1:]
    return [m[0] for w in given if (m := re.match(r"[A-Za-z_]\w*", w))]


def settled(read: list[Command]) -> dict[str, str]:
    """The variables whose value is known all through `read`: set once, to a literal, before any command
    but `set` and other assignments has run. With an `eval`, which could set any of them, none is."""
    if any(program(words)[:1] == ["eval"] for words, _ in read):
        return {}
    times = Counter(name for words, _ in read for name in sets(words))
    known: dict[str, str] = {}
    for words, at in read:
        given = [ASSIGNED.fullmatch(w) for w in words[words[0] == "export" :]]
        if at or (words[0] != "set" and not all(given)):  # `at`: a substitution's command, or a subshell's
            break
        for m in given if words[0] != "set" else ():
            value = filled(m[2], known)
            if times[m[1]] == 1 and not times.keys() & set(re.findall(r"\$\{?(\w+)", value)):
                value = expand(value)  # what is left is this process's own, which the seat shares
                known |= {m[1]: value} if LITERAL.fullmatch(value) else {}
    return known


def followed(
    text: str, scope: Scope, ids: Iterator[int], values: dict[str, str] | None = None, outer: bool = True
) -> Iterator[Command]:
    """The commands of `text`, each followed by those in the text it hands to a shell; `values` holds
    each variable as last assigned when its command is given. Only the `outer` shell's own commands
    have the variables it knows filled in: not a subshell's, nor text handed on."""
    read: list[Command] = []
    Reader(text, read, ids).commands(scope)
    known = settled(read) if outer else {}
    for words, at in read:
        if values is not None:  # `B=x`, `export B=x`: set from here on
            values |= {m[1]: m[2] for word in words if (m := ASSIGNED.fullmatch(word))}
        for word in takewhile(KEYWORDS.__contains__, words):  # `do while ...` too
            if word in LOOPS:
                yield [word], at
        cmd = program(words if at else [filled(w, known) for w in words])
        if not cmd:
            continue
        yield cmd, at
        if cmd[0] == "eval":  # in this same shell
            yield from followed(" ".join(cmd[1:]), at, ids, values, False)
        elif Path(cmd[0]).name in SHELLS:
            flags, rest = shell_args(cmd[1:])
            if "c" in flags and rest:
                yield from followed(words[-len(rest)], (*at, next(ids)), ids, values, False)  # as typed


def program(words: list[str]) -> list[str]:
    """`words` from the command they run: past assignments, keywords and wrappers."""
    i = 0
    while i < len(words):
        word = words[i]
        valued = WRAPPERS.get(name := Path(word).name)
        if valued is not None:
            i += 1
            while i < len(words) and words[i].startswith("-"):
                i += 2 if words[i] in valued else 1
            i += name == "timeout"  # its duration
        elif word in KEYWORDS or ("=" in word and not word.startswith("-")):
            i += 1
        else:
            break
    return words[i:]


def shell_args(args: list[str]) -> tuple[str, list[str]]:
    """A shell's arguments as its one-letter flags and what follows its options."""
    flags, i = "", 0
    while i < len(args) and args[i][:1] in ("-", "+") and args[i] not in ("-", "--"):
        long = args[i].startswith("--")
        flags += "" if long else args[i][1:]
        valued = args[i] in ("--rcfile", "--init-file") if long else args[i][-1] in "oO"
        i += 2 if valued else 1
    return flags, args[i + (args[i : i + 1] in (["-"], ["--"])) :]


def reads_input(words: list[str]) -> bool:
    """Whether `words` start a shell that runs what is on its standard input."""
    cmd = program(words)
    if not cmd or Path(cmd[0]).name not in SHELLS:
        return False
    flags, rest = shell_args(cmd[1:])
    return "c" not in flags and ("s" in flags or not rest)


class Reader:
    def __init__(self, text: str, out: list[Command], ids: Iterator[int]) -> None:
        self.text, self.out, self.ids = text, out, ids
        self.i = 0
        # here-documents whose bodies start at the next newline: delimiter, whether it was quoted,
        # whether leading tabs go, and the command they feed
        self.docs: list[tuple[str, bool, bool, list[str]]] = []

    def at(self, s: str) -> bool:
        return self.text.startswith(s, self.i)

    def sub(self, scope: Scope) -> Scope:
        return (*scope, next(self.ids))

    def commands(self, scope: Scope, closer: str = "") -> None:
        """Read commands up to `closer`, or to the end of the text."""
        words: list[str] = []

        def end() -> None:
            nonlocal words
            if words:
                self.out.append((words, scope))
            words = []

        while self.i < len(self.text):
            c = self.text[self.i]
            if c == closer:
                self.i += 1
                break
            if self.at("\\\n"):  # a continued line
                self.i += 2
            elif c in " \t":
                self.i += 1
            elif c == "\n":
                end()
                self.i += 1
                self.bodies(scope)
            elif c == "#":  # a word's own `#` was read with the word, so this starts a comment
                stop = self.text.find("\n", self.i)
                self.i = stop if stop >= 0 else len(self.text)
            elif self.at("<(") or self.at(">("):
                self.i += 2
                self.commands(self.sub(scope), ")")
            elif c in "<>" or self.at("&>"):
                self.redirect(words, scope)
            elif self.at("(("):
                self.i += 2
                self.arithmetic(scope)
                words.append("((")  # a command too: what follows it may not run
            elif c == "(":
                end()
                self.i += 1
                self.commands(self.sub(scope), ")")
            elif c in ";|&)":
                if c in "|&" and self.text[self.i + 1 : self.i + 2] != c and words and not program(words):
                    words.append(c)  # in a pipeline or the background an assignment sets nothing here
                end()
                self.i += 1
            else:
                word = self.word(scope)
                if word.endswith("=") and self.at("("):  # an array: its items are not commands
                    self.i += 1
                    n, inner = len(self.out), self.sub(scope)
                    self.commands(inner, ")")
                    self.out[n:] = [e for e in self.out[n:] if e[1] != inner]
                if not (word.isdigit() and self.text[self.i : self.i + 1] in ("<", ">")):
                    words.append(word)  # else the file descriptor of a redirection
        end()

    def word(self, scope: Scope) -> str:
        got: list[str] = []
        while self.i < len(self.text) and self.text[self.i] not in WORD_ENDS:
            c = self.text[self.i]
            if c == "\\":
                got.append(self.text[self.i + 1 : self.i + 2].replace("\n", ""))
                self.i += 2
            elif c == "'":
                stop = self.text.find("'", self.i + 1)
                stop = stop if stop >= 0 else len(self.text)
                got.append(self.text[self.i + 1 : stop])
                self.i = stop + 1
            elif c == '"':
                self.i += 1
                got.append(self.quoted(scope, '"'))
            elif m := ANSI_QUOTED.match(self.text, self.i):
                got.append(m[1])
                self.i = m.end()
            else:
                got.append(self.char(scope))
        return "".join(got)

    def quoted(self, scope: Scope, closer: str) -> str:
        """Text up to `closer` in which only substitutions are live: inside double quotes or
        `${...}`, or with no `closer` a here-document's body."""
        got: list[str] = []
        while self.i < len(self.text) and self.text[self.i] != closer:
            if self.text[self.i] == "\\":
                got.append(self.text[self.i + 1 : self.i + 2].replace("\n", ""))
                self.i += 2
            else:
                got.append(self.char(scope))
        self.i += 1
        return "".join(got)

    def char(self, scope: Scope) -> str:
        """The next character, or the whole expansion that starts here."""
        if self.at("$(("):
            self.i += 3
            self.arithmetic(scope)
            return "$(())"  # a value nobody read
        elif self.at("$("):
            self.i += 2
            self.commands(self.sub(scope), ")")
        elif m := BACKTICKS.match(self.text, self.i):
            self.i = m.end()
            inner = re.sub(r"\\([`\\$])", r"\1", m[1])
            Reader(inner, self.out, self.ids).commands(self.sub(scope))
        elif self.at("${"):
            self.i += 2
            return "${" + self.quoted(scope, "}") + "}"
        else:
            self.i += 1
            return self.text[self.i - 1]
        return ""

    def arithmetic(self, scope: Scope) -> None:
        depth = 2
        while self.i < len(self.text) and depth:
            c = self.char(scope)
            depth += (c == "(") - (c == ")")

    def redirect(self, words: list[str], scope: Scope) -> None:
        m = REDIRECT.match(self.text, self.i)
        assert m
        self.i = m.end()
        while self.text[self.i : self.i + 1] in (" ", "\t"):
            self.i += 1
        start = self.i
        target = self.word(scope)
        raw = self.text[start : self.i]
        if m[0] in ("<<", "<<-") and raw:
            literal = any(q in raw for q in "'\"\\")
            self.docs.append((target, literal, m[0] == "<<-", words))
        elif target and m[0] != "<<<" and not (m[0] in ("<&", ">&") and (target.isdigit() or target == "-")):
            # `<>` opens its file to write as well as read
            self.out.append(([">" if m[0] == "<>" else m[0].strip("&|")[0], target], scope))
        elif m[0] == "<<<" and reads_input(words):
            Reader(target, self.out, self.ids).commands(self.sub(scope))

    def bodies(self, scope: Scope) -> None:
        """Read past the here-document bodies that start here."""
        docs, self.docs = self.docs, []
        for delimiter, literal, tabs, words in docs:
            lines: list[str] = []
            while self.i < len(self.text):
                stop = self.text.find("\n", self.i)
                stop = stop if stop >= 0 else len(self.text)
                line = self.text[self.i : stop]
                self.i = stop + 1
                if (line.lstrip("\t") if tabs else line) == delimiter:
                    break
                lines.append(line)
            body = Reader("\n".join(lines), self.out, self.ids)
            if reads_input(words):
                body.commands(self.sub(scope))
            elif not literal:
                body.quoted(scope, "")
