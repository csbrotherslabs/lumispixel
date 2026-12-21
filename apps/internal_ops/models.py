import os
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from .support_storage import SupportAttachmentStorage


def support_ticket_reference():
    return f"LP-{uuid.uuid4().hex[:8].upper()}"


def approval_reference():
    return f"APR-{uuid.uuid4().hex[:8].upper()}"


def support_attachment_upload_to(instance, filename):
    extension = os.path.splitext(filename)[1].lower()
    return f"support-attachments/{instance.ticket.reference}/{uuid.uuid4().hex}{extension}"


class Department(models.Model):
    name = models.CharField(max_length=120, unique=True)
    code = models.SlugField(max_length=60, unique=True)
    description = models.TextField(blank=True)
    leader = models.ForeignKey("EmployeeProfile", on_delete=models.SET_NULL, related_name="led_departments", null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class InternalRole(models.Model):
    name = models.CharField(max_length=120)
    code = models.SlugField(max_length=80, unique=True)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="roles", null=True, blank=True, help_text="Leave blank for company-wide roles such as Executive or Administrator.")
    description = models.TextField(blank=True)
    is_executive = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("department__name", "name")

    def __str__(self):
        return self.name


class EmployeeProfile(models.Model):
    class Status(models.TextChoices):
        INVITED = "invited", "Invited"
        ACTIVE = "active", "Active"
        LEAVE = "leave", "On leave"
        SUSPENDED = "suspended", "Suspended"
        TERMINATED = "terminated", "Terminated"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="employee_profile")
    employee_id = models.CharField(max_length=32, unique=True)
    title = models.CharField(max_length=120, blank=True)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="employees", null=True, blank=True)
    role = models.ForeignKey(InternalRole, on_delete=models.PROTECT, related_name="employees", null=True, blank=True)
    manager = models.ForeignKey("self", on_delete=models.SET_NULL, related_name="direct_reports", null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.INVITED)
    hire_date = models.DateField(null=True, blank=True)
    last_internal_access_at = models.DateTimeField(null=True, blank=True)
    onboarding_acknowledged_at = models.DateTimeField(null=True, blank=True)
    password_setup_completed_at = models.DateTimeField(null=True, blank=True)
    access_revision = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("user__last_name", "user__first_name", "user__email")

    def __str__(self):
        return f"{self.user.display_name} ({self.employee_id})"

    @property
    def can_access_internal(self):
        return self.status == self.Status.ACTIVE and self.user.can_login

    def record_access(self):
        self.last_internal_access_at = timezone.now()
        self.save(update_fields=["last_internal_access_at", "updated_at"])


class InternalAuditEvent(models.Model):
    class Category(models.TextChoices):
        ACCESS = "access", "Access"
        EMPLOYEE = "employee", "Employee"
        CUSTOMER = "customer", "Customer"
        BILLING = "billing", "Billing"
        AI = "ai", "AI"
        SUPPORT = "support", "Support"
        SECURITY = "security", "Security"
        SYSTEM = "system", "System"

    actor = models.ForeignKey(EmployeeProfile, on_delete=models.SET_NULL, related_name="audit_events", null=True, blank=True)
    category = models.CharField(max_length=20, choices=Category.choices)
    action = models.CharField(max_length=120)
    target_type = models.CharField(max_length=80, blank=True)
    target_id = models.CharField(max_length=100, blank=True)
    summary = models.CharField(max_length=255)
    reason = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["target_id","-created_at","-id"], name="iw3_audit_target_idx"), models.Index(fields=["-created_at","-id"], name="iw3_audit_recent_idx"), models.Index(fields=("category", "created_at"), name="internal_audit_cat_idx"), models.Index(fields=("actor", "created_at"), name="internal_audit_actor_idx"),
            models.Index(fields=["target_id", "-created_at", "-id"], name="iw64_customer_view_idx",
                condition=models.Q(category="customer", action="internal.customer.view", target_type="accounts.User"))]

    def __str__(self):
        return f"{self.get_category_display()}: {self.summary}"


