from rest_framework import serializers

from grc.models import OrgNode


class TenantNodeField(serializers.PrimaryKeyRelatedField):
    """A node reference that can only point at the caller's own tenant."""

    def get_queryset(self):
        return OrgNode.objects.for_user(self.context["request"].user)
