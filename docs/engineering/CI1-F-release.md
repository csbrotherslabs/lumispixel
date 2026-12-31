# CI1 Batch F — Production release qualification

Base aea9130a. Goal of 15–20 minutes for comprehensive dev → main PRs. The same full policy applies to every PR targeting main, including hotfixes. No deployment, merge, branch protection edit, scheduled trigger or manual dispatch is included.

## One integrated candidate

CI1 release qualification verifies the event, PR merge ref, checked-out SHA and ordered base/head parents with a depth-two checkout. It checks the required CI definitions and executes the offline release tests. A newer run for that PR supersedes the older one.

Five same-commit reusable workflows then run in parallel. Django includes PostgreSQL contracts, full PostgreSQL, SQLite partitions and inventory verification, and the two Chromium groups. Operations includes recovery and migration checks. Media workers, email and semantic search retain their existing suites. The publishing branch alone also requires the legacy migration rehearsal.

Standalone triggers exclude main PRs for these workflows and the old poller. Their existing push behavior and dev PR behavior remain intact. CI1 shadow selection still reports full scope on main without running focused lanes. Manual regression remains independent. Do not dispatch it to certify a PR.

## Required results

The original eight standalone check labels are emitted as short compatibility jobs, plus the historical check where applicable. Each group starts after its own suite. Each requires success from the called workflow and the actual underlying job output. These jobs add runner starts and can increase billed minutes. Existing check names do not prove a live ruleset recognizes a moved workflow. Confirm app identity, required workflow paths and exact contexts in Batch G.

Required CI Contract runs even after a failure. It validates the exact dependency set, each suite, each required output, compatibility results and matching candidate revision. Missing, failed, cancelled or unexpectedly skipped evidence blocks qualification. Checks from other runs are never searched. The final read-only PR request compares the open PR's current base, head and merge commit with the candidate. Unavailable or changed data fails closed. Two retries allow for transient API failures. There is no timed check-run polling loop for main. Other PR targets retain the previous poller.

Freshness is measured at the last check. Enforce up-to-date branches or equivalent merge-time controls separately. The integrated workflow runs code from the PR. Keep workflow and verifier review protections in place. This does not replace repository access controls.

## Timing and validation

Candidate verification through the results step is reported with a warning above 1,200 seconds. It excludes initial queue time and the final freshness read. Rerunning only failed jobs can reuse an earlier start timestamp. During acceptance measure fresh end-to-end runs, queue delay, job duration, checkout and cache overhead, total runner minutes, full coverage and skip evidence. Do not certify the target from local tests.

Local checks on Python 3.12 and Node 24:

    python3 -m unittest discover -s scripts/tests -p 'test_ci1_*.py' -v
    python3 scripts/verify_required_ci_contract.py

The 59 local tests include candidate and result checks, a real shallow Git merge, 30 compatibility shell cases, contract mutation tests and a stubbed execution of the final JavaScript check. Additional local checks parsed the YAML, verified graph dependencies and compared the trigger changes to Batch E. No hosted or full application CI run occurred.

## Batch G

Verify actual workflow syntax and check identities on GitHub, matching and mismatched revisions, cancellation, reruns, required statuses, release evidence, timing and live protections. Check that no standalone suite also executes for main PRs. Keep the comprehensive gate in force. Revert Batch F atomically if routing or status publication is incompatible. Reverting only the dispatcher would leave main without the former standalone triggers.
