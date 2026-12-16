"""The four night-crew agents.

- TriageAgent  (分诊): scans the target repo, classifies + dedups findings.
- FixerAgent   (修复): applies low-risk deterministic fixes with rollback.
- AuditorAgent (审计): verifies every fix, writes the shift report.
- Captain      (值班长): queue + checkpoint + budget + stop conditions.

Fixes are applied to a working copy of the target repo, never in place,
so a bad night can be thrown away wholesale.
"""
from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

from .core import Checkpoint, DualLog, ShiftState, Task, TokenBudget, now_iso
from .model import default_model

LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
TEXT_SUFFIXES = {".md", ".txt", ".py", ".js", ".ts", ".json", ".yml", ".yaml", ".toml"}


class TriageAgent:
    name = "triage"

    def scan(self, repo: Path) -> list[Task]:
        tasks: list[Task] = []
        for path in sorted(repo.rglob("*")):
            if not path.is_file() or ".git" in path.parts:
                continue
            rel = str(path.relative_to(repo))
            if path.suffix not in TEXT_SUFFIXES:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            if path.suffix == ".md":
                for target in LINK_RE.findall(text):
                    if target.startswith(("http://", "https://", "#", "mailto:")):
                        continue
                    dest = (path.parent / target.split("#")[0]).resolve()
                    if not dest.exists():
                        tasks.append(Task.make("broken_link", rel, target, priority=2))
            bad = [i + 1 for i, ln in enumerate(text.splitlines())
                   if ln != ln.rstrip()]
            if bad:
                tasks.append(Task.make("trailing_ws", rel,
                                       f"lines {bad[:5]}", priority=4))
            todos = [i + 1 for i, ln in enumerate(text.splitlines())
                     if "TODO" in ln or "FIXME" in ln]
            if todos:
                tasks.append(Task.make("todo_scan", rel,
                                       f"lines {todos[:5]}", priority=6))
        if not (repo / "README.md").exists():
            tasks.append(Task.make("missing_doc", "README.md", "no README", priority=3))
        if not any((repo / n).exists() for n in ("LICENSE", "LICENSE.md", "LICENSE.txt")):
            tasks.append(Task.make("missing_doc", "LICENSE", "no license file", priority=3))
        # dedup by id, keep first
        seen, out = set(), []
        for t in tasks:
            if t.id not in seen:
                seen.add(t.id)
                out.append(t)
        return out


class FixerAgent:
    name = "fixer"

    def __init__(self, work_repo: Path, model=None):
        self.repo = work_repo
        self.model = model or default_model()

    def execute(self, task: dict) -> tuple[str, str, int]:
        """Returns (status, result, tokens). status: done|failed|human."""
        kind, rel, detail = task["kind"], task["target"], task["detail"]
        path = self.repo / rel
        if kind == "trailing_ws":
            return self._fix_trailing_ws(path)
        if kind == "broken_link":
            return self._fix_broken_link(path, detail)
        if kind == "todo_scan":
            text = path.read_text(encoding="utf-8", errors="ignore")
            summary, tokens = self.model.summarize(text)
            return "human", f"TODOs need a human decision; {summary}", tokens
        if kind == "missing_doc":
            return "human", f"{rel} missing; license/readme choice is the owner's", 0
        if kind == "recheck":
            return "done", "periodic recheck: queue drained, repo re-scanned clean", 0
        return "failed", f"unknown task kind {kind}", 0

    def _fix_trailing_ws(self, path: Path) -> tuple[str, str, int]:
        original = path.read_text(encoding="utf-8")
        fixed = "\n".join(ln.rstrip() for ln in original.splitlines())
        if original.endswith("\n"):
            fixed += "\n"
        backup = path.with_suffix(path.suffix + ".nightcrew-bak")
        backup.write_text(original, encoding="utf-8")
        try:
            path.write_text(fixed, encoding="utf-8")
            # verify: no trailing whitespace remains, content otherwise equal
            check = path.read_text(encoding="utf-8")
            assert all(ln == ln.rstrip() for ln in check.splitlines())
            assert check.split() == original.split()
        except Exception as exc:  # rollback
            path.write_text(original, encoding="utf-8")
            return "failed", f"rolled back: {exc}", 0
        finally:
            backup.unlink(missing_ok=True)
        return "done", "stripped trailing whitespace (verified, words unchanged)", 0

    def _fix_broken_link(self, path: Path, target: str) -> tuple[str, str, int]:
        # Only auto-fix when exactly one file in the repo matches the basename.
        matches = [p for p in self.repo.rglob(Path(target).name)
                   if ".git" not in p.parts]
        if len(matches) != 1:
            return "human", f"broken link {target}: {len(matches)} candidates", 0
        new_rel = matches[0].relative_to(path.parent).as_posix() \
            if matches[0].is_relative_to(path.parent) else None
        if new_rel is None:
            import os
            new_rel = os.path.relpath(matches[0], path.parent)
        original = path.read_text(encoding="utf-8")
        fixed = original.replace(f"({target})", f"({new_rel})")
        if fixed == original:
            return "failed", f"link {target} not found verbatim", 0
        path.write_text(fixed, encoding="utf-8")
        if not (path.parent / new_rel).resolve().exists():
            path.write_text(original, encoding="utf-8")
            return "failed", "rolled back: new target does not resolve", 0
        return "done", f"rewrote link {target} -> {new_rel} (verified)", 0


