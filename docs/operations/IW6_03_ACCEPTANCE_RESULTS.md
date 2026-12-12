# IW6.3 acceptance evidence and membership-plan correction
Source: owner-provided iw63-moderate.log, iw63-enterprise.log, iw63-regression.log.
Existing regression: 35/35 passed, 36.467s. Moderate 1 test passed 5.390s; enterprise 1 passed 28.971s. 360 timed service calls, 12/12 SQL ceilings, 11/12 mean/p95 reference targets. No claims for unsupplied identity functional and domain regression logs.
| Operation | Moderate mean/p95 ms | Enterprise mean/p95 ms | Queries |
|---|---|---|---|
| all |13.730/19.424|251.489/340.892|5|
| photographer |9.964/13.264|10.718/20.892|3|
| photographer_next |11.116/16.519|10.294/14.161|3|
| membership_only |13.007/20.063|134.744/149.088|3|
| exact_email |4.229/5.460|5.155/8.241|2|
| exact_uuid |4.367/5.456|4.027/4.740|2|
Reconciliation: moderate 10k legacy +100 member-only =10100; enterprise 100k +1000=101000. Dual 100/1000, owners 1000/10000, client profiles 9100/91000. All scale assertions passed. Enterprise exact-email plan uses accounts_user_email_lower_unique; UUID uses accounts_user_pkey. Photographer candidate 520 profile probes, 1.225ms in all branch (different fixture/workload than IW6.2). All membership branch 233.454ms, 33,524 membership index probes, 101,118 shared hits; member-only candidate 116.883ms. Correct membership branch by removing ordered global User join; scalar PK lookup for date, distinct before limit, existence exclusions for membership-only. No new schema/index or relaxed budget. Planner behavior not guaranteed; rerun both scales with plans and functional tests. These measurements exclude HTTP and are superuser-only; no end-to-end or production claim.

## Corrected acceptance — 2026-12-12
Validated implementation: c8470755ff110e9abd4adb9f00422dffb7b8f911. Owner reports 15 identity tests passed in 5.542s. Uploaded domain regression: 28/28 passed in 32.017s; moderate-v2: 1 passed in 5.038s; enterprise-v2: 1 passed in 19.822s. Earlier 35-test application regression passed before correction. Total across these five suites: 80 passing test executions (78 functional/regression and 2 corrected scale), 98.886s reported test duration. Logs are not independent proof of strict environment variable setting, but all 12 reported target_met flags true and all SQL ceilings met.
| Operation | Moderate v2 mean/p95 ms | Enterprise v2 mean/p95 ms | Queries |
|---|---|---|---|
| all |12.581/17.129|23.501/28.148|5|
| photographer |8.610/11.369|8.488/10.394|3|
| photographer_next |10.288/14.254|9.671/11.272|3|
| membership_only |11.157/16.060|34.728/47.416|3|
| exact_email |5.162/8.935|4.878/8.056|2|
| exact_uuid |4.974/8.016|3.759/4.464|2|
360 corrected timed calls. All reconciliation assertions passed; counts unchanged. Enterprise all mean 90.66% lower; p95 91.74% lower; membership-only mean 74.23% lower. Captured all membership candidate SQL 233.454 -> 8.474ms, shared hits 101118 -> 6057; new plan scans 2000 qualifying membership rows with 2000 User PK subplan lookups, not the previous 33524 membership index probes. Membership-only candidate 116.883 ->22.485ms. Exact email and UUID indexes remain selected. No new schema or infrastructure needed for tested bottleneck.
IW6.3 accepted for tested functional and service-scale scope. No claim of HTTP, scoped employee load, concurrency, extended 1M scale or production acceptance. Membership-heavy distributions and deeper keysets remain final integration validation concerns. IW6.2 broader performance contract approval and final IW6 regression remain open. No merge authorized.
