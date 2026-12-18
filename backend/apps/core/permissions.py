from rest_framework.permissions import SAFE_METHODS, BasePermission

from .scoping import can_create_model, can_edit_model, can_view, is_super


class ModulePermission(BasePermission):
    """
    Checks the user's role against the module the endpoint belongs to.

    A view says which module it belongs to with ``module = "RATES"``; if it
    does not, the module comes from its model's ``MODULE`` attribute.
    Views that need no module check set ``module = None``.
    """

    message = "Your role does not allow this action."

    def has_permission(self, request, view) -> bool:
        user = request.user
        if not (user and user.is_authenticated):
            return False
        model = getattr(getattr(view, "queryset", None), "model", None)
        module = getattr(view, "module", getattr(model, "MODULE", None))
        if module is None:
            return True
        if request.method in SAFE_METHODS:
            return can_view(user, module)
        if model is None:
            return is_super(user)
        if request.method == "POST":
            return can_create_model(user, model)
        return can_edit_model(user, model)


class IsSuperAdmin(BasePermission):
    message = "Only the Super admin can do this."

    def has_permission(self, request, view) -> bool:
        return is_super(request.user)
