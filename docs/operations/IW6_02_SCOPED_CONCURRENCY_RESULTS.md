# IW6.2B observed results and open gates
Owner-supplied logs: scoped moderate 19.523s, enterprise 159.949s; concurrent moderate 43.917s, enterprise 176.005s. All four tests passed structural assertions. Scoped per run: 150 allowed, 30 denied, five specialist checks, 60 expected audit writes; all asserted. Moderate 15/15 latency targets; enterprise 5/15; all 30 query budgets met. Enterprise scoped mean/p95 ms:
| Route | Superuser | Support | Executive |
|---|---|---|---|
| directory |187.574/299.183|164.466/254.754|176.268/254.259|
| email |912.724/952.548|900.001/939.332|910.102/944.032|
| type |488.103/520.406|485.011/556.163|492.076/539.863|
| client |74.668/135.557|818.125/871.928|626.636/740.418|
| photographer |119.212/150.550|848.461/905.524|722.901/799.628|
Concurrent each run 900 requests, 360/360 audits, no unexpected errors; query max 11. Aggregate results mean/p95 ms/req/s:
| Workers | Moderate | Enterprise |
|---|---|---|
|1|94.108/170.576/10.624|418.837/932.361/2.387|
|5|132.063/317.716/36.045|617.979/1719.396/8.068|
|10|300.834/689.856/31.102|1101.006/2792.686/8.714|
|20|639.534/1616.186/30.069|2043.532/5808.024/9.099|
Enterprise 20-worker route p95: directory 7213.042, email 6824.215, type 4140.842, client 429.585, photographer 505.690. PERF09 scoped audit retrieval critical; causal hypothesis not confirmed; obtain role-specific plans. PERF08 concurrency, PERF10 connection/contension, PERF11 first-request vs steady-state. Fixed workload order, synchronized startup, shared two employee identities, local PostgreSQL, no production throughput claim.
Proposed final sequential mean/p95 250/400ms independent per authorized role; query caps as previously proposed. Proposed concurrent mean/p95/rps: 1=250/400/4, 5=300/500/15, 10=400/750/25, 20=500/1000/35. Per-route budgets also proposed. Not approved or achieved; no relaxation of security. Six baseline runs passed structurally, not final latency acceptance. Final regression and formal approval remain outstanding; owner directed start of IW6.3.1, not implied approval of all proposed thresholds or membership rules. Extended scale, browser, cold/warm isolation and final regression still pending.
