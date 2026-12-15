# IW10.18.1 — Premium Storage Operations Experience

All nine established section URLs, capabilities, filters, independent signed
cursors and 50-row page limits are retained. Navigation groups are visible
without requiring a JavaScript menu. Overview replaces duplicate destination
cards with four KPIs, committed-byte composition, exception links and a
history entry point; the two additional aggregate statements use the existing
multipart and deletion predicates. Counts are fleet-wide; record search is
limited to the paginated previews. Overview retains the original context and
query budget (25 maximum, growth <= 1); gallery preview shows five initially
with remaining current-page records expandable. No new provider calls.

Workspace directory displays committed utilization, reserved bytes, remaining
capacity and status. Bars are clamped but exact percentages are not; missing
numeric allowances show unknown progress. A selected workspace opens a
bookmarkable native drawer (inspect query), with a bounded top-five billed
gallery reconciliation preview, ownership exceptions and full reconciliation
link. Exact workspace selection is validated; no per-row reconciliation
queries or data provision. A customer profile link requires both existing IW6
capabilities. Drawer falls back to an expandable detail section without
dialog support; shared native dialog handles Escape, backdrop and focus.
Selection starts a fresh directory page; no stale cursor is reused.

Gallery bars are relative to the largest gallery on the current page, not
quota percentages. Physical inventory shows current/retained bytes and asset
shares only when observed; missing, partial and stale coverage remain
explicit. Upload and deletion sections share lifecycle navigation and
clickable state counts, preserving separate photo and multipart populations.
History suppresses empty plots but retains exact daily evidence tables;
no stock backfill, new collection or forecasting. Evidence list moves
technical details into the existing native drawer with HTML fallback.

Storage-only CSS/JS; no global clipping, no data schema changes, no provider
mutation, payment activation or changes to other module styles. Focused
functional tests cover exact selection, no N+1 reconciliation, privacy,
permission boundaries, missing evidence and existing query budgets. Existing
four-width browser suite now seeds a gallery, mismatched counter, stale
multipart reservation and exhausted deletion before Playwright starts.
All existing assertions retained. New visual acceptance requires a local
browser run; enterprise scale remains Batch G gate.

## IW10.18.2 — refinement and visual quality

Storage-only explicit foreground/background pairs address the white title
and legacy dark button styles. Compact wrap-capable navigation retains all
nine direct links rather than requiring a dropdown or hover interaction.
Overview balances the composition and exception panels, adds completed
session context from the existing health aggregate, and surfaces a five-row
capacity preview. Remaining current-page records remain expandable.
No fleet-wide utilization is inferred from the sampled workspace page.

Multipart defaults to active or conflicting records (stale is a subset of
active); deletion defaults to incomplete cleanup. Explicit completed,
aborted, other state filters and empty state= (all states) remain supported.
Photo uploads have their own bookmarked tab, default non-completed view,
all-states option and ID filter. Existing photo_state/cursor_photo_upload
bookmarks select the photo tab automatically. Each tab loads only its own
bounded directory and aggregate, not both. This is a presentation default,
not a change to accounting, reservation release, or cleanup rules.
When all four history series lack measured days, show one empty state with
four coverage labels and expandable exact evidence tables. Partial observed
windows retain individual charts. No values or historical stocks fabricated.

Refined evidence actions, drawer header/body/footer, inventory empty state,
reconciliation filter, typography, table and capacity row treatment are
scoped to storage. Native dialog behavior, keyboard focus and direct
navigation remain intact. Two additional functional tests and expanded
populated browser assertions verify lifecycle history reachability, tab
isolation and one history empty state. Browser contrast checks use computed
foreground/background luminance ratio >=4.5 for key headings, current nav,
KPI values, evidence actions and open drawer heading/footer, in addition to
the unchanged 2px root-overflow tolerance at 1440/768/390/320.
No schema migration, external calls, new permissions or mutation services.
Actual browser rendering and local runtime acceptance still required.

## IW10.18.3 — business-first simplification

The recording showed readable text but a nonstandard light page header,
duplicate logical/committed/reservation metrics and oversized lifetime
lifecycle counters. Restore the same opx-hero markup used in AI Operations
and Infrastructure Economics, with explicit dark background fallback for
contrast. Consolidate committed, billed, reserved and logical storage in
one capacity panel; physical evidence remains a compact status link.
Only nonzero operational exceptions are listed; zero exceptions use an
explicit retained-record empty state. Completed and aborted lifecycle
records remain filterable, but cumulative success counts no longer dominate
the UI. Remove redundant lifecycle navigation and overview search; direct
directory filters and prior URL queries remain available. Keep technical
evidence and accounting definitions, including all query/context contracts.
Use one storage-only 42px control height for inputs, selects, submit and
clear actions; wrap deliberately on narrow viewports. Browser assertions
check rendered control geometry and shared hero heading. No schema,
authorization, provider or payment changes. Runtime visual acceptance pending.

## IW10.18.4 — compact business-first resource overviews

Storage overview now shows three primary cards (committed bytes, retained
galleries, records requiring review), then the existing bounded workspace
capacity preview, operational health and physical inventory. Review count
sums disjoint stale/conflicting upload records and pending/retry/exhausted
deletion records; it counts records rather than incidents or customers.
No new aggregate queries. Accounting breakdown is expandable; remove the
ambiguous composition bar. Per-workspace utilization bars remain.

