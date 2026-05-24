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
from linkedin.models import ActionLog, Campaign, LinkedInProfile
from linkedin.permissions import is_privileged, user_orgs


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
