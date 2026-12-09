from django.contrib.auth import get_user_model
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, render

from apps.billing.models import Subscription
from apps.galleries.models import Gallery

from .access import Capability, has_capability
from .data_projection import read_ai_balance
from .decorators import internal_capability_required
from .models import InternalAuditEvent, SupportTicket
from .support_permissions import visible_tickets, visible_audit_events


User = get_user_model()
GIB = 1024 ** 3


def _format_bytes(value):
    value = int(value or 0)
    if value >= 1024 ** 4:
        return f"{value / 1024 ** 4:.1f} TB"
    if value >= GIB:
        amount = value / GIB
        return f"{amount:.0f} GB" if amount.is_integer() else f"{amount:.1f} GB"
    if value >= 1024 ** 2:
        return f"{value / 1024 ** 2:.1f} MB"
    return "0 GB" if value == 0 else f"{value / 1024:.1f} KB"


def _customer_queryset():
    return User.objects.filter(Q(client_profile__isnull=False) | Q(photographer_profile__isnull=False)).distinct().order_by("-date_joined")


@internal_capability_required(Capability.CUSTOMER_READ)
def customer_list(request):
    query = request.GET.get("q", "").strip()
    account_type = request.GET.get("type", "all").strip().lower()
    status = request.GET.get("status", "all").strip().lower()
    customers = _customer_queryset()
    if query:
        customers = customers.filter(Q(email__icontains=query) | Q(first_name__icontains=query) | Q(last_name__icontains=query) | Q(photographer_profile__business_name__icontains=query) | Q(photographer_profile__display_name__icontains=query) | Q(client_profile__display_name__icontains=query)).distinct()
    if account_type == "photographer":
        customers = customers.filter(photographer_profile__isnull=False)
    elif account_type == "client":
        customers = customers.filter(client_profile__isnull=False)
    if status != "all" and status in dict(User.AccountStatus.choices):
        customers = customers.filter(account_status=status)

    customer_rows = []
    for customer in customers[:100]:
        photographer = getattr(customer, "photographer_profile", None)
        subscription = Subscription.objects.select_related("plan").filter(photographer=photographer).first() if photographer else None
        customer_rows.append({"user": customer, "photographer": photographer, "client": getattr(customer, "client_profile", None), "subscription": subscription})

    return render(request, "internal_ops/customers/list.html", {
        "customer_rows": customer_rows,
        "query": query,
        "account_type": account_type,
        "status_filter": status,
        "customer_count": _customer_queryset().count(),
        "photographer_count": _customer_queryset().filter(photographer_profile__isnull=False).count(),
        "client_count": _customer_queryset().filter(client_profile__isnull=False).count(),
    })


@internal_capability_required(Capability.CUSTOMER_READ)
def customer_detail(request, user_id):
    customer = get_object_or_404(_customer_queryset(), pk=user_id)
    photographer = getattr(customer, "photographer_profile", None)
    client = getattr(customer, "client_profile", None)
    subscription = None
    storage_used = 0
    gallery_count = 0
    ai_summary = None

    if photographer:
        subscription = Subscription.objects.select_related("plan").filter(photographer=photographer).first()
        gallery_qs = Gallery.objects.for_photographer(photographer)
        gallery_count = gallery_qs.count()
        storage_used = gallery_qs.aggregate(total=Sum("storage_used"))["total"] or 0
        if subscription:
            balance = read_ai_balance(photographer.pk)
            if balance:
                ai_summary = {"used": balance["included_consumed"], "reserved": balance["included_reserved"],
                    "remaining": balance["included_remaining"], "allowance": balance["included_allowance"],
                    "purchased": balance["purchased_available"], "limit_type": balance["allowance_limit_type"],
                    "period_end": balance["period_ends_at"]}

    InternalAuditEvent.objects.create(
        actor=request.employee_profile,
        category=InternalAuditEvent.Category.CUSTOMER,
        action="internal.customer.view",
        target_type="accounts.User",
        target_id=str(customer.pk),
        summary="Viewed customer account",
        metadata={"superuser": request.user.is_superuser},
    )

    account_types = []
    if photographer:
        account_types.append("Photographer")
    if client:
        account_types.append("Client")

    return render(request, "internal_ops/customers/detail.html", {
        "customer": customer,
        "show_customer_private": has_capability(request.user, Capability.CUSTOMER_PRIVATE_READ, request.employee_profile),
        "photographer": photographer,
        "client_profile": client,
        "subscription": subscription,
        "account_types": account_types,
        "gallery_count": gallery_count,
        "storage_used": _format_bytes(storage_used),
        "ai_summary": ai_summary,
        "support_tickets": visible_tickets(request.user).filter(requester=customer).select_related("assignee__user")[:8],
        "open_ticket_count": visible_tickets(request.user).filter(requester=customer).exclude(status__in=[SupportTicket.Status.RESOLVED, SupportTicket.Status.CLOSED]).count(),
        "recent_customer_activity": visible_audit_events(request.user, InternalAuditEvent.objects.all()).filter(target_type="accounts.User", target_id=str(customer.pk), category=InternalAuditEvent.Category.CUSTOMER, action="internal.customer.view").select_related("actor__user")[:10],
    })