class ApprovalRequest(models.Model):
    class Kind(models.TextChoices):
        AI_CREDITS = "ai_credits", "AI credit adjustment"
        PLAN_OVERRIDE = "plan_override", "Plan or entitlement override"
        ACCOUNT_RESTRICTION = "account_restriction", "Account restriction"
        EMPLOYEE_ACCESS = "employee_access", "Employee access change"
        DATA_EXPORT = "data_export", "Sensitive data export"
        IW13_REMEDIATION = "iw13_remediation", "Trust & Safety remediation review"
        OTHER = "other", "Other sensitive action"

    class Risk(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        CRITICAL = "critical", "Critical"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"
        EXECUTED = "executed", "Executed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference = models.CharField(max_length=16, unique=True, default=approval_reference, editable=False)
    kind = models.CharField(max_length=32, choices=Kind.choices)
    risk_level = models.CharField(max_length=16, choices=Risk.choices, default=Risk.MEDIUM)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    title = models.CharField(max_length=180)
    reason = models.TextField()
    target_type = models.CharField(max_length=80, blank=True)
    target_id = models.CharField(max_length=100, blank=True)
    proposed_changes = models.JSONField(default=dict, blank=True)
    requester = models.ForeignKey(EmployeeProfile, on_delete=models.SET_NULL, related_name="approval_requests", null=True, blank=True)
    requester_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, related_name="internal_approval_requests", null=True, blank=True)
    approver_department = models.ForeignKey(Department, on_delete=models.SET_NULL, related_name="approval_requests", null=True, blank=True)
    reviewed_by = models.ForeignKey(EmployeeProfile, on_delete=models.SET_NULL, related_name="approval_reviews", null=True, blank=True)
    reviewed_by_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, related_name="internal_approval_reviews", null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)
    executed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["-created_at","-id"], name="iw3_approval_recent_idx"), 
            models.Index(fields=("status", "risk_level", "created_at"), name="approval_state_risk_idx"),
            models.Index(fields=("approver_department", "status"), name="approval_dept_state_idx"),
            models.Index(fields=("target_type", "target_id"), name="approval_target_idx"),
        ]

    def __str__(self):
        return f"{self.reference} — {self.title}"


class SupportTicket(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_PROGRESS = "in_progress", "In progress"
        WAITING_CUSTOMER = "waiting_customer", "Waiting on customer"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    class Category(models.TextChoices):
        ACCOUNT = "account", "Account & access"
        BILLING = "billing", "Billing & plan"
        GALLERIES = "galleries", "Galleries & delivery"
        AI = "ai", "AI tools"
        EDITING = "editing", "Editing & culling"
        WEBSITE = "website", "Photographer website"
        BOOKING = "booking", "Bookings & calendar"
        CLIENT_ACCESS = "client_access", "Client access"
        TECHNICAL = "technical", "Technical issue"
        SAFETY = "safety", "Trust & safety concern"
        OTHER = "other", "Other"

    reference = models.CharField(max_length=16, unique=True, default=support_ticket_reference, editable=False)
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="support_tickets")
    requester_type = models.CharField(max_length=24, blank=True)
    category = models.CharField(max_length=32, choices=Category.choices)
    subject = models.CharField(max_length=180)
    description = models.TextField()
    related_url = models.URLField(blank=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.OPEN)
    priority = models.CharField(max_length=16, choices=Priority.choices, default=Priority.NORMAL)
    queue = models.ForeignKey(Department, on_delete=models.SET_NULL, related_name="support_tickets", null=True, blank=True)
    assignee = models.ForeignKey(EmployeeProfile, on_delete=models.SET_NULL, related_name="assigned_tickets", null=True, blank=True)
    due_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_reason = models.CharField(max_length=500, blank=True)
    duplicate_of = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="duplicate_requests")
    escalated_at = models.DateTimeField(null=True, blank=True)
    customer_last_read_at = models.DateTimeField(null=True, blank=True)
    customer_last_read_comment_id = models.PositiveBigIntegerField(null=True, blank=True, editable=False)
    submission_nonce = models.CharField(max_length=32, null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("status", "priority", "created_at"), name="support_ticket_queue_idx"),
            models.Index(fields=("assignee", "status"), name="support_ticket_owner_idx"),
            models.Index(fields=("requester", "created_at"), name="support_ticket_req_idx"),
            models.Index(fields=("requester", "-updated_at", "-id"), name="support_ticket_activity_idx"),
            models.Index(fields=("-updated_at", "-id"), name="support_ticket_recent_idx"),
            models.Index(fields=["-created_at","-id"], name="support_created_keyset_idx"),
            models.Index(fields=["assignee","queue","-updated_at","-id"], name="support_owner_recent_idx"),
            models.Index(fields=["resolved_at","id"], name="support_final_resolved_idx", condition=models.Q(status__in=("resolved","closed"),resolved_at__isnull=False)),
            models.Index(fields=["due_at","id"], name="support_active_due_idx", condition=~models.Q(status__in=("resolved","closed")) & models.Q(due_at__isnull=False)),
        ]
        constraints = [models.UniqueConstraint(fields=("requester", "submission_nonce"), name="support_intake_nonce_unique")]

    def __str__(self):
        return f"{self.reference} — {self.subject}"


