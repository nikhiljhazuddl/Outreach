from rest_framework import serializers

from linkedin.models import Task


class TaskSerializer(serializers.ModelSerializer):
    class Meta:
        model = Task
        fields = (
            "id", "task_type", "status", "scheduled_at", "payload",
            "linkedin_profile", "created_at", "started_at", "completed_at",
        )
        read_only_fields = fields  # Tasks are managed by the scheduler.
