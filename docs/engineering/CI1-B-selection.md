# CI1 Batch B — Advisory change selection

The approved strategy is event-driven. No nightly run. Aim for 5–10 minutes for routine dev PR feedback and 15–20 minutes for comprehensive main PR qualification. Targets describe future elapsed time, not measured performance or job timeouts. Full manual regression is planned for Batch E.

## Operation

CI1 selection report runs on pull requests targeting dev or main only. Its read-only checkout uses the GitHub merge candidate and two parents, without persisted credentials. It has its own PR concurrency group. Only older advisory runs in that group may be cancelled. Existing CI, protection and release gates are unchanged. A failure or missing report provides no evidence for narrowing checks.

Read the JSON in the Actions step summary. The base, head and merge SHAs identify the candidate. Compare the proposed suites and labels to required-job results for that same candidate and attempt. No input paths, invitation URLs or diff contents are printed. The planner runs from PR code and is advisory only. Use trusted policy and verified candidate provenance before any enforcement.

## Policy

- Main always selects all existing required jobs. Any other unsupported base also selects full coverage.
- Compare the proposed merge tree with its exact first parent after checking both parent IDs. An unavailable diff, malformed input, empty change, over 100 paths, deletion, rename, type change, sensitive code or unmapped path selects full coverage. Renames are deliberately split into deletion and addition.
- Every focused plan includes system checks, production configuration, private delivery, critical gallery workflows and PostgreSQL behavior. Documentation adds no domain suites.
- Combine all affected groups. Gallery and social work includes shared media, semantic, browser, privacy and export coverage. Search changes include gallery consumers. Public presentation and mail templates have separate groups. Infrastructure, policy, schema, workflow and shared settings changes default to full. The initial mapping is deliberately limited.
- Labels are proposed coverage, not executable shell fragments. A full plan uses the all-existing-required-jobs sentinel and an empty label list. Consumers must never interpret this as zero tests. Directory-based mobile discovery matches django-tests.yml. Preserve required browser, database, evidence and environment distinctions when deduplicating.

## Reproduction

Run from repository root with Python 3.12 and Git.

    python3 -m unittest discover -s scripts/tests -p test_ci1_select.py -v
    python3 scripts/ci1_select.py --target dev --base "$(git rev-parse HEAD^1)" --head "$(git rev-parse HEAD^2)" --merge "$(git rev-parse HEAD)"

The CLI example requires a checked-out two-parent PR merge. A feature tip alone should give a full fallback. Tests include a real depth-two local clone and path fixtures from changes 25e31e55, 755b09d3 and 4985c305. The UUID fix selects focused gallery coverage. The mobile design test selects focused browser and gallery coverage. The access stylesheet falls back to full.

## Before enforcement

Collect at least 20 varied PRs. Record candidate, attempt, selected groups, actual failing test identifiers, backend, skip reason, queue time, wall time and runner minutes. Treat any missed failure as a blocker. Measure p50 and p95 separately by target and scope. A result on one backend does not establish coverage on another. Investigate the Batch A aggregator discrepancy separately. Do not remove any required jobs based on this report alone.
