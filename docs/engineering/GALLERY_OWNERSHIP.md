# Gallery ownership and personal access management

Current ordinary development and production policy is in [Gallery activation and rollback](GALLERY_ACTIVATION.md). Earlier all-off local checkpoints below are historical. Production stays disabled.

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

## C.4.4C — governed review, withdrawal and atomic execution (2026-12-23)

Owner reported 22/22 C.4.1–C.4.4B tests passed (6.211s); branch `feature/gallery-hover-regression`, draft PR #1218, base `01af7a65b87dfd433d651fc19508b94eb96f476f`. C.4.4B consent remains separate from execution.

- The gallery's own active photographer account is the independent reviewer; an involved client or registered gallery owner cannot review, even if also a photographer. Other studios, GET, missing confirmation and disabled feature guard are denied. The review is tied to the exact request and replacement proposal. Approval requires the current ownership revision, eligible requester and current owner membership; a transfer additionally requires timestamped replacement acceptance, currently available invitation/account, and non-owner status.
- Existing gallery row locking serializes requests, consent, withdrawal, nomination acceptance and execution. Insert the replacement before removing the former owner; alternatively, a co-owner may relinquish without a proposal only if another eligible owner remains. Exactly one revision increment on execution, none on rejection or withdrawal. Previously accepted nominations cannot replay into ownership; any old pending nomination is declined in the same transaction. Execution does not delete gallery, media, invitations, or tokens. Former owner retains independently authorized guest access; C.4.3 is the separate access removal operation.
- Request status records pending/withdrawn/rejected/executed, terminal actor and time. Owner can withdraw before execution; accepted replacement can withdraw consent before execution. Terminal requests retain their original transfer response as historical evidence. Rejection and withdrawal are distinct from transfer decline. Repeated identical terminal actions do not mutate or notify again; opposite terminal actions and stale approvals fail closed. Only one pending request per gallery/owner/revision; a new explicit request after closure receives a new ID and requires fresh consent. Revision changes invalidate other pending approvals and proposals. Stale requests can be closed by the reviewer; no automatic review based on silence.
- Existing database inbox notifications and activity audit participate in the same transaction; failure rolls back the roster and revision. No new external delivery or email integration. No arbitrary transfer-expiration period selected; gallery/invitation availability is revalidated at execution, and a dedicated consent TTL policy would need a separate decision.
- Migration `0049_governed_ownership_review` adds closure state and changes the unconditional unique constraint to pending-only, preserving all existing rows as pending. Once multiple historical requests exist for a revision, reversing to 0048 could conflict with its old unique constraint; use forward remediation or reviewed backup/restore, not destructive history cleanup. Default-off `GALLERY_OWNERSHIP_MANAGEMENT_ENABLED` remains unchanged.

Targeted validation: Python compilation of models, migration, URLs, views and workflow tests passed in scratch; full Django test attempt could not start (no complete checkout/manage.py or Django in scratch). Added 11 functional cases and one real row-lock concurrency case, expected ownership-discovery count 34 total including earlier 22. The concurrency test skips on backends without select-for-update; run on isolated PostgreSQL before acceptance. Browser/CSRF integration, concurrent external invitation/account mutations and actual migration application remain pending. Use:

```cmd
python manage.py makemigrations --check --dry-run
python manage.py migrate
python manage.py check
python manage.py test apps/galleries/tests --pattern=test_gallery_ownership*.py --settings=config.settings_test --noinput
```

No production activation, no merge, no discretionary CI. C.4.4D must integrate account erasure and deletion interlocks; C.5/C.6 still need revision-aware ordinary deletion approvals, governance and existing destructive-path inventory. In particular do not enable ownership management in production until actual account deletion/erasure and gallery deletion paths are qualified.

## C.4.4D — account erasure intake and hard-delete interlocks (2026-12-23)

Owner reported C.4.4C 34/34 local tests passed (15.687s); verified base `d3b4178ac7e915f31fbc9b859273c0e479c1276a`, existing draft PR #1218. Owner expressly approved intake, dependency assessment and hard-delete interlocks with IW13 governed referral retained; irreversible personal-data deletion deferred pending approved retention policy.

- Discovery: `accounts.User` has a scheduled-for-deletion status but no supported full-account scheduler/executor was found in account services, settings, management commands or IW6.10 lifecycle service. IW13 privacy intake and independent review are already available; ticket-backed requests refer for fulfillment, biometric requests use existing verified native scope only. Neither generic IW13 approval nor an account status constitutes authority to hard-delete. Support tickets and client ownership/history have protected user FKs; email invitations/tokens were not FK-linked to the user. Gallery.photographer previously cascaded on photographer-profile deletion, risking gallery loss without durable media cleanup.
- New ticket-backed IW13 `account_erasure` classification with existing self-only signed intake, verified account identity, source, assignment, evidence permission, independent proposal/review and closure contracts intact. Account Settings links to existing Help Center intake; a user with unresolved gallery dependencies can still file a request. Assigned privacy evidence readers can request minimized counts, not identities, gallery IDs, file keys or token data. Referral re-assesses gallery dependencies, records counts and explicit non-execution in audit, and creates a generic transactional inbox update. It does not disable the account, revoke credentials, change owners, delete media, or assert completed erasure. Existing generic and biometric erasure paths remain independent.
- Dependency assessment counts client ownerships, final-owner galleries, owned-studio galleries (including drafts/archived), pending and historical relinquishment/transfer requests, enabled matching invitations and unrevoked tokens. Email-derived counts require verification. Counts are advisory, not a full legal/retention inventory, and may change.
- Gallery photographer FK changes to PROTECT (migration `0050_protect_gallery_studio`), including direct profile/user/bulk ORM deletion; existing GalleryClientOwner and historical relinquishment/replacement PROTECT references retained. Always-on User pre-delete guard checks fresh locked identity and denies raw ORM deletion while matching enabled invitations or unrevoked credentials remain, even if a token is expired; no implicit storage or access deletion. Unrelated user deletion is not globally disabled. Existing regular gallery deletion paths are not changed here; C.5/C.6 remain mandatory. Raw DB administration and concurrent independent email invitation issuance are not certified as an erasure protocol.
- During OPEN/REVIEW account-erasure cases, new nomination acceptance, replacement consent and replacement execution fail closed; intake and actual ownership acquisition serialize through the target user row. Nomination/proposal also refuse visibly ineligible candidates. Existing owner remains in quorum and can transfer out, decline or withdraw. Referral ends this temporary intake/review acquisition restriction; any future authorized executor must freshly assess and interlock all outstanding dependencies. No consent is silently revoked or treated as deletion authorization.
- No arbitrary retention duration, erasure executor, profile anonymization, billing/support/biometric purge, storage cleanup job, or shared media deletion was created. Those require separately approved data-class/retention and fulfillment policy. New migration `0042_account_erasure_kind` extends IW13 classification without altering existing state or source constraints. Reverse migration requires addressing any account-erasure classified rows by approved retention-preserving remediation; do not discard cases.

Validation: Python compilation and targeted structural checks in connector scratch; no complete Django checkout/runtime. Added 7 account tests, 4 gallery workflow cases (one real row-lock race), 2 IW13 governance cases. Local acceptance:
```cmd
python manage.py makemigrations --check --dry-run
python manage.py migrate
python manage.py check
python manage.py test apps/galleries/tests --pattern=test_gallery_ownership*.py --settings=config.settings_test --noinput
python manage.py test apps.accounts.tests.test_account_erasure apps.accounts.tests.test_account_settings apps.internal_ops.test_iw13_governance --settings=config.settings_test --noinput
```
Expected ownership discovery 38 cases (including prior 34); real row-lock race tests require isolated PostgreSQL, SQLite skips them. Account and IW13 runtime/browser and migrations pending owner acceptance. Default-off ownership flag remains. No merge, deployment or discretionary CI.

