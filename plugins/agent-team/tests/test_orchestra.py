"""orchestra.py against a fake cmux that keeps its workspaces in a JSON file: create, re-run, re-add a
closed tab, dry run, lineup checks, picking the run, and the roster team.py and board.py read."""

from __future__ import annotations

import io
import json
import os
import stat
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
LINEUP = Path(__file__).resolve().parents[1] / "lineups" / "mac.json"
STORE_KEYS = ("store", "board_port", "board_bind")
sys.path.insert(0, str(SCRIPTS))
import board
import orchestra
import store
import team
import teamrun

PLUGIN = Path(orchestra.__file__).resolve().parents[1]

# state.json: {"next": N, "workspaces": [{"ref", "title", "cwd", "panes": [{"ref", "surfaces": [...]}]}]}
FAKE_CMUX = r"""#!{python}
import json, os, sys
from pathlib import Path

path = Path(os.environ["FAKE_CMUX_STATE"])
st = json.loads(path.read_text()) if path.exists() else {"next": 100, "workspaces": []}
argv = sys.argv[1:]
with (path.parent / "calls.jsonl").open("a") as f:
    f.write(json.dumps(argv) + "\n")

def opt(name):
    return argv[argv.index(name) + 1] if name in argv else None

def ref(kind):
    st["next"] += 1
    return f"{kind}:{st['next']}"

def ws_by_ref(r):
    return next(w for w in st["workspaces"] if w["ref"] == r)

if argv[:1] == ["tree"]:
    print(json.dumps({"caller": {}, "windows": [{"ref": "window:1", "workspaces": st["workspaces"]}]}))
elif argv[:2] == ["workspace", "create"]:
    # FAKE_CMUX_DROPS=N: the first N creates lose their socket, before making the workspace, or
    # after it with FAKE_CMUX_DROP_AFTER_MAKING set, or from create FAKE_CMUX_MAKES_FROM (0-based) on
    count = path.parent / "dropped"
    n = int(count.read_text()) if count.exists() else 0
    drop = n < int(os.environ.get("FAKE_CMUX_DROPS", "0"))
    if drop:
        count.write_text(str(n + 1))
        makes = os.environ.get("FAKE_CMUX_DROP_AFTER_MAKING") or n >= int(os.environ.get("FAKE_CMUX_MAKES_FROM", "99"))
        if not makes:
            sys.stderr.write("Error: Socket closed before reply\n")
            sys.exit(1)
    layout = json.loads(opt("--layout"))
    surfaces = [{"ref": ref("surface"), "title": s["name"], "type": s["type"],
                 "command": s.get("command"), "url": s.get("url")} for s in layout["pane"]["surfaces"]]
    w = {"ref": ref("workspace"), "title": opt("--name"), "cwd": opt("--cwd"),
         "panes": [{"ref": ref("pane"), "surfaces": surfaces}]}
    w["id"] = "ID-" + w["ref"]  # cmux's own id for the workspace; a test's restart changes the ref only
    st["workspaces"].append(w)
    if drop:
        path.write_text(json.dumps(st))
        sys.stderr.write("Error: Socket closed before reply\n")
        sys.exit(1)
    print("OK " + w["ref"])
elif argv[:1] == ["ssh"]:
    # cmux ssh HOST --name T --no-focus --command LINE: a remote workspace with one remote shell
    s = {"ref": ref("surface"), "title": argv[1], "type": "terminal", "command": opt("--command"), "url": None}
    s["id"] = "ID-" + s["ref"]
    w = {"ref": ref("workspace"), "title": opt("--name"), "cwd": None, "remote": argv[1],
         "panes": [{"ref": ref("pane"), "surfaces": [s]}]}
    st["workspaces"].append(w)
    print("OK " + w["ref"])
elif argv[:1] == ["new-surface"]:
    w = ws_by_ref(opt("--workspace"))
    if w.get("remote") and opt("--command"):
        # as cmux 0.65 does: a cmux ssh workspace takes no initial command
        print("Error: internal_error: Failed to create surface")
        sys.exit(1)
    pane = next((p for p in w["panes"] if p["ref"] == opt("--pane")), w["panes"][0])
    s = {"ref": ref("surface"), "title": "zsh", "type": opt("--type"), "command": opt("--command"), "url": opt("--url")}
    s["id"] = "ID-" + s["ref"]
    pane["surfaces"].append(s)
    if w.get("remote"):
        print(f"OK accepted {w['ref']} (routed to remote tmux; the new window arrives asynchronously)")
    else:
        print(f"OK {s['ref']} {pane['ref']} {w['ref']}")
elif argv[:1] in (["send"], ["send-key"]):
    # typed text lands as the tab's command; Enter is recorded
    for w in st["workspaces"]:
        for p in w["panes"]:
            for s in p["surfaces"]:
                if s["ref"] == opt("--surface"):
                    if argv[0] == "send":
                        s["command"] = (s.get("command") or "") + argv[-1]
                    else:
                        s["entered"] = argv[-1] == "enter"
    print("OK")
elif argv[:1] == ["rename-tab"]:
    if argv[-1] == os.environ.get("FAKE_CMUX_RENAME_FAILS"):  # that tab's name is refused
        sys.stderr.write("Error: Socket closed before reply\n")
        sys.exit(1)
    w = ws_by_ref(opt("--workspace"))
    for p in w["panes"]:
        for s in p["surfaces"]:
            if s["ref"] == opt("--surface"):
                s["title"] = argv[-1]
    print("OK action=rename")
elif argv[:1] == ["close-surface"]:
    w = ws_by_ref(opt("--workspace"))
    for p in w["panes"]:
        p["surfaces"] = [s for s in p["surfaces"] if s["ref"] != opt("--surface")]
    print("OK")
else:
    sys.exit(3)
path.write_text(json.dumps(st))
"""


