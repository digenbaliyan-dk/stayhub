"""Django admin screens for this category. Every model gets a sensible default screen."""

from apps.core.admin import register_remaining

register_remaining("system_settings")
