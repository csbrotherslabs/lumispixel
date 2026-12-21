# IW6.C5.1 — Adaptive live directory

## Evidence and design

The prior C5 enterprise test failed 15 of 57 scenarios. Broad short-prefix matches materialized nearly the full population; common business search performed thousands of user/profile lookups; positive owner existence checks led to sparse ordered-user scans. These are execution-plan regressions, not missing indexes. The moderate mixed workload preserved audit integrity but had an 8.27s directory P95 at 20 workers.

- Exact UUID/email: authorized direct lookup.
- Dense unfiltered or short-prefix routes: inspect 256 ordered raw keys with per-key eligibility checks. A full 51-key result proves the exact top 51. Otherwise discard the partial prefix and run the exact source fallback in the same statement.
- Text: independent account, client and photographer branches. The positive profile search proves its own profile existence, allowing only logically implied population clauses to be removed. All other authorized scope predicates and seek constraints remain.
- Sparse cohort: materialized scoped profile/membership selection avoids an ordered global User index walk.
- Merge each eligible source's top 51, deduplicate, order, then hydrate up to 50 records using the original live scope and search predicates. No global counts, offsets, provider calls, cache or schema change.

The 256-key probe is an internal heuristic, not a customer-result cap. No security predicate or cursor check is relaxed. All candidate queries are parameterized. C2–C4 changes remain untouched.

## Acceptance

Run the complete IW6 functional coverage (including IW6 identity, privacy and command center), internal_ops and account/auth/recovery regression, all five browser modules, both directory scale modes (strict latency + explain), both Operations 360 modes, both mixed concurrency modes and lifecycle concurrency. Retain all existing mean/P95, query budget and audit assertions. Compare source equivalence, duplicate suppression, two-way cursor behavior and fallback outside the bounded window.

Mixed-route logs now include SQL execute and residual timings; the residual is not an exclusive application CPU measure. Analyze those and sanitized plans before attributing contention to SQL, rendering, or connection scheduling. Multiworker latency goals remain engineering objectives rather than revised formal test assertions. No local/CI benchmark results are asserted by this implementation.


## IW6.C5.2 — Targeted fallback and query-plan hardening

Verified C5.1: 17 functional tests passed; enterprise 48/57 scenarios met the strict latency gate. A recent membership-only cluster exhausted the legacy probe and caused 100,000 eligible keys to be materialized; common business still used large scans and Gather. Preserve successful sparse and short-prefix routes.

- Default, unfiltered legacy fallback uses an ordered index-compatible scan with correlated eligibility; only its first 51 eligible keys are materialized. It is exact even with a long ineligible cluster. Very sparse legacy populations can still require a long index walk; filtered/sparse cohorts keep their existing exact paths.
- Two-word account disjunctions (including the first/last name pair) receive independent scoped branches. Their top-K union retains all matching sources, including overlap, and the original search is rechecked on hydration.
- PostgreSQL hydration uses at most 50 lateral lookups with the original live scope and explicit projection. No cache, new migration, approximate search, or permission changes.
- Sanitized plans report estimated/actual rows, node timings, worker counts, JIT timing, buffer and sort details. IW66_PLAN_AB=1 compares baseline, JIT off, parallel off, and both off for the three former failing scenarios in savepoints; every setting change is rolled back. This is diagnostic only and not part of timed acceptance. No global or production GUC changes.
- New tests cover clustered membership-only exclusions in both sort directions, reverse cursors, two-word cross-field matching, duplicate suppression, and query budgets.

Acceptance order: targeted directory tests (19 expected), strict enterprise directory (57/57), moderate directory, instrumented mixed concurrency at both scales, then full functional/regression, browser, Operations 360 and lifecycle concurrency. All existing assertions remain unchanged. No benchmark results are claimed before execution.


## IW6.C5.3 — Trigram index efficiency

C5.2 passed 19 targeted tests and 54/57 enterprise scenarios. The remaining three common-business means narrowly exceeded 250 ms. Empty-result trigram scans were expensive; pending-list pressure is a hypothesis, not a verified cause. JIT was already off and no parallel worker launched in the measured candidate plans.

- Five optional text fields now use nonempty partial GIN indexes, with explicit matching nonempty predicates. Email and status indexes are unchanged. Migration 0017 creates and validates replacements concurrently before dropping superseded indexes; no duplicate permanent indexes, extension, global GUC change or automatic index cleaning. Deploy migration with the application code; concurrent builds require temporary disk space, index ownership and time for transaction horizons. Rollback recreates the previous full indexes first. Invalid interrupted builds require DBA inspection and concurrent removal before rerun.
- Factor two-word first-name phrase and cross-field matching into one shared branch, using a logically necessary first-token substring with exact rechecks. Profile matching for longer text is a source-grain user-ID semijoin. The planner still chooses the join strategy; no forced hints or claimed speedup.
- Keep exact UUID/email, short-prefix ordered probes, legacy fallback, bounded hydration, full authorization and cursor checks.
- Strict fresh-write benchmark retains all 57 scenarios, original gates and no index cleanup; reports index size, validity, options and pending metrics if pgstatginindex is already accessible. Separate synthetic-only diagnostic compares fresh, maintained (gin_clean_pending_list pages removed), and sustained insert/update churn. It checks exact page identity and query budgets and reports latency independently. No extension creation or production maintenance operation.
- Run targeted directory (20 expected), strict enterprise and moderate benchmarks, then the separate GIN diagnostics and both mixed-concurrency suites. Complete full regression/browser/Operations 360/lifecycle/CI before merge. No benchmark results are claimed before local execution.
