#!/usr/bin/env python3
"""Start a seat's CLI lean, as a Rex lane starts every agent in a fresh home:
  lean.py COMMAND...   (bin/lean, which a team run puts in front of each seat's command)

A lean seat loads the agent-team plugin, the Linear MCP server and the repo's own instruction files and
skills: none of your other plugins, skills, hooks, memory, instruction files or MCP servers. It keeps
the CLI's own system prompt, your login (linked to yours, never copied: a copied refresh token can sign
you out when either side refreshes it), its session logs where they are written today, and every word
of the seat's command. Each CLI's files are made at each start in the seat's own home beside the run
(proxy.homes_of), never in it. bin/proxied, when it runs first, made Grok's and pi's homes: they are
kept. With no TEAM_RUN or TEAM_SEAT, or a home that cannot be made, the command starts as it is."""

import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path

import proxy

LINEAR = "https://mcp.linear.app/mcp"
PLUGIN = Path(__file__).resolve().parents[1]
NAME = "agent-team"
# A Codex, agy, Grok or pi seat's HOME is a mirror of yours (seat_home), so the team's code finds your
# own home here (owner_home)
OWNER = "TEAM_OWNER_HOME"
# The seat HOME's own startup files for the shell a seat's CLI runs commands in: they give it your HOME
# back, as every tool reads ~ from it (git's includeIf "gitdir:~/..."), then read yours. zsh reads
# .zshenv in every shell, bash .bash_profile in a login shell; pi's bash, neither, gets the first line.
TO_YOUR_HOME = 'export HOME="${TEAM_OWNER_HOME:-$HOME}"'
SHELL_FILES = {
    ".zshenv": f'{TO_YOUR_HOME}\n[ ! -r "$HOME/.zshenv" ] || . "$HOME/.zshenv"\n',
    # the first of these bash would read
    ".bash_profile": f'{TO_YOUR_HOME}\nfor f in .bash_profile .bash_login .profile; do\n'
                     '  if [ -r "$HOME/$f" ]; then . "$HOME/$f"; break; fi\ndone\nunset f\n',
}


def owner_home() -> Path:
    """Your own home, which a Codex, agy, Grok or pi seat's HOME is not: its HOME mirrors yours by links."""
    return Path(os.environ.get(OWNER) or Path.home())


def link(at: Path, to: Path) -> None:
    """`at` a link to your `to`; a file in its place (a CLI can write its login over the link) goes."""
    if at.is_dir() and not at.is_symlink():
        return
    at.parent.mkdir(parents=True, exist_ok=True)
    at.unlink(missing_ok=True)
    at.symlink_to(to)


def mirror(at: Path, kept_out: tuple[str, ...]) -> Path:
    """`at`, a mirror of your home made of links but for `kept_out`, as HOME for a CLI that reads there
    what it has no flag or variable to move. A folder of its own in the seat home: a seat that ran one
    CLI can run another, whose files would otherwise be made through the mirror's links, in yours."""
    owner = owner_home()
    at.mkdir(parents=True, exist_ok=True)
    for p in owner.iterdir():
        if p.name in kept_out and (at / p.name).is_symlink():  # linked by an older mirror
            (at / p.name).unlink()
        elif p.name not in kept_out and not os.path.lexists(at / p.name):
            (at / p.name).symlink_to(p)
    return at


def seat_home(env: dict[str, str], home: Path, cli: str, own: tuple[str, ...] = ()) -> Path:
    """HOME for a seat's CLI that reads ~/.agents/skills (Codex, agy, Grok, pi), as a Rex lane's image
    makes it: a mirror of yours but for .agents, whose skills/ holds the team's skills alone, for its
    own shell startup files, and for `own`, the folders lean makes there for that CLI."""
    at = mirror(home / cli, (".agents", *SHELL_FILES, *own))
    team_skills(at / ".agents" / "skills")
    for name, text in SHELL_FILES.items():
        proxy.put(at / name, text)
    env |= {"HOME": str(at), OWNER: str(owner_home())}
    return at


def unlink_all(folder: Path) -> None:
    """The links an older lean made in `folder` to the team's skills, now in the seat's HOME (seat_home)."""
    for old in folder.glob("*"):
        if old.is_symlink():
            old.unlink()