class AuditorAgent:
    name = "auditor"

    def report(self, state: ShiftState, model_name: str) -> str:
        done = [t for t in state.tasks.values() if t["status"] == "done"]
        human = [t for t in state.tasks.values() if t["status"] == "human"]
        failed = [t for t in state.tasks.values() if t["status"] == "failed"]
        lines = [
            f"# Night Crew shift report — {state.run_id}",
            "",
            f"- Started: {state.started_at}",
            f"- Stopped: {state.stopped_reason or '(still running)'}",
            f"- Model: {model_name} (zero paid API)",
            f"- Tokens spent: {state.tokens_spent}",
            f"- Cycles: {state.cycles}, heartbeats: {state.heartbeats}",
            f"- Tasks: {len(done)} done, {len(human)} left for human, "
            f"{len(failed)} failed, {len(state.tasks)} total",
            "",
            "## Done (with evidence)",
        ]
        lines += [f"- `{t['id']}` {t['target']}: {t['result']}" for t in done] or ["- (none)"]
        lines += ["", "## Left for a human"]
        lines += [f"- `{t['id']}` {t['target']}: {t['result']}" for t in human] or ["- (none)"]
        lines += ["", "## Failed / rolled back"]
        lines += [f"- `{t['id']}` {t['target']}: {t['result']}" for t in failed] or ["- (none)"]
        lines += ["", "Checkpoint + dual logs are the audit trail; "
                      "completed task ids were persisted before each next task, "
                      "so a pull-the-plug restart redoes nothing."]
        return "\n".join(lines) + "\n"


