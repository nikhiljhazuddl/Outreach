"""Backfill: create a Default organization and assign existing rows to it.

Required so all existing single-user installs upgrade cleanly into the
multi-tenant schema. New columns are nullable, but every row created
before multi-user landed must belong to *some* org for the API filtering
contract to hold.
"""
from django.db import migrations


DEFAULT_SLUG = "default"
DEFAULT_NAME = "Default Organization"


def forwards(apps, schema_editor):
    Organization = apps.get_model("linkedin", "Organization")
    LinkedInProfile = apps.get_model("linkedin", "LinkedInProfile")
    Campaign = apps.get_model("linkedin", "Campaign")
    Membership = apps.get_model("linkedin", "Membership")
    Lead = apps.get_model("crm", "Lead")
    User = apps.get_model("auth", "User")

    org, _ = Organization.objects.get_or_create(
        slug=DEFAULT_SLUG, defaults={"name": DEFAULT_NAME},
    )

    LinkedInProfile.objects.filter(organization__isnull=True).update(organization=org)
    Campaign.objects.filter(organization__isnull=True).update(organization=org)
    Lead.objects.filter(organization__isnull=True).update(organization=org)

    # Pick a campaign owner per campaign: prefer first user in the M2M.
    for campaign in Campaign.objects.filter(owner__isnull=True):
        first_user = campaign.users.first()
        if first_user:
            campaign.owner = first_user
            campaign.save(update_fields=["owner"])

    # Existing superusers become org admins; everyone else becomes operator.
    for user in User.objects.all():
        role = "admin" if user.is_superuser else "operator"
        Membership.objects.get_or_create(
            user=user, organization=org, defaults={"role": role},
        )


def backwards(apps, schema_editor):
    # Non-destructive forward; leave data in place on reversal.
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("linkedin", "0008_membership_organization_and_more"),
        ("crm", "0010_lead_organization"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
