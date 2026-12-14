"""IW7 read models. No personnel mutation or new grant is performed here."""
from hashlib import sha256

from django.contrib.auth.hashers import UNUSABLE_PASSWORD_PREFIX
from django.db.models import Count, Q
from django.utils import timezone

from apps.notifications.models import EmailDelivery, EmailSupersession
from .access import Capability, can_enter_internal, has_capability
from .models import EmployeeProfile
from .record_permissions import directory_eligibility

SORTS = {
    "default": ("pk",),
    "employee_id": ("employee_id", "pk"),
    "employee_id_desc": ("-employee_id", "-pk"),
    "newest": ("-created_at", "-pk"),
    "oldest": ("created_at", "pk"),
}
SORT_CHOICES = (
    ("default", "Default order"), ("employee_id", "Employee ID A–Z"),
    ("employee_id_desc", "Employee ID Z–A"), ("newest", "Newest added"),
    ("oldest", "Oldest added"),
)
ONBOARDING_CHOICES = (
    ("invited", "Invited status"), ("setup_required", "Active — password setup required"),
    ("credentials_ready", "Active — password configured"),
    ("unacknowledged", "Active — acknowledgement not recorded"),
    ("acknowledged", "Active — acknowledgement recorded"),
)
SETUP_REQUIRED = Q(user__password__startswith=UNUSABLE_PASSWORD_PREFIX)
ACTIVE = Q(status=EmployeeProfile.Status.ACTIVE)


def workforce_totals(scope):
    """Employment status is not login eligibility or onboarding completion."""
    data = scope.order_by().aggregate(
        total_count=Count("pk"), active_count=Count("pk", filter=ACTIVE),
        eligible_count=Count("pk", filter=directory_eligibility()),
        invited_count=Count("pk", filter=Q(status=EmployeeProfile.Status.INVITED)),
        suspended_count=Count("pk", filter=Q(status=EmployeeProfile.Status.SUSPENDED)),
        leave_count=Count("pk", filter=Q(status=EmployeeProfile.Status.LEAVE)),
        terminated_count=Count("pk", filter=Q(status=EmployeeProfile.Status.TERMINATED)),
        setup_required_count=Count("pk", filter=ACTIVE & SETUP_REQUIRED),
    )
    data["assignment_exception_count"] = data["active_count"] - data["eligible_count"]
    return data


def filter_directory(request, scope, *, manager):
    """Filter only an already authorized scope; manager filters cannot probe hidden staff."""
    params = request.GET
    q = params.get("q", "").strip()[:200]
    department = params.get("department", "all")[:60]
    role = params.get("role", "all")[:80]
    manager_id = params.get("manager", "").strip()[:32]
    status = params.get("status", "all") if manager else "all"
    onboarding = params.get("onboarding", "all") if manager else "all"
    access = params.get("access", "all") if manager else "all"
    sort = params.get("sort", "default")
    if sort not in SORTS:
        sort = "default"
    if status not in EmployeeProfile.Status.values:
        status = "all"
    if onboarding not in dict(ONBOARDING_CHOICES):
        onboarding = "all"
    if access not in ("eligible", "exception"):
        access = "all"

    rows = scope
    if q:
        for term in q.split()[:8]:
            rows = rows.filter(Q(employee_id__icontains=term) | Q(user__email__icontains=term)
                               | Q(user__first_name__icontains=term) | Q(user__last_name__icontains=term)
                               | Q(title__icontains=term))
    if department == "unassigned":
        rows = rows.filter(department__isnull=True)
    elif department != "all":
        rows = rows.filter(department__code=department)
    if role != "all":
        rows = rows.filter(role__code=role)
    if manager_id:
        visible_managers = scope.filter(employee_id__iexact=manager_id).order_by().values("pk")
        rows = rows.filter(manager_id__in=visible_managers)
    if status != "all":
        rows = rows.filter(status=status)
    if onboarding == "invited":
        rows = rows.filter(status=EmployeeProfile.Status.INVITED)
    elif onboarding == "setup_required":
        rows = rows.filter(ACTIVE & SETUP_REQUIRED)
    elif onboarding == "credentials_ready":
        rows = rows.filter(ACTIVE).exclude(SETUP_REQUIRED)
    elif onboarding == "unacknowledged":
        rows = rows.filter(ACTIVE, onboarding_acknowledged_at__isnull=True)
    elif onboarding == "acknowledged":
        rows = rows.filter(ACTIVE, onboarding_acknowledged_at__isnull=False)
    if access == "eligible":
        rows = rows.filter(directory_eligibility())
    elif access == "exception":
        rows = rows.filter(ACTIVE).exclude(pk__in=scope.filter(directory_eligibility()).order_by().values("pk"))
    return rows, SORTS[sort], {
        "query": q, "selected_department": department, "selected_role": role,
        "selected_manager": manager_id, "selected_status": status,
        "selected_onboarding": onboarding, "selected_access": access, "selected_sort": sort,
        "sort_choices": SORT_CHOICES, "onboarding_choices": ONBOARDING_CHOICES,
    }


def invitation_summaries(employees):
    """Resolve current invitation evidence by exact supersession scope, never expose payloads."""
    employees = list(employees)
    by_scope = {sha256(f"employee.invite:{e.pk}".encode()).hexdigest(): e for e in employees}
    evidence = EmailSupersession.objects.filter(
        scope__in=by_scope, current__lifecycle_kind="employee.invite",
    ).values("scope", "current__supersession_scope", "current__event_key",
             "current__lifecycle_context", "current__recipients", "current__status",
             "current__created_at", "current__sent_at", "current__expires_at", "current__payload_purged_at")
    result = {}
    now = timezone.now()
    for row in evidence:
        employee = by_scope[row["scope"]]
        context = row["current__lifecycle_context"]
        recipients = row["current__recipients"]
        if (row["current__supersession_scope"] != row["scope"]
                or not (row["current__event_key"] or "").startswith(f"employee.invite:{employee.pk}:")
                or not isinstance(context, dict)
                or (not (context == {} and row["current__payload_purged_at"])
                    and (context.get("employee_id") != employee.pk or context.get("user_id") != str(employee.user_id)))
                or not isinstance(recipients, list) or len(recipients) != 1
                or not isinstance(recipients[0], str)
                or recipients[0].casefold() != employee.user.email.casefold()):
            continue
        status = row["current__status"]
        result[employee.pk] = {
            "status": dict(EmailDelivery.Status.choices).get(status, "Unknown"),
            "created_at": row["current__created_at"], "sent_at": row["current__sent_at"],
            "expires_at": row["current__expires_at"],
            "validity_elapsed": bool(row["current__expires_at"] and row["current__expires_at"] <= now),
            "setup": context.get("setup") is True,
        }
    return result


def profile_access(target):
    """Policy grants, not a claim that a user has authenticated or can perform every record action."""
    return {
        "entry": can_enter_internal(target.user, target),
        "capabilities": [cap.value for cap in Capability if has_capability(target.user, cap, target)],
        "password_configured": target.user.has_usable_password(),
    }
