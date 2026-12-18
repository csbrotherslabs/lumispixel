from django.urls import path

from . import views, iw13_workspace, iw14_workspace
from .automation_workspace import finding_action
from .automation_exception_views import exception_directory, exception_action
from .automation_intelligence_views import automation_history, email_history
from .automation_views import automation_center, automation_retry, email_exceptions, email_resolve, email_operations, email_intent_cancel, email_delivery_detail, email_reconcile_provider, support_notification_retry
from .customer_views import customer_detail, customer_list, photographer_list, photographer_detail
from .customer_lifecycle_views import lifecycle_request_view, lifecycle_execute_view
from .customer_segment_views import customer_segments, customer_segment_detail
from .customer_note_views import customer_notes, customer_note_create
from .customer_command_views import customer_command_center, customer_cohort
from .employee_views import employee_command, employee_create, employee_detail, employee_edit, employee_list, employee_resend_invitation
from .employee_lifecycle_views import (employee_onboarding, employee_acknowledge, employee_activity,
    employee_access_request, employee_access_execute, employee_access_withdraw)
from .organization_views import (department_list, department_detail, department_edit, role_list, role_detail,
                                 role_edit, organization_chart, employee_manager_edit)
from .governance_views import approval_create, approval_detail, approval_list, audit_event_detail, audit_export_csv, audit_trail
from .financial_views import photographer_financial_operations, subscription_intelligence_view, photographer_intelligence_view
from .resource_views import infrastructure_economics, ai_operations, approved_operation, billing_operations, request_ai_credit_grant, request_plan_override, storage_operations, subscription_detail
from .system_views import system_alert_action, system_monitor
from .incident_views import incidents, incident_detail, maintenance
from .reliability_views import reliability
from .ticket_views import ticket_detail, ticket_list, support_command, bulk_assign, assignee_options
from .support_productivity import reply_library
from .support_intelligence import support_intelligence
from .support_queue_views import queues, sla_policies
from .workspace_navigation import workspace_options
from .reporting.views import report_download
from .reporting.workspace import workspace as reporting_workspace, action as reporting_action

app_name = "internal_ops"

