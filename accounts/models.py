from decimal import Decimal

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    ROLE_USER = "USER"
    ROLE_PROVIDER = "PROVIDER"
    ROLE_CHOICES = [
        (ROLE_USER, "User"),
        (ROLE_PROVIDER, "Provider"),
    ]

    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default=ROLE_USER)

    # Only used for providers: the price of one minute of consultation.
    per_minute_rate = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))

    def __str__(self):
        return f"{self.username} ({self.role})"
