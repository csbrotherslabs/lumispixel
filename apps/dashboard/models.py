"""Growth records that complement, rather than duplicate, CRM and booking data."""
from django.db import models
from django.core.exceptions import ValidationError
from apps.dashboard.permission_catalog import PERMISSIONS, PROTECTED, SCOPES
from django.utils import timezone

from apps.clients.models import PhotographerOwnedModel


class StudioRole(models.Model):
    studio = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE, related_name="access_roles")
    code = models.SlugField(max_length=80)
    name = models.CharField(max_length=120)
    protected = models.BooleanField(default=False)
    archived = models.BooleanField(default=False)
    explicit_authorization = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["studio", "code"], name="unique_studio_access_role")]


class StudioRolePermission(models.Model):
    role = models.ForeignKey(StudioRole, on_delete=models.CASCADE, related_name="grants")
    permission = models.CharField(max_length=80, choices=[(p, p) for p in sorted(PERMISSIONS)])
    scope = models.CharField(max_length=12, choices=[(s, s) for s in SCOPES], default="none")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["role", "permission"], name="unique_studio_role_grant")]

    def clean(self):
        if self.permission not in PERMISSIONS or self.scope not in SCOPES:
            raise ValidationError("Invalid permission or scope.")
        if self.permission in PROTECTED and self.scope != "none" and self.role.code != "owner":
            raise ValidationError("Owner permissions cannot be delegated.")


class StudioRoleEvent(models.Model):
    role = models.ForeignKey(StudioRole, on_delete=models.PROTECT, related_name="events")
    actor = models.ForeignKey("accounts.User", on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=40)
    changes = models.JSONField(default=dict, blank=True)
    occurred_at = models.DateTimeField(auto_now_add=True)


class StudioMembership(models.Model):
    """A person's access and directory metadata within one photographer studio."""

    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        MANAGER = "studio_manager", "Studio Manager"
        PHOTOGRAPHER = "photographer", "Photographer"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        INVITED = "invited", "Invited"
        EXPIRED = "invitation_expired", "Invitation expired"
        INACTIVE = "inactive", "Inactive"
        SUSPENDED = "access_suspended", "Access suspended"

    class Availability(models.TextChoices):
        AVAILABLE = "available", "Available"
        ASSIGNED = "assigned", "On assignment"
        LIMITED = "limited", "Limited"
        AWAY = "away", "Away"
        UNKNOWN = "not_configured", "Not configured"

    studio = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE,
                               related_name="memberships")
    user = models.ForeignKey("accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="studio_memberships")
    invitation_email = models.EmailField(blank=True)
    invitation_first_name = models.CharField(max_length=150, blank=True)
    invitation_last_name = models.CharField(max_length=150, blank=True)
    invitation_phone = models.CharField(max_length=30, blank=True)
    invitation_message = models.TextField(blank=True)
    invitation_token_digest = models.CharField(max_length=64, blank=True, editable=False)
    previous_invitation_digest = models.CharField(max_length=64, blank=True, default="", editable=False, db_index=True)
    previous_invitation_expires_at = models.DateTimeField(null=True, blank=True)
    invited_by = models.ForeignKey("accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="studio_invitations_sent")
    invitation_sent_at = models.DateTimeField(null=True, blank=True)
    role = models.CharField(max_length=24, choices=Role.choices, default=Role.PHOTOGRAPHER)
    access_role = models.ForeignKey(StudioRole, on_delete=models.PROTECT, null=True, blank=True, related_name="memberships")
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.INVITED)
    primary_location = models.CharField(max_length=150, blank=True)
    additional_locations = models.JSONField(default=list, blank=True)
    specialties = models.ManyToManyField("accounts.PhotographerSpecialty", blank=True,
                                         related_name="studio_memberships")
    availability = models.CharField(max_length=24, choices=Availability.choices,
                                    default=Availability.UNKNOWN)
    current_assignment = models.CharField(max_length=180, blank=True)
    internal_title = models.CharField(max_length=150, blank=True)
    internal_notes = models.TextField(blank=True)
    working_days = models.JSONField(default=list, blank=True)
    working_hours_start = models.TimeField(null=True, blank=True)
    working_hours_end = models.TimeField(null=True, blank=True)
    time_zone = models.CharField(max_length=64, blank=True)
    invitation_expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(fields=["studio", "user"], condition=models.Q(user__isnull=False),
                                    name="unique_studio_user_membership"),
            models.UniqueConstraint(fields=["studio", "invitation_email"],
                                    condition=models.Q(status="invited"),
                                    name="unique_pending_studio_invitation_email"),
        ]

    def clean(self):
        if self.access_role_id and self.access_role.studio_id != self.studio_id:
            raise ValidationError({"access_role": "Role must belong to the same studio."})
        if self.access_role_id and self.access_role.code == "owner" and self.user_id != self.studio.user_id:
            raise ValidationError({"access_role": "Owner role is reserved for the studio owner."})

    @property
    def email(self):
        return self.user.email if self.user_id else self.invitation_email


