"""Org-wide CSV exports for compliance / handover use cases.

Streams a single CSV so even large orgs don't materialize a huge buffer in
memory. Manager or admin role required.
"""
from __future__ import annotations

import csv

from django.http import StreamingHttpResponse
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from crm.models import Deal
from linkedin.models import Organization
from linkedin.permissions import is_privileged


class _Echo:
    """File-like object whose `write` returns the value — for csv.writer streaming."""
    def write(self, value):
        return value


class DealsCsvExportView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request, org_id):
        org = Organization.objects.filter(pk=org_id).first()
        if org is None:
            raise NotFound("Organization not found.")
        if not is_privileged(request.user, org):
            raise PermissionDenied("Manager or admin role required.")

        writer = csv.writer(_Echo())

        def rows():
            yield writer.writerow([
                "deal_id", "campaign", "campaign_owner",
                "lead_public_id", "lead_url", "state", "outcome",
                "connect_attempts", "created", "updated", "reason",
            ])
            qs = (
                Deal.objects
                .filter(campaign__organization=org)
                .select_related("lead", "campaign", "campaign__owner")
                .order_by("-update_date")
                .iterator(chunk_size=200)
            )
            for d in qs:
                yield writer.writerow([
                    d.id, d.campaign.name,
                    d.campaign.owner.username if d.campaign.owner_id else "",
                    d.lead.public_identifier, d.lead.linkedin_url,
                    d.state, d.outcome,
                    d.connect_attempts,
                    d.creation_date.isoformat(),
                    d.update_date.isoformat(),
                    (d.reason or "").replace("\n", " "),
                ])

        response = StreamingHttpResponse(rows(), content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="{org.slug}-deals.csv"'
        return response