def team_skills(into: Path) -> None:
    """A link in `into` to each of the team plugin's skill folders, as a Rex lane's image makes in
    ~/.agents/skills."""
    for d in (into.parent, into):  # the seat's own folders, never a link into yours, whose links would go
        if d.is_symlink():
            d.unlink()
    into.mkdir(parents=True, exist_ok=True)
    skills = {s.parent.name: s.parent for s in (*PLUGIN.glob("skills/*/SKILL.md"), *PLUGIN.glob("skills/*/*/SKILL.md"))}
    for old in into.iterdir():  # a skill the plugin no longer has
        if old.is_symlink() and old.name not in skills:
            old.unlink()
    for name, folder in skills.items():
        link(into / name, folder)


def toml_list(items: list[str]) -> str:
    return "[" + ", ".join(proxy.toml_str(i) for i in items) + "]"


# Settings of yours that change what a seat keeps and how it writes, not what it loads. Without
# cleanupPeriodDays, an older Claude Code could delete transcripts older than 30 days.
CLAUDE_KEPT = ("env", "attribution", "includeCoAuthoredBy", "cleanupPeriodDays", "autoCompactWindow")


def claude(argv: list[str], at: int, env: dict[str, str], home: Path) -> None:
    """Your project settings alone, the team plugin and Linear by flags; your Keychain login and your
    ~/.claude/projects logs as they are. Appended here, not on the launch line, which macOS cuts at
    1,024 typed characters."""
    yours = Path(env.get("CLAUDE_CONFIG_DIR") or owner_home() / ".claude")
    own = proxy.own_json(yours / "settings.json")
    kept = {k: own[k] for k in CLAUDE_KEPT if k in own}
    # skipDangerousModePermissionPrompt: without it an interactive start stops on the bypass warning.
    # claudeMdExcludes: in a repo under your home, Claude Code still reads your CLAUDE.md, whatever
    # --setting-sources says
    lean = {"skipDangerousModePermissionPrompt": True, "autoMemoryEnabled": False,
            "claudeMdExcludes": [str(yours / "CLAUDE.md"), str(yours / "rules" / "**")],
            "env": {**(kept.get("env") if isinstance(kept.get("env"), dict) else {}),
                    "ENABLE_CLAUDEAI_MCP_SERVERS": "false"}}  # fmt: skip
    home.mkdir(parents=True, exist_ok=True)
    settings, mcp = home / "claude-settings.json", home / "claude-mcp.json"
    proxy.put(settings, json.dumps(kept | lean) + "\n", 0o600)  # only you can read it: your env can hold keys
    # named linear as yours is, so your Linear sign-in is the one used
    proxy.put(mcp, json.dumps({"mcpServers": {"linear": {"type": "http", "url": LINEAR}}}) + "\n")
    # --mcp-config takes every word after it: it goes last
    argv += ["--setting-sources", "project", "--settings", str(settings), "--plugin-dir", str(PLUGIN),
             "--strict-mcp-config", "--mcp-config", str(mcp)]  # fmt: skip
    trust(Path(env["CLAUDE_CONFIG_DIR"]) if env.get("CLAUDE_CONFIG_DIR") else owner_home(), os.getcwd())


