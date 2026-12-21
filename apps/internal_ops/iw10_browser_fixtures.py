"""Explicit catalog fixtures for isolated browser tests after database flush."""
from apps.billing.models import Plan, PlanAllowance
from .iw3_fixtures import assert_test_database


def seed_free_browser_plan():
    assert_test_database()
    plan, _ = Plan.objects.update_or_create(
        code="free", defaults={"name": "Free", "is_active": True,
                               "is_public": True, "customer_selectable": True})
    for key, label, value, unit in (
        ("storage_bytes", "Storage", 5 * 1024 ** 3, "bytes"),
        ("active_galleries", "Active galleries", 3, "galleries"),
        ("crm_contacts", "CRM contacts", 25, "contacts"),
        ("team_members", "Team members", 1, "members"),
        ("ai_monthly_actions", "Monthly AI image actions", 100, "actions"),
    ):
        PlanAllowance.objects.update_or_create(
            plan=plan, key=key, defaults={"label": label, "limit_type": "numeric",
                                           "value": value, "unit": unit})
    return plan
