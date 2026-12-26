from django.apps import AppConfig


class UsersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.users"
    verbose_name = "3. Users, roles and approvals"

    def ready(self):
        from . import security  # noqa: F401  counts wrong passwords
