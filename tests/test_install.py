import os
import subprocess
import tempfile
import unittest

from tests.helpers import REPO

GIT_BASH = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Git", "bin", "bash.exe")
BASH = GIT_BASH if os.path.isfile(GIT_BASH) else "bash"


class InstallTests(unittest.TestCase):
    def install(self, home):
        env = dict(os.environ, CLAUDE_HOME=home)
        return subprocess.run([BASH, "install.sh"], cwd=REPO, env=env, capture_output=True, text=True)

    def test_install_into_temp_home(self):
        with tempfile.TemporaryDirectory() as home:
            os.makedirs(os.path.join(home, "agents"))
            other = os.path.join(home, "agents", "k8s-tutor.md")
            with open(other, "w") as f:
                f.write("keep")
            r = self.install(home)
            self.assertEqual(r.returncode, 0, r.stderr)
            for rel in ("skills/orchestrate/SKILL.md", "skills/orchestrate/orch.py",
                        "skills/orchestrate/templates/brief.md", "agents/orch-worker.md", "agents/orch-tester.md"):
                self.assertTrue(os.path.isfile(os.path.join(home, *rel.split("/"))), rel)
            with open(other) as f:
                self.assertEqual(f.read(), "keep")
            r = self.install(home)
            self.assertEqual(r.returncode, 0, r.stderr)
