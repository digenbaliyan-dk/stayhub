from django.apps import AppConfig


class RoomsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.rooms"
    verbose_name = "4. Rooms and facilities"

    def ready(self):
        from . import signals  # noqa: F401
