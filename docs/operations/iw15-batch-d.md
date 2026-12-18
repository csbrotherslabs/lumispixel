# IW15.5 — Operational, Security & Compliance Reporting (Batch D)

2026-12-17. Owner approved D after reporting 88/88 passing local tests
(47.582s). Verified unchanged feature branch at Batch C
`d61fa85ecee212186e89fb356b969c41e8e023f9`, 3 ahead / 0 behind
dev `f7610027c83d65d122117fdb97f4808f7cba8574`, no open IW15 PR.
No remote CI, PR, merge, production mutation or deployment authorized.

## Catalogue and source contracts

Twelve D definitions advance to v2; all 32 catalogue definitions now have
authorized preview adapters. Availability means a sanctioned read adapter,
not verified populated evidence or permission to generate artifacts.

| Report | Source and semantic boundary |
| --- | --- |
| OP01 Platform Reliability | IW11/IW5 stored minute-bin availability, monitoring coverage, definitive/expected/healthy bins, verified and unverified dependency counts. Availability is not inferred uptime. |
| OP02 Incident Management | IW11/IW5 retained detection, recurrence and relapse events, current incidents and affected capability counts, weighted detection/acknowledgement/recovery durations. Not total outages or affected users. |
| OP03 Workers & Queues | IW11 latest_checks and worker_summary, fixed platform keys only; observed replies, reported configured ready queues, dispatcher task heartbeat, unavailable uninstrumented queue age. No fleet inference, scheduled/reserved queue counts, broker calls or historical reconstruction. |
| OP04 Automation Performance | IW12 fixed platform/workflow attempts, job stocks, support notification stocks and committed events. Weighted attempt success/duration, not job success or CPU time. No merging incompatible grains. |
| OP05 Email Delivery Performance | IW12 outbox, attempts, provider current-attempt evidence, intent gaps and suppression counts; distinguish accepted from delivered, weighted evidence ratio, not inbox placement. No recipient, event payload or delivery action. |
| OP06 Customer Support & SLA | IW5/IW8 retained ticket creation, backlog/status/priority, observed response and recorded resolution timing with weighted denominators. SLA compliance explicitly unavailable despite any stray measured snapshot: mutable deadlines/reopens do not establish a historical SLA ratio. |
| OP07 Operational Exceptions | IW12 persisted finding status and discovery traversal coverage; never interpret a completed traversal as resolution or complete reconciliation. |
| TS01 Security Incident Summary | IW13 current scoped case aggregate. Active/unassigned/closed plus active high/critical attention. |
| TS02 Trust & Safety Case Summary | Same IW13 assigned-record projection and severity semantics for safety cases. |
| TS03 Privacy Request Summary | IW13 current scoped case aggregate, attention is active cases past configured due time. No biometric, identity, source ticket or subject data. |
| TS04 Compliance & Retention Review | IW13 current scoped obligation aggregate, attention is active cases past configured due time. Active retention review counts and recorded hold flags on visible retention records only, not effective class-wide holds. No assertions of completed deletion, compliance certification or legal SLA. |
| TS05 Remediation & Governance Review | IW13 existing bound-approval visibility selector; pending/approved/rejected/cancelled review-only counts. Reviewer capability grants approval register access, not underlying case access. Requesters see only own bound requests for currently assigned cases. No execution or approval-as-completion inference. |

## Authorization and data handling

- OP01/02 retain IW5 global system source grants; OP02 additionally requires
  incident read. OP03 requires incident read and positive source namespace
  permission for its fixed platform keys, so engineering does not gain
  automation/email or support alert data. OP04/05/07 preserve existing
  superuser-only source privileges; OP06 preserves support metric grants.
  No role grants added.
- OP01/02/04–07 reuse the same bounded daily history, weighted canonical
  reducers, exact-period handling, adjacent comparison and explicit data
  state contracts from B/C. No live fact aggregation, provider requests,
  worker probes, scheduled task or new collector for historical reports.
