from django.shortcuts import get_object_or_404
from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import status
from rest_framework.generics import CreateAPIView, ListCreateAPIView, RetrieveAPIView, RetrieveUpdateAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Category, OrgNode, Record
from .permissions import CanCreateUsers, IsTenantAdmin, IsRecordOwnerOrTenantAdmin, IsTenantAdminOrReadOnly, IsTenantMemberOrReadOnly
from .serializers import (MoveSerializer, OrgNodeCreateSerializer, OrgNodeRenameSerializer, OrgNodeSerializer,
                          MeSerializer, OrgNodeTreeSerializer, RecordSerializer,
                          RecordWriteSerializer, UserCreateSerializer, build_tree)
from .services import MoveNotAllowed, move_node


class OrgNodeListCreateView(ListCreateAPIView):
    """GET: the caller's own nodes (anyone). POST: create a node (tenant super admin)."""

    permission_classes = [IsAuthenticated, IsTenantAdminOrReadOnly]

    def get_queryset(self):
        return OrgNode.objects.for_user(self.request.user).order_by("path")

    def get_serializer_class(self):
        if getattr(self.request, "method", "GET") == "POST":
            return OrgNodeCreateSerializer
        return OrgNodeSerializer


class OrgNodeDetailView(RetrieveUpdateAPIView):
    """GET: one node (anyone). PATCH: rename it (tenant super admin)."""

    permission_classes = [IsAuthenticated, IsTenantAdminOrReadOnly]
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        return OrgNode.objects.for_user(self.request.user)

    def get_serializer_class(self):
        if getattr(self.request, "method", "GET") == "PATCH":
            return OrgNodeRenameSerializer
        return OrgNodeSerializer


class UserCreateView(CreateAPIView):
    """Create a user. Tenant super admins create users in their own tenant."""

    permission_classes = [IsAuthenticated, CanCreateUsers]
    serializer_class = UserCreateSerializer


class OrgNodeTreeView(APIView):
    """A node and all of its descendants, as a nested tree."""

    @extend_schema(responses=OrgNodeTreeSerializer)
    def get(self, request, pk):
        # A node in another tenant is not found, so its existence is not revealed
        node = get_object_or_404(OrgNode.objects.for_user(request.user), pk=pk)
        subtree = OrgNode.objects.for_user(request.user, node=node).order_by("path")
        return Response(build_tree(list(subtree), node.id))


class OrgNodeMoveView(APIView):
    """Move a node, with its descendants, under a new parent."""

    permission_classes = [IsAuthenticated, IsTenantAdmin]

    @extend_schema(request=MoveSerializer, responses=OrgNodeTreeSerializer)
    def post(self, request, pk):
        node = get_object_or_404(OrgNode.objects.for_user(request.user), pk=pk)
        serializer = MoveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Looked up through the manager: another tenant's node looks the same as a missing one
        new_parent = (OrgNode.objects.for_user(request.user)
                      .filter(pk=serializer.validated_data["new_parent"]).first())
        if new_parent is None:
            return Response({"new_parent": ["Not found."]}, status=status.HTTP_400_BAD_REQUEST)

        try:
            moved = move_node(node, new_parent)
        except MoveNotAllowed as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        subtree = OrgNode.objects.for_user(request.user, node=moved).order_by("path")
        return Response(build_tree(list(subtree), moved.id))


class MeView(RetrieveAPIView):
    """Key details of the logged-in user."""

    serializer_class = MeSerializer

    def get_object(self):
        return self.request.user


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