from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from grc.models import Record

from .fields import TenantNodeField


class RecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = Record
        fields = ["id", "category", "title", "node", "created_by"]


class RecordWriteSerializer(serializers.ModelSerializer):
    # Required and not nullable: a record cannot exist without exactly one node.
    # Limited to the caller's own tenant, so another tenant's node is rejected.
    node = TenantNodeField()

    class Meta:
        model = Record
        fields = ["id", "category", "title", "node"]
        read_only_fields = ["id"]

    def create(self, validated_data):
        # Record.save() copies the tenant from the node
        return Record.objects.create(created_by=self.context["request"].user, **validated_data)

    def update(self, instance, validated_data):
        user = self.context["request"].user
        new_node = validated_data.get("node")
        if new_node is not None and new_node.pk != instance.node_id and not (user.tenant_id and user.is_super_admin):
            raise PermissionDenied("Only a tenant super admin can move a record to another node.")
        return super().update(instance, validated_data)

    def to_representation(self, instance):
        return RecordSerializer(instance).data
