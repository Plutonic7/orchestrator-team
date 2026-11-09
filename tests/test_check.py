import os
import time

from tests.helpers import RunDirCase, run


class CheckTests(RunDirCase):
    def check(self, cmd):
        self.add("T1", check=cmd)
        return run("check", self.rd, "T1")

    def test_check_pass(self):
        r = self.check("echo ok")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout, "PASS\n")

    def test_check_runs_in_project_root(self):
        open(os.path.join(self.project, "marker.txt"), "w").close()
        r = self.check("test -f marker.txt")
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_check_fail_shows_failing_lines(self):
        r = self.check("echo fine; echo 'step 2 FAILED: no ip'; exit 3")
        self.assertEqual(r.returncode, 1)
        out = r.stdout.splitlines()
        self.assertEqual(out[0], "FAIL (exit 3)")
        self.assertIn("step 2 FAILED: no ip", out)
        self.assertNotIn("fine", out)

    def test_check_noisy_output_trimmed(self):
        r = self.check("for i in $(seq 0 4999); do echo \"line $i\"; done; exit 1")
        out = r.stdout.splitlines()
        self.assertEqual(len(out), 21)
        self.assertEqual(out[0], "FAIL (exit 1)")
        self.assertEqual(out[-1], "line 4999")

    def test_check_many_failures_capped(self):
        r = self.check("for i in $(seq 1 100); do echo \"error $i\"; done; exit 1")
        self.assertEqual(len(r.stdout.splitlines()), 21)

    def test_check_timeout(self):
        self.config(check_timeout_s=2)
        start = time.monotonic()
        r = self.check("sleep 30")
        self.assertLess(time.monotonic() - start, 10)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.splitlines()[0], "FAIL (timed out after 2s)")


class GotchaTests(RunDirCase):
    def test_gotchas_by_tag(self):
        with open(os.path.join(self.rd, "gotchas.md"), "w", encoding="utf-8") as f:
            f.write("# Gotchas\n\n- [multipass,exec] exit 4 loops\n- [git] use MSYS_NO_PATHCONV\n")
        out = self.ok("gotchas", self.rd, "EXEC")
        self.assertEqual(out.splitlines(), ["- [multipass,exec] exit 4 loops"])
