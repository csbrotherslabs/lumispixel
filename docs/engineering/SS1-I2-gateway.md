# SS1.I.2 · Locked development preview gateway

Run from the SS1 checkout in an activated Windows Command Prompt. This standalone process uses the existing development settings for database and B2 access. It does not mount the Django application or forward to localhost:8000. Leave production settings, .env, workspace and Cloudflare unchanged.

## Local verification

```cmd
git pull --ff-only origin feature/ss1-smart-social-sharing
python -m pip install waitress==3.0.2
python -m apps.social_previews.ss1_stage --check
python -m apps.social_previews.ss1_stage
```

The launcher expects the development DigitalOcean PostgreSQL pool named lumispixel-dev-pool on port 25061, development B2 storage for both backends and a development source profile. It forces TLS for the database connection and preserves stricter certificate verification. It checks both SS1 tables inside a read-only transaction. Startup requires no migration, test database, worker or bucket write. A failed check is a stop condition. Inspect the settings locally without printing connection strings or credentials.

Waitress binds only to 127.0.0.1:8791. From another terminal run

```cmd
curl.exe -i http://127.0.0.1:8791/_ss1/health
curl.exe -i http://127.0.0.1:8791/
curl.exe -i http://127.0.0.1:8791/admin/
curl.exe -i http://127.0.0.1:8791/photographer/workspace/
```

Expect 200 SS1 locked, then three 404s. Stop with Ctrl+C. Keep the tunnel closed. The optional automated suite requires the project's isolated test database. Never point its test configuration at a shared live database.

```cmd
python manage.py test apps.social_previews.test_ss1_stage apps.social_previews.tests --settings=config.settings_test --noinput
```

## Later selection and teardown

SS1.I.3 requires an explicitly approved public fixture and an existing current SS1 cover receipt. Create synthetic content separately if the existing galleries contain private work. Do not change an existing gallery's access to satisfy the gate. Neither publication nor generation happens in this command.

After approval, supply --gallery and --cover together using the public gallery UUID and current social rendition UUID. A later tunnel run also needs --origin with the exact HTTPS Quick Tunnel origin and no trailing slash. Stop and restart to change the selection or origin. Only GET and HEAD of the selected canonical path and its exact versioned JPEG are available remotely. No cookies or query parameters grant access. The remote host cannot fetch the local health check. Public access is rechecked on every request. A new version requires a new selection.

This limited landing page uses the real gallery social metadata and JPEG response. It contains no client viewer, invitation access, dashboard, photo export, album or original. A successful preflight does not qualify the entire client journey or recipient-side rendering. See [acceptance matrix](SS1-I-acceptance.md). Stop any later tunnel first, then Waitress. No database or storage teardown is required. Never delete shared development data.
