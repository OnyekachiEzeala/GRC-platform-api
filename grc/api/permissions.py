from rest_framework.permissions import SAFE_METHODS, BasePermission


def _is_tenant_admin(user):
    return bool(user and user.is_authenticated and user.tenant_id and user.is_super_admin)


class IsTenantAdmin(BasePermission):
    """Only a tenant's super admin may edit its tree."""

    def has_permission(self, request, view):
        return _is_tenant_admin(request.user)


class IsTenantAdminOrReadOnly(BasePermission):
    """Any logged-in user may read; only the tenant's super admin may write."""

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        if request.method in SAFE_METHODS:
            return True
        return _is_tenant_admin(request.user)


class IsTenantMemberOrReadOnly(BasePermission):
    """Any logged-in user may read. Any user who belongs to a tenant may write."""

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if request.method in SAFE_METHODS:
            return True
        return user.tenant_id is not None


class IsRecordOwnerOrTenantAdmin(BasePermission):
    """Object-level rule: records are edited by the person who created them, or by a tenant super admin."""

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True
        user = request.user
        return _is_tenant_admin(user) or (obj.created_by_id is not None and obj.created_by_id == user.id)


class CanCreateUsers(BasePermission):
    """Tenant super admins (for their own tenant) and platform superusers."""

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and (user.is_superuser or _is_tenant_admin(user)))
