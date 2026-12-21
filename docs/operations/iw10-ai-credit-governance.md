# IW10 Batch C — credit and ledger governance

Persistent purchased balance is reduced by reserved purchased units across all
allowance periods, not just the selected period. Reservations serialize against
the account; settlement/release/reversal lock the same account first, then
the source event and period. Requeue of a running gallery job releases the old
reservation before a new attempt can reserve. Idempotency replay must agree
with operation, workspace, amount where specified, source and linked event.
Conflicting keys fail closed; a cross-account simultaneous key conflict is
also protected by the database unique constraint. Historical rows are not
rewritten; legacy unmarked zero-unit settlement/release evidence can be
ambiguous. New resolution events include an action marker.

Internal balance projection preserves one bounded SQL read, current period
snapshot and no provisioning. Ledger movement cards report rolling 7/30/90-day
events, not money. Reconciliation requires selecting a workspace; compare
persistent purchased balance with retained grants minus settlements plus
reversals, and period counters with retained reserve/settle/release/reverse
events. Flag invalid links, over-resolution and reversal inconsistencies.
Unsigned legacy adjustment events or structural exceptions make reconstructed
balance unavailable. Missing opening evidence may cause differences; no
automatic repair. No full-fleet scan or historical materialized snapshot in
this batch. Concurrent report reads are advisory, not a locked financial close.

Existing Finance review, risk, separation of duties, audit and atomic execution
remain authoritative. Grant requests have a bounded positive amount and reason.
No debit/refund or new unsigned adjustment writer; explicit signed correction
policy would require a separate reviewed design. No provider/payment activation.
No schema changes in Batch C. Focused regression and existing browser harness
are required; broader performance and PostgreSQL concurrency remain final gates.

Current balance service re-reads period, persistent account and outstanding holds
in one statement after provisioning. Failed/completed attempts queued for retry
also clear the resolved reservation pointer, preventing a queued cancellation
from releasing the same reservation twice.
