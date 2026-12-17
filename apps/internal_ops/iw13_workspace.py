"""IW13 workspace: scoped projections and adapters to existing governed commands."""
from uuid import UUID

from django.conf import settings
from django.contrib import messages
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_GET

from .access import Capability, eligible_employee, has_capability
from .decorators import internal_employee_required
from .iw13_access import (DOMAINS, active_identity, domain_for, permits, scoped_records,
                          _visible_remediation_approvals_for_current)
from .iw13_governance import (biometric_status, close_review, configure_review, reconcile_biometric_intake,
                              resolve_review, retention_review_plan, set_retention_hold)
from .iw13_models import EvidenceReference, RemediationAction, TrustSafetyCase
from .iw13_safety import advance_case, promote_referral, read_referral, visible_referrals
from .iw13_security import advance_incident, incident_observations, promote_observation, visible_observations
from .iw13_services import assign_case, link_evidence, open_case, read_evidence, request_remediation
from .models import EmployeeProfile
from .pagination import window

LABELS = {"security": ("Security incidents", "bi-shield-lock", "Investigate observed account and media security concerns."),
          "safety": ("Trust & safety", "bi-shield-check", "Triage reports and track independently reviewed investigations."),
          "privacy": ("Privacy requests", "bi-person-lock", "Track data-rights requests and verified biometric deletion scope."),
          "compliance": ("Compliance & retention", "bi-clipboard-check", "Review policy obligations, deadlines and retention holds.")}
FINAL = ("resolved", "closed")
SALT = "iw13.workspace.v1"


def _current(request, name=None):
    current = active_identity(request.user)
    if name is not None:
        if not permits(current, domain_for(name).read):
            raise PermissionDenied("Workspace unavailable.")
    elif not any(permits(current, d.read) for d in DOMAINS.values()):
        raise PermissionDenied("Workspace unavailable.")
    return current


def _nav(current, selected=""):
    return [{"key": k, "label": LABELS[k][0], "icon": LABELS[k][1], "selected": k == selected}
            for k, d in DOMAINS.items() if permits(current, d.read)]


def _token(current, name, action, target="", revision=None):
    return signing.dumps([str(current.pk), name, action, str(target), revision], salt=SALT)


def _validate(request, current, name, action, target="", revision=None):
    token = request.POST.get("version", "")
    try:
        if len(token) > 1024 or signing.loads(token, salt=SALT, max_age=1800) != [
                str(current.pk), name, action, str(target), revision]:
            raise signing.BadSignature()
    except (signing.BadSignature, TypeError, ValueError):
        raise ValueError("This form has changed or expired. Reload and try again.") from None


def _positive(value, maximum=2**63-1):
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal() or len(value) > 19:
        raise ValueError("Enter a valid positive number.")
    n = int(value)
    if not 1 <= n <= maximum:
        raise ValueError("Enter a valid positive number.")
    return n


def _stats(records, name):
    # A single aggregate on the authorized queryset. No customer identities, raw payloads or global totals.
    filters = {"active": Count("pk", filter=~Q(status__in=FINAL)),
               "unassigned": Count("pk", filter=~Q(status__in=FINAL) & Q(assigned_to__isnull=True)),
               "closed": Count("pk", filter=Q(status="closed"))}
    if name in ("privacy", "compliance"):
        filters["attention"] = Count("pk", filter=~Q(status__in=FINAL) & Q(due_at__lt=timezone.now()))
    else:
        filters["attention"] = Count("pk", filter=~Q(status__in=FINAL) & Q(severity__in=("high", "critical")))
    return records.aggregate(**filters)


def _context(current, name=""):
    return {"active_nav": "iw13", "domain_tabs": _nav(current, name), "domain": name}


@internal_employee_required
@require_GET
def overview(request):
    current = _current(request)
    cards = []
    for tab in _nav(current):
        key = tab["key"]
        cards.append({**tab, "description": LABELS[key][2], **_stats(scoped_records(current, DOMAINS[key]), key)})
    return render(request, "internal_ops/iw13/overview.html", {**_context(current), "cards": cards})