C.4.4D local acceptance correction (2026-12-23): owner reported 38 tests run, 37 passed and one setup error (20.890s), `PlanConfigurationError` in the erasure-intake/nomination-acceptance race. `TransactionTestCase` flushes migration-seeded rows after each race. Restore the active Free plan and Executive department prerequisites per test, following the existing governance concurrency fixture pattern. Keep real profile provisioning, privacy intake, row locks and all race assertions intact. No production change or migration. Full ownership discovery and account/IW13 acceptance remain pending.

C.4.4D owner-reported local acceptance after fixture correction at `2d440086`: ownership discovery 38/38 (28.845s), account erasure/settings/IW13 28/28 (20.588s), total 66/66. This closes targeted local C.4.4D acceptance, not release, browser, migration-drift or global destructive-path certification. Full-account erasure remains governed referral only pending an approved retention/fulfillment policy.

## C.5 — governed gallery deletion: discovery and proposed boundaries (2026-12-23)

Verified draft PR #1218, branch `feature/gallery-hover-regression`, base of discovery `2d44008658da1e3d4739d813824db99d91457719`.

- `apps/dashboard/views.py`: `gallery_archive_actions` permanent_delete (including an order-backed soft-deletion branch), `gallery_actions` bulk delete, and gallery-workspace detail delete invoke destructive paths. Bulk and detail already lock the gallery, while the initial order-backed archive branch does not. Successful hard deletion currently enqueues durable storage cleanup before DB removal; preserve atomicity, tenant/object-key validation, receipt-based retry and on-commit dispatch. Existing tests in `apps/galleries/test_bulk_gallery_storage_deletion.py` certify these legacy behaviors, not shared-owner consent.
- `apps/galleries/admin.py`: standard registered GalleryAdmin exposes ORM deletion, including bulk admin. Gallery client owners and ownership request history cascade on gallery deletion; GalleryActivity also cascades, so it is insufficient alone for durable deletion-authorization evidence. GalleryOrder uses PROTECT; never override financial retention. Studio-profile cascade already blocked by C.4.4D. No comprehensive destructive-path certification yet; inspect other callers and direct/bulk ORM paths before execution.
- Existing archive, restore, retention settings and per-client access removal remain semantically distinct from permanent deletion. Archive scheduling metadata is not deletion authorization. Review the individual/bulk photo removal bypass risk as part of C.6 asset-level safeguards; do not certify it in C.5. No policy for statutory privacy fulfillment or evidence retention is inferred from ordinary owner consent.

Proposed batch order: C.5.1 request foundation and durable evidence design; C.5.2 explicit per-owner decision and unanimous nonempty quorum; C.5.3 ownership revision, concurrency and withdrawal interlocks; C.5.4 independent photographer review, financial/retention blockers and guarded execution via existing cleanup ledger; C.5.5 client/workspace management UI; C.5.6 integrated regression, bypass and concurrency qualification. No silence-as-consent, guest approval, stale approvals, automatic deletion by schedule, or deletion from the foundation alone. Unavailable registered owners remain in the full quorum; ownership changes invalidate all prior votes. Pending decision: whether genuinely unowned legacy studio galleries retain their existing deletion route, or all permanent deletion requires a registered client owner. Explicit owner approval of this boundary is required before changing deletion behavior. No production activation, new migration, runtime code, CI dispatch, merge or deployment in discovery.

## C.5.1 — gallery deletion request lifecycle and audit foundation (2026-12-23)

Base `64467b08` on draft PR #1218. This batch permits an eligible registered client owner to open or withdraw a shared-gallery proposal. Both `GALLERY_OWNERSHIP_MANAGEMENT_ENABLED` and `GALLERY_DELETION_REQUESTS_ENABLED` must be explicitly true. Keep both off outside isolated validation. No production activation, voting, inferred approval, scheduling, storage work or deletion execution. The legacy unowned-gallery policy remains undecided. Existing destructive routes are unchanged and can still bypass governance pending later enforcement.

- Authenticated CSRF-protected POST to `galleries:request_gallery_deletion` with invitation ID, confirm=yes, current ownership_revision and a fresh UUIDv4 submission_id. Reuse the UUID only on retry. The gallery is locked first, then the actor and scoped invitation. Require the existing active verified client access policy and actual membership in the complete roster. Store all registered account UUIDs including unavailable owners. Return only request ID and status. One pending row per gallery. Distinct concurrent proposals conflict (409). An identical retry returns the existing receipt, including after withdrawal. A fresh request needs a new key.
- POST to `galleries:withdraw_gallery_deletion` with invitation and request IDs and confirm=yes requires current access and the original requester. Withdrawal is idempotent. Nomination acceptance and executed ownership changes close pending requests as stale within the existing roster transaction. Later decision and execution code must independently recheck current gallery identity, revision, full membership and all eligibility and retention conditions.
- Migration `0051_gallery_deletion_request` adds request and event tables. Each transition writes history and existing gallery activity atomically. The request retains gallery public UUID, studio ID, requester UUID, roster snapshot, revision and timestamps. Audit events preserve actor UUID or a system transition. The live gallery FK becomes null on deletion. Detached evidence cannot be acted upon. Historical identifiers remain personal data for future retention review. Application writes are append-only for events, with no database tamper-proof guarantee. No automatic purge. Reversing the migration removes evidence, so preserve history and use reviewed forward remediation once requests exist.
- Ten regression cases passed in an isolated Django 5.2.20 SQLite harness with simplified account/gallery infrastructure and stubbed external dependencies. Migration applied against a minimal Gallery baseline, isolated drift check, uniqueness, state and cascade checks passed. Python compilation passed. Full checkout, PostgreSQL races and integrated UI remain unverified. C.5.2 covers owner decisions. This batch creates no UI or notification delivery.

Run against an isolated local development database and PostgreSQL test database.

```cmd
python manage.py makemigrations --check --dry-run
python manage.py migrate
python manage.py check
python manage.py test apps/galleries/tests --pattern=test_gallery_deletion_requests.py --settings=config.settings_test --noinput
python manage.py test apps/galleries/tests --pattern=test_gallery_ownership*.py --settings=config.settings_test --noinput
python manage.py test apps.galleries.test_bulk_gallery_storage_deletion apps.accounts.tests.test_account_erasure apps.accounts.tests.test_account_settings apps.internal_ops.test_iw13_governance --settings=config.settings_test --noinput
```

## C.5.2 — owner decisions and unanimous consent (2026-12-23)

Owner reported C.5.1 acceptance on the 290f97e4 baseline. Deletion lifecycle 10/10 (6.079s), ownership 38/38 (33.872s), storage/account/privacy 40/40 (38.581s). All 88 passed.

