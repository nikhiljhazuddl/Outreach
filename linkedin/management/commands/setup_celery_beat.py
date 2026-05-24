"""Idempotently seed periodic tasks for Celery Beat.

Run once after migrations are applied (e.g. from the API container's
entrypoint). Subsequent runs are no-ops because PeriodicTask rows are
matched by name.
"""
from django.core.management.base import BaseCommand
from django_celery_beat.models import IntervalSchedule, PeriodicTask


_INTERVALS = [
    # (every_N, period, task_path, task_name)
    (2, IntervalSchedule.MINUTES, "linkedin.celery_tasks.schedule_all_active_profiles",
     "linkedin: schedule active profiles"),
    (5, IntervalSchedule.MINUTES, "linkedin.celery_tasks.health_check",
     "linkedin: heartbeat health check"),
    (5, IntervalSchedule.MINUTES, "salesforce_sync.celery_tasks.poll_all_salesforce_orgs",
     "salesforce: poll all orgs"),
]


class Command(BaseCommand):
    help = "Idempotently create the platform's Celery Beat periodic tasks."

    def handle(self, *args, **options):
        for every, period, task_path, name in _INTERVALS:
            schedule, _ = IntervalSchedule.objects.get_or_create(
                every=every, period=period,
            )
            obj, created = PeriodicTask.objects.update_or_create(
                name=name,
                defaults={"interval": schedule, "task": task_path, "enabled": True},
            )
            verb = "Created" if created else "Updated"
            self.stdout.write(f"{verb} periodic task: {name} (every {every} {period})")
