# IW10 Batch B — processing operations

Gallery AI, face and semantic indexing retain independent source jobs and credit
accounting. New ProcessingAttempt records are attached by cascade-deleting FK to
exactly one source. Attempt sequence is source-local; interrupted/superseded
attempts never receive a fabricated finish timestamp. No historical backfill.
Gallery attempts observe the existing save lifecycle; direct bulk status changes
are not reconstructed. Face stale recovery marks interrupted attempts. Semantic
claims now fence final writes and failures, allow redelivered claims to supersede old claims without stale publication.
Concurrent duplicate inference may consume compute; suppressing redelivery without
a durable recovery scheduler would strand jobs after worker loss. Existing consent checks and purges remain.
External cancellation can leave an unclosed observation; the read view labels
a non-running source explicitly and does not manufacture duration.

Workers: opt-in IW10_WORKER_OBSERVATION_ENABLED (default false). Existing Celery
beat may collect one aggregate sample every 120 seconds with a one-second reply
window and at most 100 replies; task time limits 10/15s. Only counts of valid
responders and configured default/visual queue subscriptions are stored.
No response is unavailable, not down; samples older than 300 seconds are stale.
This is neither total fleet inventory nor Redis message depth. No inspect
requests from HTTP, no task payloads, hostnames, credentials, vectors or images.
No worker retry, purge or provider mutation is available from the dashboard.

Overview retains Batch A gallery previews and adds separate retained stock
counts. Jobs, exceptions and attempts have allowlisted pipeline filters and
bounded keyset pages. Exceptions are heuristic, not automated recovery.
Attempt records display a seven-day window; no historical aggregates yet.
No payment or infrastructure activation. Apply migrations to local test/dev
only as authorized. PostgreSQL/Chromium CI and local focused acceptance required.
