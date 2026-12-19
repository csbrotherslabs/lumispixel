"""Operational priorities: scope, minimization, bounded projection and handoffs."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.automation.models import OperationalException
from .iw13_models import ComplianceObligation, PrivacyRequest, SecurityIncident, TrustSafetyCase
from .models import ApprovalRequest, Department, EmployeeProfile, InternalAuditEvent, InternalRole, SupportTicket, SystemAlert, SystemIncident
from .operational_priorities import LIMIT, operational_priorities


class OperationalPrioritiesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser(email="iw16b-admin@example.invalid")
        cls.customer = User.objects.create_user(email="iw16b-customer@example.invalid")
        for label, code in (("engineer", "engineering"), ("support", "customer-support"),
                            ("trust", "trust-safety"), ("peer", "trust-safety"),
                            ("hr", "human-resources")):
            department = Department.objects.get(code=code)
            role = InternalRole.objects.create(name=label, code=f"iw16b-{label}", department=department)
            actor = User.objects.create_user(email=f"iw16b-{label}@example.invalid",
                                             account_status=User.AccountStatus.ACTIVE, email_verified=True)
            profile = EmployeeProfile.objects.create(user=actor, employee_id=f"IW16B-{label}",
                                                     status="active", department=department, role=role)
            setattr(cls, label, actor)
            setattr(cls, label + "_profile", profile)
        cls.now = timezone.now()
        cls.own_ticket = SupportTicket.objects.create(requester=cls.customer, category="technical",
            priority="urgent", subject="PRIVATE SUBJECT", description="PRIVATE BODY", assignee=cls.engineer_profile,
            queue=cls.engineer_profile.department, due_at=cls.now-timedelta(days=1))
        cls.other_ticket = SupportTicket.objects.create(requester=cls.customer, category="billing",
            priority="urgent", subject="OTHER PRIVATE SUBJECT", description="OTHER PRIVATE BODY",
            assignee=cls.support_profile, queue=cls.support_profile.department)
        cls.own_approval = ApprovalRequest.objects.create(kind="other", risk_level="high",
            title="PRIVATE APPROVAL", reason="PRIVATE REASON", requester_user=cls.engineer)
        cls.other_approval = ApprovalRequest.objects.create(kind="other", risk_level="critical",
            title="FOREIGN APPROVAL", reason="FOREIGN REASON", requester_user=cls.hr)
        cls.alert = SystemAlert.objects.create(key="platform.database", component="db",
            severity="critical", title="RAW ALERT TITLE", message="RAW ALERT MESSAGE")
        cls.incident = SystemIncident.objects.create(dependency="platform.database", severity="sev1",
            detected_at=cls.now, first_failure_at=cls.now, response_started_at=cls.now,
            status="detected", assignee=cls.engineer_profile, alert=cls.alert)
        cls.other_alert = SystemAlert.objects.create(key="support.queue", component="support",
            severity="warning", title="PRIVATE ALERT", message="RAW SUPPORT ALERT")
        cls.finding = OperationalException.objects.create(source="email_delivery", source_id="998112233445566",
            code="submission_uncertain", assigned_to=cls.admin)
        cls.security = SecurityIncident.objects.create(kind="account", severity="high",
            assigned_to=cls.trust_profile, opened_by=cls.trust)
        cls.safety = TrustSafetyCase.objects.create(kind="fraud", severity="high",
            assigned_to=cls.peer_profile, opened_by=cls.peer)
        cls.privacy = PrivacyRequest.objects.create(kind="access", subject=cls.customer,
            assigned_to=cls.trust_profile, opened_by=cls.trust)
        cls.compliance = ComplianceObligation.objects.create(kind="policy",
            assigned_to=cls.trust_profile, opened_by=cls.trust, due_at=cls.now-timedelta(days=1))

    def groups(self, actor, scope="visible"):
        return {group["key"]: group for group in operational_priorities(actor, scope)}

    def urls(self, group):
        return [row["url"] for row in group["rows"]]

    def test_department_scope_and_independent_links(self):
        engineer = self.groups(self.engineer)
        self.assertEqual(set(engineer), {"support", "approvals", "incidents"})
        self.assertEqual(self.urls(engineer["support"]),
                         [reverse("internal_ops:ticket_detail", args=[self.own_ticket.reference])])
        self.assertEqual(self.urls(engineer["approvals"]),
                         [reverse("internal_ops:approval_detail", args=[self.own_approval.reference])])
        self.assertTrue(engineer["support"]["rows"][0]["overdue"])
        self.assertEqual(engineer["support"]["rows"][0]["ownership"], "Assigned to you · Your department")
        self.assertEqual(self.urls(engineer["incidents"]),
                         [reverse("internal_ops:system_incident_detail", args=[self.incident.pk])])
        self.client.force_login(self.engineer)
        response = self.client.get(reverse("internal_ops:dashboard"), {"view": "priorities"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.own_ticket.reference)
        self.assertNotContains(response, self.other_ticket.reference)
        self.assertNotContains(response, self.other_approval.reference)
        for private in ("PRIVATE SUBJECT", "PRIVATE BODY", "PRIVATE APPROVAL", "PRIVATE REASON", "RAW ALERT"):
            self.assertNotContains(response, private)
        self.assertEqual(self.client.get(reverse("internal_ops:ticket_detail", args=[self.other_ticket.reference])).status_code, 404)

    def test_governance_case_scope_and_superuser_findings(self):
        trust = self.groups(self.trust)
        self.assertEqual(set(trust), {"security", "privacy", "compliance"})
        self.assertTrue(trust["compliance"]["rows"][0]["overdue"])
        self.assertEqual(self.urls(trust["security"]), [reverse("internal_ops:iw13_detail", args=["security", self.security.pk])])
        self.assertNotIn("safety", trust)
        admin = self.groups(self.admin)
        self.assertIn("automation", admin)
        self.assertEqual(len(admin["alerts"]["rows"]), 1)  # linked active incident not repeated
        self.assertIn("support", admin)
        self.assertEqual(len(admin["support"]["rows"]), 2)
        self.assertIn("safety", admin)
        self.assertIn("finding=" + str(self.finding.pk), self.urls(admin["automation"])[0])
        self.assertNotIn("998112233445566", str(admin["automation"]))  # raw source ID never materialized

    def test_my_work_is_assignment_or_own_request_not_department_authority(self):
        self.assertEqual(set(self.groups(self.engineer, "mine")), {"support", "approvals", "incidents"})
        self.assertEqual(set(self.groups(self.admin, "mine")), {"automation"})
        self.assertEqual(set(self.groups(self.trust, "mine")), {"security", "privacy", "compliance"})
        self.assertEqual(set(self.groups(self.hr, "mine")), {"approvals"})
        self.assertNotIn("alerts", self.groups(self.support, "mine"))
        with self.assertRaises(ValidationError):
            operational_priorities(self.admin, "unknown")
        EmployeeProfile.objects.filter(pk=self.engineer_profile.pk).update(status=EmployeeProfile.Status.SUSPENDED)
        with self.assertRaises(PermissionDenied):
            operational_priorities(self.engineer)

    def test_department_routing_and_terminal_records(self):
        routed = ApprovalRequest.objects.create(kind="other", risk_level="critical",
            title="Department review", reason="Private", requester_user=self.hr,
            approver_department=self.engineer_profile.department)
        visible = self.groups(self.engineer)
        my = self.groups(self.engineer, "mine")
        destination = reverse("internal_ops:approval_detail", args=[routed.reference])
        self.assertIn(destination, self.urls(visible["approvals"]))
        self.assertNotIn(destination, self.urls(my["approvals"]))
        self.assertEqual(visible["approvals"]["rows"][0]["ownership"], "Your department")
        SupportTicket.objects.filter(pk=self.own_ticket.pk).update(status="closed")
        ApprovalRequest.objects.filter(pk=self.own_approval.pk).update(status="cancelled")
        SystemIncident.objects.filter(pk=self.incident.pk).update(status="resolved")
        after = self.groups(self.engineer)
        self.assertNotIn("support", after)
        self.assertNotIn("incidents", after)
        self.assertEqual(len(after["alerts"]["rows"]), 1)
        self.assertNotIn("approvals", self.groups(self.engineer, "mine"))

    def test_bounded_results_and_query_growth(self):
        with CaptureQueriesContext(connection) as baseline:
            self.groups(self.admin)
        SupportTicket.objects.bulk_create([
            SupportTicket(requester=self.customer, category="technical", priority="urgent",
                          subject="synthetic", description="bounded")
            for _ in range(20)
        ])
        with CaptureQueriesContext(connection) as expanded:
            groups = self.groups(self.admin)
        self.assertEqual(len(groups["support"]["rows"]), LIMIT)
        self.assertTrue(groups["support"]["more"])
        self.assertEqual(len(baseline), len(expanded))
        self.assertLessEqual(len(expanded), 15)
        self.assertTrue(all(len(group["rows"]) <= LIMIT for group in groups.values()))

    def test_overview_isolated_and_priorities_get_only(self):
        dashboard = reverse("internal_ops:dashboard")
        self.client.force_login(self.admin)
        with patch("apps.internal_ops.views.operational_priorities", side_effect=AssertionError("No live priority queries in overview")):
            self.assertEqual(self.client.get(dashboard).status_code, 200)
        with patch("apps.internal_ops.views.dashboard_intelligence", side_effect=AssertionError("No snapshot reads in priorities")):
            response = self.client.get(dashboard, {"view": "priorities", "scope": "mine"})
        self.assertContains(response, "My work")
        self.assertContains(response, "Automation findings")
        self.assertEqual(self.client.post(dashboard + "?view=priorities").status_code, 405)
        self.assertEqual(self.client.get(dashboard, {"view": "priorities", "scope": "invalid"}).status_code, 404)
        self.finding.refresh_from_db()
        self.assertEqual(self.finding.status, "open")
        self.own_approval.refresh_from_db()
        self.assertEqual(self.own_approval.status, "pending")
        self.incident.refresh_from_db()
        self.assertEqual(self.incident.status, "detected")
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(dashboard, {"view": "priorities"}).status_code, 403)

    def test_handoffs_reauthorize_after_assignment_and_department_changes(self):
        self.client.force_login(self.engineer)
        dashboard = reverse("internal_ops:dashboard")
        destination = reverse("internal_ops:ticket_detail", args=[self.own_ticket.reference])
        self.assertContains(self.client.get(dashboard, {"view": "priorities"}), destination)
        self.assertEqual(self.client.get(destination).status_code, 200)
        SupportTicket.objects.filter(pk=self.own_ticket.pk).update(queue=self.support_profile.department)
        # The assignment alone is not enough when the queue no longer matches.
        self.assertNotContains(self.client.get(dashboard, {"view": "priorities"}), destination)
        self.assertEqual(self.client.get(destination).status_code, 404)
        self.assertNotContains(self.client.get(dashboard, {"view": "priorities", "scope": "mine"}), destination)
        # A permission change also removes a previously visible IW13 handoff.
        self.client.force_login(self.trust)
        case_url = reverse("internal_ops:iw13_detail", args=["security", self.security.pk])
        self.assertContains(self.client.get(dashboard, {"view": "priorities"}), case_url)
        SecurityIncident.objects.filter(pk=self.security.pk).update(assigned_to=self.peer_profile)
        self.assertNotContains(self.client.get(dashboard, {"view": "priorities"}), case_url)
        self.assertIn(self.client.get(case_url).status_code, (403, 404))

    def test_priority_access_evidence_only_after_valid_authorized_read(self):
        self.client.force_login(self.engineer)
        dashboard = reverse("internal_ops:dashboard")
        events = InternalAuditEvent.objects.filter(action="internal.dashboard.view")
        before = events.count()
        self.assertEqual(self.client.get(dashboard, {"view": "priorities", "scope": "invalid"}).status_code, 404)
        with patch("apps.internal_ops.views.operational_priorities", side_effect=PermissionDenied):
            self.assertEqual(self.client.get(dashboard, {"view": "priorities"}).status_code, 403)
        self.assertEqual(events.count(), before)
        response = self.client.get(dashboard, {"view": "priorities", "scope": "mine"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(events.count(), before + 1)
        self.assertEqual(events.latest("pk").metadata,
                         {"user_id": str(self.engineer.pk), "superuser": False, "section": "priorities"})
