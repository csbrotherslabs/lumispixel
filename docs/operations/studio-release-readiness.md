# Studio roles and workspace release — production acceptance

Scope: PR #1177, stacked on #1175. This is a release gate, not deployment authorization. Record the exact integrated SHA, operator, timestamps, commands, results and evidence links. Never include secrets, customer content, backup dumps or biometric data in tickets or CI artifacts.

## 1. Integration and CI

- Review #1175 and its required checks first. Do not bypass branch protections. Resolve #1177 integration conflicts on a feature branch, rerun the full integrated candidate, then retarget to dev only after the upstream changes are integrated.
- Required CI jobs are configured for dev and the stacked publishing base. The legacy required-check name "PostgreSQL 16 first-class test suite" is retained for branch-protection compatibility; the actual database image and version assertion are PostgreSQL 18. Rename that check only with an explicit branch-protection migration.
- Confirm every mandatory check ran on the same integrated PR candidate. CI uses explicit SQLite for the fast lane, PostgreSQL 18 for locking/migrations, and a dedicated Chromium lane.
- Review each skipped test, with name, reason, alternate verification or justified exemption. Local run summary alone is not sufficient:
  ```
  python scripts/report_test_skips.py final_regression_results.txt --require-postgres
  ```
  Do not approve missing or skipped quota/scheduling concurrency and trigger-verification tests. Obtain logs from the CI artifacts. Browser suite must run without skips.
- Record performance of quotas, scheduling locks, reconciliation batches and actual provider calls on representative staging workloads; review transaction duration, connection saturation, deadlocks, p95 latency and worker backlog. Legacy upload admission holds its subscription lock during file persistence; prefer direct multipart for high-volume workloads. Never silently increase quotas or disable locks to improve throughput.

## 2. Isolated upgrade and restore rehearsal

Use a sanitized representative PostgreSQL copy, isolated credentials, dev storage and non-live email. Do not run destructive operations against the live database. Confirm the database identity before commands. Keep assignment reconciliation disabled. Take a provider backup/PITR checkpoint and a secure logical dump; verify a restore to an isolated database using the database backup/restore runbook. On the isolated copy at the proposed release SHA:

```
python manage.py makemigrations --check --dry-run
python manage.py migrate --plan
python manage.py migrate --noinput
python manage.py deployment_preflight
python manage.py audit_tenant_integrity
python manage.py verify_database_restore
python manage.py assignment_recovery_status
```

Preflight checks actual studio schema objects including enabled assignment triggers. Restore verification also checks registered tenant relationships. No automatic repair of foreign relationships is allowed. If the audit returns violations, investigate and approve each repair separately; keep release blocked. CI additionally rehearses reversing dashboard 0016/0017 on a disposable database and dump/restore. Reversing migrations on production after new writes can destroy new evidence or roles; never treat migration reversal as a default rollback.

## 3. Browser acceptance matrix

Run the dedicated Chromium suite on local/staging PostgreSQL with synthetic data:

```
python -m playwright install chromium
```

Windows CMD:

```
set "LUMISPIXEL_RUN_STUDIO_BROWSER_E2E=1"
set "LUMISPIXEL_TEST_SQLITE=False"
python manage.py test apps.dashboard.test_studio_release_browser --settings=config.settings_test --verbosity 2
set "LUMISPIXEL_RUN_STUDIO_BROWSER_E2E="
```

Record actual browser results for owner role create/assign and invitation; manager invitation and authorized assignment; assigned contract photographer; editing work; accountant financial-only access; read-only denial; multi-studio switching and suspended membership. Verify existing browser golden paths, keyboard/focus and narrow viewport behavior. Staging acceptance additionally requires actual login, invitation acceptance, password recovery, client delivery, authorized payments, biometric privacy controls, signed-contract safeguards, upload retry/abort, and notification delivery. Never send staging email to real clients.

## 4. Runtime configuration and release

