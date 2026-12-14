"""IW7 Batch B — organizational mutation and scope contracts."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from .access import Capability, has_capability
from .employee_services import EmployeeManagementError, update_employee
from .models import ApprovalRequest, Department, EmployeeProfile, InternalAuditEvent, InternalRole, SupportTicket
from .organization_services import change_reporting_manager, save_department, save_role

User = get_user_model()


def staff(code, department, role, *, status="active", manager=None):
    user = User.objects.create_user(email=f"iw7b-{code.lower()}@example.invalid", password="Test1234!",
                                    first_name=code, account_status="active", email_verified=True)
    return EmployeeProfile.objects.create(user=user, employee_id=f"IW7B-{code}",
        department=department, role=role, status=status, manager=manager)


class OrganizationAcceptanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        hr = Department.objects.get(code="human-resources")
        executive = Department.objects.get(code="executive")
        eng = Department.objects.get(code="engineering")
        cls.hr = staff("HR", hr, InternalRole.objects.create(name="People", code="iw7b-hr", department=hr))
        cls.executive = staff("EXEC", executive, InternalRole.objects.create(name="Executive", code="iw7b-exec",
                                department=executive, is_executive=True))
        cls.eng_role = InternalRole.objects.create(name="Engineer", code="iw7b-eng", department=eng)
        cls.peer = staff("PEER", eng, cls.eng_role)
        cls.report = staff("REPORT", eng, cls.eng_role, manager=cls.peer)
        cls.hidden = staff("HIDDEN", eng, cls.eng_role, status="suspended", manager=cls.peer)
        cls.custom = Department.objects.create(name="Research Operations", code="iw7b-research")

    def login(self, employee):
        self.client.force_login(employee.user)

    def department(self, actor=None, obj=None, **changes):
        actor = actor or self.hr
        data = dict(actor_user=actor.user, actor_employee=actor, name="New research team", description="",
                    is_active=True, reason="Organization review", code="iw7b-new")
        if obj is not None:
            data.update(department_id=obj.pk, code=None, name=obj.name, description=obj.description,
                        is_active=obj.is_active, leader_id=obj.leader_id, version=obj.updated_at.isoformat())
        data.update(changes)
        return save_department(**data)

    def role(self, actor=None, obj=None, **changes):
        actor = actor or self.hr
        data = dict(actor_user=actor.user, actor_employee=actor, name="Research analyst", description="",
                    is_active=True, reason="Organization review", code="iw7b-role", department_id=self.custom.pk)
        if obj is not None:
            data.update(role_id=obj.pk, code=None, name=obj.name, description=obj.description,
                        is_active=obj.is_active, department_id=None, version=obj.updated_at.isoformat())
        data.update(changes)
        return save_role(**data)

    def manager(self, target, parent, actor=None, **changes):
        actor = actor or self.hr
        data = dict(actor_user=actor.user, actor_employee=actor, employee_id=target.pk,
                    manager_id=parent.pk if parent else None, reason="Reporting change",
                    version=target.updated_at.isoformat())
        data.update(changes)
        return change_reporting_manager(**data)

    def test_permissions_and_protected_identifiers(self):
        self.login(self.peer)
        for route in ("department_list", "department_create", "role_list", "role_create"):
            self.assertEqual(self.client.get(reverse("internal_ops:" + route)).status_code, 403)
        self.assertEqual(self.client.get(reverse("internal_ops:organization_chart")).status_code, 200)
        with self.assertRaises(PermissionError):
            self.department(actor=self.peer)
        with self.assertRaises(PermissionError):
            self.department(obj=self.executive.department, name="Renamed")
        with self.assertRaises(EmployeeManagementError):
            self.department(actor=self.executive, obj=self.executive.department, is_active=False)
        with self.assertRaises(EmployeeManagementError):
            self.department(code="Executive")
        with self.assertRaises(PermissionError):
            self.role(department_id=self.hr.department_id)
        with self.assertRaises(PermissionError):
            self.role(actor=self.executive, obj=self.executive.role, name="Renamed")
        self.login(self.hr)
        self.assertEqual(self.client.post(reverse("internal_ops:role_create"), {"is_executive": "1"}).status_code, 403)
        self.assertEqual(self.client.get(reverse("internal_ops:role_edit", args=[self.executive.role_id])).status_code, 403)
        self.assertEqual(self.client.get(reverse("internal_ops:employee_manager_edit", args=[self.hr.employee_id])).status_code, 403)
        InternalRole.objects.filter(pk=self.hr.role_id).update(is_active=False)
        with self.assertRaises(PermissionError):
            self.department()

    def test_department_create_update_retire_and_audit(self):
        self.login(self.hr)
        response = self.client.post(reverse("internal_ops:department_create"), {
            "name": "Research Lab", "code": "iw7b-lab", "description": "Research", "is_active": "on",
            "reason": "New team"})
        self.assertEqual(response.status_code, 302)
        dept = Department.objects.get(code="iw7b-lab")
        self.assertContains(self.client.get(reverse("internal_ops:department_detail", args=[dept.pk])), "Research Lab")
        self.assertContains(self.client.get(reverse("internal_ops:department_list"), {"q": "Research Lab"}), "Research Lab")
        self.assertContains(self.client.get(reverse("internal_ops:department_edit", args=[dept.pk])), "Leadership does not grant")
        original = dept.updated_at.isoformat()
        response = self.client.post(reverse("internal_ops:department_edit", args=[dept.pk]), {
            "name": "Research Laboratory", "description": "Research", "is_active": "on",
            "reason": "Renamed", "version": original})
        self.assertEqual(response.status_code, 302)
        dept.refresh_from_db()
        with self.assertRaises(EmployeeManagementError):
            self.department(obj=dept, name="Stale write", version=original)
        with self.assertRaises(EmployeeManagementError):
            self.department(obj=dept, code="finance")
        dept = self.department(obj=dept, is_active=False)
        self.assertFalse(dept.is_active)
        dept = self.department(obj=dept, is_active=True)
        self.assertTrue(dept.is_active)
        events = InternalAuditEvent.objects.filter(category="employee", target_type="department", target_id=str(dept.pk))
        self.assertEqual(events.count(), 4)
        self.assertContains(self.client.get(reverse("internal_ops:audit_detail", args=[events.first().pk])), "Updated department")

    def test_leadership_integrity_and_no_new_grant(self):
        role = self.role()
        lead = staff("LEAD", self.custom, role)
        before = {c for c in Capability if has_capability(lead.user, c, lead)}
        with self.assertRaises(EmployeeManagementError):
            self.department(obj=self.custom, leader_id=self.peer.pk)
        department = self.department(obj=self.custom, leader_id=lead.pk)
        self.assertEqual(department.leader_id, lead.pk)
        self.assertEqual(before, {c for c in Capability if has_capability(lead.user, c, lead)})
        with self.assertRaises(EmployeeManagementError):
            update_employee(employee=lead, actor_user=self.hr.user, actor_employee=self.hr,
                first_name=lead.user.first_name, last_name="", title="", department=lead.department,
                role=role, manager=None, status="suspended", hire_date=None, reason="Test")
        with self.assertRaises(EmployeeManagementError):
            self.role(obj=role, is_active=False)
        with self.assertRaises(EmployeeManagementError):
            self.department(obj=department, leader_id=None, is_active=False)
        department = self.department(obj=department, leader_id=None)
        self.assertIsNone(department.leader_id)
        lead.refresh_from_db()
        self.assertEqual(lead.status, "active")

    def test_role_policy_preview_and_retirement_dependencies(self):
        self.login(self.hr)
        response = self.client.post(reverse("internal_ops:role_create"), {
            "name": "New engineer", "code": "iw7b-new-engineer", "description": "", "is_active": "on",
            "department": self.peer.department_id, "reason": "New role"})
        self.assertEqual(response.status_code, 302)
        created = InternalRole.objects.get(code="iw7b-new-engineer")
        self.assertFalse(created.is_executive)
        response = self.client.post(reverse("internal_ops:role_edit", args=[created.pk]), {
            "name": "New engineer II", "description": "", "is_active": "on",
            "reason": "Role definition change", "version": created.updated_at.isoformat()})
        self.assertEqual(response.status_code, 302)
        created.refresh_from_db()
        self.assertEqual(created.name, "New engineer II")
        response = self.client.get(reverse("internal_ops:role_detail", args=[created.pk]))
        self.assertIn("storage.read", response.context["previews"][0]["grants"])
        self.assertNotIn("employee.manage", response.context["previews"][0]["grants"])
        self.assertContains(self.client.get(reverse("internal_ops:role_list"), {"q": "New engineer"}), "New engineer")
        with self.assertRaises(EmployeeManagementError):
            self.role(obj=created, department_id=self.custom.pk)
        with self.assertRaises(EmployeeManagementError):
            self.role(obj=self.eng_role, is_active=False)
        role = self.role()
        with self.assertRaises(EmployeeManagementError):
            self.department(obj=self.custom, is_active=False)
        role = self.role(obj=role, is_active=False)
        dept = self.department(obj=self.custom, is_active=False)
        with self.assertRaises(EmployeeManagementError):
            self.role(obj=role, is_active=True)
        self.assertFalse(dept.is_active)

    def test_department_retirement_blocks_operational_dependencies(self):
        ticket = SupportTicket.objects.create(requester=self.peer.user, category="other", subject="Open",
                                              description="Test", queue=self.custom)
        with self.assertRaises(EmployeeManagementError):
            self.department(obj=self.custom, is_active=False)
        ticket.status = SupportTicket.Status.CLOSED
        ticket.save(update_fields=["status"])
        approval = ApprovalRequest.objects.create(kind="other", title="Pending", reason="Review",
            requester_user=self.peer.user, approver_department=self.custom)
        with self.assertRaises(EmployeeManagementError):
            self.department(obj=self.custom, is_active=False)
        approval.status = ApprovalRequest.Status.CANCELLED
        approval.save(update_fields=["status"])
        self.assertFalse(self.department(obj=self.custom, is_active=False).is_active)

    def test_hierarchy_scope_manager_change_and_cycle(self):
        chart = reverse("internal_ops:organization_chart")
        self.login(self.peer)
        response = self.client.get(chart, {"employee": self.peer.employee_id})
        self.assertEqual([row.pk for row in response.context["employees"]], [self.report.pk])
        self.assertNotContains(response, self.hidden.employee_id)
        self.assertEqual(self.client.get(chart, {"employee": self.hidden.employee_id}).status_code, 404)
        self.login(self.hr)
        response = self.client.get(chart, {"employee": self.peer.employee_id})
        self.assertEqual(response.context["total"], 2)
        self.assertContains(response, self.hidden.employee_id)
        with self.assertRaises(EmployeeManagementError):
            self.manager(self.peer, self.report)
        with self.assertRaises(EmployeeManagementError):
            self.manager(self.peer, self.peer)
        with self.assertRaises(EmployeeManagementError):
            self.manager(self.report, self.hidden)
        with self.assertRaises(PermissionError):
            self.manager(self.executive, self.peer)
        response = self.client.post(reverse("internal_ops:employee_manager_edit", args=[self.report.employee_id]), {
            "manager": self.executive.pk, "reason": "Change reporting line", "version": self.report.updated_at.isoformat()})
        self.assertEqual(response.status_code, 302)
        self.report.refresh_from_db()
        self.assertEqual(self.report.manager_id, self.executive.pk)
        self.assertEqual(self.report.role_id, self.eng_role.pk)
        self.assertTrue(InternalAuditEvent.objects.filter(action="employee.manager.updated", target_id=self.report.employee_id).exists())

    def test_audit_failure_rolls_back_and_stale_actor_cannot_write(self):
        with patch("apps.internal_ops.organization_services.record_audit", side_effect=RuntimeError("audit unavailable")):
            with self.assertRaises(RuntimeError):
                self.department()
        self.assertFalse(Department.objects.filter(code="iw7b-new").exists())
        InternalRole.objects.filter(pk=self.hr.role_id).update(is_active=False)
        with self.assertRaises(PermissionError):
            self.role()


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
class OrganizationConcurrencyTests(TransactionTestCase):
    def test_competing_reporting_edges_cannot_form_cycle(self):
        from .iw3_fixtures import assert_test_database
        assert_test_database()
        executive, _ = Department.objects.get_or_create(code="executive", defaults={"name": "Executive"})
        eng, _ = Department.objects.get_or_create(code="engineering", defaults={"name": "Engineering"})
        role = InternalRole.objects.create(name="Engineer", code="iw7b-race-eng", department=eng)
        admin = User.objects.create_superuser(email="iw7b-race-admin@example.invalid", password="Test1234!")
        first = staff("RACE-A", eng, role)
        second = staff("RACE-B", eng, role)
        barrier = Barrier(2)

        def worker(target, parent):
            try:
                barrier.wait(timeout=10)
                with connection.cursor() as cursor:
                    cursor.execute("SET statement_timeout = '10000ms'")
                change_reporting_manager(actor_user=admin, actor_employee=None, employee_id=target.pk,
                    manager_id=parent.pk, reason="Synthetic race", version=target.updated_at.isoformat())
                return "success"
            except EmployeeManagementError:
                return "denied"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker, first, second), pool.submit(worker, second, first)]
            self.assertEqual(sorted(f.result(timeout=20) for f in futures), ["denied", "success"])
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(sum(x is not None for x in (first.manager_id, second.manager_id)), 1)
        self.assertEqual(InternalAuditEvent.objects.filter(action="employee.manager.updated").count(), 1)