@pytest.fixture
def env(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    cm = bindir / "cmux"
    cm.write_text(FAKE_CMUX.replace("{python}", sys.executable))
    for name in ("claude", "codex", "agy", "cursor-agent", "pi"):
        (bindir / name).write_text("#!/bin/sh\nexit 0\n")
    for p in bindir.iterdir():
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
    state = tmp_path / "cmux" / "state.json"
    state.parent.mkdir()
    monkeypatch.setenv("FAKE_CMUX_STATE", str(state))
    monkeypatch.setenv("ORCHESTRA_CMUX", str(cm))
    monkeypatch.setenv("ORCHESTRA_SETTLE", "0")
    monkeypatch.setenv("ORCHESTRA_WATCH", "0")  # no background watcher in tests
    monkeypatch.setenv("PATH", f"{bindir}:/usr/bin:/bin")
    work = tmp_path / "work"
    work.mkdir()
    # lineups/mac.json on files: its Postgres keys belong to the tests that use a database
    mac = json.loads(LINEUP.read_text())
    mac = {k: v for k, v in mac.items() if k not in STORE_KEYS} | {"roster": str(LINEUP.parent / mac["roster"])}
    lineup = tmp_path / "mac.json"
    lineup.write_text(json.dumps(mac))
    return {"tmp": tmp_path, "state": state, "runs": tmp_path / "runs", "work": work, "lineup": lineup}


def up(env, *extra: str, lineup: Path | None = None) -> int:
    return orchestra.main(
        [
            "up",
            "--lineup",
            str(lineup or env["lineup"]),
            "--runs-root",
            str(env["runs"]),
            "--dir",
            str(env["work"]),
            *extra,
        ]
    )


def workspace(env) -> dict:
    return json.loads(env["state"].read_text())["workspaces"][0]


def surfaces(env) -> list[dict]:
    return [s for p in workspace(env)["panes"] for s in p["surfaces"]]


def creates(env) -> int:
    calls = (env["state"].parent / "calls.jsonl").read_text().splitlines()
    return sum(json.loads(c)[:2] == ["workspace", "create"] for c in calls)


@pytest.mark.parametrize("made", [False, True])
def test_a_create_whose_socket_drops_is_asked_again_only_when_nothing_was_made(
    env, capsys, monkeypatch, made
):
    monkeypatch.setattr(orchestra, "CREATE_WAIT_S", 0)
    monkeypatch.setenv("FAKE_CMUX_DROPS", "1")
    if made:
        monkeypatch.setenv("FAKE_CMUX_DROP_AFTER_MAKING", "1")
    assert up(env) == 0
    assert "cmux dropped the create's socket" in capsys.readouterr().err
    assert creates(env) == (1 if made else 2)
    assert len(json.loads(env["state"].read_text())["workspaces"]) == 1


def test_a_last_create_that_makes_the_workspace_but_loses_its_reply_still_launches(
    env, capsys, monkeypatch
):
    monkeypatch.setattr(orchestra, "CREATE_WAIT_S", 0)
    monkeypatch.setenv("FAKE_CMUX_DROPS", str(orchestra.CREATE_TRIES))
    monkeypatch.setenv("FAKE_CMUX_MAKES_FROM", str(orchestra.CREATE_TRIES - 1))
    assert up(env) == 0
    assert creates(env) == orchestra.CREATE_TRIES
    assert len(json.loads(env["state"].read_text())["workspaces"]) == 1
    assert len(surfaces(env)) == 12


def test_a_tab_that_cannot_be_named_is_closed_so_a_rerun_starts_its_seat_once(
    env, capsys, monkeypatch
):
    monkeypatch.setenv("FAKE_CMUX_RENAME_FAILS", "agent3")
    assert up(env) == 2
    assert len(surfaces(env)) == 3  # orchestrator, agent1, agent2: agent3's unnamed tab is gone
    monkeypatch.delenv("FAKE_CMUX_RENAME_FAILS")
    assert up(env) == 0
    titles = [s["title"] for s in surfaces(env)]
    assert titles == ["orchestrator", *(f"agent{i}" for i in range(1, 11)), "board"]
    assert sum("TEAM_SEAT=agent3 " in (s["command"] or "") for s in surfaces(env)) == 1


def test_a_new_workspace_is_made_with_one_tab_and_each_other_tab_in_its_own_call(env, capsys):
    assert up(env) == 0
    calls = [json.loads(c) for c in (env["state"].parent / "calls.jsonl").read_text().splitlines()]
    create = next(c for c in calls if c[:2] == ["workspace", "create"])
    layout = json.loads(create[create.index("--layout") + 1])
    assert [s["name"] for s in layout["pane"]["surfaces"]] == ["orchestrator"]
    assert sum(c[0] == "new-surface" for c in calls) == 11  # ten agents and the board
    titles = [s["title"] for s in surfaces(env)]
    assert titles == ["orchestrator", *(f"agent{i}" for i in range(1, 11)), "board"]


def test_a_create_that_keeps_dropping_fails_after_its_tries(env, capsys, monkeypatch):
    monkeypatch.setattr(orchestra, "CREATE_WAIT_S", 0)
    monkeypatch.setenv("FAKE_CMUX_DROPS", "9")
    assert up(env) == 2
    assert "Socket closed before reply" in capsys.readouterr().err
    assert creates(env) == orchestra.CREATE_TRIES


def test_up_starts_every_seat_and_the_board_and_writes_the_roster(env, capsys):
    assert up(env) == 0
    out = capsys.readouterr().out.splitlines()
    run = Path(out[0])
    assert run.parent == env["runs"] and run.name.endswith("-mac")
    ws = workspace(env)
    assert (ws["title"], ws["cwd"]) == ("Mac Orchestra", str(env["work"]))
    titles = [s["title"] for s in surfaces(env)]
    assert titles == ["orchestrator", *(f"agent{i}" for i in range(1, 11)), "board"]
    by = {s["title"]: s for s in surfaces(env)}
    assert by["agent4"]["command"] == (
        f"export TEAM_SEAT=agent4 TEAM_RUN={run} PATH={PLUGIN}/bin:\"$PATH\"; {PLUGIN}/bin/lean {PLUGIN}/hooks/codex"
        " codex --dangerously-bypass-approvals-and-sandbox"
        " -c agents.enabled=false --model gpt-6.3-astra -c 'model_reasoning_effort=\"high\"'"
    )
    assert "/hooks/" not in by["agent1"]["command"]  # Claude Code loads them with the plugin
    assert (
        by["board"]["type"] == "browser"
        and by["board"]["url"] == (run / "board.html").as_uri()
    )
    roster = json.loads((run / "agents.json").read_text())
    assert roster["transport"] == "cmux" and roster["workspace"] == ws["ref"]
    assert roster["agents"]["agent10"]["surface"] == by["agent10"]["ref"]
    assert roster["agents"]["orchestrator"]["role"] == "orchestrator"
    parsed = team.parse_roster(roster)  # team.py reads it: harness from the command
    assert {a.tab: a.harness for a in parsed.agents}["agent7"] == "agy"
    for name in (
        "lineup.json",
        "brief.md",
        "logbook.md",
        "team.toml",
        "board.md",
        "board.html",
    ):
        assert (run / name).exists(), name
    assert "| agent4 | gpt-6.3-astra | free" in (run / "board.md").read_text()


def started_in_a_shell(line: str) -> list[str]:
    """What a seat's shell finds for `board` and `team` after its start line's export, PATH as bare
    as a new login can leave it."""
    export = line.split("; ", 1)[0]
    r = subprocess.run(["/bin/sh", "-c", f"{export}; command -v board; command -v team"], capture_output=True,
                       text=True, env={"PATH": "/usr/bin:/bin"}, check=True)  # fmt: skip
    return r.stdout.splitlines()


def test_a_seat_types_board_and_team_by_name(env, capsys):
    assert up(env) == 0
    by = {s["title"]: s for s in surfaces(env)}
    bin_ = PLUGIN / "bin"
    for tab in ("orchestrator", "agent1", "agent4"):
        assert started_in_a_shell(by[tab]["command"]) == [str(bin_ / "board"), str(bin_ / "team")]


def test_a_rerun_adds_nothing_and_a_closed_tab_comes_back(env, capsys):
    assert up(env) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    assert up(env) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0] == str(run)  # the live workspace's run is reused
    assert "nothing to add" in out and len(surfaces(env)) == 12
    st = json.loads(env["state"].read_text())
    pane = st["workspaces"][0]["panes"][0]
    pane["surfaces"] = [s for s in pane["surfaces"] if s["title"] != "agent7"]
    env["state"].write_text(json.dumps(st))
    assert up(env) == 0
    out = capsys.readouterr().out
    assert "added 1 tabs" in out and "roster changed" in out
    titles = [s["title"] for s in surfaces(env)]
    assert titles.count("agent7") == 1 and len(titles) == 12
    roster = json.loads((run / "agents.json").read_text())
    new7 = next(s for s in surfaces(env) if s["title"] == "agent7")
    assert roster["agents"]["agent7"]["surface"] == new7["ref"]
    assert new7["command"].startswith("export TEAM_SEAT=agent7 ")
    assert len(list(run.glob("agents.*.json"))) == 1


