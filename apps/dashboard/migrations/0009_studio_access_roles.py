from django.db import migrations, models
import django.db.models.deletion

# Frozen vocabulary for reproducible historical migration.
LEGACY = {
    "owner": ("Owner", "business_data clients galleries bookings schedule team financials growth analytics settings billing ai manage_members assign_owner ownership_transfer", "all"),
    "studio_manager": ("Studio Manager", "clients galleries bookings schedule team analytics ai manage_members assignments", "all"),
    "photographer": ("Photographer", "clients galleries bookings schedule ai delivery personal_performance", "assigned"),
    "lead_photographer": ("Lead Photographer", "clients galleries bookings schedule ai delivery assignments", "assigned"),
    "contract_photographer": ("Contract Photographer", "galleries bookings schedule", "assigned"),
    "photo_editor": ("Photo Editor", "galleries ai", "assigned"),
    "accountant": ("Accountant", "financials", "all"),
    "studio_assistant": ("Studio Assistant", "clients bookings schedule", "assigned"),
}
MODULES = sorted(set(" ".join(v[1] for v in LEGACY.values()).split()))
ACTIONS = [f"{m}.{a}" for m in ("clients", "galleries", "bookings", "schedule", "financials", "ai", "team") for a in ("view", "create", "update", "delete")]


def seed(apps, schema_editor):
    Studio = apps.get_model("accounts", "PhotographerProfile")
    Role = apps.get_model("dashboard", "StudioRole")
    Grant = apps.get_model("dashboard", "StudioRolePermission")
    Member = apps.get_model("dashboard", "StudioMembership")
    db = schema_editor.connection.alias
    for studio in Studio.objects.using(db).all().iterator():
        for code, (name, permissions, scope) in LEGACY.items():
            role, _ = Role.objects.using(db).get_or_create(studio_id=studio.pk, code=code,
                defaults={"name": name, "protected": code == "owner"})
            Grant.objects.using(db).bulk_create([
                Grant(role_id=role.pk, permission=p, scope=scope) for p in permissions.split()
            ], ignore_conflicts=True)
            if code in ("owner", "studio_manager", "photographer"):
                members = Member.objects.using(db).filter(studio_id=studio.pk, role=code, access_role__isnull=True)
                if code == "owner":
                    members = members.filter(user_id=studio.user_id)
                members.update(access_role_id=role.pk)


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0008_studio_previous_invitation")]
    operations = [
        migrations.CreateModel(name="StudioRole", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("code", models.SlugField(max_length=80)), ("name", models.CharField(max_length=120)),
            ("protected", models.BooleanField(default=False)), ("archived", models.BooleanField(default=False)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("studio", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="access_roles", to="accounts.photographerprofile")),
        ], options={"constraints": [models.UniqueConstraint(fields=("studio", "code"), name="unique_studio_access_role")]}),
        migrations.CreateModel(name="StudioRolePermission", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("permission", models.CharField(max_length=80, choices=[(p,p) for p in sorted(set(MODULES + ACTIONS))])),
            ("scope", models.CharField(max_length=12, choices=[(s,s) for s in ("none","own","assigned","all")], default="none")),
            ("role", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="grants", to="dashboard.studiorole")),
        ], options={"constraints": [models.UniqueConstraint(fields=("role","permission"), name="unique_studio_role_grant")]}),
        migrations.CreateModel(name="StudioRoleEvent", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("action", models.CharField(max_length=40)), ("changes", models.JSONField(default=dict, blank=True)),
            ("occurred_at", models.DateTimeField(auto_now_add=True)),
            ("actor", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to="accounts.user")),
            ("role", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="events", to="dashboard.studiorole")),
        ]),
        migrations.AddField(model_name="studiomembership", name="access_role", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="memberships", to="dashboard.studiorole")),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
