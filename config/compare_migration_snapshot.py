"""Read-only comparison of the synthetic baseline before/after upgrade."""
import json
from pathlib import Path
from config.validate_migration_target import main as validate

def run():
    validate()
    from django.apps import apps
    from django.conf import settings
    from django.db import connection, transaction
    from django.db.migrations.recorder import MigrationRecorder
    from django.core.serializers.json import DjangoJSONEncoder
    path = Path(settings.MIGRATION_DATA_ROOT) / "baseline_synthetic_snapshot.json"
    baseline = json.loads(path.read_text(encoding="utf-8"))
    expected = set(baseline["expected_confirm_booking_ids"])
    errors = []
    checked = 0
    def check(ok, message):
        if not ok:
            errors.append(message)
    def normalize(value):
        return json.loads(json.dumps(value, cls=DjangoJSONEncoder))
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        count = MigrationRecorder(connection).migration_qs.count()
        if count not in (123,139):
            raise RuntimeError(f"Unexpected migration count: {count}")
        upgraded = count == 139
        for label, rows in baseline["rows"].items():
            model = apps.get_model(label)
            actual = {str(r["id"]):r for r in normalize(list(model._base_manager.values()))}
            check(len(actual)==len(rows)==baseline["counts"][label], f"{label}: count mismatch")
            for old in rows:
                pk = str(old["id"])
                current = actual.get(pk)
                if current is None:
                    errors.append(f"{label}/{pk}: missing")
                    continue
                wanted = dict(old)
                if upgraded and label == "clients.ClientSession":
                    if old["id"] in expected:
                        wanted["status"]="confirmed"
                        check(bool(current["confirmed_at"]), f"{label}/{pk}: missing confirmation timestamp")
                        wanted.pop("confirmed_at")
                        wanted.pop("updated_at")
                    for key, value in {"pricing_confirmed":False,"payment_currency":"","deposit_amount":"0.00","deposit_due_date":None,"balance_due_date":None}.items():
                        check(current.get(key)==value,f"{label}/{pk}: unexpected {key}")
                if upgraded and label == "notifications.EmailDelivery":
                    wanted.update(subject="[redacted]",plain_body="",html_body="",last_error="LegacyPayloadQuarantined")
                    if old["status"] in ("pending","retry","sending","uncertain"):
                        wanted.update(status="cancelled",next_attempt_at=None)
                    check(current.get("sensitive") is True and bool(current.get("payload_purged_at")) and current.get("encrypted_payload")=="" and current.get("lifecycle_context")=={},f"{label}/{pk}: quarantine incomplete")
                for key,value in wanted.items():
                    check(current.get(key)==value,f"{label}/{pk}: changed {key}")
                checked += 1
        if upgraded:
            Activity=apps.get_model("clients","ClientActivity")
            events=Activity.objects.filter(description="Booking automatically confirmed from an existing fully signed agreement.")
            check(set(events.values_list("booking_id",flat=True))==expected and events.count()==len(expected),"Confirmation activity mismatch")
        check(checked==1085,"Unexpected number of captured records")
    print(f"Migration count: {count}; captured rows checked: {checked}; discrepancies: {len(errors)}")
    for error in errors:
        print(error)
    if errors:
        raise SystemExit(1)
    print("PASS: synthetic snapshot comparison", "after upgrade" if upgraded else "before upgrade")

if __name__=="__main__":
    run()