@internal_employee_required
@require_http_methods(["GET", "POST"])
def register(request, name):
    d = domain_for(name)
    current = _current(request, name)
    manage = permits(current, d.manage)
    admin = permits(current, Capability.IW13_CASE_ASSIGN)
    error = ""
    if request.method == "POST":
        action = request.POST.get("action")
        if not manage:
            raise PermissionDenied("Workspace operation unavailable.")
        try:
            if action == "create" and name != "privacy":
                _validate(request, current, name, action)
                row = open_case(current, name, request.POST.get("kind"))
            elif action == "promote" and name in ("security", "safety"):
                target = UUID(request.POST.get("target", ""))
                _validate(request, current, name, action, target)
                row = (promote_observation if name == "security" else promote_referral)(current, target)
            elif action == "reconcile" and name == "privacy" and admin:
                _validate(request, current, name, action)
                pk = reconcile_biometric_intake(current, _positive(request.POST.get("request_id")))
                return redirect("internal_ops:iw13_detail", name=name, case_id=pk)
            else:
                raise PermissionDenied("Workspace operation unavailable.")
            return redirect("internal_ops:iw13_detail", name=name, case_id=row.pk)
        except ValueError as exc:
            error = str(exc) if action != "promote" else "Intake form invalid or expired. Reload and try again."
    records = scoped_records(current, d)
    stats = _stats(records, name)
    choices = d.model._meta.get_field("status").choices
    status = request.GET.get("status", "active")
    if status == "active":
        records = records.exclude(status__in=FINAL)
    elif status == "overdue" and name in ("privacy", "compliance"):
        records = records.exclude(status__in=FINAL).filter(due_at__lt=timezone.now())
    elif status in dict(choices):
        records = records.filter(status=status)
    elif status != "all":
        status = "active"
        records = records.exclude(status__in=FINAL)
    kind = request.GET.get("kind", "")
    if kind in d.model.Kind.values:
        records = records.filter(kind=kind)
    else:
        kind = ""
    source_filter = ""
    show_source = name == "privacy" and permits(current, Capability.IW13_EVIDENCE_READ)
    if show_source:
        source_filter = request.GET.get("source", "")
        if source_filter == "biometric":
            records = records.filter(biometric_request__isnull=False)
        elif source_filter == "support":
            records = records.filter(source_ticket__isnull=False)
        elif source_filter == "unlinked":
            records = records.filter(biometric_request__isnull=True, source_ticket__isnull=True)
        else:
            source_filter = ""
    fields = ["pk", "kind", "status", "created_at", "assigned_to__employee_id"]
    if show_source:
        fields += ["biometric_request_id", "source_ticket_id"]
    fields += ["severity"] if name in ("security", "safety") else ["due_at"]
    rows, navigation = window(request, records.values(*fields), ("-created_at", "-pk"), size=30)
    for row in rows:
        row["kind_label"] = dict(d.model.Kind.choices)[row["kind"]]
        row["status_label"] = dict(choices)[row["status"]]
        row["assigned"] = row.pop("assigned_to__employee_id")
        if show_source:
            biometric = row.pop("biometric_request_id")
            support = row.pop("source_ticket_id")
            row["source_label"] = "Biometric deletion" if biometric else "Support intake" if support else "Unlinked intake"
        if "severity" in row:
            row["severity_label"] = dict(d.model.Severity.choices)[row["severity"]]
        row["overdue"] = bool(row.get("due_at") and row["status"] not in FINAL and row["due_at"] < timezone.now())
    intake = []
    if name == "security":
        for item in visible_observations(current).filter(incident__isnull=True).only("id", "kind", "minute")[:20]:
            intake.append({"label": item.get_kind_display(), "at": item.minute, "id": item.pk,
                           "version": _token(current, name, "promote", item.pk)})
    elif name == "safety":
        # Use the existing minimized selector; only pending referrals belong in intake.
        from .iw13_models import SafetyReferral
        pending = SafetyReferral.objects.filter(case__isnull=True, ticket__isnull=False).values("pk")
        for item in visible_referrals(current).filter(pk__in=pending)[:20]:
            intake.append({"label": dict(TrustSafetyCase.Kind.choices)[item["kind"]],
                           "at": item["created_at"], "id": item["id"],
                           "version": _token(current, name, "promote", item["id"])})
    return render(request, "internal_ops/iw13/register.html", {**_context(current, name), "heading": LABELS[name][0],
        "description": LABELS[name][2], "stats": stats, "rows": rows, "navigation": navigation,
        "status_choices": choices, "kind_choices": d.model.Kind.choices, "selected_status": status, "selected_kind": kind, "show_source": show_source, "selected_source": source_filter,
        "manage": manage, "can_create": manage and name != "privacy", "can_reconcile": manage and admin and name == "privacy",
        "create_version": _token(current, name, "create"), "reconcile_version": _token(current, name, "reconcile"),
        "intake": intake, "observations_enabled": settings.IW13_SECURITY_OBSERVATIONS_ENABLED, "error": error,
    }, status=400 if error else 200)


