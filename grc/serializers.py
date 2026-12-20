from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from .models import NodeType, OrgNode, Record, Tenant, User


class OrgNodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrgNode
        fields = ["id", "name", "type", "parent"]


class OrgNodeTreeSerializer(OrgNodeSerializer):
    """Documentation only: the shape build_tree() returns."""

    children = serializers.ListField(child=serializers.DictField(),
                                     help_text="Child nodes, same shape, nested as deep as needed")

    class Meta(OrgNodeSerializer.Meta):
        fields = OrgNodeSerializer.Meta.fields + ["children"]


def build_tree(nodes, root_id):
    """
    Turn a flat list of nodes into one nested dict.

    `nodes` are ordered by path, so every parent comes before its
    children and a single pass is enough (no extra queries, no recursion).
    """
    by_id = {}
    root = None
    for node in nodes:
        item = {**OrgNodeSerializer(node).data, "children": []}
        by_id[node.id] = item
        if node.id == root_id:
            root = item
        else:
            by_id[node.parent_id]["children"].append(item)
    for item in by_id.values():
        item["children"].sort(key=lambda c: c["name"])
    return root


class MoveSerializer(serializers.Serializer):
    new_parent = serializers.UUIDField()


class TenantNodeField(serializers.PrimaryKeyRelatedField):
    """A node reference that can only point at the caller's own tenant."""

    def get_queryset(self):
        return OrgNode.objects.for_user(self.context["request"].user)


class OrgNodeCreateSerializer(serializers.ModelSerializer):
    parent = TenantNodeField(required=False, allow_null=True,
                             help_text="Leave empty only when creating the holding")

    class Meta:
        model = OrgNode
        fields = ["id", "name", "type", "parent"]
        read_only_fields = ["id"]

    def validate(self, attrs):
        tenant = self.context["request"].user.tenant
        if attrs["type"] == NodeType.HOLDING and OrgNode.objects.filter(
                tenant=tenant, type=NodeType.HOLDING).exists():
            raise serializers.ValidationError("This tenant already has a holding.")
        return attrs

    def create(self, validated_data):
        # The tenant always comes from the logged-in user, never from the request body
        node = OrgNode(tenant=self.context["request"].user.tenant, **validated_data)
        try:
            node.save()  # runs the parent-type and same-tenant rules
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"detail": exc.messages})
        return node

    def to_representation(self, instance):
        return OrgNodeSerializer(instance).data


class OrgNodeRenameSerializer(serializers.ModelSerializer):
    """Editing only changes the name. Restructuring goes through the move endpoint."""

    class Meta:
        model = OrgNode
        fields = ["name"]

    def to_representation(self, instance):
        return OrgNodeSerializer(instance).data


class UserCreateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, style={"input_type": "password"})
    tenant = serializers.PrimaryKeyRelatedField(
        queryset=Tenant.objects.all(), required=False,
        help_text="Tenant admins: omit (it is always your own tenant). Platform superusers: required.")

    class Meta:
        model = User
        fields = ["id", "username", "email", "password", "tenant", "is_super_admin"]
        read_only_fields = ["id"]

    def validate_password(self, value):
        validate_password(value)
        return value

    def validate(self, attrs):
        creator = self.context["request"].user
        if creator.tenant_id:
            tenant = attrs.get("tenant")
            if tenant is not None and tenant.pk != creator.tenant_id:
                raise serializers.ValidationError({"tenant": "You can only create users in your own tenant."})
            attrs["tenant"] = creator.tenant
        elif "tenant" not in attrs:
            raise serializers.ValidationError({"tenant": "This field is required."})
        return attrs

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class TenantSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Tenant
        fields = ["id", "name"]


class MeSerializer(serializers.ModelSerializer):
    tenant = TenantSummarySerializer(read_only=True)
    role = serializers.SerializerMethodField()
    can_edit_tree = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name",
                  "tenant", "role", "can_edit_tree"]

    def get_role(self, user) -> str:
        if user.tenant_id is None:
            return "platform_admin" if user.is_superuser else "none"
        return "tenant_admin" if user.is_super_admin else "member"

    def get_can_edit_tree(self, user) -> bool:
        return bool(user.tenant_id and user.is_super_admin)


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
