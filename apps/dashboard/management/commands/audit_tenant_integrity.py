import json
from django.core.management.base import BaseCommand, CommandError
from apps.dashboard.tenant_integrity import audit_integrity


class Command(BaseCommand):
    help = "Read-only audit of relational studio integrity; report counts and record identifiers."

    def add_arguments(self, parser):
        parser.add_argument("--database", default="default")

    def handle(self, *args, **options):
        findings = list(audit_integrity(options["database"]))
        self.stdout.write(json.dumps(findings, default=str))
        if findings:
            raise CommandError("Tenant integrity violations require explicit operator repair.")
        self.stdout.write(self.style.SUCCESS("No registered relational integrity violations found."))
