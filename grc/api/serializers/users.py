from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from grc.models import Tenant, User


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
