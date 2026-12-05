#!/usr/bin/env bash
set -euo pipefail

# Run from the reviewed release checkout with the deployment environment loaded.
# A production backup/restore reference and explicit SHA approval are mandatory.
mode="$(python -c 'from config import settings; print("development" if settings.DEBUG else "production")')"
if [[ "$mode" == "production" ]]; then
  : "${LUMISPIXEL_RELEASE_BACKUP_REF:?Record a verified backup/restore drill reference before release}"
  : "${LUMISPIXEL_RELEASE_APPROVED_SHA:?Set the approved integrated release commit}"
  : "${LUMISPIXEL_RELEASE_WORKERS_DRAINED:?Drain all old workers and beat before release}"
  test "$LUMISPIXEL_RELEASE_WORKERS_DRAINED" = yes
  if [[ "$(git rev-parse HEAD)" != "$LUMISPIXEL_RELEASE_APPROVED_SHA" ]]; then
    echo "Release checkout does not match approved commit." >&2
    exit 3
  fi
  if [[ -n "$(git status --porcelain --untracked-files=no)" ]]; then
    echo "Release checkout has tracked local changes." >&2
    exit 3
  fi
  python manage.py check_email_configuration --require-cutover
  python manage.py check --deploy --fail-level WARNING
else
  python manage.py check
fi

python manage.py makemigrations --check --dry-run
python manage.py migrate --plan
# Build assets before any schema write; a failed manifest build must stop release.
python manage.py collectstatic --noinput
python manage.py migrate --noinput
python manage.py deployment_preflight
python manage.py audit_tenant_integrity
python manage.py assignment_recovery_status

echo "Schema and static build verified. Restart compatible services and complete the release smoke checks before enabling traffic/reconciliation."
