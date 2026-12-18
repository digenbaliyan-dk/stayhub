"""
API scaffolding: one REST endpoint per master, generated automatically.

``register_app_masters(router, "rooms")`` finds every master model in the
``rooms`` app and adds list / create / read / update endpoints for it at
``/api/masters/rooms/<model-name>/``. Each endpoint is already:

* limited to the rows the user may see (hierarchy scope),
* checked against the user's role for the model's module,
* searchable (``?search=``), filterable by its foreign keys and flags,
  and sortable (``?ordering=name``).

Masters are never deleted through the API; set ``is_active`` to false.
When a screen needs special behaviour, write a normal ViewSet for it and
register it before calling this helper.
"""

from __future__ import annotations

from django.apps import apps
from django.db import models, transaction
from rest_framework import serializers, viewsets
from rest_framework.exceptions import PermissionDenied

from .models import ActiveModel
from .scoping import locked_fields, scope_queryset

AUDIT_FIELDS = ("created_at", "updated_at", "created_by", "updated_by")


class ScopedModelViewSet(viewsets.ModelViewSet):
    """ModelViewSet that applies hierarchy scope and fills audit fields."""

    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    def _check_in_scope(self, obj):
        model = type(obj)
        if not scope_queryset(model.objects.filter(pk=obj.pk), self.request.user).exists():
            raise PermissionDenied("That record is outside your part of the organisation.")

    def _check_locked_fields(self, serializer):
        """Refuse changes to fields that need a higher level (model's FIELD_EDIT_LEVELS)."""
        locked = locked_fields(self.request.user, serializer.Meta.model)
        instance = serializer.instance
        changed = [
            f for f in locked & set(serializer.validated_data)
            if instance is None or getattr(instance, f) != serializer.validated_data[f]
        ]
        if changed:
            raise PermissionDenied(
                f"Your level may not change: {', '.join(sorted(changed))}. Ask head office."
            )

    @transaction.atomic
    def perform_create(self, serializer):
        self._check_locked_fields(serializer)
        user = self.request.user
        extra = {}
        if hasattr(serializer.Meta.model, "created_by"):
            extra = {"created_by": user, "updated_by": user}
        obj = serializer.save(**extra)
        self._check_in_scope(obj)

    @transaction.atomic
    def perform_update(self, serializer):
        self._check_locked_fields(serializer)
        extra = {"updated_by": self.request.user} if hasattr(serializer.Meta.model, "updated_by") else {}
        obj = serializer.save(**extra)
        self._check_in_scope(obj)


def _serializer_for(model):
    read_only = AUDIT_FIELDS + tuple(getattr(model, "READ_ONLY_FIELDS", ()))
    meta = type("Meta", (), {"model": model, "fields": "__all__", "read_only_fields": read_only})
    attrs = {"Meta": meta, "label": serializers.CharField(source="__str__", read_only=True)}
    # For every link to another table, also send its readable name, e.g. "property_name": "TRH Almora".
    for f in model._meta.concrete_fields:
        if f.is_relation and f.name not in AUDIT_FIELDS:
            attrs[f"{f.name}_name"] = serializers.StringRelatedField(source=f.name, read_only=True)
    return type(f"{model.__name__}Serializer", (serializers.ModelSerializer,), attrs)


def _filter_fields(model) -> list[str]:
    out = []
    for f in model._meta.get_fields():
        if f.auto_created and not f.concrete:
            continue
        if isinstance(f, (models.ForeignKey, models.BooleanField)) and f.name not in AUDIT_FIELDS:
            out.append(f.name)
        elif f.name in {"code", "level", "type", "status", "channel_type", "mode"}:
            out.append(f.name)
    return out


def _search_fields(model) -> list[str]:
    names = {f.name for f in model._meta.concrete_fields}
    return [n for n in ("code", "name", "short_name", "room_no", "email", "mobile") if n in names]


def viewset_for(model):
    return type(
        f"{model.__name__}ViewSet",
        (ScopedModelViewSet,),
        {
            "queryset": model.objects.all().order_by(*(model._meta.ordering or ["pk"])),
            "serializer_class": _serializer_for(model),
            "filterset_fields": _filter_fields(model),
            "search_fields": _search_fields(model),
            "ordering_fields": "__all__",
        },
    )


def _title(s: str) -> str:
    return s[:1].upper() + s[1:]


def register_app_masters(router, app_label: str, skip: tuple[str, ...] = ()) -> list[dict]:
    """Register every master of ``app_label``; returns a catalogue for the UI."""
    catalogue = []
    for model in apps.get_app_config(app_label).get_models():
        if not issubclass(model, ActiveModel) or model.__name__ in skip:
            continue
        slug = model._meta.model_name
        prefix = f"masters/{app_label}/{slug}"
        router.register(prefix, viewset_for(model), basename=f"{app_label}-{slug}")
        catalogue.append(
            {
                "app": app_label,
                "category": apps.get_app_config(app_label).verbose_name,
                "model": model.__name__,
                "name": _title(str(model._meta.verbose_name_plural)),
                "endpoint": f"/api/{prefix}/",
                "module": getattr(model, "MODULE", "MASTERS"),
                "edit_level": int(getattr(model, "EDIT_LEVEL", 1)),
                "scope": "per unit" if getattr(model, "SCOPE_PATH", None) else "global",
            }
        )
    return catalogue
