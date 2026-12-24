# Where the work comes from: GitHub issues or Linear

A team takes its work from one tracker per run: GitHub issues (the default) or a Linear project.
The orchestrator reads and updates the tracker. The seats work from the board. Each one gets its
issue's text in a file, and can read the tracker too.

## Choosing the tracker

The words you start the team with decide, and `AGENT_TEAM_TRACKER` covers the rest:

```
python3 <agent-team>/scripts/tracker.py <your words>   # prints: tracker <tab> kind <tab> source
```

| You say | Tracker | Kind |
|---|---|---|
| a `linear.app` link | linear | `project`, `issue`, `view`, `team` or `list` (e.g. `projects/all`) |
| `ENG-42` on its own | linear | `issue` |
| a `github.com/.../issues/12` link, `owner/repo#12`, `#12`, `12` | github | `issue` (`list` for a repo's issues page) |
| `linear: ...` or `github: ...` | that one | `words` |
| anything else | `$AGENT_TEAM_TRACKER` (`github` when unset) | `words` |

A link always beats the setting, so one machine can run a Linear project and a GitHub issue on
the same day. The orchestrator records the choice once per run, `team log orchestrator "work source"
"<tracker> <kind> <source>"`, so a run that is picked up later keeps its tracker.

## GitHub issues

What the commands always did: `gh issue view <n> --comments`, `gh issue list --label <l> --state
open`, one ticket per issue (`board add "#<n> <title>"`), `Refs #<n>` in the PR body, and the remaining
work kept in one master-list GitHub issue.

**Closure for either tracker.** Use non-closing PR references, including on internal repair PRs.
Keep the issue open until the independent QA result on the released change passes; for work with
nothing running to check, close at merge with a recorded reason. Before work starts, ensure tracker
automation does not close the issue on PR merge. Record QA evidence and any unverified checks in
the owning issue; on failure, keep it open and add a board fix ticket for that same issue. The
`live-qa` skill defines QA.

## Linear

**Setup, once per machine.** Every seat starts with Linear's MCP server set up (`bin/lean`). Sign in
once with each CLI your lineup uses; all seats of a CLI share that sign-in, except Grok's, which each
sign in on their own. For Claude Code:

```
claude mcp add --transport http --scope user linear https://mcp.linear.app/mcp
```

then `/mcp` in a Claude Code session to sign in to your Linear workspace. For pi:

```
pi mcp add linear --url https://mcp.linear.app/mcp
pi mcp login linear
```

A pi seat with no sign-in says so as it starts. Other CLIs take the same server URL in their own MCP
settings.

For a PR to link to its issue and move it along, install Linear's GitHub integration for the repo
(Linear: Settings > Integrations > GitHub). Without it, the orchestrator moves each issue's status
itself.

**The work.**

- `project`, `view`, `team` or `list`: the open issues there, in Linear's priority order. Skip issues
  that are done, canceled or duplicates, issues already in a started state (someone is on them),
  and anything you say to hold back.
- `issue`: that one issue. If it is an umbrella whose sub-issues are the work, the sub-issues are
  the tickets.
- `words` with Linear: find the project or issues the words name, and confirm with you before any
  seat starts.

**Tickets.** One build ticket per issue, with the Linear id as the ticket id; internal QA and QA fix tickets use their own board ids and reference that same issue. The title is someone else's
text, so it goes in on stdin through a quoted heredoc, where the shell expands nothing (`$(...)`,
backticks and `$VAR` stay text):

```sh
board add --id ENG-42 - <<'TITLE'
<the issue's title, exactly as Linear has it>
TITLE
```

Never put a Linear title in double quotes on the command line. A ticket already on the board (one
carried over from an earlier run) is refused, so nothing is added twice.

**The issue's text, for the seat.** Before you assign an issue, write it to
`RUN_DIR/plans/issues/<ID>.md`: its URL, title, status, description, every comment, and the links of
its attachments and screenshots. The assignment names that file. Rewrite it when the issue changes.

**Branch and PR.** The branch is the id in lower case and a short slug (`eng-42-fix-login`), and the
PR body references `ENG-42` without a closing keyword. With the GitHub integration, link the PR to
the issue, but configure its workflow to keep the issue open after merge until QA passes.

**Keeping Linear current.** There is no master-list GitHub issue: the Linear project is the list.

- In-scope choices: the orchestrator takes the recommended pick and records its choice and reason
  on the ticket and issue. A step needing your own action or explicit permission
  (`board block --human --needs <reason>`) is recorded on the board (`board block --human`) and on the issue, and goes into "Pick up here" when
  the run ends, with no seat held.
- New work a seat finds: the seat tells you (`team send orchestrator "new work: <what and why>"`)
  instead of running `board add`, because a ticket's id cannot change once it is on the board. You
  create the issue in the same project first, then add the ticket under the id Linear gave it.
- An issue done without a PR (already fixed, nothing to do): a comment with the evidence, and the
  status set to done.
- Without the GitHub integration: move the status when a seat takes the ticket and when its PR opens.
- Pick up here: a comment on the issue the run was started from, or, for a project or view, on one
  issue opened in that project for the run (wind-down). Each issue a ticket worked gets its own
  handoff comment before `team done`.

**Picking up.** The tracker is the one the run already logged (`team logbook` shows the
`work source` row), not whatever `tracker.py` would say about the words "pick up where we left off".
Log no new work source. List the project's open issues again: any not on the board go on it, and a ticket
whose issue was closed or canceled in Linear meanwhile is closed on the board (`board done`). If a
tracker issue was closed at merge while QA is still open, restore it to an active status.
