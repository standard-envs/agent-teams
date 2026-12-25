# Tiering: which seat gets which work

Every team reads this file: each lineup's `rungs` names the seats, and this file says what each rung
does.

## The ladder

Rungs are by what the work is, not by who is free. Opus, Neon and Astra are listed
on both XHIGH and HIGH, and the effort a seat launches at picks between them: at xhigh or max it sits on XHIGH, below
that on HIGH. Every other seat sits on one rung. So the lanes a team starts are fixed before the
first ticket, and moving Opus, Neon or Astra between the top two rungs is an effort change in the
roster.

| Rung | Work | Seats |
| --- | --- | --- |
| XHIGH | work assigned to XHIGH by the team's settings | Opus, Neon, Astra at xhigh |
| HIGH | judgment, design, security, architecture, database, reviews, larger builds | Opus, Neon, Astra at high |
| MEDIUM | smaller settled specs and fixes, independent QA | Sonnet, Terra, DeepSeek, Grok 4.7, Helium |
| LOW | near-mechanical: simple lookups, data work, clerk, publish loops, renames | Haiku, Luna |

The seat named `grok` runs Grok 4.7 through `cursor-agent`; Cursor and Grok Build are one CLI now.
Reasoning levels are set in each roster and are not changed from here. With the Mac roster as it
ships, Opus runs at xhigh (XHIGH) and Neon and Astra at high (HIGH).

## Step classes to rungs

| Step class (`team.toml`) | Rung |
| --- | --- |
| research | HIGH: research that needs judgment |
| mechanical | LOW: simple lookups too |
| build | MEDIUM for a small settled spec, HIGH for a larger one |
| hard | HIGH |
| database | HIGH: SQL, migrations, triggers, locking, index and query-plan work |
| review | HIGH: another seat, and another model family when available |
| qa | MEDIUM, never the builder's seat |
| ruling | the orchestrator |

A ticket goes to a seat on its class's rung. When every seat on that rung is busy, a seat on a higher
rung may take it; a seat on a lower rung never does. `board.py take` refuses a class whose rung is
above the seat's.

A defect-class stop requires a redesign ruling, but does not by itself change the ticket's class or
rung. The redesign lands in the same PR.

The orchestrator is never the runner. Trials, prunes, CPU pinning and publish loops go to a LOW seat,
even when the orchestrator could do them faster. No seat watches PRs: `hooks/pr_queue.py` does.

Lessons that set this table: security reviews and security-critical builds on LOW seats were missed
or wrong; a XHIGH builder spent a day on bulk metadata rewrites; a HIGH seat spent a day on a
mechanical publish loop; an orchestrator running trials itself competed with its own seats; database
guards, migrations and query-plan work on MEDIUM and LOW seats grew into five-PR chains.

## Where a seat's rung lives

In each lineup (`lineups/*.json`, and issue-lanes' `lineups/lanes.json`), under `rungs`: each rung
lists `model_window` names from the lineup's roster. Every seat is listed once, except a model listed
on both XHIGH and HIGH, whose seat's `reasoning` picks between them (`board.py`'s `seat_rung`).

## Trying and moving a seat

`explore_per_round` tries a seat on a step class it has no grade on, at or below its own rung, never
above it.

A seat changes rung only between runs, and only on grades (`grading.md`):

- Up one rung: after 3 graded tickets in one step class, a seat averaging B or better is proposed one
  rung up.
- Down one rung: two D or F grades in a row in one class.

A move is a proposal to the user, with the cards that support it. The user edits the lineup's
`rungs`; the orchestrator never does.
