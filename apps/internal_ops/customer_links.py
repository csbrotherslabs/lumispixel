"""Navigation hints only: each destination independently authorizes access."""
from uuid import UUID
from django.urls import reverse
from apps.accounts.models import PhotographerProfile
from .access import Capability,has_capability
from .customer_privacy import _customer_scope

def account_link(actor,user_id):
    if not has_capability(actor,Capability.CUSTOMER_READ):
        return ""
    try:
        user_id=UUID(str(user_id))
    except (ValueError,TypeError,AttributeError):
        return ""
    return reverse("internal_ops:customer_detail",args=[user_id]) if _customer_scope(user_id).exists() else ""

def workspace_link(actor,workspace_id):
    if not (has_capability(actor,Capability.CUSTOMER_READ) and has_capability(actor,Capability.PHOTOGRAPHER_READ)):
        return ""
    raw=str(workspace_id)
    if not raw.isascii() or not raw.isdecimal() or len(raw)>19:
        return ""
    pk=int(raw)
    if not 0<pk<=2**63-1:
        return ""
    return reverse("internal_ops:photographer_detail",args=[pk]) if PhotographerProfile.objects.filter(pk=pk).exists() else ""

def approval_target_link(actor,approval):
    if approval.target_type=="accounts.User":
        return account_link(actor,approval.target_id)
    if approval.target_type=="photographer_profile":
        return workspace_link(actor,approval.target_id)
    return ""