- Confirm DigitalOcean PostgreSQL version/TLS, migration privileges (trigger creation), backup/PITR and measured restore objectives. Check worker/database connection budgets.
- Validate production settings in the isolated release environment: `python manage.py check --deploy --fail-level WARNING`. Build WhiteNoise manifest in the release checkout, verify media signing, Cloudflare routing, B2 namespace isolation and least-privilege credentials. Verify Redis TLS/CA, Celery worker task registration and Brevo transport/webhook settings without logging secrets.
- Confirm only ONE Beat scheduler. Procfile already includes a Beat process; for a systemd deployment, the provided lumispixel-celery-beat.service is an alternative, not an additional scheduler. Inspect existing processes and service configuration before enabling it. Confirm worker and scheduler are both active on the release version.
- Keep reconciliation disabled for initial rollout. Use a maintenance window or route traffic away and drain incompatible workers. Confirm no active upload/completion or scheduling mutation is interrupted.
- Obtain operator approval, integrated SHA and backup/restore reference. Set LUMISPIXEL_RELEASE_APPROVED_SHA to the exact approved checkout SHA, LUMISPIXEL_RELEASE_BACKUP_REF to the approved backup/restore record identifier (not a credential). Run scripts/release.sh from the approved checkout. It refuses unapproved/mismatched production checkout and runs system, drift, static, migration, schema and tenant-integrity checks. References are attestations; the script cannot verify provider backup or human approval by itself.
- Restart compatible Gunicorn, worker and existing single scheduler using the deployment's process manager. Check /health/live/ and /health/ready/ (200), authenticated owner/member journeys, upload and media access, synthetic email delivery/webhook, worker task receipt and logs. Reopen traffic only after verification.

## 5. Assignment reconciliation cutover

Use an explicitly approved aware ISO-8601 timestamp from the verified deployment (not a guessed historical date). Do not backfill all historical notifications. Keep disabled while inspecting:

```
python manage.py reconcile_professional_assignments --since "$CUTOVER" --studio "$PILOT_STUDIO_ID" --limit 100
python manage.py assignment_recovery_status
```

Inspect counts and cursor results; repeat dry-run as needed. Apply only for an explicitly approved pilot studio with `--apply`; manual and scheduled repair share a fenced database lease. Configure ASSIGNMENT_RECONCILIATION_START and ASSIGNMENT_RECONCILIATION_ENABLED=True only after approval, then restart relevant workers/Beat. The default lease is 32 minutes (global 30-minute hard limit plus 120 seconds); fenced write units prevent stale workers from continuing. Pre-cutover dirty evidence older than seven days is removed in bounded batches; pending post-cutover evidence is not silently expired. Retention for event/notification history requires separate business/privacy approval. Scheduled recovery of existing delivery obligations has a seven-day eligibility window.

```
python manage.py assignment_recovery_status --strict --max-age-seconds 1800
```

Connect this command to existing operational monitoring. Alert for failed/stale successful execution, expired leases, old pending evidence, increasing backlog, and recovery failures. Record initial and subsequent metrics; disable scheduled repair if anomalous notifications appear. Do not clear leases manually while a worker may still hold ownership.

## 6. Rollback and sign-off

- Record previous known-good code SHA, service versions, tested restore backup, measured RPO/RTO and maintenance owner.
- On bad authorization, schema verification failure, data corruption, unexpected notifications, or persistent readiness failure: stop new traffic/affected workers, disable reconciliation, preserve logs and outbox evidence; do not blindly retry or resend.
- Prefer forward-compatible code rollback only if verified against the new schema. Do not run destructive reverse migrations on production data. If restore is necessary, isolate and restore the verified backup/PITR, verify tenant integrity and reconcile post-backup writes, media and email state before accepting traffic. Restore approval is separate.
- Release is approved only after integrated CI is green, all skips are dispositioned, a representative upgrade/restore succeeds, browser and staging checks pass, provider/monitoring checks are recorded and a human approves the merge/deployment. No repository change alone establishes these facts.
