from pathlib import Path

from django.test import SimpleTestCase


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "p2-operations-reliability.yml"


class OperationsCIGateContractTests(SimpleTestCase):
    def setUp(self):
        self.workflow = WORKFLOW.read_text(encoding="utf-8")

    def test_gate_runs_on_dev_and_main_pull_requests_and_dev_pushes(self):
        self.assertIn(
            "on:\n"
            "  pull_request:\n"
            "    branches: [dev, feat/photographer-website-publishing]\n"
            "  push:\n"
            "    branches: [dev]\n"
            "  workflow_call:\n",
            self.workflow,
        )
        release = WORKFLOW.with_name("ci1-release.yml").read_text(encoding="utf-8")
        self.assertIn("on:\n  pull_request:\n    branches: [main]\n\n", release)
        self.assertIn(
            "  operations:\n"
            "    name: Release operations\n"
            "    needs: candidate\n"
            f"    uses: ./.github/workflows/{WORKFLOW.name}\n",
            release,
        )
        gate = release.split("\n  required-ci-contract:\n", 1)[1]
        dependencies = gate.split("needs: [", 1)[1].split("]", 1)[0].split(", ")
        self.assertIn("operations", dependencies)
        self.assertIn("operations-contexts", dependencies)
        for job in ("operational-contracts", "postgres-operational-gate"):
            with self.subTest(job=job):
                self.assertIn("value: ${{ jobs." + job + ".result }}", self.workflow)
                self.assertIn(f"- suite: operations\n            check: {job}\n", release)
        self.assertIn('LUMISPIXEL_TEST_SQLITE: "true"', self.workflow)

    def test_gate_cannot_silently_drop_critical_operational_contracts(self):
        required = (
            "config.test_deployment_health",
            "apps.core.test_operations_observability",
            "config.test_reliability_failure_isolation",
            "apps.galleries.test_recovery_degraded",
            "apps.core.test_database_restore_verification",
            "apps.core.test_deployment_preflight",
            "config.test_celery_reliability",
            "config.test_production_configuration",
        )
        for contract in required:
            with self.subTest(contract=contract):
                self.assertIn(contract, self.workflow)

    def test_gate_uses_real_postgresql_for_migration_and_restore_checks(self):
        self.assertIn("image: postgres:18", self.workflow)
        self.assertIn("python manage.py migrate --noinput", self.workflow)
        self.assertIn("python manage.py makemigrations --check --dry-run", self.workflow)
        self.assertIn("python manage.py deployment_preflight", self.workflow)
        self.assertIn("python manage.py verify_database_restore", self.workflow)
        self.assertIn("pg_dump", self.workflow)
        self.assertIn("pg_restore", self.workflow)

    def test_gate_does_not_cancel_in_progress_operational_checks(self):
        self.assertIn("cancel-in-progress: false", self.workflow)

