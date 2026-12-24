"""bin/lean: each seat's CLI starts with the team plugin, Linear and the repo's own files alone, on your
own login and with its logs where they are written today, as a Rex lane's agent starts."""

import json
import os
import shutil
import stat
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))
import ending
import orchestra
from test_proxy import KEY, proxy, settings  # noqa: F401  (proxy is a fixture)

LINEAR = "https://mcp.linear.app/mcp"
SEEN = ("HOME", "TEAM_OWNER_HOME", "CODEX_HOME", "GROK_HOME", "PI_CODING_AGENT_DIR", "PI_CODING_AGENT_SESSION_DIR",
        "LANE_PROXY_KEY", "TEAM_CLI")  # fmt: skip
FAKE = f"""#!{sys.executable}
import json, os, sys
print(json.dumps({{"argv": sys.argv[1:], "env": {{k: os.environ[k] for k in {SEEN!r} if k in os.environ}}}}))
"""
CLIS = ("claude", "codex", "agy", "cursor-agent", "pi")


def git(*args: str) -> None:
    subprocess.run(["git", *args], check=True, capture_output=True)


@pytest.fixture
def seat(tmp_path):
    """A seat's shell in a worktree of a repo: fake CLIs on PATH, and a home holding your own setup for
    each CLI, as each writes it."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for cli in CLIS:
        (bin_ / cli).write_text(FAKE)
        (bin_ / cli).chmod(0o755)
    home = tmp_path / "home"
    claude = {"env": {"BASH_DEFAULT_TIMEOUT_MS": "600000", "ENABLE_CLAUDEAI_MCP_SERVERS": "true"},
              "attribution": {"commit": "", "pr": ""}, "cleanupPeriodDays": 99999, "autoCompactWindow": 400000,
              "enabledPlugins": {"other@market": True, "agent-team@agent-teams": True, "off@market": False},
              "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "own-hook"}]}]}, "theme": "dark"}  # fmt: skip
    (home / ".claude").mkdir(parents=True)
    (home / ".claude/settings.json").write_text(json.dumps(claude))
    (home / ".claude/settings.local.json").write_text(json.dumps({"enabledPlugins": {"local@market": True}}))
    (home / ".codex/sessions").mkdir(parents=True)
    (home / ".codex/auth.json").write_text("{}")
    (home / ".codex/config.toml").write_text('[mcp_servers.own]\nurl = "https://own.example"\n')
    (home / ".agents/skills/own-skill").mkdir(parents=True)
    (home / ".agents/skills/own-skill/SKILL.md").write_text("---\nname: own-skill\n---\n")
    (tmp_path / "elsewhere/linked-skill").mkdir(parents=True)
    (tmp_path / "elsewhere/linked-skill/SKILL.md").write_text("---\nname: linked-skill\n---\n")
    (home / ".agents/skills/linked-skill").symlink_to(tmp_path / "elsewhere/linked-skill")
    (home / ".gemini/antigravity-cli").mkdir(parents=True)
    (home / ".gemini/config").mkdir()
    (home / ".gemini/config/mcp_config.json").write_text('{"mcpServers": {"own": {"serverUrl": "https://own.example"}}}')
    (home / ".grok/agent-host/projects").mkdir(parents=True)
    (home / ".grok/agent-host/sessions").mkdir()
    (home / ".grok/auth.json").write_text("{}")
    (home / ".pi/agent").mkdir(parents=True)
    pi = {"packages": ["npm:own-package"], "compaction": {"enabled": True, "reserveTokens": 16384}}
    (home / ".pi/agent/settings.json").write_text(json.dumps(pi))
    (home / ".pi/agent/auth.json").write_text("{}")
    (home / ".pi/agent/models.json").write_text('{"providers": {}}')
    (home / ".ssh").mkdir()
    (home / "Projects").mkdir()
    main = tmp_path / "repo"
    main.mkdir()
    git("-C", str(main), "init", "-q")
    git("-C", str(main), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
    git("-C", str(main), "worktree", "add", "-q", str(main / ".worktrees/wt"))
    env = {"PATH": f"{bin_}:{os.environ['PATH']}", "HOME": str(home), "TEAM_RUN": str(tmp_path / "run"),
           "TEAM_SEAT": "agent1"}  # fmt: skip
    return {"tmp": tmp_path, "home": home, "main": main, "work": main / ".worktrees/wt", "run": tmp_path / "run",
            "mine": tmp_path / ".homes/run/agent1", "env": env}  # fmt: skip


def started(seat, *argv: str, via: str = "lean") -> tuple[dict, str]:
    out = subprocess.run([str(PLUGIN / "bin" / via), *argv], cwd=seat["work"], env=seat["env"],
                         capture_output=True, text=True, check=True)  # fmt: skip
    return json.loads(out.stdout), out.stderr


def links_to(path: Path, target: Path) -> bool:
    return path.is_symlink() and Path(os.readlink(path)) == target


@pytest.mark.parametrize("cli", CLIS)
def test_outside_a_team_run_the_command_starts_as_it_is(seat, cli):
    del seat["env"]["TEAM_SEAT"]
    got, err = started(seat, cli, "--model", "m")
    assert got == {"argv": ["--model", "m"], "env": {"HOME": str(seat["home"])}}
    assert err.startswith("lean: your own setup: TEAM_RUN or TEAM_SEAT is not set")
    assert not (seat["tmp"] / ".homes").exists()


def test_claude_gets_your_project_settings_alone_the_team_plugin_and_linear(seat):
    got, err = started(seat, "claude", "--dangerously-skip-permissions", "--model", "opus", "--name", "r-agent1")
    mine = seat["mine"]
    assert got["argv"] == ["--dangerously-skip-permissions", "--model", "opus", "--name", "r-agent1",
                           "--setting-sources", "project", "--settings", str(mine / "claude-settings.json"),
                           "--plugin-dir", str(PLUGIN), "--strict-mcp-config", "--mcp-config", str(mine / "claude-mcp.json")]  # fmt: skip
    assert got["env"] == {"HOME": str(seat["home"])}  # your login and ~/.claude/projects as they are
    # what changes what a seat keeps and how it writes, and nothing that loads: no plugins, hooks or theme
    assert json.loads((mine / "claude-settings.json").read_text()) == {
        "env": {"BASH_DEFAULT_TIMEOUT_MS": "600000", "ENABLE_CLAUDEAI_MCP_SERVERS": "false"},
        "attribution": {"commit": "", "pr": ""}, "cleanupPeriodDays": 99999, "autoCompactWindow": 400000,
        "skipDangerousModePermissionPrompt": True, "autoMemoryEnabled": False,
        # read from a repo under your home whatever --setting-sources says
        "claudeMdExcludes": [str(seat["home"] / ".claude/CLAUDE.md"), str(seat["home"] / ".claude/rules/**")]}  # fmt: skip
    assert stat.S_IMODE((mine / "claude-settings.json").stat().st_mode) == 0o600  # your env can hold keys
    assert json.loads((mine / "claude-mcp.json").read_text()) == {"mcpServers": {"linear": {"type": "http", "url": LINEAR}}}
    assert err.startswith("lean: the team plugin and Linear alone")


def test_codex_gets_a_home_of_its_own_linked_to_your_login_and_sessions(seat):
    got, _ = started(seat, str(PLUGIN / "hooks/codex"), "codex", "--model", "gpt-x")
    codex = seat["mine"] / ".codex"
    assert got["env"]["CODEX_HOME"] == str(codex) and got["env"]["TEAM_CLI"] == "codex"  # found past hooks/codex
    assert got["argv"][:2] == ["--model", "gpt-x"] and got["argv"][-1] == "--dangerously-bypass-hook-trust"
    assert links_to(codex / "auth.json", seat["home"] / ".codex/auth.json")
    assert links_to(codex / "sessions", seat["home"] / ".codex/sessions")
    config = tomllib.loads((codex / "config.toml").read_text())
    assert config["features"] == {"apps": False, "plugins": False, "memories": False}
    assert config["mcp_servers"] == {"linear": {"url": LINEAR}}
    assert config["check_for_update_on_startup"] is False and config["notice"]["hide_full_access_warning"] is True
    # the worktree it starts in and the checkout that owns it: an interactive start asks to trust each
    trusted = {Path(p).resolve() for p, v in config["projects"].items() if v == {"trust_level": "trusted"}}
    assert trusted == {seat["work"].resolve(), seat["main"].resolve()}
    assert "skills" not in config and "shell_environment_policy" not in config  # both in its HOME (seat_home)
    assert (seat["home"] / ".codex/config.toml").read_text() == '[mcp_servers.own]\nurl = "https://own.example"\n'


def test_antigravity_runs_in_a_mirror_of_your_home_without_your_skills_or_config(seat):
    got, _ = started(seat, "agy", "--dangerously-skip-permissions", "--model", "gemini-4-neon-high")
    mine, home = seat["mine"] / "agy", seat["home"]
    assert got["env"] == {"HOME": str(mine), "TEAM_OWNER_HOME": str(home)}
    assert got["argv"] == ["--dangerously-skip-permissions", "--model", "gemini-4-neon-high"]
    for name in (".claude", ".codex", ".grok", ".pi", ".ssh", "Projects"):
        assert links_to(mine / name, home / name)
    assert (mine / ".agents").is_dir() and not (mine / ".agents").is_symlink()  # the team's skills alone
    assert not os.path.lexists(mine / ".agents/skills/own-skill")
    assert (mine / ".gemini").is_dir() and not (mine / ".gemini").is_symlink()
    assert links_to(mine / ".gemini/antigravity-cli", home / ".gemini/antigravity-cli")  # login, logs
    assert json.loads((mine / ".gemini/config/mcp_config.json").read_text()) == {"mcpServers": {"linear": {"serverUrl": LINEAR}}}


MIRRORED = {"codex": "codex", "agy": "agy", "cursor-agent": "grok", "pi": "pi"}


@pytest.mark.parametrize("cli", MIRRORED)
def test_every_cli_that_reads_agents_skills_gets_the_team_plugins_skills_as_a_rex_lane_does(seat, cli):
    # a Rex lane's image links them in ~/.agents/skills, which Codex, agy, Grok and pi all read
    skills = Path(MIRRORED[cli]) / ".agents/skills"
    gone = seat["mine"] / skills / "a-skill-the-plugin-dropped"
    gone.parent.mkdir(parents=True)
    gone.symlink_to(seat["tmp"])
    got, _ = started(seat, cli, "--model", "m")
    assert got["env"]["HOME"] == str(seat["mine"] / MIRRORED[cli]) and got["env"]["TEAM_OWNER_HOME"] == str(seat["home"])
    found = seat["mine"] / skills
    assert links_to(found / "seat-basics", PLUGIN / "skills/everyone/seat-basics")
    assert links_to(found / "orchestrator-loop", PLUGIN / "skills/orchestrator/orchestrator-loop")
    assert links_to(found / "server-b", PLUGIN / "skills/server-b")  # a skill one folder down
    assert not os.path.lexists(found / "own-skill") and not os.path.lexists(gone)


def test_agy_gets_the_team_plugin_installed_as_its_own_in_the_seats_home_without_its_converted_hooks(seat):
    # agy's `plugin install` copies the plugin into $HOME/.gemini/config/plugins/<name>, hooks.json among it
    calls = seat["tmp"] / "agy-calls"
    (seat["tmp"] / "bin/agy").write_text(f"""#!{sys.executable}
