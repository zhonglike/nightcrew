"""CLI: seed a demo repo, run a shift, resume after pull-the-plug.

Examples:
  python -m nightcrew.cli seed runs/demo-target
  python -m nightcrew.cli run --target runs/demo-target --run-dir runs/shift1
  # >=6h unattended (observe-only, token hard cap, dual logs):
  python -m nightcrew.cli run --target <repo> --run-dir runs/night1 \
      --duration-hours 6 --max-tokens 200000 --heartbeat-seconds 300
  # after a kill, just run the same command again: it resumes.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .agents import Captain


def seed_demo(target: Path) -> None:
    """A small repo with real, fixable night-shift chores."""
    (target / "docs").mkdir(parents=True, exist_ok=True)
    (target / "README.md").write_text(
        "# Demo repo\n\nSee the [guide](guide.md) and [notes](docs/notes.md).\n"
        "Trailing spaces follow.   \n", encoding="utf-8")
    (target / "docs" / "guide.md").write_text(
        "# Guide\n\nTODO: rewrite this section.\nClean line.\n", encoding="utf-8")
    (target / "docs" / "notes.md").write_text(
        "# Notes\n\nNothing broken here.  \n", encoding="utf-8")
    (target / "app.py").write_text(
        "# TODO: add error handling\nprint('hi')   \n", encoding="utf-8")
    # deliberately: broken link guide.md (real file docs/guide.md),
    # trailing whitespace, TODOs, no LICENSE


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="nightcrew")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_seed = sub.add_parser("seed")
    p_seed.add_argument("target")
    p_run = sub.add_parser("run")
    p_run.add_argument("--target", required=True)
    p_run.add_argument("--run-dir", required=True)
    p_run.add_argument("--duration-hours", type=float, default=0.0,
                       help="0 = drain queue once; 6 = >=6h unattended watch")
    p_run.add_argument("--max-tokens", type=int, default=200_000)
    p_run.add_argument("--heartbeat-seconds", type=float, default=60.0)
    p_run.add_argument("--task-delay", type=float, default=0.0,
                       help="artificial per-task delay (demo/kill-test)")
    args = ap.parse_args(argv)

    if args.cmd == "seed":
        seed_demo(Path(args.target))
        print(f"seeded demo repo at {args.target}")
        return 0

    captain = Captain(Path(args.target), Path(args.run_dir),
                      max_tokens=args.max_tokens, task_delay=args.task_delay)
    state = captain.run(duration_seconds=args.duration_hours * 3600,
                        heartbeat_seconds=args.heartbeat_seconds)
    print(f"stopped: {state.stopped_reason}; completed={len(state.completed)} "
          f"tokens={state.tokens_spent} cycles={state.cycles} "
          f"heartbeats={state.heartbeats}")
    print(f"report: {Path(args.run_dir) / 'shift-report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
