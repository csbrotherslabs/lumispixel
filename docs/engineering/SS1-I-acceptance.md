# SS1.I · Cross-platform acceptance

**Partial device evidence.** See [SS1.K release review](SS1-K-release.md) for scope and limitations. Use only approved synthetic galleries and designated test accounts. Keep client photos, invitation links, tokens, credentials and unredacted screenshots out of this repository. Do not publish to an unrestricted audience.

## Before the device run

1. Record the served commit and UTC time. Use a publicly reachable HTTPS test origin serving SS1, with the public base URL set to that exact origin. Localhost and a private network address cannot demonstrate a third-party fetch. Do not expose a development server. Keep production unchanged.
2. Check the test site's preview worker and SOCIAL_PREVIEWS_ENABLED. Use a newly published, unexpired public test gallery. Enable viewing, gallery links, title and cover. Choose an unmistakable approved cover, record its expected title and wait for the worker. Use an authorized test recipient with downloads and photo sharing enabled for the file test.
3. Run the following from the repository root in the virtual environment, replacing the example values.

```bash
python -m apps.social_previews.ss1_preflight "https://staging.example/galleries/g/11111111-1111-4111-8111-111111111111/" "Alex & Sam"
```

The command performs anonymous HTTPS reads. It rejects redirects, query strings, invitation paths, missing or duplicate social fields, social descriptions, incorrect image origins, invalid dimensions and EXIF. A ready cover must be under 600,000 bytes. Save the output with the test record. Confirm the picture visually. A passing origin cannot establish whether an app fetched or rendered a card.

## SS1.J.1 · Branded gallery links

Use the URL copied from Client Access. Gallery sharing and QR codes use the configured public origin and a case-sensitive /g/<code> with no trailing slash. The 22 characters encode the full public UUID as unpadded URL-safe Base64. This is a public identifier, never an invitation or bearer secret. The short route calls the same gallery gate on every request. Preserve the long canonical URL for Open Graph, analytics, existing bookmarks and individual photo deep links.

In restricted staging the same pinned card accepts its short path. Run ss1_preflight against both HTTPS paths on the temporary host. Expect the same cover version and cover SHA-256. The short page must declare the exact long canonical for that UUID and no social description. Check unrelated codes, query strings and other versions return 404 on the gateway. In the actual workspace, test copying, native sharing and scanning newly generated QR codes. Verify existing long QR codes still open the gallery. Check a signed-out visitor to a protected gallery receives the normal gate and revoking viewing prevents access via either route.

## Device runs

Use a separate recipient account or device. Test iPhone Safari and Android Chrome where available. Record each combination separately. Use a controlled test audience for feeds. Where possible, test both pasting the stable link and using Share gallery. Wait for any preview before sending. Compare the compose view with what the recipient actually receives, then open the card and verify the correct gallery and access level.

| Destination | Check at recipient | Link | JPEG | Evidence |
|---|---|---|---|---|
| WhatsApp | Cover and title, no supplied description. Record any text the app adds. | Compact cover and title seen | Editorial Square with clickable caption | Android self-chat and restricted landing page |
| Facebook | Clickable gallery card in a controlled post | Cover and title in composer | Untested | Composer and debugger only |
| Messenger | Clickable preview in a test chat | Domain only | Untested | Rich preview unresolved |
| Instagram DM | Record preview, plain link or unavailable target separately | Deferred | Deferred | Outside selected device scope |
| LinkedIn | Clickable rich preview in the agreed test surface | Deferred | Deferred | Outside selected device scope |
| iMessage | Check actual iMessage delivery and expanded preview on Apple devices | Deferred | Deferred | Outside selected device scope |

1. From the authorized viewer open a single photo, choose Share photo, prepare once, then share. Confirm one image arrives with no LumisPixel URL or caption. Check watermark and orientation. Verify one quota debit at preparation. Cancel and retry the prepared copy without a second debit. If native file sharing is unavailable, verify Save photo explicitly and record fallback separately.
2. Change to a visually distinct cover. Wait for generation, rerun preflight, compare hashes and versions and verify the previous cover URL no longer serves the image. Recheck the same link and a fresh test gallery separately. Timestamp cached results. Never append invitation or cache-busting parameters.
3. With approved dummy content only, verify private and password gates from a signed-out device and an uninvited account. Generic artwork, a login gate or no preview may appear. No protected title, cover, client details or media may appear on a fresh link. Check revoked access and disabled file sharing. Stop on unintended disclosure. Record external cache retention separately.
4. Save redacted sender and recipient captures privately. Log only evidence IDs here. Distinguish pass, failure, unsupported, cached and pending. A compose preview alone, an absent share target or a mock does not qualify as a pass.

## Evidence record per run

| UTC and build | Gallery hash and cover version | App, version and surface | Sender OS, browser and versions | Recipient OS and app version | Action and expected result | Observed result and cache age | Status and evidence ID |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

Keep the release gate open until each required result is evidenced or a limitation is explicitly accepted. No CI, merge, deployment or external sends are authorized by this checklist.
