from rest_framework import mixins, viewsets

from crm.models import Deal, Lead
from linkedin.api_views._scoping import visible_campaigns
from linkedin.serializers import LeadSerializer


class LeadViewSet(mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """Read-only Lead browsing — scoped to leads that appear in deals the
    user can see. Leads are shared at the org level for dedup, but visibility
    flows through the user's campaigns."""

    serializer_class = LeadSerializer

    def get_queryset(self):
        my_campaigns = visible_campaigns(self.request.user)
        lead_ids = Deal.objects.filter(campaign__in=my_campaigns).values_list("lead_id", flat=True)
        return (
            Lead.objects.filter(pk__in=lead_ids)
            .select_related("organization")
            .order_by("-update_date")
        )
