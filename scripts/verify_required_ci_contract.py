#!/usr/bin/env python3
"""Fail CI when LumisPixel's required PR-to-dev and PR-to-main gates are weakened or removed."""
from pathlib import Path
import sys
import re

if __package__:
    from .ci1_release import SUITES
else:
    from ci1_release import SUITES

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    file_path = ROOT / path
    if not file_path.exists():
        raise AssertionError(f"Required CI file is missing: {path}")
    return file_path.read_text(encoding="utf-8")


def require(text, needles, label):
    missing = [needle for needle in needles if needle not in text]
    if missing:
        raise AssertionError(f"{label} is missing required contract markers: {missing}")


def main():
    django = read(".github/workflows/django-tests.yml")
    operations = read(".github/workflows/p2-operations-reliability.yml")
    contract = read(".github/workflows/required-ci-contract.yml")

    # Scope target markers to the actual pull_request trigger and preserve push-to-dev.
    required_pr_branches = "on:\n  pull_request:\n    branches: [dev, feat/photographer-website-publishing]\n"
    require(django, [
        "on:\n  pull_request:\n    branches:\n      - dev\n      - feat/photographer-website-publishing\n",
        "  push:\n    branches:\n      - dev\n",
        'LUMISPIXEL_TEST_SQLITE: "true"', "report_test_skips.py", "--require-postgres",
        "apps.dashboard.test_studio_release_browser", "--no-skips",
        "apps.visual_search.test_django_concurrency", 'VISUAL_SEARCH_DJANGO_CONCURRENCY_TESTS: "1"',
        "Run Django system checks", "python manage.py check",
        "makemigrations --check --dry-run",
        "Run Django test suite", "python manage.py test --verbosity 2",
        "postgres:18",
        "Run critical customer workflows on PostgreSQL",
        "apps.galleries.test_critical_workflows",
        "Run full Django suite on PostgreSQL",
        "P3 Playwright Chromium golden paths",
        "python manage.py test apps/galleries/tests --pattern=test_delivery_golden_path.py",
        "python manage.py test apps/galleries/tests --pattern=test_client_mobile_designs.py",
        "python manage.py test apps/galleries/tests --pattern=test_client_permission_browser_matrix.py",
    ], "Django CI")

    # Check the actual required job bodies, not markers in unrelated lanes.
    for job, lanes in (
        ("postgres-tests", ("pg-contracts", "pg-full")),
        ("browser-e2e", ("browser-client", "browser-workspace")),
        ("django-tests", ("sqlite-contracts", "sqlite-full")),
    ):
        section = django.split(f"\n  {job}:\n", 1)
        if len(section) != 2:
            raise AssertionError(f"Missing required aggregator: {job}")
        body = re.split(r"^  [\w-]+:", section[1], maxsplit=1, flags=re.M)[0]
        require(body, [f"needs: [{', '.join(lanes)}]", "if: always()"], job)
        for index, lane in enumerate(lanes):
            require(body, [
                f"LANE{index}: " + "${{ needs." + lane + ".result }}",
                f'test "$LANE{index}" = success',
            ], job)
        if job == "django-tests":
            require(body, ["python3 scripts/ci1_shards.py", "pattern: ci1-manifest-*"], job)

    require(django, ["fail-fast: false", "slot: [0, 1, 2]",
                     "--testrunner scripts.ci1_runner.SQLiteShardRunner",
                     "python scripts/report_test_skips.py sqlite-regression.log"],
            "SQLite sharding")

    require(operations, [
        required_pr_branches, "  push:\n    branches: [dev]\n",
        'LUMISPIXEL_TEST_SQLITE: "true"', "pg_dump", "pg_restore",
        "Health, recovery and production contracts",
        "PostgreSQL migration and restore gate",
        "postgres:18", "deployment_preflight", "verify_database_restore",
    ], "Operations reliability CI")

    for filename, checks in SUITES.values():
        require(read(f".github/workflows/{filename}.yml"),
                ["run-name: CI1 ${{ github.ref }} @ ${{ github.sha }}"], filename)
        for label in checks.values():
            require(contract, [f"['{label}', '{filename}']"], filename)

    require(contract, [
        "run.display_title !== title", "refs/pull/${pr.number}/merge @ ${context.sha}",
        "current.merge_commit_sha !== context.sha", "sources.get(job.name) === source",
        "actions.listWorkflowRunsForRepo", "actions.listJobsForWorkflowRun",
        "name: Production Readiness",
        required_pr_branches, "  push:\n    branches: [dev]\n",
        "name: Required CI Contract", "context.sha",
        "Verify required CI definition",
        "python scripts/verify_required_ci_contract.py",
        "Django tests (fast SQLite feedback)",
        "PostgreSQL 16 first-class test suite",
        "P3 Playwright Chromium golden paths",
        "Health, recovery and production contracts",
        "PostgreSQL migration and restore gate",
        "state.conclusion !== 'success'",
        "Media Worker contracts", "semantic-contracts", "guard",
        "PR 1175 legacy migration rehearsal",
    ], "Required CI contract")

    require(read(".github/workflows/upstream-migration-rehearsal.yml"), [
        "PR 1175 legacy migration rehearsal", "postgres:18",
        "config.seed_migration_baseline", "config.compare_migration_snapshot",
        "pg_dump", "pg_restore", "verify_database_restore",
    ], "Legacy migration rehearsal")
    require(read(".github/workflows/media-worker-contracts.yml"), [
        required_pr_branches, "  push:\n    branches: [dev]\n",
        "Media Worker contracts", "npm ci && npm test",
        "cloudflare/media-worker", "cloudflare/site-media-worker",
    ], "Media Worker integration")
    require(read(".github/workflows/semantic-search-integration.yml"), [
        "on:\n  pull_request:\n    branches: [dev, feat/photographer-website-publishing]\n",
        "  push:\n    branches: [dev]\n", "semantic-contracts:",
    ], "Semantic search integration")
    require(read(".github/workflows/email-architecture.yml"), [
        "on:\n  pull_request:\n    branches-ignore: [main]\n  push:\n", "guard:",
    ], "Email Architecture Guard")
    # Main owns one integrated run. Other PR targets retain the standalone gates.
    release = read(".github/workflows/ci1-release.yml")
    require(release, [
        "on:\n  pull_request:\n    branches: [main]\n",
        "name: Required CI Contract", "cancel-in-progress: true",
        "python3 scripts/ci1_release.py candidate", "python3 scripts/ci1_release.py results",
        "needs: [candidate, application, operations, media, email, semantic, application-contexts, operations-contexts, media-contexts, email-contexts, semantic-contexts, legacy, publishing]",
        "if: always()", "toJSON(needs)", "needs[matrix.suite].outputs[matrix.check]",
        'test "$CHECK_RESULT" = success', "current.merge_commit_sha !== context.sha",
        "current.base.sha !== pr.base.sha", "current.head.sha !== pr.head.sha",
        "github.rest.pulls.get", "fail-fast: false",
    ], "Main qualification")
    if any(marker in release for marker in ("listForRef", "continue-on-error:", "secrets: inherit")):
        raise AssertionError("Main gate must use direct results and fail closed")
    for suite, (filename, checks) in SUITES.items():
        child = read(f".github/workflows/{filename}.yml")
        require(release, [f"  {suite}:\n    name: Release {suite}\n    needs: candidate",
                          f"uses: ./.github/workflows/{filename}.yml"], suite)
        require(child, ["  workflow_call:\n    outputs:"], filename)
        for key, label in checks.items():
            require(child, [f"\n  {key}:\n", "value: ${{ jobs." + key + ".result }}"], filename)
            if suite == "legacy":
                require(release, ["name: " + label, "needs.legacy.outputs.legacy-upgrade"], suite)
            else:
                block = release.split(f"\n  {suite}-contexts:\n", 1)
                if len(block) != 2:
                    raise AssertionError(f"Missing release checks: {suite}")
                job = re.split(r"^  [\w-]+:", block[1], maxsplit=1, flags=re.M)[0]
                require(job, [f"needs: {suite}\n", "if: always()", 'test "$CHECK_RESULT" = success',
                              'test "$SUITE_RESULT" = success', f"- suite: {suite}\n            check: {key}\n            label: {label}"], suite)
    print("Required CI contract is intact.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as exc:
        print(f"CI CONTRACT VIOLATION: {exc}", file=sys.stderr)
        raise SystemExit(1)
