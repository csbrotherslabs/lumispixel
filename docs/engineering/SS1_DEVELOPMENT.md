# LumisPixel development launcher

Run from the original LumisPixel checkout in Command Prompt or Git Bash.

```console
python scripts/start_dev.py --check
python scripts/start_dev.py
```

The first command is optional. It checks configuration, the local Worker installation, the
actual PostgreSQL database behind the pool, and both Redis connections without starting
services. It does not test B2 object delivery or hosted site availability.

The launcher uses the existing env_lumispixel interpreter and reads the root .env
as literal values. Keep secrets in ignored files. The launcher never writes them.
Conflicting shell settings are overridden for this process and its Python children.
A separate terminal running manage.py still uses that terminal's environment.

## Before the first run

- Start your existing local Redis service on 127.0.0.1 port 6379. Use database 0 for
  the development broker and 1 for results. Keep unrelated workloads off this broker.
- Stop any manually started development Django, Wrangler gallery, Celery worker and
  Beat instances. Run only one Beat instance for the broker. Occupied ports 8000 and
  8787 stop startup without terminating the existing listeners.
- Retain the existing development PostgreSQL pool, SSL, B2 credentials, sharing flags
  and loopback URLs. The pool lumispixel-dev-pool must connect to lumispixel_dev.
  The configured visual search database is lumispixel_visual_search_test.
- Use the existing gallery Worker .dev.vars with a separate read-only key restricted
  to private/dev/ and the same signing secret as Django. The launcher checks the local
  bindings and credential separation. It cannot establish the remote key permissions.
  If Wrangler is missing, run `npm ci --prefix cloudflare/media-worker` once.
- Site media continues to use https://site-media-dev.lumispixel.com. No local site
  process is required. Production Worker configurations are never selected.
- Review development email and integration settings. Starting Beat schedules the
  project's real configured jobs, including email if enabled. The optional
  GALLERY_COVER_RECONCILIATION_ENABLED flag remains under .env control.

## Daily use

Visit http://127.0.0.1:8000 after startup. The Worker uses port 8787. One solo
Celery worker consumes the default and configured queues. Its own ping must succeed
before Django starts. Beat keeps its schedule under ~/.lumispixel/dev outside Git.

Use Ctrl+C in the launcher terminal to stop managed services. Redis remains running.
Restart after changing Python code or .env because Django runs with --noreload.
The launcher does not run migrations, regenerate images or change configuration.
