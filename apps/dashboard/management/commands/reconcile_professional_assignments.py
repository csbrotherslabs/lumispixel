import json
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.dashboard.assignment_reconciliation import reconcile_batch, run_coordinated_reconciliation


class Command(BaseCommand):
    help = "Audit or repair current assignment events and missing delivery (dry-run by default)."

    def add_arguments(self, parser):
        parser.add_argument("--since", default="")
        parser.add_argument("--studio", type=int)
        parser.add_argument("--limit", type=int, default=100)
        parser.add_argument("--cursors", default="{}")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--include-existing", action="store_true", help="Inspect older records for one explicitly selected studio.")

    def handle(self, *args, **options):
        since = parse_datetime(options["since"] or getattr(settings, "ASSIGNMENT_RECONCILIATION_START", ""))
        if not since or timezone.is_naive(since):
            raise CommandError("Specify --since with an aware cutover timestamp.")
        if options["apply"] and not options["studio"]:
            raise CommandError("Manual repair requires an explicit --studio.")
        try:
            kwargs = dict(since=since, studio_id=options["studio"], limit=options["limit"],
                cursors=json.loads(options["cursors"]), include_existing=options["include_existing"])
            result = run_coordinated_reconciliation(**kwargs) if options["apply"] else reconcile_batch(**kwargs)
            if result.get("busy"):
                raise CommandError("Assignment reconciliation is already running; no manual repair was applied.")
        except (TypeError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result))
