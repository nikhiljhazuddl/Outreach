"""Per-user dashboard metrics.

Always scoped to the requesting user's LinkedInProfile + campaigns. Admins/
managers can pass ?user_id=X to view another user's dashboard within the
same org (read-only).
"""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth.models import User
from django.db.models import Count
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from crm.models import Deal, Outcome
from linkedin.enums import ProfileState
from linkedin.models import ActionLog, Campaign, LinkedInProfile, Organization
from linkedin.permissions import is_privileged, user_orgs


class OrgDashboardView(APIView):
    """Aggregated org-wide metrics + per-user breakdown.

    Manager or admin in the target org required. Saves the frontend from
    fanning out N per-user calls (it used to call /api/dashboard/?user_id=N
    for each member; this endpoint does it server-side in one query batch).
    """
    permission_classes = (IsAuthenticated,)

    def get(self, request, org_id):
        org = Organization.objects.filter(pk=org_id).first()
        if org is None:
            raise NotFound("Organization not found.")
        if not is_privileged(request.user, org):
            raise PermissionDenied("Manager or admin role required.")

        members = User.objects.filter(memberships__organization=org).distinct()
        since_7d = timezone.now() - timedelta(days=7)

        # Aggregate org-wide.
        profile_ids = list(LinkedInProfile.objects.filter(organization=org).values_list("id", flat=True))
        org_actions = (
            ActionLog.objects
            .filter(linkedin_profile_id__in=profile_ids, created_at__gte=since_7d)
            .values_list("action_type")
            .annotate(c=Count("id"))
        )
        action_totals = dict(org_actions)
        connects_total = action_totals.get(ActionLog.ActionType.CONNECT, 0)
        follow_ups_total = action_totals.get(ActionLog.ActionType.FOLLOW_UP, 0)

        org_campaigns = Campaign.objects.filter(organization=org)
        accepted_total = Deal.objects.filter(
            campaign__in=org_campaigns,
            state__in=[ProfileState.CONNECTED.value, ProfileState.COMPLETED.value],
        ).count()
        accept_rate = (accepted_total / connects_total) if connects_total else 0.0

        # Per-user breakdown — one query per member's profile, batched in Python.
        breakdown = []
        for member in members:
            profile = LinkedInProfile.objects.filter(user=member).first()
            if profile is None:
                continue
            connects = ActionLog.objects.filter(
                linkedin_profile=profile,
                action_type=ActionLog.ActionType.CONNECT,
                created_at__gte=since_7d,
            ).count()
            follow_ups = ActionLog.objects.filter(
                linkedin_profile=profile,
                action_type=ActionLog.ActionType.FOLLOW_UP,
                created_at__gte=since_7d,
            ).count()
            my_campaigns = Campaign.objects.filter(owner=member)
            accepted = Deal.objects.filter(
                campaign__in=my_campaigns,
                state__in=[ProfileState.CONNECTED.value, ProfileState.COMPLETED.value],
            ).count()
            rate = (accepted / connects) if connects else 0.0
            breakdown.append({
                "user": {"id": member.id, "username": member.username, "email": member.email},
                "linkedin_profile": {
                    "daemon_status": profile.daemon_status,
                    "is_active": profile.is_active,
                    "last_heartbeat": profile.last_heartbeat,
                },
                "metrics_7d": {
                    "connects_sent": connects,
                    "follow_ups_sent": follow_ups,
                    "accepted": accepted,
                    "acceptance_rate": round(rate, 3),
                },
            })

        return Response({
            "organization": {"id": org.id, "name": org.name, "slug": org.slug},
            "totals_7d": {
                "connects_sent": connects_total,
                "follow_ups_sent": follow_ups_total,
                "accepted": accepted_total,
                "acceptance_rate": round(accept_rate, 3),
                "operators": len(breakdown),
            },
            "per_user": breakdown,
        })


class DashboardView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        target_user = self._resolve_target_user(request)
        profile = LinkedInProfile.objects.filter(user=target_user).first()
        since_7d = timezone.now() - timedelta(days=7)

        if profile:
            connects_7d = ActionLog.objects.filter(
                linkedin_profile=profile,
                action_type=ActionLog.ActionType.CONNECT,
                created_at__gte=since_7d,
            ).count()
            follow_ups_7d = ActionLog.objects.filter(
                linkedin_profile=profile,
                action_type=ActionLog.ActionType.FOLLOW_UP,
                created_at__gte=since_7d,
            ).count()
            daemon_status = profile.daemon_status
            last_heartbeat = profile.last_heartbeat
            is_active = profile.is_active
        else:
            connects_7d = follow_ups_7d = 0
            daemon_status = "unconfigured"
            last_heartbeat = None
            is_active = False

        # Campaigns owned by this user (not M2M-shared) — dashboard reflects
        # only their first-party work.
        my_campaigns = Campaign.objects.filter(owner=target_user)
        deals_qs = Deal.objects.filter(campaign__in=my_campaigns)

        pipeline_counts = dict(
            deals_qs.values_list("state").annotate(c=Count("id")).values_list("state", "c")
        )
        pipeline = {state.value: pipeline_counts.get(state.value, 0) for state in ProfileState}

        outcome_counts = dict(
            deals_qs.exclude(outcome="").values_list("outcome").annotate(c=Count("id")).values_list("outcome", "c")
        )
        outcomes = {choice.value: outcome_counts.get(choice.value, 0) for choice in Outcome}

        connected = pipeline.get(ProfileState.CONNECTED.value, 0) + pipeline.get(ProfileState.COMPLETED.value, 0)
        pending = pipeline.get(ProfileState.PENDING.value, 0)
        total_sent = connects_7d  # 7d window for the acceptance-rate denominator
        acceptance_rate = (connected / total_sent) if total_sent else 0.0

        return Response({
            "user": {
                "id": target_user.id,
                "username": target_user.username,
                "email": target_user.email,
            },
            "linkedin_profile": {
                "connected": profile is not None,
                "daemon_status": daemon_status,
                "last_heartbeat": last_heartbeat,
                "is_active": is_active,
            },
            "metrics_7d": {
                "connects_sent": connects_7d,
                "follow_ups_sent": follow_ups_7d,
                "pending": pending,
                "accepted": connected,
                "acceptance_rate": round(acceptance_rate, 3),
            },
            "campaigns": {
                "count": my_campaigns.count(),
                "names": list(my_campaigns.values_list("name", flat=True)[:20]),
            },
            "pipeline": pipeline,
            "outcomes": outcomes,
        })

    def _resolve_target_user(self, request) -> User:
        """Return the user whose dashboard to render.

        Default = requester. Admin/manager can pass ?user_id=N to view a
        teammate's dashboard, but only inside the same org.
        """
        user_id = request.query_params.get("user_id")
        if not user_id:
            return request.user

        target = User.objects.filter(pk=user_id).first()
        if target is None:
            raise NotFound("User not found.")
        if target == request.user:
            return target

        # Privileged role required, in an org that contains both users.
        shared_orgs = user_orgs(request.user).filter(memberships__user=target).distinct()
        if not shared_orgs.exists():
            raise PermissionDenied("That user is not in any of your organizations.")
        if not any(is_privileged(request.user, o) for o in shared_orgs):
            raise PermissionDenied("Manager or admin role required to view another user's dashboard.")
        return target
