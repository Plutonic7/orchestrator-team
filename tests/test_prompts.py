import os
import re
import unittest

from tests.helpers import REPO

SKILL_DIR = os.path.join(REPO, "skills", "orchestrate")


def read(*parts):
    with open(os.path.join(REPO, *parts), encoding="utf-8") as f:
        return f.read()


def frontmatter(text):
    """Return (dict of key: value pairs between the first two --- lines, body)."""
    _, fm, body = text.split("---\n", 2)
    pairs = {}
    for line in fm.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            pairs[k.strip()] = v.strip()
    return pairs, body


def headings(text):
    return re.findall(r"^## (.+?)\s*$", text, flags=re.M)


def assert_in_order(case, wanted, found):
    positions = [found.index(h) for h in wanted]  # ValueError if missing
    case.assertEqual(positions, sorted(positions), f"{wanted} out of order in {found}")


class AgentTests(unittest.TestCase):
    def test_worker_frontmatter(self):
        fm, _ = frontmatter(read("agents", "orch-worker.md"))
        self.assertEqual(fm["name"], "orch-worker")
        self.assertEqual(fm["model"], "sonnet")
        self.assertTrue(fm["description"])

    def test_tester_frontmatter_read_only(self):
        fm, _ = frontmatter(read("agents", "orch-tester.md"))
        self.assertEqual(fm["name"], "orch-tester")
        self.assertEqual(fm["model"], "haiku")
        self.assertEqual(fm["tools"], "Bash, Read, Grep")

    def test_worker_rules_present(self):
        _, body = frontmatter(read("agents", "orch-worker.md"))
        for phrase in ("NEEDS-APPROVAL", "15 lines", "Learn: full", "Do not commit",
                       "absolute report path", "timeout: 600000"):
            self.assertIn(phrase, body)

    def test_tester_rules_present(self):
        _, body = frontmatter(read("agents", "orch-tester.md"))
        for phrase in ("orch.py check", "Do not fix", "nothing else", "timeout: 600000"):
            self.assertIn(phrase, body)


class SkillTests(unittest.TestCase):
    def test_skill_playbook(self):
        fm, body = frontmatter(read("skills", "orchestrate", "SKILL.md"))
        self.assertEqual(fm["name"], "orchestrate")
        self.assertTrue(fm["description"])
        for cmd in ("init", "add", "ready", "status", "fail", "tokens", "next-tests", "show", "gotchas"):
            self.assertRegex(body, rf"orch\.py\"? {re.escape(cmd)}\b|\b{re.escape(cmd)} <run_dir>|`{re.escape(cmd)}`",
                             f"command {cmd} not mentioned")
        for phrase in ("orch-worker", "orch-tester", "run_in_background", "SendMessage", "max_testers",
                       "learn", "STUCK"):
            self.assertIn(phrase, body)
        self.assertRegex(body, r"git (-C <project dir> )?commit")
        self.assertIn("Never read command output, logs, or full diffs.", body)

    def test_skill_review_fixes(self):
        _, body = frontmatter(read("skills", "orchestrate", "SKILL.md"))
        resume = body.split("## 1. Setup", 1)[1].split("## 2.", 1)[0]
        for state in ("needs-approval", "failed", "working", "testing"):
            self.assertIn(state, resume, f"resume step ignores {state}")
        self.assertIn("ToolSearch", body)                         # SendMessage may be deferred
        self.assertIn("-- <paths>", body)                          # commit only the task's files
        self.assertIn("git -C <project dir>", body)                # git runs in the project, not the cwd
        self.assertIn("not starting with `PASS` or `FAIL`", body)  # tester error handling
        self.assertIn("absolute", body.split("## 2. Dispatch", 1)[1].split("## 3.", 1)[0])


class TemplateTests(unittest.TestCase):
    def test_brief_template_headings(self):
        text = read("skills", "orchestrate", "templates", "brief.md")
        assert_in_order(self, ["Goal", "Files", "Gotchas", "Guardrails", "Check", "Report"], headings(text))
        self.assertRegex(text, r"Learn: (off|full)")
        self.assertIn("<absolute report path>", text)

    def test_report_template_headings(self):
        text = read("skills", "orchestrate", "templates", "report.md")
        assert_in_order(self, ["Status", "Files changed", "Commands", "Decisions", "New gotchas", "Blocked"],
                        headings(text))