def test_dry_run_changes_nothing(env, capsys):
    assert up(env, "--dry-run") == 0
    out = capsys.readouterr().out
    assert "(create)" in out and "agent10: export TEAM_SEAT=agent10" in out
    assert (
        not env["state"].exists()
        or json.loads(env["state"].read_text())["workspaces"] == []
    )
    assert not env["runs"].exists()


def test_a_new_run_takes_the_next_free_name(env, capsys):
    assert up(env, "--workspace", "one") == 0
    first = Path(capsys.readouterr().out.splitlines()[0])
    assert up(env, "--workspace", "two") == 0
    second = Path(capsys.readouterr().out.splitlines()[0])
    assert second.name == first.name + "-2"


def write_lineup(env, agents: dict) -> Path:
    p = env["tmp"] / "lineup.json"
    p.write_text(json.dumps({"agents": agents}))
    return p


@pytest.mark.parametrize(
    ("agents", "message"),
    [
        (
            {"orchestrator": {"cli": "claude", "command": "codex x"}},
            "must start with its cli",
        ),
        (
            {"agent1": {"cli": "claude", "command": "claude"}},
            "exactly one orchestrator",
        ),
        (
            {
                "orchestrator": {"cli": "claude", "command": "claude"},
                "board": {"cli": "claude", "command": "claude"},
            },
            "cannot be a tab name",
        ),
        (
            {"orchestrator": {"cli": "aider", "command": "aider"}},
            "not on PATH: aider",
        ),
    ],
)
def test_a_bad_lineup_is_refused_before_anything_starts(env, capsys, agents, message):
    assert up(env, lineup=write_lineup(env, agents)) == 2
    assert message in capsys.readouterr().err
    assert not env["runs"].exists()


def test_roster_rereads_the_live_workspace(env, capsys):
    assert up(env) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    st = json.loads(env["state"].read_text())
    for s in st["workspaces"][0]["panes"][0]["surfaces"]:  # cmux restarted: new refs
        s["ref"] = s["ref"].replace("surface:", "surface:9")
    env["state"].write_text(json.dumps(st))
    assert orchestra.main(["roster", "--run", str(run)]) == 0
    roster = json.loads((run / "agents.json").read_text())
    assert roster["agents"]["agent1"]["surface"].startswith("surface:9")
    assert "11 tabs" in capsys.readouterr().out


def test_after_a_cmux_restart_up_finds_the_same_run(env, capsys):
    assert up(env) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    st = json.loads(env["state"].read_text())
    st["workspaces"][0]["ref"] = (
        "workspace:99"  # cmux restarted: the workspace has a new ref
    )
    env["state"].write_text(json.dumps(st))
    assert up(env) == 0
    assert Path(capsys.readouterr().out.splitlines()[0]) == run
    assert len(surfaces(env)) == 12


def test_a_command_is_typed_as_written_and_a_changed_lineup_is_kept(env, capsys):
    one = {"orchestrator": {"cli": "claude", "command": "claude --add-dir ~/x"}}
    assert up(env, "--run", "r1", lineup=write_lineup(env, one)) == 0
    (o,) = [s for s in surfaces(env) if s["title"] == "orchestrator"]
    assert o["command"].endswith(f"; {PLUGIN}/bin/lean {one['orchestrator']['command']} --name r1-orchestrator")
    two = {**one, "agent1": {"cli": "codex", "command": "codex"}}
    assert up(env, "--run", "r1", lineup=write_lineup(env, two)) == 0
    run = env["runs"] / "r1"
    assert json.loads((run / "lineup.json").read_text())["agents"] == two
    (old,) = run.glob("lineup.*.json")
    assert json.loads(old.read_text())["agents"] == one


def roster_lineup(env, change, **extra) -> Path:
    """The tests' mac lineup on a copy of its roster, with `change` applied to the copy."""
    mac = json.loads(env["lineup"].read_text())
    roster = json.loads(Path(mac["roster"]).read_text())
    change(roster)
    (env["tmp"] / "roster.json").write_text(json.dumps(roster))
    path = env["tmp"] / "mac-changed.json"
    path.write_text(json.dumps(mac | {"roster": "roster.json"} | extra))
    return path


def test_a_running_tab_keeps_its_model_so_a_changed_one_is_refused(env, capsys):
    assert up(env) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    changed = roster_lineup(env, lambda r: r["seats"][2].update(model="claude-sonnet-5-6"))
    before = (run / "agents.json").read_text()
    assert up(env, lineup=changed) == 2
    assert "agent3 runs 'claude-haiku-5-5 (xhigh)'" in capsys.readouterr().err
    assert (run / "agents.json").read_text() == before


def test_a_running_tab_the_lineup_no_longer_lists_is_refused(env, capsys):
    assert up(env) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    last = json.loads((run / "agents.json").read_text())["agents"]["agent10"]
    fewer = roster_lineup(env, lambda r: r["seats"].pop())  # agent10's seat leaves the roster
    before = (run / "agents.json").read_text()
    assert up(env, lineup=fewer) == 2
    err = capsys.readouterr().err
    assert f"agent10 runs '{last['model']} ({last['reasoning']})', the lineup no longer has it" in err
    assert (run / "agents.json").read_text() == before
    assert "agent10" in [s["title"] for s in surfaces(env)]  # left running: closing it is the person's call


