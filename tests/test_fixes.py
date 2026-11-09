"""Tests for the final-review fixes."""
import os
import sys
import threading
import time
import unittest

from tests.helpers import REPO, RunDirCase, run

sys.path.insert(0, os.path.join(REPO, "skills", "orchestrate"))
import orch  # noqa: E402


class CheckRobustnessTests(RunDirCase):
    def check(self, cmd):
        self.add("T1", check=cmd)
        return run("check", self.rd, "T1")

    def test_check_with_background_process_returns_pass_promptly(self):
        # Review #1: an orphaned background process must not hold the verdict hostage.
        self.config(check_timeout_s=20)
        start = time.monotonic()
        r = self.check("(sleep 25 &); echo started; exit 0")
        self.assertLess(time.monotonic() - start, 10)
        self.assertEqual(r.stdout.splitlines()[0], "PASS")

    def test_timeout_capped_below_bash_tool_limit(self):
        # Review #2: the tester's Bash tool stops at 600 s, so orch.py must give up first.
        self.assertEqual(orch.effective_timeout({"check_timeout_s": 900}), orch.MAX_CHECK_TIMEOUT_S)
        self.assertEqual(orch.effective_timeout({"check_timeout_s": 30}), 30)
        self.assertLessEqual(orch.MAX_CHECK_TIMEOUT_S, 570)

    def test_long_lines_truncated(self):
        # Review #7: one huge line must not blow the token cap.
        r = self.check("printf 'error %.0s' $(seq 1 20000); echo; exit 1")
        for line in r.stdout.splitlines():
            self.assertLessEqual(len(line), orch.MAX_LINE_CHARS + 3)


class PassGateTests(RunDirCase):
    # Review #3: only a recorded PASS from `check` can mark a task passed.
    def test_passed_requires_recorded_pass(self):
        self.add("T1", check="exit 1")
        self.assertEqual(run("status", self.rd, "T1", "passed").returncode, 1)
        run("check", self.rd, "T1")
        r = run("status", self.rd, "T1", "passed")
        self.assertEqual(r.returncode, 1)
        self.assertIn("last check", r.stderr)

    def test_passed_allowed_after_pass(self):
        self.add("T1", check="true")
        run("check", self.rd, "T1")
        self.ok("status", self.rd, "T1", "passed")

    def test_stale_pass_cleared_when_task_reworked(self):
        self.add("T1", check="true")
        run("check", self.rd, "T1")
        self.ok("status", self.rd, "T1", "working")
        self.assertEqual(run("status", self.rd, "T1", "passed").returncode, 1)


class ResourceNormalisationTests(RunDirCase):
    # Review #6: look-alike spellings of one path must still lock; globs are rejected.
    def test_equivalent_spellings_conflict(self):
        self.assertTrue(orch.conflicts("file:./gitops", "file:gitops/x"))
        self.assertTrue(orch.conflicts("file:GitOps", "file:gitops/x"))
        self.assertTrue(orch.conflicts("file:gitops/./a/../a", "file:gitops/a/b"))

    def test_absolute_path_made_repo_relative(self):
        abs_path = os.path.join(self.project, "gitops", "a.yaml")
        self.add("T1", "--resources", f"file:{abs_path}")
        self.assertEqual(self.board()["tasks"][0]["resources"], ["file:gitops/a.yaml"])

    def test_glob_rejected(self):
        r = run("add", self.rd, "--id", "T1", "--title", "x", "--check", "true",
                "--resources", "file:gitops/*.yaml")
        self.assertEqual(r.returncode, 1)
        self.assertIn("glob", r.stderr)


@unittest.skipUnless(os.name == "nt", "Windows file-sharing behaviour")
class SaveRetryTests(RunDirCase):
    # Review #15: a reader holding board.json open must not crash a save.
    def test_save_survives_reader_holding_board(self):
        self.add("T1")
        handle = open(os.path.join(self.rd, "board.json"), encoding="utf-8")
        threading.Timer(0.3, handle.close).start()
        r = run("status", self.rd, "T1", "working")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
