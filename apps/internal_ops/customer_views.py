from django.contrib.auth import get_user_model
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, render
from django.http import HttpResponseBadRequest
from django.views.decorators.http import require_safe

from apps.galleries.models import Gallery

from .access import Capability, has_capability
from .customer_directory import directory_context
from .data_projection import read_ai_balance
from .decorators import internal_capability_required
from .models import InternalAuditEvent, SupportTicket
from .support_permissions import visible_tickets
from .audit_permissions import customer_view_events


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
    return User.objects.filter(Q(client_profile__isnull=False) | Q(photographer_profile__isnull=False)).order_by("-date_joined", "-pk")


@internal_capability_required(Capability.CUSTOMER_READ)
@require_safe
def customer_list(request):
    try:
        context = directory_context(request, legacy=True)
    except (ValueError, OverflowError):
        return HttpResponseBadRequest("Invalid customer directory filters.")
    return render(request, "internal_ops/customers/list.html", context)


@internal_capability_required(Capability.CUSTOMER_READ)
def customer_detail(request, user_id):
    customer = get_object_or_404(_customer_queryset().select_related("client_profile", "photographer_profile",
        "photographer_profile__billing_subscription__plan"), pk=user_id)
    photographer = getattr(customer, "photographer_profile", None)
    client = getattr(customer, "client_profile", None)
    subscription = None
    storage_used = 0
    gallery_count = 0
    ai_summary = None

    if photographer:
        subscription = getattr(photographer, "billing_subscription", None)
        gallery_qs = Gallery.objects.for_photographer(photographer)
        usage = gallery_qs.aggregate(gallery_count=Count("pk"), total=Sum("storage_used"))
        gallery_count = usage["gallery_count"]
        storage_used = usage["total"] or 0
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

    tickets = visible_tickets(request.user).filter(requester=customer)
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
        "support_tickets": tickets.select_related("assignee__user")[:8],
        "open_ticket_count": tickets.exclude(status__in=[SupportTicket.Status.RESOLVED, SupportTicket.Status.CLOSED]).count(),
        "recent_customer_activity": customer_view_events(request.user, customer.pk).select_related("actor__user").only(
            "pk", "created_at", "actor_id", "actor__user_id", "actor__user__first_name",
            "actor__user__last_name", "actor__user__email")[:10],
    })
