import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.dashboard.assignment_reconciliation import recovery_health


class Command(BaseCommand):
    help = "Report aggregate assignment recovery health without sending notifications."

    def add_arguments(self, parser):
        parser.add_argument("--max-age-seconds", type=int, default=1800)
        parser.add_argument("--strict", action="store_true")

    def handle(self, *args, **options):
        raw = getattr(settings, "ASSIGNMENT_RECONCILIATION_START", "")
        since = parse_datetime(raw) if raw else None
        enabled = getattr(settings, "ASSIGNMENT_RECONCILIATION_ENABLED", False)
        if enabled and (not since or timezone.is_naive(since) or since > timezone.now()):
            raise CommandError("Enabled assignment reconciliation requires a valid past cutover.")
        report = recovery_health(since=since)
        self.stdout.write(json.dumps(report, default=str))
        if options["strict"] and enabled:
            max_age = options["max_age_seconds"]
            success = report["last_success_at"]
            if (max_age <= 0 or report["lease_expired"] or report["last_error_type"]
                    or report["oldest_pending_seconds"] > max_age
                    or not success or (timezone.now()-success).total_seconds() > max_age):
                raise CommandError("Assignment reconciliation requires operator attention.")
