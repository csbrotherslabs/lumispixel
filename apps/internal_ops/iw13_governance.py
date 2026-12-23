"""IW13 D: restricted case governance; no new data-export or deletion authority."""
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.accounts.erasure import assess_account_erasure
from apps.visual_search.models import ClientBiometricDeletionRequest, ClientSelfieSearchPermission
from .access import Capability
from .approval_validation import has_review_evidence
from .iw13_access import DOMAINS, active_identity, scoped_records
from .iw13_approvals import _approval_matches
from .iw13_models import (ComplianceObligation, EvidenceReference, GovernanceStatus as State,
                          PrivacyRequest, RemediationAction)
from .iw13_services import _audit, _lock_identities, _locked_case, _preflight, _source, _uuid
from .models import SupportTicket


def _days(value):
    if type(value) is not int or not 1 <= value <= 36500:
        raise ValueError("Supply a positive, configured number of days.")
    return timedelta(days=value)


def _version(row, expected):
    if type(expected) is not int or expected != row.revision:
        raise ValueError("Case changed; reload before continuing.")


def _domain(name):
    if name not in ("privacy", "compliance"):
        raise PermissionDenied("Governance operation unavailable.")
    return DOMAINS[name]


def _write(current, name, row, action, **metadata):
    row.revision += 1
    row.save()
    _audit(current, name, row, action, **metadata)
    return row


@transaction.atomic
def submit_privacy_request(actor, *, kind, ticket_id=None, biometric_request_id=None):
    """Authenticated subject's existing request; never accept a caller-supplied subject.

    Return a receipt only. Assignment and identity scope assessment are staff work.
    Email verification establishes the account, not real-world identity or ownership
    of photographs. No document, selfie or description is copied.
    """
    if active_identity(actor) is None:
        raise PermissionDenied("Request unavailable.")
    current = _lock_identities(actor)
    if (kind not in PrivacyRequest.Kind.values
            or (ticket_id is None) == (biometric_request_id is None)):
        raise ValueError("Choose a request classification and one existing source.")
    if ticket_id is not None:
        if type(ticket_id) is not int or not 0 < ticket_id < 2**63:
            raise PermissionDenied("Request unavailable.")
        source = SupportTicket.objects.select_for_update().filter(
            pk=ticket_id, requester=current, duplicate_of__isnull=True).first()
        field = "source_ticket"
    else:
        if kind != PrivacyRequest.Kind.ERASURE or type(biometric_request_id) is not int or not 0 < biometric_request_id < 2**63:
            raise PermissionDenied("Request unavailable.")
        source = ClientBiometricDeletionRequest.objects.select_for_update().filter(
            pk=biometric_request_id, user=current).first()
        field = "biometric_request"
    if source is None:
        raise PermissionDenied("Request unavailable.")
    row, created = PrivacyRequest.objects.get_or_create(
        **{field: source}, defaults={"kind": kind, "subject": current, "identity_verified_at": timezone.now()})
    if row.subject_id != current.pk or row.kind != kind:
        raise PermissionDenied("Request unavailable.")
    if created:
        _audit(current, "privacy", row, "governance_intake")
    return row.pk


def _biometric_state(row):
    if not row.biometric_request_id or not row.subject_id:
        return None
    return ClientBiometricDeletionRequest.objects.filter(pk=row.biometric_request_id, user_id=row.subject_id).first()


@transaction.atomic
def biometric_status(actor, case_id):
    """Only the assigned privacy case's minimized source status, no vector or gallery IDs."""
    domain = DOMAINS["privacy"]
    _preflight(actor, domain.read, Capability.IW13_EVIDENCE_READ)
    current = _lock_identities(actor)
    row = _locked_case(current, domain, case_id, Capability.IW13_EVIDENCE_READ)
    source = _biometric_state(row)
    if source is None:
        raise PermissionDenied("Biometric evidence unavailable.")
    active = ClientSelfieSearchPermission.objects.filter(user_id=row.subject_id,
        purpose="public_gallery_selfie_search", withdrawn_at__isnull=True).exists()
    _audit(current, "privacy", row, "governance_read")
    from apps.visual_search.client_permissions import active_client_permission
    return {"status": source.status, "unwithdrawn_consent_record": active,
            "selfie_permission_active": active_client_permission(source.user),
            "completed_at": source.completed_at, "scope_verified": bool(source.scope_verified_at and source.scope_verified_by_id)}


