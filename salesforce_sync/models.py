"""Salesforce integration models.

One Org has at most one `SalesforceConfig` (the connected SF instance). Each
SF user is mapped to a platform `LinkedInProfile` via `OwnershipMapping`, so
records owned by that SF user trigger outreach from the correct identity.
"""
from __future__ import annotations

from django.db import models


class SalesforceConfig(models.Model):
    """Per-organization Salesforce OAuth credentials."""

    organization = models.OneToOneField(
        "linkedin.Organization",
        on_delete=models.CASCADE,
        related_name="sf_config",
    )
    instance_url = models.URLField()
    access_token = models.TextField()
    refresh_token = models.TextField()
    token_expiry = models.DateTimeField()
    is_active = models.BooleanField(default=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    sync_interval_minutes = models.IntegerField(default=5)
    # SOQL LIKE pattern for Task.Subject that signals a completed discovery call.
    # Empty = disco-task polling disabled.
    disco_task_subject_pattern = models.CharField(
        max_length=200, blank=True, default="Discovery",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Salesforce Config"

    def __str__(self):
        return f"SF Config for {self.organization.name}"


class OwnershipMapping(models.Model):
    """Maps a Salesforce user to a platform LinkedInProfile.

    Resolution order in ``mapping.resolve_owner_to_profile``:
    1. Explicit row in this table.
    2. Email match (SF owner email == LinkedInProfile.user.email) — when matched
       we auto-create the row so subsequent lookups are O(1).
    """

    organization = models.ForeignKey(
        "linkedin.Organization",
        on_delete=models.CASCADE,
        related_name="sf_mappings",
    )
    sf_user_id = models.CharField(max_length=18)
    sf_user_name = models.CharField(max_length=255, blank=True, default="")
    sf_user_email = models.EmailField(blank=True, default="")
    linkedin_profile = models.ForeignKey(
        "linkedin.LinkedInProfile",
        on_delete=models.CASCADE,
        related_name="sf_mappings",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("organization", "sf_user_id")]

    def __str__(self):
        return f"{self.sf_user_name or self.sf_user_id} → {self.linkedin_profile}"


class SalesforceRecord(models.Model):
    """Tracks SF Leads/Contacts/Accounts imported into our CRM."""

    class RecordType(models.TextChoices):
        LEAD = "Lead"
        CONTACT = "Contact"
        ACCOUNT = "Account"
        TASK = "Task"

    organization = models.ForeignKey(
        "linkedin.Organization",
        on_delete=models.CASCADE,
        related_name="sf_records",
    )
    sf_record_id = models.CharField(max_length=18)
    record_type = models.CharField(max_length=10, choices=RecordType.choices)
    sf_owner_id = models.CharField(max_length=18)
    sf_owner_name = models.CharField(max_length=255, blank=True, default="")

    lead = models.ForeignKey(
        "crm.Lead",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="sf_records",
    )
    deal = models.ForeignKey(
        "crm.Deal",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="sf_records",
    )

    linkedin_url = models.URLField(max_length=500, blank=True, default="")
    synced_at = models.DateTimeField(auto_now=True)
    automation_triggered = models.BooleanField(default=False)

    class Meta:
        unique_together = [("organization", "sf_record_id")]

    def __str__(self):
        return f"{self.record_type} {self.sf_record_id}"


class SyncLog(models.Model):
    """Audit trail of polling sync runs."""

    class Status(models.TextChoices):
        RUNNING = "running"
        COMPLETED = "completed"
        FAILED = "failed"

    organization = models.ForeignKey(
        "linkedin.Organization",
        on_delete=models.CASCADE,
        related_name="sf_sync_logs",
    )
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    records_found = models.IntegerField(default=0)
    records_created = models.IntegerField(default=0)
    records_updated = models.IntegerField(default=0)
    errors = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.RUNNING,
    )

    class Meta:
        ordering = ("-started_at",)

    def __str__(self):
        return f"SF sync {self.organization.slug} {self.started_at:%Y-%m-%d %H:%M} [{self.status}]"