def _actions(current, name, row):
    d = DOMAINS[name]
    actions = []
    def add(key, label, fields=(), hint=""):
        actions.append({"key": key, "label": label, "fields": fields, "hint": hint,
                        "version": _token(current, name, key, row.pk, row.revision)})
    def choice(key, label, options):
        return {"name": key, "label": label, "choices": options}
    def number(key, label, maximum=None):
        return {"name": key, "label": label, "number": True, "maximum": maximum}
    manage = permits(current, d.manage)
    admin = permits(current, Capability.IW13_CASE_ASSIGN)
    open_state = row.status not in (*FINAL, "reviewed")
    if manage and name in ("security", "safety"):
        severity = d.model.Severity
        if row.status == "open":
            add("acknowledge", "Begin investigation", [choice("severity", "Severity", [(v,l) for v,l in severity.choices if v != "unassessed"])])
        if row.status == "investigating":
            add("escalate", "Escalate investigation", [choice("severity", "Severity", [(v,l) for v,l in severity.choices if v in ("high","critical")])])
        if row.status in ("investigating", "escalated"):
            add("record_review", "Record approved review", hint="Requires an independently approved, current proposal.")
        if row.status in ("investigating", "escalated", "reviewed"):
            allowed = [(v,l) for v,l in d.model.Disposition.choices if v != "referred" or row.status == "reviewed"]
            add("resolve", "Record disposition", [choice("disposition", "Disposition", allowed)], "A disposition does not execute enforcement.")
    if manage and name in ("privacy", "compliance"):
        if row.status == "open" and (name == "compliance" or row.identity_verified_at):
            fields = [number("deadline_days", "Review deadline (days)", 36500)]
            if name == "compliance" and row.kind == "retention":
                if not admin:
                    fields = []
                else:
                    fields += [choice("data_class", "Data class", row.DataClass.choices), number("retention_days", "Proposed retention (days)", 36500)]
            if fields:
                add("configure", "Configure review", fields, "Use the approved policy period; no legal deadline is assumed.")
        if row.status == "review":
            add("resolve_review", "Record reviewed disposition", hint="Requires independent approval and valid source evidence.")
        if name == "compliance" and row.kind == "retention" and admin and open_state:
            add("release_hold" if row.hold_active else "place_hold", "Release review hold" if row.hold_active else "Place review hold",
                hint="Applies to IW13 retention review only. Release requires an independent administrator.")
    if manage and row.status == "resolved" and admin and row.resolved_by_id and row.resolved_by_id != current.pk:
        add("close", "Close independently")
    if manage and open_state and permits(current, Capability.IW13_REMEDIATION_REQUEST):
        allowed_remedies = d.remedies
        if name == "security" and row.kind in ("account", "media"):
            allowed_remedies = (("account_review",) if row.kind == "account" else ("media_review",))
        choices = [(v,l) for v,l in RemediationAction.Kind.choices if v in allowed_remedies]
        if (name == "security" and row.status in ("investigating", "escalated")) or (
            name == "safety" and row.status in ("investigating","escalated")) or (
            name in ("privacy","compliance") and row.status == "review"):
            add("propose", "Request independent review", [choice("kind", "Review type", choices)], "Review only; does not authorize execution.")
    if manage and open_state and permits(current, Capability.IW13_EVIDENCE_LINK, Capability.IW13_EVIDENCE_READ):
        add("link_evidence", "Link audit evidence", [number("event_id", "Audit event ID")])
    if admin and manage and open_state:
        # Only administrators see eligible assignees; never expose employee data to another role.
        profiles = EmployeeProfile.objects.filter(status=EmployeeProfile.Status.ACTIVE, department__code="trust-safety",
            user__is_active=True, user__email_verified=True, user__required_password_reset=False).select_related(
            "user", "department", "role").order_by("employee_id")[:200]
        options = [("", "Unassigned")] + [(p.pk,p.employee_id) for p in profiles if eligible_employee(p) and p.user.can_login and p.user.account_status == p.user.AccountStatus.ACTIVE
            and has_capability(p.user,d.read,p) and has_capability(p.user,d.manage,p)]
        add("assign", "Change assignment", [choice("assignee", "Assigned employee", options)])
    return actions