@transaction.atomic
def account_erasure_status(actor, case_id):
    """Assigned privacy evidence readers see counts only, never deletion authority."""
    domain = DOMAINS["privacy"]
    _preflight(actor, domain.read, Capability.IW13_EVIDENCE_READ)
    current = _lock_identities(actor)
    row = _locked_case(current, domain, case_id, Capability.IW13_EVIDENCE_READ)
    if row.kind != PrivacyRequest.Kind.ACCOUNT_ERASURE or not row.source_ticket_id or not _source_available(row):
        raise PermissionDenied("Account erasure evidence unavailable.")
    result = assess_account_erasure(row.subject).as_counts()
    _audit(current, "privacy", row, "governance_read")
    return result




def _source_available(row):
    if not row.subject_id or not row.identity_verified_at:
        return False
    if row.source_ticket_id:
        return SupportTicket.objects.filter(pk=row.source_ticket_id, requester_id=row.subject_id).exists()
    return _biometric_state(row) is not None


def _retention_held(row):
    return row.hold_active or bool(row.data_class and ComplianceObligation.objects.filter(
        data_class=row.data_class, hold_active=True).exists())


def review_ready(name, row, current):
    if row.status != State.REVIEW or row.due_at is None:
        return False
    if name == "privacy":
        return _source_available(row)
    if _retention_held(row) or (row.kind == row.Kind.RETENTION and row.policy_version is None):
        return False
    ids = EvidenceReference.objects.filter(compliance_obligation=row, source_event__isnull=False).values_list("source_event_id", flat=True)[:100]
    return any(source is not None and not source.target_type.startswith("iw13_") for source in
               (_source(current, identifier) for identifier in ids))


@transaction.atomic
def configure_review(actor, name, case_id, *, expected_revision, deadline_days, data_class=None, retention_days=None):
    domain = _domain(name)
    _preflight(actor, domain.read, domain.manage)
    current = _lock_identities(actor)
    row = _locked_case(current, domain, case_id, domain.manage)
    _version(row, expected_revision)
    if row.status != State.OPEN:
        raise ValueError("Review has already begun.")
    deadline = _days(deadline_days)
    if name == "privacy":
        if not _source_available(row):
            raise ValueError("Authenticated intake source required.")
        if data_class is not None or retention_days is not None:
            raise ValueError("Invalid privacy configuration.")
    elif row.kind == row.Kind.RETENTION:
        if not current.is_superuser:
            raise PermissionDenied("Administrator must configure retention policy versions.")
        if data_class not in row.DataClass.values:
            raise ValueError("Choose a data class.")
        _days(retention_days)
        latest = ComplianceObligation.objects.filter(data_class=data_class).aggregate(v=Max("policy_version"))["v"] or 0
        row.data_class, row.retention_days, row.policy_version = data_class, retention_days, latest + 1
    elif data_class is not None or retention_days is not None:
        raise ValueError("Retention configuration requires a retention obligation.")
    received = row.created_at
    if name == "privacy":
        # Reconciliation must not reset the original intake deadline.
        received = row.source_ticket.created_at if row.source_ticket_id else row.biometric_request.requested_at
    row.due_at = received + deadline
    row.status = State.REVIEW
    return _write(current, name, row, "governance_config", status=row.status)


