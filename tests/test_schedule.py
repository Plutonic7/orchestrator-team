import os
import sys

from tests.helpers import REPO, RunDirCase, run

sys.path.insert(0, os.path.join(REPO, "skills", "orchestrate"))
import orch  # noqa: E402


def lines(out):
    return out.split()


class ReadyTests(RunDirCase):
    def test_ready_respects_worker_cap(self):
        for i in range(1, 6):
            self.add(f"T{i}")
        self.assertEqual(lines(self.ok("ready", self.rd)), ["T1", "T2", "T3"])
        self.ok("status", self.rd, "T1", "working")
        self.assertEqual(lines(self.ok("ready", self.rd)), ["T2", "T3"])

    def test_ready_waits_for_deps(self):
        self.add("T1")
        self.add("T2", "--depends", "T1")
        self.assertEqual(lines(self.ok("ready", self.rd)), ["T1"])
        self.ok("check", self.rd, "T1")
        self.ok("status", self.rd, "T1", "passed")
        self.assertEqual(lines(self.ok("ready", self.rd)), ["T2"])

    def test_live_resource_serializes(self):
        self.add("T1", "--resources", "live:cluster")
        self.add("T2", "--resources", "live:cluster")
        self.assertEqual(lines(self.ok("ready", self.rd)), ["T1"])
        self.ok("status", self.rd, "T1", "testing")
        r = run("ready", self.rd)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "")

    def test_ready_stuck_when_dep_blocked(self):
        self.add("T1")
        self.add("T2", "--depends", "T1")
        self.ok("status", self.rd, "T1", "blocked")
        r = run("ready", self.rd)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stderr.strip(), "STUCK: T2")


class ConflictTests(RunDirCase):
    init = False

    def test_file_prefix_by_segment(self):
        self.assertFalse(orch.conflicts("file:gitops/metal", "file:gitops/metallb/x.yaml"))
        self.assertTrue(orch.conflicts("file:gitops", "file:gitops/metallb/x.yaml"))
        self.assertTrue(orch.conflicts("file:gitops\metallb\\", "file:gitops/metallb/a"))
        self.assertTrue(orch.conflicts("live:a", "live:a"))
        self.assertFalse(orch.conflicts("live:a", "live:b"))
        self.assertFalse(orch.conflicts("live:gitops", "file:gitops"))


class TesterScalingTests(RunDirCase):
    def test_next_tests_scales_with_config(self):
        for t in ("T1", "T2", "T3"):
            self.add(t)
            self.ok("status", self.rd, t, "to-test")
        self.assertEqual(lines(self.ok("next-tests", self.rd)), ["T1"])
        self.config(max_testers=3)
        self.assertEqual(lines(self.ok("next-tests", self.rd)), ["T1", "T2", "T3"])
        self.config(max_testers=1)
        self.ok("status", self.rd, "T1", "testing")
        self.assertEqual(self.ok("next-tests", self.rd).strip(), "")
