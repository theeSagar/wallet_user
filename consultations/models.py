from decimal import Decimal

from django.conf import settings
from django.db import models


class ConsultationSession(models.Model):
    # ---- States ----
    STATUS_UNASSIGNED = "unassigned"
    STATUS_ASSIGNED = "assigned"
    STATUS_ACCEPTED = "accepted_by_provider"
    STATUS_IN_PROGRESS = "in_progress"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_UNASSIGNED, "Unassigned"),
        (STATUS_ASSIGNED, "Assigned"),
        (STATUS_ACCEPTED, "Accepted by provider"),
        (STATUS_IN_PROGRESS, "In progress"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    # ---- State machine: current status -> statuses it may move to ----
    ALLOWED_TRANSITIONS = {
        STATUS_UNASSIGNED: [STATUS_ASSIGNED, STATUS_CANCELLED],
        STATUS_ASSIGNED: [STATUS_ACCEPTED, STATUS_CANCELLED],
        STATUS_ACCEPTED: [STATUS_IN_PROGRESS, STATUS_CANCELLED],
        STATUS_IN_PROGRESS: [STATUS_COMPLETED],
        STATUS_COMPLETED: [],
        STATUS_CANCELLED: [],
    }

    # ---- Who ended the session ----
    ENDED_BY_USER = "user"
    ENDED_BY_PROVIDER = "provider"
    ENDED_BY_SYSTEM = "system"
    ENDED_BY_CHOICES = [
        (ENDED_BY_USER, "User"),
        (ENDED_BY_PROVIDER, "Provider"),
        (ENDED_BY_SYSTEM, "System"),
    ]
    REASON_INSUFFICIENT_BALANCE = "Insufficient Balance"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sessions_as_user"
    )
    provider = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sessions_as_provider",
        null=True, blank=True,
    )
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default=STATUS_UNASSIGNED)

    # Copied from the provider when the session starts and never changed after that
    per_minute_cost = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    # Billing progress
    billed_minutes = models.PositiveIntegerField(default=0)
    total_billed = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    talk_time_seconds = models.PositiveIntegerField(default=0)

    ended_by = models.CharField(max_length=10, choices=ENDED_BY_CHOICES, blank=True)
    end_reason = models.CharField(max_length=100, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            # Database-level rule: one user can have only one in_progress session
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(status="in_progress"),
                name="one_active_session_per_user",
            ),
        ]

    def can_move_to(self, new_status):
        return new_status in self.ALLOWED_TRANSITIONS[self.status]

    def __str__(self):
        return f"Session {self.id} - {self.status}"
