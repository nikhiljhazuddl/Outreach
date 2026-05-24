from rest_framework import mixins, viewsets

from linkedin.api_views._scoping import visible_campaigns
from linkedin.models import LinkedInProfile, Task
from linkedin.permissions import is_privileged, user_orgs
from linkedin.serializers import TaskSerializer


class TaskViewSet(mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """Read-only task queue browsing, scoped to the requester's profile(s)."""

    serializer_class = TaskSerializer
    filterset_fields = ("task_type", "status")
    ordering_fields = ("scheduled_at", "created_at")
    ordering = ("-scheduled_at",)

    def get_queryset(self):
        user = self.request.user
        orgs = user_orgs(user)
        privileged_orgs = [o for o in orgs if is_privileged(user, o)]
        if privileged_orgs:
            profile_ids = LinkedInProfile.objects.filter(
                organization__in=privileged_orgs,
            ).values_list("id", flat=True)
        else:
            profile_ids = LinkedInProfile.objects.filter(user=user).values_list("id", flat=True)
        return Task.objects.filter(linkedin_profile_id__in=profile_ids)
