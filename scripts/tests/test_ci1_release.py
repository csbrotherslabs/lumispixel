"""Offline CI1 production qualification tests. No GitHub API or application services."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import ci1_release as release
from scripts import verify_required_ci_contract as verifier

SHA, BASE, HEAD = ("a" * 40, "b" * 40, "c" * 40)
ENV = dict(GITHUB_SHA=SHA, GITHUB_REF="refs/pull/42/merge", GITHUB_EVENT_NAME="pull_request")
PR = dict(base=dict(ref="main", sha=BASE), head=dict(ref="dev", sha=HEAD), number=42)
YAML = ".github/workflows/ci1-release.yml"


def needs(publishing=False):
    data = {name: {"result": "success", "outputs": dict.fromkeys(checks, "success")}
            for name, (_, checks) in release.SUITES.items()}
    data["candidate"] = {"result": "success", "outputs": {"revision": SHA, "started": "1798528000"}}
    for suite in release.SUITES:
        if suite != "legacy":
            data[suite + "-contexts"] = {"result": "success"}
    data["publishing"] = {"result": "success" if publishing else "skipped"}
    if not publishing:
        data["legacy"] = {"result": "skipped"}
    return data


class ReleaseIdentity(unittest.TestCase):
    def test_candidate(self):
        self.assertEqual(release.identity(ENV, PR, [SHA, BASE, HEAD]), SHA)

    def test_checkout(self):
        for checkout in ([SHA], [SHA, HEAD, BASE], [BASE, BASE, HEAD], [SHA, BASE, HEAD, SHA],
                         [SHA, BASE, SHA], [SHA, HEAD, HEAD]):
            with self.subTest(checkout=checkout), self.assertRaises(ValueError):
                release.identity(ENV, PR, checkout)

    def test_event(self):
        for change in (dict(GITHUB_EVENT_NAME="push"), dict(GITHUB_EVENT_NAME="pull_request_target"),
                       dict(GITHUB_REF="refs/pull/43/merge"), dict(GITHUB_REF="refs/heads/main")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                release.identity({**ENV, **change}, PR, [SHA, BASE, HEAD])
        with self.assertRaises(ValueError):
            release.identity(ENV, dict(PR, base=dict(ref="dev", sha=BASE)), [SHA, BASE, HEAD])


class Results(unittest.TestCase):
    def test_full(self):
        self.assertEqual(release.assess(needs(), SHA, False), [])
        self.assertEqual(release.assess(needs(True), SHA, True), [])

    def test_wrong_exception(self):
        for publishing in (False, True):
            self.assertTrue(release.assess(needs(publishing), SHA, not publishing))

    def test_wrong_revision(self):
        self.assertIn("revision", release.assess(needs(), HEAD, False))

    def test_exact_dependencies(self):
        for name in needs():
            data = needs()
            del data[name]
            with self.subTest(name=name), self.assertRaises(ValueError):
                release.assess(data, SHA, False)
        with self.assertRaises(ValueError):
            release.assess(dict(needs(), unexpected={}), SHA, False)

    def test_failed_or_skipped_dependency(self):
        for name in needs(True):
            for result in ["failure", "cancelled", "skipped", "", None]:
                data = needs(True)
                data[name]["result"] = result
                with self.subTest(name=name, result=result):
                    self.assertIn(name, release.assess(data, SHA, True))

    def test_missing_or_bad_job_even_with_green_parent(self):
        for name, (_, checks) in release.SUITES.items():
            for check in checks:
                for result in ("failure", "skipped", "cancelled", None):
                    data = needs(True)
                    if result is None:
                        del data[name]["outputs"][check]
                    else:
                        data[name]["outputs"][check] = result
                    with self.subTest(name=name, check=check, result=result):
                        self.assertIn(name + "/" + check, release.assess(data, SHA, True))

    def test_overrun_warns_but_does_not_replace_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary, event = Path(tmp)/"report", Path(tmp)/"event"
            event.write_text(json.dumps({"pull_request": PR}))
            env = dict(ENV, CI1_RESULTS=json.dumps(needs()), GITHUB_STEP_SUMMARY=str(summary),
                       GITHUB_EVENT_PATH=str(event), GITHUB_RUN_ATTEMPT="1")
            with patch.dict(os.environ, env), patch("sys.argv", ["release", "results"]), \
                    patch("subprocess.check_output", return_value=f"{SHA} {BASE} {HEAD}"), \
                    patch("time.time", return_value=1798529201), contextlib.redirect_stdout(io.StringIO()) as out:
                release.main()
            self.assertIn("::warning::", out.getvalue())
            self.assertIn("20m 1s", summary.read_text())


class Workflow(unittest.TestCase):
    def test_one_main_route(self):
        text = verifier.read(YAML)
        self.assertEqual(text.split("\non:\n")[1].split("\npermissions:")[0].strip(),
                         "pull_request:\n    branches: [main]")
        for filename in [value[0] for value in release.SUITES.values()] + ["required-ci-contract"]:
            yaml = verifier.read(".github/workflows/" + filename + ".yml")
            trigger = yaml.split("  pull_request:\n", 1)[1].split("  push:")[0].split("  workflow_")[0]
            if filename == "email-architecture":
                self.assertEqual(trigger.strip(), "branches-ignore: [main]")
            else:
                self.assertNotIn("main", trigger)
        self.assertNotIn("ci1_select", text)
        self.assertNotIn("listForRef", text)

    def test_guard_rejects_removed_contracts(self):
        original = verifier.read
        for marker in ("current.merge_commit_sha !== context.sha", "current.head.sha !== pr.head.sha",
                       "current.base.sha !== pr.base.sha", "scripts/ci1_release.py results",
                       "uses: ./.github/workflows/media-worker-contracts.yml", "jobs.guard.result",
                       "jobs.django-tests.result", "needs[matrix.suite].outputs[matrix.check]"):
            with self.subTest(marker=marker), patch.object(verifier, "read",
                    side_effect=lambda path: original(path).replace(marker, "removed")), self.assertRaises(AssertionError):
                verifier.main()

    def test_live_check_offline(self):
        # Exercise the workflow's actual github-script body with a stubbed PR response.
        script = verifier.read(YAML).split("          script: |\n", 1)[1]
        harness = """
