from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateAPIView
from rest_framework.permissions import IsAuthenticated

from grc.models import Category, OrgNode, Record

from ..permissions import IsRecordOwnerOrTenantAdmin, IsTenantMemberOrReadOnly
from ..serializers.records import RecordSerializer, RecordWriteSerializer


@extend_schema_view(get=extend_schema(parameters=[
    OpenApiParameter("node", str, description="Only records on this node and its descendants"),
    OpenApiParameter("category", str, enum=Category.values, description="Filter by category"),
]))
class RecordListCreateView(ListCreateAPIView):
    """GET: records in the caller's tenant (anyone). POST: create a record on one node (any user in the tenant)."""

    permission_classes = [IsAuthenticated, IsTenantMemberOrReadOnly]

    def get_queryset(self):
        user, params = self.request.user, self.request.query_params
        node = None
        if params.get("node"):
            try:
                node = OrgNode.objects.for_user(user).get(pk=params["node"])
            except (OrgNode.DoesNotExist, ValueError, DjangoValidationError):
                return Record.objects.none()
        qs = Record.objects.for_user(user, node=node)
        if params.get("category"):
            qs = qs.filter(category=params["category"])
        return qs.order_by("title")

    def get_serializer_class(self):
        if getattr(self.request, "method", "GET") == "POST":
            return RecordWriteSerializer
        return RecordSerializer


class RecordDetailView(RetrieveUpdateAPIView):
    """GET: one record (anyone in the tenant). PATCH: edit it (its creator or a tenant super admin). Moving it to another node is super admin only."""

    permission_classes = [IsAuthenticated, IsTenantMemberOrReadOnly, IsRecordOwnerOrTenantAdmin]
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        return Record.objects.for_user(self.request.user)

    def get_serializer_class(self):
        if getattr(self.request, "method", "GET") == "PATCH":
            return RecordWriteSerializer
        return RecordSerializer
