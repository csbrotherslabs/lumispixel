from django.core.management.base import CommandError
from django.db import connection, transaction
from django.test import TestCase, skipUnlessDBFeature

from apps.core.release_schema import verify_release_schema


class ReleaseSchemaTests(TestCase):
    def test_current_migration_graph_installs_release_objects(self):
        verify_release_schema(connection)

    @skipUnlessDBFeature("has_select_for_update")
    def test_disabled_postgresql_assignment_trigger_is_rejected(self):
        from apps.clients.models import ClientSession
        table = ClientSession._meta.get_field("assigned_members").remote_field.through._meta.db_table
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("ALTER TABLE " + connection.ops.quote_name(table) +
                    " DISABLE TRIGGER lp_assignment_dirty_booking")
            with self.assertRaisesMessage(CommandError, "lp_assignment_dirty_booking"):
                verify_release_schema(connection)
            # Roll back the temporary DDL; never leave another test's trigger disabled.
            transaction.set_rollback(True)
