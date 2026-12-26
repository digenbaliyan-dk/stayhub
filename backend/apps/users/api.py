"""Login profile, menu, and the Super-admin-only user management API."""

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers, viewsets
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from apps.core.permissions import IsSuperAdmin
from apps.core.scoping import is_super, module_access, user_level

from apps.org.models import Department, OrgUnit

from apps.system.activity import SIGN_IN, record

from .models import Access, ApprovalType, Module, Role, RolePermission, User, UserPermissionOverride, check_right
from .security import LOCK_MINUTES, SHORTEST, is_locked, new_password, password_due, policy


class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False)
    role_name = serializers.CharField(source="role.name", read_only=True)
    org_unit_name = serializers.CharField(source="org_unit.name", read_only=True)
    is_locked = serializers.SerializerMethodField(help_text="Locked for some minutes after too many wrong passwords.")
    own_rights = serializers.SerializerMethodField(help_text="Pages where this user's access differs from the role's.")

    class Meta:
        model = User
        fields = [
            "id", "username", "password", "first_name", "last_name", "email", "mobile", "employee_id",
            "role", "role_name", "org_unit", "org_unit_name", "department", "language", "mfa_enabled",
            "govt_rate_eligible", "approval_rights", "is_staff", "is_active", "last_login", "date_joined",
            "is_locked", "must_change_password", "own_rights",
        ]
        read_only_fields = ["last_login", "date_joined", "must_change_password"]
        extra_kwargs = {"is_staff": {"label": "May open Django admin"}}

    def get_is_locked(self, user) -> bool:
        return is_locked(user)

    def get_own_rights(self, user) -> list[dict]:
        return [{"module": o.module_id, "access": o.access, "valid_to": o.valid_to, "reason": o.reason}
                for o in user.permission_overrides.all() if o.is_active]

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
        user.must_change_password = True  # the Super admin knows this one
        _sync_super(user)
        user.save()
        user.approval_rights.set(rights)
        return user

    def update(self, user, data):
        rights = data.pop("approval_rights", None)
        password = data.pop("password", None)
        for k, v in data.items():
            setattr(user, k, v)
        _sync_super(user)
        user.save()
        if password:
            self._new_password(user, password)
        if rights is not None:
            user.approval_rights.set(rights)
        return user


    def _new_password(self, user, password):
        new_password(user, password, by_admin=user.pk != self.context["request"].user.pk)


def _sync_super(user):
    """A user with the Super admin role is a Django superuser; nobody else is."""
    is_sa = bool(user.role_id and user.role.code == "SA")
    user.is_superuser = is_sa
    if is_sa:
        user.is_staff = True


class SetPasswordSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True)


class ChangePasswordSerializer(serializers.Serializer):
    old = serializers.CharField(write_only=True)
    new = serializers.CharField(write_only=True)


class OwnRightSerializer(serializers.Serializer):
    module = serializers.PrimaryKeyRelatedField(queryset=Module.objects.filter(is_active=True))
    access = serializers.ChoiceField(choices=Access.choices)
    valid_to = serializers.DateField(allow_null=True, default=None)


class OwnRightsSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=200, allow_blank=True, default="")
    rights = OwnRightSerializer(many=True)


def check_password_rules(raw, user, field="password"):
    try:
        validate_password(raw, user)
    except DjangoValidationError as e:
        raise serializers.ValidationError({field: list(e.messages)}) from e


