---
name: wind-down
description: "Use in a team run at every hold, clear, move and stop, and at the end, by the orchestrator and every seat: the handoff on the board at every stop and in the project once, at the end of the run, everything torn down, the RCA in the same turn a failure shows, and every change the team agreed on turned into a plugin PR."
---

# Stopping, for a minute or for good

Use it whenever work stops: a ticket held, a seat cleared or moved, a PR merged, the end of the run.

## Each seat

1. **Hand off.** For each ticket you hold, `board handoff <ticket> "<state; what's left; next step>"`.
   Going without is a deduction (`no-handoff`). A `board put` note does not count as a handoff: run
   `board handoff` first, then `board put`.
2. **Tear down.** List what you started (servers, databases, workers, background jobs, browser tabs)
   and show each one stopped. If a stop is refused, send the orchestrator the exact command; it stays
   on the list until it's down.
3. **At the end, what went wrong:** each mistake, yours or one you saw, with its owner and the event or
   PR that shows it. "Nothing" is a claim: check `board handoff --seat <seat>` and your review threads
   first. A tool failure names the exact command, its output and the event or message, and a cause
   is named only once you have tested it. Leaving it out is a deduction (`no-what-went-wrong`).

A file in the run folder (`handoffs/<seat>.md`) is optional, for what doesn't fit on a line. Logbook
lines go through `team log` only: a raw append to `logbook.md` is refused.

## The orchestrator

**"Pick up here": one issue per run, in the project being worked on** (on GitHub, the master-list
issue; on Linear, a comment on the issue the run was started from, or, for a project or view, on one
issue the orchestrator opens in that project for the run). The orchestrator opens it at startup, before the first assignment, with the `start` line
`team commits` prints at the top: where the repo stood on GitHub and in the run's checkout before any
seat started (the launcher took that reading). After that the board is the live record, and the
orchestrator does not edit the issue again until the end (the "Before the end" steps), or until the user
asks for a handoff or a restart. Each time it writes the issue, it keeps the same text for the saved run:
`team issue <link>` with the text on stdin. Its text is `board handoff` with no ticket, plus the user's rulings, and it
replaces the issue's description (on Linear it is that one comment, edited, and the issue's description stays as it was), except the list of held and planning items the board never had (on
GitHub they live only there): that list stays as it is. Each worked tracker issue gets its one handoff comment in the
same step. Check it: list each worked issue's comments before `team done` (on Linear, `list_comments` on each issue the board's tickets name). A seat that hands off after it was written is added to it in that same turn.

**The teardown list is yours.** Check it before you clear a seat and before you say "done" or "restart".

**RCA in the same turn.** When a regression or a failed ticket shows, write its root cause then, in the
first person: what happened, why, and the fix that stops it happening again, marked as in place, in a PR,
or not built. One written only when the user asks is a deduction on your own card (`late-rca`).

**Before the end:**

1. Write a handoff only for a ticket that has none (`board show <ticket>`): yours replaces the seat's
   own, which says more. Work from `team roster` and `board show`, not memory. Send the wind-down to every seat the roster
   lists with a ticket or an open PR, check `board handoff --seat <seat>` before asking a seat for a
   handoff, and check "Pick up here" against `board show`. The wind-down message to a seat lists every
   ticket `board show` gives it (taken or in review). "Every seat handed off" is said only when
   `board left` names no ticket without a handoff.
2. `board cards` lists no PR with rounds missing, and `board handoff` names no ticket without a line.
3. Every ticket is graded, failed and reassigned ones too, with an event for each deduction. Grades
   and the plugin edits below are written in this turn, never left for the next session.
4. **Agreed changes become plugin PRs.** A rule the team agreed on goes into the plugin (its skills,
   brief, board or hook) before the run ends; one that lives only in the run folder or a tracker comment
   is lost. A lesson a seat should have had goes into the matching skill, with the event that taught it.
5. Nothing is done until every released change passed QA or has a recorded reason that nothing runs to
   check (the `live-qa` skill).
6. Nothing is running.
7. Tell the user what merged, what QA passed or remains open and who holds it, and what went wrong.
   The first wind-down message lists the marks per seat, from the board. The message to the user lists
   "What went wrong" from `board handoff`, with each seat's checker mistakes by kind. Each QA result is
   the seat's last `board handoff` line for that ticket, quoted. Each round count is the `outcome`
   row's `rounds`. None comes from memory.
   In "Pick up here", quote permissions in the person's words and preserve their exact scope.
   A one-time permission never carries over to another PR, commit or run.
8. **Where the repo ended.** Once `board left` names nothing, run `team commits end` and put its `start`
   and `end` lines at the top of "Pick up here" in its last update, then keep that text with
   `team issue <link>`. A run of the work is `start.checkout.sha` to `end.remote.sha`.
9. **End the team with `team done`**, in the same turn as step 7, once every branch is pushed and
   `board left` names nothing (no PR unmerged unless it is handed off to the next run, no ticket taken,
   every started ticket handed off). It
   refuses and lists what is left until then. It reads where the repo ended again, closes every seat's
   tab or session and the run's helpers, then saves every seat's session logs, the run folder and the
   board as one run under `~/.local/share/agent-team-runs/<team>/`, where the skill-refinement loop reads
   it, with both readings and the issue's kept text in its `run.json`. Stop after it.