- Authenticated CSRF-protected POST to galleries:decide_gallery_deletion with invitation_id and request_id, confirm=yes, decision=approve or reject, and current ownership_revision. Reuses both default-off flags, current invitation and account policy, and exact studio/gallery identity. The authenticated account supplies the voter identity. Opening a proposal casts no vote. Each owner including the requester must explicitly approve. Silence never advances the proposal.
- The gallery lock serializes decisions with ownership changes. Account rows are locked in primary-key order. Require the exact nonempty snapshot, current revision and continuing requester membership. Each request retains one timestamped decision per owner UUID. Identical retries add no evidence. Conflicting responses cannot overwrite consent. A rejection immediately closes the proposal. A new proposal requires fresh decisions.
- Exact unanimous approval rechecks every registered owner's current eligibility. If a previous voter is unavailable, return 409 without committing the final ballot. Restore eligibility and retry or withdraw. Unanimity advances to review only. Pending and review are mutually exclusive open states, both withdrawable by the requester and invalidated by roster changes. Decision, activity and transition evidence commit together. No deletion, scheduling, media cleanup or automatic photographer authorization follows.
- Migration 0052_gallery_deletion_consent preserves existing requests and creates no inferred votes. Reverse migration would drop decisions and can conflict with new states. Preserve evidence and use reviewed forward remediation after use. C.5.3 must cover further withdrawal and concurrent mutation cases. Current eligibility is a point-in-time check. Revalidate all dependencies before any future execution. Existing destructive routes and the unresolved unowned-gallery policy remain unchanged.
- Python compilation passed. On a minimal Gallery baseline, PostgreSQL 16.2 applied migrations through 0052 with no isolated drift. Django 5.2.20 harness using simplified related models and dependencies ran the 22 deletion tests on PostgreSQL (22 passed including simultaneous approvals) and SQLite (21 passed, one row-lock skip). Full-project acceptance pending. Repeat the C.5.1 commands above with 22 deletion cases expected on PostgreSQL. No discretionary CI, merge or deployment.

## C.5.3 — ownership revision and consent withdrawal (2026-12-23)

Baseline b59f0c86, draft PR #1218. Owner supplied successful runs of 22 (20.102s), 22 (20.750s) and 40 (39.965s). The expected 38-case ownership run for C.5.2 remains unconfirmed.

- A current eligible approver may POST to galleries:withdraw_deletion_consent with invitation_id and request_id, confirm=yes and the exact ownership_revision. Both flags, active verified access, gallery identity, current owner membership and the actor's persisted approval are required. Withdrawal closes the entire pending or review proposal as revoked. Preserve all decisions and append a single attributable revocation event and gallery activity. Only the same revoker can replay that withdrawal. A new proposal needs a fresh submission key and new consent from everyone. Requester withdrawal and owner rejection retain their separate meanings.
- Gallery lock, ordered membership locks, account and invitation checks, then proposal lock serialize supported mutations. Check the full snapshot and revision independently. Detected persistent roster drift invalidates open proposals in the transaction even on an unavailable response. A wrong submitted revision alone cannot invalidate a valid request. Ordinary Gallery saves exclude ownership_revision on updates, including stale full saves. The noneditable field advances via existing atomic roster updates. Direct SQL and arbitrary queryset writes bypass model save protections. C.5.4 must revalidate current consent, identity, retention blockers and roster inside the execution transaction. No approval authorizes destructive work here. The existing deletion routes and policy for unowned galleries remain unchanged.
- Migration 0053_consent_withdrawal extends the lifecycle constraint and choices. Reversal with revoked history conflicts with the old constraint. Preserve evidence and use reviewed forward remediation. No discretionary CI, merge, deployment or activation.
- Python compileall passed. Django 5.2.20 isolated harness with simplified related models and dependencies passed 33/33 on PostgreSQL 16.2. Four concurrency tests passed three additional runs. SQLite passed 29 with four expected row-lock skips. Minimal PostgreSQL migration baseline through 0053 passed isolated drift checks. Full-project acceptance pending. Repeat C.5.1 Windows commands on local PostgreSQL, expecting 33 deletion, 38 ownership and 40 companion cases.

## C.5.4 — photographer review, retention and governed execution (2026-12-23)

Owner reported C.5.3 33/33 deletion tests (45.883s), 38/38 ownership (32.904s) and 40/40 companion tests (37.359s), 111 total. Base 7d04d871 on draft PR #1218. Owner confirmed studio deletion for never-owned galleries and mandatory passed explicit retention date plus photographer clearance for shared galleries.

- Always-on interlocks check the current roster, revision and ownership/request history before dashboard detail, mixed bulk, and archive permanent deletion (including financial soft deletion). Admin and Gallery ORM deletion also check shared history. Direct SQL, arbitrary queryset updates, manually erased ownership evidence and separate photo deletion paths remain outside this guarantee. A former shared gallery with an empty roster cannot use the legacy path or bypass nonempty consent. Escalate for governed remediation.
- Authenticated CSRF-protected POST to galleries:review_gallery_deletion using gallery public UUID and request ID. Existing ownership and proposal flags must both be true. Require confirm=yes and exact ownership_revision. Only the active verified photographer account for the studio may review. Reject owner/reviewer overlap. Action decline closes a review without deleting. Action set_retention accepts an ISO retention_until date today or later, never shortens a later date, and leaves review open. No automatic execution. Archive, expired access and inactive invites do not confer permission to execute.
- Action execute additionally requires GALLERY_DELETION_EXECUTION_ENABLED explicitly true (default off), exact gallery_name and retention_confirmed=yes. Only UNTIL_DATE strictly before the current local date with no pending schedule qualifies. The passed date is retained on the proposal. All flags remain off by default. Do not activate before integrated acceptance.
- Lock IW13 provisioning for execution, gallery, membership, accounts in stable order, studio and request. Recheck full nonempty roster, revision, explicit decisions, lifecycle events, current account, invitation and permission eligibility. Fail closed on orders, current pending ownership changes, incomplete uploads, additional unsupported branded/product/album assets, active gallery/biometric/unclassified IW13 holds, open or in-review participant privacy cases and linked biometric review/discovery evidence. No account deletion, statutory privacy fulfillment or override of missing approvals. Cooperative writers and database constraints remain essential.
- One transaction records the photographer outcome, persists existing storage cleanup intent, and removes the gallery through a scoped ORM interlock. Failed cleanup enqueue or protected dependencies roll back execution. Retained request, decisions, reviewer event and clearance date survive gallery removal. Identical authorized retries return the receipt without another dispatch. Executed means database removal and queued cleanup. Actual object removal depends on existing workers, retries and reconciliation. Existing shared cover originals remain outside automatic purge. C.6 asset-level qualification remains outstanding.
- Migration galleries 0054_governed_gallery_execution adds terminal states and clearance evidence. Reversal would lose evidence and conflict with terminal rows. Preserve history and use reviewed forward remediation. No production activation, manual CI, merge or deployment.
- Python compilation passed. Minimal Django 5.2.20 migration graph through 0054 passed PostgreSQL migration and drift checks. Isolated simplified harness exercised the real review and cleanup ledger code with stubbed surrounding infrastructure and no live provider. PostgreSQL 47 passed including five races, repeated races passed three more times. SQLite 42 passed with five expected skips. Three additional dashboard tests authored and syntax-checked only. Full-project validation pending. Run C.5.1 commands above expecting 47 deletion, 38 ownership and 43 companion cases on PostgreSQL. C.5.5 UI and C.5.6 integrated gates remain pending.

## C.5.5 — Gallery deletion management (2026-12-23)

Clients open Ownership & access from their gallery card. Registered owners can start a request, vote separately, see aggregate approval progress and their own decision, withdraw a pending request or revoke approval. A rejection or revocation closes the request. No individual voting roster is exposed.

Photographers open Client access → Manage gallery ownership. Review follows unanimous approval. The photographer may decline while retained or deliberately set or extend a date. No date automatically authorizes deletion. Permanent deletion requires an elapsed retention date, explicit clearance, gallery name and final confirmation. The service rechecks authority, ownership revision, votes, retention and dependencies under lock. The execution receipt is restricted to the executing actor and distinguishes access removal from queued cleanup. Never-owned studio galleries retain their existing path.

