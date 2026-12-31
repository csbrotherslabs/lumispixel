"""Contract and actual two-parent checkout tests for the advisory planner."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import ci1_select as ci


class Rules(unittest.TestCase):
    def test_release_always_full(self):
        for paths in (["docs/release.md"], ["static/js/gallery_sharing.js"], []):
            self.assertEqual(ci.plan("main", paths)["suites"], [ci.FULL])

    def test_core(self):
        plan = ci.plan("dev", ["README.md"])
        self.assertEqual(set(plan["suites"]), ci.CORE)
        self.assertEqual(plan["mode"], "shadow")
        self.assertEqual(plan["target_minutes"], "5-10")
        self.assertEqual(ci.plan("main", [])["target_minutes"], "15-20")

    def test_unknown_base(self):
        self.assertEqual(ci.plan("other", ["README.md"])["profile"], "full")

    def test_mixed(self):
        files = ["static/js/gallery_sharing.js", "templates/emails/example.html",
                 "templates/index.html", "apps/visual_search/query_inference.py"]
        result = ci.plan("dev", files)
        self.assertEqual(result, ci.plan("dev", files[::-1]))
        self.assertEqual(result["suites"], sorted(set(ci.SUITES)))
        self.assertEqual(result["labels"], sorted(set(result["labels"])))

    def test_recent_ss1_changes(self):
        for files in (["apps/social_previews/service.py", "apps/social_previews/tests.py"],
                      ["apps/galleries/tests/test_client_mobile_designs.py"]):
            plan = ci.plan("dev", files)
            self.assertEqual(plan["profile"], "focused")
            self.assertTrue({"browser", "sharing", "gallery", "media", "semantic"} <= set(plan["suites"]))
            self.assertIn("apps.galleries.test_ss1_exports", plan["labels"])

    def test_risks(self):
        for path in (".github/workflows/django-tests.yml", "requirements.txt",
                     "apps/social_previews/migrations/0001.py", "apps/social_previews/models.py",
                     "apps/galleries/sharing_policy.py", "templates/galleries/login.html",
                     "static/css/gallery_access_sections.css", "config/settings.py",
                     "scripts/ci1_select.py", "docs/../bad.md", "foo\nbar", "unknown",
                     "apps/social_previews/permissions.py", "templates/base.html"):
            with self.subTest(path=path):
                plan = ci.plan("dev", ["README.md", path])
                self.assertEqual(plan["profile"], "full")
                self.assertFalse(plan["labels"])

    def test_diff_limits(self):
        for files in ([], [f"docs/{i}.md" for i in range(101)]):
            self.assertEqual(ci.plan("dev", files)["profile"], "full")

    def test_bad_ref(self):
        self.assertIn("invalid-sha", ci.candidate("dev", "HEAD", "", "")["reasons"])

    def test_missing_history(self):
        with patch.object(ci, "git", side_effect=OSError):
            self.assertIn("diff-unavailable", ci.candidate("dev", *["a"*40]*3)["reasons"])

    def test_incomplete_diff(self):
        refs = ["a"*40, "b"*40, "c"*40]
        parents = " ".join([refs[2], *refs[:2]]).encode()
        with patch.object(ci, "git", side_effect=[parents, b"M\0README.md"]):
            self.assertIn("invalid-diff", ci.candidate("dev", *refs)["reasons"])


class Merge(unittest.TestCase):
    def test_depth_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                return subprocess.check_output(["git", *args], cwd=root, stderr=subprocess.PIPE)
            git("init", "-b", "dev")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "CI1 test")
            git("config", "commit.gpgsign", "false")
            (root/"README.md").write_text("start")
            git("add", ".")
            git("commit", "-m", "base")
            for rename in (False, True):
                base = git("rev-parse", "HEAD").decode().strip()
                git("switch", "-c", f"change{rename}")
                if rename:
                    git("mv", "README.md", "docs.md")
                else:
                    (root/"README.md").write_text("updated")
                git("commit", "-am", "update")
                head = git("rev-parse", "HEAD").decode().strip()
                git("switch", "dev")
                git("merge", "--no-ff", head, "-m", "candidate")
                merge = git("rev-parse", "HEAD").decode().strip()
                checkout = root/f"checkout{rename}"
                git("clone", "--depth=2", root.as_uri(), str(checkout))
                with patch.object(ci, "git", side_effect=lambda *args: git("-C", str(checkout), *args)):
                    result = ci.candidate("dev", base, head, merge)
                    self.assertEqual(result["profile"], "full" if rename else "focused")
                    self.assertEqual(result["changed_count"], 2 if rename else 1)
                    self.assertIn("candidate-mismatch", ci.candidate("dev", head, base, merge)["reasons"])


class Workflow(unittest.TestCase):
    def test_release_cli_and_report(self):
        import json
        import os
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / "summary.md"
            output = subprocess.check_output(
                [sys.executable, ci.__file__, "--target", "main", "--base", "missing",
                 "--head", "missing", "--merge", "missing"],
                env={**os.environ, "GITHUB_STEP_SUMMARY": str(summary)})
            data = json.loads(output)
            self.assertEqual(data["target_minutes"], "15-20")
            self.assertEqual(data["suites"], [ci.FULL])
            self.assertIn("no checks skipped", summary.read_text())

    def test_unmapped_module(self):
        self.assertEqual(ci.plan("dev", ["apps/social_previews/new_module.py"])["profile"], "full")

    def test_mobile_discovery(self):
        self.assertIn("apps/galleries/tests --pattern=test_client_mobile_designs.py",
                      ci.plan("dev", ["static/js/client_photo_share.js"])["labels"])
