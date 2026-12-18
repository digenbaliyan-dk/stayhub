"""
Base class for every StayHub screen in Django admin.

Django admin normally uses its own per-model permission ticks. StayHub instead
uses the same rules as the API (role -> module access, master edit level and
hierarchy scope), so a cluster manager sees only their cluster's rows here too.
Delete is switched off for everyone except the Django superuser: masters are
made inactive instead.
"""

from django.contrib import admin

from .scoping import can_create_model, can_edit_model, can_view, is_super, locked_fields, scope_queryset


class StayHubAdmin(admin.ModelAdmin):
    list_per_page = 50
    readonly_fields = ("created_at", "updated_at", "created_by", "updated_by")

    def _module(self):
        return getattr(self.model, "MODULE", "MASTERS")

    def get_queryset(self, request):
        return scope_queryset(super().get_queryset(request), request.user)

    def has_module_permission(self, request):
        return can_view(request.user, self._module())

    def has_view_permission(self, request, obj=None):
        return can_view(request.user, self._module())

    def has_add_permission(self, request, obj=None):
        return can_create_model(request.user, self.model)

    def has_change_permission(self, request, obj=None):
        return can_edit_model(request.user, self.model)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    def get_readonly_fields(self, request, obj=None):
        fields = [f for f in self.readonly_fields if hasattr(self.model, f)]
        fields += list(getattr(self.model, "READ_ONLY_FIELDS", ()))
        if obj is not None:  # on a new row the user fills everything; FIELD_EDIT_LEVELS guard later changes
            fields += sorted(locked_fields(request.user, self.model))
        return fields

    def save_model(self, request, obj, form, change):
        if hasattr(obj, "updated_by"):
            if not change:
                obj.created_by = request.user
            obj.updated_by = request.user
        super().save_model(request, obj, form, change)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        # Drop-downs only offer records inside the user's scope.
        field = super().formfield_for_foreignkey(db_field, request, **kwargs)
        if field is not None and not is_super(request.user):
            field.queryset = scope_queryset(field.queryset, request.user)
        return field


class MasterAdmin(StayHubAdmin):
    """Default admin for simple coded masters."""

    list_display = ("code", "name", "is_active")
    list_filter = ("is_active",)
    search_fields = ("code", "name")


def _auto_admin(model):
    names = [f.name for f in model._meta.concrete_fields]
    shown = [n for n in ("code", "name", "short_name", "property", "room_category", "level", "type",
                         "channel_type", "kind", "is_active") if n in names]
    if len(shown) < 2:
        shown = ["__str__"] + (["is_active"] if "is_active" in names else [])
    filters = [n for n in ("is_active", "level", "type", "channel_type", "kind") if n in names]
    filters += [f.name for f in model._meta.concrete_fields
                if f.is_relation and f.name in {"property", "room_category", "cluster", "role"}]
    search = [n for n in ("code", "name", "short_name") if n in names]
    if "property" in names:
        search.append("property__name")
    m2m = [f.name for f in model._meta.many_to_many]
    attrs = {"list_display": shown, "list_filter": filters, "search_fields": search, "filter_horizontal": m2m}
    return type(f"{model.__name__}Admin", (StayHubAdmin,), attrs)


def register_remaining(app_label: str) -> None:
    """Register every model of the app that has no hand-written admin yet."""
    from django.apps import apps

    for model in apps.get_app_config(app_label).get_models():
        if not admin.site.is_registered(model):
            admin.site.register(model, _auto_admin(model))