def test_the_rosters_reasoning_is_what_runs(env, capsys):
    def pick(r):
        seat = {s["model_window"]: s for s in r["seats"]}
        r["orchestrator"]["reasoning"] = "medium"
        seat["opus"]["reasoning"] = "high"
        seat["astra"]["reasoning"] = "low"  # on codex
        seat["hydrogen"]["reasoning"] = "low"  # on agy: the effort is in the model name

    assert up(env, lineup=roster_lineup(env, pick)) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    by = {s["title"]: s["command"] for s in surfaces(env)}
    assert "--model claude-opus-5-6 --effort medium" in by["orchestrator"]
    assert by["agent1"].endswith(f"--model claude-opus-5-6 --effort high --name {run.name}-agent1")
    assert by["agent4"].endswith("--model gpt-6.3-astra -c 'model_reasoning_effort=\"low\"'")
    assert by["agent7"].endswith("/hooks/antigravity") and " --model gemini-4-hydrogen-low --add-dir " in by["agent7"]
    roster = json.loads((run / "agents.json").read_text())["agents"]
    assert (roster["agent1"]["reasoning"], roster["agent7"]["model"]) == (
        "high",
        "gemini-4-hydrogen-low",
    )
    launched = (run / "lineup.json").read_text()  # the run keeps what ran, nothing to fill
    assert "{model}" not in launched and "{reasoning}" not in launched


def test_a_running_tabs_reasoning_change_is_refused_and_named(env, capsys):
    assert up(env) == 0
    capsys.readouterr()
    changed = roster_lineup(env, lambda r: r["seats"][0].update(reasoning="high"))
    assert up(env, lineup=changed) == 2
    err = capsys.readouterr().err
    assert "agent1 runs 'claude-opus-5-6 (xhigh)', the lineup asks for 'claude-opus-5-6 (high)'" in err


def test_a_tab_whose_command_disagreed_with_its_reasoning_is_refused_by_its_command(env, capsys):
    # a run launched before {reasoning} was filled in: its record says high, its command xhigh
    assert up(env) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    record = json.loads((run / "agents.json").read_text())
    ran = record["agents"]["agent1"]["command"].replace("--effort xhigh", "--effort high")
    record["agents"]["agent1"] |= {"reasoning": "high", "command": ran.replace("high", "xhigh")}
    (run / "agents.json").write_text(json.dumps(record))
    changed = roster_lineup(env, lambda r: r["seats"][0].update(reasoning="high"))
    assert up(env, lineup=changed) == 2
    err = capsys.readouterr().err
    assert f"agent1 runs {ran.replace('high', 'xhigh')!r}, the lineup asks for {ran!r}" in err



def test_each_shipped_mac_team_has_its_own_board_port_database_and_workspace():
    teams = [orchestra.lineup_options(p, p.read_bytes()) | json.loads(p.read_text())
             for p in sorted(LINEUP.parent.glob("mac*.json")) if p.name != "mac-roster.json"]
    assert len(teams) >= 4
    for key in ("board_port", "store", "workspace"):
        values = [t[key] for t in teams]
        assert len(set(values)) == len(values), f"two Mac teams share a {key}: {values}"


def test_a_lineup_can_name_a_roster_seat_as_its_orchestrator(env, capsys):
    mac = json.loads(env["lineup"].read_text())
    path = env["tmp"] / "mac-c.json"
    path.write_text(json.dumps(mac | {"orchestrator": "neon"}))
    assert up(env, lineup=path) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    by = {s["title"]: s["command"] for s in surfaces(env)}
    assert " --model gemini-4-neon-high --add-dir " in by["orchestrator"]  # agy, with the team's hooks
    roster = json.loads((run / "agents.json").read_text())["agents"]
    assert (roster["orchestrator"]["cli"], roster["orchestrator"]["role"]) == ("agy", "orchestrator")
    assert "orchestrator" not in json.loads((run / "lineup.json").read_text())  # filled into agents


def test_a_lineups_orchestrator_env_reaches_only_the_orchestrator(env, capsys):
    mac = json.loads(env["lineup"].read_text())
    path = env["tmp"] / "mac-c.json"
    path.write_text(json.dumps(mac | {"orchestrator": "neon", "orchestrator_env": {"AGY_CLI_AUTO_COMPACT_OVERRIDE": "800K"}}))
    assert up(env, lineup=path) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    by = {s["title"]: s["command"] for s in surfaces(env)}
    lead = by.pop("orchestrator")
    assert f"env AGY_CLI_AUTO_COMPACT_OVERRIDE=800K {PLUGIN}/bin/lean agy " in lead and " --add-dir " in lead  # its hooks kept
    assert not [t for t, c in by.items() if "AGY_CLI_AUTO_COMPACT_OVERRIDE" in (c or "")]  # no other seat
    _, seats = orchestra.load_lineup(run / "lineup.json", written=False)  # a relaunch keeps it
    assert seats[0]["env"] == {"AGY_CLI_AUTO_COMPACT_OVERRIDE": "800K"}


@pytest.mark.parametrize("bad", [{"1X": "a"}, {"X": 1}, ["X=a"], [], "", None, False])
def test_an_orchestrator_env_that_is_not_names_to_strings_is_refused(env, capsys, bad):
    mac = json.loads(env["lineup"].read_text())
    path = env["tmp"] / "mac-c.json"
    path.write_text(json.dumps(mac | {"orchestrator_env": bad}))
    assert up(env, lineup=path) == 2


def test_a_lineup_orchestrator_not_in_the_roster_is_refused(env, capsys):
    mac = json.loads(env["lineup"].read_text())
    path = env["tmp"] / "mac-c.json"
    path.write_text(json.dumps(mac | {"orchestrator": "fable"}))
    assert up(env, lineup=path) == 2
    assert "not in the roster: fable" in capsys.readouterr().err
    assert not env["runs"].exists()

@pytest.mark.parametrize(
    ("seat", "needs"),
    [
        ({"command": "claude --model claude-opus-5-6 --effort {reasoning}"}, "{model} in its command"),
        ({"command": "claude --model {model} --effort xhigh"}, "{reasoning} in its command or model"),
    ],
)
def test_a_roster_command_that_spells_out_its_model_or_effort_is_refused(env, capsys, seat, needs):
    assert up(env, lineup=roster_lineup(env, lambda r: r["seats"][0].update(seat))) == 2
    err = capsys.readouterr().err
    assert "roster.json: opus needs " + needs in err
    assert not env["runs"].exists()


def test_a_lineup_with_its_own_agents_must_use_the_placeholders_too(env, capsys):
    agents = {
        "orchestrator": {
            "cli": "claude",
            "model": "claude-fable-5-2",
            "reasoning": "high",
            "command": "claude --model claude-fable-5-2 --effort high",
        }
    }
    assert up(env, lineup=write_lineup(env, agents)) == 2
    assert "orchestrator needs {model} in its command" in capsys.readouterr().err


