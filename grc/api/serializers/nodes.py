from rest_framework import serializers

from grc.models import OrgNode
from grc.services import NodeNotAllowed, create_node

from .fields import TenantNodeField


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

    `nodes` must be ordered by path, so every parent comes before its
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


class OrgNodeCreateSerializer(serializers.ModelSerializer):
    parent = TenantNodeField(required=False, allow_null=True,
                             help_text="Leave empty only when creating the holding")

    class Meta:
        model = OrgNode
        fields = ["id", "name", "type", "parent"]
        read_only_fields = ["id"]

    def create(self, validated_data):
        # The tenant always comes from the logged-in user, never from the request body
        try:
            return create_node(
                tenant=self.context["request"].user.tenant,
                node_type=validated_data["type"],
                name=validated_data["name"],
                parent=validated_data.get("parent"),
            )
        except NodeNotAllowed as exc:
            raise serializers.ValidationError({"detail": [str(exc)]}) from exc

    def to_representation(self, instance):
        return OrgNodeSerializer(instance).data


class OrgNodeRenameSerializer(serializers.ModelSerializer):
    """Editing only changes the name. Restructuring goes through the move endpoint."""

    class Meta:
        model = OrgNode
        fields = ["name"]

    def to_representation(self, instance):
        return OrgNodeSerializer(instance).data
