# IP4 — Gallery and frontend optimization

Story #1180, coordinated draft PR #1181; base dev. Prior IP3 consolidated
regression suite: operator reported 50 tests passing in 27.449 s. IP4 is
implemented but not yet benchmarked or accepted.

## Evidence and design

IP1 gallery workspace HTML median was approximately 614 KiB. Source review
confirmed that the photographer Photos tab and album workspace rendered
unbounded collections, and photographer preview loaded all eligible photos.
Delivered galleries already had a 60-photo paginator but the designs did not
expose navigation; DOM-only album and favorite filters operated on the current
page. Gallery directory and album grid thumbnails fetched originals through
Django media proxy routes. The existing signed Cloudflare preview/thumbnail
delivery path and bounded refresh endpoints are reused.

## Implemented

- Photographer Photos tab: 60 photos per page, deterministic sort tie-breaker,
  search/sort retained in links. Count and slice base records before computing
  interaction metrics for only the returned photo IDs. No whole-gallery HTML.
- Explicit Select page and Select all matching controls. Matching selection
  uses the same authorized gallery/query scope and a no-store JSON ID list,
  capped at 10,000 IDs. Selections remain explicit (not a mutable wildcard),
  scoped to account/gallery/filter in browser sessionStorage, expire after
  30 minutes of inactivity, and are revalidated by existing bulk endpoints.
  Clear, move, visibility, delete, cover, download and comment preview retain
  their existing action routes. Clear successful mutations and reload deletion
  pages to reconcile count/page bounds. No signed URL or auth token stored.
- Album workspace: same 60-row bound, ownership-consistent membership reads,
  count reuse, direct derivative thumbnails in B2 mode, cross-page selection
  and existing move/remove/cover/drag actions. Album form selections and
  synchronous photographer bulk download are capped in the UI at 900 IDs
  to stay below typical Django form-field limits. Larger matching selections
  remain available for gallery JSON bulk actions. No new large ZIP delivery
  architecture; existing synchronous archive cost remains a separate concern.
- Standard Filterable, Story, Masonry, Cinematic and legacy fallback have
  server-rendered accessible pagination links. Photographer preview uses the
  same ready-photo paginator. Server-side album and authorized favorite filters
  run before pagination in the four main designs, excluding hidden albums and
  non-visible/incomplete photos. Preserve invitation/token-specific favorites
  and separate owner favorites. Cinematic chapter counts/covers describe the
  complete eligible album rather than the visible page; its browser reopens
  at the top after navigation. Filtered counts do not loosen full-gallery
  download limits. Semantic search stays on its existing path.
- Gallery directory: sign the thumbnail variant for the already authorized
  selected photo, avoiding the ordinary original proxy transfer in B2 mode.
  Local backend and a one-time fallback to the existing authorized workspace
  media route remain. Album cards use derivatives and existing refresh.
  Original/download endpoints are not replaced. The existing media
  capability TTL applies to newly signed directory/album thumbnails, as it
  already does to gallery cards; authorization is checked before issuance.
- First four workspace photos load eagerly, first photo receives high fetch
  priority; remaining cards retain native lazy loading. Renew expiring preview
  URLs on demand through existing authorized refresh endpoint, return preview
  or thumbnail variants only, ignore stale asynchronous viewer responses.
  Fix cinematic refresh target to include photos outside the stage. Existing
  retry backoff and 50-ID refresh limit remain. Existing access checks remain.
- No production DB connection changes, new migrations, storage namespace
  changes, public caching, biometric changes, or new frontend dependencies.

## Validation and remaining limits

New backend contracts: apps.dashboard.test_ip4_performance. Test fixture has
65 photos, four designs, public and invited delivery, album/favorite filters,
cross-page selection, rejected foreign IDs, hidden photos, full download limits,
signed thumbnail/preview variants, and bounded preview/album pages. Add to the
prior consolidated suite and include existing gallery regressions:

```bat
python manage.py test apps.dashboard.test_ip4_performance apps.dashboard.test_ip3_performance apps.dashboard.test_dashboard apps.galleries.tests apps.core.test_internal_performance apps.core.test_ip1_targets apps.core.test_ip2_shared_performance --settings=config.settings_test
```

Six modified JavaScript files syntax-checked using a JS parser in connector
environment; no browser/runtime behavior test or Django test executed there.
Database tests and browser verification are pending. Browser selection relies
on sessionStorage (if unavailable it is page-local), with normal endpoint
authorization at mutation time. Explicit numbered-page navigation is not
infinite scroll/virtual scrolling; viewer navigation is within the visible
page. Offset pagination can shift under concurrent upload/deletion; the stable
sort handles ties, not concurrent dataset edits. 10,000+ fixture, bulk-operation
capacity, worker/CDN fallback and actual browser LCP/TTFB/DOM/bytes still need
IP5 validation. Do not treat 60 rendered cards as a guarantee of fast queries.

Keep IP1/IP2 baseline JSONL immutable. Use matched route/tab/account/fixture
comparisons; IP1 route labels did not independently encode active gallery tab.
Preserve the existing diagnostic safeguards and avoid logging signed URLs,
tokens, raw SQL, or user content. No additional manual intermediate refresh
round; consolidate with IP5. Production connection policy, infrastructure
concurrency and actual edge latency remain unvalidated. No merge/deploy
without approval.