class UserViewSet(viewsets.ModelViewSet):
    """Only the Super admin creates, edits and authenticates users."""

    queryset = User.objects.select_related("role", "org_unit").prefetch_related("permission_overrides", "approval_rights")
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
            "modules": list(Module.objects.filter(is_active=True).order_by("display_order").values("id", "code", "name")),
            "role_rights": [{"role": r, "module": m, "access": a} for r, m, a in
                            RolePermission.objects.values_list("role", "module", "access")],
            "min_length": max(SHORTEST, policy().min_length),
            "departments": list(Department.objects.filter(is_active=True).values("id", "code", "name")),
        })

    @extend_schema(request=SetPasswordSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], serializer_class=SetPasswordSerializer)
    def set_password(self, request, pk=None):
        """The Super admin sets a new password for a user (for example when they forget it)."""
        user = self.get_object()
        s = SetPasswordSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        check_password_rules(s.validated_data["password"], user)
        new_password(user, s.validated_data["password"], by_admin=user.pk != request.user.pk)
        return Response({"ok": True})

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    def unlock(self, request, pk=None):
        """Let a user who typed too many wrong passwords try again at once."""
        user = self.get_object()
        user.failed_logins, user.locked_until = 0, None
        user.save(update_fields=["failed_logins", "locked_until"])
        record(f"{user.get_full_name() or user.username} ({user.username}) unlocked", SIGN_IN)
        return Response({"ok": True})

    @extend_schema(request=OwnRightsSerializer, responses=UserSerializer)
    @action(detail=True, methods=["put"], url_path="own-rights", serializer_class=OwnRightsSerializer)
    @transaction.atomic
    def own_rights(self, request, pk=None):
        """Pages where this one user may do more or less than the role. The list replaces the one before."""
        user = self.get_object()
        s = OwnRightsSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if user.role_code == "SA" or user.is_superuser:
            raise serializers.ValidationError({"detail": "The Super admin always has full access."})
        reason = s.validated_data["reason"].strip()
        want = {r["module"]: r for r in s.validated_data["rights"]}
        for module, new in want.items():
            try:
                check_right(module.code, new["access"])
            except DjangoValidationError as e:
                raise serializers.ValidationError({"detail": e.messages}) from e
        if want and not reason:
            raise serializers.ValidationError({"reason": "Write why this user's rights differ from the role."})
        for row in user.permission_overrides.filter(is_active=True).select_related("module"):
            new = want.pop(row.module, None)
            if new and (row.access, row.valid_to, row.reason) == (new["access"], new["valid_to"], reason):
                continue
            if new:
                row.access, row.valid_to, row.reason = new["access"], new["valid_to"], reason
            else:
                row.is_active = False
            row.updated_by = request.user
            row.save()
        for module, new in want.items():
            row = UserPermissionOverride(user=user, module=module, access=new["access"], valid_to=new["valid_to"],
                                         reason=reason, created_by=request.user, updated_by=request.user)
            row.save()
        return Response(UserSerializer(self.get_queryset().get(pk=user.pk), context=self.get_serializer_context()).data)


class SignInSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        try:
            return super().validate(attrs)
        except AuthenticationFailed:
            user = User.objects.filter(username=attrs[self.username_field], is_active=True).first()
            if user and is_locked(user):
                raise AuthenticationFailed(f"Too many wrong passwords. Try again in {LOCK_MINUTES} minutes, or ask the "
                                           "Super admin to unlock your login.", code="locked") from None
            raise


class SignInView(TokenObtainPairView):
    """Username and password in, access and refresh tokens out."""

    serializer_class = SignInSerializer

    def post(self, request, *args, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        record("Signed in", SIGN_IN, user=s.user)
        return Response(s.validated_data)


@extend_schema(request=ChangePasswordSerializer, responses=OpenApiTypes.OBJECT)
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def change_password(request):
    """A user sets a new password. Every other place where they are signed in is signed out; new tokens come back."""
    user = request.user
    s = ChangePasswordSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    if not user.check_password(s.validated_data["old"]):
        raise serializers.ValidationError({"detail": "The present password is not correct."})
    if s.validated_data["old"] == s.validated_data["new"]:
        raise serializers.ValidationError({"detail": "Choose a password different from the present one."})
    check_password_rules(s.validated_data["new"], user, "detail")
    new_password(user, s.validated_data["new"], by_admin=False)
    refresh = RefreshToken.for_user(user)
    return Response({"access": str(refresh.access_token), "refresh": str(refresh)})


@extend_schema(responses=OpenApiTypes.OBJECT)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me(request):
    """Who am I, what is my level and scope, and which menu items do I get."""
    user = request.user
    rules = policy()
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
            "password_due": password_due(user, rules),
            "min_length": max(SHORTEST, rules.min_length),
            "idle_minutes": rules.idle_timeout_minutes,
        }
    )
