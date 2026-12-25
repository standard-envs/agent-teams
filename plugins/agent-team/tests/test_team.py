"""team: roster, status, send, clear, peek, tally and init, driven through a fake `tmux` first on PATH."""

from __future__ import annotations

import itertools
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import team as ht
import board
from test_board_rules import run  # noqa: F401  (a fixture)
from test_cmux import CODEX_MENU

FIXTURE = Path(__file__).parent / "fixtures" / "team-agents.json"

# Records every call to calls.jsonl; capture-pane serves panes/<target>.txt; targets listed in
# `missing` fail display-message; FAKE_TMUX_FAIL_SEND makes send-keys fail; each Enter sent to a
# target with enters/<target>.json shows the next screen of the list in it.
FAKE_TMUX = r"""#!{python}
import json, os, sys
from pathlib import Path

state = Path(os.environ["FAKE_TMUX_STATE"])
argv = sys.argv[1:]
with (state / "calls.jsonl").open("a") as f:
    f.write(json.dumps({{"argv": argv}}) + "\n")
args = argv[2:] if argv[:1] == ["-L"] else argv
target = args[args.index("-t") + 1] if "-t" in args else ""
if args[0] == "display-message":
    missing = (state / "missing").read_text().split() if (state / "missing").exists() else []
    if target in missing:
        sys.stderr.write("can't find pane\n")
        sys.exit(1)
    print(target)
elif args[0] == "capture-pane":
    pane = state / "panes" / (target + ".txt")
    sys.stdout.write(pane.read_text() if pane.exists() else "> \n")
elif args[0] == "send-keys":
    if os.environ.get("FAKE_TMUX_FAIL_SEND"):
        sys.exit(1)
    queued = state / "enters" / (target + ".json")
    if args[-1] == "Enter" and queued.exists():
        screens = json.loads(queued.read_text())
        if screens:
            (state / "panes" / (target + ".txt")).write_text(screens.pop(0))
            queued.write_text(json.dumps(screens))
"""

IDLE = "some earlier output\n\n> \n  ? for shortcuts\n"
# Records its argv to scp.jsonl; serves the file that scp-files.json maps the source spec to, else
# fails the way scp does.
FAKE_SCP = r"""#!{python}
import json, os, shutil, sys
from pathlib import Path

state = Path(os.environ["FAKE_TMUX_STATE"])
argv = sys.argv[1:]
with (state / "scp.jsonl").open("a") as f:
    f.write(json.dumps(argv) + "\n")
served = state / "scp-files.json"
files = json.loads(served.read_text()) if served.exists() else {{}}
src, dest = argv[-2], argv[-1]
if src not in files:
    sys.stderr.write("scp: " + src.split(":", 1)[1] + ": No such file or directory\n")
    sys.exit(1)
shutil.copyfile(files[src], dest)
"""

BUSY_BY = {
    "claude": "doing a thing\n  \u23f5\u23f5 bypass permissions on (shift+tab to cycle) \u00b7 esc to interrupt\n",
    "codex": "output\n\n  gpt-6.2-sol high \u00b7 Working \u00b7 ~/x\n",
    "agy": "output\n\u280b Generating...\n> \n",
    "grok": "output\n\u2819 Waiting for response\n> \n",
}
BUSY = BUSY_BY["claude"]
# Codex since its new status row: the busy line over its prompt
CODEX_WORKING = "output\n\n• Working (7s • esc to interrupt)\n\n› Ask Codex to do anything\n"


@pytest.fixture
def env(tmp_path, monkeypatch):
    state = tmp_path / "tmux-state"
    (state / "panes").mkdir(parents=True)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "tmux"
    fake.write_text(FAKE_TMUX.format(python=sys.executable))
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    fake_scp = bindir / "scp"
    fake_scp.write_text(FAKE_SCP.format(python=sys.executable))
    fake_scp.chmod(fake_scp.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bindir}:{__import__('os').environ['PATH']}")
    monkeypatch.setenv("FAKE_TMUX_STATE", str(state))
    monkeypatch.setenv(
        "HOME", str(tmp_path / "home")
    )  # a ~/ roster is never a real local file
    monkeypatch.delenv("TEAM_TMUX", raising=False)
    monkeypatch.delenv("TEAM_RUN", raising=False)
    monkeypatch.delenv("TEAM_FROM", raising=False)
    monkeypatch.delenv("TEAM_SEAT", raising=False)
    monkeypatch.delenv("TEAM_PAUSE", raising=False)
    run = tmp_path / "run"
    run.mkdir()
    shutil.copy(FIXTURE, run / "agents.json")
    return type("Env", (), {"state": state, "run": run, "tmp": tmp_path})


def calls(env):
    f = env.state / "calls.jsonl"
    return [json.loads(ln) for ln in f.read_text().splitlines()] if f.exists() else []


def keys(env):
    """The send-keys calls, with the `-L socket` prefix dropped."""
    return [
        c["argv"][2:] for c in calls(env) if "argv" in c and c["argv"][2] == "send-keys"
    ]


def pane(env, target, text):
    (env.state / "panes" / f"{target}.txt").write_text(text)


def team(env, *argv, sleep=None):
    return ht.main(["--run", str(env.run), *argv], sleep=sleep or (lambda s: None))


def logged_sleep(env):
    def sleep(seconds):
        with (env.state / "calls.jsonl").open("a") as f:
            f.write(json.dumps({"sleep": seconds}) + "\n")

    return sleep


# --------------------------------------------------------------------------------------- roster


def test_roster_dict_shape(env, capsys):
    assert team(env, "roster", "--json") == 0
    rows = json.loads(capsys.readouterr().out)
    assert [r["tab"] for r in rows] == [
        "orchestrator",
        "agent1",
        "agent2",
        "agent4",
        "agent7",
        "agent10",
    ]
    assert {r["tab"]: r["harness"] for r in rows} == {
        "orchestrator": "claude",
        "agent1": "claude",
        "agent2": "claude",
        "agent4": "codex",
        "agent7": "agy",
        "agent10": "grok",
    }
    assert (
        rows[3]["target"] == "%27"
        and rows[3]["model"] == "gpt-6.2-sol"
        and rows[0]["role"] == "orchestrator"
    )


def test_roster_list_shape(env, capsys):
    agents = list(json.loads(FIXTURE.read_text())["agents"].values())
    (env.run / "agents.json").write_text(json.dumps(agents))
    assert team(env, "roster") == 0
    out = capsys.readouterr().out
    assert "agent4" in out and "codex" in out and "%27" in out
    assert team(env, "send", "agent4", "hi") == 0
    assert calls(env)[0]["argv"][:2] == [
        "-L",
        "default",
    ]  # no tmux_socket in a list: the default socket


def test_unknown_tab_and_missing_run(env, capsys):
    assert team(env, "peek", "agent99") == 2
    assert "unknown tab" in capsys.readouterr().err
    assert ht.main(["roster"]) == 2
    assert "TEAM_RUN" in capsys.readouterr().err


def test_run_from_env_and_socket(env, monkeypatch, capsys):
    monkeypatch.setenv("TEAM_RUN", str(env.run))
    assert ht.main(["status"]) == 0
    assert calls(env)[0]["argv"][:2] == ["-L", "default"]
    # --run is also accepted after the subcommand
    assert ht.main(["roster", "--run", str(env.run)]) == 0


def test_tmux_command_from_env(env, monkeypatch):
    monkeypatch.setenv("TEAM_TMUX", "tmux --marker")
    team(env, "status")
    assert calls(env)[0]["argv"][:3] == ["--marker", "-L", "default"]


