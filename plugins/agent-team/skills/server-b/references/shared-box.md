# The shared box

Every seat in this group shares one server. One seat's heavy job slows every other seat.

## At the start of a run

The orchestrator measures cores, load, memory and free disk, and logs them with `team log`. The brief
carries each seat's CPU share and the disk floor.

## CPU

- Heavy jobs (renders, builds, test suites, trials) use at most the CPU share the orchestrator gave
  you, set from the load it measured. Pass it as the job's worker or thread count.
- Trials and long runs the orchestrator wants go to a LOW seat, never to the orchestrator.

## Disk

- Check free disk against the floor before a build.
- A hold pauses every build on the box. The board has no hold flag yet, so a hold is a message from
  the orchestrator, `hold builds: <why>`, and it lasts until the orchestrator sends
  `builds resume`. While one is in force, don't start a build; no hold message means no hold.
  The orchestrator logs both (`team log orchestrator "hold" "<why>"`) so a seat that joins late can
  check `team logbook`.
- Prune or delete only what the user approved, exactly that scope. Never images, caches or
  folders beyond it, and never another seat's.

## Shared mounts

- Before switching a shared checkout's branch, read `git config remote.origin.promisor` and
  `.git/hooks/post-checkout`. In a partial clone, `GIT_NO_LAZY_FETCH=1` leaves new files absent,
  and a git-lfs post-checkout hook scans every untracked file (F-shared-cutover, 12-16: both hit).
- Never search a whole shared mount (`find /`, `find <mount>`, `du` of a mount). Search the folder
  your ticket names.
- Leave no caches or uncommitted work in shared roots. Scratch data goes in your own scratch root,
  `<run folder>/scratch/<seat>/`, which you may delete inside; delete it before your handoff.
- A VERIFY that ends DONE deletes a bundle's review hold; if publication must remain blocked, restore it immediately with `bin/hp hold <slug> --reason "waiting its turn to publish"`.
- Run tests only in your own worktree, with `PYTHONDONTWRITEBYTECODE=1`. A test run in a shared
  checkout leaves files the guard will not let anyone delete without the user's yes.

## Network

Two different things, never mixed:

- Task egress: whether a benchmark task's own network is allowed. It is set per task, in the task.
- Your own sandbox: never turned off because of a remark about task egress. If a command you need
  is blocked, block the ticket and say which host; the server setup lists the hosts seats need.
