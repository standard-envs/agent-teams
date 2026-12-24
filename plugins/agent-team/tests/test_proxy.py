"""bin/proxied: each seat's CLI sent to your own CLI API proxy for its own process alone, or on your
own login when the proxy is not set up or does not answer."""

import http.server
import json
import os
import runpy
import shutil
import subprocess
import sys
import threading
import tomllib
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))
import orchestra

KEY = "test-proxy-key"
SEEN = ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN",
        "LANE_PROXY_KEY", "GOOGLE_GEMINI_BASE_URL", "GEMINI_API_KEY", "GROK_HOME",
        "PI_CODING_AGENT_DIR", "PI_CODING_AGENT_SESSION_DIR")  # fmt: skip
FAKE = f"""#!{sys.executable}
import json, os, sys
print(json.dumps({{"argv": sys.argv[1:], "env": {{k: os.environ[k] for k in {SEEN!r} if k in os.environ}}}}))
"""


class Models(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        ok = self.path == "/v1/models" and self.headers.get("Authorization") == f"Bearer {KEY}"
        body = json.dumps({"data": [{"id": "m"}]} if ok else {}).encode()
        self.send_response(200 if ok else 401)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def proxy():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Models)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture
def seat(tmp_path, monkeypatch):
    """A seat's shell: fake CLIs on PATH, its own HOME, and the run and seat the launch exports."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for cli in ("claude", "codex", "agy", "cursor-agent", "pi"):
        (bin_ / cli).write_text(FAKE)
        (bin_ / cli).chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    env = {"PATH": f"{bin_}:{os.environ['PATH']}", "HOME": str(home), "TEAM_RUN": str(tmp_path / "run"),
           "TEAM_SEAT": "agent1", "ANTHROPIC_API_KEY": "own-key", "CLAUDE_CODE_OAUTH_TOKEN": "own-login",
           "AGENT_TEAM_PROXY_ENV": str(tmp_path / "no-proxy.env")}  # never the checkout's own .env  # fmt: skip
    return {"tmp": tmp_path, "home": home, "work": work, "run": tmp_path / "run", "env": env}


def settings(seat, address: str) -> None:
    (seat["tmp"] / "proxy.env").write_text(f"LANE_PROXY={address}/\nexport LANE_PROXY_KEY='{KEY}'\n")
    seat["env"]["AGENT_TEAM_PROXY_ENV"] = str(seat["tmp"] / "proxy.env")


def started(seat, *argv: str) -> tuple[dict, str]:
    out = subprocess.run([str(PLUGIN / "bin/proxied"), *argv], cwd=seat["work"], env=seat["env"],
                         capture_output=True, text=True, check=True)  # fmt: skip
    return json.loads(out.stdout), out.stderr


def test_claude_goes_to_the_proxy_with_its_own_login_dropped(seat, proxy):
    settings(seat, proxy)
    got, err = started(seat, "claude", "--model", "opus")
    assert got["argv"] == ["--model", "opus"]
    assert got["env"] == {"ANTHROPIC_BASE_URL": proxy, "ANTHROPIC_AUTH_TOKEN": KEY}
    assert "your CLI API proxy" in err and KEY not in err


def test_codex_gets_the_proxy_as_its_provider_on_the_command_line(seat, proxy):
    settings(seat, proxy)
    got, _ = started(seat, "codex", "--model", "gpt-x", "-c", "hooks.Stop=[]")
    a = got["argv"]
    assert 'model_provider="agent-team-proxy"' in a
    assert f'model_providers.agent-team-proxy.base_url="{proxy}/v1"' in a
    assert 'model_providers.agent-team-proxy.env_key="LANE_PROXY_KEY"' in a
    assert a[-4:] == ["--model", "gpt-x", "-c", "hooks.Stop=[]"]  # the seat's own words, after
    assert got["env"]["LANE_PROXY_KEY"] == KEY
    assert not (seat["home"] / ".codex").exists()  # your own Codex settings are not touched


def test_a_codex_seat_started_as_a_team_starts_it_reaches_the_proxy(seat, proxy, monkeypatch):
    # the real seat command: hooks/codex, named codex too, passes the CLI's words on to the CLI
    settings(seat, proxy)
    monkeypatch.setenv("AGENT_TEAM_PROXY_ENV", seat["env"]["AGENT_TEAM_PROXY_ENV"])
    line = orchestra.seat_command("codex --model gpt-x", "r", "agent1")
    out = subprocess.run(["/bin/sh", "-c", line], cwd=seat["work"], env=seat["env"],
                         capture_output=True, text=True, check=True)  # fmt: skip
    got = json.loads(out.stdout)
    assert got["argv"][:2] == ["-c", 'model_provider="agent-team-proxy"']
    assert got["env"]["LANE_PROXY_KEY"] == KEY


def test_antigravity_calls_the_proxy_as_the_gemini_api(seat, proxy):
    settings(seat, proxy)
    got, _ = started(seat, "agy", "--dangerously-skip-permissions", "--model", "gemini-4-neon-high")
    a = got["argv"]
    assert a[a.index("--model") + 1] == "gemini-api://gemini-4-neon-high"
    assert json.loads(a[a.index("--settings") + 1]) == {"modelProvider": "gemini"}
    assert (got["env"]["GOOGLE_GEMINI_BASE_URL"], got["env"]["GEMINI_API_KEY"]) == (proxy, KEY)


def test_grok_gets_a_home_of_its_own_holding_only_its_models_table(seat, proxy):
    # your Grok config can hold keys (api_key, extra_headers) and the run folder can be served: none of it goes
    settings(seat, proxy)
    (seat["home"] / ".grok").mkdir()
    own = '[cli]\nauto_update = false\n\n[model."other"]\nmodel = "x"\napi_key = "own-secret"\n'
    (seat["home"] / ".grok/config.toml").write_text(own)
    got, _ = started(seat, "cursor-agent", "--yolo", "--model", "grok-4.7-high")
    grok = seat["tmp"] / ".homes/run/agent1/.grok"  # beside the run, which lanes may serve whole
    assert got["env"]["GROK_HOME"] == str(grok) and got["env"]["LANE_PROXY_KEY"] == KEY
    assert tomllib.loads((grok / "config.toml").read_text()) == {"model": {"grok-4.7-high": {
        "model": "grok-4.7", "base_url": f"{proxy}/v1", "env_key": "LANE_PROXY_KEY", "reasoning_effort": "high"}}}
    assert (seat["home"] / ".grok/config.toml").read_text() == own  # yours is as it was


def test_pi_gets_its_provider_in_its_own_home_and_keeps_its_sessions_in_yours(seat, proxy):
    settings(seat, proxy)
    (seat["home"] / ".pi/agent").mkdir(parents=True)
    (seat["home"] / ".pi/agent/settings.json").write_text('{"quietStartup": true}\n')
    got, _ = started(seat, "pi", "-e", "hooks/pi.ts", "--model", "deepseek/deepseek-flash")
    # its folders go in the env, which every pi reads: a pi before 1.8 has no --agent-dir
    assert got["argv"] == ["-e", "hooks/pi.ts", "--model", "deepseek/deepseek-flash"]
    agent = Path(got["env"]["PI_CODING_AGENT_DIR"])
    assert agent == seat["tmp"] / ".homes/run/agent1/.pi/agent"
    models = json.loads((agent / "models.json").read_text())
    # the key stays out of the run folder, which a file-run board serves: pi reads it from the env
    assert models == {"providers": {"deepseek": {"baseUrl": f"{proxy}/v1", "apiKey": "$LANE_PROXY_KEY"}}}
    assert got["env"]["LANE_PROXY_KEY"] == KEY
    assert not (agent / "settings.json").exists()  # bin/lean writes it: your packages would load
    work = str(seat["work"].resolve()).lstrip("/").replace("/", "-")
    assert got["env"]["PI_CODING_AGENT_SESSION_DIR"] == str(seat["home"] / ".pi/agent/sessions" / f"--{work}--")


def test_pi_keeps_your_providers_models_and_none_of_its_keys(seat, proxy):
    settings(seat, proxy)
    (seat["home"] / ".pi/agent").mkdir(parents=True)
    yours = {"providers": {"deepseek": {"api": "openai-completions", "apiKey": "own-key", "headers": {"X-Own": "own-key"},
                                        "models": [{"id": "deepseek-mine"},
                                                   {"id": "deepseek-own-url", "baseUrl": "https://own.example/v1",
                                                    "headers": {"X-Own": "own-key"}}]},
                           "other": {"apiKey": "other-key"}}}  # fmt: skip
    (seat["home"] / ".pi/agent/models.json").write_text(json.dumps(yours))
    got, _ = started(seat, "pi", "--model", "deepseek/deepseek-mine")
    models = json.loads((Path(got["env"]["PI_CODING_AGENT_DIR"]) / "models.json").read_text())
    # a model's own baseUrl would win over the proxy's, so it goes, as its headers do
    assert models == {"providers": {"deepseek": {"api": "openai-completions",
                                                 "models": [{"id": "deepseek-mine"}, {"id": "deepseek-own-url"}],
                                                 "baseUrl": f"{proxy}/v1", "apiKey": "$LANE_PROXY_KEY"}}}  # fmt: skip


@pytest.mark.parametrize("why", ["unset", "no key", "no answer", "no scheme"])
def test_a_proxy_not_set_up_or_not_answering_leaves_the_cli_on_your_login(seat, proxy, why):
    if why == "no key":
        (seat["tmp"] / "proxy.env").write_text(f"LANE_PROXY={proxy}\n")
        seat["env"]["AGENT_TEAM_PROXY_ENV"] = str(seat["tmp"] / "proxy.env")
    elif why == "no answer":
        settings(seat, "http://127.0.0.1:9")
    elif why == "no scheme":  # an address written without http:// is no URL at all
        settings(seat, "proxy.example")
    got, err = started(seat, "claude", "--model", "opus")
    assert got == {"argv": ["--model", "opus"],
                   "env": {"ANTHROPIC_API_KEY": "own-key", "CLAUDE_CODE_OAUTH_TOKEN": "own-login"}}  # fmt: skip
    assert "your own login" in err


def test_a_seat_whose_home_cannot_be_made_starts_on_your_login(seat, proxy):
    settings(seat, proxy)
    (seat["tmp"] / ".homes").write_text("")  # a file where the homes folder goes: none can be made
    got, err = started(seat, "pi", "--model", "deepseek/deepseek-flash")
    assert got["argv"] == ["--model", "deepseek/deepseek-flash"] and "LANE_PROXY_KEY" not in got["env"]
    assert "your own login" in err


def test_no_seat_writes_its_home_in_the_run_folder(seat, proxy):
    # with store taken out, issue lanes serve the whole run folder: Grok's transcripts and pi's
    # settings must not be in it
    settings(seat, proxy)
    seat["run"].mkdir()
    started(seat, "cursor-agent", "--model", "grok-4.7-high")
    started(seat, "pi", "--model", "deepseek/deepseek-flash")
    assert not list(seat["run"].rglob("*"))


def test_a_team_runs_seats_through_the_proxy_only_when_it_is_set(seat, monkeypatch):
    assert orchestra.seat_command("codex --model m", "r", "agent1") == f"{PLUGIN / 'bin/lean'} {PLUGIN / 'hooks/codex'} codex --model m"
    settings(seat, "http://proxy.example")
    monkeypatch.setenv("AGENT_TEAM_PROXY_ENV", seat["env"]["AGENT_TEAM_PROXY_ENV"])
    line = orchestra.seat_command("codex --model m", "r", "agent1", {"X": "1"})
    assert f"{PLUGIN / 'bin/proxied'} {PLUGIN / 'bin/lean'} {PLUGIN / 'hooks/codex'} codex --model m" in line


def test_a_team_reads_your_proxy_from_the_repos_env_whatever_the_launchers_shell_has(seat, proxy, monkeypatch):
    # a launcher whose shell predates your setting (a shell or session started before you set it)
    settings(seat, proxy)
    monkeypatch.setattr(orchestra.proxy, "OURS", Path(seat["env"].pop("AGENT_TEAM_PROXY_ENV")))
    monkeypatch.delenv("AGENT_TEAM_PROXY_ENV")
    line = orchestra.seat_command("claude --model opus", "r", "agent1")
    out = subprocess.run(["/bin/sh", "-c", line], cwd=seat["work"], env=seat["env"],
                         capture_output=True, text=True, check=True)  # fmt: skip
    assert json.loads(out.stdout)["env"]["ANTHROPIC_BASE_URL"] == proxy


def test_a_seats_command_carries_the_setting_to_a_shell_that_lacks_it(seat, proxy, monkeypatch):
    # the launcher's shell has it; the terminal's shell the seat starts in need not
    settings(seat, proxy)
    monkeypatch.setenv("AGENT_TEAM_PROXY_ENV", seat["env"].pop("AGENT_TEAM_PROXY_ENV"))
    line = orchestra.seat_command("claude --model opus", "r", "agent1")
    out = subprocess.run(["/bin/sh", "-c", line], cwd=seat["work"], env=seat["env"],
                         capture_output=True, text=True, check=True)  # fmt: skip
    assert json.loads(out.stdout)["env"]["ANTHROPIC_BASE_URL"] == proxy


def test_the_plugin_claude_code_installed_reads_the_env_of_the_marketplaces_checkout(tmp_path):
    # Claude Code runs an installed plugin from <plugins>/cache/<marketplace>/<plugin>/<version>
    clone, scripts = tmp_path / "clone", tmp_path / "plugins/cache/teams/agent-team/1.0.0/scripts"
    scripts.mkdir(parents=True)
    shutil.copy(PLUGIN / "scripts/proxy.py", scripts / "proxy.py")
    (tmp_path / "plugins/known_marketplaces.json").write_text(json.dumps(
        {"teams": {"source": {"source": "directory", "path": str(clone)}, "installLocation": str(clone)}}))  # fmt: skip
    assert runpy.run_path(str(scripts / "proxy.py"))["OURS"] == clone / ".env"


def test_a_proxy_file_named_by_a_relative_path_is_named_to_the_seats_by_its_full_path(tmp_path, monkeypatch):
    (tmp_path / "proxy.env").write_text("LANE_PROXY=http://proxy.example\nLANE_PROXY_KEY=k\n")
    monkeypatch.chdir(tmp_path)  # the launcher's folder: the seats start in the repo's
    assert orchestra.proxy.setting({"AGENT_TEAM_PROXY_ENV": "proxy.env"}) == tmp_path / "proxy.env"


def test_a_proxy_file_that_is_not_text_holds_no_proxy(tmp_path):
    (tmp_path / "proxy.env").write_bytes(b"LANE_PROXY=\xff\xfe\n")
    assert orchestra.proxy.setting({"AGENT_TEAM_PROXY_ENV": str(tmp_path / "proxy.env")}) is None


def test_the_checkers_claude_goes_to_the_proxy_too(seat, proxy, monkeypatch):
    """checker.py's one-shot claude -p is no seat, but it runs on the same login as one."""
    import checker

    settings(seat, proxy)
    (seat["tmp"] / "bin" / "claude").write_text(f"""#!{sys.executable}
import json, os
said = {{"url": os.environ.get("ANTHROPIC_BASE_URL"), "own": os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")}}
print(json.dumps({{"structured_output": {{"mistakes": [said]}}}}))
""")
    for name, value in seat["env"].items():
        monkeypatch.setenv(name, value)
    assert checker.answer("sonnet", "text", {}) == [{"url": proxy, "own": None}]