The panel requires both GALLERY_OWNERSHIP_MANAGEMENT_ENABLED and GALLERY_DELETION_REQUESTS_ENABLED. Execution also requires GALLERY_DELETION_EXECUTION_ENABLED. Defaults remain off. Native CSRF-protected POST forms opt into HTML feedback with presentation=ownership. Existing API consumers retain JSON responses. JavaScript adds duplicate-submit feedback only. No new migration.

Owner reported C.5.4 passing 47 + 38 + 43. C.5.5 adds eight tests. Isolated Django harness with simplified dependencies passed 55 on PostgreSQL, 50 on SQLite with five lock tests skipped. Chromium checked four rendered states at 320, 390, 768 and 1440 px with a simplified base template, keyboard disclosure, form validation and long names. Full application and live storage were outside this harness. Run the three C.5.1 test commands above on PostgreSQL expecting 55 + 38 + 43. Verify both real workspace entry points and feature-off behavior in integrated acceptance.

## C.5.6 — Integrated security, concurrency and browser acceptance (2026-12-23)

Owner reported C.5.5 at c10a9c84 passing 55 + 38 + 43 on Windows. C.5.6 keeps execution flags off by default and requires the original executing actor to remain active and verified when reading the private receipt. No migration. The explicit Chromium suite and regression suite share synthetic data setup in deletion_test_fixtures.py.

- Security regressions cover verification loss, disabling any gate after a form opens, duplicate execution fields, mixed bulk deletion of never-owned and formerly owned galleries, and protected deletion after ledger insertion. A late failure must roll back clearance, terminal evidence, ledger and post-commit dispatch.
- PostgreSQL races now include duplicate execution, decline versus execution and retention extension versus execution. Duplicate successful receipts must share one terminal event, one set of cleanup rows and one dispatch. A winning extension blocks the old execution form.
- Chromium uses separate authenticated sessions, live CSRF submissions and local requests only. It checks five widths (320, 390, 768, 1024, 1440), keyboard focus and validation, guest and disabled states, retention and decline without JavaScript, withdrawal against an open studio form, fresh unanimous approval, execution and receipt isolation. Only synthetic galleries are used. Broker dispatch is intercepted. The browser starts at the two ownership URLs. Separately verify the client gallery card and photographer Client access links in the full workspace.

Isolated harness results: Python compilation passed. PostgreSQL 63/63 and three more runs of eight races passed. SQLite 55 passed with eight expected row-lock skips. Chromium 3/3 passed with a live Django server on PostgreSQL. Harness used simplified surrounding models, URL configuration, base template and infrastructure. No provider or production operation was performed. Full application acceptance is pending.

Run the C.5.1 regression commands on local PostgreSQL with config.settings_test expecting 63 + 38 + 43. Also run system and migration checks and the separate explicit browser gate below. It requires Playwright Chromium and the isolated test database guard (local test_ database). Missing dependencies are failures, not skips.

```cmd
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.galleries.deletion_browser_acceptance --settings=config.settings_test --noinput -v 2
```

Expect three browser passes and 147 total tests with no skips before local acceptance. Keep discretionary CI frozen. Required release gates, activation, merge and deployment remain separate decisions.

### C.5.6 browser correction (2026-12-23)

Windows at 4383a6f3 passed 63 + 38 + 43. Two of three browser scenarios failed the zero-page-error assertion. Client ownership already requests the lightweight client asset set. Its body must carry the client dashboard class so theme.js keeps navigation and skips absent marketing plug-ins (WOW, Swiper and others). The shared Isotope initializer must skip portfolio setup on pages with no grid while preserving independent slider effects. No page errors are filtered.

Reproduced both reported errors with the shared scripts in the isolated live-server harness. After correction all three Chromium scenarios passed with the repository theme, plug-ins, styles and pointer markup in a simplified base. Separate Chromium checks exercised pages with and without a grid, slider event binding, load more and filter counts. Node syntax check passed. Rerun the explicit browser command above on Windows for full application acceptance. No changes to server authorization, deletion workflow, settings or schema.

### C.5 local test acceptance — 2026-12-23

Owner reported the Windows Chromium rerun passing 3/3 in 51.248s after the 34df84c6 browser correction. Together with the 63 deletion, 38 ownership and 43 companion tests at 4383a6f3, all 147 planned tests passed across the two runs. No single-revision rerun of all suites is claimed. This closes targeted C.5 testing. C.6 still needs individual and bulk photo removal bypass review. Production activation and required release checks remain separate.

## C.6.1–C.6.6 — Governed asset removal (2026-12-23)

Owner policy requires unanimous registered-owner consent, independent photographer execution and explicit retention clearance for permanent removal in shared or previously owned galleries. Allow reversible organization and visibility. Govern album deletion and block original replacement.

### C.6.1–C.6.4 — Destructive paths and interlocks

| Surface | Enforcement |
| --- | --- |
| Workspace gallery_photo_action and gallery_photo_bulk_action | Preserve studio scoping and dispatch permissions. Lock the authorized gallery and selection, deny shared or historic ownership before cleanup, counters or deletion. Never-owned studios retain the ordinary path. |
| Workspace album_action and Django album admin | Recheck gallery and collection. Protect admin instance and bulk deletion, including mixed selections. Album removal deletes memberships only. |
| Album move, add, membership removal, photo visibility, transfer dismissal, retry and cover selection | Preserve existing permission checks and reversible operations. These do not authorize destroying an original. |
| GalleryPhoto and Album ORM | Reject unauthorized instance, queryset and cascade deletes. Block identity-changing saves and updates for protected parents. Disallow conflicting asset upserts and direct original FieldFile deletion or replacement on persisted records. New uploads use independent keys. |
| Whole-gallery removal | Existing parent interlock remains authoritative for the cascade. An executed asset request cannot authorize a gallery cascade. |
| Storage ledger and worker | Validate studio and gallery key prefixes. Block cleanup of referenced originals and matching live variants. Keep cleanup dispatch after transaction commit. No provider calls in the review transaction. |

Scope covers application paths and supported ORM operations. Direct SQL, private ORM internals, privileged provider administration and changes outside these services are outside this gate. A previously owned gallery without an eligible roster remains protected.

### C.6.5 — Selection, consent and execution

Use Ownership & access for registered clients and Manage gallery ownership for the independent photographer. The additional Django setting GALLERY_ASSET_REMOVAL_ENABLED must be exactly True and defaults off. C.5 gates still apply. Protection of direct destructive paths stays on with every flag off. No environment variables or production settings were changed.

Migration galleries.0055_asset_scope adds nullable JSON evidence. Existing null rows represent whole-gallery requests. Deploy the schema and scope-aware code everywhere before considering asset intake. Never run older, scope-unaware review handlers against asset requests. Keep execution disabled during upgrades and rollback. Preserve evidence if rolling back.

A separate POST endpoint accepts 1–50 unique positive IDs of one kind per request. The picker uses pages of 50 visible completed photos or non-hidden albums without separate cover files. Each page submits its own selection. The cap limits lock and review size. Unavailable content and unsupported dependencies fail closed. The original gallery endpoint rejects asset fields. One open request per gallery covers both workflows.

