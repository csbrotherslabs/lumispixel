# SS1.I.3 · Prepare a development preview

The SS1.I.2 tests passed but the actual gateway refused a production-labelled default gallery bucket. Keep that refusal. Use the separate private development gallery bucket in the configured B2 region with its scoped application key. Do not reuse the production key, rename a bucket, alter production or change the shared .env. The session expects distinct dev-labelled gallery, site and private-upload buckets. Check the target and credentials in your B2 account. Name checks alone cannot establish access rights.

## SS1.I.3.1 · Development site-media preview

For the approved site bucket, use this command in an activated Windows Command Prompt.

```cmd
python -m apps.social_previews.ss1_prepare --site-session
```

The [SS1 SITE] child shell uses the existing site credentials for lumispixel-dev-site-media. It never assigns the site bucket to gallery storage. The original cover goes to the separate private development upload storage. Gallery B2 access is disabled in this process. The SS1 CLI uses a separate receipt namespace and writes only the generated JPEG under site/dev/social-previews/v1/. Treat that JPEG as public even if the preview gateway is stopped. Use only approved public test artwork. The gateway still checks the current gallery and version. The session checks configuration and database access, not live B2 object permissions.

Skip the private gallery session command below and follow steps 1–5 in [SS1 SITE]. Use the exact name SS1 Sunset Test and an explicitly uploaded cover. Do not select an album photo or upload client originals. The normal site, private upload and gallery storage separation remains enforced. No manual key entry or .env edits are needed.

## Alternative private gallery bucket session

From the activated SS1 checkout, run

```cmd
python -m apps.social_previews.ss1_prepare --session
```

The session lists two excluded buckets and the configured region. In B2, choose a third private development bucket dedicated to gallery media in that region. If it is missing, stop before entering credentials. Enter the development gallery bucket name, then its application key ID and application key at the hidden prompts. The helper checks profile labels and verifies both SS1 tables in a read-only transaction. It does not validate live B2 permissions until actual access. If blocked, stop and report the failed criterion only. Never share keys, environment dumps or connection strings.

Keep the child [SS1 DEV] shell open. The bucket and credentials are inherited by child processes only. Background work is isolated in memory, live development email is disabled, and normal preview signals remain off. Use this temporary session only for the fixture. Do not start a shared worker.

1. Run python -m apps.social_previews.ss1_prepare --list. Only authorized public gallery candidates with visible titles are listed. An empty list is expected when all galleries are protected.
2. For a new fixture, run python manage.py runserver 127.0.0.1:8792 --noreload in the child shell. Use the local photographer workspace on that port. Create a new gallery named SS1 Sunset Test and upload an approved synthetic JPEG directly as the gallery cover. Do not reuse client media, albums, invitations or private galleries. No individual uploads are needed. This uses the existing development private-upload backend for the source cover. Select Public link and enable View gallery, Share gallery, Show gallery title and Show cover photo. Save and publish only this fixture. Do not send invitations. Stop the local server with Ctrl+C. Do not tunnel this port.
3. Run the list command again. Confirm the correct title and cover_ready_for_generation true. Replace GALLERY_UUID below with that specific public UUID. This value is not an invitation token.

```cmd
python -m apps.social_previews.ss1_prepare --prepare GALLERY_UUID
```

Enter the exact test title. The command rechecks policy and synchronously refreshes only that gallery. It can replace an older rendition of the same fixture. It writes the receipt in the existing development database and checks the resulting private B2 JPEG via the live policy endpoint. Repeating with unchanged inputs reuses the current object. The command never publishes a gallery or changes permissions.

4. Run the exact ss1_stage command printed by the helper in that same child shell. Open the printed loopback URL and confirm the correct cover and title. This is a restricted card page. Normal application routes and file sharing are unavailable.
5. Keep Cloudflare closed. Ctrl+C stops Waitress. Exit the child shell with exit after stopping its processes. Repeat --session to restore temporary credentials for later checks. Gallery and preview records persist. After device testing, return only the fixture to private and verify revocation. Do not delete shared resources.