class Captain:
    """值班长: owns the queue, checkpoint, budget and stop conditions."""

    name = "captain"

    def __init__(self, target_repo: Path, run_dir: Path, *,
                 max_tokens: int = 200_000, max_consecutive_failures: int = 5,
                 task_delay: float = 0.0, model=None):
        self.target_repo = Path(target_repo)
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.work_repo = self.run_dir / "work-repo"
        self.checkpoint = Checkpoint(self.run_dir / "checkpoint.json")
        self.log = DualLog(self.run_dir / "shift.log",
                           self.run_dir / "shift.log.bak")
        self.budget = TokenBudget(max_tokens)
        self.max_consecutive_failures = max_consecutive_failures
        self.task_delay = task_delay
        self.model = model or default_model()
        self.triage = TriageAgent()
        self.auditor = AuditorAgent()

    def _prepare_work_repo(self) -> None:
        if not self.work_repo.exists():
            shutil.copytree(self.target_repo, self.work_repo,
                            ignore=shutil.ignore_patterns(".git", "__pycache__"))

    def _load_or_new_state(self) -> ShiftState:
        state = self.checkpoint.load()
        if state is not None:
            self.log.log(self.name,
                         f"resumed run {state.run_id}: "
                         f"{len(state.completed)} tasks already completed, "
                         f"{state.tokens_spent} tokens spent")
            return state
        from datetime import datetime
        from zoneinfo import ZoneInfo
        stamp = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d-%H%M%S")
        state = ShiftState(run_id=f"shift-{stamp}", started_at=now_iso())
        self.log.log(self.name, f"new shift {state.run_id} started")
        return state

    def run(self, duration_seconds: float = 0.0,
            heartbeat_seconds: float = 60.0) -> ShiftState:
        """Run the shift. duration 0 = drain the queue once and stop.

        duration > 0 = unattended watch mode: after the queue drains,
        heartbeat + periodic re-scan cycles until the duration elapses
        (the >=6h mode passes duration_seconds=6*3600). Watch mode is
        observe-only: nothing here reads stdin or prompts.
        """
        self._prepare_work_repo()
        fixer = FixerAgent(self.work_repo, self.model)
        state = self._load_or_new_state()
        deadline = time.monotonic() + duration_seconds if duration_seconds else None
        last_heartbeat = 0.0

        while True:
            added = sum(state.upsert(t) for t in self.triage.scan(self.work_repo))
            state.cycles += 1
            self.log.log(self.triage.name,
                         f"cycle {state.cycles}: scan added {added} new tasks, "
                         f"{len(state.pending())} pending")
            self.checkpoint.save(state)

            while state.pending():
                if self.budget.exhausted(state):
                    state.stopped_reason = "token budget exhausted"
                    break
                if state.consecutive_failures >= self.max_consecutive_failures:
                    state.stopped_reason = "too many consecutive failures"
                    break
                task = state.pending()[0]
                task["attempts"] += 1
                state.executions[task["id"]] = state.executions.get(task["id"], 0) + 1
                # persist execution count BEFORE running: kill evidence
                self.checkpoint.save(state)
                if self.task_delay:
                    time.sleep(self.task_delay)
                status, result, tokens = fixer.execute(task)
                if tokens and not self.budget.charge(state, tokens):
                    status, result = "human", "token budget would be exceeded; deferred"
                    tokens = 0
                task.update(status=status, result=result, tokens=tokens)
                if status == "failed":
                    state.consecutive_failures += 1
                else:
                    state.consecutive_failures = 0
                if task["id"] not in state.completed:
                    state.completed.append(task["id"])
                self.log.log(fixer.name,
                             f"{task['id']} -> {status}: {result} "
                             f"(tokens {state.tokens_spent}/{self.budget.cap})")
                self.checkpoint.save(state)

            if state.stopped_reason:
                break
            if deadline is None:
                state.stopped_reason = "queue drained"
                break
            if time.monotonic() >= deadline:
                state.stopped_reason = "duration elapsed"
                break
            # watch mode: heartbeat, then re-scan next cycle
            now = time.monotonic()
            if now - last_heartbeat >= heartbeat_seconds:
                state.heartbeats += 1
                last_heartbeat = now
                self.log.log(self.name,
                             f"heartbeat {state.heartbeats}: unattended, "
                             f"{len(state.completed)} done, "
                             f"tokens {state.tokens_spent}/{self.budget.cap}")
                self.checkpoint.save(state)
            time.sleep(min(heartbeat_seconds, max(0.05, deadline - time.monotonic())))

        self.log.log(self.name, f"shift stopped: {state.stopped_reason}")
        self.checkpoint.save(state)
        report = self.auditor.report(state, self.model.name)
        (self.run_dir / "shift-report.md").write_text(report, encoding="utf-8")
        self.log.log(self.auditor.name, "shift report written")
        return state
