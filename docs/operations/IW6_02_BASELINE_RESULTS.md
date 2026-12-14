# IW6.2 sequential baseline evidence
Owner-supplied local PostgreSQL logs, initial harness commit e5bc13818f89dddba2f4059186e32c25173ad0a6. Moderate: 31.051s; enterprise: 205.367s; both Django tests OK. 30 samples per route per stage, 600 measured requests per run. 10k/1k/100k and 100k/10k/1M customer/workspace/global-audit populations respectively. Extra owner 5k galleries, 5k audits, 500 tickets. Superuser, warmed connections, sequential.
| Route | Moderate p95 ms | Enterprise mean ms | Enterprise p95 ms | Queries |
|---|---:|---:|---:|---:|
| directory |46.820|182.616|267.151|6|
| email |97.621|898.916|945.482|6|
| name |80.819|893.157|934.146|6|
| business |108.960|1029.229|1079.933|6|
| type |54.405|478.237|532.796|6|
| status |26.875|189.838|210.534|6|
| cursor |110.403|165.408|200.629|6|
| client |32.436|77.965|102.703|9|
| photographer |78.488|111.007|157.801|11|
| dual |23.556|66.155|106.237|11|
Moderate 10/10 and enterprise 6/10 latency targets; all query budgets met. Baseline success is not final latency acceptance.
PERF01 global counts: 243.801ms EXPLAIN vs 1.543ms page retrieval; evaluate scoped versioned summaries. PERF02/03 email/name/business scans 782.107/781.268/902.671ms; evaluate indexed candidates before hydration. PERF04 type filter 89,951 index probes; fixture ordering amplifies skew. PERF05 audit category scan >1M entries; evaluate target/action/category/order composite index. PERF06 gallery aggregate 25.209ms for 5001 records; retain integrity. PERF07 page 20 uses existing index but discards 950 rows; deeper tests required. Preserve IW5 population semantics. No production optimizations yet.
