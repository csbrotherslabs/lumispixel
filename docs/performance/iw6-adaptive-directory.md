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
