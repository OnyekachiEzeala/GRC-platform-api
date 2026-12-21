from rest_framework.generics import CreateAPIView, RetrieveAPIView
from rest_framework.permissions import IsAuthenticated

from ..permissions import CanCreateUsers
from ..serializers.users import MeSerializer, UserCreateSerializer


class UserCreateView(CreateAPIView):
    """Create a user. Tenant super admins create users in their own tenant."""

    permission_classes = [IsAuthenticated, CanCreateUsers]
    serializer_class = UserCreateSerializer


class MeView(RetrieveAPIView):
    """Key details of the logged-in user."""

    serializer_class = MeSerializer

    def get_object(self):
        return self.request.user
