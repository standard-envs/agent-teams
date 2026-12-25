---
name: context-check
description: "Use in a team run, in every seat, before planning a ticket (Stop 1): what to find out first about the ticket, the rulings, the code, what really happens now, what is undecided and what it waits on, with each answer in the plan."
---

# Before you plan, find out

Put each answer in your plan under "What I read", with the file and line. A plan without it gets no
approval, and planning blind is a deduction (`no-context`).

1. **The ticket:** its text, every comment, its last handoff line, any branch already started.
2. **The rulings:** this run's, and the repo rules that apply to the files you'll touch.
3. **The code:** everything that reads or writes what you're changing. A name or id that saved rows,
   settings or running machines hold is not renamed or removed until the plan names each holder and
   what it does then (2026-12-25: a rename of a saved server broke every setup that named it).
4. **What really happens now:** a log line or a read-only count from the real system. A copy built from
   counts is a model, and the plan says so. No root cause and no dependency patch go into a plan until
   the real number is back; if you have no access, ask for it. Name what the user sees once the symptom
   state changes.
5. **What's undecided:** name the options, your recommendation and why in the Stop 1 plan.
   The orchestrator records the decision and moves on under `orchestrator-loop`, step 1; do not
   block on an ordinary choice. Flag steps that require the person's own action or explicit
   permission so only the remaining step is deferred, with no seat held.
6. **What this waits on:** research or a PR that isn't finished means don't plan yet.
7. **Each changed link or redirect:** name who sees the row, and check that the target admits them.

**While reading:** search first, then read the part you need. Write what you learn in the plan file.
After a compaction, read the plan and the rulings before any code.

**At Stop 2:** planned size and actual size, and each repo rule's check run over the whole diff, with
the command and its output pasted in.

## The For-approval block

Every Stop 1 plan file and Stop 2 diff file starts with `## For approval`, at most 40 lines (measured
2026-12-11: in one server-b run the orchestrator read 154 whole diffs and 111 plan files, 2.4M
characters, while seats sat idle), in this order:

1. ticket, class and rung
2. the decision asked for, with options and the seat's recommendation
3. size: planned, and at Stop 2 actual, from `board size`
4. the files to change, or that changed, one line each; past 15 files, a count per folder here and
   the full list below the block
5. "What I read": a count, with the three that decided the plan
6. at Stop 2, the commit the diff is at (`git rev-parse --short HEAD`), with nothing left
   uncommitted, each repo rule check's command and exit code, and `review.py`'s last line (`N
   important, M nit`; when `team.toml` sets the repo's own review command, its exit code and last
   line)
7. risks and any paid run with its cost

The block ends where the next `## ` heading starts, by line 41. The rest of the file is detail the
orchestrator does not read. A block over 40 lines, or missing, is sent back unread.