# ------------------------------------------------------------------- another Mac, with cmux ssh

# The fake ssh runs the "remote" command here: the host goes to ssh.log, the rest to /bin/sh.
FAKE_SSH = '#!/bin/sh\necho "$1" >> "$FAKE_SSH_LOG"\nshift\nexec /bin/sh -c "$1"\n'


@pytest.fixture
def ssh_env(env, monkeypatch):
    fake = env["tmp"] / "bin" / "ssh"
    fake.write_text(FAKE_SSH)
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("ORCHESTRA_SSH", str(fake))
    monkeypatch.setenv("ORCHESTRA_REMOTE_SHELL", "/bin/sh -c")
    monkeypatch.setenv("ORCHESTRA_REMOTE_PYTHON", sys.executable)
    monkeypatch.setenv("FAKE_SSH_LOG", str(env["tmp"] / "ssh.log"))
    return env


def lanes_lineup(env, **extra) -> Path:
    """A lineup in the issue-lanes shape: its host, title, own brief and a path for it."""
    tdir = env["tmp"] / "lanes-templates"
    tdir.mkdir(exist_ok=True)
    (tdir / "brief.md").write_text(
        "Lane brief, run {{run}}: PR {{pr_round}}, B {{board}}\n"
    )
    data = {
        "workspace": "Studio Lanes",
        "ssh": "studio",
        "templates": "lanes-templates",
        "paths": {"pr_round": "tools/pr_round.py"},
        "agents": {
            "orchestrator": {
                "cli": "claude",
                "model": "claude-opus-5-6",
                "command": "claude --model {model}",
            },
            "lane1": {
                "cli": "claude",
                "model": "claude-sonnet-5-6",
                "command": "claude --model {model}",
            },
        },
        **extra,
    }
    path = env["tmp"] / "lanes.json"
    path.write_text(json.dumps(data))
    return path


def cmux_calls(env) -> list[list[str]]:
    f = env["state"].parent / "calls.jsonl"
    return [json.loads(ln) for ln in f.read_text().splitlines()]


def test_ssh_up_puts_the_seats_and_the_run_folder_on_the_other_mac(ssh_env, capsys):
    env = ssh_env
    assert up(env, lineup=lanes_lineup(env)) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    assert run.parent == env["runs"] and run.name.endswith(
        "-studio"
    )  # never this Mac's name
    ws = workspace(env)
    assert (ws["title"], ws["remote"]) == ("Studio Lanes", "studio")
    (opened,) = [c for c in cmux_calls(env) if c[0] == "ssh"]
    assert opened == [
        "ssh",
        "studio",
        "--name",
        "Studio Lanes",
        "--no-focus",
        "--command",
        (
            f"cd {env['work']} && export TEAM_SEAT=orchestrator TEAM_RUN={run} PATH={PLUGIN}/bin:\"$PATH\";"
            f" {PLUGIN}/bin/lean claude --model claude-opus-5-6 --name {run.name}-orchestrator"
        ),
    ]
    by = {s["title"]: s for s in surfaces(env)}
    assert list(by) == [
        "orchestrator",
        "lane1",
        "board",
    ]  # the ssh shell became the orchestrator
    # cmux ssh tabs take no --command, so each line is typed into the new shell, then Enter
    assert by["lane1"]["command"].startswith(
        f"cd {env['work']} && export TEAM_SEAT=lane1"
    )
    assert by["lane1"]["entered"] and by["board"]["entered"]
    assert by["board"]["type"] == "terminal"
    assert "board.py" in by["board"]["command"] and "sleep 15" in by["board"]["command"]
    roster = json.loads((run / "agents.json").read_text())
    assert roster["ssh"] == "studio"
    assert (
        roster["agents"]["lane1"]["surface"] == by["lane1"]["id"]
    )  # ids, for the relay
    assert team.parse_roster(roster).ssh == "studio"
    assert (run / "brief.md").read_text() == (
        f"Lane brief, run {run.name}: PR {env['tmp'] / 'tools' / 'pr_round.py'},"
        f" B {SCRIPTS.parent / 'bin' / 'board'}\n"
    )  # the lineup's own brief, its path filled
    assert (run / "logbook.md").exists() and (run / "board.md").exists()
    # files, files --write, save-roster: every run-folder write went through the host
    assert (env["tmp"] / "ssh.log").read_text().split() == ["studio"] * 3


def test_the_prs_of_an_ssh_run_are_watched_from_its_own_mac(tmp_path, monkeypatch):
    run, watched = tmp_path / "run", []
    run.mkdir()
    monkeypatch.setattr(orchestra, "start_minder", lambda run, repo=None: watched.append((run, repo)))
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"transport": "cmux", "ssh": "studio", "agents": {}})))
    assert orchestra.main(["save-roster", "--run", str(run), "--repo", "o/r"]) == 0
    assert watched == [(run.resolve(), "o/r")]


def test_ssh_dry_run_says_what_would_start_and_changes_nothing(ssh_env, capsys):
    env = ssh_env
    assert up(env, "--dry-run", lineup=lanes_lineup(env)) == 0
    out = capsys.readouterr().out
    assert "create with cmux ssh studio" in out and f"in {env['work']} on studio" in out
    assert "  lane1: cd " in out and "  board: cd " in out
    assert json.loads(env["state"].read_text())["workspaces"] == []
    assert not env["runs"].exists()


def test_ssh_rerun_adds_only_what_is_missing(ssh_env, capsys):
    env = ssh_env
    lineup = lanes_lineup(env)
    assert up(env, lineup=lineup) == 0
    assert up(env, lineup=lineup) == 0
    assert len(surfaces(env)) == 3
    assert [c[0] for c in cmux_calls(env)].count("ssh") == 1


