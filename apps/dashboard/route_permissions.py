"""Workspace route classification; unclassified routes are owner-only."""
GROUPS = {
    "workspace": "dashboard help notifications",
    "clients": "clients client_contracts client_detail edit_client client_archive_restore add_client_note add_client_task crm add_lead add_client create_task complete_task update_lead_status convert_lead leads bulk_update_leads edit_lead archive_lead create_lead_follow_up mark_lead_booked mark_lead_lost add_lead_note",
    "galleries": "galleries all_galleries gallery_archive gallery_archive_actions create_gallery standard_filterable_design_preview story_design_preview masonry_design_preview cinematic_design_preview gallery_actions gallery_upload_queue gallery_upload_queue_clear_completed gallery_multipart_initiate gallery_multipart_resume gallery_multipart_sign_part gallery_multipart_complete gallery_multipart_abort gallery_photo_comment_create gallery_photo_comments gallery_photo_comment_action gallery_card_thumbnail gallery_photo_media gallery_photo_action gallery_thumbnail_refresh gallery_photo_bulk_action gallery_photo_bulk_download edit_gallery gallery_preview create_album album_workspace edit_album album_action album_photo_action gallery_workspace gallery_analytics store_product_add store_product_edit store_product_action gallery_order_detail albums orders",
    "ai": "ai ai_processing ai_job_action ai_search ai_assistant",
    "bookings": "bookings booking_detail contract_create contract_detail contract_customize contract_preview contract_discard contract_send signed_contract_pdf signed_contract_pdf_download signed_contract_pdf_retry contracts",
    "schedule": "calendar schedule reschedule_session booking_action mini_session_action mini_slot_book constraint_action",
    "financials": "financial_overview transactions financial_record_detail financial_action financial_transaction_export financial_transaction_bulk invoices invoice_create invoice_view invoice_edit invoice_download invoice_action payments revenue",
    "growth": "growth growth_action growth_export marketing reviews referrals",
    "analytics": "analytics",
    "team": "team_overview team_performance team_performance_member",
    "manage_members": "team_members team_member_detail team_member_manage invite_member invitation_action",
    "settings": "settings contract_templates contract_template_create contract_template_edit contract_template_action",
    "billing": "billing",
}
ROUTES = {name: permission for permission, names in GROUPS.items() for name in names.split()}

# Full agreements contain confidential financial terms and legally binding
# signatures. Until dedicated delegation is audited, these are owner-only.
CONTRACT_OWNER_ROUTES = frozenset("client_contracts contracts contract_create contract_detail contract_customize contract_preview contract_discard contract_send signed_contract_pdf signed_contract_pdf_download signed_contract_pdf_retry contract_templates contract_template_create contract_template_edit contract_template_action".split())


def require_route(access, name, method):
    from django.core.exceptions import PermissionDenied
    if access.membership is None:
        return
    if name in CONTRACT_OWNER_ROUTES:
        raise PermissionDenied
    permission = route_permission(name)
    if permission is None or (permission != "workspace" and not access.allows_view(permission)):
        raise PermissionDenied
    if name in {"store_product_add", "store_product_edit", "store_product_action", "gallery_order_detail"}:
        if not access.allows_view("financials") or access.scope("financials") != "all":
            raise PermissionDenied
        operation = {"store_product_add": "create", "store_product_edit": "update"}.get(name)
        if operation and method not in ("GET", "HEAD", "OPTIONS") and not access.allows_action("financials." + operation):
            raise PermissionDenied
    if permission == "financials" and access.scope("financials") != "all":
        raise PermissionDenied
    if permission == "manage_members":
        if not access.allows_view("team"):
            raise PermissionDenied
        if method not in ("GET", "HEAD", "OPTIONS"):
            operation = "create" if name == "invite_member" else "update"
            if not access.allows_action("team." + operation):
                raise PermissionDenied
    if not all(access.allows_action(action) for action in route_actions(name, method)):
        raise PermissionDenied


def route_permission(name):
    return ROUTES.get(name)


# Mixed-action handlers are deliberately conservative until their individual
# dispatch branches have been audited. Never infer a grant from POST alone.
CREATE_ROUTES = frozenset("create_gallery create_album add_lead add_client create_task add_client_note add_client_task create_lead_follow_up add_lead_note gallery_photo_comment_create gallery_multipart_initiate store_product_add contract_create invoice_create mini_slot_book".split())
DELETE_ROUTES = frozenset("contract_discard archive_lead".split())
UPDATE_ROUTES = frozenset("edit_client edit_lead edit_gallery edit_album store_product_edit reschedule_session complete_task update_lead_status mark_lead_booked mark_lead_lost contract_send signed_contract_pdf_retry invoice_edit gallery_multipart_resume gallery_multipart_sign_part gallery_multipart_complete gallery_multipart_abort gallery_thumbnail_refresh ai_job_action".split())
READ_POST_ROUTES = frozenset("gallery_photo_bulk_download".split())

def route_actions(name, method):
    from .permission_catalog import ACTIONS
    module = route_permission(name)
    if f"{module}.view" not in ACTIONS:
        return ()
    if name in CREATE_ROUTES:
        actions = ("create",)
    elif name in DELETE_ROUTES:
        actions = ("delete",)
    elif name in UPDATE_ROUTES:
        actions = ("update",)
    elif name in DISPATCH_ROUTES:
        actions = ("view",)
    elif method in ("GET", "HEAD", "OPTIONS") or name in READ_POST_ROUTES:
        actions = ("view",)
    else:
        actions = ("create", "update", "delete")
    return tuple(f"{module}.{action}" for action in actions)


# These handlers dispatch on a validated action within the view.
DISPATCH_ROUTES = frozenset({"gallery_actions", "gallery_photo_action",
    "gallery_photo_bulk_action", "album_action", "album_photo_action", "booking_action",
    "invoice_action", "financial_action", "gallery_archive_actions", "store_product_action",
    "gallery_photo_comment_action", "mini_session_action", "constraint_action", "financial_transaction_bulk", "bookings", "gallery_workspace"})

def require_dispatch_action(access, module, action, mapping):
    from django.core.exceptions import PermissionDenied
    required = mapping.get(action)
    if required is None:
        # Unknown operations must never reach a mutation branch.
        raise PermissionDenied
    if not access.allows_action(f"{module}.{required}"):
        raise PermissionDenied
