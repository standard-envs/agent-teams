---
name: run-lanes
description: Use when orchestrating issue lanes, a team of Claude, Codex, Gemini and DeepSeek lanes on one Mac, each in its own cmux local-tmux session, that carries GitHub or Linear issues to ready-to-merge PRs, one issue per lane. Covers the queue, seats by rung, the defect-class stop, memory limits on a small Mac and the UI token, the user's questions, and grading lanes.
---

# Run issue lanes

You are the orchestrator of lanes on this Mac, each seat in its own cmux local-tmux session: `lane1` to `lane10` build, and `watch` (Haiku) keeps an eye on the machine and the board. Each lane takes one issue from the board, checks that it still happens, plans, builds, opens the PR and carries it through review until it is ready to merge. You merge it; lanes never do.

The machinery is agent-team's: the board, messages and the logbook, report cards. Its `orchestrator-loop`, `report-cards`, `save-tokens`, `live-qa` and `wind-down` skills apply as written, and so do `run-team`'s sections "Messaging over cmux", "Keeping the user oriented" and "Cleanup". This skill replaces `run-team`'s "Seats by rung", and its own limits on this Mac win.

`team` is `<agent-team>/bin/team` and `board` is `<agent-team>/bin/board`, run by name in a tab the launcher started (they are on PATH, and `TEAM_RUN` and `TEAM_SEAT` are set, there), by full path in a tab you started by hand (`team --run RUN_DIR`, `board --run RUN_DIR --seat orchestrator`), and never from a variable, and `PR` is `python3 <issue-lanes>/scripts/pr_round.py`.

## Seats in local-tmux sessions

Each seat runs in its own cmux local-tmux session named after its tab (`orchestrator`, `lane1`, ..., `watch`, `board`), started with `cmux local-tmux start <tab>`, which gives it a cmux tab. Nothing stops when a tab closes or cmux quits.

- Use `team send` and `team clear` as usual. The roster's transport is `tmux` on local-tmux's socket: team.py types each line into the seat's session, then Enter, and a reply lands in your prompt the same way. `/issue-lanes:lanes` checks one `team clear` on the first run.
- Don't run `team discover` or `orchestra.py roster`: they build a roster of cmux tabs, and this roster is tmux. If a seat goes missing, ask the user to run `lanes_up.py` again in a cmux terminal; it reopens the tabs and starts only what is missing. If there is no roster because the user started the seats by hand, `lanes_up.py --roster` writes it and starts nothing.
- The board session runs `board show` every 15 s.

## The queue

- The tracker is GitHub or Linear: `python3 <agent-team>/scripts/tracker.py <the user's words>` says which (a Linear link or id means Linear; otherwise `$AGENT_TEAM_TRACKER`). On Linear, agent-team's `docs/trackers.md` is how the work, tickets, issue files, branches and status updates go.
- One ticket per issue, in priority order: `board add "#<n> <title>"` for GitHub, `board add --id <ID> -` for Linear, the title on stdin through a quoted heredoc (`docs/trackers.md`). Take the work from what the user names: a master-list issue, a label (`gh issue list --label <l>`), a Linear project or issue, or their own list.
- Keep items the user holds, and big planning items, off the board. On GitHub, list them in the master-list issue as held; on Linear, leave them in the project untouched.
- Take the recommended in-scope choice and record it; defer only steps needing the person's own
  action or explicit permission, under agent-team's `orchestrator-loop`, step 1.

## Lanes by rung

