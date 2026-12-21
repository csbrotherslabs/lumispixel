# IW16 Batch A — Unified Internal Workspace Integration
2026-12-18. Owner approved IW16.1 and Batch A. Feature
`feature/iw16-enterprise-workspace-integration` from verified dev
`2e8c14dd9b8757fa2ed4da36346d4a94a691b847`. No PR, CI dispatch, merge or
production activation authorized.

## Implementation and contracts
- One immutable presentation registry in internal_ops/navigation.py: 15 modules,
  90 known routes (workspace switcher excluded), explicit access map, existing
  sidebar order, labels, icons and accessible current location. Leadership,
  governance, infrastructure and existing operations shortcuts share the same
  registry. Customers opens the existing overview from both locations; legacy
  directory remains accessible. Empty groups omitted; no placeholder entries.
- Entry-visible dashboard/tickets/employees/approvals/audit now explicitly
  represented rather than a permissive missing-key fallback. No change to
  department grants, record policies, destinations, data or mutation services.
  Registry uses no ORM and excludes unknown or non-boolean grants.
- Existing Customer 360/support/approval target and recovery handoffs retained.
  Subscription detail and governed resource-control detail reuse customer_links
  workspace_link with independent customer+photographer access. Existing
  subscription and approval scope evaluated before link creation; destination
  reauthorizes independently. No linked record action or execution changes.
- Authorized report previews offer a fixed source module destination only when
  available under its independent module access. Link not a report-period
  drilldown, data grant, new source disclosure, export or execution permission.
  No link for unknown report or denied module. No change to preview, privacy,
  artifact, scheduling or recipient contracts.
- Existing sidebar classes, order, controls and accessible names preserved.
  No migration, new dependencies, CSS redesign, provider configuration or
  workflow changes. Broader priorities, governance and UX review remain B–G.

## Acceptance
Static Python compilation: all nine changed/new Python files passed. Template
if/for/block nesting checks: five templates passed. Executed actual registry
with a stub Django reverse function in isolation: 15 module keys, all 90 route
names unique and matching URL source excluding workspace_options; every route
one active module, explicit allow/deny, grouping, all 32 existing reporting
definition mappings, unknown definition denied. This is not Django render,
real URL reversal, HTTP authorization, DB or browser evidence.

New explicit registry tests, department scope and parity checks, billing
handoff and authorized reporting-source integration regressions. Existing
department test now checks canonical customer overview navigation while
retaining original direct-directory authorization requests and negative checks.
No existing security or performance test waived. Run locally against
disposable test DB before approval; verify exact SHA, DB and outputs.

```
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.internal_ops.test_iw16_navigation apps.internal_ops.test_module_access apps.internal_ops.tests_sidebar apps.internal_ops.test_iw5_dashboard apps.internal_ops.test_iw15_workspace apps.internal_ops.test_iw13_workspace apps.internal_ops.test_iw9_commercial_terms --settings=config.settings_test --noinput
```

Use isolated SQLite for quick functional feedback, PostgreSQL for relevant
database contracts. Runtime unavailable in selected scratch environment (no
checkout or Django); tests have not run. Integrated browser validation belongs
to targeted review and final gates. No production actions. CI triggers inspected:
feature ref publication does not trigger the current workflows; leave PR and
remote CI frozen. Next: targeted owner local validation, then Batch B approval.

## Owner local acceptance and test-only correction — 2026-12-18
Owner reported consolidated local run: 67 tests in 52.882s, one failure and
eight errors (eight department/admin subtests in the same navigation test).
All reported errors originated in the new parity test's double-escaped raw
regex, which matches a literal backslash rather than an anchor word boundary.
Use the correct single word-boundary escape and explicitly require nonempty
sidebar and shortcut links before the existing exact-order, uniqueness and
active-location assertions. The existing leadership-order test parsed literal
HTML attribute text, and expected inconsistent escaped/unescaped ampersands.
Decode HTML entities before comparing the same complete semantic label order.
No runtime, route, authorization, template, schema or workflow changes; no
security assertions removed. Re-run the two affected test modules locally
before Batch A approval. The full 67-test result remains failed until corrected
validation is reported. CI frozen; no merge or production activation.

## Owner targeted retest — 2026-12-18
Owner reported corrected module/sidebar rerun: **23/23 passed**, 27.884s.
Verified remote parent `1b01708279ebeb5dae49fe4cf02e6023df72cfc3` and unchanged
base; exact local SHA/backend and detailed outputs not supplied. This resolves
reported navigation assertion failures for the targeted scope. Full original
67-test run was not repeated after the test-only correction. Owner directed
Batch B; full integrated exact-candidate acceptance remains in F/G. No CI or
merge approval.
