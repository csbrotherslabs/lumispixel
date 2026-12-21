# Premium gallery library — approved design and implementation

Base: dev `7a6c2ade6a0894178086d59afe2b4ce688b91343`. Branch: `feature/premium-gallery-cards`.
Owner selected the light ivory/beige card design over charcoal.

- All Galleries active grid (including the existing draft, published and other status filters) uses real covers, existing authorized media fallback, prominent title/status, photographer initials and names, photo count/date, updated time and primary open action.
- The same active library serves studio and individual URLs. Existing compact list and distinct archive/dashboard table workflows retain their layout and show photographer names.
- Active same-studio assignments are prefetched per page; individual galleries without an assignment show the owner name; unassigned studio galleries are labelled Unassigned. The filter offers only active members assigned to visible records. No email fallback.
- Existing scoped routes and permission checks remain authoritative. The card menu links to existing preview, edit, upload, client access and assignment operations. Published/delivered links use the existing stable access gate. Unpublish is a confirmed POST requiring gallery update, moving published records to draft. The listing duplicate action creates a new private empty draft with fresh identifiers, no copied media or access policy, counters or invitations. Existing archive recovery menu remains separate. No storage deletion logic changed.
- No schema, environment, provider or deployment change. Existing general workspace detail duplicate workflow is outside the gallery library correction.
- Changed view functions checked with Python AST and JS checked with Node syntax. Database/browser acceptance not executed in connector runtime (Django unavailable). Run `python manage.py test apps.dashboard.test_premium_gallery_cards apps.dashboard.test_ip3_performance --settings=config.settings_test --noinput` against isolated test infrastructure and visually inspect narrow and wide viewports, menu keyboard behavior, permissions and archived/list layouts. Required CI frozen pending owner acceptance; no PR or production activation.
