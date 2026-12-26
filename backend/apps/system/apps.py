from django.apps import AppConfig


class SystemConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.system"
    label = "system_settings"
    verbose_name = "10. System settings"

    def ready(self):
        from . import activity  # noqa: F401  listens to every save