@transaction.atomic
def set_retention_hold(actor, case_id, *, expected_revision, active):
    """Block the IW13 retention review/handoff, not existing statutory erasure."""
    domain = DOMAINS["compliance"]
    _preflight(actor, Capability.IW13_CASE_ASSIGN)
    current = _lock_identities(actor)
    row = _locked_case(current, domain, case_id, domain.manage, Capability.IW13_CASE_ASSIGN)
    _version(row, expected_revision)
    if row.kind != row.Kind.RETENTION or row.status not in (State.OPEN, State.REVIEW) or type(active) is not bool:
        raise ValueError("Invalid retention hold.")
    if row.hold_active == active:
        return row
    if not active:
        # The placing administrator cannot also lift the hold.
        from .models import InternalAuditEvent
        latest = InternalAuditEvent.objects.filter(action="iw13.compliance.governance_hold", target_id=row.pk.hex,
            target_type=domain.target).order_by("-created_at", "-pk").first()
        if latest is None or latest.metadata.get("active") is not True or latest.metadata.get("actor_user_id") == str(current.pk):
            raise PermissionDenied("Independent hold release required.")
    row.hold_active = active
    return _write(current, "compliance", row, "governance_hold", active=active)


def _approved(row, domain):
    actions = RemediationAction.objects.filter(**{domain.field: row}, kind=domain.remedies[0],
        case_revision=row.revision, approval__status="approved").select_related("approval")
    return next((a for a in actions if _approval_matches(a, a.approval) and a.approval.reviewed_by_user_id
                 and a.approval.reviewed_by_user_id != a.requested_by_id and has_review_evidence(a.approval)), None)


@transaction.atomic
def resolve_review(actor, name, case_id, *, expected_revision):
    """Record an independently reviewed disposition, never execute a deletion/export."""
    domain = _domain(name)
    preflight = _preflight(actor, domain.read, domain.manage)
    case_id = _uuid(case_id)
    subject_id = None
    if name == "privacy":
        subject_id = scoped_records(preflight, domain).filter(
            pk=case_id, kind=PrivacyRequest.Kind.ACCOUNT_ERASURE).values_list("subject_id", flat=True).first()
    current = _lock_identities(actor, *([subject_id] if subject_id else []))
    row = _locked_case(current, domain, case_id, domain.manage)
    _version(row, expected_revision)
    if not review_ready(name, row, current):
        raise ValueError("Review prerequisites are missing.")
    approved = _approved(row, domain)
    if approved is None:
        raise PermissionDenied("Independent review required.")
    metadata = {}
    if name == "privacy":
        row.disposition = "referred"
        if row.kind == PrivacyRequest.Kind.ACCOUNT_ERASURE:
            if not subject_id or subject_id != row.subject_id or not row.source_ticket_id:
                raise ValueError("Account erasure intake source unavailable.")
            # The counts are a referral snapshot, not a retention or execution decision.
            metadata["gallery_dependencies"] = assess_account_erasure(row.subject).as_counts()
            metadata["erasure_executed"] = False
        if row.biometric_request_id:
            source = ClientBiometricDeletionRequest.objects.select_for_update().filter(
                pk=row.biometric_request_id, user_id=row.subject_id).first()
            if (source is None or source.status != source.Status.COMPLETED or not source.completed_at
                    or not source.scope_verified_at or not source.scope_verified_by_id):
                raise ValueError("Existing biometric workflow has not verified completion.")
            row.disposition = "verified_scope"
    row.reviewed_remediation = approved
    row.resolved_by = current
    row.status = State.RESOLVED
    result = _write(current, name, row, "transition", status=row.status, **metadata)
    if name == "privacy" and row.kind == PrivacyRequest.Kind.ACCOUNT_ERASURE:
        from apps.notifications.models import Notification
        from apps.notifications.services import notify_user
        notify_user(recipient=row.subject, category=Notification.Category.SYSTEM,
            title="Privacy request update",
            message="Your account erasure request was referred for authorized fulfillment. Your account and gallery ownership have not been deleted.")
    return result