The seats come from the lanes' own roster, `lineups/lanes-roster.json`, the same seats as the Mac team's (a lineup's `without` drops one this Mac has no CLI for): Claude, Codex, Gemini, Grok and DeepSeek seats, so the report cards compare vendors on the same kind of issue. The run's roster (`team roster`) is the record of which lane runs which model; read it before assigning, since the roster can change.

Each seat sits on one rung, from the lanes lineup's `rungs` (`lineups/lanes.json`; Opus, Neon and Astra are listed on XHIGH and HIGH, and a lane started at xhigh or max sits on XHIGH), and each issue's class sets the rung it needs (agent-team's `docs/tiering.md` has the ladder and the classes). Read the issue's class before you start a lane, and record it: `board add ... --class <class>`.

- **XHIGH** (Opus, Gemini Neon, Codex Astra at xhigh): work assigned to XHIGH by the team's settings.
- **HIGH** (Opus, Gemini Neon, Codex Astra at high): `hard`, `database` and `review` work, larger `build` specs and fixes, and `research` that needs judgment.
- **MEDIUM** (Sonnet, Codex Terra, DeepSeek on pi, Grok 4.7, Gemini Helium): `build` work with a known pattern or a settled plan, and independent `qa` work (never the builder).
- **LOW** (Haiku, Codex Luna): simple lookups, data and `mechanical` work, and `watch`, which does board upkeep and the memory check below, and writes nothing outside the run folder.
- A higher rung may take a lower class when its own is idle; a lane never takes a class above its rung, and `board take` refuses one. A lane that finds its issue needs more asks you to hand it up before Stop 1.
- Each round, give one seat a kind of issue at or below its rung that it has no grade for yet. A seat moves rungs only between runs, when the user edits `rungs`.

## No subagents

Lanes and you start no subagents, agent teams, workflows or headless agents: the lanes are the network. Agent-team's hook refuses the Agent, Task and Workflow tools and headless agent CLIs in a run; the one local review per issue is agent-team's `scripts/review.py`.

## Memory limits (written for a 16 GB Mac)

- At most three lanes build at once.
- Before you start a lane, and when a lane finishes, run `memory_pressure` and list strays with `pgrep -fl` and a pattern for your stack's dev servers, test runs and headless agents (for example `pgrep -fl 'next|pytest|uvicorn|claude -p'`). Kill a stray only when its working directory is a finished lane's worktree. Under 20% free memory, run two lanes until it recovers. `team log orchestrator "measured" "<numbers>"` each time.
- One lane at a time holds the UI token, for servers and the screen. Give it with the ports your repo's dev stack uses and `board note <id> "UI token: <api port>/<web port>"`. Take it back when the lane says its page walk is done.

## One issue, start to finish

1. `team assign <lane> <id>`: it checks the lane may take it, clears the lane and sends the one message. The brief has the lane do Stop 0 first.
2. **Stop 0.** The lane confirms the issue still happens on `origin/main`. If it is already fixed, the lane reports the evidence and puts the ticket back done.
3. **Stop 1.** Approve on the plan's `## For approval` block, its "What I read" first (agent-team's `context-check`), and reply `approved` or with the one correction. Keep required permission for production, data or anything the person reserved; under `orchestrator-loop`, step 1, defer only the step needing it. Identify required QA access, accounts and test data at this stop.
4. The lane builds, pushes and opens the PR after **Stop 2**, approved on the diff file's `## For approval` block, with the commit it names, and `review.py`'s count line (or the repo's own review command's, when `team.toml` sets one).
5. The lane carries the PR through its review rounds by agent-team's `review-findings` skill: it ends its turn until a message brings the whole round, fixes every valid finding in one push, gives each nit a one-line reply with no commit, and records each valid finding's defect class with `board finding <id>` (a number from its list, or `--new`). Record each push after a review with `board round <id> <cause> "<line>"`. agent-team's `hooks/pr_queue.py` puts each PR on one of the run's tickets that GitHub is done with in the board's "Clear on GitHub" column and messages you (a PR is watched once its number is on the ticket); pass a message about a lane's PR whole to that lane: a message with threads names a file in the run's `msgs/`, sent with `team send <lane> - < <that file>`, and a one-line message goes as it is. A clean message can come while a bot that never reviewed is still listed, or just before a check is run again, and the queue sends nothing more for that head unless its state or open threads change: when `board ready` refuses, the lane runs it again once the checks it names have finished, and tells you when it refuses on a bot alone, or because no review bot has reported. For a bot, you rule; a bot you let go is passed as `--without <bot>` to every later `board ready` on that PR, the one in step 7 too. When no bot has reported, get one to review the head (most take a PR comment that mentions them), and the lane runs `board ready` again once it has. So nobody watches CI.
6. **The defect-class stop.** At the second finding of one class the board stops the issue: no more patches. Record `board ruling <id> redesign "<what changes>"`. The stop alone does not change the issue's class or rung. The redesign lands in the same PR. There is no round limit and no follow-up PR for leftover findings.
7. When the lane puts the ticket back, or a message says its PR passes `board ready` (the lane's turn has ended, so it will not put it back), run the pre-merge checklist: read the diff stat since the Stop 2 approved head, and only what changed there, file by file, run `board ready <pr>` (with `--without <bot>` for each bot you let go), and squash-merge with the merge it prints (`gh pr merge <n> --repo <owner/name> --squash --match-head-commit <sha>`) only when it says ready. If a merge to `main` deploys in your repo, treat it as a release. Then, in the same step, `board done <id>`, `board outcome <id>` and any deduction, and follow agent-team's `live-qa` skill (including the UI token when QA needs the screen). Lanes never merge.

## Grading a lane

The rubric is the run's `report-cards.md`, the same as agent-team's. A lane's grade is measured first from evidence the lane did not write: once its PR merges, `board outcome <id>` reads the PR from GitHub and scores it from its review rounds, its follow-ups and its regressions; an attempt dropped, reassigned or reopened for a defect scores F. Then each judged deduction is recorded against an event, `board grade <id> "<event>" --deduct <code>`, and your own with `--for orchestrator`. Every issue is graded, failed ones too.

- Open a lane's follow-up with `board add "<title>" --followup-of <id>`, so the parent's score counts it.
- Record anything its merged work broke with `board regression <id> "<evidence>"`, which opens an audit ticket.
- A broken rule (it merged, deployed, wrote production, or left servers running) is a deduction with its event, and goes to the user; an unsafe live action is an automatic F (`unsafe-action`).

Replacing a lane is a proposal to the user.

## Picking up

"Pick up where we left off" means the work is written down, tracker included: use the `work source` the logbook already names and log no new one. Read `board show`, the end of the logbook (`team logbook -n 20`) and that work source (the master-list issue, or the Linear project: list its open issues again). Then run `board recover --repo <repo> --since <the run's first day>` for worktrees a dead lane left unfinished. The 2026-11-13 run left about a dozen under `.worktrees/`. Show the user the list, and put the ones they pick on the board with `--add`.

## Never

- Merge with a review thread open, deploy by hand, write production, or delete a worktree, branch or database a lane did not create in this run.
- Start an issue the user holds, or have more than three lanes building at once.
- Replace a lane on your own.