The immutable scope records kind, ordered IDs and a digest of the original identity or album identity. It stores no filenames or keys. The digest binds displayed scope to votes and independent review. It never grants access. C.5 rechecks the roster, ownership revision, current eligibility, explicit ballots, review evidence, retention through the entire local date, typed gallery name, clearance, holds, orders, uploads and pending ownership changes. A changed selection cannot execute. Rejection, revocation, withdrawal and retry use the same ledger. Album removal preserves originals and storage counters. Photo execution removes only the approved selection, updates counts and storage, queues original and derivative cleanup, and refreshes the card after commit. The receipt distinguishes selection removal from gallery removal. Completion of storage work still depends on the worker.

### C.6.6 — Acceptance

Python compilation passed. A minimal migration graph applied 0055 on isolated PostgreSQL with no detected drift. Isolated PostgreSQL passed 89 tests (19 asset, 63 gallery deletion, six cleanup and one workspace route test). Chromium passed all four scenarios including sequential album and photo approvals. The harness uses simplified surrounding models, permissions, URLs, base markup and infrastructure, extracted workspace handlers and shared theme assets. No live provider was exercised. Windows test results are recorded below.

Run these from the repository root with local PostgreSQL and Playwright Chromium. Expect 19 + 63 + 38 + 50 + 4 = 174 tests with no skips. Test database migrations are automatic.

```cmd
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps/galleries/tests --pattern=test_asset_removal.py --settings=config.settings_test --noinput
python manage.py test apps/galleries/tests --pattern=test_gallery_deletion_requests.py --settings=config.settings_test --noinput
python manage.py test apps/galleries/tests --pattern=test_gallery_ownership*.py --settings=config.settings_test --noinput
python manage.py test apps.galleries.test_bulk_gallery_storage_deletion apps.galleries.test_storage_cleanup apps.accounts.tests.test_account_erasure apps.accounts.tests.test_account_settings apps.internal_ops.test_iw13_governance --settings=config.settings_test --noinput
python manage.py test apps.galleries.deletion_browser_acceptance --settings=config.settings_test --noinput -v 2
```

### C.6 local test acceptance — 2026-12-23

The owner reported all five Windows suites passing for the C.6.1–C.6.6 batch. The PR candidate was fac420f3. No skips were reported.

| Suite | Passed | Seconds |
| --- | ---: | ---: |
| Asset protection and concurrency | 19 | 26.094 |
| Gallery deletion | 63 | 76.890 |
| Ownership | 38 | 30.138 |
| Storage, account erasure and governance | 50 | 35.266 |
| Chromium | 4 | 70.575 |
| Total | 174 | 238.963 |

This closes local test acceptance. The test logs do not establish that migration 0055 was applied outside the test database. Release checks and feature activation remain separate.

## C.7 — Integrated qualification and handover (2026-12-23)

C.7 evaluates C.4–C.6 together. It grants no permission for irreversible account erasure, feature activation, a merge or production changes.

### C.7.1–C.7.3 — Authority, erasure and concurrency

- Registered owners and the independent studio principal retain separate authority. Guest access never grants execution. The request scope, owner revision, unanimous decisions, retention clearance and current dependencies are checked on the server. A general edit of a protected gallery locks the parent and leaves the retained dates, schedule, studio identity, deletion marker and media counters to their dedicated writers. The gallery admin displays these as read-only. Archive and restore preserve the protected retention terms. Direct archive retention edits reject a mixed batch before updating any row. Existing studio-only retention controls remain available for never-owned galleries.
- A subject can still refer an erasure request while ownership dependencies exist. Retain the account and gallery relationships, assess counts and follow IW13 review. An open participant case blocks destructive execution. A nonparticipant referral alone does not block the gallery. Keep review, decline and consent withdrawal available. The photographer receives generic feedback without subject, ticket or case details.
- Execution and privacy intake share the provisioning lock. The gallery lock serializes execution, ownership acceptance and retention extension. Intake first blocks execution. Execution first leaves its durable cleanup intent intact and permits subsequent intake. Nomination acceptance invalidates the old consent. If an extension wins, the original execution form cannot remove content.

### C.7.4 — Cleanup and recovery

Within the deletion transaction, verify every required key against a pending, non-exhausted ledger row for the correct backend, studio and gallery. A uniqueness collision with a completed, exhausted or mismatched row must abort the destructive transaction. Never treat an old successful queue record as proof of a new cleanup. Execution receipts confirm database removal and queued work only.

1. For failed dispatch, check the broker, worker and periodic cleanup schedule. Leave committed ledger rows in place. Let the existing retry process resume. Do not resubmit a destructive request to force a retry.
2. For repeated provider errors, inspect aggregate counts and restricted operator evidence. Confirm backend, environment, owner, live references, retention obligations and independent storage state before authorized reconciliation. Never reset attempts or remove ledger evidence blindly.
3. Late derivative generation may rearm deterministic variants. It must leave the completed original alone. Verify pending and exhausted counts after recovery. An empty ledger does not prove absence of provider-side orphans. Provider inventory and restoration rehearsal require independent evidence.

### C.7.5 — Windows acceptance

Use a local PostgreSQL test database and installed Playwright Chromium. Run from the project root. The integrated suite and browser gate are explicit modules. Expected test counts are 13 + 19 + 63 + 38 + 51 + 5 = 189 with no skips.

```cmd
python manage.py check --settings=config.settings_test
python manage.py makemigrations --check --dry-run --settings=config.settings_test
python manage.py test apps.galleries.governance_acceptance --settings=config.settings_test --noinput
python manage.py test apps/galleries/tests --pattern=test_asset_removal.py --settings=config.settings_test --noinput
python manage.py test apps/galleries/tests --pattern=test_gallery_deletion_requests.py --settings=config.settings_test --noinput
python manage.py test apps/galleries/tests --pattern=test_gallery_ownership*.py --settings=config.settings_test --noinput
python manage.py test apps.galleries.test_bulk_gallery_storage_deletion apps.galleries.test_storage_cleanup apps.accounts.tests.test_account_erasure apps.accounts.tests.test_account_settings apps.internal_ops.test_iw13_governance --settings=config.settings_test --noinput
python manage.py test apps.galleries.deletion_browser_acceptance --settings=config.settings_test --noinput -v 2
```

The isolated PostgreSQL harness passed 103 tests including the 13 integrated cases and two workspace route tests. All three new races passed three additional runs. Chromium passed five scenarios including erasure referral, generic studio hold feedback, decline and owner status. Python compilation passed. The harness uses simplified models, identity/audit services, routing, workspace access and page shell with extracted application handlers, shared assets and simulated provider/dispatch. Windows acceptance is recorded below. Expected failure-injection log messages are separate from the final test runner outcome.

### C.7.6 — Activation preflight

On a verified local development database run `python manage.py check_gallery_governance --strict`. This command reads the configured database outside Django's disposable test runner. It emits only flags, aggregate counts and blocker codes. It checks PostgreSQL row locking, migration 0055, the Executive provisioning lock, Boolean flag dependencies, open request identity/revision drift and exhausted cleanup. Pending counts include exhausted rows. A nonzero exit calls for investigation. Zero blockers do not establish activation approval, backup health, broker delivery or provider reconciliation.

Before enabling anything, verify the complete migration graph, a recoverable backup, scope-aware code on all web and worker instances, required CI, worker readiness and signed operational approval. Keep execution off while checking ownership and request behavior. Asset intake also requires GALLERY_ASSET_REMOVAL_ENABLED. Enable execution only as a separate authorized decision. During an incident turn execution off first, preserve withdrawal access where safe, reconcile in-flight requests and committed jobs, and retain the schema and ledger. Never roll back to scope-unaware handlers with asset requests present. No settings were enabled in C.7.

### C.7.1–C.7.6 local acceptance — 2026-12-23

