# SS1.K — Integration and release decision

**Hold for full-project validation and authorized CI.** Base under review is SS1.J.3.3 at `0d34929dafb484f2d3a6f75e4a39cd4a0238ff2f`. At review it contained dev `44570c9e5` and was 31 commits ahead. This batch changes regression tests and handover only. It grants no merge, activation, deployment or CI approval.

## What the evidence establishes

- The Android self-chat capture shows Editorial Square with photographer branding and a repeated watermark. The clickable URL appears in the same message. The subsequent phone capture shows the correct restricted Sunset Test landing page. Neither a separate recipient nor the full client gallery was demonstrated. The exact build and app versions are unconfirmed.
- WhatsApp showed a compact link thumbnail. Facebook composer and debugger displayed the title and cover. Messenger displayed a domain only. Record Messenger rich preview as unresolved. Instagram DM, LinkedIn and iMessage were deferred. Do not advertise equivalent rendering across these destinations.
- Isolated PostgreSQL and Chromium exercise the actual SS1 code with substitute project models, routes, a seeded billing fixture, local media and simulated native share targets. Both eight-module runs passed 148 tests, including the final run with the SS1 migrations enabled (71.274 seconds). The 18 card downloads cover Editorial, Classic and Cinema × Square and Story × 320, 390 and 1440 CSS pixels. They check filename, JPEG format, size, visible fixture pixels, template color and absent EXIF. This is functional evidence, not production latency or physical device coverage.
- Migration rehearsal applied 0001–0003, reversed them to zero and reapplied them on disposable PostgreSQL with substitute dependencies. No SS1 model drift detected there. Never reverse these migrations on a populated installation as a routine rollback.
- Release checks include canonical and short preview parity, active policy and version checks after revocation, independent photo quota enforcement and cancellation, namespace isolation and 100-item reconciliation pages. The HTML query test permits two SELECTs plus the test transaction savepoint and release, with no cover reads. The 600,000-byte ceiling applies to generated Open Graph JPEGs, not downloaded cards.

## Required full-project checks

Use the SS1 checkout, the project virtual environment and an isolated test database. Confirm HEAD and any local edits first. Keep test logs private. The commands below do not request remote CI.

```text
git branch --show-current
git rev-parse HEAD
git status --short
python manage.py check --settings=config.settings_test
python manage.py makemigrations social_previews --check --dry-run --settings=config.settings_test
python manage.py test apps.social_previews.tests apps.social_previews.test_ss1_stage apps.social_previews.ss1_settings_browser apps.galleries.test_ss1_exports apps.galleries.test_ss1_policy apps.galleries.ss1_ui_browser apps.galleries.test_ss1_links apps.galleries.ss1_share_browser --settings=config.settings_test --noinput
python manage.py test apps.galleries.tests.ClientSharePermissionTests apps.galleries.tests.ClientPermissionMatrixTests apps.galleries.tests.ClientGalleryDesignInteractionContractTests apps.galleries.tests.PrivateGalleryAuthenticationTests --settings=config.settings_test --noinput
```

Record commit, results, failures and skips. The second group needs actual account, access, analytics, gallery templates and middleware integration. Confirm old long URLs, old QR codes and new case-sensitive /g/ links reach the same access gate. Verify password, anonymous, invited and revoked cases. Check the actual worker and private storage on approved test data, including one replacement cover and one revocation. Confirm the prior image URL stops serving immediately and the original remains intact. Use [the acceptance protocol](SS1-I-acceptance.md) for device and cache evidence. Stop temporary tunnel and device processes after testing.

## Deployment plan for later approval

1. Recheck dev ancestry, the release diff and required branch gates. Require explicit approval to run CI, merge and deploy. Keep the independent Commerce branch out of the release. Record the previous application and worker revisions, configuration and recoverable database backup.
2. Review the migration plan on the release target. New tables hold preview receipts and per-gallery preferences. Migration 0003 adds the social watermark JSON field. Apply through 0003 before serving new code. Confirm the web process, worker and scheduler use the same schema, storage namespace and public origin. Publish version-matched static assets.
3. Set flags explicitly during rollout. SOCIAL_PREVIEWS_ENABLED defaults to false. SOCIAL_PHOTO_EXPORTS_ENABLED defaults to **true**. Set both false for a dark rollout. Keep DJANGO_PUBLIC_BASE_URL on the intended HTTPS origin without any path or query. Verify production storage isolation, private media access, DEBUG off and absence of SS1_SITE_FIXTURE and tunnel settings. Never run the device gateway on production.
4. Confirm Celery consumes the media queue when CELERY_DEDICATED_QUEUES_ENABLED is on, otherwise the default queue. Verify Beat owns the six-hour reconciliation schedule once. Enable previews only after authorization and worker checks. Reconciliation may process all eligible public galleries. Review capacity before activation. Enable photo exports separately after authorization, quota and audit checks.
5. Check long and short links, public titles, generic restricted metadata, photo permissions and the stable gallery landing page. Monitor response errors and latency, worker retries, queue backlog, B2 reads and writes, duplicate receipts, orphan cleanup and quota discrepancies. Stop rollout on access leakage, stale delivery after revocation, incorrect quota use or repeated worker failures.

## Rollback

Disable the affected flags across web, workers and Beat, restart the affected processes and verify existing preview URLs and file exports return 404. Disabling previews stops rendition delivery and generation, including scheduled cleanup. It does not remove published copies from clients or third-party caches, disable URLs or suppress every public gallery title. Revoke gallery sharing or restrict visibility if content must be withdrawn. For application regressions restore the previous matched application, assets and worker release. Keep tables, receipts, preferences and original media intact. Check existing long links and account for short links if rolling back to a build predating their route. Reconcile orphaned objects under a reviewed recovery plan.