class SupportReplyTemplate(models.Model):
    """Shared plain-text drafts, never automatically sent."""
    class Kind(models.TextChoices):
        PUBLIC = "public", "Public reply"
        INTERNAL = "internal", "Internal note"

    title = models.CharField(max_length=100)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    body = models.TextField(max_length=4000)
    is_active = models.BooleanField(default=True)
    revision = models.PositiveIntegerField(default=1)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("title", "pk")
        indexes = [models.Index(fields=("kind", "is_active", "title"), name="support_reply_library_idx")]


class SupportSLAPolicy(models.Model):
    """Append-only policy versions, selected prospectively at intake."""
    priority = models.CharField(max_length=16, choices=SupportTicket.Priority.choices)
    version = models.PositiveIntegerField()
    response_minutes = models.PositiveIntegerField()
    resolution_minutes = models.PositiveIntegerField()
    warning_minutes = models.PositiveIntegerField()
    restart_on_reopen = models.BooleanField()
    is_active = models.BooleanField(default=False)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    approval_reason = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("priority", "version"), name="support_sla_policy_version"),
            models.UniqueConstraint(fields=("priority",), condition=models.Q(is_active=True), name="support_sla_policy_active"),
            models.CheckConstraint(condition=models.Q(response_minutes__gt=0, resolution_minutes__gte=models.F("response_minutes"),
                warning_minutes__gt=0, warning_minutes__lt=models.F("response_minutes")), name="support_sla_policy_targets"),
        ]


class SupportSLAClock(models.Model):
    """A frozen deadline per ticket, metric and lifecycle cycle."""
    class Kind(models.TextChoices):
        RESPONSE = "response", "First response"
        RESOLUTION = "resolution", "Resolution"

    ticket = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name="sla_clocks")
    policy = models.ForeignKey(SupportSLAPolicy, on_delete=models.PROTECT)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    cycle = models.PositiveIntegerField(default=1)
    started_at = models.DateTimeField()
    deadline = models.DateTimeField()
    warning_at = models.DateTimeField()
    next_check_at = models.DateTimeField(null=True, blank=True)
    warned_at = models.DateTimeField(null=True, blank=True)
    breached_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("ticket", "kind", "cycle"), name="support_sla_clock_cycle"),
            models.CheckConstraint(condition=models.Q(deadline__gt=models.F("started_at"), warning_at__lt=models.F("deadline")), name="support_sla_clock_dates"),
            models.CheckConstraint(condition=models.Q(completed_at__isnull=True) | models.Q(cancelled_at__isnull=True), name="support_sla_clock_terminal"),
        ]
        indexes = [models.Index(fields=("next_check_at", "id"), name="support_sla_next_idx"), models.Index(fields=["completed_at","kind"], name="support_sla_complete_idx", condition=models.Q(completed_at__isnull=False))]


class SupportTicketComment(models.Model):
    ticket = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name="comments")
    author_employee = models.ForeignKey(EmployeeProfile, on_delete=models.SET_NULL, related_name="ticket_comments", null=True, blank=True)
    author_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, related_name="support_ticket_comments", null=True, blank=True)
    body = models.TextField()
    submission_nonce = models.CharField(max_length=32, null=True, blank=True, editable=False)
    is_internal = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at",)
        indexes = [models.Index(fields=("ticket", "is_internal", "-created_at", "-id"), name="support_comment_page_idx")]
        constraints = [models.UniqueConstraint(fields=("ticket", "submission_nonce"), name="support_reply_nonce_unique")]

    def __str__(self):
        return f"Comment on {self.ticket.reference}"


