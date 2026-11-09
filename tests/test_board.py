import json
import os

from tests.helpers import RunDirCase, run


class InitTests(RunDirCase):
    def test_init_creates_layout(self):
        self.assertEqual(self.board(), {"tasks": []})
        with open(os.path.join(self.rd, "config.json"), encoding="utf-8") as f:
            cfg = json.load(f)
        self.assertEqual(cfg["workers"], 3)
        self.assertEqual(cfg["max_testers"], 1)
        self.assertEqual(cfg["max_attempts"], 2)
        self.assertEqual(cfg["check_timeout_s"], 570)
        self.assertEqual(cfg["learn"], "off")
        self.assertEqual(cfg["shell"], "auto")
        self.assertTrue(os.path.isdir(os.path.join(self.rd, "briefs")))
        self.assertTrue(os.path.isdir(os.path.join(self.rd, "reports")))
        self.assertTrue(os.path.isfile(os.path.join(self.rd, "gotchas.md")))
        with open(os.path.join(self.rd, ".gitignore"), encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), "*")
        self.assertEqual(os.listdir(self.project), [".orchestra"])

    def test_init_twice_errors(self):
        r = run("init", self.rd)
        self.assertEqual(r.returncode, 1)
        self.assertTrue(r.stderr.startswith("orch: "), r.stderr)


class TaskTests(RunDirCase):
    def test_add_and_show(self):
        self.add("T1")
        self.add("T2", "--depends", "T1", "--resources", "live:x,file:a")
        out = self.ok("show", self.rd)
        self.assertIn("T2  todo  attempts=0  tokens=0", out)
        self.assertTrue(out.rstrip().endswith("total tokens: 0"), out)
        t2 = self.board()["tasks"][1]
        self.assertEqual(t2["depends"], ["T1"])
        self.assertEqual(t2["resources"], ["live:x", "file:a"])

    def test_add_rejects_unknown_dep_and_duplicate(self):
        r = run("add", self.rd, "--id", "T1", "--title", "x", "--check", "true", "--depends", "T9")
        self.assertEqual(r.returncode, 1)
        self.add("T1")
        r = run("add", self.rd, "--id", "T1", "--title", "x", "--check", "true")
        self.assertEqual(r.returncode, 1)
        self.assertTrue(r.stderr.startswith("orch: "))

    def test_status_validates(self):
        self.add("T1")
        self.assertEqual(run("status", self.rd, "T1", "bogus").returncode, 1)
        self.assertEqual(run("status", self.rd, "T9", "working").returncode, 1)
        self.ok("status", self.rd, "T1", "working")
        self.assertIn("T1  working", self.ok("show", self.rd))

    def test_fail_retry_then_escalate(self):
        self.add("T1")
        self.assertEqual(self.ok("fail", self.rd, "T1").strip(), "retry")
        self.assertEqual(self.ok("fail", self.rd, "T1").strip(), "escalate")
        t1 = self.board()["tasks"][0]
        self.assertEqual(t1["attempts"], 2)
        self.assertEqual(t1["status"], "failed")

    def test_tokens_accumulate(self):
        self.add("T1")
        self.ok("tokens", self.rd, "T1", "100")
        self.ok("tokens", self.rd, "T1", "50")
        out = self.ok("show", self.rd)
        self.assertIn("tokens=150", out)
        self.assertIn("total tokens: 150", out)

    def test_corrupt_board_clean_error(self):
        with open(os.path.join(self.rd, "board.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        r = run("show", self.rd)
        self.assertEqual(r.returncode, 1)
        self.assertTrue(r.stderr.startswith("orch: "), r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1)
