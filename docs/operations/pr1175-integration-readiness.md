# PR 1175 integration readiness (IR1–IR6)

**Status: implementation under review. No merge, release or external provider activation authorized.**

Base revision: `5e342dc21fd17eb51504d7e419c1fb7f700b7dab`. The upstream branch
includes website publishing, verified reviews, booking and contract payment terms,
invoices, automation, durable email and Brevo, gallery media isolation and performance,
and Cloudflare Worker updates. The 16 migrations are automation 0001, clients
0025–0029, dashboard 0008, marketplace 0001–0002 and notifications 0005–0011.

## Acceptance gates
- PostgreSQL 18 and explicit SQLite CI, Chromium browser journeys, visual-search
  concurrency, semantic integration, email architecture and both Worker suites.
  Retain the historical PostgreSQL check name for branch protection compatibility.
- Website publication regression, owner isolation, immutable draft/published
  separation and asset retention. Test concurrent requests on PostgreSQL.
- Production configuration must include an externally generated, shared Fernet
  key ring. Never derive it from the Django secret or log its values. Enable Brevo
  only with an authenticated webhook, credentials and explicit production opt-in.
- Historical migration rehearsal: use the exact baseline in an isolated database;
  capture synthetic snapshot, take a pre-upgrade dump, restore to a different
  disposable database, compare baseline, migrate, compare all 1,085 records and
  validate the 138-migration target. Do not use live customer data or credentials.
- The operations CI also restores a fully migrated database into a separate
  database and runs the restore verifier. Staging restore on a representative
  sanitized dataset and recovery timing remain separate release gates.

## Irreversible migration cutover
1. Freeze writes and stop Beat. Drain all old web, Celery and email processes;
   record aggregate pending/retry/sending/uncertain delivery counts and job health.
   Resolve ambiguous provider delivery before attempting replacements.
2. Verify the pre-upgrade backup in an isolated restoration. Record encrypted
   backup location, checksum, restore evidence and approval; restrict access and
   retention because the backup may contain old plaintext credentials.
3. Provision the shared key ring, routing, provider credentials and approved
   historical reconciliation timestamp. Retain old encryption keys until no
   pending ciphertext needs them. Validate configuration without sending email.
4. In the release checkout set LUMISPIXEL_RELEASE_BACKUP_REF,
   LUMISPIXEL_RELEASE_WORKERS_DRAINED=yes and LUMISPIXEL_RELEASE_APPROVED_SHA.
   These are operator attestations, not proof the external actions occurred.
   Run scripts/release.sh only after approval. Never reverse clients 0027 or
   notifications 0008 to undo data transformations. Legacy email payloads are
   deliberately redacted and unsent/in-flight records quarantined.
5. Verify migration results, start only compatible workers, check queues and
   provider reconciliation, then resume Beat and traffic. Reissue fresh links
   through the relevant domain action after verifying the intended recipient,
   current domain state, expiry and provider outcome; never replay old payloads.
6. If recovery requires pre-upgrade data, halt writes and all workers, restore
   the verified pre-upgrade backup to a fresh instance, reconcile any writes
   since backup and obtain incident approval before directing traffic there.
   Protect the restored legacy tokens; invalidate/reissue as appropriate.
   Reverting source code alone cannot reverse these migrations.

## Worker release sequencing
Both Worker packages must pass npm ci and npm test. Development Worker deployment
is manual, from dev, after integration approval and compatibility testing.
Production deployment remains manual with environment approval. Validate both
application and Worker signed media contracts, namespace isolation and CDN
behavior on synthetic staging objects before changing production traffic.
Site-media Worker release follows its existing controlled procedure; no new
automatic deployment has been added.

## Stacked branches
Validate PR 1175 on its own head first. Do not merge PR 1177 into this branch.
After upstream approval, use an ancestry-preserving merge to dev if repository
policy permits; synchronize PR 1177 with the corrected upstream and retarget
only after upstream integration. Re-run mandatory checks on the resulting
candidate. Do not approve a candidate based on an earlier SHA's green tests.
Record check links, migration/restore evidence, staging acceptance and release
approval in both PRs. Branch protection must be verified by a repository admin.
