# Deployment health checks

LumisPixel exposes two intentionally small unauthenticated endpoints for the hosting platform.

- `/health/live/` checks only that the Django/Gunicorn process can answer HTTP. It does not call PostgreSQL, Redis, B2, Cloudflare, or email. A dependency outage must not cause the platform to kill every otherwise-live web process.
- `/health/ready/` checks PostgreSQL with `SELECT 1` and the Redis/Celery broker with `PING`. It returns HTTP 200 only when the web application can reach the stateful infrastructure required for normal operation.

Both endpoints return only `{"status":"ok"}` or `{"status":"unavailable"}`, set `Cache-Control: no-store`, and never expose hostnames, credentials, exception text, versions, table names, or provider details.

Configure the hosting platform's liveness probe against `/health/live/` and its readiness/traffic probe against `/health/ready/`.

B2 and Cloudflare are intentionally not called on every web readiness probe. Their configuration is fail-fast at startup and media-origin behavior is isolated in the Worker. Repeatedly calling external object storage/CDN from the web health endpoint would make Django availability depend on a media-path outage and could generate unnecessary external traffic.

Email is also excluded from readiness: SMTP failure should degrade notification delivery, not remove the web application from service.

Use provider monitoring and application alerts for B2, Cloudflare, SMTP, Celery worker, and Beat health separately.


### IW6 PostgreSQL search prerequisite

Before applying internal_ops migration 0015, have an authorized database administrator connect to the target database and run `CREATE EXTENSION IF NOT EXISTS pg_trgm;`. Verify `SELECT extname, extversion FROM pg_extension WHERE extname = 'pg_trgm';` against that same database. Do not permanently grant database CREATE or superuser rights to the runtime application role. Apply normal Django migrations and verify `python manage.py migrate --check` and `python manage.py check` before running `refresh_customer_command` and `refresh_customer_segments`. Do not fake migration 0015 or manually create the snapshot tables. If a concurrent index build fails, inspect invalid indexes before retrying as described in migration 0015.
