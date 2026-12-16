"""Pull-the-plug smoke: start a shift, kill -9 mid-run, restart, prove
completed tasks are not re-executed and the shift still finishes."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = {**os.environ, "PYTHONPATH": str(ROOT / "src")}


def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "nightcrew.cli", *args],
                          env=ENV, capture_output=True, text=True)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="nightcrew-kill-"))
    target, run_dir = tmp / "target", tmp / "run"
    assert run_cli("seed", str(target)).returncode == 0
    # extra chores so the shift lasts long enough to kill mid-run
    for i in range(8):
        (target / f"file{i}.md").write_text(f"# f{i}\nline with trailing ws   \n")

    proc = subprocess.Popen(
        [sys.executable, "-m", "nightcrew.cli", "run",
         "--target", str(target), "--run-dir", str(run_dir),
         "--task-delay", "0.4"],
        env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    checkpoint = run_dir / "checkpoint.json"
    completed_at_kill = []
    deadline = time.time() + 30
    while time.time() < deadline:
        if checkpoint.exists():
            try:
                state = json.loads(checkpoint.read_text())
                completed_at_kill = list(state["completed"])
            except json.JSONDecodeError:
                pass
            if len(completed_at_kill) >= 3:
                break
        time.sleep(0.05)
    assert len(completed_at_kill) >= 3, "shift never got going"
    proc.send_signal(signal.SIGKILL)
    proc.wait()
    print(f"killed -9 with {len(completed_at_kill)} tasks completed: "
          f"{completed_at_kill}")

    # restart: same command, must resume and finish
    out = run_cli("run", "--target", str(target), "--run-dir", str(run_dir))
    print(out.stdout.strip())
    assert out.returncode == 0, out.stderr
    state = json.loads(checkpoint.read_text())
    assert state["stopped_reason"] == "queue drained", state["stopped_reason"]
    for tid in completed_at_kill:
        assert state["executions"][tid] == 1, \
            f"completed task {tid} re-executed {state['executions'][tid]} times"
    # Semantics: exactly-once for completed tasks; the single task that
    # was in flight at the kill may run twice (fixers are idempotent).
    twice = [t for t, v in state["executions"].items() if v == 2]
    assert len(twice) <= 1, state["executions"]
    assert all(v <= 2 for v in state["executions"].values())
    print(f"in-flight task re-run once after kill: {twice or 'none'}")
    log = (run_dir / "shift.log").read_text()
    assert log == (run_dir / "shift.log.bak").read_text(), "dual logs diverged"
    assert "resumed run" in log
    print(f"PASS: {len(state['completed'])} tasks completed, "
          f"no completed task re-executed after kill -9, dual logs identical, "
          f"report at {run_dir / 'shift-report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
