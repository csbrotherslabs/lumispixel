# CI1 Batch E — On-demand comprehensive regression

Base 7a1eb3f0. No scheduled trigger, new push trigger, automatic dispatch or deployment. The entry point is independent of PR approval. It does not consume the advisory selector or poll the Checks API.

## Running after final acceptance

The default branch at implementation was dev. GitHub must have the workflow on the default branch before it can be manually dispatched. The selected revision must contain the manual workflow and its local dependencies. See [GitHub manual workflow documentation](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow).

1. In Actions select **CI1 on-demand comprehensive regression**, then **Run workflow**.
2. Select the branch to exercise. If validating a particular candidate, enter its full 40-character commit SHA in expected_sha. An empty value tests the revision selected by GitHub. A mismatched value fails before expensive jobs start. The input never selects checkout code.
3. Start the run once. Inspect **Manual regression result**, including the candidate SHA, attempt and observed status of each suite. Use the underlying job logs and existing artifacts for diagnosis. If the workflow is cancelled or the summary is missing, treat the run as incomplete.

CLI equivalent from an authenticated GitHub CLI after rollout:

    gh workflow run ci1-manual.yml --repo csbrotherslabs/lumispixel --ref dev

For a pin append -f expected_sha=FULL_COMMIT_SHA with the actual hash. No dispatch is part of Batch E validation.

## Coverage and isolation

The preflight checks the selected checkout and required CI contract. Five same-revision workflows then run independently. Django includes the full PostgreSQL suite, focused contracts, SQLite inventory verification and Chromium jobs. Operations includes migration and restore. Email, media workers and semantic integration retain their existing commands. The historical upgrade rehearsal is required only for feat/photographer-website-publishing. The existing IW12 baseline step also recognizes a manual run on its historical branch.

A final dependency check rejects incomplete, failing, cancelled and unexpected results. The only allowed skip is the legacy rehearsal outside its applicable branch. The trigger uses contents-read permissions and does not forward secrets. Manual concurrency is scoped by ref and does not cancel running PR checks. Avoid repeated dispatches for the same ref. Use a new dispatch for a new candidate.

## Validation and rollback

Local validation used 44 CI1 tests, including 11 manual cases, the existing CI contract verifier, YAML graph and shell checks, and a temporary Git repository to test actual matching and mismatched revisions. No hosted regression, full application suite or release was triggered. At final acceptance verify the hosted graph, timing, per-job evidence and protected check identities. The Run workflow button can only be validated after the entry point is present on the default branch. Revert Batch E together to remove the dispatcher and reusable triggers.
