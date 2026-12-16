"""Core primitives: tasks, atomic checkpoint, token budget, dual logging."""
from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path


def now_iso() -> str:
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%dT%H:%M:%S%z")


@dataclass
class Task:
    id: str
    kind: str            # broken_link | trailing_ws | todo_scan | missing_doc | recheck
    target: str          # relative path inside the target repo
    detail: str = ""
    priority: int = 5    # lower = sooner
    status: str = "pending"   # pending | done | failed | skipped | human
    attempts: int = 0
    result: str = ""
    tokens: int = 0

    @staticmethod
    def make(kind: str, target: str, detail: str = "", priority: int = 5) -> "Task":
        key = hashlib.sha1(f"{kind}|{target}|{detail}".encode()).hexdigest()[:12]
        return Task(id=f"{kind}-{key}", kind=kind, target=target,
                    detail=detail, priority=priority)


@dataclass
class ShiftState:
    run_id: str
    started_at: str
    tasks: dict = field(default_factory=dict)       # id -> task dict
    completed: list = field(default_factory=list)   # ids, in completion order
    executions: dict = field(default_factory=dict)  # id -> times executed
    tokens_spent: int = 0
    cycles: int = 0
    heartbeats: int = 0
    consecutive_failures: int = 0
    stopped_reason: str = ""

    def upsert(self, task: Task) -> bool:
        """Add task if new. Returns True if added (dedup by id)."""
        if task.id in self.tasks:
            return False
        self.tasks[task.id] = asdict(task)
        return True

    def pending(self) -> list:
        items = [t for t in self.tasks.values() if t["status"] == "pending"]
        return sorted(items, key=lambda t: (t["priority"], t["id"]))


class Checkpoint:
    """Atomic JSON checkpoint: write tmp + fsync + os.replace.

    A kill -9 at any instant leaves either the old or the new checkpoint,
    never a torn file. Completed task ids are persisted before the next
    task starts, so a restart never redoes finished work.
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def save(self, state: ShiftState) -> None:
        tmp = self.path.with_suffix(".tmp")
        data = json.dumps(asdict(state), ensure_ascii=False, indent=1)
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.path)

    def load(self) -> ShiftState | None:
        if not self.path.exists():
            return None
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        return ShiftState(**raw)


class TokenBudget:
    """Hard cap. Once spent >= cap, model calls are refused and the crew
    degrades to deterministic-only work, then stops the shift."""

    def __init__(self, cap: int):
        self.cap = cap

    def charge(self, state: ShiftState, tokens: int) -> bool:
        if state.tokens_spent + tokens > self.cap:
            return False
        state.tokens_spent += tokens
        return True

    def exhausted(self, state: ShiftState) -> bool:
        return state.tokens_spent >= self.cap


class DualLog:
    """Append-only shift log written to two files (primary + backup).

    Every line carries a monotonic sequence number so gaps after a
    pull-the-plug are visible and the two copies can be diffed.
    """

    def __init__(self, primary: Path, backup: Path):
        self.primary = Path(primary)
        self.backup = Path(backup)
        for p in (self.primary, self.backup):
            p.parent.mkdir(parents=True, exist_ok=True)
        self.seq = self._last_seq()

    def _last_seq(self) -> int:
        if not self.primary.exists():
            return 0
        last = 0
        for line in self.primary.read_text(encoding="utf-8").splitlines():
            head = line.split(" ", 1)[0]
            if head.isdigit():
                last = int(head)
        return last

    def log(self, agent: str, message: str) -> str:
        self.seq += 1
        line = f"{self.seq:06d} {now_iso()} [{agent}] {message}"
        for p in (self.primary, self.backup):
            with open(p, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
                fh.flush()
                os.fsync(fh.fileno())
        return line
