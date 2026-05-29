from django.contrib.auth.models import User
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from linkedin.permissions import user_orgs
from linkedin.serializers import UserSerializer


class UserViewSet(mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """Read-only user listing scoped to the requester's orgs."""

    serializer_class = UserSerializer
    queryset = User.objects.all()

    def get_queryset(self):
        orgs = user_orgs(self.request.user)
        return User.objects.filter(memberships__organization__in=orgs).distinct()

    @action(detail=False, methods=["get"])
    def me(self, request):
        return Response(UserSerializer(request.user).data)

    @action(detail=False, methods=["post"], url_path="change_password")
    def change_password(self, request):
        user = request.user
        current = request.data.get("current_password", "")
        new_pw = request.data.get("new_password", "")

        if not user.check_password(current):
            raise ValidationError({"current_password": ["Current password is incorrect."]})
        if len(new_pw) < 8:
            raise ValidationError({"new_password": ["Password must be at least 8 characters."]})

        user.set_password(new_pw)
        user.save()
        return Response({"detail": "Password changed successfully."}, status=status.HTTP_200_OK)
