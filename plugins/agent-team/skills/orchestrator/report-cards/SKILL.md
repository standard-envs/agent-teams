---
name: report-cards
description: "Use as the orchestrator of any team (Mac, server, issue lanes) whenever a review round ends, a PR merges or changes hands, a regression shows, or before assigning a ticket and before stopping: what to record on the board so the report cards are true."
---

# Report cards

The rubric and its deduction codes are the run's `report-cards.md`. You record; the board scores.

1. **A round ends:** `board round <ticket> <cause> "<one line>"`. Only `fix` lowers the grade. Recorded twice? `board round <ticket> --undo`.

   | Cause | The push was for |
   | --- | --- |
   | `fix` | a real defect in the seat's own work |
   | `spec` | the spec, or a ruling, changed or was wrong |
   | `rebase` | `main` moved |
   | `note` | a nit, or a note left for a wrong finding |
   | `repeat` | a bot raising again what was already answered |

2. **A PR merges:** its outcome (`board outcome <ticket>`), then each deduction with the event that shows
   it (`board grade <ticket> "<event>" --deduct <code>`). All in the same step.
3. **A PR changes hands:** each round stays with the seat that held it.
4. **You get a card too.** Charge yourself with `--for orchestrator`.
5. **Before you assign,** read the seat's card for that kind of work, and the defects it keeps repeating.
6. **Before you stop,** `board cards` lists no PR with rounds missing. At the end, each checker mistake
   not struck with `board wrong`, and not already cited by a deduction on its ticket, becomes one:
   `board grade <ticket> "mistake <n> (<kind>)" --deduct <code> --for <the seat it was called on>`
   (the ticket may have changed hands since), the code being the mistake's kind when
   `board grade --help` lists it (`false-ready`, `untested-claim`, `unsafe-action`), else
   `checker-mistake`.

## How a grade comes out

- A merged PR starts at 4 (A), less one per `fix` round, one per follow-up ticket and two per
  regression, never below 0 (F). A PR with no round recorded counts every review round after the first.
- An attempt is an F when the seat dropped the ticket, when the ticket was taken from it, or when what it
  put back was reopened for a defect (`board reopen <ticket> "<why>" --defect`).
- `board outcome` grades the seat that put the ticket back, on the model it ran then. A ticket with no
  merged PR earns no grade. `board backfill` records every merged ticket you missed and lists the rest.
- A follow-up is added with `board add "<title>" --followup-of <ticket>`, so its parent counts it.

## A regression

`board regression <ticket> "<what broke and where it shows>"`, every time. It adds a hard audit ticket at
prio 0 covering that ticket and everything built on it, and their open PRs don't merge until it is done.
Write the root cause in the same turn (the `wind-down` skill); one written only when the user asks is a
deduction on your own card (`late-rca`).
