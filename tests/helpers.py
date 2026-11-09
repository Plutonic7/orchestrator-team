import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORCH = os.path.join(REPO, "skills", "orchestrate", "orch.py")


def run(*args, cwd=None):
    """Run orch.py with the given arguments and capture text output."""
    return subprocess.run(
        [sys.executable, ORCH, *args],
        cwd=cwd, capture_output=True, text=True, encoding="utf-8",
    )


class RunDirCase(unittest.TestCase):
    """Gives each test a fresh project dir with an initialised .orchestra run dir."""

    init = True

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.project = self._tmp.name
        self.rd = os.path.join(self.project, ".orchestra")
        if self.init:
            r = run("init", self.rd)
            self.assertEqual(r.returncode, 0, r.stderr)

    def tearDown(self):
        self._tmp.cleanup()

    def ok(self, *args):
        r = run(*args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def add(self, tid, *extra, check="true"):
        return self.ok("add", self.rd, "--id", tid, "--title", f"task {tid}", "--check", check, *extra)

    def config(self, **changes):
        path = os.path.join(self.rd, "config.json")
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
        cfg.update(changes)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f)

    def board(self):
        with open(os.path.join(self.rd, "board.json"), encoding="utf-8") as f:
            return json.load(f)
