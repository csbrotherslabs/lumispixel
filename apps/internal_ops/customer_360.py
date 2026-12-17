"""Canonical read-only customer and owned-workspace projections."""
from django.db.models import Count, Sum, Exists, OuterRef
from apps.accounts.models import User, PhotographerProfile
from apps.billing.models import Subscription
from apps.galleries.models import Gallery
from .access import Capability, fresh_capability_actor, has_capability
from .customer_identity import classify, _member_rows
from .customer_privacy import _customer_scope
from .support_integrations import record_summary
from .audit_permissions import _customer_view_events_for_current
from .models import InternalAuditEvent, ApprovalRequest
from .approval_permissions import _visible_approvals_for_current

RELATION_LIMIT=20
GALLERY_LIMIT=10000

def label(choices,value):
    return dict(choices).get(value,"Unknown")

def _workspace_resources(actor, workspace_id):
    """Private helper: caller must resolve canonical owned workspace first."""
    result={}
    if has_capability(actor,Capability.BILLING_READ):
        sub=Subscription.objects.filter(photographer_id=workspace_id).values("pk","plan__name","status").first()
        result["billing"]={"plan":sub["plan__name"],"status":label(Subscription.Status.choices,sub["status"])} if sub else None
        if sub and has_capability(actor, Capability.FINANCE_PLATFORM_READ):
            from django.urls import reverse
            result["billing"]["detail_url"] = reverse("internal_ops:subscription_detail", args=[sub["pk"]])
    if has_capability(actor,Capability.STORAGE_READ):
        # Aggregate only a bounded owner slice, not a whole-platform scan.
        from apps.dashboard.tenant_integrity import consistent
        usage=consistent(Gallery.objects.filter(photographer_id=workspace_id)).order_by("pk")[:GALLERY_LIMIT+1].aggregate(
            galleries=Count("pk"),bytes=Sum("storage_used"))
        result["storage"]={"galleries":usage["galleries"],"bytes":usage["bytes"] or 0} if usage["galleries"]<=GALLERY_LIMIT else None
        result["storage_over_limit"]=usage["galleries"]>GALLERY_LIMIT
    if has_capability(actor,Capability.AI_READ):
        from .data_projection import read_ai_balance
        result["ai"]=read_ai_balance(workspace_id)
    return result

def owned_workspace(actor, workspace_id):
    """Exact owned profile; no resource or tenant data inherited from members."""
    current=fresh_capability_actor(actor,Capability.CUSTOMER_READ,Capability.PHOTOGRAPHER_READ)
    fields=["pk","user_id","business_name","display_name","business_type","created_at","onboarding_completed",
        "public_profile_enabled","user__account_status","user__is_active","user__first_name","user__last_name","user__email"]
    if has_capability(current,Capability.CUSTOMER_SECURITY_READ):
        fields.append("verification_status")
    row=PhotographerProfile.objects.filter(pk=workspace_id).values(*fields).first()
    if row is None:
        return None
    row["name"]=row["business_name"] or row["display_name"] or f"Workspace {workspace_id}"
    row["owner_name"]=(row.pop("user__first_name")+" "+row.pop("user__last_name")).strip() or row["user__email"]
    row["owner_email"]=row.pop("user__email")
    row["status_label"]=label(User.AccountStatus.choices,row.pop("user__account_status"))
    row["business_label"]=label(PhotographerProfile.BusinessType.choices,row["business_type"])
    if "verification_status" in row:
        row["verification"]=label(PhotographerProfile.VerificationStatus.choices,row.pop("verification_status"))
    members=list(_member_rows().filter(studio_id=workspace_id).exclude(user_id=row["user_id"]).order_by("pk").values("user_id","role","status")[:RELATION_LIMIT+1])
    row["members"]=members[:RELATION_LIMIT]
    row["more_members"]=len(members)>RELATION_LIMIT
    row["resources"]=_workspace_resources(current,workspace_id)
    return row

