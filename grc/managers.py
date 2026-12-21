from django.db import models


class TenantQuerySet(models.QuerySet):
    """
    Restricts a queryset to one tenant, and optionally to one node's subtree.

    Subclasses set `path_lookup` to the ORM lookup that reaches OrgNode.path
    from the model, e.g. "path" on OrgNode or "node__path" on Record.
    """

    path_lookup = None

    def for_user(self, user, node=None):
        # Anonymous users and users with no tenant (platform staff) see nothing
        if user is None or not user.is_authenticated or user.tenant_id is None:
            return self.none()
        return self.for_tenant(user.tenant_id, node=node)

    def for_tenant(self, tenant_id, node=None):
        qs = self.filter(tenant_id=tenant_id)
        if node is None:
            return qs
        # A node from another tenant matches nothing, so its existence is not revealed
        if node.tenant_id != tenant_id:
            return qs.none()
        # Paths end with "/", so one node's path can never prefix a sibling's
        return qs.filter(**{f"{self.path_lookup}__startswith": node.path})


class OrgNodeQuerySet(TenantQuerySet):
    path_lookup = "path"


class RecordQuerySet(TenantQuerySet):
    path_lookup = "node__path"
