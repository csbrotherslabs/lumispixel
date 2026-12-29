"""Validate manual CI candidate and summarize direct job dependencies."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

PUBLISHING = "refs/heads/feat/photographer-website-publishing"
REQUIRED = ("preflight", "application", "operations", "email", "media", "semantic")


def check_revision(actual, candidate, expected):
    if not re.fullmatch("[0-9a-f]{40}", candidate) or actual != candidate:
        raise ValueError("Checkout differs from the selected event commit")
    if expected and expected.lower() != candidate:
        raise ValueError("Expected a full SHA matching the selected commit")


def summarize(results, ref, candidate, attempt):
    statuses = {"success", "failure", "cancelled", "skipped"}
    required = dict.fromkeys(REQUIRED, "success")
    required["legacy"] = "success" if ref == PUBLISHING else "skipped"
    ok = set(results) == set(required)
    rows = []
    for job, expected in required.items():
        status = results.get(job, {}).get("result")
        if status not in statuses:
            status = "missing or invalid"
        ok = ok and status == expected
        rows.append(f"| {job} | {status} | {expected} |")
    header = "Passed" if ok else "Incomplete or failed"
    lines = [
        f"## Manual comprehensive regression — {header}",
        f"Commit `{candidate}` · attempt {attempt}", "",
        "| Suite | Observed | Required |", "|---|---|---|", *rows, "",
        "This result does not certify a PR merge or deploy the application.",
    ]
    if set(results) - set(required):
        lines.append("Unexpected dependencies detected. Review the workflow contract.")
    return ok, "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("check", "summary"))
    args = parser.parse_args()
    env = os.environ
    if env["GITHUB_EVENT_NAME"] != "workflow_dispatch":
        raise SystemExit("Manual dispatch required")
    sha = env["GITHUB_SHA"]
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    check_revision(actual, sha, env.get("EXPECTED_SHA", "") if args.action == "check" else "")
    if args.action == "check":
        print("Verified candidate", sha)
        return
    ok, report = summarize(json.loads(env["CI1_RESULTS"]), env["GITHUB_REF"], sha,
                           env["GITHUB_RUN_ATTEMPT"])
    print(report)
    with Path(env["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf8") as output:
        output.write(report)
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