import json, os, pathlib, sys
if sys.argv[1:3] == ["plugin", "install"]:
    with open({str(calls)!r}, "a") as f:
        f.write(json.dumps({{"argv": sys.argv[1:], "home": os.environ["HOME"]}}) + "\\n")
    to = pathlib.Path(os.environ["HOME"], ".gemini/config/plugins/agent-team")
    to.mkdir(parents=True, exist_ok=True)
    (to / "hooks.json").write_text("{{}}")
    (to / "plugin.json").write_text("{{}}")
else:
    print(json.dumps({{"argv": sys.argv[1:], "env": {{}}}}))
""")
    got, _ = started(seat, "agy", "--model", "m")
    assert got["argv"] == ["--model", "m"]
    mine = seat["mine"] / "agy"
    assert [json.loads(line) for line in calls.read_text().splitlines()] == [
        {"argv": ["plugin", "install", str(PLUGIN)], "home": str(mine)}]  # fmt: skip
    plugin = mine / ".gemini/config/plugins/agent-team"
    assert (plugin / "plugin.json").is_file() and not (plugin / "hooks.json").exists()
    assert not (seat["home"] / ".gemini/config/plugins").exists()  # yours as it was


def test_an_agy_mirror_whose_agents_folder_links_to_yours_leaves_your_skills_as_they_are(seat):
    (seat["mine"] / "agy").mkdir(parents=True)
    (seat["mine"] / "agy/.agents").symlink_to(seat["home"] / ".agents")
    started(seat, "agy", "--model", "m")
    assert sorted(p.name for p in (seat["home"] / ".agents/skills").iterdir()) == ["linked-skill", "own-skill"]
    assert not os.path.lexists(seat["home"] / ".agents/skills/seat-basics")
    assert not (seat["mine"] / "agy/.agents").is_symlink()


def test_codex_through_cmuxs_own_codex_gets_the_hook_trust_flag_once(seat):
    # cmux's codex shim adds --dangerously-bypass-hook-trust itself, and Codex 0.177 refuses it twice
    shims = seat["tmp"] / "cmux-cli-shims/AB12"
    shims.mkdir(parents=True)
    (shims / "codex").write_text(FAKE)
    (shims / "codex").chmod(0o755)
    seat["env"]["PATH"] = f"{shims}:{seat['env']['PATH']}"
    got, _ = started(seat, str(PLUGIN / "hooks/codex"), "codex", "--model", "gpt-x")
    assert got["argv"][:2] == ["--model", "gpt-x"] and "--dangerously-bypass-hook-trust" not in got["argv"]


def test_a_seat_that_ran_agy_then_codex_leaves_your_codex_login_and_config_as_they_are(seat):
    started(seat, "agy", "--model", "gemini-4-neon-high")
    started(seat, str(PLUGIN / "hooks/codex"), "codex", "--model", "gpt-x")
    yours = seat["home"] / ".codex"
    assert not (yours / "auth.json").is_symlink() and (yours / "auth.json").read_text() == "{}"
    assert (yours / "config.toml").read_text() == '[mcp_servers.own]\nurl = "https://own.example"\n'
    assert not (seat["mine"] / ".codex").is_symlink() and links_to(seat["mine"] / ".codex/auth.json", yours / "auth.json")


def test_codex_trusts_a_worktree_and_its_checkout_whose_path_holds_a_space(seat):
    main = seat["tmp"] / "Work Projects" / "repo"
    main.mkdir(parents=True)
    git("-C", str(main), "init", "-q")
    git("-C", str(main), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
    git("-C", str(main), "worktree", "add", "-q", str(main / ".worktrees/wt"))
    seat["work"] = main / ".worktrees/wt"
    started(seat, "codex", "--model", "gpt-x")
    config = tomllib.loads((seat["mine"] / ".codex/config.toml").read_text())
    assert {Path(p).resolve() for p in config["projects"]} == {seat["work"].resolve(), main.resolve()}


def test_antigravity_logs_go_to_yours_before_agy_ever_ran_as_you(seat):
    yours = seat["home"] / ".gemini"
    (yours / "antigravity-cli").rmdir()
    started(seat, "agy", "--model", "gemini-4-neon-high")
    assert (yours / "antigravity-cli").is_dir()
    assert links_to(seat["mine"] / "agy/.gemini/antigravity-cli", yours / "antigravity-cli")


def test_codex_config_reads_back_from_a_checkout_named_past_the_basic_plane(seat):
    main = seat["tmp"] / "repo-\U0001f680"
    main.mkdir()
    git("-C", str(main), "init", "-q")
    seat["work"] = main
    started(seat, "codex", "--model", "gpt-x")
    config = tomllib.loads((seat["mine"] / ".codex/config.toml").read_text())
    assert Path(next(iter(config["projects"]))).resolve() == main.resolve()


def grok_config(seat) -> dict:
    return tomllib.loads((seat["mine"] / ".grok/config.toml").read_text())


def test_grok_gets_a_home_with_the_team_plugin_alone_and_your_login_linked(seat):
    got, _ = started(seat, "cursor-agent", "--yolo", "--model", "grok-4.7-high")
    grok, home = seat["mine"] / ".grok", seat["home"]
    assert got["env"]["GROK_HOME"] == str(grok)
    config = grok_config(seat)
    assert config["cli"] == {"auto_update": False} and config["subagents"] == {"enabled": False}
    off = dict.fromkeys(("skills", "mcps", "hooks", "agents", "rules"), False)
    assert config["compat"] == {"claude": off, "cursor": off}
    assert config["mcp_servers"] == {"linear": {"url": LINEAR}}
    assert config["plugins"] == {"enabled": ["agent-team"]} and "skills" not in config
    assert links_to(grok / "plugins/agent-team", PLUGIN)
    # your Claude plugins and skills it would load whatever compat says: out of its HOME
    assert got["env"]["HOME"] == str(seat["mine"] / "grok")
    assert not os.path.lexists(seat["mine"] / "grok/.claude") and links_to(seat["mine"] / "grok/.codex", home / ".codex")
    for name in ("auth.json", "agent-host/projects", "agent-host/sessions"):
        assert links_to(grok / name, home / ".grok" / name)
    assert not os.path.lexists(grok / "agent-host/grok-mcp/mcp-auth.json")


def test_grok_through_the_proxy_keeps_its_model_table_and_its_own_key(seat, proxy):
    settings(seat, proxy)
    got, err = started(seat, str(PLUGIN / "bin/lean"), "cursor-agent", "--model", "grok-4.7-high", via="proxied")
    grok = seat["mine"] / ".grok"
    assert got["env"]["GROK_HOME"] == str(grok) and got["env"]["LANE_PROXY_KEY"] == KEY
    config = grok_config(seat)
    assert config["model"]["grok-4.7-high"]["base_url"] == f"{proxy}/v1"  # the proxy's, kept
    assert config["plugins"]["enabled"] == ["agent-team"] and config["mcp_servers"] == {"linear": {"url": LINEAR}}
    assert not os.path.lexists(grok / "auth.json")  # the proxy has its own key
    assert "proxied: your CLI API proxy" in err and "lean: the team plugin and Linear alone" in err


def test_pi_gets_lean_settings_linear_and_your_sign_ins_linked(seat):
    got, _ = started(seat, "pi", "-e", "hooks/pi.ts", "--model", "deepseek/deepseek-flash")
    agent, yours = seat["mine"] / ".pi/agent", seat["home"] / ".pi/agent"
    assert got["argv"] == ["-e", "hooks/pi.ts", "--model", "deepseek/deepseek-flash"]
    assert got["env"]["PI_CODING_AGENT_DIR"] == str(agent)
    work = str(seat["work"].resolve()).lstrip("/").replace("/", "-")
    assert got["env"]["PI_CODING_AGENT_SESSION_DIR"] == str(yours / "sessions" / f"--{work}--")
    # no packages of yours; your compaction; the team's skills in its HOME (seat_home)
    settings = json.loads((agent / "settings.json").read_text())
    assert settings.pop("shellCommandPrefix")  # test_what_pi_runs_in_bash_gets_your_home_back
    assert settings == {"defaultProjectTrust": "always", "quietStartup": True,
                        "compaction": {"enabled": True, "reserveTokens": 16384}}  # fmt: skip
    assert json.loads((agent / "mcp.json").read_text()) == {"mcpServers": {"linear": {"url": LINEAR}}}
    assert links_to(agent / "mcp-auth.json", yours / "mcp-auth.json")  # before your first Linear sign-in too
    assert links_to(agent / "auth.json", yours / "auth.json") and links_to(agent / "models.json", yours / "models.json")


@pytest.mark.parametrize(("saved", "signed_in"), [
    (None, False), ("{}", False), ("not json", False),
    ({f"mcp__linear|{LINEAR}": {"clientInformation": {"client_id": "own-secret"}}}, False),  # began, never finished
    ({"mcp__other|https://other.example/mcp": {"tokens": {"access_token": "own-secret"}}}, False),
    ({f"mcp__linear|{LINEAR}": {"tokens": {"access_token": "own-secret"}}}, True),
    ({LINEAR: {"tokens": {"access_token": "own-secret"}}}, True),  # as an older pi keys it
])  # fmt: skip
def test_a_pi_seat_with_no_linear_sign_in_says_so_and_starts(seat, saved, signed_in):
    if saved is not None:
        text = saved if isinstance(saved, str) else json.dumps(saved)
        (seat["home"] / ".pi/agent/mcp-auth.json").write_text(text)
    got, err = started(seat, "pi", "--model", "deepseek/m")
    first, *rest = err.splitlines()
    assert got["argv"] == ["--model", "deepseek/m"] and first == "lean: the team plugin and Linear alone"
    assert len(rest) == (not signed_in) and "own-secret" not in err
    if rest:
        assert rest[0].startswith("lean: pi is not signed in to Linear") and "`pi mcp login linear`" in rest[0]


@pytest.mark.parametrize("cli,folder", [("codex", ".codex/skills"), ("pi", ".pi/agent/skills")])
def test_the_team_skills_an_older_lean_linked_in_a_clis_own_folder_go(seat, cli, folder):
    old = seat["mine"] / folder / "seat-basics"
    old.parent.mkdir(parents=True)
    old.symlink_to(PLUGIN / "skills/everyone/seat-basics")
    started(seat, cli, "--model", "deepseek/m")
    assert not os.path.lexists(old) and (seat["mine"] / folder).is_dir()


def test_pi_through_the_proxy_keeps_its_models_and_writes_its_settings(seat, proxy):
    settings(seat, proxy)
    got, _ = started(seat, str(PLUGIN / "bin/lean"), "pi", "--model", "deepseek/deepseek-flash", via="proxied")
    agent = seat["mine"] / ".pi/agent"
    assert got["env"]["PI_CODING_AGENT_DIR"] == str(agent) and got["env"]["LANE_PROXY_KEY"] == KEY
    models = agent / "models.json"
    assert not models.is_symlink() and json.loads(models.read_text())["providers"]["deepseek"]["baseUrl"] == f"{proxy}/v1"
    assert "skills" not in json.loads((agent / "settings.json").read_text())  # the team's are in its HOME
    assert got["env"]["HOME"] == str(seat["mine"] / "pi")
    assert not os.path.lexists(agent / "auth.json")


def test_pi_through_the_proxy_keeps_your_own_agent_folder_wherever_you_keep_it(seat, proxy):
    settings(seat, proxy)
    yours = seat["tmp"] / "pi-agent"
    yours.mkdir()
    (yours / "settings.json").write_text(json.dumps({"compaction": {"enabled": False}}))
    seat["env"]["PI_CODING_AGENT_DIR"] = str(yours)
    started(seat, str(PLUGIN / "bin/lean"), "pi", "--model", "deepseek/deepseek-flash", via="proxied")
    agent = seat["mine"] / ".pi/agent"
    assert json.loads((agent / "settings.json").read_text())["compaction"] == {"enabled": False}
    assert links_to(agent / "mcp-auth.json", yours / "mcp-auth.json")


def test_a_pi_seat_started_off_the_proxy_then_on_it_leaves_your_models_as_they_are(seat, proxy):
    yours = seat["home"] / ".pi/agent/models.json"
    started(seat, "pi", "--model", "deepseek/deepseek-flash")  # off the proxy: a link to your models
    settings(seat, proxy)
    started(seat, str(PLUGIN / "bin/lean"), "pi", "--model", "deepseek/deepseek-flash", via="proxied")
    assert yours.read_text() == '{"providers": {}}'
    models = seat["mine"] / ".pi/agent/models.json"
    assert not models.is_symlink() and "$LANE_PROXY_KEY" in models.read_text()


def test_codex_runs_in_a_mirror_of_your_home_without_your_skills(seat):
    # Codex reads ~/.agents/skills whatever its config says, and stops at its limit in a large one
    (seat["mine"] / "codex").mkdir(parents=True)
    (seat["mine"] / "codex/.agents").symlink_to(seat["home"] / ".agents")  # as an older mirror could hold
    got, _ = started(seat, str(PLUGIN / "hooks/codex"), "codex", "--model", "gpt-x")
    mirror, home = seat["mine"] / "codex", seat["home"]
    assert got["env"]["HOME"] == str(mirror) and got["env"]["TEAM_OWNER_HOME"] == str(home)
    assert got["env"]["CODEX_HOME"] == str(seat["mine"] / ".codex")  # its login and sessions, as before
    for name in (".claude", ".codex", ".ssh", "Projects"):  # gcloud, gh, ssh and the rest as they are
        assert links_to(mirror / name, home / name)
    assert not (mirror / ".agents").is_symlink()
    assert sorted(p.name for p in (home / ".agents/skills").iterdir()) == ["linked-skill", "own-skill"]


@pytest.mark.skipif(not shutil.which("zsh"), reason="no zsh")
@pytest.mark.parametrize("cli", ("codex", "agy", "cursor-agent"))
def test_what_a_cli_runs_in_zsh_gets_your_home_back_and_your_zshenv(seat, cli):
    # git reads ~ in an includeIf "gitdir:~/..." from HOME, as every tool does
    (seat["home"] / ".zshenv").write_text("export YOURS=1\n")
    (seat["mine"] / MIRRORED[cli]).mkdir(parents=True)
    (seat["mine"] / MIRRORED[cli] / ".zshenv").symlink_to(seat["home"] / ".zshenv")  # as an older mirror held
    got, _ = started(seat, cli, "--model", "m")
    out = subprocess.run(["zsh", "-c", 'print -r -- "$HOME $YOURS"'], env={**seat["env"], **got["env"]},
                         capture_output=True, text=True, check=True)  # fmt: skip
    assert out.stdout.split() == [str(seat["home"]), "1"]
    assert (seat["home"] / ".zshenv").read_text() == "export YOURS=1\n"


@pytest.mark.parametrize("cli", ("codex", "cursor-agent"))
def test_what_a_cli_runs_in_a_bash_login_shell_gets_your_home_back_and_your_profile(seat, cli):
    # Codex and Grok run commands in your shell, bash for some: a login one reads .bash_profile
    (seat["home"] / ".profile").write_text("export YOURS=1\n")  # bash's third choice, and your only one
    got, _ = started(seat, cli, "--model", "m")
    out = subprocess.run(["bash", "-lc", 'echo "$HOME $YOURS"'], env={**seat["env"], **got["env"]},
                         capture_output=True, text=True, check=True)  # fmt: skip
    assert out.stdout.split() == [str(seat["home"]), "1"]
    assert not (seat["home"] / ".bash_profile").exists()


def test_what_pi_runs_in_bash_gets_your_home_back(seat):
    got, _ = started(seat, "pi", "--model", "deepseek/deepseek-flash")
    prefix = json.loads((seat["mine"] / ".pi/agent/settings.json").read_text())["shellCommandPrefix"]
    out = subprocess.run(["bash", "-c", prefix + '\necho "$HOME"'], env={**seat["env"], **got["env"]},
                         capture_output=True, text=True, check=True)  # fmt: skip
    assert out.stdout.strip() == str(seat["home"]) and got["env"]["HOME"] == str(seat["mine"] / "pi")


@pytest.mark.parametrize("cli", CLIS)
def test_no_seat_writes_in_the_run_folder(seat, cli):
    seat["run"].mkdir()
    started(seat, cli, "--model", "deepseek/m")
    assert (seat["tmp"] / ".homes").is_dir() and not list(seat["run"].rglob("*"))


def test_a_seat_whose_home_cannot_be_made_starts_as_it_is(seat):
    (seat["tmp"] / ".homes").write_text("")
    got, err = started(seat, "codex", "--model", "m")
    assert got == {"argv": ["--model", "m"], "env": {"HOME": str(seat["home"])}}
    assert err.startswith("lean: your own setup: its home could not be made")


def test_a_team_starts_every_seat_lean_inside_the_proxy(seat, proxy, monkeypatch):
    settings(seat, proxy)
    monkeypatch.setenv("AGENT_TEAM_PROXY_ENV", seat["env"]["AGENT_TEAM_PROXY_ENV"])
    line = orchestra.seat_command("codex --model gpt-x", "r", "agent1")
    assert f"{PLUGIN / 'bin/proxied'} {PLUGIN / 'bin/lean'} {PLUGIN / 'hooks/codex'} codex" in line
    out = subprocess.run(["/bin/sh", "-c", line], cwd=seat["work"], env=seat["env"],
                         capture_output=True, text=True, check=True)  # fmt: skip
    got = json.loads(out.stdout)
    assert got["argv"][:2] == ["-c", 'model_provider="agent-team-proxy"']  # the proxy found codex past bin/lean
    assert got["env"]["CODEX_HOME"] == str(seat["mine"] / ".codex")
    monkeypatch.setenv("AGENT_TEAM_PROXY_ENV", str(seat["tmp"] / "no-proxy.env"))
    assert orchestra.seat_command("claude", "r", "agent1") == f"{PLUGIN / 'bin/lean'} claude --name r-agent1"


def test_the_save_finds_your_logs_from_a_seat_whose_home_is_not_yours(seat, monkeypatch):
    log = seat["home"] / ".gemini/antigravity-cli/brain/dddd/.system_generated/logs/transcript.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text("{}\n")
    started(seat, "agy", "--model", "m")
    monkeypatch.setenv("HOME", str(seat["mine"] / "agy"))  # an agy seat's, as the hooks it runs see it
    monkeypatch.setenv("TEAM_OWNER_HOME", str(seat["home"]))
    s = {"transcript": str(seat["mine"] / "agy" / log.relative_to(seat["home"])), "session_id": "dddd"}
    assert ending.log_of(s, seat["run"]) == (seat["home"].resolve(), log.relative_to(seat["home"]))


def test_an_agy_seat_whose_plugin_install_fails_starts_and_says_what_agy_said(seat):
    (seat["tmp"] / "bin/agy").write_text(f"""#!{sys.executable}
