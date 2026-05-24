from rest_framework import mixins, viewsets

from crm.models import Deal
from linkedin.api_views._scoping import visible_campaigns
from linkedin.serializers import DealSerializer


class DealViewSet(mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = DealSerializer
    filterset_fields = ("state", "outcome", "campaign")

    def get_queryset(self):
        my_campaigns = visible_campaigns(self.request.user)
        return (
            Deal.objects
            .filter(campaign__in=my_campaigns)
            .select_related("lead", "campaign")
            .order_by("-update_date")
        )