class SupportNotificationEvent(models.Model):
    """Durable platform-level support notification obligation."""
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RETRY = "retry", "Retry"
        QUEUED = "queued", "Queued"
        FAILED = "failed", "Failed"
        SUPERSEDED = "superseded", "Superseded"

    ticket = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name="notification_events")
    kind = models.CharField(max_length=24)
    comment = models.ForeignKey(SupportTicketComment, on_delete=models.CASCADE, null=True, blank=True)
    context = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveIntegerField(default=0)
    max_attempts = models.PositiveIntegerField(default=5)
    available_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    error_code = models.CharField(max_length=100, blank=True)

    class Meta:
        indexes = [models.Index(fields=("status", "available_at"), name="support_notify_due_idx"), models.Index(fields=["available_at","id"], name="support_event_due_order_idx", condition=models.Q(status__in=("pending","retry"))),
            models.Index(fields=["finished_at"], name="iw12_support_event_end_idx")]


class SupportTicketAttachment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name="attachments")
    comment = models.ForeignKey(SupportTicketComment, on_delete=models.CASCADE, related_name="attachments", null=True, blank=True)
    file = models.FileField(upload_to=support_attachment_upload_to, storage=SupportAttachmentStorage())
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=120, blank=True)
    size_bytes = models.PositiveBigIntegerField(default=0)
    uploaded_by_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, related_name="support_ticket_attachments", null=True, blank=True)
    uploaded_by_employee = models.ForeignKey(EmployeeProfile, on_delete=models.SET_NULL, related_name="support_ticket_attachments", null=True, blank=True)
    is_internal = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at",)
        indexes = [models.Index(fields=("ticket", "created_at"), name="support_attach_ticket_idx")]

    def __str__(self):
        return f"Attachment {self.original_name} on {self.ticket.reference}"


class SystemAlert(models.Model):
    class Severity(models.TextChoices):
        INFO = "info", "Info"
        WARNING = "warning", "Warning"
        CRITICAL = "critical", "Critical"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"
        RESOLVED = "resolved", "Resolved"

    key = models.CharField(max_length=120, unique=True)
    component = models.CharField(max_length=80)
    severity = models.CharField(max_length=16, choices=Severity.choices, default=Severity.WARNING)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    title = models.CharField(max_length=180)
    message = models.TextField(max_length=1200)
    metadata = models.JSONField(default=dict, blank=True)
    first_seen_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(auto_now=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    acknowledged_by = models.ForeignKey(EmployeeProfile, on_delete=models.SET_NULL, related_name="acknowledged_system_alerts", null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(EmployeeProfile, on_delete=models.SET_NULL, related_name="resolved_system_alerts", null=True, blank=True)

    class Meta:
        ordering = ("-last_seen_at",)
        indexes = [models.Index(fields=["-last_seen_at","-id"], condition=~models.Q(status="resolved"), name="iw11_active_alert_recent"),
                   models.Index(fields=["-last_seen_at","-id"], name="iw3_alert_recent_idx"), 
            models.Index(fields=("status", "severity", "last_seen_at"), name="system_alert_state_idx"),
            models.Index(fields=("component", "last_seen_at"), name="system_alert_comp_idx"),
        ]

    def __str__(self):
        return f"{self.get_severity_display()} — {self.title}"

 
# IW5 intelligence persistence. No customer identifiers or raw payloads.
class MetricDefinition(models.Model):
    key = models.CharField(max_length=100)
    version = models.PositiveIntegerField(default=1)
    label = models.CharField(max_length=160)
    unit = models.CharField(max_length=24)
    kind = models.CharField(max_length=16)
    capability = models.CharField(max_length=64)
    source = models.CharField(max_length=200)
    description = models.TextField()
    freshness_seconds = models.PositiveIntegerField(default=3600)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["key", "version"], name="iw5_metric_version_unique"),
            models.CheckConstraint(condition=models.Q(version__gt=0, freshness_seconds__gt=0), name="iw5_definition_positive"),
        ]


