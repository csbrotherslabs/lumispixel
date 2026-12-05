# Legacy email recovery and interrupted delivery

Before production upgrade, stop email workers and schedulers, allow in-flight
deliveries to finish, and reconcile provider acceptance. Keep the pre-upgrade
backup encrypted and access restricted. Record IDs, event keys, status and
attempt counts of outstanding legacy deliveries in a restricted operator
inventory; do not export bodies, links or credentials. Unknown acceptance
must not be treated as proof of non-delivery.

Migration 0008 redacts all historical payloads and cancels outstanding
deliveries. Do not reset these rows to pending, decrypt old backups to recover
links, or replay the original event key. Retain audit records. The migration
also marks historical terminal records with LegacyPayloadQuarantined, so that
marker alone does not indicate an unsent message.

For each cancelled record, an authorized operator must identify the current
business object and verify its workspace, recipient, current status and
whether communication is still necessary. Use the current application workflow
to issue a fresh message with a new event identity and, where appropriate,
a newly generated token. Account verification/password reset must use the
current account recovery workflow; studio invitations and contract reviews
must use authorized resend actions; invoices must use the invoice resend
workflow. For unknown events or unsupported workflows, escalate to support
rather than sending manually from historical data. Never modify financial
records just to regenerate a message. Do not resend already accepted messages
without a deliberate, documented business reason.

Record original delivery ID, operator, decision, reason, new delivery ID (if
any) and outcome in the restricted release incident log. Check that newly
queued messages reach provider acceptance or are visible in the recovery
backlog. Close every inventory item with a disposition. Do not include secrets
in logs. Production deployment requires an owner for this inventory and a
verified recovery workflow for each outstanding event type.

Interrupted workers: stale SENDING claims become UNCERTAIN after the configured
stale threshold. Do not automatically retry uncertain delivery. Consult
provider evidence and the authorized recovery workflow before deciding whether
a new send is safe. A late provider acceptance may resolve uncertainty.
The stale-claim test simulates persisted worker state, not a real process kill
or live provider failure.

Development merge may proceed after targeted tests and final regression;
production recovery execution and live provider reconciliation remain release
gates. Backups containing legacy plaintext require restricted access and
retention consistent with the organization's security policy.
