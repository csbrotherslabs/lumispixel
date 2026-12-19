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


## Owner smoke evidence and transport correction (2026-12-18)

Owner reported 12/12 focused tests (0.005s), 6/6 existing IW14/IW15/IW16
concurrency tests (29.129s). Independently parsed the supplied local smoke log:
1/1 explicit test OK (661.805s), PostgreSQL server_version_num 190000,
Win32/Python 3.12.7/LocMemCache, 1,000 seeded workspaces, 42 operations per
pass. Exact local checkout SHA was not supplied; feature HEAD was
`6b852cf4bb1cfe39d43bebd8989e0fab6368f4cb` when reviewing. No raw log committed.

| Stage | Workers | Attempts | HTTP expected completions/s | HTTP 200 | Expected 403 | Unexpected | Peak cluster clients | Min ordinary free slots |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 1 | 84 | 0.445 | 76 | 6 | 0 | 2 | 95 |
| Sustained | 4 | 168 | 1.749 | 152 | 12 | 0 | 4 | 93 |
| Peak | 8 | 336 | 3.440 | 304 | 24 | 0 | 9 | 88 |
| Saturation probe | 12 | 504 | 5.193 | 456 | 36 | 0 | 10 | 87 |
| Recovery | 2 | 168 | 0.887 | 152 | 12 | 0 | 3 | 94 |
| Endurance smoke | 4 | not attempted after stop | — | — | — | — | — | — |

All 1,260 attempted operations attained expected outcomes: 1,140 HTTP 200,
90 intended 403 authorization denials and 30 service admission calls.
The five executed stages proved one report admission row and one audit per
stage; all returned to a one-client backend snapshot. No headroom stop, 100
cluster max, 3 reserved, at most 10 sampled cluster client backends (including
9 current test DB clients). No full-stage latency budget coverage: at 12 users,
24 samples each for Command Center p95 2,645.24ms (400ms budget) and Reporting
p95 2,508.21ms (500ms budget) exceeded existing diagnostic thresholds.
The ramp correctly stopped, performed recovery, and did not attempt endurance.
A successful test exit is not a complete capacity pass.

### C.6.1 — Transport attribution correction

The first run has a nearly constant HTTP delay even with one user: median of
31 per-role HTTP scenario medians 2,247.62ms, smallest scenario median
2,168.21ms, versus direct report admission p95 129.88ms. Even intentional
403s have the same offset; low CPU (4.92s/184.37s baseline) and abundant DB
headroom are inconsistent with attributing all of this to DB saturation.
Batch B's serial in-process 1000-row p95 Command Center 68.03ms / Reporting
105.55ms is further context, not a directly comparable HTTP SLO. The pattern
is consistent with Windows localhost hostname/address-family fallback before
an IPv4 live-server connection, but the original run did not instrument this,
so this remains a hypothesis, not a proven bottleneck.

Pin both Django live server and HTTP client to numeric IPv4 loopback
127.0.0.1 (verify exact parsed origin). Explicitly connect and collect
per-stage successful TCP connect p50/p95/p99/max/count separately, retaining
all end-to-end HTTP latency, statuses, security checks, connection reserve,
profile counts and preexisting thresholds. No latency subtraction, relaxed
budget or runtime application change. This removes hostname fallback from
the transport regardless of the eventual diagnosis. Do not rerun the
extended profile until corrected smoke evidence is reviewed. If persistent
delay remains, isolate TCP setup vs HTTP response/application timing and
investigate via targeted evidence before any tuning. No resource intensive
staging load or CI authorized.

13/13 pure tests passed in scratch (0.003s), compileall passed, including new
connect-timing test. Full Django and local PostgreSQL transport unavailable
here; corrected HTTP results require owner rerun. The prior six domain
concurrency tests are owner-reported and unaffected by this test-only
correction; final exact-candidate gates remain required. Run focused tests
and smoke commands above on updated feature branch, send exact HEAD and log.
C acceptance remains pending; no move to D, no merge, CI or production
activation.


