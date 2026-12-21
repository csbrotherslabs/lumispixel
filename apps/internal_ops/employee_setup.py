"""Purpose-bound employee setup links, distinct from general recovery."""
import hashlib

from django.contrib.auth import get_user_model, views as auth_views
from django.core import signing
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from apps.accounts.recovery import password_reset_state
from apps.notifications.models import EmailDelivery, EmailSupersession
from .access import eligible_employee
from .models import EmployeeProfile

SALT = "lumispixel.employee-setup.v1"
MAX_AGE = 24 * 60 * 60


def _state(employee):
    values = (employee.pk, employee.user_id, password_reset_state(employee.user),
              employee.status, employee.updated_at.isoformat(), employee.role_id,
              employee.role.updated_at.isoformat(), employee.department_id,
              employee.department.updated_at.isoformat())
    return salted_hmac(SALT + ".state", repr(values), algorithm="sha256").hexdigest()


def make_setup_token(employee, event_key):
    if not eligible_employee(employee) or employee.user.has_usable_password():
        raise ValueError("Employee is not eligible for password setup.")
    return signing.dumps({"event": event_key, "state": _state(employee)}, salt=SALT)


class EmployeeSetupTokenGenerator:
    def check_token(self, user, token):
        if user is None or user.has_usable_password() or not token:
            return False
        try:
            payload = signing.loads(token, salt=SALT, max_age=MAX_AGE)
        except (signing.BadSignature, TypeError, ValueError):
            return False
        if not isinstance(payload, dict) or not isinstance(payload.get("event"), str) or not isinstance(payload.get("state"), str):
            return False
        employee = EmployeeProfile.objects.select_related("user", "role", "department").filter(user_id=user.pk).first()
        if not eligible_employee(employee) or employee.user.has_usable_password():
            return False
        if not constant_time_compare(payload["state"], _state(employee)):
            return False
        scope = hashlib.sha256(f"employee.invite:{employee.pk}".encode()).hexdigest()
        pointer = EmailSupersession.objects.select_related("current").filter(scope=scope).first()
        delivery = pointer.current if pointer else None
        return bool(delivery and delivery.supersession_scope == scope
                    and delivery.lifecycle_kind == "employee.invite"
                    and delivery.event_key == payload["event"]
                    and delivery.expires_at and delivery.expires_at > timezone.now()
                    and delivery.status in (EmailDelivery.Status.SENDING, EmailDelivery.Status.SENT,
                                            EmailDelivery.Status.UNCERTAIN)
                    and [email.casefold() for email in delivery.recipients] == [employee.user.email.casefold()])


class EmployeeSetupConfirmView(auth_views.PasswordResetConfirmView):
    token_generator = EmployeeSetupTokenGenerator()
    extra_context = {"employee_setup": True}

    def dispatch(self, request, *args, **kwargs):
        if request.method == "POST":
            with transaction.atomic():
                from .employee_services import _lock_provisioning
                _lock_provisioning()
                return super().dispatch(request, *args, **kwargs)
        return super().dispatch(request, *args, **kwargs)

    def get_user(self, uidb64):
        user = super().get_user(uidb64)
        if user is None or self.request.method != "POST":
            return user
        # Employee then user, consistent with workspace personnel mutations.
        employee = EmployeeProfile.objects.select_for_update().filter(user_id=user.pk).order_by("pk").first()
        if employee is None:
            return None
        return get_user_model().objects.select_for_update().filter(pk=user.pk).first()

    def form_valid(self, form):
        response = super().form_valid(form)
        # Django has validated the current purpose-bound token and saved the password.
        employee = EmployeeProfile.objects.get(user_id=self.user.pk)
        employee.password_setup_completed_at = timezone.now()
        employee.save(update_fields=["password_setup_completed_at"])
        from .governance import record_audit
        record_audit(actor=employee, category="employee", action="employee.password_setup.completed",
                     target_type="employee_profile", target_id=employee.employee_id,
                     summary="Employee completed secure password setup")
        return response