def _dispatch(request, current, name, row, action):
    _validate(request, current, name, action, row.pk, row.revision)
    kwargs = {"expected_revision": row.revision}
    if action == "assign":
        value = request.POST.get("assignee", "")
        assign_case(current, name, row.pk, assignee_id=_positive(value) if value else None, **kwargs)
    elif action == "link_evidence":
        link_evidence(current, name, row.pk, event_id=_positive(request.POST.get("event_id")))
    elif action == "propose":
        request_remediation(current, name, row.pk, kind=request.POST.get("kind"), **kwargs)
    elif name in ("security", "safety") and action in ("acknowledge","escalate","record_review","resolve","close"):
        (advance_incident if name == "security" else advance_case)(current,row.pk,operation=action,
            severity=request.POST.get("severity"),disposition=request.POST.get("disposition"),**kwargs)
    elif name in ("privacy","compliance") and action == "configure":
        extra = {}
        if name == "compliance" and row.kind == "retention":
            extra = {"data_class": request.POST.get("data_class"), "retention_days": _positive(request.POST.get("retention_days"),36500)}
        configure_review(current,name,row.pk,deadline_days=_positive(request.POST.get("deadline_days"),36500),**extra,**kwargs)
    elif name in ("privacy","compliance") and action == "resolve_review":
        resolve_review(current,name,row.pk,**kwargs)
    elif name in ("privacy","compliance") and action == "close":
        close_review(current,name,row.pk,**kwargs)
    elif name == "compliance" and action in ("place_hold","release_hold"):
        set_retention_hold(current,row.pk,active=action == "place_hold",**kwargs)
    else:
        raise PermissionDenied("Workspace operation unavailable.")


@internal_employee_required
@require_http_methods(["GET","POST"])
def detail(request, name, case_id):
    d = domain_for(name)
    current = _current(request,name)
    row = get_object_or_404(scoped_records(current,d).select_related("assigned_to"), pk=case_id)
    actions = _actions(current,name,row)
    error = ""
    if request.method == "POST":
        action = request.POST.get("action")
        if action not in {a["key"] for a in actions}:
            raise PermissionDenied("Workspace operation unavailable.")
        try:
            _dispatch(request,current,name,row,action)
        except ValueError as exc:
            error = str(exc)
        except (PermissionDenied, PermissionError):
            # Only known scoped case; stale prerequisites and unavailable source evidence are not disclosed.
            error = "Action unavailable. Check review prerequisites and current permissions."
        else:
            messages.success(request,"Case updated.")
            return redirect("internal_ops:iw13_detail",name=name,case_id=case_id)
        # Reauthorize after a failed transaction; do not render a stale assignment.
        current = _current(request,name)
        row = get_object_or_404(scoped_records(current,d).select_related("assigned_to"),pk=case_id)
        actions = _actions(current,name,row)
    can_evidence = permits(current,Capability.IW13_EVIDENCE_READ)
    refs = list(EvidenceReference.objects.filter(**{d.field:row}).order_by("-created_at","-pk").values("pk","created_at")[:30]) if can_evidence else []
    proposals = _visible_remediation_approvals_for_current(current).filter(
        pk__in=RemediationAction.objects.filter(**{d.field:row}).values("approval_id")).order_by("-created_at","-pk")[:30]
    source = None
    source_available = False
    if name == "privacy" and can_evidence and row.biometric_request_id:
        source_available = True
        if request.GET.get("source") == "1":
            source = biometric_status(current,row.pk)
    if name == "safety" and can_evidence:
        from .iw13_models import SafetyReferral
        source_available = SafetyReferral.objects.filter(case=row).exists()
        if source_available and request.GET.get("source") == "1":
            source = read_referral(current,row.pk)
    plan = retention_review_plan(current,row.pk) if name == "compliance" and row.policy_version else None
    observations = list(incident_observations(current,row.pk).only("kind","minute")[:30]) if name == "security" else []
    return render(request,"internal_ops/iw13/detail.html",{**_context(current,name),"heading":LABELS[name][0],
        "case":row,"actions":actions,"error":error,"refs":refs,"can_evidence":can_evidence,
        "proposals":proposals,"source":source,"source_available":source_available,"plan":plan,
        "observations":observations,"has_account_provenance":name == "privacy" and bool(row.identity_verified_at)},
        status=400 if error else 200)


@internal_employee_required
@require_GET
def evidence(request,name,case_id,reference_id):
    current = _current(request,name)
    result = read_evidence(current,name,case_id,reference_id)
    return render(request,"internal_ops/iw13/evidence.html",{**_context(current,name),"evidence":result,"case_id":case_id})
