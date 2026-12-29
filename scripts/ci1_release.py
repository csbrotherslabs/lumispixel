"""Validate a main PR merge and the direct, same-run results used to qualify it."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time

PUBLISHING = "feat/photographer-website-publishing"
SUITES = {
    "application": ("django-tests", {
        "postgres-tests": "PostgreSQL 16 first-class test suite",
        "browser-e2e": "P3 Playwright Chromium golden paths",
        "django-tests": "Django tests (fast SQLite feedback)",
    }),
    "operations": ("p2-operations-reliability", {
        "operational-contracts": "Health, recovery and production contracts",
        "postgres-operational-gate": "PostgreSQL migration and restore gate",
    }),
    "media": ("media-worker-contracts", {"media-contracts": "Media Worker contracts"}),
    "email": ("email-architecture", {"guard": "guard"}),
    "semantic": ("semantic-search-integration", {"semantic-contracts": "semantic-contracts"}),
    "legacy": ("upstream-migration-rehearsal", {"legacy-upgrade": "PR 1175 legacy migration rehearsal"}),
}


def identity(env, pr, checkout):
    if env["GITHUB_EVENT_NAME"] != "pull_request" or pr["base"]["ref"] != "main":
        raise ValueError("Expected a PR into main")
    if env["GITHUB_REF"] != f"refs/pull/{pr['number']}/merge":
        raise ValueError("Expected the integrated PR ref")
    expected = [env["GITHUB_SHA"], pr["base"]["sha"], pr["head"]["sha"]]
    if checkout != expected or not all(re.fullmatch("[0-9a-f]{40}", sha) for sha in expected):
        raise ValueError("Checkout or merge parents do not match the event")
    return expected[0]


def assess(needs, revision, publishing):
    required = {"candidate", "publishing", *SUITES}
    required.update(name + "-contexts" for name in SUITES if name != "legacy")
    if set(needs) != required:
        raise ValueError("Unexpected or missing release dependencies")
    errors = []
    for job in sorted(required):
        expected = "skipped" if job in ("legacy", "publishing") and not publishing else "success"
        if needs[job].get("result") != expected:
            errors.append(job)
        if job in SUITES and expected == "success":
            for key in SUITES[job][1]:
                if needs[job].get("outputs", {}).get(key) != "success":
                    errors.append(f"{job}/{key}")
    if needs["candidate"].get("outputs", {}).get("revision") != revision:
        errors.append("revision")
    return errors


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=["candidate", "results"])
    args = parser.parse_args()
    env = os.environ
    pr = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text())["pull_request"]
    checkout = subprocess.check_output(
        ["git", "rev-list", "--parents", "-1", "HEAD"], text=True).split()
    revision = identity(env, pr, checkout)
    now = int(time.time())
    if args.phase == "candidate":
        with Path(env["GITHUB_OUTPUT"]).open("a") as output:
            print(f"revision={revision}\nstarted={now}", file=output)
        print("Verified PR merge, base and head:", *checkout)
        return

    needs = json.loads(env["CI1_RESULTS"])
    errors = assess(needs, revision, pr["head"]["ref"] == PUBLISHING)
    started = needs["candidate"].get("outputs", {}).get("started", "")
    elapsed = now - int(started) if re.fullmatch(r"[0-9]{10}", started) else None
    duration = "unavailable"
    if elapsed is not None and elapsed >= 0:
        duration = f"{elapsed // 60}m {elapsed % 60}s"
        if elapsed > 1200:
            print("::warning::Release qualification exceeded the 20 minute target")
    with Path(env["GITHUB_STEP_SUMMARY"]).open("a") as out:
        print("## Release qualification", file=out)
        print(f"Merge `{revision}` · attempt {env['GITHUB_RUN_ATTEMPT']}", file=out)
        print(f"\nBase `{checkout[1]}` · head `{checkout[2]}`", file=out)
        print(f"\nCandidate to results: {duration} (target 15–20 minutes).", file=out)
        if errors:
            print("\nMissing or unsuccessful evidence: " + ", ".join(errors), file=out)
        else:
            print("\nAll required suites passed. Final PR freshness check follows.\n", file=out)
    if errors:
        raise SystemExit("Release evidence failed: " + ", ".join(errors))


if __name__ == "__main__":
    main()