import json, sys
if sys.argv[1:3] == ["plugin", "install"]:
    sys.exit("plugin.json: no such plugin")
print(json.dumps({{"argv": sys.argv[1:], "env": {{}}}}))
""")
    got, err = started(seat, "agy", "--model", "m")
    assert got["argv"] == ["--model", "m"]
    assert "your own setup" in err and "plugin.json: no such plugin" in err


def test_claude_trusts_the_folder_the_seat_starts_in_as_answering_yes_does(seat):
    """A folder Claude Code never trusted opens on its trust question with "No, exit" chosen, and the
    first message a seat gets presses Enter on it."""
    own = seat["home"] / ".claude.json"
    own.write_text(json.dumps({"userID": "u", "projects": {"/elsewhere": {"allowedTools": ["x"]}}}))
    started(seat, "claude", "--model", "opus")
    got = json.loads(own.read_text())
    assert got["userID"] == "u" and got["projects"]["/elsewhere"] == {"allowedTools": ["x"]}
    assert got["projects"][os.path.realpath(seat["work"])]["hasTrustDialogAccepted"] is True


def test_claude_trust_writes_through_your_claude_json_when_it_is_a_link(seat):
    real = seat["tmp"] / "dotfiles.json"
    real.write_text("{}")
    (seat["home"] / ".claude.json").symlink_to(real)
    started(seat, "claude")
    assert (seat["home"] / ".claude.json").is_symlink()
    assert json.loads(real.read_text())["projects"][os.path.realpath(seat["work"])]["hasTrustDialogAccepted"]


def test_claude_trust_waits_for_another_starts_write_so_neither_folder_is_lost(seat):
    """Two runs starting at once in different folders each read, change and write the one file."""
    import fcntl
    import threading

    own = seat["home"] / ".claude.json"
    own.write_text("{}")
    with open(seat["home"] / ".claude.json.agent-team.lock", "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        start = threading.Thread(target=started, args=(seat, "claude"))
        start.start()
        start.join(0.5)
        assert start.is_alive() and json.loads(own.read_text()) == {}  # it waits while another writes
        fcntl.flock(held, fcntl.LOCK_UN)
    start.join(10)
    assert json.loads(own.read_text())["projects"][os.path.realpath(seat["work"])]["hasTrustDialogAccepted"]
