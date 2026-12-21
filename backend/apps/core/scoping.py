"""
The five-level access rules in one place.

Two questions are answered here, for the API and for Django admin alike:

1. Which rows may this user see?  (``scope_queryset``)
   A user is attached to one org unit. They see rows in that unit and every
   unit below it. The org unit ``path`` looks like ``uk.kmvn.nainital.sukhatal``,
   so "below me" means "path equals mine, or starts with mine plus a dot".

2. What may this user do in a module?  (``module_access`` / ``can_edit_model``)
   The user's role gives Full, View only or No access per module. A Super admin
   can grant a per-user override. Editing a master also needs the user's level
   to be at or above the master's ``EDIT_LEVEL``.
"""

from __future__ import annotations

from django.db.models import Q, QuerySet
from django.utils import timezone

FULL, VIEW, NONE = "FULL", "VIEW", "NONE"
_RANK = {NONE: 0, VIEW: 1, FULL: 2}


def is_super(user) -> bool:
    return bool(user and user.is_authenticated and (user.is_superuser or getattr(user, "role_code", None) == "SA"))


def user_level(user) -> int:
    if is_super(user):
        return 1
    role = getattr(user, "role", None)
    return role.level if role else 5


def user_path(user) -> str | None:
    unit = getattr(user, "org_unit", None)
    return unit.path if unit else None


def scope_queryset(qs: QuerySet, user) -> QuerySet:
    """Filter ``qs`` to the part of the hierarchy the user may see."""
    path_field = getattr(qs.model, "SCOPE_PATH", None)
    if not path_field or is_super(user):
        return qs
    path = user_path(user)
    if not path:
        return qs.none()
    return qs.filter(Q(**{path_field: path}) | Q(**{f"{path_field}__startswith": f"{path}."}))


def _permission_map(user) -> dict[str, str]:
    """Module code -> access for this user, cached on the user object per request."""
    cached = getattr(user, "_stayhub_perms", None)
    if cached is not None:
        return cached
    perms: dict[str, str] = {}
    role = getattr(user, "role", None)
    if role:
        for rp in role.permissions.select_related("module"):
            perms[rp.module.code] = rp.access
    today = timezone.localdate()
    for ov in user.permission_overrides.select_related("module").filter(is_active=True):
        if ov.valid_to and ov.valid_to < today:
            continue
        perms[ov.module.code] = ov.access
    user._stayhub_perms = perms
    return perms


def module_access(user, module: str) -> str:
    if not (user and user.is_authenticated):
        return NONE
    if is_super(user):
        return FULL
    return _permission_map(user).get(module, NONE)


def can_view(user, module: str) -> bool:
    return _RANK[module_access(user, module)] >= _RANK[VIEW]


def can_edit_model(user, model) -> bool:
    if is_super(user):
        return True
    if getattr(model, "SUPER_ONLY", False):  # e.g. govt room quotas: only the Super admin sets them
        return False
    module = getattr(model, "MODULE", "MASTERS")
    edit_level = getattr(model, "EDIT_LEVEL", 1)
    return module_access(user, module) == FULL and user_level(user) <= edit_level


def can_create_model(user, model) -> bool:
    """Adding rows may need a higher level than editing them (e.g. only head office adds a guest house)."""
    if not can_edit_model(user, model):
        return False
    create_level = getattr(model, "CREATE_LEVEL", None)
    return create_level is None or is_super(user) or user_level(user) <= create_level


def locked_fields(user, model) -> set[str]:
    """
    Fields of ``model`` this user may not change, even when they may edit the row.

    A model lists them in ``FIELD_EDIT_LEVELS``, for example a property manager
    (L4) may edit their guest house's phone number but only head office (L2)
    may rename it or move it to another cluster.
    """
    if is_super(user):
        return set()
    level = user_level(user)
    return {f for f, need in getattr(model, "FIELD_EDIT_LEVELS", {}).items() if level > need}
