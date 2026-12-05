from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.notifications"

    def ready(self):
        from . import signals, event_signals  # noqa: F401
        from apps.dashboard import assignment_signals  # noqa: F401