@pytest.mark.parametrize("argv", [["--run", "RUN", "--seat", "agent1", "--session", "s", "FILE"],
                                  ["--seat", "agent1", "--run", "RUN", "FILE", "--session", "s"]])
def test_a_checker_with_no_answer_tells_the_orchestrator_once_until_an_answer_comes(seat, monkeypatch, argv):
    """Claude replies as a signed-out one does: its words in `result`, and an id that is new every time."""
    import board
    import checker

    run, said, reply = seat["run"], seat["tmp"] / "session.jsonl", seat["tmp"] / "reply"
    run.mkdir()
    shutil.copy(Path(__file__).parent / "fixtures" / "team-agents.json", run / "agents.json")
    claude = seat["tmp"] / "bin" / "claude"
    claude.write_text(f"#!/bin/sh\ncat >/dev/null\nsed \"s/ID/$$/\" {reply}\n")
    for name, value in seat["env"].items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("TEAM_SEAT", "orchestrator")  # its own checks run as it: the first to fail may be one
    monkeypatch.setattr(checker, "SETTLE", 0)
    told: list[str] = []
    works = [False, True]  # the first message does not go
    monkeypatch.setattr(checker.minder, "send", lambda run, to, text: told.append(text) or (works.pop(0) if works else True))

    def checked(answer: str) -> int:
        reply.write_text(answer)
        with said.open("a") as f:
            f.write(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "Tests pass."}]}}) + "\n")
        return checker.main([w.replace("RUN", str(run)).replace("FILE", str(said)) for w in argv])

    signed_out = '{"is_error": true, "result": "Not logged in - Please run /login", "uuid": "ID"}'
    limit = '{"is_error": true, "result": "limit reached, key sk-ant-' + "a1" * 15 + '", "uuid": "ID"}'
    fine = '{"structured_output": {"mistakes": []}, "uuid": "ID"}'
    assert checked(signed_out) == 2
    assert told == ["the mistake checker gets no answer, so no seat's mistakes are called out: Not logged in - Please run /login"]
    assert checked(signed_out) == 2 and told.pop() == told[0]  # it did not go, so it is sent again
    assert [checked(signed_out), checked(limit)] == [2, 2] and len(told) == 1
    waits = checker.fcntl.flock
    monkeypatch.setattr(checker.fcntl, "flock", lambda *a: (_ for _ in ()).throw(BlockingIOError()))
    assert checked(signed_out) == 0  # another check waits, so this one asks nothing: the outage goes on
    monkeypatch.setattr(checker.fcntl, "flock", waits)
    assert checked(signed_out) == 2 and len(told) == 1
    assert checked(fine) == 0 and len(told) == 1
    assert checked(limit) == 2 and len(told) == 2 and "sk-ant-" not in told[1]
    monkeypatch.setattr(board, "change", lambda *a, **k: (_ for _ in ()).throw(board.BoardError("the team has ended")))
    (run / "locks" / "checker-down").unlink()
    assert checked(fine) == 2 and len(told) == 2  # the board's refusal is no outage of the checker