class MetricAggregationRun(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        PARTIAL = "partial", "Partial"
        FAILED = "failed", "Failed"

    requested_start = models.DateTimeField()
    requested_end = models.DateTimeField()
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.RUNNING)
    unavailable_count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(requested_end__gt=models.F("requested_start")), name="iw5_run_period_order")]


class MetricSnapshot(models.Model):
    class Status(models.TextChoices):
        MEASURED = "measured", "Measured"
        UNAVAILABLE = "unavailable", "Unavailable"

    definition = models.ForeignKey(MetricDefinition, on_delete=models.PROTECT)
    run = models.ForeignKey(MetricAggregationRun, on_delete=models.PROTECT)
    # Only globally authorized aggregate populations in IW5.3.
    dimension = models.CharField(max_length=100, blank=True, default="")
    period_start = models.DateTimeField()
    period_end = models.DateTimeField()
    calculated_at = models.DateTimeField()
    refresh_failed_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices)
    value = models.DecimalField(max_digits=30, decimal_places=6, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["definition", "dimension", "period_start", "period_end"], name="iw5_snapshot_grain_unique"),
            models.CheckConstraint(condition=models.Q(period_end__gt=models.F("period_start")), name="iw5_snapshot_period_order"),
            models.CheckConstraint(condition=models.Q(status="measured", value__isnull=False, value__gte=0) | models.Q(status="unavailable", value__isnull=True), name="iw5_snapshot_value_state"),
        ]
        indexes = [models.Index(fields=["definition", "-period_end"], name="iw5_snapshot_latest_idx")]


class MetricAggregationLease(models.Model):
    """Singleton durable coordinator; the row is locked during publication."""
    key = models.CharField(max_length=32, primary_key=True)
    last_slot = models.DateTimeField(null=True, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_error_code = models.CharField(max_length=40, blank=True, default="")




class CustomerCommandSnapshot(models.Model):
    """One coherent, aggregate-only observation per immutable contract version."""
    version = models.PositiveIntegerField(primary_key=True)
    calculated_at = models.DateTimeField(null=True, blank=True)
    refresh_failed_at = models.DateTimeField(null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)


class CustomerSegmentSnapshot(models.Model):
    """Versioned aggregate-only operational segment observation."""
    version = models.PositiveIntegerField(primary_key=True)
    calculated_at = models.DateTimeField(null=True, blank=True)
    refresh_failed_at = models.DateTimeField(null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)


class CustomerOperationalNote(models.Model):
    """Internal account note; no customer-facing or CRM copy."""
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="internal_operational_notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, related_name="authored_internal_customer_notes")
    submission_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    body = models.CharField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-id",)
        indexes = [models.Index(fields=["customer", "-id"], name="iw612_note_customer_idx")]


class StorageInventoryObservation(models.Model):
    """Latest bounded provider listing observation for the configured gallery scope."""
    scope = models.CharField(max_length=64, primary_key=True)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField()
    status = models.CharField(max_length=12, choices=[("complete", "Complete listing"), ("partial", "Partial listing"), ("unavailable", "Unavailable")])
    pages = models.PositiveIntegerField(default=0)
    payload = models.JSONField(default=dict)
    reason = models.CharField(max_length=32, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(finished_at__gte=models.F("started_at")), name="iw10_inventory_time_order")]


# IW10 infrastructure economics. Reviewed monthly evidence, not payment records.
class InfrastructureRateCard(models.Model):
    provider = models.CharField(max_length=24)
    service = models.CharField(max_length=24)
    currency = models.CharField(max_length=3)
    period = models.DateField()
    unit = models.CharField(max_length=24)
    unit_rate = models.DecimalField(max_digits=20, decimal_places=8)
    evidence_digest = models.CharField(max_length=64)
    reviewed_by_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["provider","service","currency","period","unit"], name="iw10_rate_month_unique"),
            models.CheckConstraint(condition=models.Q(unit_rate__gte=0), name="iw10_rate_nonnegative"),
        ]


