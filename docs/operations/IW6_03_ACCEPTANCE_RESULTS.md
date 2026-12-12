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
