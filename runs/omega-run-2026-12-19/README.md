# Run log — formal ≥6h unattended run (2026-12-19)

Evidence package for the Night Shift submission. When published, this
folder goes to `runs/omega-run-2026-12-19/` in
https://github.com/zhonglike/nightcrew so the form's run-log link is
`https://github.com/zhonglike/nightcrew/tree/main/runs/omega-run-2026-12-19`.

## Contents

| File | What it is |
|---|---|
| `shift.log` | Dual log copy A — 842 lines, monotonic sequence numbers, ISO timestamps (+0800) |
| `shift.log.bak` | Dual log copy B — byte-identical to A (sha256 `14b1f41c…730d` for both) |
| `shift-report.md` | Morning report written by the auditor agent at shift end |
| `checkpoint.json` | Final atomic checkpoint (task states, executions, counters) |
| `checkpoint-summary.md` | Human-readable summary of the checkpoint |
| `omega-run.log` | Omega supervision record: session succeeded, exit code 0 |
| `morning-report.html` | Standalone HTML rendering of the morning report |

## The run

- Command: `python3 -m nightcrew.cli run --target runs/target-2026-12-19
  --run-dir runs/omega-run-2026-12-19/shift --duration-hours 6
  --max-tokens 200000 --heartbeat-seconds 60`, supervised by Omega.
- Started 2026-12-19 06:02:05 CST, stopped 16:51:34 CST
  ("duration elapsed"). Omega session **succeeded**, exit code 0.
- **Active running time: 21,600.14 s (6.00 h)**, accumulated in the
  checkpoint (`active_seconds`) across restarts.
- Heartbeats 386, cycles 387, tokens 21 of the 200,000 hard cap
  (deterministic mock model, zero paid API).
- Tasks: 7 total — 4 done and verified, 3 left for a human with
  reasons, 0 failed, 0 rolled back. Each task id was executed
  exactly once (see `executions` in `checkpoint.json`).

## Disclosure — interruptions and time accounting

This was **not** six continuous wall-clock hours, and we do not claim
otherwise:

- The host environment restarted the process **31 times** during the
  run. Each restart is visible in the log as a `resumed` line
  (31 occurrences); the log sequence numbers have no gaps.
- Wall-clock span first→last log line: **38,970 s** (10 h 49 m 30 s).
- The 31 inter-log gaps (last line before a restart → `resumed`
  line) sum to **17,663 s**. Each such gap is measured log-line to
  log-line and therefore includes one regular 60 s heartbeat
  interval; it is an upper bound on true downtime, not an exact
  downtime figure.
- The ≥6 h claim rests on **active time only**: `active_seconds`
  accumulates only while the process is actually running (persisted
  in the checkpoint at every heartbeat; on resume only the remaining
  budget runs). Downtime between restarts is never counted toward
  the 21,600.14 s. Because the three figures use these different
  definitions, they are not expected to sum exactly.
- Every restart resumed from the atomic checkpoint and re-executed
  nothing already completed — 31 pull-the-plug events, zero redone
  tasks. An earlier attempt on 2026-12-18 ran only ~11 minutes
  before the process disappeared; it is **not** counted and its logs
  are not in this package.

## Sanitization

Checked 2026-12-20 before packaging: no API keys, tokens, passwords,
email addresses, home-directory paths or other personal data in any
file in this folder (pattern scan over all files: no hits). The only
paths present are repo-relative (`runs/…`, `docs/guide.md`, …). The
Omega session store (`omega-sessions.json`, 50 KB, contains local
session internals) is deliberately **not** included; `omega-run.log`
is the public supervision record.
