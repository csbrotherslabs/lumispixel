#!/usr/bin/env bash
set -euo pipefail

# Do not activate a schema change with workers still consuming old payloads.
if [ "$(python manage.py shell -c 'from django.conf import settings; print(int(settings.DEBUG))' --verbosity 0 | tail -n 1)" = 0 ]; then
  : "${LUMISPIXEL_RELEASE_BACKUP_REF:?Verified pre-upgrade backup reference required}"
  : "${LUMISPIXEL_RELEASE_WORKERS_DRAINED:?Drain all old workers and beat before release}"
  : "${LUMISPIXEL_RELEASE_APPROVED_SHA:?Approved release SHA required}"
  test "$LUMISPIXEL_RELEASE_WORKERS_DRAINED" = yes
  test "$(git rev-parse HEAD)" = "$LUMISPIXEL_RELEASE_APPROVED_SHA"
  test -z "$(git status --porcelain --untracked-files=no)"
  python manage.py check_email_configuration --require-cutover
  python manage.py check --deploy --fail-level WARNING
fi
python manage.py makemigrations --check --dry-run
python manage.py migrate --plan
# Static build failure must halt before schema writes.
python manage.py collectstatic --noinput
python manage.py migrate --noinput
python manage.py deployment_preflight
python manage.py check --deploy
