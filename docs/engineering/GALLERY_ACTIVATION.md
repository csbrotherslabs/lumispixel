# Gallery activation and rollback

This supersedes the earlier all-off ordinary **local** default. Production remains locked off. The runtime reads the configuration at process startup. No data migration, owner backfill or administrative override is introduced.

## Ownership and request review on the existing development pool

With config.settings, DEBUG true and the dev environment, the named lumispixel-dev-pool PostgreSQL database can enable ownership, deletion requests and content removal review independently of media storage. Existing database checks still apply, including TLS, approved options, no production database labels and no routing overrides. This assumes the configured development pool is dedicated to development. No B2 changes or storage registration are required for nomination or review. An explicit off override disables it.

After restart, run `python manage.py diagnose_gallery_access`. With no explicit stage expect ownership, deletion_requests and asset_removal true and execution false. Storage issues labeled permanent_execution do not prevent review. Permanent execution remains off even if storage checks pass.

Registered owners start requests. The independent photographer sees retention in Client Access. After unanimous approval, open Manage for the requesting owner to set or extend the date or decline. A retention change cannot authorize execution. Existing restrictions for invalid selections, dates, schedules, eligibility and stale consent still apply.

## Windows development with separate remote PostgreSQL and B2

Use the ordinary config.settings profile. Only register dedicated development resources verified independently of production. Registration compares configuration identities, not live infrastructure. Never point a development pool, DNS alias or storage proxy at production. Use development-only credentials and keep web, workers and cleanup tasks on matching resources. Restart all of them after changing settings.

Run the following once from your development checkout. The first command should report development_pin_missing as the only blocker. If other reasons appear, resolve the configuration before proceeding. Do not rename production resources or disable TLS to pass a check.

```cmd
python manage.py diagnose_gallery_access
python manage.py diagnose_gallery_access --pin-development
python manage.py diagnose_gallery_access
python manage.py check_gallery_governance --strict
```

Require normal settings, debug on, dev storage, PostgreSQL with TLS, no routing overrides, separate development B2 gallery, site and private buckets with a dev or development name segment, and HTTPS storage. The supported pooled configuration includes prepare_threshold=None. Registration writes one SHA-256 fingerprint under the current user's .lumispixel/gallery-development.sha256. The input includes the direct and effective database identities, endpoint, region and bucket names. Passwords and keys are excluded. No live services are contacted by the fingerprint calculation. Registration refuses an existing file. A different Windows user must register separately. The ordinary local filesystem profile below needs no registration.

On the next startup with no explicit stage only the first three capabilities should be on. Execution stays off. Check the strict preflight before running the server on 127.0.0.1. Verify ownership and deletion only with disposable media. The off override takes precedence. To revoke registration stop affected processes, remove the fingerprint and restart. Use the off override to disable all governance features on the named development pool. Independently verify any changed targets before registering again. Never register production.

## Normal Windows development with local storage

Use the existing local environment with the ordinary settings module. No UAT variables are needed. For full local access leave LUMISPIXEL_GALLERY_STAGE unset in both the process and local .env. An explicit stage limits access. Check the effective flags before using the workspace.

```cmd
python manage.py check_gallery_governance --strict --settings=config.settings
python manage.py runserver 127.0.0.1:8000 --settings=config.settings
```

Expect ownership and both request flags true, execution false and no preflight blockers. The unregistered local filesystem default requires DEBUG, dev media, local gallery and user upload storage, PostgreSQL on localhost, 127.0.0.1 or ::1, database lumispixel_local, and no libpq routing overrides or unexpected connection options. Keep the server bound to loopback. A database name or host alone does not prove isolation. Verify the configured local service and avoid tunnels to shared databases. Do not relax checks for a mismatched profile.

Open Client Access on a local test gallery as its photographer. Expand Manage for an eligible sent or accepted invitation. Verify nomination requires the client's acceptance, an existing owner has Review ownership, and unsent or disabled invitations cannot be nominated. Verify transfer acceptance, all-owner consent, stale approval rejection and independent photographer review for both photo removal and gallery deletion. Check that indefinite or unexpired retention blocks execution and required name and acknowledgment checks cannot be skipped. Verify audit history and confirm no media cleanup was started by review. Use synthetic accounts only. For an off rehearsal set `LUMISPIXEL_GALLERY_STAGE=off` and restart. Verify a stale nomination POST is refused, reload the page and check that existing owners remain. Restore the local default by removing the override and restarting.

## Release policy

LUMISPIXEL_GALLERY_STAGE is the only ordinary rollout input. Valid values are case-sensitive. An invalid value stops startup. Requests above the code ceiling resolve to all off. Raw GALLERY_*_ENABLED environment values do not grant privileges.

| Stage | Ownership | Deletion requests | Asset removal review | Permanent execution |
| --- | --- | --- | --- | --- |
| Unset on verified local development | On | On | On | Off |
| off | Off | Off | Off | Off |
| ownership | On | Off | Off | Off |
| requests | On | On | Off | Off |
| review | On | On | On | Off |

Ordinary settings always disable execution, including on previously registered targets. The isolated UAT deletion rehearsal is separate. Nonmatching profiles stay off. Production defaults to off and PRODUCTION_CEILING is off. A future rollout requires separately reviewed code raising that ceiling, an approved environment stage and a restart. No explicit stage authorizes permanent execution. Keep the existing purpose-built isolated test and UAT profiles separate.

## Deploy with production disabled

1. Confirm the approved revision, reviewed migration plan and backup. Use config.settings, DEBUG false and the normal production storage and database configuration. Leave LUMISPIXEL_GALLERY_STAGE unset or set it to off. Never deploy UAT settings, overrides or test credentials.
2. Run these checks with the staged release and actual service configuration before routing traffic. Use a migrated database. Stop on blockers, a nonzero exit, or any true flag. The strict command checks consistency and ledger state, so verify the four flag values independently.

```sh
python manage.py check --deploy --settings=config.settings
python manage.py check_gallery_governance --strict --settings=config.settings
```

3. Restart web workers, task workers and schedulers with the same configuration. Verify each replica reports four false values. Check that gallery access still works, ownership controls are unavailable, and no new deletion or removal mutations are accepted. Monitor access errors and cleanup backlog. Do not perform destructive production tests.
4. Before any future increase run the activation tests, PostgreSQL governance suites, browser acceptance, and isolated off/on/off stale-form tests. Require explicit release approval. Confirm consent, tenant isolation, retention, photographer authorization and cleanup preflight. An enabled flag never substitutes for a domain check.

## Rollback

Drain affected traffic if a mixed deployment could accept mutations. Set LUMISPIXEL_GALLERY_STAGE=off in the service environment, restart all process types and repeat the checks on every instance before returning traffic. If code rollback is necessary use the previously verified disabled release and its compatible configuration. Preserve owners, invitations, audit entries and queued work. Disabling does not cancel committed jobs or reverse deletion. Reconcile outstanding requests and cleanup with operations. Never delete ledger rows or restore data as part of a flag change.

## Diagnose unavailable ownership

Run `python manage.py diagnose_gallery_access` in the server's environment using the same settings argument, if any. This reports effective flags and failed local criteria without reading database records. A separate profile uses its own gates. An explicit off override can come from the process environment or .env. If all checks pass but the page still says ownership is disabled, verify the process serving the browser port, restart it from the same checkout and check the settings module. Do not rename a database, redirect media or remove routing protection to force activation. The diagnostic does not replace the strict ledger preflight.
