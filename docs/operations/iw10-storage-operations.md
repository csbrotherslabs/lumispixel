# IW10 Batch D — storage operations

The logical population is ownership-consistent retained gallery counters.
Admission counts every billed gallery, including archived/quarantined records,
plus active multipart declared sizes. Shared quota_population preserves the
admission contract without provisioning subscriptions in reporting. Fleet
committed totals use one SQL statement; per-workspace projection retains the
existing four-query directory contract. Binary unit labels are explicit.
Gallery counter comparisons use bounded pages and grouped completed-photo
evidence; they are advisory during concurrent writes, never repair operations.

Physical inventory is a separate explicitly invoked read-only version listing
of private/{environment}/galleries/ within the configured gallery bucket.
The command collect_storage_inventory requires separate IW10_B2_INVENTORY_KEY_ID
and IW10_B2_INVENTORY_APPLICATION_KEY credentials (operator must restrict to
listing permissions and the appropriate bucket/prefix). No schedule, no
production activation. Default 20 pages, max 1000, up to 1000 versions/markers
per page; a ten-minute cooperative deadline stops before another page (an in-flight request can finish later). Bounded page/chunk reconciliation uses indexed file-name lookup,
existing upload/deletion records, and canonical path classification. No key,
version ID, upload ID, filename, credential or error text is persisted.
Latest aggregate observation only, scoped by hashed configuration; a newer
started run supersedes older evidence. Complete means listing exhausted, not
atomic consistency. Partial/failure/stale are explicit (24h freshness).
No account-level allocation of provider bytes or exact missing-object census.
A canonical original older than 24h without any retained photo/upload/deletion
reference is a review candidate, never a confirmed orphan. Derivative matching
uses known lowercase image suffixes; unmatched derivatives require review.
Other buckets, unfinished provider parts, provider accounting overhead and
actual billed costs are not measured. No cleanup or repair actions.
The physical metric contract remains pending until provider coverage is verified.
No live provider calls in local tests; fake version listing only.

Upload and deletion pages expose safe bounded projections and independent
cursors. Stale upload logic follows configured recovery cutoff; completed
deletion does not certify removal of retained versions. Existing mutation
services unchanged apart from sharing the quota query. No payments enabled.