## C.6.1 corrected owner evidence and C.9.1 low-load qualification (2026-12-18)

Owner reported 13/13 focused tests in 0.004s. Independently parsed submitted
`iw17-capacity-smoke-v2.log`: 1/1 PostgreSQL test OK in 93.500s, numeric IPv4
transport verified, Windows/Python 3.12.7/PG 190000/LocMemCache, same 1,000
population and five completed stages as initial run. Exact local SHA not
reported; feature verified at `60c82a560675988c7bca3c37a458a3e8ac161a90`.
No raw log committed.

| Stage | Users | Attempts | HTTP expected outcomes/s | Median of HTTP scenario medians ms | TCP connect p95 ms | Peak cluster clients |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 1 | 84 | 4.936 | 196.44 | 23.53 | 2 |
| Sustained | 4 | 168 | 14.752 | 240.79 | 22.83 | 4 |
| Peak | 8 | 336 | 18.275 | 390.39 | 30.07 | 8 |
| Saturation probe | 12 | 504 | 21.032 | 487.76 | 43.60 | 13 |
| Recovery | 2 | 168 | 9.457 | 192.13 | 23.55 | 3 |
| Endurance smoke | 4 | not attempted after stop | — | — | — | — |

1,260/1,260 expected outcomes, 1,140 HTTP 200, 90 intentional denials, 30
service admissions; five unique admission/audit invariants pass; zero
unexpected, no headroom stop, all stages return to one client backend.
Minimum sampled free ordinary slots 84 (100 max, three reserved), at most
13 cluster and 13 test DB clients. TCP sample count 1,230 matches HTTP
attempts. RSS unavailable on Windows. Corrected test wall time fell from
661.805s to 93.500s (7.08x faster, 85.9% reduction); one-user median of HTTP
scenario medians fell from 2,247.62 to 196.44ms (91.3% lower), baseline
HTTP throughput 0.445 to 4.936/s. The controlled transport change removed
the dominant offset; precise prior DNS/fallback latency was not measured.
This is a benchmark transport correction, not production runtime optimization.

With corrected transport, 12-user Command Center p95 1,731.68ms (400ms
diagnostic budget) and Reporting p95 1,187.85ms (500ms budget), both 24 samples,
remain exceeded. Two-user recovery p95 respectively 267.26/304.45ms, eight
samples each; four-user sustained p95 385.00/400.30ms, eight samples each.
Other budgeted operations had <20 samples at every completed stage. The
harness correctly stopped escalation and skipped endurance again. At 12
users process CPU 24.797s / 23.392s wall, vs 4.000 / 16.614s at one user,
consistent with local concurrent process/resource contention; no host CPU,
RSS, DB waits, instrumentation or independent load-generator evidence to
attribute remaining latency precisely. Do not weaken B's thresholds, infer
production user capacity, or optimize business code from this local harness
alone. Retain saturation findings for F and release-like staging.

### C.9.1 — Conservative lower-load qualification

Add opt-in `qualification` on the same 1,000 synthetic workspaces and
42-operation mix (no change to original smoke or extended profiles).
Select two concurrent users, consistent with observed recovery, not a
claim that four/eight users fail or that two is actual production capacity.
Fixed qualification = two users × ten full passes = 840 attempts and at
least 20 expected observations per budgeted scenario; then two users for
120 seconds (cap 500 passes/user) of short endurance if no stop signal.
Require full diagnostic sample coverage in each measured qualification
stage and duration completion for endurance. If the qualification stage
breaches a budget, retain the observation and stop without endurance;
test OK alone is not acceptance. Unrun/low coverage/error stages are not
evidence. All status/idempotency checks and existing headroom rules retained.
This short run qualifies a bounded local operating point, not a production
soak; full extended and independently provisioned staging capacity remain
open, do not execute extended until separately justified.

Windows CMD:

