"""Workspace route classification; unclassified routes are owner-only."""
GROUPS = {
    "workspace": "dashboard help notifications",
    "clients": "clients client_detail edit_client client_archive_restore add_client_note add_client_task crm add_lead add_client create_task complete_task update_lead_status convert_lead leads bulk_update_leads edit_lead archive_lead create_lead_follow_up mark_lead_booked mark_lead_lost add_lead_note",
    "galleries": "galleries all_galleries gallery_archive gallery_archive_actions create_gallery standard_filterable_design_preview story_design_preview masonry_design_preview cinematic_design_preview gallery_actions gallery_upload_queue gallery_upload_queue_clear_completed gallery_multipart_initiate gallery_multipart_resume gallery_multipart_sign_part gallery_multipart_complete gallery_multipart_abort gallery_photo_comment_create gallery_photo_comments gallery_photo_comment_action gallery_photo_media gallery_photo_action gallery_thumbnail_refresh gallery_photo_bulk_action gallery_photo_bulk_download edit_gallery gallery_preview create_album album_workspace edit_album album_action album_photo_action gallery_workspace gallery_analytics store_product_add store_product_edit store_product_action gallery_order_detail albums orders",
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

def route_permission(name):
    return ROUTES.get(name)
