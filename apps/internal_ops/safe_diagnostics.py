"""Allowlisted display labels; arbitrary diagnostic strings never leave this layer."""
LABELS = {
    "platform.database": ("Database connectivity", "Database"),
    "platform.celery_broker": ("Celery/Redis connectivity", "Celery broker"),
    "platform.gallery_storage": ("Gallery storage connectivity", "Gallery storage"),
    "platform.email_config": ("Email delivery configuration", "Email"),
    "support.backlog": ("Support ticket backlog", "Support"),
    "support.overdue": ("Overdue support tickets", "Support"),
    "support.urgent_unassigned": ("Urgent unassigned tickets", "Support"),
}
COUNTS = {"support.backlog": "active_ticket_count", "support.overdue": "overdue_ticket_count",
          "support.urgent_unassigned": "urgent_unassigned_count"}


def project_alert(alert):
    from .monitoring_contracts import registry
    contracts = {c.key: (c.label, c.component) for c in registry()}
    title, component = LABELS.get(alert.key, contracts.get(alert.key, ("Operational alert", "Operations")))
    metadata = alert.metadata if isinstance(alert.metadata, dict) else {}
    count = metadata.get(COUNTS.get(alert.key))
    message = ("Review the current operational condition." if alert.status != "resolved"
               else "This operational condition has been resolved.")
    if type(count) is int and 0 <= count <= 2**63 - 1:
        message = f"{count:,} affected tickets. " + message
    return {"pk": alert.pk, "status": alert.status, "severity": alert.severity,
            "status_label": alert.get_status_display(), "severity_label": alert.get_severity_display(),
            "title": title, "component": component, "message": message,
            "first_seen_at": alert.first_seen_at, "last_seen_at": alert.last_seen_at,
            "can_manage": alert.can_manage}
