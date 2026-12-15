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
