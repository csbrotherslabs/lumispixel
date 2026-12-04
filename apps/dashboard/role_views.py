from uuid import uuid4
from django.contrib import messages
from apps.dashboard.workspace_links import redirect
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_http_methods
from apps.dashboard.access import request_studio_access
from apps.dashboard.models import StudioRole, StudioRolePermission, StudioRoleEvent, StudioMembership, StudioMembershipEvent
from apps.dashboard.permission_catalog import ACTIONS, MODULES, PROTECTED, SCOPES, DELEGABLE_SCOPES
from apps.dashboard.role_services import ensure_default_roles


@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def roles(request):
    from apps.dashboard.views import _dashboard_context
    access = request_studio_access(request)
    if access.membership is not None:
        raise PermissionDenied
    studio = access.studio
    type(studio).objects.select_for_update().get(pk=studio.pk)
    request.studio, request.studio_access = studio, access
    ensure_default_roles(request.user, studio)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "assign":
            member = get_object_or_404(StudioMembership.objects.select_for_update(), studio=studio, pk=request.POST.get("member_id"))
            role = get_object_or_404(StudioRole, studio=studio, pk=request.POST.get("role_id"), archived=False, protected=False)
            if member.user_id == studio.user_id or member.role == "owner":
                raise PermissionDenied
            before = member.access_role_id
            member.access_role = role
            member.save(update_fields=["access_role", "updated_at"])
            StudioMembershipEvent.objects.create(membership=member, actor=request.user, action="assign_role", changes={"from": before, "to": role.pk})
        else:
            role = None
            if action in {"edit", "duplicate", "archive"}:
                role = get_object_or_404(StudioRole.objects.select_for_update(), studio=studio, pk=request.POST.get("role_id"), archived=False)
                if role.protected or role.code == "owner":
                    raise PermissionDenied
            if action == "archive":
                if role.memberships.exists():
                    messages.error(request, "Reassign all members before archiving this role.")
                    return redirect("photographer_workspace:team_roles")
                role.archived = True
                role.save(update_fields=["archived"])
                changes = {"archived": True}
            elif action in {"create", "edit", "duplicate"}:
                name = request.POST.get("name", "").strip()[:120]
                if not name:
                    messages.error(request, "Enter a role name.")
                    return redirect("photographer_workspace:team_roles")
                before = dict(role.grants.values_list("permission", "scope")) if role else {}
                if action == "duplicate":
                    grants = before.copy()
                else:
                    grants = {p: request.POST.get("grant_" + p, "none") for p in MODULES - PROTECTED}
                    if any(s not in SCOPES for s in grants.values()):
                        raise PermissionDenied
                    grants = {p: s for p, s in grants.items() if s != "none"}
                    for p in ACTIONS:
                        if "grant_" + p in request.POST:
                            scope = request.POST["grant_" + p]
                            if scope not in SCOPES:
                                raise PermissionDenied
                            grants[p] = scope
                        elif p in before:
                            grants[p] = before[p]
                if action != "duplicate" and any(scope == "own" for scope in grants.values()):
                    messages.error(request, "Own-record access is not supported in this release. Choose None, Assigned or All.")
                    return redirect("photographer_workspace:team_roles")
                # Explicit activation requires an owner save with a complete
                # action matrix. Existing roles and duplicates never silently expand.
                explicit = action != "duplicate" and request.POST.get("activate_explicit") == "yes"
                if explicit:
                    for permission, scope in grants.items():
                        module = permission.split(".", 1)[0]
                        if module in DELEGABLE_SCOPES and scope != "none" and scope not in DELEGABLE_SCOPES[module]:
                            messages.error(request, "Choose a supported scope for " + module + ".")
                            return redirect("photographer_workspace:team_roles")
                if action != "edit":
                    role = StudioRole.objects.create(studio=studio, code="custom-" + uuid4().hex,
                        name=name, explicit_authorization=explicit)
                else:
                    role.name = name
                    role.explicit_authorization = explicit
                    role.save(update_fields=["name", "explicit_authorization"])
                # Newly saved custom roles are explicitly action-scoped. Never
                # interpret an omitted action as a grant. Predefined legacy
                # templates retain their compatibility behavior until edited.
                for permission in ACTIONS:
                    module = permission.split(".", 1)[0]
                    if module in grants:
                        grants.setdefault(permission, "none")
                role.grants.all().delete()
                StudioRolePermission.objects.bulk_create([StudioRolePermission(role=role, permission=p, scope=s) for p,s in grants.items() if p in (MODULES | ACTIONS) - PROTECTED and s in SCOPES])
                changes = {"before": before, "after": grants, "name": name, "explicit_authorization": explicit}
            else:
                raise PermissionDenied
            StudioRoleEvent.objects.create(role=role, actor=request.user, action=action, changes=changes)
        messages.success(request, "Role configuration saved.")
        return redirect("photographer_workspace:team_roles")
    roles = list(StudioRole.objects.filter(studio=studio, archived=False).prefetch_related("grants").order_by("name"))
    selected = next((r for r in roles if str(r.pk) == request.GET.get("role")), None)
    grants = dict(selected.grants.values_list("permission", "scope")) if selected else {}
    group_specs = (
        ("Client & studio operations", "bi-briefcase", (("clients", "Clients"), ("bookings", "Bookings"), ("schedule", "Schedule"), ("assignments", "Assignments"))),
        ("Photography & delivery", "bi-camera", (("galleries", "Galleries"), ("ai", "Intelligent tools"), ("delivery", "Delivery"))),
        ("Finance & business", "bi-bar-chart", (("financials", "Financials"), ("billing", "Billing"), ("analytics", "Analytics"), ("growth", "Growth"))),
        ("Team & administration", "bi-people", (("team", "Team"), ("manage_members", "Manage members"), ("personal_performance", "Personal performance"), ("settings", "Settings"))),
    )
    editable = (MODULES | ACTIONS) - PROTECTED
    permission_groups = [
        {"name": title, "icon": icon, "rows": [
            (key, label, grants.get(key, "none")) for key, label in items if key in editable
        ]} for title, icon, items in group_specs
    ]
    covered = {key for group in permission_groups for key, _, _ in group["rows"]}
    if editable - covered:
        permission_groups.append({"name": "Other permissions", "icon": "bi-shield-lock", "rows": [
            (key, key.replace("_", " ").replace(".", " · ").capitalize(), grants.get(key, "none")) for key in sorted(editable - covered)
        ]})
    return render(request, "photographer_workspace/team/roles.html", _dashboard_context(request, "team_members", "Roles & Permissions") | {
        "roles": roles, "selected_role": selected, "permission_rows": [(p, grants.get(p, "none")) for p in sorted(editable)],
        "permission_groups": permission_groups, "permission_total": len(editable),
        "permission_enabled": sum(grants.get(key, "none") != "none" for key in editable),
        "scopes": tuple(scope for scope in SCOPES if scope != "own"), "assignable_roles": [r for r in roles if not r.protected and r.code != "owner"],
        "members": StudioMembership.objects.filter(studio=studio).exclude(role="owner").exclude(user_id=studio.user_id).select_related("access_role", "user"),
    })
