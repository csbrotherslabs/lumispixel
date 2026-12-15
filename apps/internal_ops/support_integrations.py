"""Small scoped support summaries for already authorized 360 records."""
from django.db.models import Count, Q
from django.utils import timezone
from .intelligence_contracts import fresh_actor
from .models import SupportTicket
from .support_operations import directory_url
from .support_permissions import visible_tickets


def record_summary(actor, *, customer_id=None, employee_id=None):
    current=fresh_actor(actor)
    scope=visible_tickets(current).order_by()
    if customer_id is not None and employee_id is None:
        scope=scope.filter(requester_id=customer_id)
        filters={"customer_id":str(customer_id)}
    elif employee_id is not None and customer_id is None:
        scope=scope.filter(assignee__employee_id=employee_id)
        filters={"owner":employee_id}
    else:
        raise ValueError("Exactly one authorized record is required.")
    active=~Q(status__in=("resolved","closed"))
    counts=scope.aggregate(total=Count("pk"),active=Count("pk",filter=active),
        overdue=Count("pk",filter=active & Q(due_at__lt=timezone.now())),
        urgent=Count("pk",filter=active & Q(priority__in=("urgent","high"))))
    recent=list(scope.order_by("-updated_at","-pk").values("reference","status","priority","created_at","updated_at")[:8])
    for item in recent:
        item["status_label"]=dict(SupportTicket.Status.choices).get(item["status"],"Unknown")
        item["priority_label"]=dict(SupportTicket.Priority.choices).get(item["priority"],"Unknown")
    return dict(**counts,recent=recent,url=directory_url(**filters),active_url=directory_url(active=1,**filters),
                overdue_url=directory_url(overdue=1,**filters))