def customer_context(actor,user_id):
    current=fresh_capability_actor(actor,Capability.CUSTOMER_READ)
    private=has_capability(current,Capability.CUSTOMER_PRIVATE_READ)
    security=has_capability(current,Capability.CUSTOMER_SECURITY_READ)
    photo=has_capability(current,Capability.PHOTOGRAPHER_READ)
    fields=["pk","email","first_name","last_name","date_joined","account_status","is_active",
        "primary_role","onboarding_completed","client_profile__pk","photographer_profile__pk","has_member",
        "is_staff","is_superuser","employee_profile__pk"]
    if private:
        fields+=["last_active_workspace","client_profile__marketing_emails"]
    if security:
        fields+=["email_verified","email_verified_at","required_password_reset","last_login"]
    if photo:
        fields+=["photographer_profile__business_name","photographer_profile__display_name","photographer_profile__business_type"]
    row=_customer_scope(user_id).values(*fields).first()
    if row is None:
        return None
    owner=row["photographer_profile__pk"]
    customer={k:row[k] for k in ("pk","email","first_name","date_joined","account_status","is_active","onboarding_completed")}
    customer["display_name"]=(row["first_name"]+" "+row["last_name"]).strip() or row["email"]
    customer["classification"]=classify(client=row["client_profile__pk"] is not None,owner=owner is not None,member=row["has_member"]).value.replace("_"," ").title()
    customer["status_label"]=label(User.AccountStatus.choices,row["account_status"])
    customer["primary_role"]=label(User.PrimaryRole.choices,row["primary_role"])
    customer["can_login"]=row["is_active"] and row["account_status"] in (User.AccountStatus.ACTIVE,User.AccountStatus.RESTRICTED,User.AccountStatus.PENDING_EMAIL_VERIFICATION)
    if private:
        customer["private"]={"last_workspace":label(User.Workspace.choices,row["last_active_workspace"]),"marketing_emails":row["client_profile__marketing_emails"]}
    if security:
        customer["security"]={k:row[k] for k in ("email_verified","email_verified_at","required_password_reset","last_login")}
    owned=None
    memberships=[]
    resources={}
    if photo:
        if owner:
            owned={"pk":owner,"name":row["photographer_profile__business_name"] or row["photographer_profile__display_name"] or f"Workspace {owner}",
                "type":label(PhotographerProfile.BusinessType.choices,row["photographer_profile__business_type"])}
            resources=_workspace_resources(current,owner)
        members=_member_rows().filter(user_id=user_id)
        if owner:
            members=members.exclude(studio_id=owner)
        memberships=list(members.order_by("pk").values("studio_id","role","status","studio__business_name","studio__display_name")[:RELATION_LIMIT+1])
        for m in memberships:
            m["name"]=m.pop("studio__business_name") or m.pop("studio__display_name") or f"Workspace {m['studio_id']}"
    support=record_summary(current,customer_id=user_id)
    open_count=support["active"]
    recent=support["recent"]
    # Approval history is scoped independently from customer visibility.
    # Only dedicated lifecycle requests, no reason/raw proposed changes.
    evidence=InternalAuditEvent.objects.filter(category="security",
        action="internal.customer.lifecycle.request",target_type="approval_request",target_id=OuterRef("reference"))
    approvals=list(_visible_approvals_for_current(current).filter(kind=ApprovalRequest.Kind.ACCOUNT_RESTRICTION,
        target_type="accounts.User",target_id=str(user_id)).filter(Exists(evidence))
        .order_by("-created_at","-pk").values("reference","status","created_at")[:8])
    for approval in approvals:
        approval["status_label"]=label(ApprovalRequest.Status.choices,approval["status"])
    protected=row["is_staff"] or row["is_superuser"] or row["employee_profile__pk"] is not None or current.pk==user_id
    return {"customer":customer,"owned":owned,"memberships":memberships[:RELATION_LIMIT],
        "more_memberships":len(memberships)>RELATION_LIMIT,"show_workspace_relationships":photo,
        "resources":resources,"show_customer_private":private,"support_tickets":recent,"open_ticket_count":open_count,"support_summary":support,
        "can_request_lifecycle":not protected and has_capability(current,Capability.CUSTOMER_LIFECYCLE_REQUEST),
        "lifecycle_approvals":approvals,"actor":current}

def audit_customer_view(current,user_id):
    InternalAuditEvent.objects.create(actor=getattr(current,"employee_profile",None),category="customer",
        action="internal.customer.view",target_type="accounts.User",target_id=str(user_id),
        summary="Viewed customer account",metadata={"superuser":current.is_superuser})
    return list(_customer_view_events_for_current(current,user_id).values("pk","actor_id","created_at")[:10])
