"""Single authorized facade for the completed reporting domains."""
from django.core.exceptions import PermissionDenied, ValidationError
from .permissions import authorize_report


def preview(actor, report_key, period=None, *, currency=""):
    current, definition = authorize_report(actor, report_key)
    if definition.domain in ("executive", "growth"):
        if currency != "":
            raise ValidationError("Invalid reporting currency.")
        from .business import preview as business_preview
        return business_preview(current, report_key, period)
    if definition.domain in ("financial", "infrastructure"):
        from .finance_resources import preview as finance_preview
        return finance_preview(current, report_key, period, currency=currency)
    if definition.domain in ("operations", "governance"):
        if currency != "":
            raise ValidationError("Invalid reporting currency.")
        from .operations import preview as operations_preview
        return operations_preview(current, report_key, period)
    raise PermissionDenied
