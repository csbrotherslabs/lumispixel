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
acknowledgement. No access controls are disabled. The All Galleries, gallery detail and
archived permanent-delete paths now share durable cleanup. Individual and
bulk photo deletion paths also persist cleanup intent and dispatch after
commit, with gallery/photo rows locked and counters updated consistently. Archive deletion
retains its existing financial-history branch. Gallery-specific cover
thumbnail and preview keys are queued with strict namespace and gallery
identity checks; shared uploaded cover originals are intentionally excluded.
A full successful 200-object batch queues the next bounded batch. Failed
objects use the existing periodic retry. Derivative tasks rearm only their
deterministic variant cleanup records if a gallery or individual photo
was deleted during generation and the object no longer has a live reference. A worker crash before reconciliation, pre-existing orphaned
objects, cover replacement history and shared cover originals still require
separate audit/recovery. Storage deletion is eventual, not guaranteed by an
HTTP redirect or by an object version delete marker.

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

Operator-reported evidence, 2026-12-21: production Beat was absent; a single
systemd scheduler was installed and enabled. 18 observed recurring tasks
were received and succeeded. The explicit customer population and segment
commands completed, and the Photographer Directory displayed four
workspaces, four individual, zero studio and zero incomplete onboarding.
The production collector flags were false before subsequent review. In
dev, the five recommended flags below were confirmed true and all eight
expected schedules registered, a worker replied to ping, snapshots refreshed,
and six targeted tasks were queued. Dispatch is not proof of execution.
The remaining internal pages and production deletion queue are unverified.

Recommended dev configuration (review before production activation):
```dotenv
IW5_AGGREGATION_ENABLED=1
IW6_CUSTOMER_SNAPSHOT_ENABLED=1
IW10_WORKER_OBSERVATION_ENABLED=1
IW11_MONITORING_ENABLED=1
IW11_RELIABILITY_ENABLED=1
```

IW14 capture and processing additionally enforce isolated-test admission
at the service layer, and IW15 reporting execution is likewise gated.
A production activation requires separate producer/policy approval and
a reviewed implementation; changing flags alone is insufficient. Missing
evidence must remain unavailable, not silently become zero.

## Validation

Use the configured isolated test database:
```powershell
python manage.py test apps.galleries.test_bulk_gallery_storage_deletion apps.galleries.test_storage_cleanup apps.internal_ops.test_customer_snapshot_schedule --settings=config.settings_test --noinput
```

Run required CI and review studio isolation/authorization suites before
merging into dev. Before any main release, reconcile the production-only
IW18 release commits with dev, validate pending storage deletion recovery
and verify actual customer cards/segment snapshots with authorized users.
No production code change or merge is part of this feature branch; the operator's earlier production scheduler installation and snapshot refresh are recorded above.

## Final local regression evidence and CI authorization

Owner-reported isolated Django suite at implementation commit
`398357ccd0c7a72668383b2c2be9c1f7aba1fd68`: 21 tests completed in 15.951s,
result OK, test database destroyed. The final evidence commit changes only
this runbook; it triggers required PR CI with owner approval. Production
smoke testing remains outstanding. No merge or deployment authorization
was given with the final CI request.