def trust(config: Path, folder: str) -> None:
    """`folder` trusted in your .claude.json, as answering yes to Claude Code's trust question does: a
    seat in a folder you never opened Claude in waits on it with "No, exit" chosen, and the first
    message it gets presses Enter. A file that is missing or cannot be read is left as it is."""
    path =(config / ".claude.json").resolve()  # through a link, so a dotfiles link stays one
    try:  # one start at a time reads, changes and writes it: two runs starting at once keep both folders
        with open(path.with_name(f"{path.name}.agent-team.lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            got = json.loads(path.read_text())
            projects = got.setdefault("projects", {})
            if projects.setdefault(folder, {}).get("hasTrustDialogAccepted") is True:
                return
            projects[folder]["hasTrustDialogAccepted"] = True
            new = path.with_name(f"{path.name}.{os.getpid()}.agent-team")
            with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
                json.dump(got, f, indent=2)
            new.replace(path)
    except (OSError, ValueError, AttributeError, TypeError):  # missing, unreadable, or not an object
        return


CODEX = f"""check_for_update_on_startup = false

[features]
apps = false
plugins = false
memories = false

[notice]
hide_full_access_warning = true

[mcp_servers.linear]
url = {proxy.toml_str(LINEAR)}
"""


def repo_roots(cwd: str) -> list[str]:
    """The worktree the seat starts in and the checkout that owns it, which Codex asks to trust."""
    try:
        out = subprocess.run(["git", "-C", cwd, "rev-parse", "--show-toplevel", "--path-format=absolute",
                              "--git-common-dir"], capture_output=True, text=True, timeout=10).stdout.splitlines()  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        out = []
    if len(out) != 2:
        return [cwd]
    common = Path(out[1])
    return [out[0], *([str(common.parent)] if common.name == ".git" and str(common.parent) != out[0] else [])]


def codex(argv: list[str], at: int, env: dict[str, str], home: Path) -> None:
    """Its own CODEX_HOME: the lean config and links to your login and your sessions folder. Its HOME
    holds the team's skills (seat_home): Codex reads your ~/.agents/skills whatever its config says, and
    a scan of a large one stops at Codex's limit with the team's skills unread."""
    own = Path(env.get("CODEX_HOME") or owner_home() / ".codex")
    mine = home / ".codex"
    mine.mkdir(parents=True, exist_ok=True)
    for name in ("auth.json", "auth.json.lock", "auth.lock", ".credentials.json", "sessions"):
        if (own / name).exists():
            link(mine / name, own / name)
    text = CODEX + "".join(f'\n[projects.{proxy.toml_str(r)}]\ntrust_level = "trusted"\n' for r in repo_roots(os.getcwd()))
    proxy.put(mine / "config.toml", text)
    unlink_all(mine / "skills")
    seat_home(env, home, "codex")
    env["CODEX_HOME"] = str(mine)


def agy(argv: list[str], at: int, env: dict[str, str], home: Path) -> None:
    """agy has no flag or variable for its config folder either: its HOME (seat_home) holds .gemini too,
    with a link to your antigravity-cli folder (login, Linear sign-in, settings, session logs), Linear
    alone and the team plugin installed as agy's own."""
    owner, gemini = owner_home(), seat_home(env, home, "agy", (".gemini",)) / ".gemini"
    (gemini / "config").mkdir(parents=True, exist_ok=True)
    # made if agy never ran as you, as agy makes it: its session logs are found there (ending.log_of)
    (owner / ".gemini" / "antigravity-cli").mkdir(parents=True, exist_ok=True)
    link(gemini / "antigravity-cli", owner / ".gemini" / "antigravity-cli")
    mcp = {"mcpServers": {"linear": {"serverUrl": LINEAR}}}
    proxy.put(gemini / "config" / "mcp_config.json", json.dumps(mcp) + "\n")
    # the team plugin installed as agy's own, as a Rex lane's image installs it: its skills and its commands
    # (as skills) in agy's menu. A copy, so made again at each start. Not the hooks agy converts from Claude's:
    # the seat's command gives it its own (orchestra.guarded)
    subprocess.run([argv[at], "plugin", "install", str(PLUGIN)], env=env, capture_output=True, timeout=120, check=True)
    (gemini / "config" / "plugins" / NAME / "hooks.json").unlink(missing_ok=True)


GROK = f"""[cli]
auto_update = false

[workflows]
enabled = false

[subagents]
enabled = false
{"".join(f'''
[compat.{c}]
skills = false
mcps = false
hooks = false
agents = false
rules = false
''' for c in ("claude", "cursor"))}
[mcp_servers.linear]
url = {proxy.toml_str(LINEAR)}
"""


def grok(argv: list[str], at: int, env: dict[str, str], home: Path) -> None:
    """Its own GROK_HOME: the proxy's model table when it wrote one, then the lean settings and the team
    plugin alone. Its HOME (seat_home) holds none of your .claude or .cursor either: Grok loads your Claude
    plugins and skills from there whatever its compat cells say. Off the proxy, your login and session
    folders are links."""
    owner = owner_home()
    mine = home / ".grok"
    proxied = env.get("GROK_HOME") == str(mine)
    own = owner / ".grok" if proxied else Path(env.get("GROK_HOME") or owner / ".grok")
    mine.mkdir(parents=True, exist_ok=True)
    config = mine / "config.toml"
    models = config.read_text() + "\n" if proxied and config.is_file() else ""
    # in the home's own plugins/: the one plugin it loads
    link(mine / "plugins" / NAME, PLUGIN)
    proxy.put(config, models + GROK + f"\n[plugins]\nenabled = {toml_list([NAME])}\n")
    seat_home(env, home, "grok", (".claude", ".cursor"))
    if not proxied:  # never mcp-auth.json: Grok writes a file over that link
        for name in ("auth.json", "agent-host/projects", "agent-host/sessions"):
            if (own / name).exists():
                link(mine / name, own / name)
        env["GROK_HOME"] = str(mine)


# A Rex lane's home/.pi/agent/settings.json, less its compaction, which comes from yours. pi runs commands
# in bash, which reads no .zshenv: its prefix gives them your HOME back (seat_home)
LEAN_PI = {"defaultProjectTrust": "always", "quietStartup": True, "shellCommandPrefix": TO_YOUR_HOME}


def pi(argv: list[str], at: int, env: dict[str, str], home: Path) -> None:
    """Its agent folder (the one the proxy made, else the seat's own): the lean settings, Linear, and
    a link to your Linear sign-in even before you have one, so one sign-in serves every seat. Off
    the proxy, your login and models are links, and its sessions stay in yours. Its HOME holds the
    team's skills (seat_home)."""
    yours = owner_home() / ".pi" / "agent"
    mine = home / ".pi" / "agent"
    proxied = env.get("PI_CODING_AGENT_DIR") == str(mine)
    own = Path(env.get("PI_CODING_AGENT_DIR") or yours)
    if proxied:  # the seat's folder now: yours is the one holding your sessions (proxy.pi_dirs)
        sessions = env.get("PI_CODING_AGENT_SESSION_DIR")
        own = Path(sessions).parents[1] if sessions else yours
    mine.mkdir(parents=True, exist_ok=True)
    compaction = proxy.own_json(own / "settings.json").get("compaction")
    unlink_all(mine / "skills")
    lean = LEAN_PI | ({"compaction": compaction} if compaction is not None else {})
    proxy.put(mine / "settings.json", json.dumps(lean, indent=2) + "\n")
    proxy.put(mine / "mcp.json", json.dumps({"mcpServers": {"linear": {"url": LINEAR}}}, indent=2) + "\n")
    link(mine / "mcp-auth.json", own / "mcp-auth.json")
    if not proxied:
        for name in ("auth.json", "models.json"):
            if (own / name).exists():
                link(mine / name, own / name)
        env.update(proxy.pi_dirs(own, mine))
    seat_home(env, home, "pi")


def linear_login(agent: Path) -> bool:
    """Whether pi's agent folder holds a Linear sign-in. pi keys each by the server's name and address, an
    older pi by the address alone, and saves its tokens once you are signed in."""
    states = proxy.own_json(agent / "mcp-auth.json")
    return any(k.rpartition("|")[2] == LINEAR and isinstance(v, dict) and v.get("tokens") for k, v in states.items())


# How each CLI a roster can start goes lean: each changes argv and env in place
ROUTES = {"claude": claude, "codex": codex, "agy": agy, "cursor-agent": grok, "pi": pi}


def main(argv: list[str]) -> None:
    if not argv:
        sys.exit("usage: lean COMMAND...")
    cmd, env = list(argv), dict(os.environ)
    home, at = proxy.seat_home(), proxy.cli_at(cmd)
    if home is None or at is None:
        why = "TEAM_RUN or TEAM_SEAT is not set" if home is None else "no agent CLI in the command"
    else:
        try:  # a seat whose home cannot be made still starts, as it is
            why = ROUTES[Path(cmd[at]).name](cmd, at, env, home)
        except (OSError, subprocess.SubprocessError) as e:  # agy's plugin install among them
            why = f"its home could not be made: {e}"
            said = getattr(e, "stderr", None)  # what agy said, when its plugin install failed
            if said:
                why += f": {said.decode(errors='replace').strip()}"
    print(f"lean: {'your own setup: ' + why if why else 'the team plugin and Linear alone'}", file=sys.stderr)
    if not why and Path(cmd[at]).name == "pi" and not linear_login(Path(env["PI_CODING_AGENT_DIR"])):
        print(f"lean: pi is not signed in to Linear: run `pi mcp add linear --url {LINEAR}`, then "
              "`pi mcp login linear`, once on this machine", file=sys.stderr)  # fmt: skip
    if why:
        cmd, env = list(argv), dict(os.environ)
    os.execvpe(cmd[0], cmd, env)


if __name__ == "__main__":
    main(sys.argv[1:])
