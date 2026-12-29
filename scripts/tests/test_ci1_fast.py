"""The plan job runs these tests before installing application dependencies."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import ci1_fast as fast
from scripts.ci1_select import plan, SUITES


PHOTO = "static/js/client_photo_share.js"


class DevRouting(unittest.TestCase):
    def test_core_for_docs(self):
        self.assertEqual(fast.route(plan("dev", ["docs/status.md"])), (["core"], []))

    def test_email_reuses_guard(self):
        self.assertEqual(fast.route(plan("dev", ["templates/email/bill.html"])),
                         (["core"], ["email"]))

    def test_gallery(self):
        self.assertEqual(fast.route(plan("dev", [PHOTO])),
                         (["core", "gallery", "journeys"], ["media", "semantic"]))

    def test_mixed_union(self):
        paths = [PHOTO, "templates/index.html", "templates/emails/welcome.html"]
        self.assertEqual(fast.route(plan("dev", paths)),
                         (list(fast.LANES), ["email", "media", "semantic"]))

    def test_no_duplicate_comprehensive_run(self):
        for target, paths in (("main", [PHOTO]), ("other", [PHOTO]), ("dev", []),
                              ("dev", ["config/settings.py"]), ("dev", ["unknown"])):
            self.assertEqual(fast.route(plan(target, paths)), ([], []))

    def test_no_partial_dependency_graph(self):
        for change in ("semantic", "media", "security", "browser", "sharing", "critical"):
            p = plan("dev", [PHOTO])
            p["suites"].remove(change)
            with self.assertRaises(ValueError):
                fast.route(p)

    def test_unmapped_suite(self):
        p = plan("dev", [PHOTO])
        p["suites"].append("future")
        with self.assertRaises(ValueError):
            fast.route(p)

    def test_mobile_and_flags(self):
        batches = fast.batches("journeys")
        self.assertIn((["apps/galleries/tests", "--pattern=test_client_mobile_designs.py"], {}), batches)
        self.assertEqual(batches[-1][1]["LUMISPIXEL_RUN_INBOX_BROWSER_E2E"], "1")
        self.assertEqual(fast.batches("public")[0][1]["LUMISPIXEL_RUN_HOMEPAGE_BROWSER_E2E"], "1")

    def test_selected_django_labels_have_an_executor(self):
        requested = set(plan("dev", [PHOTO, "templates/index.html"])["labels"])
        covered = set(SUITES["system"])
        for lane in fast.LANES:
            for labels, _ in fast.batches(lane):
                if labels[0].endswith("/tests"):
                    covered.add(" ".join(labels))
                else:
                    covered.update(labels)
        for suite in fast.EXTERNAL:
            covered.update(SUITES[suite])
        for label in requested:
            self.assertTrue(label in covered or any(
                label.startswith(package + ".test") and package in covered
                for package in ("apps.galleries", "apps.social_previews")), label)

    def test_plan_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary, output = Path(tmp)/"summary", Path(tmp)/"outputs"
            env = dict(GITHUB_STEP_SUMMARY=str(summary), GITHUB_OUTPUT=str(output),
                       BASE="a"*40, HEAD_SHA="b"*40, MERGE="c"*40, TARGET="dev")
            with patch.dict(os.environ, env), patch.object(fast.policy, "candidate",
                    return_value=plan("dev", [PHOTO])), redirect_stdout(StringIO()):
                fast.emit()
            outputs = dict(line.split("=", 1) for line in output.read_text().splitlines())
            self.assertEqual(json.loads(outputs["matrix"])["lane"], ["core", "gallery", "journeys"])
            self.assertEqual(outputs["profile"], "focused")
            self.assertIn("c"*40, summary.read_text())
            self.assertNotIn(PHOTO, summary.read_text())


class Results(unittest.TestCase):
    def test_empty_or_ambiguous(self):
        for value in ("", "Ran 0 tests in 0s", "Ran 3 tests in 1s\nRan 1 test in 1s"):
            with self.assertRaises(ValueError):
                fast.evidence(value, "core")

    def test_skip_boundary(self):
        record = ("test_other (apps.galleries.test_cover_position.Example.test_other) ... "
                  "skipped 'SQLite'\nRan 2 tests in 1s\nOK (skipped=1)")
        with self.assertRaises(ValueError):
            fast.evidence(record, "gallery")
        self.assertEqual(fast.evidence(record.replace("test_other", fast.SQLITE_ONLY), "gallery"), 2)

    def test_reject_commands_as_lane(self):
        with self.assertRaises(ValueError):
            fast.batches("core; echo test")

    def test_propagate_failed_subprocess(self):
        with patch.object(fast.subprocess, "run", side_effect=subprocess.CalledProcessError(1, ["check"])):
            with self.assertRaises(subprocess.CalledProcessError):
                fast.execute("core")
