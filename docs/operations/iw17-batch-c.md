# IW17 Batch C — Production-like workload and capacity validation

2026-12-18. Owner approved B and requested consolidated C. Verified dev
`597c5a004863c7c5b145f2a07c244c3d92b4cec7`, feature parent
`f3049757b80931dc0563976bc3fd541f471fd7ff`, no open IW17 PR. Continue
`feature/iw17-enterprise-security-performance-validation`. No deployment,
production activation, provider call, CI dispatch, PR, schema, runtime policy
or configuration change. Existing performance and security gates unchanged.

## C.1–C.10 implementation and acceptance map

| Subtask | Implemented/reused | Evidence required |
| --- | --- | --- |
| C.1 Synthetic enterprise dataset | Extract B's unchanged seed/actor methods into reusable mixin; 1,000 mixed workspaces smoke / 10,000 extended, each with related gallery, AI quota, subscription, support, approvals, alerts, automation/email histories, security and report metadata. | Actual counts asserted by reused B fixture; deeper historical domain fixtures remain required. |
| C.2 Traffic model | All 26 B admin reads, six extra weighted admin reads, six scoped support reads, three expected 403s, one idempotent report admission per pass (42 operations). Independent sessions per worker/role, deterministic rotation. | Per-role and per-route results; assumed mix, not real traffic telemetry. |
| C.3 Baseline | One closed-loop user on real loopback HTTP WSGI server; full response timing, expected status and no-store for successful reads. B serial query budgets remain independent gates. | Baseline latency and throughput; repeat comparable runs. |
| C.4 Sustained load | Four users in smoke; eight for 120 seconds extended subject to request cap and headroom. | Stable throughput, p95/p99 and DB connection evidence. |
| C.5 Peak load | Eight users smoke; 16 for 60 seconds extended. | No unauthorized exposure, unexpected errors or stalled requests; peak latency and resource measurements. |
| C.6 Saturation | Bounded 12/32-user probe; preflight ordinary PostgreSQL connection slots, sample every 250ms during load and stop on <4 free slots, unexpected status or sufficiently sampled inherited latency budget breach. | Last measured stage and first limiting factor; never deliberately exhaust shared connections. |
| C.7 Concurrent workflow | Report-admission service calls share one token per stage, assert one persisted row and one audit event across successful calls; no external work. Reuse existing IW14/IW15/IW16 true lock-race gates for claims, fencing, strategy and recovery. | Idempotency and explicit concurrency suite results. |
| C.8 Degradation/recovery | Stop further escalation on unexpected error, headroom or diagnostic budget breach; always attempt two-user recovery; aggregate status and latency, no silent redirects. | Confirm read/recovery response and compare to baseline. Actual dependency outage injection belongs to D. |
| C.9 Endurance | Repeated bounded four-user smoke; extended eight-user up to 900 seconds, sampled aggregate connection usage, process CPU and lifetime RSS high-water where available. | Actual duration, request-cap termination, connection recovery; longer staging soak remains open. |
| C.10 Capacity envelope | Stage-level and per-operation sanitized JSON, expected denial separate from failure, sample sufficiency, throughput, sampled headroom & RSS. Document safe direct/pool/worker scaling model below. | Owner-reviewed observed envelope, separately provisioned staging topology and metrics; no production user/throughput certification. |

## Run profiles

Use the exact candidate checkout, dedicated local PostgreSQL cluster with no
other workloads, `config.settings_test` and existing local test credentials.
Never reuse production URLs, customer data, tokens, brokers, workers, provider
credentials, or a shared live database. The fixture guard requires PostgreSQL
loopback and a disposable test_ database plus isolated settings marker.
HTTP uses only Python direct loopback connections to Django's LiveServer;
no arbitrary URL, redirect following or system proxy, 15-second socket timeout,
4 MiB response cap. Test-only SSL redirect disabled for that loopback server,
normal application policies unchanged. No browser static assets, external
network, real Redis/Celery, or provider activity. Test service admission is
not HTTP; expected_status 0 identifies this metric (one synthetic service call).
Two authenticated roles are used; per-worker independent sessions do not model
distinct tenant organizations or unique users. Expected 403s remain required.

| Stage | Smoke (workers × full passes) | Extended (workers × target duration) |
| --- | --- | --- |
| Baseline | 1 × 2 | 1 × 30s |
| Sustained | 4 × 1 | 8 × 120s |
| Peak | 8 × 1 | 16 × 60s |
| Saturation probe | 12 × 1 | 32 × 30s |
| Recovery | 2 × 2 | 2 × 30s |
| Endurance | 4 × 3 | 8 × 900s |

Each extended worker is capped at 500 passes; duration and completed work
are reported. The smoke profiles use fixed counts; total if all six complete is
1,764 attempts (42 per pass, including 42 service admissions), not a duration
or an enterprise load guarantee. Run stages sequentially; only in-flight
work drains on stop. Recovery is still attempted after a stop. Unrun stages
are reported, not evidence; unexpected outcomes, idempotency violation,
insufficient smoke/recovery headroom or incomplete fixed smoke stages fail
the test. A sufficiently sampled B latency threshold breach is a saturation
signal, not permission to change B's existing gate; the higher stages and
endurance may then be unrun, and an otherwise OK test is not full capacity
acceptance. Recovery measurements must be independently reviewed. No threshold
relaxation, no artificial failure if the highest load is safely declined on
extended profile. Full extended profile requires explicit environment opt-in.

