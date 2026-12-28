from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.notifications"
    verbose_name = "Notifications & Adapters"

    def ready(self) -> None:
        import apps.notifications.receivers  # noqa: F401
        import apps.notifications.tasks  # noqa: F401
