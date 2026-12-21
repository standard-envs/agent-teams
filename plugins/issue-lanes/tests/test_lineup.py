"""The lanes lineup as agent-team's orchestra.py reads it: its host, title and seats, and the
lane brief it puts in the run folder, with every path filled."""

from __future__ import annotations

import json
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
LINEUP = PLUGIN / "lineups" / "lanes.json"
sys.path.insert(0, str(PLUGIN.parent / "agent-team" / "scripts"))
import orchestra
import team


def raw_lineup() -> dict:
    return json.loads(LINEUP.read_text())


def test_the_lineup_puts_claude_lanes_on_this_mac():
    raw, seats = orchestra.load_lineup(LINEUP)
    opts = orchestra.lineup_options(LINEUP, raw)
    assert (opts["ssh"], opts["workspace"]) == (
        None,
        "Issue Lanes",
    )  # seats start on this Mac itself
    assert [s["tab"] for s in seats] == [
        "orchestrator",
        "lane1",
        "lane2",
        "lane3",
        "lane4",
        "lane5",
        "lane6",
        "lane7",
        "lane8",
        "lane9",
        "lane10",
        "watch",
    ]
    # the lanes' own roster's seats in its order, then the watch seat
    shared = json.loads((LINEUP.parent / raw_lineup()["roster"]).read_text())
    assert [s["model"] for s in seats[1:-1]] == [
        orchestra.fill(s)["model"] for s in shared["seats"]
    ]
    assert seats[0]["model"] == orchestra.fill(shared["orchestrator"])["model"]
    by_cli = {
        c: [s["model"] for s in seats if s["cli"] == c]
        for c in ("claude", "codex", "agy", "pi", "cursor-agent")
    }
    assert by_cli == {
        "cursor-agent": ["grok-4.7-high"],
        "claude": [
            "claude-opus-5-6",  # the orchestrator
            "claude-opus-5-6",
            "claude-sonnet-5-6",
            "claude-haiku-5-5",
            "claude-haiku-5-5",  # the watch seat
        ],
        "codex": ["gpt-6.3-astra", "gpt-6.1-terra", "gpt-6-luna"],
        "agy": [
            "gemini-4-hydrogen-high",
            "gemini-4-neon-high",
        ],
        "pi": ["deepseek-flash"],  # DeepSeek V4.1 Flash, the roster's pick
    }
    # permission prompts off on every seat whose CLI has them (pi has none)
    flag = {
        "claude": "--dangerously-skip-permissions",
        "codex": "--dangerously-bypass-approvals-and-sandbox",
        "agy": "--dangerously-skip-permissions",
        "cursor-agent": "--yolo",
    }
    assert all(flag[s["cli"]] in s["command"] for s in seats if s["cli"] in flag)


def test_the_lane_brief_is_the_team_brief_with_the_lanes_own_rules_added(tmp_path):
    raw, _ = orchestra.load_lineup(LINEUP)
    opts = orchestra.lineup_options(LINEUP, raw)
    run = tmp_path / "11-18-26-studio"
    plan = dict(team.template_plan(run, opts["templates"], opts["paths"]))
    brief = plan[run / "brief.md"].decode()
    team_brief = dict(team.template_plan(run))[run / "brief.md"].decode()
    assert brief.startswith(team_brief.rstrip("\n") + "\n\n")  # every rule a team seat gets
    assert "{{" not in brief
    assert f"`PR` is `python3 {PLUGIN / 'scripts' / 'pr_round.py'}`" in brief
    assert "Only the lane holding the UI token starts web or API servers" in brief  # run-lanes hands it out
    assert "Test gates run one at a time on this Mac" in brief  # three lanes may build at once on 16 GB
    assert "nothing you started is still running" in brief and "a folder named for your lane" in brief
    assert run / "brief.add.md" not in plan  # added to the brief, not a file of its own
    assert (
        run / "logbook.md"
    ) in plan  # the rest still comes from agent-team's templates
