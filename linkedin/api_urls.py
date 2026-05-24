"""DRF URL routing for the multi-user platform API.

Mounted at /api/ from linkedin/urls.py.
"""
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from linkedin.api_views import (
    CampaignViewSet,
    DashboardView,
    DealViewSet,
    LeadViewSet,
    LinkedInProfileViewSet,
    MembershipViewSet,
    OrganizationViewSet,
    TaskViewSet,
    UserViewSet,
)

router = DefaultRouter()
router.register("users", UserViewSet, basename="user")
router.register("organizations", OrganizationViewSet, basename="organization")
router.register("memberships", MembershipViewSet, basename="membership")
router.register("campaigns", CampaignViewSet, basename="campaign")
router.register("linkedin-profiles", LinkedInProfileViewSet, basename="linkedinprofile")
router.register("leads", LeadViewSet, basename="lead")
router.register("deals", DealViewSet, basename="deal")
router.register("tasks", TaskViewSet, basename="task")

urlpatterns = [
    path("auth/token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    path("", include(router.urls)),
]