The owner reported all 189 Windows tests passing for the 661f861c candidate with no skips reported.

| Suite | Passed | Seconds |
| --- | ---: | ---: |
| Integrated governance | 13 | 30.636 |
| Asset removal | 19 | 23.463 |
| Gallery deletion | 63 | 94.581 |
| Ownership | 38 | 35.379 |
| Storage, accounts and governance | 51 | 44.690 |
| Chromium | 5 | 96.278 |

The local development database passed `python manage.py check_gallery_governance --strict` with no blockers. Open requests, open asset requests, stale requests, pending cleanup and exhausted cleanup were all zero. Ownership management, deletion requests, deletion execution and asset removal were all disabled. This closes local qualification. The C.7.6 release checks remain outstanding.

## C.8 — Controlled local activation and end-to-end acceptance (2026-12-23)

### C.8.1–C.8.2 — Environment and activation

Only explicit use of `config.settings_gallery_uat` reads `LUMISPIXEL_GALLERY_UAT_STAGE`. Ordinary settings stay unchanged. An unset stage means off. Unknown values fail startup. The profile requires DEBUG, dev gallery environment, local gallery and upload storage, and loopback PostgreSQL named lumispixel_uat or lumispixel_local. It limits peer addresses and hosts, separates cookies and uses process-local mail, broker and cache. Delivery and background jobs are outside this rehearsal.

| Stage | Ownership | Gallery requests | Asset requests | Governed deletion execution |
| --- | --- | --- | --- | --- |
| off | Off | Off | Off | Off |
| ownership | On | Off | Off | Off |
| review | On | On | On | Off |

Use an isolated, migrated, synthetic local database and media directories. Check the actual database destination and disconnect tunnels, proxies, live credentials and workers. Do not expose runserver externally. A local hostname alone cannot establish isolation. These sessions make real local changes including ownership transfers. Existing studio-only controls for never-owned galleries remain available. Use only disposable fixtures. Keep the C.7.6 release gates for any shared environment.

From Windows CMD in the activated environment, verify the checkout and run the regression and full-shell browser gates first.

```bat
git branch --show-current
git rev-parse HEAD
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test apps.galleries.activation_acceptance apps.galleries.governance_acceptance --settings=config.settings_test --noinput
python manage.py test apps/galleries/tests --pattern=test_asset_removal.py --settings=config.settings_test --noinput
python manage.py test apps/galleries/tests --pattern=test_gallery_deletion_requests.py --settings=config.settings_test --noinput
python manage.py test apps/galleries/tests --pattern=test_gallery_ownership*.py --settings=config.settings_test --noinput
python manage.py test apps.galleries.test_bulk_gallery_storage_deletion apps.galleries.test_storage_cleanup apps.accounts.tests.test_account_erasure apps.accounts.tests.test_account_settings apps.internal_ops.test_iw13_governance --settings=config.settings_test --noinput
python manage.py test apps.galleries.deletion_browser_acceptance --settings=config.settings_test --noinput -v 2
python manage.py check_gallery_governance --strict
```

Expect 24, 19, 63, 38, 51 and 8 cases respectively after the isolated profile update. Investigate skips or errors. Inspect all four baseline flags and record the five counts. Then use a dedicated CMD session.

```bat
set "LUMISPIXEL_GALLERY_UAT_STAGE=ownership"
python manage.py check_gallery_governance --strict --settings=config.settings_gallery_uat && python manage.py runserver 127.0.0.1:8018 --settings=config.settings_gallery_uat --noreload
```

Stop with Ctrl+C before changing stages. Repeat the command with the stage set to review. Inspect the flag matrix before interacting. Use distinct browser profiles for a photographer and two verified, onboarded clients with active invitations to a published test gallery.

#### Dedicated local database for developers using remote storage or pooling

In a dedicated Windows CMD session, use the following sequence before starting the server when ordinary development settings use B2 or a remote database. Keep isolation set for every stage including rollback. Close the session after use. The fixed database lumispixel_uat must already exist on the same loopback PostgreSQL instance as the local tests. Use a synthetic database only.

```bat
set "LUMISPIXEL_GALLERY_UAT_ISOLATED=1"
set "LUMISPIXEL_GALLERY_UAT_STAGE=ownership"
python manage.py check --settings=config.settings_gallery_uat
python manage.py migrate --settings=config.settings_gallery_uat --noinput
python manage.py check_gallery_governance --strict --settings=config.settings_gallery_uat
python manage.py prepare_gallery_uat --settings=config.settings_gallery_uat
python manage.py runserver 127.0.0.1:8018 --settings=config.settings_gallery_uat --noreload
```

Stop on any error. Verify ownership alone is enabled. The profile uses TEST_DB_HOST, TEST_DB_PORT, TEST_DB_USER and TEST_DB_PASSWORD with local test defaults. It discards inherited pool options and remote storage configuration, uses local files under ~/.lumispixel-uat and requires DEBUG and dev storage environment. It never targets the test runner database. Do not put live data in the rehearsal environment.

Run prepare_gallery_uat once. Enter a new disposable password twice in the hidden prompt. It creates studio@example.test, jessica@example.test and michael@example.test in a single transaction. It refuses existing accounts and never grants staff rights. These identities are already verified. Create a new synthetic gallery in the photographer workspace. Use in-app invitations and separate browser sessions. No external email is needed.

### C.8.3–C.8.7 — User acceptance checklist

1. Photographer opens Client access and Manage gallery ownership. Nominate a client. Check the invitation and roster. Reload to verify a single pending nomination. Verify an unrelated studio cannot reach the roster.
2. Check client ownership acceptance, decline on a separate fixture, multi-owner relinquishment and final-owner protection. Propose a replacement. Have the recipient accept, withdraw and invalidate an already open studio approval form. Repeat with fresh consent and independent approval. Verify one ownership revision change for the transfer and unchanged viewing access.
3. In review, request whole-gallery and selected-content removal on separate fixtures. Verify scope, unanimous approval, original preservation, consent withdrawal, rejection and unavailable execution. Exercise permanent execution only with the isolated Django browser tests, expired retention, independent clearance and mocked cleanup dispatch. Never enable execution manually.
4. Check Account settings → Security for last-owner guidance and Help Center referral. Check that an unresolved dependency permits intake. Verify a pending privacy hold blocks execution while decline stays available. Retain all records and avoid real tickets. Full personal erasure remains deferred.
5. Review keyboard focus, form validation, long names, private messaging, no-script navigation and layouts at 320, 390, 768, 1024 and 1440 px. Record browser, commit, widths, outcomes and aggregate counts without identifiers.

### C.8.8 — Rollback

Stop runserver, clear the process variable and verify both profiles.

```bat
set "LUMISPIXEL_GALLERY_UAT_STAGE="
python manage.py check_gallery_governance --strict --settings=config.settings_gallery_uat
python manage.py check_gallery_governance --strict
```

Expect all flags false. Restart the off profile at the same address for stale-form checks. An old mutation must be refused and controls must disappear after refresh. Reconcile counts against deliberate test actions. Disabling controls preserves existing owners, open requests, votes, audit events and committed jobs. Resolve authorized open synthetic requests by withdrawal or rejection in review before final shutdown. Do not reset ledgers or reverse migrations. Record evidence and stop on a blocker. Production and CI require separate authorization.

### C.8 Windows automated acceptance — 2026-12-23

The owner reported 200 passing tests across six suites with no skips reported. The draft PR candidate was c2725daf. The console excerpt did not include the local Git SHA, Django system check or migration drift check.

