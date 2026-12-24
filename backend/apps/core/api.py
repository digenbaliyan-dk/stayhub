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

from copy import copy

from django.apps import apps
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, models, transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.validators import UniqueTogetherValidator

from .models import ActiveModel
from .scoping import can_create_model, can_edit_model, locked_fields, scope_queryset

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


class MasterSerializer(serializers.ModelSerializer):
    """Checks a master the way Django admin does, and says in plain words what is wrong."""

    def get_validators(self):
        validators = super().get_validators()
        for v in validators:
            if isinstance(v, UniqueTogetherValidator):
                names = [str(self.Meta.model._meta.get_field(f).verbose_name) for f in v.fields]
                v.message = f"There is already a row with the same {' and '.join([', '.join(names[:-1]), names[-1]])}."
        return validators

    def validate(self, attrs):
        for start, end in (("valid_from", "valid_to"), ("start_date", "end_date")):
            first = attrs.get(start, getattr(self.instance, start, None))
            last = attrs.get(end, getattr(self.instance, end, None))
            if first and last and last < first:
                raise serializers.ValidationError({end: "The end date is before the start date."})
        many = {f.name for f in self.Meta.model._meta.many_to_many}
        obj = copy(self.instance) if self.instance else self.Meta.model()
        for name, value in attrs.items():
            if name not in many:
                setattr(obj, name, value)
        try:
            obj.clean()
        except DjangoValidationError as e:
            raise serializers.ValidationError(serializers.as_serializer_error(e)) from e
        return attrs


def _serializer_for(model):
    read_only = AUDIT_FIELDS + tuple(getattr(model, "READ_ONLY_FIELDS", ()))
    meta = type("Meta", (), {"model": model, "fields": "__all__", "read_only_fields": read_only})
    attrs = {"Meta": meta, "label": serializers.CharField(source="__str__", read_only=True)}
    # For every link to another table, also send its readable name, e.g. "property_name": "TRH Almora".
    for f in model._meta.concrete_fields:
        if f.is_relation and f.name not in AUDIT_FIELDS:
            attrs[f"{f.name}_name"] = serializers.StringRelatedField(source=f.name, read_only=True)
    return type(f"{model.__name__}Serializer", (MasterSerializer,), attrs)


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


# Codes and setting keys are used by StayHub's own rules, so they stay as they were first saved.
FIXED_FIELDS = {"code", "key"}
LAST_FIELDS = ["is_active", "valid_from", "valid_to"]
MAX_OPTIONS = 1000


def _field_type(f) -> str:
    if f.many_to_many:
        return "links"
    if f.is_relation:
        return "link"
    if f.choices:
        return "choice"
    for kind, name in ((models.BooleanField, "bool"), (models.FileField, "file"), (models.JSONField, "json"),
                       (models.DateField, "date"), (models.TimeField, "time"), (models.DecimalField, "decimal"),
                       (models.IntegerField, "integer"), (models.TextField, "textarea"), (models.EmailField, "email")):
        if isinstance(f, kind):
            return name
    return "text"


def _default(f):
    if f.many_to_many:
        return []
    value = f.get_default() if f.has_default() else None
    return value if value is None or isinstance(value, (bool, int, str, list, dict)) else str(value)


def _mark_used(model, field, options) -> None:
    """A link or choice that only one row may have: mark the ones another row holds."""
    if field.unique and not field.many_to_many:
        used = set(model.objects.values_list(field.attname, flat=True))
        for o in options:
            o["used"] = o["id"] in used


def form_fields(model, user) -> list[dict]:
    """What the Masters screen needs to draw an entry form for this master."""
    skip = {"id", *AUDIT_FIELDS, *getattr(model, "READ_ONLY_FIELDS", ())}
    fields = [f for f in (*model._meta.concrete_fields, *model._meta.many_to_many) if f.editable and f.name not in skip]
    first = [f for n in ("code", "name", "name_hi") for f in fields if f.name == n]
    last = [f for n in LAST_FIELDS for f in fields if f.name == n]
    locked = locked_fields(user, model)
    out = []
    for f in [*first, *(f for f in fields if f not in first and f not in last), *last]:
        row = {
            "name": f.name, "label": _title(str(f.verbose_name)), "type": _field_type(f), "help": str(f.help_text),
            "required": not (f.blank or f.null or f.has_default()), "nullable": f.null, "default": _default(f),
            "max_length": getattr(f, "max_length", None), "locked": f.name in locked, "fixed": f.name in FIXED_FIELDS,
        }
        if row["type"] == "decimal":
            row["decimals"] = f.decimal_places
        if row["type"] == "integer":
            row["min"] = 0 if f.get_internal_type().startswith("Positive") else None
        if row["type"] == "choice":
            row["options"] = [{"id": k, "label": str(v)} for k, v in f.choices if k not in ("", None)]
        elif row["type"] in ("link", "links"):
            rows = scope_queryset(f.related_model.objects.complex_filter(f.get_limit_choices_to()), user)
            if any(x.name == "is_active" for x in f.related_model._meta.concrete_fields):
                rows = rows.filter(is_active=True)
            # select_related(): the names often include the guest house, which is another table.
            row["options"] = [{"id": x.pk, "label": str(x)} for x in rows.select_related()[:MAX_OPTIONS]]
        if "options" in row:
            _mark_used(model, f, row["options"])
        out.append(row)
    return out


def _room_for_more(model, fields) -> bool:
    """False when there is one row for the whole system, or each of its fixed kinds has its row."""
    if getattr(model, "ONE_ROW", False):
        return not model.objects.exists()
    return not any(f["type"] == "choice" and all(o.get("used") for o in f["options"]) for f in fields)


class MasterViewSet(ScopedModelViewSet):
    """Every master endpoint. ``form/`` describes its fields for the entry form."""

    def _save(self, save, serializer):
        try:
            save(serializer)
        except IntegrityError as e:
            raise serializers.ValidationError({"detail": "This is the same as a row that is already there."}) from e

    def perform_create(self, serializer):
        self._save(super().perform_create, serializer)

    def perform_update(self, serializer):
        self._save(super().perform_update, serializer)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, url_path="form", filter_backends=[], pagination_class=None)
    def form(self, request):
        model = self.queryset.model
        fields = form_fields(model, request.user)
        return Response({
            "name": _title(str(model._meta.verbose_name)),
            "can_add": can_create_model(request.user, model) and _room_for_more(model, fields),
            "can_edit": can_edit_model(request.user, model),
            "searchable": bool(self.search_fields), "fields": fields,
        })


def viewset_for(model):
    return type(
        f"{model.__name__}ViewSet",
        (MasterViewSet,),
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
