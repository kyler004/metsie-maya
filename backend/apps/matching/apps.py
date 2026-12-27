from django.apps import AppConfig


class MatchingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.matching"
    verbose_name = "Geo & ABO/Rh Matching Engine"

    def ready(self) -> None:
        import apps.matching.receivers  # noqa: F401
        import apps.matching.tasks  # noqa: F401
