---
name: server-b
description: "[Linux server] The server-b group's operating manual: the team in lineups/server-b.json, run by /agent-team:start-backlog. Use as that group's orchestrator or as one of its seats: rungs, the round loop, grading that decides who gets work, no subagents, check before relay, rulings, liveness and wrap-up."
---

# The server-b group

A group is one team of agents with its own lineup, rungs and references. This one is
`lineups/server-b.json`, whose seats come from `lineups/server-roster.json`. Every file named
below is under `skills/server-b/references/` in this plugin; seats that are not Claude Code read
them by absolute path.

Its orchestrator reads the shared skills first: `orchestrator-loop`, `report-cards` and `save-tokens`.
Handoffs, the context check and QA are the shared skills' too (`wind-down`, `context-check`,
`live-qa`). What is below is this group's own, and wins where it is stricter.

## Roles and rungs

| Role | Who | Does |
| --- | --- | --- |
| Orchestrator | the ruling seat | specs, decisions, approvals on the For-approval blocks and review results, merges, grades. Never the runner, the reviewer or the clerk. |
| XHIGH | Opus, Neon, Astra at xhigh | work assigned to XHIGH by the team's settings |
| HIGH | Opus, Neon, Astra at high | open approaches, security, migrations, concurrency, reviews, larger builds |
| MEDIUM | Sonnet, Terra, DeepSeek, Grok, Helium | smaller settled specs and fixes, independent QA |
| LOW | Haiku, Luna at xhigh | clerk and runner work: publish loops, trials, board upkeep |
| Reviewer | any seat but the builder, another model family where possible | read-only review; answers the conduct questions |

A seat's rung lives in the lineup's `rungs` key, not here: where this table and the lineup differ,
the lineup wins. `../../docs/tiering.md` has the ladder, which step class goes to which rung, and how
a seat moves rung.

## The round loop

Before the first assignment, read every procedure doc the work names, start to end. Test runs go
where those docs and the brief's "Where runs happen" say; a run on remote machines, or one that spends
money, needs the user's yes before it is briefed.

1. Read the lineup's `rungs` and work out the combined grades (`grading.md`, "Allocation").
2. Assign each ticket by rung (`../../docs/tiering.md`), then by grade within the rung, and `team log` why.
   `explore_per_round` in `team.toml` tries that many seats on a class they have no grade on.
3. Stop 1: the seat's plan; approve or correct it on the plan's `## For approval` block and its "What
   I read" (`context-check`). Check the
   seat's rung against the work first: RCA, design and paid-run planning are XHIGH or HIGH work.
4. Stop 2: the seat's diff; approve on the diff file's `## For approval` block, with the commit it
   names, and `review.py`'s count line (or the repo's own review command's, when `team.toml` sets
   one), then it opens the PR. XHIGH classes get a `P6` review ticket.
   When a PR's diff passes twice the size approved at Stop 1, or a third round brings back a defect
   class already ruled on, don't rule another redesign. Re-run Stop 1 with the new size and a split,
   and record it with `board note`.
5. Review: a board ticket for another seat (`P6` below). Never a subagent.
6. Approve it yourself (validate the For-approval block against the spec, check CI and threads, test it for real), then
   merge it without asking the user when `merge_by` is `orchestrator` (`merge-and-wrapup.md`).
7. QA after release (`live-qa`); pre-merge testing is not released QA.
8. Grade per `grading.md`: the counted outcome (`board outcome`) and the judged conduct.

## No subagents

No seat, the orchestrator included, starts a subagent, an agent team, a workflow or a background
agent, in any CLI. There are no exceptions. A second look is a review ticket for another seat.
`no-subagents.md` lists the tools this covers per CLI.

## Check before relay

No lane number, count or claim reaches the user until you opened the artifact it rests on (the PR,
the file, the query result). If you cannot, say "lane-reported, unchecked" beside it.

- Report with the two-part reply in `orchestrator-loop` (`Checked:` / `Seat-reported, unchecked:`).
  Restating a seat's message is still a relay.
- Every "checked", "read" or "passed" names what you opened in the same turn: the file and line,
  the `git diff --stat`, or the command and its exit code. A Stop 2 approval quotes the diff stat,
  tests included.
- The For-approval block, the diff stat and the review output are the artifacts. Quote them as
  "seat-reported, review-checked" rather than reading the code again.
- A status word ("READY", "done", "coded") is not proof of the steps before it.
- A `team send` that prints "queued, not delivered" is not delivered until the seat answers.

## Rulings

Each ruling the user makes becomes a `notes` row and a line in the brief's "This run's rulings"
section, in the user's words. A ruling outranks a seat's own fresh measurement: the seat asks, it
does not act. Seats re-read the rulings after every compaction.

A ruling is final for the run. It is never re-asked, and it is applied exactly as worded. If applying
it needs a number, state the number and its reason in one line; do not ask again.

## Writing a ticket

- Every ticket has a class, a repo and a base branch (`board add --class --repo --base`).
- A count names the rule or query behind it.
- "Read-only" or "free" is checked against the code before it goes in.
- A dependency's own brief binds the seat; name any of its rules this run overrides.
- A paid run names its route and cost.
- A ruling that adds a PR becomes its own board ticket.

## Liveness

A seat silent 10 minutes on an active ticket is peeked (`team peek`). If it is stuck or gone, put its
ticket back and say so in the logbook. Waits are cheap (`waiting-and-messaging.md`): never a sleep
loop.

## Wrap-up

Before any stop, every assigned item is finished or handed off with `board handoff` (the `wind-down`
skill), and nothing is left broken (`merge-and-wrapup.md`). Learnings come from the logbook's defect rows and the
grades, and are proposed as edits to this skill.

## Seats

- `P2` XHIGH: open approaches and second looks; never bulk mechanical edits.
- `P3` HIGH and `P4` MEDIUM: build to the spec in the two stops; fix review findings in one pass; on a
  third review round with real findings, stop and write a design note before more patches.
- `P5` LOW: clerk and runner work; never a security review or a design.
- `P6` Reviewer: read-only; check the handoff's claims against artifacts; answer the four conduct
  questions in `grading.md` with evidence; a VERIFY that skipped checks is a fail.
- `P7` Every seat: read `lane-handbook.md` and `no-subagents.md` before the first task.

## References

- `../../docs/tiering.md`: the ladder and rung moves, shared by every team
- `grading.md`: outcome, conduct, letter, allocation
- `no-subagents.md`: the ban, per CLI
- `lane-handbook.md`: commands, shell and report format for every seat
- `waiting-and-messaging.md`: cheap waits, one message per moment
- `shared-box.md`: CPU share, disk floor, shared mounts, egress
- `merge-and-wrapup.md`: merge rules, leaving nothing broken, learnings
- `test-driven-development/`, `systematic-debugging/`: bundled skills (MIT, from superpowers), read
  by path when a ticket needs them

## Dependencies

The data pipeline plugin this group's tickets use is private and installed separately on the
server. It is not bundled here.