def test_ssh_up_says_when_the_other_mac_has_no_plugins_checkout(
    ssh_env, capsys, monkeypatch
):
    env = ssh_env
    missing = env["tmp"] / "bin" / "ssh-missing"
    missing.write_text("#!/bin/sh\nexit 97\n")
    missing.chmod(missing.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("ORCHESTRA_SSH", str(missing))
    assert up(env, lineup=lanes_lineup(env)) == 2
    assert "keep the plugins checkout at the same path" in capsys.readouterr().err
    assert json.loads(env["state"].read_text())["workspaces"] == []


def test_lineup_paths_must_be_names_to_strings(env, capsys):
    assert up(env, lineup=lanes_lineup(env, paths={"a b": "x"})) == 2
    assert "`paths` must map names to path strings" in capsys.readouterr().err


def test_ssh_up_reads_past_a_login_shell_banner(ssh_env, capsys, monkeypatch):
    env = ssh_env
    chatty = env["tmp"] / "bin" / "ssh-chatty"
    chatty.write_text(
        FAKE_SSH.replace("shift\n", 'shift\necho "Random theme loaded"\n')
    )
    chatty.chmod(chatty.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("ORCHESTRA_SSH", str(chatty))
    assert up(env, lineup=lanes_lineup(env)) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    assert json.loads((run / "agents.json").read_text())["ssh"] == "studio"


def test_a_cli_missing_from_the_hosts_login_path_only_warns(ssh_env, capsys):
    env = ssh_env
    lineup = lanes_lineup(env)
    data = json.loads(lineup.read_text())
    data["agents"]["lane1"] = {"cli": "kiro", "command": "kiro --model k"}
    lineup.write_text(json.dumps(data))
    assert up(env, lineup=lineup) == 0  # its tab's interactive shell may still find it
    assert "not on studio's login PATH: kiro" in capsys.readouterr().err
    assert "lane1" in {s["title"] for s in surfaces(env)}


def test_a_relative_dir_goes_to_the_host_as_an_absolute_path(
    ssh_env, capsys, monkeypatch
):
    env = ssh_env
    monkeypatch.chdir(env["tmp"])
    argv = ["up", "--lineup", str(lanes_lineup(env)), "--runs-root", "runs"]
    assert orchestra.main([*argv, "--dir", "work", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert (
        f"in {env['work']} on studio" in out and f"  lane1: cd {env['work']} && " in out
    )
    assert str(env["runs"]) in out.splitlines()[0]


def test_the_remote_python_may_be_a_command_with_arguments(
    ssh_env, capsys, monkeypatch
):
    env = ssh_env
    monkeypatch.setenv("ORCHESTRA_REMOTE_PYTHON", f"{sys.executable} -X utf8")
    assert up(env, "--dry-run", lineup=lanes_lineup(env)) == 0
    board = [ln for ln in capsys.readouterr().out.splitlines() if "  board: " in ln]
    assert f"{sys.executable} -X utf8 " in board[0]


# ------------------------------------------------------------------------ a Postgres record (store)

SEATS = ["orchestrator", *(f"agent{i}" for i in range(1, 11))]


@pytest.fixture
def pg_env(pg_psql, pg_dsn, env, monkeypatch):  # the database is made before env narrows PATH
    """env with the tests' mac lineup naming a database, no board server, and the board lock in tmp."""
    monkeypatch.setenv("AGENT_TEAM_PSQL", pg_psql)  # env left psql off PATH
    path = env["tmp"] / "mac-pg.json"
    path.write_text(json.dumps(json.loads(env["lineup"].read_text()) | {"store": pg_dsn}))
    monkeypatch.setenv("ORCHESTRA_BOARD_SERVER", "0")
    monkeypatch.setattr(teamrun, "STATE", env["tmp"] / "state")
    return env | {"pg": path, "dsn": pg_dsn}


def close_workspace(env) -> None:
    st = json.loads(env["state"].read_text())
    st["workspaces"] = []
    env["state"].write_text(json.dumps(st))


def test_a_store_lineup_starts_a_postgres_run(pg_env, capsys):
    env = pg_env
    assert up(env, lineup=env["pg"]) == 0
    out = capsys.readouterr().out
    run = Path(out.splitlines()[0])
    assert run.parent == env["runs"] and run.name.endswith("-mac")
    for name in ("store.json", "lineup.json", "msgs", "brief.md", "team.toml"):
        assert (run / name).exists(), name
    for name in ("tickets.jsonl", "logbook.md", "ledger.jsonl", "agents.json", "board.html", "board.md"):
        assert not (run / name).exists(), name
    assert json.loads((run / "store.json").read_text())["lock"] == str(env["tmp"] / "state" / "mac" / "board.lock")
    roster = store.store_for(run).roster_data()
    assert list(roster["agents"]) == SEATS and roster["workspace_title"] == "Mac Orchestra"
    by = {s["title"]: s for s in surfaces(env)}
    assert by["board"]["type"] == "browser" and by["board"]["url"] == "http://127.0.0.1:8797/"
    assert "board: http://127.0.0.1:8797/ (tab board" in out
    assert store.run_ids(env["dsn"]) == {run.name}


def test_a_postgres_dry_run_changes_nothing(pg_env, capsys):
    env = pg_env
    assert up(env, "--dry-run", lineup=env["pg"]) == 0
    out = capsys.readouterr().out
    assert "record: new Postgres run\n" in out
    assert "board: browser on http://127.0.0.1:8797/" in out
    assert store.run_ids(env["dsn"]) == set()
    assert not env["runs"].exists() or not any(env["runs"].iterdir())


def test_a_store_lineup_tops_up_a_file_run_on_files(pg_env, capsys):
    env = pg_env
    assert up(env) == 0  # a run on files, still open
    run = Path(capsys.readouterr().out.splitlines()[0])
    st = json.loads(env["state"].read_text())
    pane = st["workspaces"][0]["panes"][0]
    pane["surfaces"] = [s for s in pane["surfaces"] if s["title"] != "agent7"]
    env["state"].write_text(json.dumps(st))
    assert up(env, lineup=env["pg"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0] == str(run) and "added 1 tabs" in out
    roster = json.loads((run / "agents.json").read_text())
    new7 = next(s for s in surfaces(env) if s["title"] == "agent7")
    assert roster["agents"]["agent7"]["surface"] == new7["ref"]
    assert not (run / "store.json").exists() and "http://" not in out
    assert store.run_ids(env["dsn"]) == set()


def test_a_postgres_run_is_topped_up_not_restarted(pg_env, capsys):
    env = pg_env
    assert up(env, lineup=env["pg"]) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    assert up(env, lineup=env["pg"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0] == str(run) and "nothing to add" in out
    assert len(surfaces(env)) == 12 and store.run_ids(env["dsn"]) == {run.name}


def test_after_a_cmux_restart_a_postgres_run_is_found_by_title(pg_env, capsys):
    env = pg_env
    assert up(env, lineup=env["pg"]) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    older = env["runs"] / "11-20-26-mac"  # a file run of the same workspace title, touched last
    older.mkdir()
    (older / "agents.json").write_text(json.dumps(
        {"workspace": "workspace:999", "workspace_title": "Mac Orchestra", "agents": {}}))
    st = json.loads(env["state"].read_text())
    st["workspaces"][0]["ref"] = "workspace:98"  # cmux restarted: the workspace has a new ref
    env["state"].write_text(json.dumps(st))
    assert up(env, lineup=env["pg"]) == 0
    assert Path(capsys.readouterr().out.splitlines()[0]) == run
    assert store.store_for(run).roster_data()["workspace"] == "workspace:98"
    assert json.loads((older / "agents.json").read_text())["workspace"] == "workspace:999"


def test_an_old_file_run_with_the_live_ref_does_not_take_a_postgres_workspace(pg_env, capsys):
    env = pg_env
    assert up(env, lineup=env["pg"]) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    ref = json.loads(env["state"].read_text())["workspaces"][0]["ref"]
    older = env["runs"] / "11-20-26-mac"  # a file run from before, whose ref cmux has reused
    older.mkdir()
    (older / "agents.json").write_text(json.dumps(
        {"workspace": ref, "workspace_title": "Mac Orchestra", "agents": {}}))
    assert up(env, lineup=env["pg"]) == 0
    assert Path(capsys.readouterr().out.splitlines()[0]) == run
    assert json.loads((older / "agents.json").read_text())["agents"] == {}


def test_a_held_board_port_stops_up_before_the_new_run(pg_env, capsys, monkeypatch):
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
    import threading

    env = pg_env
    other = ThreadingHTTPServer(("127.0.0.1", 0), SimpleHTTPRequestHandler)  # not a board
    threading.Thread(target=other.serve_forever, daemon=True).start()
    port = other.server_address[1]
    held = env["tmp"] / "mac-pg-held.json"
    held.write_text(json.dumps(json.loads(env["pg"].read_text()) | {"board_port": port}))
    monkeypatch.setenv("ORCHESTRA_BOARD_SERVER", "1")
    try:
        assert up(env, lineup=held) == 2
    finally:
        other.shutdown()
        other.server_close()
    assert f"port {port} is taken" in capsys.readouterr().err
    assert store.run_ids(env["dsn"]) == set()  # no half-made run
    assert not env["runs"].exists() or not any(env["runs"].iterdir())
    monkeypatch.setenv("ORCHESTRA_BOARD_SERVER", "0")
    assert up(env, lineup=env["pg"]) == 0  # the port freed: the run starts
    run = Path(capsys.readouterr().out.splitlines()[0])
    assert store.run_ids(env["dsn"]) == {run.name}


def test_a_failed_create_stops_the_board_server_it_started(pg_env, capsys, monkeypatch):
    import socket

    env = pg_env
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    lineup = env["tmp"] / "mac-pg-port.json"
    lineup.write_text(json.dumps(json.loads(env["pg"].read_text()) | {"board_port": port}))
    monkeypatch.setenv("ORCHESTRA_BOARD_SERVER", "1")
    monkeypatch.setattr(orchestra, "CREATE_WAIT_S", 0)
    monkeypatch.setenv("FAKE_CMUX_DROPS", "9")
    url = f"http://127.0.0.1:{port}/"
    try:
        assert up(env, lineup=lineup) == 2
        for _ in range(50):  # the server exits on its SIGTERM
            if orchestra.board_server.probe(url) is None:
                break
            import time

            time.sleep(0.05)
        assert orchestra.board_server.probe(url) is None
    finally:
        kill_board(url)


def kill_board(url: str) -> None:
    """Stop a board server a test left behind, whatever the code under test did."""
    import signal

    found = orchestra.board_server.probe(url)
    if found:
        os.kill(found["pid"], signal.SIGTERM)


def test_a_failed_create_leaves_a_board_server_it_reused_running(pg_env, capsys, monkeypatch):
    import socket

    env = pg_env
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    lineup = env["tmp"] / "mac-pg-port.json"
    lineup.write_text(json.dumps(json.loads(env["pg"].read_text()) | {"board_port": port}))
    monkeypatch.setenv("ORCHESTRA_BOARD_SERVER", "1")
    assert up(env, lineup=lineup) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    url = f"http://127.0.0.1:{port}/"
    before = orchestra.board_server.probe(url)
    env["state"].write_text(json.dumps({"workspaces": []}))  # its workspace closed
    monkeypatch.setattr(orchestra, "CREATE_WAIT_S", 0)
    monkeypatch.setenv("FAKE_CMUX_DROPS", "9")
    try:
        assert up(env, "--run", run.name, lineup=lineup) == 2
        assert orchestra.board_server.probe(url)["pid"] == before["pid"]
    finally:
        kill_board(url)


def test_a_running_postgres_tab_keeps_its_model(pg_env, capsys):
    env = pg_env
    assert up(env, lineup=env["pg"]) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    before = store.store_for(run).roster_data()
    changed = roster_lineup(env, lambda r: r["seats"][2].update(model="claude-sonnet-5-6"), store=env["dsn"])
    assert up(env, lineup=changed) == 2
    assert "agent3 runs 'claude-haiku-5-5 (xhigh)'" in capsys.readouterr().err
    assert store.store_for(run).roster_data() == before


def test_a_new_postgres_run_skips_a_name_already_in_runs(pg_env, capsys):
    env = pg_env
    today = datetime.now().strftime("%m-%d-%y") + "-mac"
    store.new_run(env["tmp"] / "elsewhere" / today, env["dsn"], "mac", today, env["tmp"] / "mac.lock")
    assert up(env, lineup=env["pg"]) == 0
    assert Path(capsys.readouterr().out.splitlines()[0]).name == today + "-2"


def test_a_new_run_in_an_open_workspace_says_its_tabs_keep_their_old_run(pg_env, capsys):
    env = pg_env
    assert up(env) == 0  # seats started on a file run
    st = json.loads(env["state"].read_text())
    # after a cmux restart that gave the workspace a new ref and a new id, no run names it
    st["workspaces"][0] |= {"ref": "workspace:98", "id": "ID-after-restart"}
    env["state"].write_text(json.dumps(st))
    assert up(env, lineup=env["pg"]) == 0
    got = capsys.readouterr()
    assert "nothing to add" in got.out
    assert "11 tabs of Mac Orchestra were started for another run" in got.err


def test_ssh_with_a_store_lineup_stays_on_files(ssh_env, capsys):
    env = ssh_env
    assert up(env, lineup=lanes_lineup(env, store="postgresql:///agent_team")) == 0
    got = capsys.readouterr()
    run = Path(got.out.splitlines()[0])
    assert run.name.endswith("-studio") and (run / "agents.json").exists()
    assert not (run / "store.json").exists()
    assert "note: studio keeps its run in files; the store is this Mac's database" in got.err


def test_roster_rereads_a_postgres_run(pg_env, capsys):
    env = pg_env
    assert up(env, lineup=env["pg"]) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    st = json.loads(env["state"].read_text())
    for s in st["workspaces"][0]["panes"][0]["surfaces"]:  # cmux restarted: new refs
        s["ref"] = s["ref"].replace("surface:", "surface:9")
    env["state"].write_text(json.dumps(st))
    assert orchestra.main(["roster", "--run", str(run)]) == 0
    assert store.store_for(run).roster_data()["agents"]["agent1"]["surface"].startswith("surface:9")
    assert "11 tabs" in capsys.readouterr().out and not (run / "agents.json").exists()


def test_a_missing_database_says_how_to_make_it(env, tmp_path, capsys):
    lineup = tmp_path / "mac-nodb.json"
    lineup.write_text(json.dumps(json.loads(env["lineup"].read_text()) | {"store": "postgresql:///agent_team"}))
    assert up(env, lineup=lineup) == 2
    assert "launch/mac --setup-db" in capsys.readouterr().err
    assert not env["runs"].exists()


def test_mac_lineup_names_the_local_store():
    opts = orchestra.lineup_options(LINEUP, LINEUP.read_bytes())
    assert (opts["store"], opts["board_port"], opts["board_bind"]) == ("postgresql:///agent_team", 8797, "127.0.0.1")
    assert opts["team"] == "mac"


def restart_with_ref(env, ref: str) -> None:
    """cmux restarted and gave the open workspace this ref; its own id stays."""
    st = json.loads(env["state"].read_text())
    st["workspaces"][0]["ref"] = ref
    env["state"].write_text(json.dumps(st))


def close_workspaces(env) -> str:
    """Every workspace is closed; returns the first one's ref."""
    st = json.loads(env["state"].read_text())
    ref = st["workspaces"][0]["ref"]
    st["workspaces"] = []
    env["state"].write_text(json.dumps(st))
    return ref


def test_after_a_cmux_restart_an_older_postgres_run_holding_the_reused_ref_is_not_picked(
    pg_env, capsys
):
    env = pg_env
    assert up(env, lineup=env["pg"]) == 0
    first = Path(capsys.readouterr().out.splitlines()[0])
    old_ref = close_workspaces(env)
    assert up(env, lineup=env["pg"]) == 0
    second = Path(capsys.readouterr().out.splitlines()[0])
    assert second != first
    restart_with_ref(env, old_ref)  # the second run's workspace now has the first one's old ref
    assert up(env, lineup=env["pg"]) == 0
    assert Path(capsys.readouterr().out.splitlines()[0]) == second


def test_after_a_cmux_restart_an_older_file_run_holding_the_reused_ref_is_not_picked(env, capsys):
    assert up(env) == 0
    first = Path(capsys.readouterr().out.splitlines()[0])
    old_ref = close_workspaces(env)
    assert up(env) == 0
    second = Path(capsys.readouterr().out.splitlines()[0])
    assert second != first
    restart_with_ref(env, old_ref)
    assert up(env) == 0
    assert Path(capsys.readouterr().out.splitlines()[0]) == second


def test_up_reads_the_workspaces_with_the_apps_own_cmux_when_an_older_one_is_first_on_path(
    env, monkeypatch
):
    old = env["tmp"] / "old"
    old.mkdir()
    (old / "cmux").write_text("#!/bin/sh\necho 'unknown resource scope' >&2\nexit 1\n")
    (old / "cmux").chmod(0o755)
    monkeypatch.delenv("ORCHESTRA_CMUX")
    monkeypatch.setenv("PATH", f"{old}:/usr/bin:/bin")
    with pytest.raises(orchestra.OrchestraError):
        orchestra.cmux("tree", "--json")
    monkeypatch.setenv("CMUX_BUNDLED_CLI_PATH", str(env["tmp"] / "bin" / "cmux"))
    assert json.loads(orchestra.cmux("tree", "--json"))["windows"]


def test_up_records_a_new_workspace_in_the_roster_before_the_tabs_settle(env, monkeypatch, capsys):
    """Until the roster names a workspace's id, another run's watcher can take it by its title, so
    up records it right after creating it, before read_back first waits."""
    seen: list[list[str | None]] = []
    monkeypatch.setattr(
        orchestra.time,
        "sleep",
        lambda _s: seen.append(
            [json.loads(p.read_text()).get("workspace_id") for p in env["runs"].glob("*/agents.json")]
        ),
    )
    assert up(env) == 0
    run = Path(capsys.readouterr().out.splitlines()[0])
    assert seen[0] == [workspace(env)["id"]]
    assert list(run.glob("agents.*.json")) == []  # the settled roster is the same: nothing kept aside


def test_the_brief_puts_no_link_from_an_issue_into_a_command(tmp_path):
    # an issue's author writes its links: typed into a shell, one can run code or take the token
    brief = dict(team.template_plan(tmp_path / "run"))[tmp_path / "run" / "brief.md"].decode()
    assert "gh auth token" not in brief and "<url>" not in brief
    assert "/scripts/issue_images.py <n>`" in brief and "-images" not in brief  # no copy in the run folder


def test_a_run_whose_team_ended_is_never_picked_for_its_workspace_again(tmp_path):
    ws = {"title": "Team", "ref": "workspace:3", "id": "WS-1"}
    run = tmp_path / "12-11-26-mac"
    run.mkdir()
    (run / "agents.json").write_text(json.dumps({"workspace_title": "Team", "workspace_id": "WS-1", "agents": {}}))
    assert orchestra.pick_run(tmp_path, None, ws) == run
    board.ended_marker(run).touch()  # `team done` closed it
    assert orchestra.pick_run(tmp_path, None, ws) not in (run, None)


def test_a_new_run_is_named_after_its_lineup(tmp_path):
    # run names are read to tell teams apart: a letter by launch order put lineup mac on run mac-b
    today = datetime.now().strftime("%m-%d-%y")
    first = orchestra.pick_run(tmp_path, None, None, team_name="mac-b")
    assert first.name == f"{today}-mac-b"
    first.mkdir()
    assert orchestra.pick_run(tmp_path, None, None, team_name="mac-b").name == f"{today}-mac-b-2"
    assert orchestra.pick_run(tmp_path, None, None, team_name="mac").name == f"{today}-mac"


def test_a_launch_makes_its_teams_folder_of_saved_runs_owner_only(tmp_path, monkeypatch):
    # the Mac and issue lanes start a run here; trace-to-skill can list the team before its first save
    saved = tmp_path / "saved"
    monkeypatch.setenv("AGENT_TEAM_SAVED", str(saved))
    run = tmp_path / "state" / "mac-b" / "runs" / "r1"
    orchestra.prepare_run(run, json.dumps({"lineup": "mac-b"}).encode())
    assert (saved / "mac-b").is_dir() and not list((saved / "mac-b").iterdir())
    assert stat.S_IMODE((saved / "mac-b").stat().st_mode) == 0o700
    orchestra.prepare_run(run, json.dumps({"lineup": "mac-b"}).encode())  # a relaunch leaves it be
    assert (saved / "mac-b").is_dir()


def test_a_lineup_name_that_is_no_single_folder_makes_nothing_and_still_launches(tmp_path, monkeypatch):
    saved = tmp_path / "saved"
    monkeypatch.setenv("AGENT_TEAM_SAVED", str(saved))
    run = tmp_path / "state" / "x" / "runs" / "r1"
    orchestra.prepare_run(run, json.dumps({"lineup": "../out"}).encode())
    assert (run / "lineup.json").is_file() and not saved.exists()
