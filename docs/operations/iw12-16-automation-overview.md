# IW12.16 — Premium Automation Command Center

The Automation Center root now opens Overview. Earlier job URLs containing a status, record ID or cursor retain their job-list behavior. The existing job, workflow, findings, support, financial and trends tabs and email routes remain available. No new schema, providers or recovery mutation routes are introduced.

## Operational contracts

- Health prioritizes recorded terminal failures, blocked operations, failed reconciliation and stale execution claims. Delays and known active findings indicate degradation. Healthy requires fresh recorded worker outcomes and recent configured discovery coverage for the monitored domains. Unavailable coverage is visible, including disabled invoice discovery. Traversal evidence does not prove every obligation is complete.
- The execution KPIs combine distinct platform job and workflow execution records. They exclude support events and email deliveries. Failed excludes legacy ambiguous workflow outcomes, which have their own count. Pending, retry and running are current stock; overdue uses the existing 15-minute eligibility definition.
- The trend shows successful and failed *ended attempts* across the previous seven closed UTC days. All ended attempts, including retry and interrupted outcomes, contribute to the weighted rate denominator. Each daily combined point requires all six matching same-publication snapshot components; absent, inconsistent or mixed-run components yield a gap. Stale observations are labeled. No live historical aggregation or historical backfill occurs on GET.
- Findings show at most six prioritized active persisted records. Links filter the existing actionable findings workspace by identifier; a resolved record remains reviewable. Recent failures and audited recovery actions are bounded to five each over seven days. Raw errors, audit reasons, metadata, message content, recipients and provider identities are excluded.
- Financial health on Overview refers to the recorded invoice email obligation findings and discovery coverage; the existing Financial tab retains full financial activity. Email Operations remains the provider-evidence and recovery surface. Both automation and email access remain explicitly restricted to superusers by the current capability policy.

## Acceptance

The overview's isolated Django rendering and combined rate/gap logic were checked with synthetic inputs. Chromium layout and keyboard disclosure checks cover populated and empty states at 1440, 1024, 768, 390 and 320 px using the shared workspace styles. The full Django application regression and authenticated Chromium pass are included in the existing CI gates.

    python manage.py test apps.internal_ops.test_iw12_workspace apps.internal_ops.test_iw12_operational_intelligence --settings=config.settings_test --noinput
    python manage.py test apps.internal_ops.iw12_workspace_browser_acceptance --settings=config.settings_test --noinput

The 90-day full email report caveat in Batch F remains unchanged. No production deployment or merge.