class InfrastructureCostRecord(models.Model):
    provider = models.CharField(max_length=24)
    service = models.CharField(max_length=24)
    currency = models.CharField(max_length=3)
    period = models.DateField()
    provenance = models.CharField(max_length=20, choices=[("provider_reported","Provider reported"),("estimated","Estimated")])
    behavior = models.CharField(max_length=12, choices=[("fixed","Fixed"),("variable","Variable"),("mixed","Mixed"),("unknown","Unknown")])
    amount = models.DecimalField(max_digits=20, decimal_places=6)
    quantity = models.DecimalField(max_digits=24, decimal_places=6, null=True, blank=True)
    unit = models.CharField(max_length=24, blank=True)
    rate_card = models.ForeignKey("InfrastructureRateCard", null=True, blank=True, on_delete=models.PROTECT)
    evidence_digest = models.CharField(max_length=64)
    reviewed_by_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["provider","service","currency","period","provenance"], name="iw10_cost_pool_unique"),
            models.CheckConstraint(condition=models.Q(amount__gte=0), name="iw10_cost_nonnegative"),
            models.CheckConstraint(condition=models.Q(quantity__isnull=True,unit="") | (models.Q(quantity__gte=0,quantity__isnull=False) & ~models.Q(unit="")), name="iw10_cost_quantity_pair"),
            models.CheckConstraint(condition=models.Q(provenance="provider_reported",rate_card__isnull=True) | models.Q(provenance="estimated",rate_card__isnull=False,quantity__isnull=False), name="iw10_cost_provenance"),
        ]
        indexes = [models.Index(fields=["period","provenance","currency"], name="iw10_cost_month_idx")]


class InfrastructureAllocationRun(models.Model):
    cost = models.OneToOneField("InfrastructureCostRecord", on_delete=models.PROTECT, related_name="allocation_run")
    policy = models.CharField(max_length=24, choices=[("direct","Direct attribution"),("weighted","Measured usage share")])
    policy_version = models.PositiveIntegerField(default=1)
    unit = models.CharField(max_length=24)
    total_weight = models.DecimalField(max_digits=24,decimal_places=6)
    allocated_amount = models.DecimalField(max_digits=20,decimal_places=6)
    unallocated_amount = models.DecimalField(max_digits=20,decimal_places=6)
    evidence_digest = models.CharField(max_length=64)
    reviewed_by_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(total_weight__gt=0,allocated_amount__gte=0,unallocated_amount__gte=0,policy_version__gt=0), name="iw10_alloc_valid_totals"),
        ]


class InfrastructureCostAllocation(models.Model):
    run = models.ForeignKey("InfrastructureAllocationRun",on_delete=models.PROTECT,related_name="shares")
    workspace_id = models.PositiveBigIntegerField()
    weight = models.DecimalField(max_digits=24,decimal_places=6)
    amount = models.DecimalField(max_digits=20,decimal_places=6)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["run","workspace_id"], name="iw10_alloc_workspace_unique"),
            models.CheckConstraint(condition=models.Q(weight__gt=0,amount__gte=0), name="iw10_alloc_valid_share"),
        ]
        indexes = [models.Index(fields=["workspace_id","run"],name="iw10_alloc_workspace_idx")]




# IW11 monitoring evidence: no raw provider payloads or infrastructure secrets.
class MonitoringRun(models.Model):
    key = models.CharField(primary_key=True, max_length=80, serialize=False)
    kind = models.CharField(max_length=12)
    status = models.CharField(max_length=12, default='queued')
    requested_at = models.DateTimeField()
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    error_code = models.CharField(max_length=32, blank=True, default='')
    evidence_digest = models.CharField(max_length=64, blank=True, default='')

    class Meta:
        indexes = [models.Index(fields=["kind","status","requested_at"], name="iw11_run_kind_pending"),
                   models.Index(fields=["status", "requested_at"], name="iw11_run_pending_idx"),
                   models.Index(fields=["finished_at"], name="iw11_run_finished_idx"), models.Index(fields=["-requested_at", "-key"], name="iw11_run_recent_idx")]
        constraints = [models.CheckConstraint(condition=models.Q(kind__in=["scheduled", "manual", "command", "external"]), name="iw11_run_kind_valid"),
                       models.CheckConstraint(condition=models.Q(status__in=["queued", "running", "succeeded", "partial", "failed"]), name="iw11_run_status_valid")]


class MonitoringLease(models.Model):
    key = models.CharField(primary_key=True, max_length=32, serialize=False)
    run_key = models.CharField(max_length=80, blank=True, default='')
    token = models.UUIDField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)


