import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from nightcrew.agents import Captain, FixerAgent, TriageAgent
from nightcrew.cli import seed_demo
from nightcrew.core import Checkpoint, DualLog, ShiftState, Task, TokenBudget


class NightCrewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.target = self.root / "target"
        seed_demo(self.target)

    def tearDown(self):
        self.tmp.cleanup()

    def test_triage_finds_and_dedups(self):
        tasks = TriageAgent().scan(self.target)
        kinds = {t.kind for t in tasks}
        self.assertIn("broken_link", kinds)
        self.assertIn("trailing_ws", kinds)
        self.assertIn("todo_scan", kinds)
        self.assertIn("missing_doc", kinds)  # no LICENSE
        self.assertEqual(len(tasks), len({t.id for t in tasks}))

    def test_fixer_repairs_and_verifies(self):
        work = self.root / "work"
        import shutil
        shutil.copytree(self.target, work)
        fixer = FixerAgent(work)
        status, result, _ = fixer.execute(
            {"kind": "broken_link", "target": "README.md", "detail": "guide.md"})
        self.assertEqual(status, "done")
        self.assertIn("docs/guide.md", (work / "README.md").read_text())
        status, _, _ = fixer.execute(
            {"kind": "trailing_ws", "target": "README.md", "detail": ""})
        self.assertEqual(status, "done")
        self.assertTrue(all(ln == ln.rstrip()
                            for ln in (work / "README.md").read_text().splitlines()))

    def test_fixer_ambiguous_link_goes_to_human(self):
        (self.target / "a").mkdir()
        (self.target / "b").mkdir()
        (self.target / "a" / "x.md").write_text("a")
        (self.target / "b" / "x.md").write_text("b")
        status, result, _ = FixerAgent(self.target).execute(
            {"kind": "broken_link", "target": "README.md", "detail": "x.md"})
        self.assertEqual(status, "human")

    def test_token_budget_hard_cap(self):
        state = ShiftState(run_id="t", started_at="now")
        budget = TokenBudget(100)
        self.assertTrue(budget.charge(state, 60))
        self.assertFalse(budget.charge(state, 60))
        self.assertEqual(state.tokens_spent, 60)

    def test_checkpoint_atomic_roundtrip(self):
        cp = Checkpoint(self.root / "cp.json")
        state = ShiftState(run_id="t", started_at="now")
        state.upsert(Task.make("recheck", "x"))
        cp.save(state)
        loaded = cp.load()
        self.assertEqual(loaded.run_id, "t")
        self.assertEqual(len(loaded.tasks), 1)
        self.assertFalse((self.root / "cp.tmp").exists())

    def test_dual_log_identical_and_sequenced(self):
        log = DualLog(self.root / "a.log", self.root / "b.log")
        log.log("captain", "one")
        log.log("fixer", "two")
        self.assertEqual((self.root / "a.log").read_text(),
                         (self.root / "b.log").read_text())
        # reopening continues the sequence (post-kill evidence)
        log2 = DualLog(self.root / "a.log", self.root / "b.log")
        line = log2.log("captain", "resumed")
        self.assertTrue(line.startswith("000003"))

    def test_full_shift_drains_and_reports(self):
        captain = Captain(self.target, self.root / "run1")
        state = captain.run()
        self.assertEqual(state.stopped_reason, "queue drained")
        self.assertGreaterEqual(len(state.completed), 4)
        report = (self.root / "run1" / "shift-report.md").read_text()
        self.assertIn("Left for a human", report)
        # target repo untouched (fixes went to the working copy)
        self.assertIn("(guide.md)", (self.target / "README.md").read_text())
        self.assertIn("(docs/guide.md)",
                      (self.root / "run1" / "work-repo" / "README.md").read_text())

    def test_resume_redoes_nothing(self):
        run_dir = self.root / "run2"
        first = Captain(self.target, run_dir).run()
        executions_before = dict(first.executions)
        second = Captain(self.target, run_dir).run()
        self.assertEqual(second.executions, executions_before)
        self.assertEqual(len(second.completed), len(first.completed))

    def test_watch_mode_heartbeats(self):
        captain = Captain(self.target, self.root / "run3")
        state = captain.run(duration_seconds=1.2, heartbeat_seconds=0.3)
        self.assertEqual(state.stopped_reason, "duration elapsed")
        self.assertGreaterEqual(state.heartbeats, 2)
        self.assertGreaterEqual(state.cycles, 2)


if __name__ == "__main__":
    unittest.main()
