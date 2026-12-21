# IP5.1 — Targeted acceptance corrections

Story #1180 / draft PR #1181. Based on operator's completed IP5 report
2026-12-07: 66 successful measurements out of 67 attempts, 11 scenarios
measured, 55 warm samples, two skipped designs and one wrong design.
Prior consolidated suite: 127 tests passed; bounded database probe 10/10
successful. Keep that evidence unchanged.

| Case | IP5 warm app median | DB calls | LCP | Target app median |
| --- | ---: | ---: | ---: | ---: |
| Owner dashboard | 2062 ms | 34 | 2216 ms | 800 ms |
| Client dashboard | 452 ms | 11 | 664 ms | 600 ms |
| Delivered Masonry | 1984 ms | 30 | 2216 ms | 1000 ms |

Client dashboard had one page exception on each of six visits and CLS
approximately 0.2168. Standard capture returned wrong_design; Story and
Cinematic were skipped. Gallery Photos seven smoke checks and Masonry six
smoke checks passed. No actual error stack or shifted element identity was
available in the original sanitized report.

## Changes

- Client dashboard only: do not load unused legacy marketing plugins or
  run their initializers. Preserve the site navigation, mobile menu, user
  menu, workspace switcher, notification drawer and back-to-top behavior.
  Restrict the theme's sticky-header mutation to the actual site header
  on this page; previously the semantic client content header was included.
  Remove decorative preloader and pointer on this one route. Absolutely
  position cover image/placeholder inside the existing aspect-ratio box;
  guard failed-image fallback if markup is missing. No layout redesign.
  These are source-backed corrections, not a proven root cause of the
  original exception or CLS; measure again.
- Owner dashboard: resolve one request-local subscription for wallet and
  storage presentation; get allowances from that already loaded subscription.
  Authoritative allowance checks still query the latest subscription via
  get_allowance. Keep period provisioning, financial calculations, plan
  snapshots, storage accounting, access boundaries and ledger writes.
  Avoid reading the same AI usage account twice in get_usage_balance.
  Consolidate the four owner onboarding existence flags into one scoped
  query, retaining their exact predicates. No cross-request caching.
- Delivered gallery: join one-to-one settings and permissions in stable
  and token lookup; preserve absent unsaved defaults, expiration, recipient
  verification and policy checks. Aggregate per-photo favorites and
  interaction totals in one grouped read with recipient-specific conditional
  count. Query the enabled/unexpired one-to-one store once. Count downloads
  only if a finite limit is configured. Preserve all access tracking,
  link-replacement activation, audit/analytics, actual download enforcement,
  comment permissions and media signing. No speculative index or migration.
- Diagnostics: fixed backend subphase labels distinguish dashboard
  subscription/data/onboarding/storage and gallery policy/tracking/page
  data/interactions/store. Report includes only numeric phase values and
  fixed keys; nested phases are not additive. Browser errors report
  allowlisted script basenames, error categories and numeric line only;
  no exception text, stack, URLs, DOM content, selectors supplied by user,
  tokens or cookies. Shift regions use a fixed semantic allowlist; regions
  may overlap for one shift and do not prove the initiating cause. Report
  unexpected design as a fixed label only.

## Validation

New contracts: apps.dashboard.test_ip51_corrections. The previous
127-test consolidated suite and billing/client tests should be rerun because
shared billing helpers and the base template are touched. No application
runtime, Django regression or browser tests were executed in the connector.
Modified JavaScript and embedded browser measurement snippets syntax-checked.

```bat
git pull --ff-only origin feat/internal-performance-optimization
python manage.py test apps.dashboard.test_ip51_corrections apps.dashboard.test_ip4_performance apps.dashboard.test_ip3_performance apps.dashboard.test_dashboard apps.galleries.tests apps.core.test_internal_performance apps.core.test_ip1_targets apps.core.test_ip2_shared_performance apps.core.test_ip5_acceptance apps.billing apps.clients --settings=config.settings_test
```

Restore the same approved synthetic settings/pin and age 60 used for IP5;
stop any existing diagnostic Django server and keep the dev Worker running.
Target only the affected and missing browser cases:

```bat
python scripts/ip5_acceptance.py --cases owner_dashboard client_dashboard delivered_standard delivered_story delivered_masonry delivered_cinematic
```

Use the same owner and client fixtures for comparisons. For each delivered
design, open a synthetic client's actual invitation gallery with that design,
not the photographer preview; keep just the desired tab open. The runner
checks the exact body design marker and rejects wrong designs. If a design
is unavailable, skip; do not mark as validated. Create/change design only on
a dedicated synthetic gallery using normal UI and permissions. Upload only
the new timestamped report, not server logs or raw browser data.

Targets: client dashboard zero page exceptions and median CLS <=0.1;
owner dashboard <=800 ms and delivered <=1000 ms app median; compare
query counts, LCP and phase costs to IP5. A failed or absent check remains
open. Missing designs, representative cold/mobile/production field data,
matched p95, Lighthouse TBT, actual 10k-file media transfer and production
capacity remain outstanding. Do not claim completion before evidence.
No merge/deploy or normal connection-policy change without approval.