AI overview shows queued, running and failed job counts separately by
pipeline. Completed/cancelled retained counts move into a disclosure.
Existing recent job/balance previews, filters and cursors remain.
Infrastructure overview shows separate reported and estimated subtotals
by currency, and the breakdown when evidence exists. Missing data has
one empty state; collections/profitability limitations remain accessible.
Duplicate destination cards removed, not their routes or data.
Grouped AI/infrastructure forms use the same 42px control height as storage.
The shared hero, read permissions and payment-disabled posture are unchanged.
Focused assertions cover summary structure, review count, control alignment,
and continued 4-viewport acceptance. Runtime and visual review pending.

## IW10.18.5 — premium AI Operations experience

Recording review identified repeated unavailable worker KPIs, empty tables,
unbalanced filter controls, and evidence cards with excessive dark buttons.
Retain the shared hero and all section URLs. Present queued/running/failed
counts by pipeline; terminal counts are still accessible. Worker evidence
uses one empty state when no sample exists; retained or stale observations
remain labeled, never mistaken for live fleet health. Processing and attempt
directories preserve filters and pagination, using compact empty states.
Workspace credit directory emphasizes included remaining and purchased
available, consumption and all-period holds; allowance/ledger detail remains
expandable. Reconciliation has aligned controls and a compact selector;
ledger totals move to disclosure. Grant approval actions and permissions
are unchanged. History preserves anomaly rule and exact daily tables, with
a consolidated empty state when no measured observations exist.
AI-only CSS and native evidence drawers reuse the shared dialog behavior.
No schema, processing, credit, provider or authorization changes; one
boolean derived from existing history context adds no queries. Existing
Batch B/C functional modules and consolidated four-width browser suite
cover the redesign, including populated failure, contrast, controls,
evidence drawer and missing history. Runtime and visual acceptance pending.

## IW10.18.6.1 — AI Operations command center only

Page-by-page review begins with the AI overview. Shared hero and eleven
navigation destinations remain unchanged, as do the ten other AI pages.
Three primary counts sum retained ownership-consistent job records across
the gallery, face and semantic pipelines. They are not unique photo counts,
equivalent workloads or broker depth. A compact pipeline matrix supports
direct job and failed-record inspection. The health panel does not infer
healthy operation from zero failures; aged jobs require separate review.
Worker monitoring reads the existing aggregate observation once; missing,
disabled and stale evidence remain distinct. No live broker inspection.

Recent gallery activity uses the existing safe projection, showing five
records by default; original filtered and cursor-based reads retain their
50-row bound. Face and semantic records remain in Processing Jobs. The
old workspace context and independent cursor remain for prior projection
contracts but the overview credit accordion is removed. Credit balances
and terminal job history are available on their dedicated pages.
No schema, authorization, processing or credit changes. One extra DB
statement for the existing worker sample; existing 25-query gate retained.
Focused functional tests cover mixed pipeline totals, privacy, query count,
stale samples and empty state. Page-specific browser test covers four
viewport widths, populated failure, aligned desktop health panels and
direct exception navigation. Actual local render and visual approval
remain required before changing another page.

## IW10.18.6.2 — Workers & Queues premium monitoring

Only the workers section changes. Keep the shared hero, navigation and
existing read-only worker observation and ownership-consistent pipeline
counts. Three headline measures show responding workers (dash if unknown),
queued job records and running job records. Totals derive from the existing
three aggregates, not new queries or broker measurements. A compact pipeline
directory links to each job filter. Completed/cancelled/failed history
remains on Processing Jobs and Exceptions, not the worker page.
An aligned observation panel presents disabled, unavailable, observed and
stale sample states, sample time and queue responders when measured. A
measured zero is preserved; visual routing not sampled is not zero.
Responder counts may overlap, and idle workload does not establish health.
No live inspection, scheduling, provider calls, permissions or schema
changes. Page-scoped CSS stacks panels on narrow screens.
Two focused functional tests and a dedicated four-width Chromium test cover
missing and retained observations, zero versus unavailable, privacy,
query budget, aligned desktop panels, evidence disclosure and pipeline
navigation. Existing consolidated tests retain contrast and overflow gates.
Local runtime and actual visual approval remain required.

## IW10.18.6.3 — AI Credits & Usage premium credit management

Only the balances section changes. Compact 42px search input and actions,
with Clear shown only for a nonempty filter. Bounded two-column workspace
cards on wide screens, one column on smaller screens. Current-period
included availability and persistent purchased availability are separate.
Numeric consumption percentage uses the persisted consumed amount divided
by positive numeric allowance, rounded to the nearest whole percent.
Visual width is clamped, reported percent is not. Held credits are not
consumption; they reduce availability according to the existing projection.
Unlimited, custom, zero and missing allowances get no fictitious meter.
Overhangs are flagged for review, not automatically corrected.
Each existing paginated row has a native detail drawer with no extra
queries, plus progressive disclosure fallback. The drawer contains the
period plan, allowance, consumed/held/remaining credits, persistent balance
and all-period holds, reconciliation and filtered ledger/approval links.
The existing customer-profile capability check and grant approval workflow
are unchanged; Request credits navigates to the existing filtered approval
directory, not a direct balance mutation or exact target preselection.
No additional DB reads, new permissions, payment activation or migrations.
Tests cover missing periods without provisioning, cross-period holds,
percentage edge cases, privacy and four-width browser control alignment,
drawer focus restoration and navigation. Runtime and actual visual approval
are pending.
