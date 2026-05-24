from django.contrib.auth.models import User
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from linkedin.permissions import user_orgs
from linkedin.serializers import UserSerializer


class UserViewSet(mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """Read-only user listing scoped to the requester's orgs."""

    serializer_class = UserSerializer
    queryset = User.objects.all()

    def get_queryset(self):
        # A user sees themselves plus other members of orgs they belong to.
        orgs = user_orgs(self.request.user)
        return User.objects.filter(memberships__organization__in=orgs).distinct()

    @action(detail=False, methods=["get"])
    def me(self, request):
        return Response(UserSerializer(request.user).data)
