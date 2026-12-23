# Gallery ownership and personal access management

C.4.1 foundation, 2026-12-23. Feature branch feature/gallery-hover-regression, draft PR 1218.

Existing Gallery.photographer, CRM client, email invitations and access tokens remain unchanged. GalleryClientOwner is an explicit account-bound decision-rights record, unique per gallery/account. No automatic backfill or guest promotion. Ownership alone never grants media access. The read-only quorum includes all recorded owners, including unavailable accounts. Account deletion is protected while ownership exists; a compliant account erasure/relinquishment workflow must be implemented before enabling ownership mutations in production. No assignment UI, endpoint, approval or deletion execution is introduced in C.4.1.

C.4.2 must implement tenant-scoped authorized designation, verified client acceptance, audit, and transactional ownership revision tracking. C.4.3 must distinguish archive from personal access revocation and address existing bearer tokens, sessions and reinvitation. C.4.4 must implement protected transfer/relinquishment and account erasure integration. C.5 must require unanimous authenticated approval from a nonempty verified ownership roster, invalidate stale approvals on ownership changes, prevent bypass via concurrent mutations, and preserve photographer retention review and independent statutory privacy review. No silence-as-consent. Existing photographer deletion paths must be inventoried before claiming the approval gate is universally enforced.

Acceptance pending: migration graph and drift, targeted ownership tests, existing delivery authorization regression, account deletion integration, PostgreSQL concurrency qualification in later batches. No production activation.

## C.4.2 initial implementation

Studio account owner may nominate an existing verified, onboarded invited client. Client must explicitly accept or decline through authenticated CSRF-protected POST. Gallery row serializes nominations and responses; accepted ownership increments ownership_revision. Existing gallery activity records nomination and response. No removal or re-nomination after decline in this batch. Client card links to ownership review. Studio action is in Client Access. Pending: studio roster presentation, notifications, targeted tests, feature activation gate and account erasure integration. No deletion execution enabled. Do not deploy before C.4.4 and final acceptance.

## C.4.2B

Ownership mutations fail closed unless Django setting GALLERY_OWNERSHIP_MANAGEMENT_ENABLED is explicitly true (default absent/false). Test override enables it. Studio roster is owner-account scoped; client review exposes count only. Transactional inbox notices use existing notification service and are emitted only on first nomination/response. Active account and invitation required. Email delivery, polished integrated roster and browser/concurrency acceptance remain pending. Six workflow tests authored, not executed. Do not enable in production until account erasure and deletion governance are qualified.

C.4.2B local run: 10/11 passed; notification assertion counted all recipient notices (2 vs 1). Workflow inspection confirms creation is conditional on new nomination / pending response. Scope assertions to exact ownership category, title, recipient and gallery-specific action URL; retain exact-one requirement. Unrelated notification source not independently verified. Rerun pending.

## C.4.3 initial implementation

Owner reported 11/11 tests passed (2.280s). Guest removal uses authenticated confirmed POST under existing default-off ownership feature guard. Locks gallery and matching invitation rows, disables all matching email invitations, revokes their tokens, declines pending nomination, logs activity and notifies studio. Registered owners blocked. Public access and already downloaded or previously signed media are not revoked by this operation. Existing disabled-invitation resend behavior remains; explicit reinvitation policy, alternate access paths, concurrent token issuance and signed media TTL qualification pending. Three regression tests authored, not run. No migration or deployment.

## C.4.4A — request foundation

Owner reported 14/14 tests passed (3.495s). Added revision-bound, idempotent relinquishment requests, client confirmation, studio roster and transactional audit/inbox notification. No roster mutation occurs, even for a final owner. Existing account deletion protection retained; new request records also protect account references pending erasure design. Transfer acceptance, withdrawal, review authorization, atomic execution, account erasure and deletion-request interlock remain mandatory before activation. Three tests authored, not executed. No manual CI or deployment.

## C.4.4B — replacement consent

Owner reported 17/17 tests passed (4.460s). Revision-bound one-to-one transfer proposal attached to relinquishment request. Only current owner proposes, only eligible invited non-owner replacement responds. Both use gallery row lock; stale revision rejects response. No roster mutation or transfer execution. One proposal per owner/revision; withdrawal/replacement/retry and governed execution remain C.4.4C. Revalidate both parties and current access before execution; pending/accepted consent alone cannot authorize deletion or account erasure. Five tests authored, not run. Default-off guard retained.