```
git rev-parse HEAD
python manage.py test apps.internal_ops.test_iw17_workload apps.internal_ops.test_iw17_performance_metrics --settings=config.settings_test --noinput
python manage.py test apps.internal_ops.iw17_capacity_acceptance --settings=config.settings_test --noinput > iw17-capacity-smoke.log 2>&1
python manage.py test apps.internal_ops.iw14_concurrency_acceptance apps.internal_ops.iw15_concurrency_acceptance apps.internal_ops.iw16_concurrency_acceptance --settings=config.settings_test --noinput
```

After smoke review, optional extended on a dedicated test cluster with
adequate ordinary slots (Windows CMD; PowerShell/Bash use equivalent env syntax):

```
set IW17_CAPACITY_PROFILE=extended
python manage.py test apps.internal_ops.iw17_capacity_acceptance --settings=config.settings_test --noinput > iw17-capacity-extended.log 2>&1
set IW17_CAPACITY_PROFILE=
```

Do not run the resource-heavy extended test through discretionary CI. Normal
full suite discovers the pure workload tests, not the explicit load driver.
Existing B benchmark, scale, and independent race gates remain mandatory at G.

## Evidence / interpretation

IW17_CAPACITY_ENV records profile, synthetic population, platform/backend,
operation count and starting aggregate DB connections. IW17_CAPACITY_STAGE
reports actual elapsed time, duration reached, processed attempts, expected
outcomes/s and HTTP-only expected outcomes/s, HTTP 200 and expected 403 counts,
unexpected outcomes by fixed category, per route samples and p50 median /
p95/p99 nearest-rank / max for expected outcomes (errors separate), stage CPU,
resource counters, connection samples, before/sampled peak/after counts and
minimum ordinary free slots. No bodies, cookies, tokens, SQL, account IDs or
exception messages in evidence. Diagnostic B budget comparisons require at
least 20 expected observations per operation. Insufficient coverage is not
a pass, even if overall test is OK. Reported p99 from small samples is unstable.
A stage may finish early on cap or stop; duration_reached is elapsed incl. drain.
Throughput is closed-loop observed completions/s, not an offered arrival rate,
not separately provisioned client/server capacity, and not a latency SLO for
production. Because client, Django and database monitoring share the Python
process, process CPU and RSS include driver overhead (RSS lifetime high-water,
not instantaneous delta, unavailable on Windows with stdlib resource).
Connection counts are sampled, not exact peak; no raw session information.
B query timings/plans are unchanged and measured separately. Warm-only
comparisons do not establish cold-cache or Redis efficiency.

## Capacity planning gate (not a production recommendation)

Use verified limits from an isolated deployment-like environment, including
provider reservations. For direct PostgreSQL, conservative connection demand
= web replica count × web process count × DB-using threads per process +
worker replica count × maximum DB-using worker concurrency + scheduler,
monitoring, maintenance, migration and rollback/restart overlap. Count actual
Celery pool behavior and independent DB aliases; persistent connections can
outlive a request. Keep additional operational reserve; compare demand to
ordinary slots = max_connections minus superuser/provider reserved slots minus
other client demand. Do not assume one connection per end user. With a pooler,
bound server connections across pools/databases/roles plus bypass and restart
overlap; separately measure application client connections, pool wait and
transaction-mode compatibility. Never tune connection limits from this harness.
Preflight assumes at most one client backend per outstanding operation and
keeps four ordinary free slots; it is a local safety rule, not a production
pool size. Stop at evidence of saturation rather than oversubscribing.

Record stage-by-stage measured concurrency, attempted/expected/failed
throughput, p95/p99 per scenario, saturation signals, recovery, and whether
each stage met its duration/sample coverage. The envelope is the highest
actually measured stage satisfying the selected criteria, not the highest
configured worker count. For real capacity approval, use isolated release-like
Gunicorn/worker/cache/pool topology with separate load-generator host, test
provider substitutes, known resources, and restore rehearsal. Collect per-host
CPU/RSS, disk and DB locks/waits, pool wait, Redis hit/evictions/memory, Celery
backlog/age/worker throughput and cold/warm measurements; compare web versus
worker contention, rolling restart overlap. Suggested controlled staging
progression after safety sizing: 5–10 smoke, 25 baseline 15m, 50 moderate
30m, 100 sustained 60m, 250 peak 15m, 500+ ramp only with verified headroom,
4h soak. These are proposed test targets, not verified capacity or automatic
authorization to generate load. Failover/recovery and independent monitoring
remain D/E; release infrastructure and production activation remain IW18.
No runtime tuning until measured bottlenecks establish a specific change.

## Actual implementation validation

Shared B fixture extraction only; B measurement and assertions retained.
Python compilation and 12/12 pure tests passed in scratch (six new workload and six existing
Batch B measurement tests, 0.003s). Full checkout, Django and PostgreSQL
unavailable in scratch, so actual live HTTP/database capacity, concurrency
regression and extended results are pending local owner execution. No
production capacity claim. Freeze discretionary CI; no merge or activation.
Review smoke log and exact checkout SHA before accepting C or proceeding to D.