class HealthObservation(models.Model):
    id = models.BigAutoField(primary_key=True, serialize=False)
    run = models.ForeignKey("internal_ops.MonitoringRun", on_delete=models.PROTECT)
    dependency = models.CharField(max_length=80)
    contract_version = models.PositiveSmallIntegerField(default=1)
    observed_at = models.DateTimeField()
    status = models.CharField(max_length=16)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)
    source_observed_at = models.DateTimeField(null=True, blank=True)
    metrics = models.JSONField(default=dict, blank=True)
    reason = models.CharField(max_length=32, blank=True, default='')

    class Meta:
        indexes = [models.Index(fields=["source_observed_at","id"], condition=models.Q(source_observed_at__isnull=False), name="iw11_obs_source_period"),
                   models.Index(fields=["dependency", "-observed_at", "-id"], name="iw11_obs_dependency_idx"),
                   models.Index(fields=["observed_at", "id"], name="iw11_obs_retention_idx")]
        constraints = [models.UniqueConstraint(fields=["run", "dependency"], name="iw11_obs_run_dep_unique"),
                       models.CheckConstraint(condition=(models.Q(status__in=["healthy", "degraded", "unhealthy"]) | models.Q(status__in=["observed", "unavailable", "not_configured"], latency_ms__isnull=True)), name="iw11_obs_evidence_valid")]


class DependencyHealthState(models.Model):
    dependency = models.CharField(primary_key=True, max_length=80, serialize=False)
    observation = models.OneToOneField("internal_ops.HealthObservation", on_delete=models.PROTECT)


class MonitoringHeartbeat(models.Model):
    key = models.CharField(primary_key=True, max_length=32, serialize=False)
    observed_at = models.DateTimeField()


# IW11 governed infrastructure incident and notification history.
class SystemIncident(models.Model):
    id = models.BigAutoField(primary_key=True, serialize=False)
    dependency = models.CharField(max_length=80)
    severity = models.CharField(max_length=4)
    status = models.CharField(max_length=24, default='detected')
    policy_version = models.PositiveSmallIntegerField(default=1)
    detected_at = models.DateTimeField()
    response_started_at = models.DateTimeField()
    escalated_at = models.DateTimeField(null=True, blank=True)
    first_failure_at = models.DateTimeField()
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    recovered_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    assignee = models.ForeignKey("internal_ops.EmployeeProfile", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    alert = models.ForeignKey("internal_ops.SystemAlert", on_delete=models.PROTECT, related_name="incidents")

    class Meta:
        indexes = [models.Index(fields=["severity","-detected_at","-id"], name="iw11_incident_sev_recent"),
                   models.Index(fields=["dependency","closed_at"], name="iw11_incident_recurrence"),
                   models.Index(fields=["-detected_at", "-id"], name="iw11_incident_recent"),
                   models.Index(fields=["status", "severity", "response_started_at"], name="iw11_incident_status")]
        constraints = [models.UniqueConstraint(fields=["dependency"], condition=models.Q(closed_at__isnull=True), name="iw11_incident_one_active"),
                       models.CheckConstraint(condition=models.Q(status__in=["detected", "acknowledged", "investigating", "mitigating", "recovery_verification", "resolved", "closed"]), name="iw11_incident_status_valid"),
                       models.CheckConstraint(condition=models.Q(severity__in=["sev1", "sev2", "sev3", "sev4"]), name="iw11_incident_severity_valid"),
                       models.CheckConstraint(condition=(models.Q(status="closed", closed_at__isnull=False) | (~models.Q(status="closed") & models.Q(closed_at__isnull=True))), name="iw11_incident_close_valid")]


class IncidentEvent(models.Model):
    id = models.BigAutoField(primary_key=True, serialize=False)
    incident = models.ForeignKey("internal_ops.SystemIncident", on_delete=models.PROTECT, related_name="events")
    kind = models.CharField(max_length=32)
    created_at = models.DateTimeField()
    actor = models.ForeignKey("internal_ops.EmployeeProfile", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    evidence_at = models.DateTimeField(null=True, blank=True)
    evidence_id = models.PositiveBigIntegerField(null=True, blank=True, db_index=True)
    detail = models.CharField(max_length=32, blank=True, default='')

    class Meta:
        indexes = [models.Index(fields=["incident","kind","-created_at","-id"], name="iw11_event_cycle"),
                   models.Index(fields=["created_at","id"], name="iw11_event_period"),
                   models.Index(fields=["incident", "-created_at", "-id"], name="iw11_incident_event_recent")]


class MonitoringAlertState(models.Model):
    dependency = models.CharField(max_length=80, primary_key=True, serialize=False)
    policy_version = models.PositiveSmallIntegerField(default=1)
    last_sample_at = models.DateTimeField(null=True, blank=True)
    last_observation_id = models.PositiveBigIntegerField(null=True, blank=True)
    failure_count = models.PositiveIntegerField(default=0)
    recovery_count = models.PositiveIntegerField(default=0)
    first_failure_at = models.DateTimeField(null=True, blank=True)


class MaintenanceWindow(models.Model):
    id = models.BigAutoField(primary_key=True, serialize=False)
    dependency = models.CharField(max_length=80)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    reason = models.CharField(max_length=32)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey("internal_ops.EmployeeProfile", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["dependency", "ends_at", "starts_at"], name="iw11_maintenance_window")]
        constraints = [models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="iw11_maintenance_time_valid"),
                       models.CheckConstraint(condition=models.Q(reason__in=["planned_change", "provider_maintenance", "investigation"]), name="iw11_maintenance_reason_valid")]


