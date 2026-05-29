"""DRF URL routing for the multi-user platform API.

Mounted at /api/ from linkedin/urls.py.
"""
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from linkedin.auth import EmailOrUsernameTokenView

from linkedin.api_views import (
    CampaignViewSet,
    DashboardView,
    OrgDashboardView,
    DealViewSet,
    LeadViewSet,
    LinkedInProfileViewSet,
    MembershipViewSet,
    OrganizationViewSet,
    TaskViewSet,
    UserViewSet,
)
from linkedin.api_views.exports import DealsCsvExportView
from salesforce_sync.api_views import (
    OwnershipMappingViewSet,
    SalesforceConfigView,
    SalesforceOAuthAuthorizeView,
    SalesforceOAuthCallbackView,
    SalesforceSyncTriggerView,
    SyncLogListView,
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
router.register("salesforce/mappings", OwnershipMappingViewSet, basename="sf-mapping")

urlpatterns = [
    path("auth/token/", EmailOrUsernameTokenView.as_view(), name="token_obtain_pair"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    path("dashboard/org/<int:org_id>/", OrgDashboardView.as_view(), name="dashboard-org"),
    path("exports/org/<int:org_id>/deals.csv", DealsCsvExportView.as_view(), name="export-deals"),
    path("salesforce/config/", SalesforceConfigView.as_view(), name="sf-config"),
    path("salesforce/oauth/authorize/", SalesforceOAuthAuthorizeView.as_view(), name="sf-oauth-authorize"),
    path("salesforce/oauth/callback/", SalesforceOAuthCallbackView.as_view(), name="sf-oauth-callback"),
    path("salesforce/sync/", SalesforceSyncTriggerView.as_view(), name="sf-sync"),
    path("salesforce/sync-logs/", SyncLogListView.as_view(), name="sf-sync-logs"),
    path("", include(router.urls)),
]