class StudioInvitationEvent(models.Model):
    """Immutable audit entry for a studio invitation lifecycle action."""

    class Action(models.TextChoices):
        SENT = "sent", "Sent"
        RESENT = "resent", "Resent"
        REVOKED = "revoked", "Revoked"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"

    membership = models.ForeignKey(StudioMembership, on_delete=models.CASCADE,
                                   related_name="invitation_events")
    actor = models.ForeignKey("accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
                              related_name="studio_invitation_events")
    action = models.CharField(max_length=12, choices=Action.choices)
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-occurred_at"]


class StudioMembershipEvent(models.Model):
    """Immutable audit trail for material directory and access changes."""

    membership = models.ForeignKey(StudioMembership, on_delete=models.CASCADE, related_name="change_events")
    actor = models.ForeignKey("accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
                              related_name="studio_membership_events")
    action = models.CharField(max_length=40)
    changes = models.JSONField(default=dict, blank=True)
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-occurred_at"]


class ProfessionalNotificationPreference(models.Model):
    user = models.OneToOneField("accounts.User", on_delete=models.CASCADE, related_name="professional_notification_preference")
    in_app = models.BooleanField(default=True)
    email = models.BooleanField(default=False)


class ProfessionalAssignmentEvent(models.Model):
    """Durable, recipient-specific change evidence; no client or event content."""
    recipient = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="professional_assignment_events")
    membership = models.ForeignKey(StudioMembership, on_delete=models.CASCADE, related_name="professional_assignment_events")
    record_kind = models.CharField(max_length=20)
    record_id = models.PositiveBigIntegerField()
    change = models.CharField(max_length=20)
    transition_key = models.CharField(max_length=64, null=True, blank=True, unique=True)
    state_fingerprint = models.CharField(max_length=64, blank=True, default="")
    email_expected = models.BooleanField(default=False)
    in_app_expected = models.BooleanField(default=False)
    recipient_email_key = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["recipient", "membership", "record_kind", "record_id", "-id"], name="pro_assignment_latest")]


class AssignmentDirtyLink(models.Model):
    """Transactionally captured current-state evidence, even for raw M2M writes."""
    record_kind = models.CharField(max_length=20)
    record_id = models.PositiveBigIntegerField()
    membership_id = models.PositiveBigIntegerField()
    studio_id = models.PositiveBigIntegerField()
    revision = models.PositiveBigIntegerField(default=1)
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=("record_kind", "record_id", "membership_id", "studio_id"),
            name="assignment_dirty_link_unique")]
        indexes = [
            models.Index(fields=("studio_id", "updated_at"), name="assignment_dirty_studio_time"),
            models.Index(fields=("updated_at", "id"), name="assignment_dirty_updated_at"),
        ]


class AssignmentRecoveryCheckpoint(models.Model):
    """Persistent worker cursor and expiring ownership lease."""
    key = models.CharField(max_length=80, unique=True)
    cutover = models.DateTimeField()
    cursors = models.JSONField(default=dict)
    lease_token = models.CharField(max_length=64, blank=True, default="")
    lease_until = models.DateTimeField(null=True, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_failure_at = models.DateTimeField(null=True, blank=True)
    last_error_type = models.CharField(max_length=120, blank=True, default="")
    last_result = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)


class PersonalAvailability(models.Model):
    """Account-owned availability; never exposed as a studio-owned record."""
    user = models.OneToOneField("accounts.User", on_delete=models.CASCADE, related_name="personal_availability")
    timezone_name = models.CharField(max_length=64, blank=True, default="")
    working_days = models.JSONField(default=list, blank=True)
    working_hours_start = models.TimeField(null=True, blank=True)
    working_hours_end = models.TimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class PersonalScheduleBlock(models.Model):
    class Kind(models.TextChoices):
        BLOCKED = "blocked", "Blocked time"
        VACATION = "vacation", "Vacation"
        EDITING = "editing", "Editing time"

    user = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="personal_schedule_blocks")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    title = models.CharField(max_length=180)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    blocks_booking = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("starts_at", "pk")
        indexes = [models.Index(fields=("user", "starts_at"), name="personal_block_user_start")]
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="personal_block_positive"),
        ]