# --------------------------------------------------------------------------------------- status


def test_status_idle_busy_missing(env, capsys):
    pane(env, "%24", IDLE)
    pane(env, "%25", BUSY)
    (env.state / "missing").write_text("%27")
    assert team(env, "status") == 1
    out = dict(ln.split() for ln in capsys.readouterr().out.splitlines()[1:])
    assert (
        out["agent1"] == "idle"
        and out["agent2"] == "busy"
        and out["agent4"] == "missing"
    )


def state_of(env, tab):
    return ht.pane_state(
        ht.Tmux("default"), ht.load_roster(env.run / "agents.json").find(tab)
    )


TARGETS = {"agent1": "%24", "agent4": "%27", "agent7": "%30", "agent10": "%33"}


@pytest.mark.parametrize(
    "tab,text",
    [
        ("agent1", BUSY_BY["claude"]),
        ("agent4", BUSY_BY["codex"]),
        ("agent4", CODEX_WORKING),
        ("agent4", "out\n\n• Working (1m 05s • esc to interrupt)\n\n› Ask Codex to do anything\n"),
        ("agent7", BUSY_BY["agy"]),
        ("agent7", "out\n⠙ Running command: ls\n> \n"),
        ("agent7", "out\n  esc to cancel\n> \n"),
        ("agent10", BUSY_BY["grok"]),
        ("agent10", "out\n⠋ Thinking\n> \n"),
    ],
)
def test_busy_shape_per_harness(env, tab, text):
    pane(env, TARGETS[tab], text)
    assert state_of(env, tab) == "busy"


@pytest.mark.parametrize(
    "tab,text",
    [
        (
            "agent1",
            "Working tree clean\n> \n  ⏵⏵ bypass permissions on (shift+tab to cycle)\n",
        ),
        ("agent1", "Generating a report is done\nWaiting for response from you\n"),
        ("agent4", "Working tree clean\n  gpt-6.2-sol high · Ready · /x\n"),
        ("agent4", "I am Working on it\nesc to interrupt is a Claude thing\n"),
        ("agent4", "• Working on the docs was the plan\n\n› Ask Codex to do anything\n"),
        ("agent4", "output\n\n› Ask Codex to do anything\n"),
        ("agent7", "Working tree clean\nGenerating docs is next\nesc to dismiss\n> \n"),
        ("agent10", "Working tree clean\nWaiting for response is a phrase\n> \n"),
    ],
)
def test_plain_reply_text_is_not_busy(env, tab, text):
    pane(env, TARGETS[tab], text)
    assert state_of(env, tab) == "idle"


def test_busy_shape_far_up_is_not_busy(env):
    pane(env, "%24", BUSY_BY["claude"] + "line\n" * 8)
    assert state_of(env, "agent1") == "idle"
    pane(env, "%24", BUSY_BY["claude"] + "line\n" * 7)
    assert state_of(env, "agent1") == "busy"


# ----------------------------------------------------------------------------------------- send


def test_send_text_then_enter_as_two_calls_with_a_pause(env, capsys):
    pane(env, "%27", IDLE)
    assert (
        team(
            env,
            "send",
            "agent4",
            "run the gate for foo",
            "--from",
            "orchestrator",
            sleep=logged_sleep(env),
        )
        == 0
    )
    seq = [c.get("argv", c) for c in calls(env)]
    sends = [
        i for i, c in enumerate(seq) if isinstance(c, list) and c[2] == "send-keys"
    ]
    assert len(sends) == 2
    assert seq[sends[0]][2:] == [
        "send-keys",
        "-t",
        "%27",
        "-l",
        "--",
        "[from orchestrator] run the gate for foo",
    ]
    assert seq[sends[1]][2:] == ["send-keys", "-t", "%27", "Enter"]
    assert seq[sends[0] + 1] == {"sleep": 1.0} and sends[1] == sends[0] + 2
    row = json.loads((env.run / "messages.jsonl").read_text())
    assert (
        row["from"] == "orchestrator"
        and row["to"] == "agent4"
        and row["chars"] == 20
        and row["file"] is None
    )
    assert row["utc"].endswith("Z")


def test_pause_from_env(env, monkeypatch):
    monkeypatch.setenv("TEAM_PAUSE", "0.25")
    seen = []
    team(env, "send", "agent4", "hi", sleep=seen.append)
    assert seen == [0.25]


def test_send_message_from_stdin(env, monkeypatch):
    import io

    monkeypatch.setattr(sys, "stdin", io.StringIO("from stdin\n"))
    assert team(env, "send", "agent4", "-", "--from", "agent2") == 0
    assert keys(env)[0][-1] == "[from agent2] from stdin"


@pytest.mark.parametrize(
    "tab,target", [("agent4", "%27"), ("agent7", "%30"), ("agent10", "%33")]
)
def test_send_types_into_a_busy_non_claude_seat_for_its_own_queue(env, capsys, tab, target):
    pane(
        env,
        target,
        BUSY_BY[{"agent4": "codex", "agent7": "agy", "agent10": "grok"}[tab]],
    )
    assert team(env, "send", tab, "hello", "--from", "agent2") == 0
    assert "queued" in capsys.readouterr().out
    assert [k[-1] for k in keys(env)] == ["[from agent2] hello", "Enter"]
    assert (env.run / "messages.jsonl").exists()


def test_send_to_busy_claude_is_queued(env, capsys):
    pane(env, "%25", BUSY)
    assert team(env, "send", "agent2", "hello") == 0
    assert "queued, not delivered" in capsys.readouterr().out
    assert [k[-1] for k in keys(env)] == ["[from orchestrator] hello", "Enter"]
    assert (env.run / "messages.jsonl").exists()
    pane(env, "%25", IDLE)
    team(env, "send", "agent2", "again")
    assert "queued" not in capsys.readouterr().out