```
git rev-parse HEAD
python manage.py test apps.internal_ops.test_iw17_workload apps.internal_ops.test_iw17_performance_metrics --settings=config.settings_test --noinput
set IW17_CAPACITY_PROFILE=qualification
python manage.py test apps.internal_ops.iw17_capacity_acceptance --settings=config.settings_test --noinput > iw17-capacity-qualification.log 2>&1
set IW17_CAPACITY_PROFILE=
```

14/14 pure tests passed in scratch (0.003s) and Python compilation passed;
full Django/PostgreSQL unavailable here. Actual qualification results
pending owner run, review before D. Prior 6 race tests unaffected. No
production/runtime code, migration, discretionary CI, merge or activation.


## C.9.1 owner qualification evidence and Batch C disposition (2026-12-18)

Owner reported 14/14 focused tests passing in 0.005s. Independently parsed
`iw17-capacity-qualification.log`: 1/1 explicit PostgreSQL test OK in
213.718s. Verified numeric IPv4, Windows/Python 3.12.7, PostgreSQL 190000,
LocMemCache, 1,000 workspaces, 42-operation mix, qualification profile.
Owner local SHA not supplied; feature HEAD verified as
`3ab2aeb544a9d2ea02894c6abbc1df282cb5856a` at review. This is review of
owner-provided results, not an independent Django execution on exact SHA.

| Stage | Users | Elapsed s | Attempts | HTTP 200 | Expected 403 | Service admissions | Unexpected | HTTP expected outcomes/s | Peak cluster clients |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qualification | 2 | 86.040 | 840 | 760 | 60 | 20 | 0 | 9.530 | 3 |
| Short endurance | 2 | 120.070 | 1,167 | 1,059 | 81 | 27 | 0 | 9.494 | 3 |

All 2,007 attempted operations expected, including 1,819 HTTP 200,
141 intentional 403 denials, and 47 repeated admission calls. Both stages
verified one unique report admission and audit event per stage. All 1,960 HTTP
connect timings present. Both stages had minimum sampled free ordinary
slots 94 (100 max, three reserved), no headroom stop, one client after
drain. Endurance reached the full requested 120 seconds, not the round cap.
HTTP throughput difference approximately -0.38% between stages (not
statistical evidence of performance change); median of per-scenario HTTP
medians 191.69ms vs 194.52ms. TCP connect p95 24.86ms / 24.90ms.
Process CPU 36.70s / 50.44s; RSS unavailable on this Windows test host.

| Budgeted operation | Budget ms | Qualification p95 ms (n) | Endurance p95 ms (n) |
| --- | ---: | ---: | ---: |
| Command Center | 400 | 357.50 (40) | 337.00 (56) |
| Governance | 500 | 211.03 (20) | 201.09 (27) |
| Growth | 400 | 301.77 (20) | 264.72 (28) |
| Priorities | 500 | 346.64 (20) | 312.14 (28) |
| Report library | 350 | 331.72 (20) | 246.88 (28) |
| Reporting | 500 | 291.95 (40) | 332.32 (56) |

All 12 diagnostic p95 comparisons passed with complete six-of-six
coverage for each stage; no observed budget breaches. Two-user local
operating point meets defined qualification envelope and short endurance;
no claim of capacity at four/eight users (sample coverage incomplete),
12-user saturation remains documented. The 12-user Command Center
1,731.68ms and Reporting 1,187.85ms p95 findings carry to F and release-like
staging; no runtime optimization without attribution. No production
capacity, cold cache, actual Redis/worker throughput, independent load
generator, host/RSS, long soak or extended-profile results verified.
Final exact-candidate CI and independent staging/IW18 constraints remain
mandatory, no waivers. Existing six domain race tests owner-reported
passing earlier; unchanged by qualification profile.

Local Batch C evidence complete for **bounded approved scope**; recommend
owner approval and progression to D (failure/recovery validation), retaining
the above open capacity findings. No further smoke rerun needed for this
batch; extended/staging runs are separate, not authorized here. No new
runtime code or migrations, no CI, PR, merge, or production activation.
