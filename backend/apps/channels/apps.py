from django.apps import AppConfig


class ChannelsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.channels"
    label = "sales_channels"
    verbose_name = "9. Channels and notifications"

    def ready(self):
        from . import signals  # noqa: F401
