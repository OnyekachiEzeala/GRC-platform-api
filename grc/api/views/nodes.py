from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from grc.models import OrgNode
from grc.services import MoveNotAllowed, move_node

from ..permissions import IsTenantAdmin, IsTenantAdminOrReadOnly
from ..serializers.nodes import (MoveSerializer, OrgNodeCreateSerializer, OrgNodeRenameSerializer,
                                 OrgNodeSerializer, OrgNodeTreeSerializer, build_tree)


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
