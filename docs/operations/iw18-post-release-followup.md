# IW18 post-release operational follow-up

## Scope and evidence

Production was released at `043c1b6caf6edf296076a02f6fd357e4e5bb2f72`.
This follow-up is based on dev `28a79a0f587bc94564c77d5a84d935b48a1be0f0`.
The December 21 logs show an All Galleries POST with HTTP 499 followed by
repeated 403 responses from the authorized-gallery count guard. This is
consistent with a completed database deletion followed by a timed-out
synchronous storage cleanup, but the first request's commit is not proven.
Explicit studio routes subsequently returned redirects.

The bulk endpoint now commits the existing storage deletion ledger and
dispatches cleanup after commit. Beat's existing hourly reconciler remains
the durable retry path. Owner retries of fully removed selections require
tenant-matched ledger evidence; missing IDs without evidence, foreign and
mixed selections and unauthorized member requests remain denied. Empty
galleries without storage deletion evidence do not receive the retry
acknowledgement. No access controls are disabled. This change is scoped
to All Galleries; direct detail and archive deletion, cover object cleanup,
old orphaned objects and races with in-flight derivative tasks need separate
qualification. Storage deletion is eventual, not guaranteed by an HTTP redirect.

## Internal data availability

The observed Photographer Directory renders live accounts, while all four
population cards are unavailable. The page reads CustomerCommandSnapshot,
not request-time counts. Prior code provided explicit refresh commands but
no recurring population or segment schedule.

After validating the branch in dev, set `IW6_CUSTOMER_SNAPSHOT_ENABLED=1`
in the **dev** environment for the general Celery worker and Beat. Default
is off, so deployment alone does not enable background aggregation. Run
`python manage.py refresh_customer_command` and
`python manage.py refresh_customer_segments` once in the intended
environment with its settings loaded; then verify measured population and
segment data, and verify a later scheduled refresh (15-minute cadence).
No live provider calls, new credentials or request-time aggregate queries
are introduced by these tasks.

Other data availability contracts are independent:

- IW5 executive intelligence: `IW5_AGGREGATION_ENABLED`, 15-minute capture.
- IW10 worker observation: `IW10_WORKER_OBSERVATION_ENABLED`.
- IW11 monitoring: `IW11_MONITORING_ENABLED`, optional distinct source flags
  and `IW11_RELIABILITY_ENABLED`. Some evidence requires real provider or
  independent source configuration; no fabricated observations.
- IW10 B2 inventory: explicit `collect_storage_inventory` command with
  separate listing-only credentials; no automatic scheduling.
- IW14 event capture and event processing are deliberately disabled in
  current settings. IW15 scheduled report execution is isolated-test only.
  Do not activate these simply to fill cards or invent historical events.

Check whether Beat and the general worker are running, whether the flags
are configured and whether snapshots have timestamps. Missing evidence
must remain unavailable; compare every surface with its source contract.
The current production values, all affected internal pages, and production
deletion queue state have not been independently verified.

## Validation

Use the configured isolated test database:
```powershell
python manage.py test apps.galleries.test_bulk_gallery_storage_deletion apps.internal_ops.test_customer_snapshot_schedule --settings=config.settings_test --noinput
```

Run required CI and review studio isolation/authorization suites before
merging into dev. Before any main release, reconcile the production-only
IW18 release commits with dev, validate pending storage deletion recovery
and verify actual customer cards/segment snapshots with authorized users.
No production changes or merge are part of this follow-up.