class ScheduleConstraint(models.Model):
    """Persisted non-booking work on a studio schedule.

    Editing time is informational by default; blocked time and vacation are
    availability constraints. Intervals are half-open so adjacent bookings are
    valid.
    """

    class Kind(models.TextChoices):
        BLOCKED = "blocked", "Blocked Time"
        EDITING = "editing", "Editing Time"
        VACATION = "vacation", "Vacation"

    studio = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE,
                               related_name="schedule_constraints")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    title = models.CharField(max_length=180)
    reason = models.CharField(max_length=500, blank=True)
    notes = models.TextField(blank=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    all_day = models.BooleanField(default=False)
    blocks_booking = models.BooleanField(default=False)
    entire_team = models.BooleanField(default=False)
    assigned_members = models.ManyToManyField(StudioMembership, blank=True,
                                               related_name="schedule_constraints")
    created_by = models.ForeignKey("accounts.User", on_delete=models.SET_NULL, null=True,
                                   related_name="created_schedule_constraints")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["starts_at", "pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")),
                                   name="schedule_constraint_positive_interval"),
        ]


class Review(PhotographerOwnedModel):
    """A native LumisPixel review or a manually recorded external review."""

    class Source(models.TextChoices):
        LUMISPIXEL = "lumispixel", "LumisPixel"
        EXTERNAL = "external", "External (manual)"

    client = models.ForeignKey("clients.Client", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="growth_reviews")
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.LUMISPIXEL)
    source_name = models.CharField(max_length=80, blank=True)
    reviewer_name = models.CharField(max_length=150)
    rating = models.PositiveSmallIntegerField()
    comment = models.TextField(blank=True)
    response = models.TextField(blank=True)
    reviewed_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-reviewed_at"]
        constraints = [models.CheckConstraint(condition=models.Q(rating__gte=1, rating__lte=5),
                                                name="growth_review_rating_1_5")]


class ReviewRequest(PhotographerOwnedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    client = models.ForeignKey("clients.Client", on_delete=models.CASCADE, related_name="review_requests")
    booking = models.ForeignKey("clients.ClientSession", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="review_requests")
    message = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.SENT)
    requested_at = models.DateTimeField(default=timezone.now)
    sent_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-requested_at"]
        constraints = [models.UniqueConstraint(fields=["photographer", "booking"],
                                                condition=models.Q(booking__isnull=False),
                                                name="unique_review_request_per_booking")]


class ReferralLink(PhotographerOwnedModel):
    class ReferralType(models.TextChoices):
        CLIENT = "client", "Client"
        VENDOR = "vendor", "Vendor"
        PHOTOGRAPHER = "photographer", "Photographer"
        PARTNER = "partner", "Partner"
        TEAM_MEMBER = "team_member", "Team member"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        PAUSED = "paused", "Paused"
        EXPIRED = "expired", "Expired"

    label = models.CharField(max_length=150)
    code = models.SlugField(max_length=80)
    referral_type = models.CharField(max_length=20, choices=ReferralType.choices)
    referrer_name = models.CharField(max_length=150)
    client = models.ForeignKey("clients.Client", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="referral_links")
    campaign = models.ForeignKey("dashboard.GrowthCampaign", on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="referral_links")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    expires_at = models.DateTimeField(null=True, blank=True)
    visits = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["photographer", "code"], name="unique_referral_code_per_owner")]


class GrowthCampaign(PhotographerOwnedModel):
    """A lightweight campaign record; content authoring and publishing remain out of scope."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PLANNED = "planned", "Planned"
        ACTIVE = "active", "Active"
        PAUSED = "paused", "Paused"
        COMPLETED = "completed", "Completed"

    name = models.CharField(max_length=150)
    campaign_type = models.CharField(max_length=80)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    target_audience = models.CharField(max_length=200, blank=True)
    channel = models.CharField(max_length=80, blank=True)
    tracking_link = models.URLField(blank=True)
    spend = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class ReferralAttribution(PhotographerOwnedModel):
    """Connects an existing lead/booking to its referral link without copying either record."""

    referral_link = models.ForeignKey(ReferralLink, on_delete=models.CASCADE, related_name="attributions")
    lead = models.OneToOneField("clients.Lead", on_delete=models.CASCADE, related_name="referral_attribution")
    booking = models.OneToOneField("clients.ClientSession", on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="referral_attribution")
    created_at = models.DateTimeField(auto_now_add=True)
