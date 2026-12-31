"""CI1 dev feedback. Execute fixed commands only; never use a changed path as argv."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from scripts import ci1_select as policy

# Integration workflows already run concurrently and report their own results.
EXTERNAL = {"media", "semantic", "email"}
PHOTO = {"gallery", "sharing", "browser"}
LANES = ("core", "gallery", "journeys", "public")
MOBILE = "apps/galleries/tests --pattern=test_client_mobile_designs.py"
INBOX = "apps.dashboard.test_private_gallery_request_browser"
SQLITE_ONLY = "test_sqlite_cover_migration_preserves_assignment_recovery_triggers"


def route(report):
    suites = set(report["suites"])
    if report["base"] != "dev" or report["profile"] != "focused":
        return [], []
    if not policy.CORE <= suites or suites - (policy.CORE | EXTERNAL | PHOTO | {"public"}):
        raise ValueError("Unmapped or incomplete plan")
    lanes = ["core"]
    if suites & PHOTO:
        if not PHOTO <= suites or not {"media", "semantic"} <= suites:
            raise ValueError("Incomplete gallery dependency set")
        lanes.extend(["gallery", "journeys"])
    if "public" in suites:
        lanes.append("public")
    return lanes, sorted(suites & EXTERNAL)


def emit():
    env = os.environ
    report = policy.candidate(env["TARGET"], env["BASE"], env["HEAD_SHA"], env["MERGE"])
    lanes, external = route(report)
    report.update(lanes=lanes, independent_workflows=external,
                  candidate={k: env[k] for k in ("BASE", "HEAD_SHA", "MERGE")
                             if re.fullmatch("[a-f0-9]{40}", env[k])})
    payload = json.dumps(report, indent=2, sort_keys=True)
    print(payload)
    with open(env["GITHUB_OUTPUT"], "a") as out:
        print("profile=" + report["profile"], file=out)
        print("matrix=" + json.dumps({"lane": lanes}), file=out)
        print("started=" + str(int(time.time())), file=out)
    with open(env["GITHUB_STEP_SUMMARY"], "a") as out:
        print("## CI1 advisory selection", file=out)
        print("Existing checks remain mandatory. No separate full run is dispatched.", file=out)
        print("\n```json\n" + payload + "\n```", file=out)


def batches(lane):
    if lane == "core":
        return [(policy.SUITES["security"] + policy.SUITES["critical"], {})]
    if lane == "gallery":
        # Django discovers test*.py below both packages, including SS1 exports.
        return [(["apps.galleries", "apps.social_previews"], {"REQUIRE_CLIENT_SEARCH_BROWSER": "1"})]
    if lane == "journeys":
        return [
            ([label for label in policy.SUITES["browser"] if label != MOBILE], {}),
            (MOBILE.split(), {}),
            ([INBOX], {"VISUAL_SEARCH_PRIVATE_ACCESS_REQUESTS_ENABLED": "true",
                       "VISUAL_SEARCH_PRIVATE_ACCESS_SHARED_CACHE": "true",
                       "LUMISPIXEL_RUN_INBOX_BROWSER_E2E": "1"}),
        ]
    if lane == "public":
        return [(policy.SUITES["public"], {"LUMISPIXEL_RUN_HOMEPAGE_BROWSER_E2E": "1"})]
    raise ValueError("Unknown lane")


def evidence(text, lane):
    counts = re.findall(r"^Ran (\d+) tests? in ", text, re.M)
    if len(counts) != 1 or int(counts[0]) == 0:
        raise ValueError("Missing, empty or ambiguous Django run")
    if lane == "gallery":
        skipped = [row for row in text.splitlines() if re.match(r"^test_.* \.\.\. skipped ", row)]
        if any(not row.startswith(SQLITE_ONLY + " (apps.galleries.test_cover_position.") for row in skipped):
            raise ValueError("Unexpected gallery skip on PostgreSQL")
    return int(counts[0])


def execute(lane):
    start = time.monotonic()
    if lane == "core":
        for command in policy.SUITES["system"]:
            subprocess.run([sys.executable, *command.split()], check=True)
    total = 0
    for number, (labels, flags) in enumerate(batches(lane)):
        log = Path(f"ci1-{lane}-{number}.log")
        command = [sys.executable, "manage.py", "test", *labels, "--noinput", "--verbosity", "2"]
        print("Running", *command, flush=True)
        with log.open("w") as out:
            result = subprocess.run(command, env={**os.environ, **flags}, stdout=out,
                                    stderr=subprocess.STDOUT)
        text = log.read_text(errors="replace")
        print(text[-4000:], flush=True)
        result.check_returncode()
        skip_rule = [] if lane == "gallery" else ["--no-skips"]
        subprocess.run([sys.executable, "scripts/report_test_skips.py", str(log), *skip_rule], check=True)
        total += evidence(text, lane)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
        print(f"CI1 {lane} · {total} tests reported · {time.monotonic()-start:.1f}s after setup", file=out)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("plan", *LANES))
    action = parser.parse_args().action
    if action == "plan":
        emit()
    else:
        execute(action)


if __name__ == "__main__":
    main()
