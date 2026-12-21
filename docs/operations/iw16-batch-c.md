# IW16 Batch C — Enterprise Governance & Operational Controls
2026-12-18. Owner accepted Batch B (48/48 local, 33.978s) and authorized C.
Feature parent `eecfb01ced56ea32532f153a1a2d00056e26b720`; dev
`2e8c14dd9b8757fa2ed4da36346d4a94a691b847`. Same feature branch; no
open feature PR, discretionary CI, merge or production activation.

## Reviewed control boundaries and decisions

| Control | Existing authority and evidence | Remaining action |
| --- | --- | --- |
| Employee / department / role | access.py, employee lifecycle and existing governed employee access workflow; active consistent assignment, explicit capability grants, fresh actor and sensitive assignment restrictions | Periodic owner access review and evidence of revocation; no expanded grants |
| Separation of duties | governance.py and approval_validation.py reject own-request review, target employee access self-review, invalid/revoked requesters; approved execution uses existing review digest/evidence and domain policies | Independent change review; do not treat a review-only approval as execution authority |
| Sensitive resource / account operations | existing AI credits, plan changes, customer lifecycle and IW13 remediation use domain-specific validated requests and execution | Keep independent review, reason, scope, current-state checks, and post-change reconciliation |
| Audit evidence | internal audit scope and allowlisted action/category/target projections; restricted raw evidence admin surface | Application audit is not tamper-proof infrastructure or an externally retained evidence archive |
| Privacy / retention | IW13 compliance obligations, versioned retention proposal and review hold, scoped evidence and independent remediation | Approve actual retention windows, hold owner, deletion and backup policies before production; no new deletion or blanket retention policy |
| Activation / configuration | explicit settings and domain-specific guards, existing startup validation | Process configuration is not approval, worker/provider readiness or proof of a running schedule |
| Emergency recovery | existing incident, maintenance, rollback and backup recovery guides in engineering index | Named incident lead and independent approver; practice recovery before live activation |

## Implementation
Command Center gains a Governance controls view (?view=governance). Existing
dashboard/priority paths remain separate. Only an active, verified, non-reset
superuser can open the new page; even an executive assignment cannot grant it.
The projection independently reloads identity before any configuration read.
Ordinary overview and priorities only compute a visibility predicate, no
configuration projection or new database query. GET/HEAD only, existing
no-store internal response policy; direct links continue their own checks.
Existing dashboard access event records a minimal section marker; no setting
values, secret or environment material in audit metadata. Unauthorized direct
access is denied before that event. There are no forms, activation actions,
additional capabilities, schedules, workers, database tables or dependencies.

Seventeen explicitly allowlisted boolean settings show configured on/off or
not established (missing or not an exact bool). Never display raw setting
values, arbitrary names, backend URLs, endpoints, tokens or credentials.
The visible states are not severity or readiness scores. They describe
only the current web process, not other workers or the deployed environment.
Not established for isolated validation settings outside the test configuration
is not proof of any production behavior. IW14 remains isolated/disabled outside
validation; reporting execution/delivery is not represented as a new switch
and must follow IW15's preexisting isolated guards. Email permission flags do
not establish actual transport, recipient policy, delivery or provider health.
No secrets, live data, configuration changes, provider calls or production
inspection. Links point to existing Employees, Approvals, Audit, Trust & Safety
and System authority surfaces; no replicated policy or record engine.

## Operator change and launch evidence protocol (not exercised)
Before each sensitive configuration change or feature activation:
1. Record scope, affected services, exact candidate SHA, environment, accountable
   owner, impact and risk, security/privacy review and independent approver in
   the approved change record. Do not store secret values in tickets or audit.
2. Keep separate authorization from source-code merge. Verify applicable
   domain guard, scope and retention/hold policy (including backup copies),
   separation of duties, recipient/provider eligibility and activation limits.
   Unknown settings or missing approval/evidence block the proposed change.
3. In a disposable or sanitized environment, establish required configuration,
   worker and schedule behavior, safe stop/rollback, data reconciliation and
   backup/restore evidence. Feature toggles in a web process alone do not
   meet this requirement. Capture candidate, environment and outcome.
4. After separate authorization, an authorized operator applies the approved
   change using existing deployment/configuration controls, verifies actual
   deployed web/worker settings and records sanitized verification evidence.
   Roll back on unexpected effects; disabling a flag does not undo data writes,
   external delivery or provider charges. Reconcile effects via domain services.
5. For emergency recovery, follow existing incident/rollback/backup runbooks:
   declare incident, assign accountable incident lead, document reason/scope and
   independent authorization, use only existing authorized recovery paths.
   Pause affected workflows safely where independently approved; do not bypass
   MFA/session, approval, access, retention or evidence controls. Time-bound and
   revoke any temporary authorized access; review and reconcile actions after
   recovery. No emergency privilege mechanism or production exercise introduced.
6. Record signoff, test evidence, rollback evidence, outstanding risks and
   next access/retention review. Confirm actual production readiness separately.

Repository ruleset / branch protection remained an open discovery finding;
owner must approve any repository policy change separately. Required gates
remain mandatory. Batch D owns runbook/recovery validation; F/G own synthetic
performance, concurrency, migrations, browser acceptance, required CI and
final launch checklist. Actual restore, rollback, incident response, production
configuration and capacity, retention policy and independent operator signoffs
remain unverified. No live operation authorized.

## Acceptance
Six focused tests cover exact bool and unique allowlist, configuration
minimization, stale/revoked identity, ordinary executive/customer denial,
navigation, audit and GET-only/cache controls. All three affected Python files compiled; template block nesting checks passed
for both templates. Isolated execution of actual projection code with stubbed
identity and settings passed for 17 allowlisted flags, exact boolean states,
six ineligible identity states and minimized output. These are not Django ORM,
HTTP, browser or runtime security tests; no checkout or Django runtime here. No schema changes. Use isolated local settings:
```
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw16_controls apps.internal_ops.test_iw16_priorities apps.internal_ops.test_module_access apps.internal_ops.tests_sidebar --settings=config.settings_test --noinput
```
Existing full approval, employee, IW13, audit and cross-module security
regression suites remain required at final acceptance. No production capacity
claim; governance projection adds one fresh identity lookup only on its
authorized path and reads a fixed number of settings, not domain records.
Next: local acceptance, owner review, Batch D authorization.

## Owner acceptance
Owner reported 35/35 targeted local tests passing in 29.779s and authorized
Batch D. Exact local SHA, backend and command output beyond test summary were
not supplied. Browser and final CI acceptance remain outstanding.