def test_concurrent_sends_to_one_tab_never_interleave(env):
    import threading
    import time

    sleep = lambda s: time.sleep(0.15)
    threads = [
        threading.Thread(
            target=team,
            args=(env, "send", "agent4", f"msg {i}", "--from", f"s{i}"),
            kwargs={"sleep": sleep},
        )
        for i in range(2)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    sent = [k[-1] for k in keys(env)]
    assert len(sent) == 4
    assert sent[1] == sent[3] == "Enter"
    assert (
        sent[0] != sent[2]
        and sent[0].startswith("[from s")
        and sent[2].startswith("[from s")
    )
    assert len((env.run / "messages.jsonl").read_text().splitlines()) == 2


def test_a_send_past_the_lock_wait_is_queued_not_delivered(env, monkeypatch, capsys):
    import fcntl

    (env.run / "locks").mkdir()
    monkeypatch.setenv("TEAM_LOCK_WAIT", "0.2")
    with (env.run / "locks" / "agent4.lock").open("a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert team(env, "send", "agent4", "hi") == ht.PARKED
        said = capsys.readouterr().out
        assert team(env, "clear", "agent4") == 1
        assert team(env, "send", "agent1", "other tab is not blocked") == 0
    assert "lock" in capsys.readouterr().err
    assert said.startswith("queued, not delivered: agent4: another sender held the pane lock")
    parked = next((env.run / "msgs").glob("*-agent4-queued.md"))
    assert parked.read_text() == "[from orchestrator] hi\n" and str(parked) in said
    logged = json.loads((env.run / "messages.jsonl").read_text().splitlines()[0])
    assert logged["to"] == "agent4" and logged["how"].startswith("queued, not delivered")
    assert [k[-1] for k in keys(env)][-2:] == [
        "[from orchestrator] other tab is not blocked",
        "Enter",
    ]
    assert len(keys(env)) == 2


def test_a_parked_message_is_named_on_the_ticket_its_seat_holds(run, capsys):
    from test_board_rules import b

    b(run, "add", "work 1", "--class", "build", "--seat", "orchestrator")
    assert b(run, "take", "T1", "--seat", "agent2") == 0
    assert ht.park(run, "agent2", "orchestrator", "hi", "agent2: lock held") == ht.PARKED
    notes = [e["text"] for e in board.read_events(run)[0] if e["op"] == "note"]
    assert notes and notes[-1].startswith("message from orchestrator not delivered (pane lock held): msgs/")
    assert "a note on T1 names it" in capsys.readouterr().out


def test_two_messages_parked_in_one_second_are_both_kept(run, monkeypatch):
    monkeypatch.setattr(ht, "utc_stamp", lambda: "20261210T000000Z")
    ht.park(run, "agent2", "orchestrator", "first", "agent2: lock held")
    ht.park(run, "agent2", "pr-queue", "second", "agent2: lock held")
    kept = sorted(f.read_text() for f in (run / "msgs").glob("*-agent2-queued*.md"))
    assert kept == ["[from orchestrator] first\n", "[from pr-queue] second\n"]


def test_a_parked_message_counts_as_not_sent_so_the_minder_tries_again(run, monkeypatch):
    import minder

    done = lambda code: lambda *a, **k: subprocess.CompletedProcess(a, code, "", "")  # noqa: E731
    monkeypatch.setattr(minder, "complain", lambda text: None)
    monkeypatch.setattr(minder.subprocess, "run", done(ht.PARKED))
    assert ht.PARKED not in (0, ht.UNSEEN) and minder.send(run, "agent2", "hi") is False
    monkeypatch.setattr(minder.subprocess, "run", done(ht.UNSEEN))
    assert minder.send(run, "agent2", "hi") is True


def test_send_refuses_missing_pane_even_with_force(env, capsys):
    (env.state / "missing").write_text("%25")
    assert team(env, "send", "agent2", "hello", "--force") == 1
    assert "missing" in capsys.readouterr().err
    assert keys(env) == []


def test_long_message_goes_to_a_file(env):
    long = "x" * 601
    assert team(env, "send", "agent1", long, "--from", "agent2") == 0
    files = list((env.run / "msgs").glob("*-agent1.md"))
    assert len(files) == 1 and files[0].read_text() == long + "\n"
    line = keys(env)[0][-1]
    assert line == f"[from agent2] Message in {files[0].resolve()}; read it in full."
    row = json.loads((env.run / "messages.jsonl").read_text())
    assert row["file"] == str(files[0].resolve()) and row["chars"] == 601


def test_600_chars_stay_inline(env):
    assert team(env, "send", "agent1", "y" * 600) == 0
    assert not (env.run / "msgs").exists()
    assert keys(env)[0][-1].endswith("y" * 600)


def test_multiline_message_goes_to_a_file_and_one_line_is_sent(env):
    assert team(env, "send", "agent1", "line one\nline two") == 0
    (f,) = (env.run / "msgs").glob("*-agent1.md")
    assert f.read_text() == "line one\nline two\n"
    sent = keys(env)
    assert len(sent) == 2 and "\n" not in sent[0][-1]


def test_two_long_messages_in_one_second_do_not_overwrite(env, monkeypatch):
    monkeypatch.setattr(
        ht, "utc_stamp", lambda: "20261118T120000Z"
    )  # the same second, always
    team(env, "send", "agent1", "a\nb")
    team(env, "send", "agent1", "c\nd")
    assert len(list((env.run / "msgs").glob("*-agent1*.md"))) == 2


def test_default_sender_and_env_sender(env, monkeypatch):
    team(env, "send", "agent1", "hi")
    assert keys(env)[0][-1] == "[from orchestrator] hi"
    monkeypatch.setenv("TEAM_FROM", "agent7")
    team(env, "send", "agent1", "hi")
    assert keys(env)[2][-1] == "[from agent7] hi"


def test_a_seat_orchestra_started_signs_with_its_team_seat(env, monkeypatch):
    monkeypatch.setenv("TEAM_SEAT", "agent7")
    team(env, "send", "agent1", "hi")
    assert keys(env)[0][-1] == "[from agent7] hi"


def test_the_harness_is_the_cli_even_from_a_full_path():
    raw = {
        "tab_title": "agent1",
        "tmux_target": "a:1",
        "command": "/opt/homebrew/bin/claude -c",
    }
    assert ht.Agent(raw).harness == "claude"
    assert ht.Agent({**raw, "command": "", "cli": "codex"}).harness == "codex"


@pytest.mark.parametrize(
    "bad",
    [
        "\x1b[2J",
        "a\x00b",
        "bell\x07",
        "x\x7fy",
        "c1\x85",
        "ls\u2028x",
        "ps\u2029x",
        "back\x08",
    ],
)
def test_control_characters_in_the_message_are_refused(env, capsys, bad):
    assert team(env, "send", "agent1", f"hello {bad} there") == 2
    assert "control character" in capsys.readouterr().err
    assert calls(env) == [] and not (env.run / "messages.jsonl").exists()


@pytest.mark.parametrize("bad", ["\x1b[31m", "x\u2028", "y\x85"])
def test_control_characters_in_the_sender_are_refused(env, monkeypatch, capsys, bad):
    assert team(env, "send", "agent1", "hi", "--from", f"s{bad}") == 2
    monkeypatch.setenv("TEAM_FROM", f"s{bad}")
    assert team(env, "send", "agent1", "hi") == 2
    # even when the message itself would go to a file
    assert team(env, "send", "agent1", "a\nb") == 2
    assert calls(env) == [] and not (env.run / "msgs").exists()


def test_tab_and_newline_stay_allowed(env):
    assert team(env, "send", "agent1", "a\tb") == 0
    assert team(env, "send", "agent1", "a\r\nb") == 0
    (f,) = (env.run / "msgs").glob("*.md")
    assert f.read_text() == "a\nb\n"


def test_pointer_file_name_is_sanitized_like_the_lock(env):
    agents = json.loads(FIXTURE.read_text())
    agents["agents"]["agent1"]["tab_title"] = "ag/ent 1:x"
    (env.run / "agents.json").write_text(json.dumps(agents))
    assert team(env, "send", "ag/ent 1:x", "a\nb") == 0
    (f,) = (env.run / "msgs").glob("*.md")
    assert f.name.endswith("-ag_ent_1_x.md")
    assert (env.run / "locks" / "ag_ent_1_x.lock").exists()


def test_unwritable_msgs_dir_is_an_error_and_releases_the_lock(env, capsys):
    (env.run / "msgs").write_text("a file where the directory should be")
    assert team(env, "send", "agent1", "a\nb") == 2
    assert "cannot write the message file" in capsys.readouterr().err
    assert keys(env) == []
    # the lock was released: an inline send to the same tab goes straight through
    assert team(env, "send", "agent1", "inline") == 0


def test_tmux_send_failure_is_an_environment_error(env, monkeypatch, capsys):
    monkeypatch.setenv("FAKE_TMUX_FAIL_SEND", "1")
    assert team(env, "send", "agent1", "hi") == 2
    assert "send-keys failed" in capsys.readouterr().err
    assert not (env.run / "messages.jsonl").exists()


# ---------------------------------------------------------------------------------------- clear


@pytest.mark.parametrize(
    "tab,target,command",
    [
        ("agent1", "%24", "/clear"),
        ("agent4", "%27", "/new"),
        ("agent7", "%30", "/clear"),
        ("agent10", "%33", "/clear"),
    ],
)
def test_clear_per_harness(env, tab, target, command):
    assert team(env, "clear", tab, sleep=logged_sleep(env)) == 0
    sent = keys(env)
    assert sent[0] == ["send-keys", "-t", target, "-l", "--", command]
    assert sent[1] == ["send-keys", "-t", target, "Enter"]
    assert {"sleep": 1.0} in calls(env)


def test_clear_refuses_busy_unless_forced(env, capsys):
    pane(env, "%27", BUSY_BY["codex"])
    assert team(env, "clear", "agent4") == 1
    assert keys(env) == []
    assert team(env, "clear", "agent4", "--force") == 0
    assert keys(env)[0][-1] == "/new"


def test_clear_presses_enter_on_the_menu_a_codex_seat_opens_in_tmux(env, capsys):
    (env.state / "enters").mkdir()
    (env.state / "enters" / "%27.json").write_text(json.dumps([CODEX_MENU, IDLE]))
    assert team(env, "clear", "agent4") == 0
    assert [k[-1] for k in keys(env)] == ["/new", "Enter", "Enter"]
    assert capsys.readouterr().out.strip() == "cleared agent4 (/new)"


def test_clear_unknown_harness(env, capsys):
    agents = json.loads(FIXTURE.read_text())
    agents["agents"]["agent4"]["command"] = "mystery --x"
    (env.run / "agents.json").write_text(json.dumps(agents))
    assert team(env, "clear", "agent4") == 2
    assert "no clear command" in capsys.readouterr().err


# ----------------------------------------------------------------------------------------- peek


def test_peek_last_non_blank_lines(env, capsys):
    pane(env, "%24", "\n".join(f"line {i}" if i % 2 else "" for i in range(40)) + "\n")
    assert team(env, "peek", "agent1", "-n", "3") == 0
    assert capsys.readouterr().out.splitlines() == ["line 35", "line 37", "line 39"]


def test_peek_defaults_to_30_lines(env, capsys):
    pane(env, "%24", "".join(f"line {i}\n" for i in range(100)))
    assert team(env, "peek", "agent1") == 0
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 30 and out[0] == "line 70" and out[-1] == "line 99"


def test_peek_missing_pane(env, capsys):
    (env.state / "missing").write_text("%24")
    assert team(env, "peek", "agent1") == 1


# ----------------------------------------------------------------------------------------- tally


def ledger(env, rows):
    (env.run / "ledger.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


DATASETS = itertools.count()


def row(
    tab,
    step,
    outcome,
    rework=0,
    later=0,
    start="2026-11-18T10:00:00Z",
    end="2026-11-18T10:30:00Z",
    rnd=1,
    model="m",
    dataset=None,
):
    # each call is its own assignment unless a dataset is given
    dataset = dataset or f"d{next(DATASETS)}"
    return {
        "round": rnd, "dataset": dataset, "step": step, "tab": tab, "model": model,
        "started": start, "ended": end, "outcome": outcome,
        "rework_rounds": rework, "defects_found_later": later,
    }  # fmt: skip


def test_tally_numbers(env, capsys):
    ledger(
        env,
        [
            row(
                "agent2",
                "build",
                "pass",
                0,
                0,
                end="2026-11-18T10:20:00Z",
                model="sonnet",
            ),
            row(
                "agent2",
                "build",
                "pass",
                2,
                1,
                end="2026-11-18T11:00:00Z",
                model="sonnet",
            ),
            row(
                "agent2",
                "build",
                "fail",
                1,
                0,
                end="2026-11-18T10:40:00Z",
                model="sonnet",
            ),
            row("agent2", "build", None, 0, 0, end=None, model="sonnet"),
            row(
                "agent1",
                "review",
                "pass",
                0,
                0,
                end="2026-11-18T10:10:00Z",
                model="opus",
            ),
            row(
                "agent1",
                "review",
                "escalated",
                1,
                2,
                end="2026-11-18T10:50:00Z",
                model="opus",
            ),
            row("agent1", "build", "pass", 0, 0, rnd=2, model="opus"),
        ],
    )
    assert team(env, "tally", "--json") == 0
    t = json.loads(capsys.readouterr().out)
    a2 = t["by_tab"]["agent2"]
    assert a2["assignments"] == 4 and a2["open"] == 1 and a2["closed"] == 3
    assert a2["first_try_pass"] == 1 and a2["first_try_rate"] == 0.333
    assert a2["mean_rework_rounds"] == 1.0 and a2["defects_found_later"] == 1
    assert a2["median_minutes"] == 40.0 and a2["models"] == [
        "sonnet"
    ]  # durations 20, 60, 40
    build = t["by_step"]["build"]
    assert (
        build["assignments"] == 5
        and build["first_try_pass"] == 2
        and build["closed"] == 4
    )
    review = t["by_step"]["review"]
    assert (
        review["first_try_pass"] == 1
        and review["defects_found_later"] == 2
        and review["median_minutes"] == 30.0
    )
    assert t["rows"] == 7 and t["round"] is None

    assert team(env, "tally", "--round", "2", "--json") == 0
    t2 = json.loads(capsys.readouterr().out)
    assert t2["rows"] == 1 and list(t2["by_tab"]) == ["agent1"] and t2["round"] == "2"


def test_tally_text_output(env, capsys):
    ledger(
        env,
        [
            row("agent2", "build", "pass", model="sonnet"),
            row("agent2", "build", "fail", 1, model="sonnet"),
        ],
    )
    assert team(env, "tally") == 0
    out = capsys.readouterr().out
    assert "per tab" in out and "per step" in out
    line = next(ln for ln in out.splitlines() if ln.startswith("agent2"))
    assert line.split() == [
        "agent2",
        "sonnet",
        "2",
        "0",
        "1/2",
        "(50%)",
        "0.5",
        "0",
        "30m",
    ]


@pytest.mark.parametrize("key", ["rework_rounds", "defects_found_later"])
@pytest.mark.parametrize("bad", ["2", True, [1], {"n": 1}])
def test_tally_rejects_non_numeric_counts(env, capsys, key, bad):
    good = row("agent2", "build", "pass")
    broken = {**row("agent2", "build", "pass", start="2026-11-18T12:00:00Z"), key: bad}
    ledger(env, [good, broken])
    assert team(env, "tally") == 2
    err = capsys.readouterr().err
    assert "line 2" in err and key in err


def test_tally_null_or_absent_counts_are_zero(env, capsys):
    a = row("agent2", "build", "pass")
    b = {
        **row("agent2", "build", "pass", start="2026-11-18T12:00:00Z"),
        "rework_rounds": None,
    }
    del b["defects_found_later"]
    ledger(env, [a, b])
    assert team(env, "tally", "--json") == 0
    t = json.loads(capsys.readouterr().out)["by_tab"]["agent2"]
    assert t["first_try_pass"] == 2 and t["defects_found_later"] == 0


def test_tally_last_row_per_assignment_wins(env, capsys):
    opened = row("agent2", "build", None, end=None)
    closed = {
        **opened,
        "ended": "2026-11-18T10:45:00Z",
        "outcome": "pass",
        "rework_rounds": 1,
    }
    later = {**closed, "defects_found_later": 2}
    other = row(
        "agent2",
        "build",
        "pass",
        start="2026-11-18T13:00:00Z",
        end="2026-11-18T13:30:00Z",
    )
    ledger(env, [opened, closed, other, later])
    assert team(env, "tally", "--json") == 0
    t = json.loads(capsys.readouterr().out)
    assert t["rows"] == 2
    a2 = t["by_tab"]["agent2"]
    assert a2["assignments"] == 2 and a2["open"] == 0
    assert a2["defects_found_later"] == 2 and a2["first_try_pass"] == 1
    assert a2["median_minutes"] == 37.5  # 45 and 30
    # a different round or dataset is a different assignment
    ledger(env, [opened, {**closed, "dataset": "e"}, {**closed, "round": 2}])
    team(env, "tally", "--json")
    assert json.loads(capsys.readouterr().out)["rows"] == 3


def test_tally_empty_and_bad_ledger(env, capsys):
    ledger(env, [])
    assert team(env, "tally") == 0
    (env.run / "ledger.jsonl").write_text('{"outcome": "pass"}\nnot json\n')
    assert team(env, "tally") == 2 and "line 2" in capsys.readouterr().err
    ledger(env, [row("agent2", "build", "done")])
    assert team(env, "tally") == 2 and "outcome" in capsys.readouterr().err
    (env.run / "ledger.jsonl").unlink()
    assert team(env, "tally") == 2


# ------------------------------------------------------------------------------------------ init


def test_new_run_defaults_allow_high_seats_for_hard_database_and_review(env):
    new = env.tmp / "rounds" / "defaults"
    assert ht.main(["init", str(new), "--roster", str(FIXTURE)]) == 0
    (new / "lineup.json").write_text(json.dumps({
        "agents": {
            "high": {"model_window": "high"},
            "medium": {"model_window": "medium"},
        },
        "rungs": {"HIGH": ["high"], "MEDIUM": ["medium"]},
    }))
    for cls in ("hard", "database", "review"):
        ticket = {"id": "T1", "class": cls}
        assert board.class_rung(new, cls) == "HIGH"
        assert board.above(new, "high", ticket) is None
        assert "rung HIGH" in board.above(new, "medium", ticket)
    assert board.class_rung(new, "build") == "MEDIUM"


def test_init_creates_the_run_from_the_templates(env, capsys):
    new = env.tmp / "rounds" / "11-18-26-a"
    assert ht.main(["init", str(new), "--roster", str(FIXTURE)]) == 0
    assert sorted(p.name for p in new.iterdir()) == [
        "README.md", "agents.json", "board.html", "board.md", "brief.md", "ledger.jsonl", "logbook.md", "report-cards.md", "team.toml",
    ]  # fmt: skip
    assert (new / "agents.json").read_bytes() == FIXTURE.read_bytes()
    assert (new / "ledger.jsonl").read_text() == ""
    assert (
        "11-18-26-a" in (new / "team.toml").read_text()
        and "{{" not in (new / "logbook.md").read_text()
    )
    assert 'merge_by = "orchestrator"' in (new / "team.toml").read_text()
    assert "## Waiting on the user" in (new / "board.md").read_text()
    # the brief names the real run folder and tool path, so non-Claude seats can run them
    brief = (new / "brief.md").read_text()
    assert f"--run {new.resolve()}" in brief and str(SCRIPTS.parent / "bin" / "team") in brief
    assert "{{" not in brief
    assert capsys.readouterr().err == ""  # team.toml names only the orchestrator
    # the new run works with the other commands
    assert ht.main(["--run", str(new), "tally"]) == 0


def test_init_refuses_to_overwrite_and_writes_nothing(env, capsys):
    new = env.tmp / "run2"
    new.mkdir()
    (new / "board.md").write_text("mine\n")
    assert ht.main(["init", str(new), "--roster", str(FIXTURE)]) == 1
    assert (new / "board.md").read_text() == "mine\n"
    assert sorted(p.name for p in new.iterdir()) == ["board.md"]
    assert "board.md" in capsys.readouterr().err
    # a second init over a finished one also refuses
    done = env.tmp / "run3"
    assert ht.main(["init", str(done), "--roster", str(FIXTURE)]) == 0
    assert ht.main(["init", str(done), "--roster", str(FIXTURE)]) == 1


def test_init_rejects_a_bad_roster(env, capsys):
    bad = env.tmp / "bad.json"
    bad.write_text("{}")
    assert ht.main(["init", str(env.tmp / "run4"), "--roster", str(bad)]) == 2
    assert not (env.tmp / "run4").exists()
    assert (
        ht.main(["init", str(env.tmp / "run4"), "--roster", str(env.tmp / "nope.json")])
        == 2
    )


# ----------------------------------------------------------------------------------------- team


def launcher_roster(env, run="11-18-26-a", name="roster.json"):
    """A launcher-style roster file with a top-level `run`."""
    data = json.loads(FIXTURE.read_text())
    if run is None:
        data.pop("run", None)
    else:
        data["run"] = run
    path = env.tmp / name
    path.write_text(json.dumps(data, indent=2))
    return path


def meet(env, roster, root=None, *extra):
    return ht.main(
        [
            "team",
            "--roster",
            str(roster),
            "--runs-root",
            str(root or env.tmp / "rounds"),
            *extra,
        ]
    )


def test_team_creates_a_new_run_from_templates(env, capsys):
    roster = launcher_roster(env)
    assert meet(env, roster) == 0
    run = env.tmp / "rounds" / "11-18-26-a"
    out = capsys.readouterr().out.splitlines()
    assert out[0] == str(run)
    assert sorted(p.name for p in run.iterdir()) == [
        "README.md", "agents.json", "board.html", "board.md", "brief.md", "ledger.jsonl", "logbook.md", "report-cards.md", "team.toml",
    ]  # fmt: skip
    assert (run / "agents.json").read_bytes() == roster.read_bytes()
    assert "11-18-26-a" in (run / "team.toml").read_text()
    assert any(ln.startswith("agent4") and "codex" in ln for ln in out)
    assert any(ln.startswith("agent1") and "idle" in ln for ln in out)


def test_team_new_roster_backs_up_the_old_and_keeps_other_files(env, capsys):
    root = env.tmp / "rounds"
    assert meet(env, launcher_roster(env), root) == 0
    run = root / "11-18-26-a"
    (run / "board.md").write_text("board in progress\n")
    (run / "logbook.md").write_text("log in progress\n")
    (run / "ledger.jsonl").write_text('{"round": 1}\n')
    toml = (run / "team.toml").read_text() + "# edited\n"
    (run / "team.toml").write_text(toml)
    old = (run / "agents.json").read_bytes()
    # a restart: same run name, new panes
    data = json.loads(FIXTURE.read_text())
    data["run"] = "11-18-26-a"
    data["agents"]["agent1"]["tmux_target"] = "%99"
    new = env.tmp / "roster2.json"
    new.write_text(json.dumps(data))
    capsys.readouterr()
    assert meet(env, new, root) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0] == str(run) and "%99" in out
    backups = list(run.glob("agents.*.json"))
    assert len(backups) == 1 and backups[0].read_bytes() == old
    assert (run / "agents.json").read_bytes() == new.read_bytes()
    assert (run / "board.md").read_text() == "board in progress\n"
    assert (run / "logbook.md").read_text() == "log in progress\n"
    assert (run / "ledger.jsonl").read_text() == '{"round": 1}\n'
    assert (run / "team.toml").read_text() == toml


def test_team_identical_roster_makes_no_backup(env):
    root = env.tmp / "rounds"
    roster = launcher_roster(env)
    assert meet(env, roster, root) == 0
    assert meet(env, roster, root) == 0
    assert list((root / "11-18-26-a").glob("agents.*.json")) == []


def test_team_two_changes_in_one_second_keep_both_backups(env, monkeypatch):
    monkeypatch.setattr(ht, "utc_stamp", lambda: "20261118T120000Z")
    root = env.tmp / "rounds"
    meet(env, launcher_roster(env), root)
    for i, target in enumerate(["%91", "%92"]):
        data = json.loads(FIXTURE.read_text())
        data["run"] = "11-18-26-a"
        data["agents"]["agent1"]["tmux_target"] = target
        r = env.tmp / f"r{i}.json"
        r.write_text(json.dumps(data))
        assert meet(env, r, root) == 0
    assert len(list((root / "11-18-26-a").glob("agents.*.json"))) == 2


def test_team_missing_run_exits_2(env, capsys):
    assert meet(env, launcher_roster(env, run=None)) == 2
    assert "`run`" in capsys.readouterr().err
    assert not (env.tmp / "rounds").exists()
    blank = launcher_roster(env, run="  ", name="blank.json")
    assert meet(env, blank) == 2
    dots = launcher_roster(env, run="..", name="dots.json")
    assert meet(env, dots) == 2
    assert not (env.tmp / "rounds").exists()


def test_team_run_name_is_sanitized_like_tab_names(env):
    roster = launcher_roster(env, run="../evil run:1")
    assert meet(env, roster) == 0
    assert (env.tmp / "rounds" / ".._evil_run_1" / "agents.json").exists()
    assert not (env.tmp / "evil run:1").exists()


def test_team_missing_pane_exits_1(env, capsys):
    (env.state / "missing").write_text("%27")
    assert meet(env, launcher_roster(env)) == 1
    out = capsys.readouterr().out
    assert any(ln.startswith("agent4") and "missing" in ln for ln in out.splitlines())
    # the run was still created and the path is the first line
    assert out.splitlines()[0] == str(env.tmp / "rounds" / "11-18-26-a")
    assert (env.tmp / "rounds" / "11-18-26-a" / "agents.json").exists()


def scp_calls(env):
    f = env.state / "scp.jsonl"
    return [json.loads(ln) for ln in f.read_text().splitlines()] if f.exists() else []


def serve(env, remote, roster):
    """Make the fake scp serve `roster` for the remote spec `remote` (host:path)."""
    served = env.state / "scp-files.json"
    files = json.loads(served.read_text()) if served.exists() else {}
    files[remote] = str(roster)
    served.write_text(json.dumps(files))


def test_team_local_roster_is_used_without_scp(env, capsys):
    roster = launcher_roster(env)
    assert meet(env, roster) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[1] == f"roster: {roster}"
    assert scp_calls(env) == []


def test_team_expands_tilde_in_a_local_roster_and_rounds_root(env, monkeypatch, capsys):
    home = env.tmp / "home"
    (home / "notes").mkdir(parents=True)
    shutil.copy(launcher_roster(env), home / "notes" / "agents.json")
    monkeypatch.setenv("HOME", str(home))
    args = ["team", "--roster", "~/notes/agents.json", "--runs-root", "~/rounds"]
    assert ht.main(args) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == str(home / "rounds" / "11-18-26-a")
    assert out[1] == f"roster: {home / 'notes' / 'agents.json'}"
    assert (home / "rounds" / "11-18-26-a" / "agents.json").exists()
    assert scp_calls(env) == []


def test_team_missing_local_path_is_fetched_from_mac_keeping_tilde(env, capsys):
    roster = launcher_roster(env)
    spec = "~/notes/CMUX-AGENTS/11-18-26-c/agents.json"
    serve(env, f"mac:{spec}", roster)
    assert meet(env, spec, None, "--remote-host", "mac") == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == str(env.tmp / "rounds" / "11-18-26-a")
    assert out[1] == f"roster: mac:{spec}"
    (call,) = scp_calls(env)
    assert call[:2] == ["-q", f"mac:{spec}"] and len(call) == 3
    run = env.tmp / "rounds" / "11-18-26-a"
    assert (run / "agents.json").read_bytes() == roster.read_bytes()
    assert not Path(call[2]).exists()  # the tmpfile is gone


def test_team_expanded_home_path_is_turned_back_into_tilde(env, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(env.tmp / "server-home"))
    roster = launcher_roster(env)
    serve(env, "mac:~/notes/agents.json", roster)
    spec = str(env.tmp / "server-home" / "notes" / "agents.json")  # the shell expanded ~
    assert meet(env, spec, None, "--remote-host", "mac") == 0
    assert capsys.readouterr().out.splitlines()[1] == "roster: mac:~/notes/agents.json"
    assert [c[1] for c in scp_calls(env)] == ["mac:~/notes/agents.json"]


def test_team_absolute_path_and_remote_host_option(env, capsys):
    roster = launcher_roster(env)
    far = env.tmp / "absent" / "agents.json"  # not on this machine, so it is fetched
    serve(env, f"other:{far}", roster)
    code = ht.main(
        [
            "team",
            "--roster",
            str(far),
            "--remote-host",
            "other",
            "--runs-root",
            str(env.tmp / "rounds"),
        ]
    )
    assert code == 0
    assert capsys.readouterr().out.splitlines()[1] == f"roster: other:{far}"


def test_team_scp_failure_exits_2_with_stderr_tail(env, capsys):
    assert meet(env, "~/nope/agents.json", None, "--remote-host", "mac") == 2
    err = capsys.readouterr().err
    assert err.startswith("team: cannot fetch mac:~/nope/agents.json: ")
    assert "No such file or directory" in err
    assert not (env.tmp / "rounds").exists()


def test_team_fetched_file_that_is_not_json_exits_2(env, capsys):
    bad = env.tmp / "bad.json"
    bad.write_text("not json")
    serve(env, "mac:~/bad.json", bad)
    assert meet(env, "~/bad.json", None, "--remote-host", "mac") == 2
    assert "mac:~/bad.json is not JSON" in capsys.readouterr().err


def test_team_roster_is_required(env, capsys):
    with pytest.raises(SystemExit) as e:
        ht.main(["team", "--runs-root", str(env.tmp / "rounds")])
    assert e.value.code == 2
    assert "--roster" in capsys.readouterr().err


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
def test_team_unreadable_local_roster_exits_2(env, capsys):
    roster = launcher_roster(env)
    roster.chmod(0)
    try:
        assert meet(env, roster) == 2
    finally:
        roster.chmod(0o600)
    assert "cannot read" in capsys.readouterr().err
    assert scp_calls(env) == []


def test_team_filesystem_errors_exit_2_not_1(env, capsys):
    roster = launcher_roster(env)
    # the run path is a file
    root = env.tmp / "rounds"
    root.mkdir()
    (root / "11-18-26-a").write_text("not a directory")
    assert meet(env, roster, root) == 2
    assert capsys.readouterr().err.startswith("team: ")
    # the rounds root is a file, so nothing can be created under it
    blocked = env.tmp / "blocked"
    blocked.write_text("a file")
    assert meet(env, roster, blocked) == 2
    assert capsys.readouterr().err.startswith("team: ")


def test_team_fills_in_missing_template_files_of_a_partial_run(env, capsys):
    root = env.tmp / "rounds"
    roster = launcher_roster(env)
    assert meet(env, roster, root) == 0
    run = root / "11-18-26-a"
    (run / "logbook.md").write_text("my log\n")
    (run / "ledger.jsonl").write_text('{"round": 1}\n')
    for name in ["board.md", "team.toml", "README.md", "report-cards.md"]:
        (run / name).unlink()
    capsys.readouterr()
    assert meet(env, roster, root) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == str(run)
    filled = sorted(ln for ln in out if ln.startswith("filled in "))
    assert filled == [
        "filled in README.md",
        "filled in board.md",
        "filled in report-cards.md",
        "filled in team.toml",
    ]
    assert "## Waiting on the user" in (run / "board.md").read_text()
    assert "11-18-26-a" in (run / "team.toml").read_text()
    assert (run / "logbook.md").read_text() == "my log\n"
    assert (run / "ledger.jsonl").read_text() == '{"round": 1}\n'
    # a complete run fills in nothing
    assert meet(env, roster, root) == 0
    assert "filled in" not in capsys.readouterr().out


def test_team_reads_the_roster_once(env, monkeypatch, capsys):
    roster = launcher_roster(env)
    first = roster.read_bytes()
    changed = json.loads(first)
    changed["run"] = "other-run"
    changed["agents"]["agent1"]["tmux_target"] = "%99"
    reads = []
    real_text, real_bytes = Path.read_text, Path.read_bytes

    def rewrite():
        reads.append(1)
        if len(reads) == 1:
            roster.write_text(json.dumps(changed))  # the launcher rewrites it

    def read_text(self, *a, **k):
        data = real_text(self, *a, **k)
        if self == roster:
            rewrite()
        return data

    def read_bytes(self):
        data = real_bytes(self)
        if self == roster:
            rewrite()
        return data

    monkeypatch.setattr(Path, "read_text", read_text)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    root = env.tmp / "rounds"
    assert meet(env, roster, root) == 0
    assert len(reads) == 1
    run = root / "11-18-26-a"
    assert (run / "agents.json").read_bytes() == first
    out = capsys.readouterr().out
    assert "%24" in out and "%99" not in out
    assert not (root / "other-run").exists()


def test_a_socket_path_is_tmux_s_and_a_name_is_tmux_l():
    # cmux local-tmux's server is a socket path; a plain tmux server is a name
    assert ht.Tmux("/tmp/sam/.cmux/local-tmux/server.sock").base[-2:] == [
        "-S",
        "/tmp/sam/.cmux/local-tmux/server.sock",
    ]
    assert ht.Tmux("default").base[-2:] == ["-L", "default"]


def with_cursor_seat(env):
    """The fixture's team plus a Cursor agent seat, agent11 on pane %34."""
    path = env.run / "agents.json"
    data = json.loads(path.read_text())
    data["agents"]["agent11"] = {
        "tab_title": "agent11", "role": "agent", "tmux_target": "%34", "cli": "cursor-agent",
        "model": "grok-4.7-high", "reasoning": "high",
        "command": "cursor-agent --yolo --trust --approve-mcps --model grok-4.7-high",
    }
    path.write_text(json.dumps(data))


@pytest.mark.parametrize(
    "text,state",
    [
        # captured live from cursor-agent 2026.11.22 in tmux
        ("out\n ⠘⠣ Running  88 tokens\n  → Add a follow-up\n", "busy"),
        ("out\n ⠰⠰ Running  121 tokens\n", "busy"),
        ("  $ sleep 25 27s\n  done\n  → Run this shell command\n  Grok 4.7 256K High · MAX\n", "idle"),
    ],
)
def test_a_cursor_seats_busy_shape(env, text, state):
    with_cursor_seat(env)
    pane(env, "%34", text)
    assert state_of(env, "agent11") == state


def test_a_cursor_seats_input_is_emptied_before_anything_is_typed(env):
    """Cursor's agent keeps the last prompt in its input: without Ctrl-U first, the message would
    be glued to the end of it."""
    with_cursor_seat(env)
    pane(env, "%34", "  done\n  → the last prompt\n")
    assert team(env, "send", "agent11", "hello") == 0
    assert [k[-1] for k in keys(env)] == ["C-u", "[from orchestrator] hello", "Enter"]
    assert team(env, "clear", "agent11") == 0
    assert [k[-1] for k in keys(env)][3:] == ["C-u", "/clear", "Enter"]


def test_other_seats_get_no_ctrl_u(env):
    pane(env, "%33", "out\n> \n")
    assert team(env, "send", "agent10", "hello") == 0
    assert "C-u" not in [k[-1] for k in keys(env)]


# ------------------------------------------------------------------------------ log, assign, cmux


def test_a_refused_log_event_says_the_rule(env, capsys):
    (env.run / "logbook.md").write_text("")
    for bad in ("_try", "x" * 42):
        assert team(env, "log", "agent1", bad, "detail") == 2
        assert "start with a letter or a digit, then at most 40 letters, digits, spaces, '-' or '_'" in capsys.readouterr().err
    assert team(env, "log", "agent1", "x" * 41, "detail") == 0


def test_a_message_goes_with_a_log_event_that_starts_with_a_digit(env, capsys):
    log = env.run / "logbook.md"
    log.write_text("")
    assert team(env, "send", "agent4", "it is up", "--log", "734 pushed") == 0
    assert team(env, "send", "agent4", "--log", "2nd try", "again") == 0
    assert "734 pushed" in log.read_text() and "2nd try" in log.read_text()
    before = log.read_text()
    for bad in ("--log=-pushed", "--log=_pushed"):
        assert team(env, "send", "agent4", "x", bad) == 2
        assert "start with a letter or a digit" in capsys.readouterr().err
    assert log.read_text() == before


@pytest.fixture
def ticket(env, monkeypatch):
    """`board` on the env's run, as the orchestrator unless told otherwise."""
    monkeypatch.setenv("BOARD_LIVE", "0")
    import board

    return lambda *argv: board.main(["--run", str(env.run), "--seat", "orchestrator", *argv])


def told(env) -> str:
    """The last line typed into a pane, or the file it points at."""
    line = [k[-1] for k in keys(env) if "-l" in k][-1]
    return Path(line.split("Message in ")[1].split("; read it")[0]).read_text() if "Message in " in line else line


def test_assign_refuses_a_ticket_with_no_class_and_sends_nothing(env, capsys, ticket):
    assert ticket("add", "fix the page") == 0
    assert team(env, "assign", "agent1", "T1") == 1
    assert "T1 has no class" in capsys.readouterr().err
    assert keys(env) == []


def test_assign_sends_the_full_title_and_lists_open_marks(env, capsys, ticket):
    import board

    title = "rework the board page so a held seat shows its hold and the reason beside its unanswered marks"
    assert ticket("add", title, "--class", "build") == 0
    mark = {"what": "It ran no tests.", "quote": "All pass.", "fix": "Run them."}
    board.change(env.run, lambda _: [
        board.event("checker", "mistake", board.NO_TICKET, for_seat="agent1", text=f"{k}: x", kind=k, **mark)
        for k in ("untested-claim", "skipped-skill", "told-twice")
    ] + [board.event("checker", "mistake", board.NO_TICKET, for_seat="agent2", text="other: x", kind="other", **mark)])  # fmt: skip
    assert ticket("--seat", "agent1", "answer", "2", "read it in full") == 0
    capsys.readouterr()
    assert team(env, "assign", "agent1", "T1") == 0
    assert capsys.readouterr().out.startswith("T1: build class, rung any;")
    text = told(env)
    assert f"T1: {title} (class build)" in text
    assert "mistake 1 (untested-claim)" in text and "mistake 3 (told-twice)" in text
    assert "mistake 2" not in text and "other" not in text


def test_assign_says_the_words_a_seat_with_no_ticket_was_told_to_wait_for(env, ticket):
    sys.path.insert(0, str(SCRIPTS.parent / "hooks"))
    import team_start

    rule = team_start.intro(team_start.calls.Call(), str(env.run), "agent1")
    words = rule.partition("take none, not even one named before now, until ")[2].partition(" you ")[0]
    assert ticket("add", "fix the page", "--class", "build") == 0
    assert team(env, "assign", "agent1", "T1") == 0
    assert words and f"{words} you this ticket" in told(env)


def test_assign_names_each_skill_by_its_full_path(env, ticket):
    import roles

    assert ticket("add", "fix the page", "--class", "build") == 0
    assert team(env, "assign", "agent1", "T1") == 0
    text = told(env)
    for s in roles.skills("build"):
        assert str(roles.SKILLS / s / "SKILL.md") in text
    assert "Skills, under" not in text


def test_assign_names_the_tickets_spec(env, ticket, tmp_path):
    spec = tmp_path / "T1.md"
    spec.write_text("the plan")
    assert ticket("add", "fix the page", "--class", "build", "--spec", str(spec)) == 0
    assert team(env, "assign", "agent1", "T1") == 0
    assert f"Spec: {spec.resolve()}, read it in full before your plan" in told(env)


def test_clear_wants_a_handoff_from_a_seat_holding_a_ticket(env, capsys, ticket):
    (env.run / "logbook.md").write_text("")
    assert ticket("add", "fix the page", "--class", "build") == 0
    assert ticket("--seat", "agent1", "take", "T1") == 0
    assert team(env, "clear", "agent1") == 1
    assert 'run board handoff T1 "<state; next>" first' in capsys.readouterr().err
    assert keys(env) == []
    assert team(env, "clear", "agent1", "--no-handoff", "it is stuck at a dialog") == 0
    assert "it is stuck at a dialog" in (env.run / "logbook.md").read_text()


def test_assign_wants_a_handoff_for_the_seats_ticket_in_review(env, capsys, ticket):
    (env.run / "logbook.md").write_text("")
    assert ticket("add", "fix the page", "--class", "build") == 0
    assert ticket("add", "fix the form", "--class", "build") == 0
    assert ticket("--seat", "agent1", "take", "T1") == 0
    assert ticket("--seat", "agent1", "put", "T1", "--pr", "5") == 0
    assert team(env, "assign", "agent1", "T2") == 1
    assert 'run board handoff T1 "<state; next>" first' in capsys.readouterr().err
    assert keys(env) == []
    assert team(env, "assign", "agent1", "T2", "--no-handoff", "its PR merged") == 0
    assert "its PR merged" in (env.run / "logbook.md").read_text()


def test_clear_wants_no_handoff_for_an_earlier_runs_ticket(env, monkeypatch, ticket):
    import board
    import store

    left = [board.event("orchestrator", "add", "T1", title="old"), board.event("agent1", "take", "T1")]
    board.change(env.run, lambda _: [e | {"run_id": "before"} for e in left])
    monkeypatch.setattr(store.FileStore, "run_id", "now")
    assert team(env, "clear", "agent1") == 0


def test_a_cleared_seat_owes_a_handoff_for_a_ticket_it_resumed(env, monkeypatch):
    import board
    import store

    left = [
        board.event("orchestrator", "add", "T1", title="old"),
        board.event("agent1", "take", "T1"),
        board.event("agent1", "handoff", "T1", text="half done"),
    ]
    board.change(env.run, lambda _: [e | {"run_id": "before"} for e in left])
    board.change(env.run, lambda _: [board.event("agent1", "resume", "T1") | {"run_id": "now"}])
    monkeypatch.setattr(store.FileStore, "run_id", "now")
    assert team(env, "clear", "agent1") == 1  # the earlier run's handoff is not this run's


def test_a_refused_clear_writes_no_logbook_line(env, ticket):
    (env.run / "logbook.md").write_text("")
    assert ticket("add", "fix the page", "--class", "build") == 0
    assert ticket("--seat", "agent1", "take", "T1") == 0
    pane(env, "%24", BUSY)
    assert team(env, "clear", "agent1", "--no-handoff", "stuck") == 1
    assert "stuck" not in (env.run / "logbook.md").read_text()


CODEX_IDLE = "output\n\n› \n  gpt-6.2-sol high · Ready · /x\n"


@pytest.fixture
def cmux(tmp_path, monkeypatch):
    """A cmux run with the fake `cmux` of test_cmux first on PATH."""
    import test_cmux

    state = tmp_path / "cmux-state"
    (state / "screens").mkdir(parents=True)
    (state / "tree.json").write_text(json.dumps(test_cmux.tree()))
    bindir = tmp_path / "cmux-bin"
    bindir.mkdir()
    (bindir / "cmux").write_text(test_cmux.FAKE_CMUX.replace("{python}", sys.executable))
    (bindir / "cmux").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bindir}:{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_CMUX_STATE", str(state))
    monkeypatch.setenv("FAKE_CMUX_BUSY", test_cmux.CODEX_BUSY)
    for var in ("TEAM_CMUX", "TEAM_FROM", "TEAM_SEAT", "TEAM_VERIFY_WAIT"):
        monkeypatch.delenv(var, raising=False)
    run = tmp_path / "cmux-run"
    run.mkdir()
    (run / "agents.json").write_text(json.dumps(test_cmux.ROSTER))
    return type("Env", (), {"state": state, "run": run, "tmp": tmp_path})


def test_a_message_still_queued_when_a_codex_turn_ends_is_typed(cmux, capsys):
    import test_cmux

    screen = cmux.state / "screens" / "surface:3.txt"
    screen.write_text(test_cmux.CODEX_BUSY)
    (cmux.state / "starts").write_text("surface:3")
    ended = iter([lambda: screen.write_text(CODEX_IDLE)])  # its turn ends during the first wait
    assert team(cmux, "send", "codex1", "approved", sleep=lambda s: next(ended, lambda: 0)()) == 0
    out = capsys.readouterr().out
    assert "still queued when its turn ended" in out and "typed, started" in out
    assert test_cmux.sent(cmux) == [
        test_cmux.message_call("surface:3", "[from orchestrator] approved"),
        ["send", "--surface", "surface:3", "--paste", "--", "[from orchestrator] approved"],
        ["send-key", "--surface", "surface:3", "enter"],
    ]


def test_inbox_full_prints_a_long_message_whole(cmux, capsys):
    import test_cmux

    test_cmux.screen(cmux, "surface:2", test_cmux.IDLE)
    test_cmux.listed(cmux, "wakes", "surface:2")
    body = "word " * 40
    assert team(cmux, "send", "opus1", body.strip()) == 0
    capsys.readouterr()
    assert team(cmux, "inbox", "opus1") == 0
    assert body.strip() not in capsys.readouterr().out
    assert team(cmux, "inbox", "opus1", "--full") == 0
    assert body.strip() in capsys.readouterr().out


def test_a_codex_seat_that_starts_on_its_new_busy_line_is_started(cmux, capsys, monkeypatch):
    (cmux.state / "screens" / "surface:3.txt").write_text("output\n\n› Ask Codex to do anything\n")
    (cmux.state / "starts").write_text("surface:3")
    monkeypatch.setenv("FAKE_CMUX_BUSY", CODEX_WORKING)
    assert team(cmux, "send", "codex1", "go") == 0
    assert capsys.readouterr().out.strip() == "sent to codex1 (typed, started)"