const assert = require('node:assert/strict');
const validate = async (context, github, core) => {
""" + script + """
};
(async () => {
  const pr = {number:42, base:{ref:'main',sha:'base'}, head:{sha:'head'}};
  const context = {repo:{},payload:{pull_request:pr},sha:'merge'};
  for (const change of [{}, {state:'closed'}, {base:{ref:'main',sha:'new'}},
      {base:{ref:'dev',sha:'base'}}, {head:{sha:'new'}}, {merge_commit_sha:null},
      {merge_commit_sha:'old'}]) {
    const data = {...pr,state:'open',merge_commit_sha:'merge',...change};
    let failed = false;
    const core = {setFailed:()=>{failed=true},summary:{addRaw:()=>({write:async()=>{}})}};
    await validate(context, {rest:{pulls:{get:async()=>({data})}}},core);
    assert.equal(failed, Object.keys(change).length > 0);
  }
  await assert.rejects(validate(context, {rest:{pulls:{get:async()=>{throw Error("502")}}}},{}));
})().catch(e=>{ console.error(e); process.exitCode=1 });
"""
        subprocess.run(["node", "-e", harness], check=True, timeout=20)

    def test_context_shell_verdicts(self):
        text = verifier.read(YAML)
        blocks = text.split('          test "$SUITE_RESULT" = success')
        self.assertEqual(len(blocks), 7)
        for block in blocks[1:]:
            self.assertTrue(block.startswith('\n          test "$CHECK_RESULT" = success'))
        import re
        scripts = re.findall(r'run: \|\n((?:          .+\n)+)', text)
        self.assertEqual(len(scripts), 6)
        for script in scripts:
            for suite, check in (("success", "success"), ("success", "failure"),
                                 ("success", ""), ("cancelled", "success"), ("failure", "success")):
                result = subprocess.run(["bash", "-c", script], env=dict(
                    os.environ, SUITE_RESULT=suite, CHECK_RESULT=check))
                self.assertEqual(result.returncode == 0, suite == check == "success")


class IntegratedCandidate(unittest.TestCase):
    def test_depth_two_release_and_failed_child(self):
        script = Path(release.__file__).resolve()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "repo"
            source.mkdir()

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=source, stderr=subprocess.PIPE,
                                               text=True).strip()

            git("init", "-b", "main")
            git("config", "user.name", "Test")
            git("config", "user.email", "ci@example.invalid")
            git("config", "commit.gpgsign", "false")
            git("commit", "--allow-empty", "-m", "main")
            base = git("rev-parse", "HEAD")
            git("switch", "-c", "dev")
            git("commit", "--allow-empty", "-m", "dev")
            head = git("rev-parse", "HEAD")
            git("switch", "main")
            git("merge", "--no-ff", head, "-m", "test")
            merge = git("rev-parse", "HEAD")
            path = Path(tmp) / "clone"
            git("clone", "--depth=2", source.as_uri(), str(path))
            event = path / "pr.json"
            event.write_text(json.dumps({"pull_request": dict(
                number=42, base=dict(sha=base, ref="main"), head=dict(sha=head, ref="dev"))}))
            env = {**os.environ, **ENV, "GITHUB_EVENT_PATH": str(event), "GITHUB_SHA": merge,
                   "GITHUB_OUTPUT": str(path/"output"), "GITHUB_STEP_SUMMARY": str(path/"summary"),
                   "GITHUB_RUN_ATTEMPT": "1"}
            subprocess.run([sys.executable, script, "candidate"], cwd=path, env=env,
                           check=True, capture_output=True)
            results = needs()
            results["candidate"]["outputs"] = dict(
                line.split("=") for line in (path/"output").read_text().splitlines())
            for expected in (True, False):
                if not expected:
                    results["application"]["outputs"]["django-tests"] = "failure"
                proc = subprocess.run([sys.executable, script, "results"], cwd=path,
                                      env=dict(env, CI1_RESULTS=json.dumps(results)), capture_output=True)
                self.assertEqual(proc.returncode == 0, expected, proc.stderr)
            self.assertIn("application/django-tests", (path/"summary").read_text())