urlpatterns = [
    path("reports/", reporting_workspace, name="reporting"),
    path("reports/actions/", reporting_action, name="reporting_action"),
    path("reports/<uuid:request_id>/download/", report_download, name="report_download"),
    path("growth/", iw14_workspace.workspace, name="growth"),
    path("growth/strategy/<uuid:plan_id>/", iw14_workspace.strategy_detail, name="growth_strategy_detail"),
    path("trust-safety/", iw13_workspace.overview, name="iw13_overview"),
    path("trust-safety/<slug:name>/", iw13_workspace.register, name="iw13_register"),
    path("trust-safety/<slug:name>/<uuid:case_id>/", iw13_workspace.detail, name="iw13_detail"),
    path("trust-safety/<slug:name>/<uuid:case_id>/evidence/<uuid:reference_id>/", iw13_workspace.evidence, name="iw13_evidence"),
    path("automation/findings/<int:exception_id>/", finding_action, name="automation_finding_action"),
    path('automation/intelligence/', automation_history, name='automation_history'),
    path('automation/email/intelligence/', email_history, name='email_history'),
    path('automation/email/<int:delivery_id>/detail/', email_delivery_detail, name='email_delivery_detail'),
    path('automation/email/<int:delivery_id>/reconcile/', email_reconcile_provider, name='email_reconcile_provider'),
    path('automation/email/intents/<int:intent_id>/cancel/', email_intent_cancel, name='email_intent_cancel'),
    path('automation/email/operations/', email_operations, name='email_operations'),
    path('automation/email/', email_exceptions, name='email_exceptions'),
    path('automation/email/<int:delivery_id>/resolve/', email_resolve, name='email_resolve'),
    path("automation/support/<int:event_id>/retry/", support_notification_retry, name="support_notification_retry"),
    path("automation/exceptions/", exception_directory, name="automation_exception_directory"),
    path("automation/exceptions/<int:exception_id>/action/", exception_action, name="automation_exception_action"),
    path("automation/", automation_center, name="automation_center"),
    path("automation/<int:job_id>/retry/", automation_retry, name="automation_retry"),
    path("", views.dashboard, name="dashboard"),
    path("workspace-options/", workspace_options, name="workspace_options"),
    path("customers/segments/", customer_segments, name="customer_segments"),
    path("customers/segments/<slug:key>/", customer_segment_detail, name="customer_segment_detail"),
    path("customers/<uuid:user_id>/notes/", customer_notes, name="customer_notes"),
    path("customers/<uuid:user_id>/notes/create/", customer_note_create, name="customer_note_create"),
    path("customers/overview/", customer_command_center, name="customer_command"),
    path("customers/cohort/", customer_cohort, name="customer_cohort"),
    path("customers/", customer_list, name="customers"),
    path("customers/<uuid:user_id>/", customer_detail, name="customer_detail"),
    path("customers/<uuid:user_id>/lifecycle/request/", lifecycle_request_view, name="customer_lifecycle_request"),
    path("approvals/<str:reference>/customer-lifecycle/execute/", lifecycle_execute_view, name="customer_lifecycle_execute"),
    path("customers/photographers/", photographer_list, name="photographer_list"),
    path("customers/photographers/<int:workspace_id>/", photographer_detail, name="photographer_detail"),
    path("tickets/", ticket_list, name="tickets"),
    path("tickets/overview/", support_command, name="support_command"),
    path("tickets/queues/", queues, name="support_queues"),
    path("tickets/sla-policies/", sla_policies, name="support_sla_policies"),
    path("tickets/bulk-assign/", bulk_assign, name="support_bulk_assign"),
    path("tickets/intelligence/", support_intelligence, name="support_intelligence"),
    path("tickets/reply-library/", reply_library, name="support_reply_library"),
    path("tickets/<str:reference>/assignees/", assignee_options, name="support_assignee_options"),
    path("tickets/<str:reference>/", ticket_detail, name="ticket_detail"),
    path("people/overview/", employee_command, name="employee_command"),
    path("people/onboarding/", employee_onboarding, name="employee_onboarding"),
    path("people/onboarding/acknowledge/", employee_acknowledge, name="employee_acknowledge"),
    path("people/activity/<str:employee_id>/", employee_activity, name="employee_activity"),
    path("people/access/<str:employee_id>/request/", employee_access_request, name="employee_access_request"),
    path("approvals/<str:reference>/employee-access/execute/", employee_access_execute, name="employee_access_execute"),
    path("approvals/<str:reference>/employee-access/withdraw/", employee_access_withdraw, name="employee_access_withdraw"),
    path("people/departments/", department_list, name="department_list"),
    path("people/departments/add/", department_edit, name="department_create"),
    path("people/departments/<int:pk>/", department_detail, name="department_detail"),
    path("people/departments/<int:pk>/edit/", department_edit, name="department_edit"),
    path("people/roles/", role_list, name="role_list"),
    path("people/roles/add/", role_edit, name="role_create"),
    path("people/roles/<int:pk>/", role_detail, name="role_detail"),
    path("people/roles/<int:pk>/edit/", role_edit, name="role_edit"),
    path("people/organization/", organization_chart, name="organization_chart"),
    path("people/reporting/<str:employee_id>/edit/", employee_manager_edit, name="employee_manager_edit"),
    path("employees/", employee_list, name="employees"),
    path("employees/add/", employee_create, name="employee_create"),
    path("employees/<str:employee_id>/", employee_detail, name="employee_detail"),
    path("employees/<str:employee_id>/edit/", employee_edit, name="employee_edit"),
    path("employees/<str:employee_id>/resend-invitation/", employee_resend_invitation, name="employee_resend_invitation"),
    path("ai-operations/", ai_operations, name="ai_operations"),
    path("ai-operations/request-credit-grant/", request_ai_credit_grant, name="request_ai_credit_grant"),
    path("storage-operations/", storage_operations, name="storage_operations"),
    path("infrastructure-economics/", infrastructure_economics, name="infrastructure_economics"),
    path("billing-operations/", billing_operations, name="billing_operations"),
    path("billing-operations/photographer-finances/", photographer_financial_operations, name="photographer_financial_operations"),
    path("billing-operations/photographer-intelligence/", photographer_intelligence_view, name="photographer_intelligence"),
    path("billing-operations/subscription-intelligence/", subscription_intelligence_view, name="subscription_intelligence"),
    path("billing-operations/subscriptions/<int:subscription_id>/", subscription_detail, name="subscription_detail"),
    path("billing-operations/request-plan-override/", request_plan_override, name="request_plan_override"),
    path("operations/approvals/<str:reference>/execute/", approved_operation, name="approved_operation"),
    path("approvals/", approval_list, name="approvals"),
    path("approvals/new/", approval_create, name="approval_create"),
    path("approvals/<str:reference>/", approval_detail, name="approval_detail"),
    path("audit/", audit_trail, name="audit"),
    path("audit/export/", audit_export_csv, name="audit_export"),
    path("audit/<int:event_id>/", audit_event_detail, name="audit_detail"),
    path("system/", system_monitor, name="system"),
    path("system/incidents/", incidents, name="system_incidents"),
    path("system/incidents/<int:pk>/", incident_detail, name="system_incident_detail"),
    path("system/maintenance/", maintenance, name="system_maintenance"),
    path("system/reliability/", reliability, name="system_reliability"),
    path("system/alerts/<int:alert_id>/action/", system_alert_action, name="system_alert_action"),
]

