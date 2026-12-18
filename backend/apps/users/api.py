"""Login profile, menu, and the Super-admin-only user management API."""

from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers, viewsets
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.permissions import IsSuperAdmin
from apps.core.scoping import is_super, module_access, user_level

from apps.org.models import Department, OrgUnit

from .models import ApprovalType, Module, Role, User


class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False)
    role_name = serializers.CharField(source="role.name", read_only=True)
    org_unit_name = serializers.CharField(source="org_unit.name", read_only=True)

    class Meta:
        model = User
        fields = [
            "id", "username", "password", "first_name", "last_name", "email", "mobile", "employee_id",
            "role", "role_name", "org_unit", "org_unit_name", "department", "language", "mfa_enabled",
            "govt_rate_eligible", "approval_rights", "is_staff", "is_active", "last_login", "date_joined",
        ]
        read_only_fields = ["last_login", "date_joined"]
        extra_kwargs = {"is_staff": {"label": "May open Django admin"}}

    def validate(self, attrs):
        request = self.context.get("request")
        me = request.user if request else None
        if self.instance is not None and me is not None and self.instance.pk == me.pk:
            # The Super admin must not lock themselves out.
            if attrs.get("is_active") is False:
                raise serializers.ValidationError({"is_active": "You cannot switch off your own login."})
            if "role" in attrs and (attrs["role"] is None or attrs["role"].code != "SA"):
                raise serializers.ValidationError({"role": "You cannot remove your own Super admin role."})
        if attrs.get("role") is None and not self.instance:
            raise serializers.ValidationError({"role": "Choose a role."})
        if not self.instance and not attrs.get("org_unit"):
            raise serializers.ValidationError({"org_unit": "Choose where this user works."})
        instance = User(**{k: v for k, v in attrs.items() if k not in {"password", "approval_rights"}})
        if self.instance:
            for k, v in attrs.items():
                if k not in {"password", "approval_rights"}:
                    setattr(self.instance, k, v)
            instance = self.instance
        instance.clean()
        if attrs.get("password"):
            validate_password(attrs["password"], instance)
        elif not self.instance:
            raise serializers.ValidationError({"password": "Set a first password for the new user."})
        return attrs

    def create(self, data):
        rights = data.pop("approval_rights", [])
        password = data.pop("password")
        user = User(**data)
        user.set_password(password)
        _sync_super(user)
        user.save()
        user.approval_rights.set(rights)
        return user

    def update(self, user, data):
        rights = data.pop("approval_rights", None)
        password = data.pop("password", None)
        for k, v in data.items():
            setattr(user, k, v)
        if password:
            user.set_password(password)
        _sync_super(user)
        user.save()
        if rights is not None:
            user.approval_rights.set(rights)
        return user


def _sync_super(user):
    """A user with the Super admin role is a Django superuser; nobody else is."""
    is_sa = bool(user.role_id and user.role.code == "SA")
    user.is_superuser = is_sa
    if is_sa:
        user.is_staff = True


class SetPasswordSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True)


class UserViewSet(viewsets.ModelViewSet):
    """Only the Super admin creates, edits and authenticates users."""

    queryset = User.objects.select_related("role", "org_unit").all()
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated, IsSuperAdmin]
    module = None
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    filterset_fields = ["role", "org_unit", "is_active", "govt_rate_eligible"]
    search_fields = ["username", "first_name", "last_name", "email", "mobile", "employee_id"]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def options(self, request):
        """Choices for the add / edit user form: roles, units, approval types, departments."""
        return Response({
            "roles": list(Role.objects.filter(is_active=True).values("id", "code", "name", "level", "description")),
            "org_units": list(OrgUnit.objects.filter(is_active=True).order_by("level", "name")
                              .values("id", "code", "name", "level", "path")),
            "approval_types": list(ApprovalType.objects.filter(is_active=True).values("id", "code", "name")),
            "departments": list(Department.objects.filter(is_active=True).values("id", "code", "name")),
        })

    @extend_schema(request=SetPasswordSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], serializer_class=SetPasswordSerializer)
    def set_password(self, request, pk=None):
        """The Super admin sets a new password for a user (for example when they forget it)."""
        user = self.get_object()
        s = SetPasswordSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            validate_password(s.validated_data["password"], user)
        except Exception as e:  # Django's ValidationError -> DRF's
            raise serializers.ValidationError({"password": list(getattr(e, "messages", [str(e)]))})
        user.set_password(s.validated_data["password"])
        user.save(update_fields=["password"])
        return Response({"ok": True})


@extend_schema(responses=OpenApiTypes.OBJECT)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me(request):
    """Who am I, what is my level and scope, and which menu items do I get."""
    user = request.user
    menu = []
    for m in Module.objects.filter(is_active=True).order_by("display_order"):
        access = module_access(user, m.code)
        if access != "NONE":
            menu.append({"code": m.code, "name": m.name, "icon": m.icon, "route": m.route, "access": access})
    unit = user.org_unit
    return Response(
        {
            "id": user.id,
            "username": user.username,
            "name": user.get_full_name() or user.username,
            "role": {"code": user.role.code, "name": user.role.name} if user.role_id else
                    ({"code": "SA", "name": "Super admin"} if user.is_superuser else None),
            "level": user_level(user),
            "is_super_admin": is_super(user),
            "org_unit": {"id": unit.id, "name": unit.name, "path": unit.path, "level": unit.level} if unit else None,
            "govt_rate_eligible": user.govt_rate_eligible,
            "approval_rights": list(user.approval_rights.values_list("code", flat=True)),
            "menu": menu,
        }
    )
