"""Purpose-limited internal notes. Append-only service, no export or CRM bridge."""
from uuid import UUID
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import transaction
from .access import Capability, fresh_capability_actor, has_capability
from .customer_privacy import _customer_scope
from .governance import record_audit
from .models import CustomerOperationalNote

PAGE_SIZE=25

def notes_enabled():
    return getattr(settings,"IW612_NOTES_WRITE_ENABLED",False) is True

def notes_context(actor,user_id,before=None,*,audit=False):
    current=fresh_capability_actor(actor,Capability.CUSTOMER_READ,Capability.CUSTOMER_NOTES_READ)
    target=_customer_scope(user_id).values("pk","first_name","last_name","email").first()
    if target is None:
        return None
    target["name"]=(target.pop("first_name")+" "+target.pop("last_name")).strip() or target["email"]
    if before is not None and (type(before) is not int or not 0<before<=2**63-1):
        raise ValueError("Invalid note page.")
    qs=CustomerOperationalNote.objects.filter(customer_id=user_id)
    if before is not None:
        qs=qs.filter(pk__lt=before)
    rows=list(qs.order_by("-pk").values("pk","body","created_at","author__employee_profile__pk")[:PAGE_SIZE+1])
    for row in rows:
        author=row.pop("author__employee_profile__pk")
        row["author_label"]=f"Employee record {author}" if author else "Administrator / former author"
    if audit:
        record_audit(actor=getattr(current,"employee_profile",None),category="customer",
            action="internal.customer.note.view",target_type="accounts.User",target_id=user_id,
            summary="Viewed internal customer notes")
    return {"target":target,"notes":rows[:PAGE_SIZE],"next_before":rows[PAGE_SIZE-1]["pk"] if len(rows)>PAGE_SIZE else None,
        "can_write":notes_enabled() and has_capability(current,Capability.CUSTOMER_NOTES_WRITE)}

@transaction.atomic
def append_note(actor,user_id,submission_id,body):
    if not notes_enabled():
        raise PermissionDenied("Customer note creation is disabled.")
    current=fresh_capability_actor(actor,Capability.CUSTOMER_READ,Capability.CUSTOMER_NOTES_READ,Capability.CUSTOMER_NOTES_WRITE)
    if not isinstance(user_id,UUID) or not isinstance(submission_id,UUID) or not isinstance(body,str) or not body.strip() or len(body)>2000:
        raise ValueError("A nonempty note of at most 2000 characters is required.")
    from .customer_lifecycle import _lock_users_and_assignments
    _lock_users_and_assignments([current.pk,user_id])
    current=fresh_capability_actor(actor,Capability.CUSTOMER_READ,Capability.CUSTOMER_NOTES_READ,Capability.CUSTOMER_NOTES_WRITE)
    if not _customer_scope(user_id).exists():
        raise PermissionDenied("Customer unavailable.")
    body=body.strip()
    note,created=CustomerOperationalNote.objects.get_or_create(submission_id=submission_id,defaults={
        "customer_id":user_id,"author_id":current.pk,"body":body})
    if not created and (note.customer_id!=user_id or note.author_id!=current.pk or note.body!=body):
        raise ValueError("Submission is no longer valid.")
    if created:
        record_audit(actor=getattr(current,"employee_profile",None),category="customer",
            action="internal.customer.note.create",target_type="accounts.User",target_id=user_id,
            summary="Added internal customer note",metadata={"note_id":note.pk})
    return note.pk
