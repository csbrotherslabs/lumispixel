# CI1 Batch D — Early feedback on development PRs

Baseline b4486abd. Goal: useful results within 5–10 minutes on routine PRs into dev. This is a time-to-feedback target. Until final acceptance, the comprehensive checks still determine merge readiness. Budget for extra runner minutes during this comparison period. No nightly, push, manual or deployment trigger was added. Main still targets 15–20 minutes for full regression.

## How to read a PR

1. Open CI1 development feedback → CI1 selection report. Check the base, head and merge SHA, profile, reason codes, local lanes and independent workflows. No changed filenames are emitted.
2. For a focused dev candidate, look for CI1 fast / core and any additional selected lanes. Successful lanes record the reported count and elapsed command time. Failed test logs are available for seven days if produced. A missing or failed plan does not authorize a lighter merge.
3. CI1 early Django feedback reports seconds from selection to summary, including queue time after planning. It warns over 600 seconds. Each lane has a 20-minute safety ceiling. Record event-to-summary time separately for acceptance because initial scheduling and checkout are outside this metric.
4. Read the independent media, semantic and email jobs, plus all existing required checks. An early green summary alone never certifies a PR.

## Routing

- Each focused dev candidate gets a fresh PostgreSQL 18 service, local storage and isolated Django test settings per lane. Core runs Django checks, migration drift, production configuration, private delivery, critical customer workflows and PostgreSQL transaction behavior.
- Gallery and semantic changes add two parallel lanes. Gallery discovers apps.galleries and apps.social_previews, including the SS1 export and watermark tests. Journeys runs gallery acceptance, directory-based mobile discovery and the inbox with its dedicated flags. Independent media and semantic workflows continue in parallel.
- Public changes add the public performance and Chromium suite. Email templates rely on the existing email guard alongside core. Mixed changes take the union. Chromium is installed only in the lanes that need it.
- For main, unknown or sensitive changes, deletions and unreliable diffs, the plan says full. Existing workflows already run that coverage. The feedback matrix is skipped without dispatching a second regression. There is no early summary on main.
- Only fixed lane names and repository-owned test labels reach the subprocess runner. An unexpected focused skip, cancellation or failed lane fails the advisory summary. Empty Django runs and unexpected skips fail. The one known SQLite-specific cover migration test may skip in the PostgreSQL gallery lane. SQLite coverage stays in the original workflow.
- The advisory workflow runs PR code with read-only contents permission. It must not be used as trusted evidence to suppress other workflows. Cancellation is scoped to earlier advisory runs for the same PR.

## Local evidence and acceptance

Run python -m unittest discover -s scripts/tests -p 'test_ci1_*.py' -v and python scripts/verify_required_ci_contract.py. For planning without installed application dependencies, run the two standard-library test files test_ci1_select.py and test_ci1_fast.py separately.

Batch D validation covered 33 local tests, a depth-two synthetic Git merge, YAML and Bash checks, eight summary state combinations and the four lane commands against a fixture manage.py with the real skip reporter. No hosted workflow, production change or full application suite was run. The CI1 workflow edit itself selects full on a PR to dev. Use narrow representative candidates at final acceptance to measure fast paths.

Before any enforcement, compare results for at least 20 varied candidates against full checks on the same merge SHA and attempt. Review missed failures, runner capacity and queue delay, p50/p95 feedback, total runner minutes and cache hits. A missed failure blocks narrowing. Revert this batch as a unit to restore planning only.