class IncidentNotification(models.Model):
    id = models.BigAutoField(primary_key=True, serialize=False)
    incident = models.ForeignKey("internal_ops.SystemIncident", on_delete=models.PROTECT, related_name="notices")
    event = models.OneToOneField("internal_ops.IncidentEvent", on_delete=models.PROTECT, related_name="notice")
    kind = models.CharField(max_length=24)
    status = models.CharField(max_length=12, default='pending')
    due_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    recipient_count = models.PositiveIntegerField(default=0)
    attempts = models.PositiveSmallIntegerField(default=0)

    class Meta:
        indexes = [models.Index(fields=["status", "due_at", "id"], name="iw11_notice_due")]
        constraints = [models.CheckConstraint(condition=models.Q(status__in=["pending", "sent", "cancelled", "failed"]), name="iw11_notice_status_valid")]


class SystemHealthRollup(models.Model):
    """Versioned, bounded historical evidence summaries, never inferred uptime."""
    id = models.BigAutoField(primary_key=True, serialize=False)
    dependency = models.CharField(max_length=80)
    version = models.PositiveSmallIntegerField(default=1)
    grain = models.CharField(max_length=8)
    period_start = models.DateTimeField()
    calculated_at = models.DateTimeField()
    summary = models.JSONField(default=dict)

    class Meta:
        indexes = [models.Index(fields=["grain", "period_start", "id"], name="iw11_rollup_retention"), models.Index(fields=["dependency", "grain", "-period_start"], name="iw11_rollup_history")]
        constraints = [models.UniqueConstraint(fields=["dependency", "version", "grain", "period_start"], name="iw11_rollup_unique"), models.CheckConstraint(condition=models.Q(grain__in=["hour", "day"]), name="iw11_rollup_grain_valid")]


class ExternalEvidenceQuota(models.Model):
    """Constant-cardinality, per-source authenticated ingress budget."""
    source = models.CharField(max_length=16, primary_key=True, serialize=False)
    minute = models.DateTimeField()
    accepted = models.PositiveSmallIntegerField(default=0)


# Register the typed IW13 foundation with the existing internal_ops app.
from .iw13_models import (ComplianceObligation, EvidenceReference, PrivacyRequest,
                          RemediationAction, SafetyReferral, SecurityIncident, SecurityObservation, TrustSafetyCase)  # noqa: E402,F401

# Register minimized IW14 event and participation models.
from .iw14_models import ProductEvent, ProductWorkspaceDay  # noqa: E402,F401

from .iw14_strategy_models import GrowthPlan  # noqa: E402,F401

# Register IW15 reporting admission records with internal_ops.
from .reporting.models import ReportSchedule, ReportRequest, ReportRun, ReportArtifact  # noqa: E402,F401