| Suite | Passed | Seconds |
| --- | ---: | ---: |
| Activation and integrated governance | 22 | 35.401 |
| Asset removal | 19 | 23.397 |
| Gallery deletion | 63 | 89.056 |
| Ownership | 38 | 26.694 |
| Storage, accounts and governance | 51 | 38.337 |
| Chromium | 7 | 117.603 |

The ordinary settings preflight `python manage.py check_gallery_governance --strict` returned no blockers. All four flags were false. Open requests, open asset requests, stale requests, pending cleanup and exhausted cleanup were zero. Manual ownership and review sessions, rollback verification and release gates remain pending.

### C.8 isolated upload correction — 2026-12-23

The upload queue always attempted direct B2 multipart initiation. Local storage rejected this with HTTP 502 before a multipart record was created. The queue now selects the authenticated Django file POST for local storage. It preserves CSRF, validation, studio scope, quota and activity recording. B2 keeps direct multipart without transport fallback.

In isolated UAT only, new originals use the canonical originals directory. A single background thread runs committed photo and cover derivative jobs using the local private store. Keep the process running until previews finish. The UAT URL configuration serves only signed, unexpired display variants over loopback. Originals cannot be read through this route. Restarting rotates the local signing key, so refresh open pages. This rehearsal does not qualify remote storage or broker delivery.

Run these separately with the local PostgreSQL test configuration.

```bat
python manage.py test apps.galleries.upload_uat_acceptance --settings=config.settings_test --noinput -v 2
python manage.py test apps/galleries/tests --pattern=test_multipart_upload_api.py --settings=config.settings_test --noinput
```

Restart the isolated ownership server as above, without repeating account setup. Hard refresh Upload Queue, verify existing gallery contents, then upload one small synthetic JPEG. Expect a 201 queue POST and a visible thumbnail after processing. A local upload must not initiate a B2 session. Check the gallery before retrying interrupted uploads. Continue with two client invitations once the photograph appears.

### C.8 upload acceptance fixture correction — 2026-12-23

The Windows live-server run at the upload gate returned HTTP 500 on the queue GET. The Free plan was present without its storage_bytes allowance after the transaction test database flush. The earlier reduced harness stubbed the quota lookup. The upload suite now restores the missing 5 GiB numeric Free allowance from billing migration 0002 in each isolated fixture before studio creation. A fourth test checks that an upload one byte over quota leaves photo and byte counts unchanged. No change to runtime billing or the persistent UAT database.

The reduced PostgreSQL and Chromium harness reproduced the configuration error with the repository billing models, services and storage quota query. All four cases then passed in normal and reverse order. Rerun the upload acceptance command above on Windows. Add `--reverse` to verify order independence.

### C.8 multipart regression alignment — 2026-12-23

The owner reported 4/4 Windows upload acceptance tests passing in 17.572 seconds. The separate 14-case multipart suite reported three errors. All three completion cases still patched the former byte reader. They now supply fresh seekable streams to the current view binding and check the object key and stream closure on success, invalid image bytes and MIME mismatch. Existing cleanup and quota assertions remain. All 14 passed in a reduced PostgreSQL harness with the repository multipart handlers and mocked provider calls. Repeat the Windows multipart command above before closing this gate.

### C.8 client ownership page and gallery actions — 2026-12-23

Windows multipart acceptance passed 14/14 in 14.155 seconds. The owner supplied a screenshot of the single-owner page and requested the shared dashboard and library card upgrade.

Cards show Owner or Guest using a user-scoped existence check. The three-dot disclosure links to gallery details and management, preserves the existing CSRF-protected archive or restore form and uses the same visibility gate as the deletion panel. Owner transfer and relinquishment shortcuts require management. Guests can review personal access removal. Only eligible registered owners see deletion review. An existing open request replaces the new request shortcut with Review removal request. All sensitive links navigate to the existing review page and preserve explicit confirmation, ownership checks, unanimous consent and independent review. No role or request flags are supplied by the browser.

The client page presents a gallery summary, role, viewing expiry and separate action forms. Test the dashboard and library at 320, 390, 768, 1024 and 1440 px. Verify native keyboard navigation, Escape focus return, archive and restore, owner and guest isolation, pending request visibility and both kill switches. In the dedicated UAT shell use the ownership stage first. After stopping the server, set LUMISPIXEL_GALLERY_UAT_STAGE to review, repeat the strict preflight and restart with the same isolated settings to see the request option. Execution must remain disabled.

```bat
python manage.py test apps.galleries.deletion_browser_acceptance --settings=config.settings_test --noinput -v 2
python manage.py test apps/galleries/tests --pattern=test_gallery_ownership*.py --settings=config.settings_test --noinput
python manage.py test apps/galleries/tests --pattern=test_gallery_deletion_requests.py --settings=config.settings_test --noinput
```

### C.8 keyboard focus correction — 2026-12-23

The Windows client card journey failed on Escape. Adding the account trigger to the reduced Chromium shell reproduced the failure. The theme handler focused closed account menus and displaced the gallery toggle. The theme now restores focus only for an open account menu. Each gallery disclosure handles Escape locally while open. The browser test tabs to the first action, verifies dismissal and focus return, then checks a second Escape leaves focus intact.

The reduced PostgreSQL and Chromium suite passed 8/8 with the account trigger present. A separate keyboard check at 320 and 1440 px covered two gallery cards, the open account dropdown and an unrelated control. Both scripts passed node --check. The owner subsequently reported all eight Windows Chromium tests passing in 139.225 seconds on test_lumispixel_local. This closes the automated keyboard regression gate. Manual owner and guest review remains pending.

### C.8 client gallery card refinement (2026-12-23)

The dashboard and gallery library share a title row with a right-aligned 44 px actions toggle. The menu expands below the title, keeping the cover visible. View gallery details opens the existing invitation-scoped page where Photographer and Studio name appear together. Ownership & access uses a light secondary button alongside Open gallery. Below 640 px the gallery grid uses one column to keep both actions readable.

The reduced PostgreSQL and Chromium environment passed all eight deletion_browser_acceptance tests in 45.445 seconds. The card test checks the toggle position, menu bounds, button styling and height, keyboard behavior and details navigation. Widths include 320, 390, 768, 1024 and 1440 px. Repeat on Windows with python manage.py test apps.galleries.deletion_browser_acceptance --settings=config.settings_test --noinput -v 2. Manually check owner and guest cards on both surfaces with real covers. No authorization or feature flag changes.

### C.8 gallery footer height regression (2026-12-23)

Loading the CSS imports from main.css reproduced the Windows Owner failure at 768 px. The inherited 28 px line height and 20 px vertical padding made Open gallery 48 px high beside a 44 px ownership action. Both now use a 1.35 line height with a 44 px minimum. The card test reports individual metrics by role and viewport, retains the one-pixel alignment tolerance and enforces the minimum height.

Intermediate runs encountered unstable native controls without JavaScript. Client pages now respect reduced motion for document scrolling and transitions. The reduced PostgreSQL/Chromium harness with imported styles passed all eight tests in 87.485 seconds. Recheck on Windows with python manage.py test apps.galleries.deletion_browser_acceptance --settings=config.settings_test --noinput -v 2.

### C.8 gallery actions dialog (2026-12-23)

The shared card keeps a 44 px target with smaller dots and 6–8 px top padding. A native modal presents the existing scoped actions with a gallery name, close button, backdrop dismissal and Escape. The original disclosure works without JavaScript or dialog support and remains usable if opened before script initialization. Archive and restore checks wait for navigation. Verify both surfaces and keyboard focus on Windows with python manage.py test apps.galleries.deletion_browser_acceptance --settings=config.settings_test --noinput -v 2.