def test_the_local_reviewers_claude_goes_to_the_proxy_too(seat, proxy, monkeypatch):
    """review.py's claude -p reviews a ticket's diff on the same login a seat has."""
    import shutil
    import board
    import review

    settings(seat, proxy)
    seen = seat["tmp"] / "seen"
    (seat["tmp"] / "bin" / "claude").write_text(
        f"#!/bin/sh\ncat >/dev/null\necho \"$ANTHROPIC_BASE_URL ${{CLAUDE_CODE_OAUTH_TOKEN:-none}}\" > {seen}\necho 'no defects'\n")
    for name, value in seat["env"].items():
        monkeypatch.setenv(name, value)
    seat["run"].mkdir()
    shutil.copy(Path(__file__).parent / "fixtures" / "team-agents.json", seat["run"] / "agents.json")
    monkeypatch.setenv("BOARD_LIVE", "0")
    monkeypatch.setattr(board, "workdir", lambda t: str(seat["work"]))
    monkeypatch.setattr(board, "git", lambda path, *a: "+x = 1\n")
    assert board.main(["--run", str(seat["run"]), "--seat", "orchestrator", "add", "fix the page"]) == 0
    assert review.main(["--run", str(seat["run"]), "--seat", "agent1", "T1"]) == 0
    assert seen.read_text().split() == [proxy, "none"]