- OP03 is current evidence only, separately timestamped; period must end at
  latest closed UTC day. Existing scope-filtered latest_checks reads stored
  versioned evidence and discards unsafe metric fields and stale numeric
  values. Reporting preserves stale status without resurrecting values.
  Missing, disabled, future, invalid or historical observations unavailable;
  missing data is not zero. Source worker_summary reused.
- TS01–TS04 use the exact IW13 scoped_records and case_stats (existing
  workspace aggregate moved into iw13_access with an opt-in scoped retention breakdown; existing workspace output unchanged). The
  selectors are positive and use freshly loaded actor and assignment.
  Aggregate is current at observation time only: no historical counts,
  selected arbitrary filters, drilldown or inferred retrospective scope.
  Exact counts of already authorized records, including measured empty
  assigned populations, match the source workspace; no linked IW14 cohorts
  involved. TS05 reuses existing structurally bound approval selector.
  No notes, IDs, customer/employee identities, evidence references or case
  payloads in the report. Current case counts may change upon reassignment;
  fresh read rechecks authorization, plus reject scope privilege/profile
  changes between pre/post checks. As with the current IW13 workspace,
  preview is an observation, not a transactional freeze against changes
  after the scoped query. No prior case result is cached or stored.
- All five governance reports are intentionally **preview-only**, even for
  superusers: empty export formats and authorization denies generate/export
  (including isolated request admission). Batch E must not enable archive,
  export, schedule or distribution of mutable scoped case data automatically.
  Revalidation, revocation, retention, differencing and policy acceptance are
  required before any separately approved activation. Current-only worker
  preview also has no artificial trends or prior window. No new HTTP endpoints.
- Bounded cost: historical reads use existing at-most-two daily chunks per
  window and exact flow read. Current worker evidence uses the existing
  one-query latest state projection. Current case reports issue one existing
  scoped conditional count query (TS05 one scoped approval aggregate with
  structural subqueries); not a materialized history. Large global counts
  and query plans must be benchmarked in G before any production exposure.
  No new model, migration, job, external provider or framework dependency.

## Validation

Python compilation passed. The dependency-light harness ran actual shared
registry, authorization, history reducers, preview, canonical worker summary
and status-gate code with framework/source doubles; retained B/C assertions,
32 available definitions, denied access, preview-only governance, weighted
operations/email, SLA guard, current/stale worker evidence, historical
unavailability and scoped-selector delegation passed. No Django/database
runtime available here, so this is not integration certification. Added 12
Django tests using real persisted metrics, monitoring and IW13 cases/approvals.
The foundation assertions intentionally replace the earlier pending-governance
catalog expectation with positive scoped admission and denied unrelated role;
original source restrictions and cohort checks remain.

Owner validation (no discretionary CI):

    python manage.py check --settings=config.settings_test
    python manage.py makemigrations --check --dry-run --settings=config.settings_test
    python manage.py test apps.internal_ops.test_iw15_operations apps.internal_ops.test_iw15_foundation apps.internal_ops.test_iw15_business apps.internal_ops.test_iw15_finance_resources apps.internal_ops.test_iw5_history apps.internal_ops.test_iw11_dependency_monitoring apps.internal_ops.test_iw11_workspace apps.internal_ops.test_iw12_operational_intelligence apps.internal_ops.test_iw13_foundation apps.internal_ops.test_iw13_workspace apps.internal_ops.test_record_scope --settings=config.settings_test --noinput

Await local validation and authorization for Batch E. E owns generation,
secure artifacts, scheduling and distribution; F owns premium workspace;
G owns actual runtime scale, security review, browser and final CI.

## Owner acceptance — 2026-12-17

Owner reported 124 tests passing in 51.405s and authorized Batch E. Exact
local checkout SHA, test labels, database backend and migration/system-check
output were not provided. Batch D candidate
`cf51f549c3455f6056dfd83dc865a5ebd9d5f0f3`.