### C.8 modal initialization (2026-12-23)

Both client entry points request versioned card CSS and JS. A disclosure opened before deferred initialization now opens in the modal when the script arrives. Native inline access remains available without scripts. Chromium checks cover early click and reopen in isolation, plus the library and dashboard modal state in the card test.

### C.8 anchored gallery actions (2026-12-23)

Supersedes the centered dialog. The native disclosure floats 4 px below the title, aligned to the right of the title row. The photo and event information stays in place beneath it. Outside clicks, focus leaving the disclosure and Escape dismiss it with JavaScript. Without scripts the summary toggles the same action list. The browser journey checks placement, unchanged height, dismissal, permissions and navigation on the shared surfaces.

### C.8 gallery action icons (2026-12-23)

The popover uses shared color tokens for blue details and transfer, green ownership and restore, amber relinquishment, slate archive and red destructive icons. Labels remain explicit. Dashboard and library request the refreshed stylesheet.

### C.8 responsive All galleries (2026-12-23)

The library keeps gallery details below the cover and the action popover anchored to the title. Status links use existing invitation counts and preserve submitted search and sort. Submit search with Enter or the magnifier. Sort changes submit the GET form, with Apply available without scripts. Pagination and invitation scoping remain server-side. A single result is centered. The grid allows two columns from 700 px and three from 1024 px. The dashboard keeps its existing layout.

Reduced PostgreSQL and Chromium passed nine tests in 74.094s. The new test covers single-card geometry at 320, 390, 768, 1024 and 1440 px, archive filtering, empty results, search and sorting. Run python manage.py test apps.galleries.deletion_browser_acceptance --settings=config.settings_test --noinput -v 2 on Windows. Review populated covers and multiple cards in UAT.

### C.8 left-aligned library (2026-12-23)

Each page starts in the leftmost column. Previous and Next remain visible with the page position for nonempty results. Links preserve search, scope and sort across 12-item pages. Verify the 13-gallery case with python manage.py test apps.galleries.deletion_browser_acceptance --settings=config.settings_test --noinput -v 2.

### C.8 client Ownership & access

Back to All Galleries sits above the title. The cover stacks above the mobile summary. Matching photographer and studio values share one field. Open gallery uses the existing authenticated invitation endpoint. Native details keep actions keyboard accessible without scripts. With scripts, transfer, relinquishment, guest removal and new deletion request fragments expand their corresponding forms. Existing votes, progress and retention gates remain in the deletion panel. Pending invitations and withdrawal use the same scoped POST forms.

Isolated Django template and Chromium checks covered five widths (320–1440), deep links, disabled actions, pending requests, keyboard operation and guest isolation. Run python manage.py test apps.galleries.deletion_browser_acceptance --settings=config.settings_test --noinput -v 2 for integrated validation.

### Ownership card layout

The back link sits above two separate workspace cards. The first groups the title with the gallery summary. The second groups the management heading, role notice and expandable controls. The conditional deletion panel stays separate. Existing fragment IDs remain unchanged.

### Gallery & content deletion presentation

The client card groups eligible photos, albums and whole-gallery requests. The first two use amber action rows. The red row explains the scope of permanent gallery deletion. Selection is page-local and pagination reopens the chosen picker. Native checkboxes, consent, revision, request token and separate votes remain required. Pending requests show aggregate approvals, outstanding count and eligible withdrawal controls.

Owner and studio review render the resolved selection. Photo tiles use GalleryPhoto.thumbnail_url after visibility, tenant and gallery checks, never the original variant. If signing or display fails, the photo number remains available. No filenames appear as tile labels. Only album names and IDs are displayed for album removal. Removing an album preserves its photos.

Run the asset removal and deletion browser suites on Windows. Verify real private thumbnail delivery with isolated local UAT in review mode, including failure fallback and guest isolation. Do not enable execution.

### Ownership browser regression

Read the photo fixture before entering sync_playwright. Fragment navigation waits for the target disclosure to open and its form to become visible. The keyboard helper checks closing and reopening when a reload has already expanded the deletion action. No async safety override or workflow changes.

### Content removal photo previews

The checkbox uses a 15 px control with a 40 px photo label target. The separate preview link opens a native dialog or follows the signed display URL in a new tab without JavaScript. The bounded picker and resolved review selection use the same tenant and viewing checks for thumbnail and preview variants. No original variant is requested. Closing or opening a preview does not submit a form or change the selection.

### All galleries card

Back to Dashboard sits above one workspace card containing the title, filters, grid and pagination. Status labels use 12–14 px type with 44 px targets. Card overflow stays visible for action popovers.

### Shared client library width

The library inherits the dashboard container width and gutters. Library rows fit three cards at 1024 px and above, two from 700 to 1023 px, and one below 700 px. The library browser test compares the actual dashboard gallery section and library card edges.

### C.8 client dashboard

The dashboard keeps the existing gallery card and ownership controls. Its event form resolves a gallery slug or public UUID only within the verified client's available invitations and redirects to the existing invitation access check. Missing and ambiguous matches share an error. No new access credential is issued by the dashboard.
Selfie upload requires existing feature gates, shared throttling configuration, active permission and explicit per-search consent. The API retains authority and the inline panel reports a match count only.

Both discovery panels use the same responsive layout. Search controls and their actions align horizontally on desktop and stack on mobile. Disabled or unapproved selfie search exposes no file input.

### Client Access — invitation review

The gallery photographer sees pending relinquishments and transfers under the requesting client's Actions. The light also opens this row. Red flashes for review (steady with reduced motion), amber waits for consent and green briefly confirms a recorded review. A request without a matching invitation remains reviewable below the table. Email matches group the UI only. Authorization and execution use the existing locked gallery, user, request and transfer records. The source parameter selects a fixed return route only. The roster remains available for history, deletion and fallback. New request and response notifications target the gallery-scoped review in Client Access. No change to client consent, erasure, quorum, audit or deletion invalidation rules.

### Client Access — removal in the requesting client's invitation

Owner consent, photographer review, and the private execution receipt remain distinct. The existing studio deletion panel is included once, after the requester's ownership controls. Only the authorized studio reviewer sees selected assets. Invitation email groups the display only. A missing invitation falls back to review below the table. The roster remains available for compatibility and no-script access. The combined count includes an open removal once. Actionable requests take precedence over amber consent and retention waits and brief completion feedback. The workspace tab signals actionable reviews on page load. The final affirmative vote creates one in-app notification pointing to the request, without asset identifiers or media URLs.

The invitations presentation returns non-execution commands to a fixed workspace URL. Successful gallery deletion returns to All Galleries with a temporary confirmation. Selection removal from Client Invitations returns to the expanded row. The private receipt remains restricted to the executing reviewer. Reuse the asset fingerprint, scoped preview URLs, owner revision and locked decision, retention, cleanup and audit paths. No removal is automatic.


### C.8 acceptance review — 2026-12-24

Owner-reported isolated UAT passed scenarios 1–5 and 6A–6H, including unanimous consent, rejection, withdrawal, ownership revision invalidation, retention, selection removal and full deletion. Two fresh uploads displayed automatically after the isolated worker routing fix. Invitation acceptance refreshed for both owners. These observations do not establish physical media cleanup or production readiness.

Use the explicit Personal PostgreSQL and Chromium suites in Django CI. Keep the ordinary profile disabled. The opt-in deletion profile is restricted to local rehearsal. No production data or flags are part of acceptance.
