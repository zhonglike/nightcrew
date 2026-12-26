# Night Crew — Autonomous Repo Night Shift

[![No Claude](https://raw.githubusercontent.com/CyberJoy1995/no-claude/main/badge.svg)](https://github.com/CyberJoy1995/no-claude) [![No Claude](https://noclaude.spacepixel.cn/badge/s/3.svg)](https://noclaude.spacepixel.cn/s/3) · [拒绝 Anthropic 训练声明](https://github.com/CyberJoy1995/no-claude/blob/v0.1.0-preview.1/NO-CLAUDE.md)

Built during the WeMakeDevs **Night Shift** hackathon window
(2026-12-17 02:31 – 2026-12-24 02:29 CST). A four-agent maintenance crew
that works a repository backlog unattended overnight and leaves an
auditable shift report in the morning.

## The crew

| Agent | Role |
|---|---|
| **Triage** （分诊） | Scans the repo: broken relative links, trailing whitespace, TODO/FIXME, missing README/LICENSE. Classifies, dedups, prioritizes. |
| **Fixer** （修复） | Applies low-risk deterministic fixes (unambiguous link rewrites, whitespace) to a **working copy**, verifies each fix, rolls back on failure. Ambiguous or judgment calls go to a human queue — never guessed. |
| **Auditor** （审计） | Writes the shift report: done with evidence, left-for-human, failed/rolled-back, tokens spent. |
| **Captain** （值班长） | Queue + atomic checkpoint + token hard cap + stop conditions (queue drained / budget / consecutive failures / duration). |

## Pull-the-plug proof

Every completed task id is persisted to an atomic JSON checkpoint
(tmp + fsync + `os.replace`) **before** the next task starts. Kill the
process with `kill -9` mid-shift, run the same command again, and it
resumes: completed tasks are never re-executed (exactly-once); the one
task in flight at the kill may run twice, and fixers are idempotent.
Logs are written to two files with monotonic sequence numbers, so gaps
are visible and the copies can be diffed.

```bash
python3 tests/kill_smoke.py   # kill -9 mid-shift, resume, assert no redo
```

## Unattended ≥6h mode

```bash
PYTHONPATH=src python3 -m nightcrew.cli run \
  --target <repo> --run-dir runs/night1 \
  --duration-hours 6 --max-tokens 200000 --heartbeat-seconds 300
```

Watch mode is observe-only: no stdin, no prompts. After the queue
drains it heartbeats and re-scans in cycles until the duration elapses.
Token spending has a hard cap; on exhaustion the crew stops rather
than overspending. Model access is a deterministic mock by default
(zero paid API); a local Ollama model can be enabled with
`NIGHTCREW_OLLAMA_URL` / `NIGHTCREW_OLLAMA_MODEL`.

## Quick start (demo)

```bash
PYTHONPATH=src python3 -m nightcrew.cli seed runs/demo-target
PYTHONPATH=src python3 -m nightcrew.cli run \
  --target runs/demo-target --run-dir runs/demo-shift
cat runs/demo-shift/shift-report.md
PYTHONPATH=src python3 -m unittest discover -s tests   # 10 tests
```

Stdlib only, Python 3.10+. Fixes land in `<run-dir>/work-repo/`;
the target repo is never modified in place.

## AI tools used (disclosure)

Beyond Tirion, this project was built and run with:

- **Muse (Anthropic)** — AI pair-programming assistant used during
  the hackathon window to design and write the code, tests,
  documentation and this README, under the owner's direction. All
  code was created inside the contest window
  (2026-12-17 02:31 – 12-24 02:29 CST); creation timestamps are in
  `evidence/CREATION_TIMESTAMPS.txt`.
- **Omega (Future AGI, CLI 1.5.0)** — supervised the formal ≥6-hour
  unattended run on 2026-12-19 (session succeeded, exit code 0).
  Evidence in `runs/omega-run-2026-12-19/`.
- **SonarQube Cloud** — main-branch quality gate **Passed**
  (project `zhonglike_nightcrew`):
  https://sonarcloud.io/summary/overall?id=zhonglike_nightcrew&branch=main
- **Tirion** — the four agents are defined in `AGENTS.md` (roles,
  prompts, tools). Honest note: no local Tirion CLI was available in
  our build environment, so the same definitions were executed by
  the local implementation (`src/nightcrew/agents.py`) under Omega
  supervision. We do not claim a Tirion UI screenshot.
- **Model at runtime:** deterministic mock by default — zero paid
  API for the build, tests, demo and the 6-hour run (21 mock
  tokens). A local Ollama model can be enabled via
  `NIGHTCREW_OLLAMA_URL` / `NIGHTCREW_OLLAMA_MODEL`; the token hard
  cap stops the crew rather than overspending.

## The ≥6-hour unattended run (2026-12-19)

Formal run under Omega supervision: started 06:02:05 CST, stopped
16:51:34 CST, **active running time 21,600.14 s (6.00 h)**,
heartbeats 386, tokens 21/200,000, 7 tasks (4 done and verified,
3 left for a human, 0 failed). Disclosure: the host restarted the
process 31 times during the run; downtime is not counted in the
active time, and every restart resumed from the checkpoint without
redoing completed work. Full logs, checkpoint and morning report:
`runs/omega-run-2026-12-19/`.

## Hackathon mapping

- **Tirion**: agent definitions in `AGENTS.md` (see disclosure
  above for the honest execution note).
- **Omega**: supervised the formal ≥6h run; logs + checkpoint +
  morning report in `runs/omega-run-2026-12-19/`.
- **SonarQube Cloud**: main-branch quality gate Passed (link above).
- This entry is fully independent from any other hackathon entry:
  no shared code, repo, agents, or narrative.