@transaction.atomic
def close_review(actor, name, case_id, *, expected_revision):
    domain = _domain(name)
    _preflight(actor, Capability.IW13_CASE_ASSIGN)
    current = _lock_identities(actor)
    row = _locked_case(current, domain, case_id, domain.manage, Capability.IW13_CASE_ASSIGN)
    _version(row, expected_revision)
    if row.status != State.RESOLVED or not row.resolved_by_id or row.resolved_by_id == current.pk:
        raise PermissionDenied("Independent closure required.")
    action = row.reviewed_remediation
    if (action is None or getattr(action, domain.field + "_id") != row.pk or action.kind != domain.remedies[0]
            or action.case_revision != row.revision - 1 or not action.approval_id
            or action.approval.status != "approved" or not _approval_matches(action, action.approval)
            or not has_review_evidence(action.approval)):
        raise PermissionDenied("Independent review evidence unavailable.")
    if name == "privacy" and not _source_available(row):
        raise ValueError("Intake source unavailable.")
    if name == "compliance" and _retention_held(row):
        raise ValueError("Retention review is on hold.")
    row.status, row.closed_at = State.CLOSED, timezone.now()
    return _write(current, name, row, "transition", status=row.status)


def retention_review_plan(actor, case_id):
    """Advisory cutoff; no automatic collection, disposal or global hold enforcement."""
    domain = DOMAINS["compliance"]
    with transaction.atomic():
        _preflight(actor, domain.read)
        current = _lock_identities(actor)
        row = _locked_case(current, domain, case_id)
        if row.kind != row.Kind.RETENTION or row.policy_version is None:
            raise ValueError("Retention policy not configured.")
        return {"policy_version": row.policy_version, "data_class": row.data_class,
                "cutoff": timezone.now() - timedelta(days=row.retention_days),
                "hold_active": _retention_held(row),
                "review_complete": row.status in (State.RESOLVED, State.CLOSED),
                "disposal_authorized": False}


def governance_queue(actor, name, *, overdue=False):
    """Bounded, assigned-record queue; no identities or source identifiers."""
    domain = _domain(name)
    records = scoped_records(active_identity(actor), domain).filter(status__in=(State.OPEN, State.REVIEW))
    if overdue:
        records = records.filter(due_at__lt=timezone.now())
    return records.order_by("due_at", "created_at", "pk").values("id", "kind", "status", "due_at", "revision")[:100]


@transaction.atomic
def reconcile_biometric_intake(actor, request_id):
    """Admin-only recovery of a durable existing source if capture was missed.

    An active verified account establishes account-level provenance only.
    No staff operation can invent the source, subject or verified erasure.
    """
    from django.contrib.auth import get_user_model
    _preflight(actor, Capability.IW13_CASE_ASSIGN)
    if type(request_id) is not int or not 0 < request_id < 2**63:
        raise PermissionDenied("Request unavailable.")
    subject = ClientBiometricDeletionRequest.objects.filter(pk=request_id).values_list("user_id", flat=True).first()
    if subject is None:
        raise PermissionDenied("Request unavailable.")
    current = _lock_identities(actor, subject)
    _preflight(current, Capability.IW13_CASE_ASSIGN)
    source = ClientBiometricDeletionRequest.objects.select_for_update().filter(pk=request_id, user_id=subject).first()
    account = get_user_model().objects.filter(pk=subject).first()
    if source is None or active_identity(account) is None:
        raise PermissionDenied("Request unavailable.")
    row, created = PrivacyRequest.objects.get_or_create(biometric_request=source,
        defaults={"kind": PrivacyRequest.Kind.ERASURE, "subject_id": subject, "identity_verified_at": timezone.now()})
    if row.subject_id != subject or row.kind != PrivacyRequest.Kind.ERASURE:
        raise PermissionDenied("Request unavailable.")
    if created:
        _audit(current, "privacy", row, "governance_intake")
    return row.pk


def capture_biometric_intake(user_id, request_id):
    """Post-commit best-effort capture; native deletion remains authoritative."""
    from django.contrib.auth import get_user_model
    account = get_user_model().objects.filter(pk=user_id).first()
    if active_identity(account) is not None:
        submit_privacy_request(account, kind=PrivacyRequest.Kind.ERASURE, biometric_request_id=request_id)
