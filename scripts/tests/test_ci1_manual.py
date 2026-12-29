"""Offline tests for manual dispatch. No API, deployment or test service required."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from scripts import ci1_manual as manual

SHA = "ab" * 20
DEV = "refs/heads/dev"
WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"


def results():
    data = {key: {"result": "success"} for key in manual.REQUIRED}
    data["legacy"] = {"result": "skipped"}
    return data


class Candidate(unittest.TestCase):
    def test_no_pin_and_exact_pin(self):
        for pin in ("", SHA, SHA.upper()):
            manual.check_revision(SHA, SHA, pin)

    def test_incorrect_or_short_pin(self):
        for pin in (SHA[:8], "0"*40, "dev", SHA+"\n", " "):
            with self.subTest(pin=pin), self.assertRaises(ValueError):
                manual.check_revision(SHA, SHA, pin)

    def test_checkout_mismatch_or_invalid_event_sha(self):
        for actual, event in (("0"*40, SHA), ("abc", "abc"), ("", "")):
            with self.assertRaises(ValueError):
                manual.check_revision(actual, event, "")

    def test_reject_automatic_event(self):
        with patch.dict(os.environ, GITHUB_EVENT_NAME="push"), patch("sys.argv", ["manual", "check"]):
            with self.assertRaisesRegex(SystemExit, "Manual dispatch"):
                manual.main()


class Summary(unittest.TestCase):
    def test_complete(self):
        for ref in (DEV, "refs/heads/main", "refs/heads/feature/ci1-pipeline-optimization"):
            ok, text = manual.summarize(results(), ref, SHA, "2")
            self.assertTrue(ok)
            self.assertIn(SHA, text)
            self.assertIn("attempt 2", text)

    def test_fail_closed(self):
        for job in manual.REQUIRED:
            for state in ("cancelled", "failure", "skipped", "unknown", None):
                data = results()
                if state:
                    data[job]["result"] = state
                else:
                    del data[job]
                with self.subTest(job=job, state=state):
                    self.assertFalse(manual.summarize(data, DEV, SHA, "1")[0])

    def test_unrecognized_job(self):
        data = results()
        data["extra"] = {"result": "success"}
        self.assertFalse(manual.summarize(data, DEV, SHA, "1")[0])

    def test_publishing_exception(self):
        data = results()
        self.assertFalse(manual.summarize(data, manual.PUBLISHING, SHA, "1")[0])
        data["legacy"]["result"] = "success"
        self.assertTrue(manual.summarize(data, manual.PUBLISHING, SHA, "1")[0])
        self.assertFalse(manual.summarize(data, DEV, SHA, "1")[0])

    def test_write_failure_summary_before_exit(self):
        data = results()
        data["semantic"]["result"] = "failure"
        with tempfile.TemporaryDirectory() as folder:
            summary = Path(folder) / "result.md"
            env = dict(GITHUB_SHA=SHA, GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REF=DEV,
                       GITHUB_RUN_ATTEMPT="1", GITHUB_STEP_SUMMARY=str(summary),
                       CI1_RESULTS=json.dumps(data))
            with patch.dict(os.environ, env), patch("sys.argv", ["manual", "summary"]), \
                    patch("subprocess.check_output", return_value=SHA), redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as exc:
                    manual.main()
            self.assertEqual(exc.exception.code, 1)
            self.assertIn("| semantic | failure | success |", summary.read_text())


class Definition(unittest.TestCase):
    def setUp(self):
        self.text = (WORKFLOWS / "ci1-manual.yml").read_text()

    def test_manual_only(self):
        triggers = self.text.split("\non:\n")[1].split("\npermissions:")[0]
        self.assertEqual(re.findall(r"^  ([\w-]+):", triggers, re.M), ["workflow_dispatch"])
        self.assertIn("permissions:\n  contents: read\n", self.text)
        self.assertNotIn("secrets:", self.text)
        self.assertNotIn("workflow_dispatch:", self.text.split("\njobs:")[1])
        self.assertIn("cancel-in-progress: false", self.text)

    def test_reuse_and_fan_in(self):
        groups = re.split(r"^  ([\w-]+):\n", self.text.split("\njobs:\n")[1], flags=re.M)
        jobs = dict(zip(groups[1::2], groups[2::2]))
        expected = dict(application="django-tests", operations="p2-operations-reliability",
                        email="email-architecture", media="media-worker-contracts",
                        semantic="semantic-search-integration", legacy="upstream-migration-rehearsal")
        self.assertEqual(set(jobs), {*expected, "preflight", "summary"})
        for job, name in expected.items():
            self.assertIn("needs: preflight", jobs[job])
            self.assertIn("uses: ./.github/workflows/" + name + ".yml", jobs[job])
            self.assertIn("\n  workflow_call:\n", (WORKFLOWS / (name + ".yml")).read_text())
        self.assertIn(manual.PUBLISHING, jobs["legacy"])
        self.assertIn("if: always()", jobs["summary"])
        self.assertIn("needs: [" + ", ".join((*manual.REQUIRED, "legacy")) + "]", jobs["summary"])
        self.assertIn("toJSON(needs)", jobs["summary"])
