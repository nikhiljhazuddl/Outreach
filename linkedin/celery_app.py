"""Celery application factory.

Imported by `celery -A linkedin.celery_app worker/beat ...`. Settings are
read from Django's `CELERY_*` keys (see `linkedin/django_settings.py`).
Tasks are auto-discovered from `linkedin/celery_tasks.py`.
"""
from __future__ import annotations

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "linkedin.django_settings")

app = Celery("openoutreach")
app.config_from_object("django.conf:settings", namespace="CELERY")
# `linkedin/tasks/` is the daemon's handler package, not a Celery module.
# Look for `celery_tasks.py` instead so the two don't collide.
app.autodiscover_tasks(["linkedin", "salesforce_sync"], related_name="celery_tasks")
