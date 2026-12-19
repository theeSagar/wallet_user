# Wallet-Based Per-Minute Session Billing: Step-by-Step Build Guide

This file is a build guide for **Claude CLI (Claude Code)**. It builds the
"Django Wallet-Based Per-Minute Session Billing" assignment with Python, Django,
Django REST Framework and PostgreSQL.

## How to use this file

1. Make an empty folder, for example `wallet_billing`, and put this file in it as `README.md`.
2. Open a terminal in that folder and run `claude`.
3. Give Claude CLI this prompt:

```
Read README.md fully. Then follow every step in order, starting from Step 1.
Create each file with exactly the code given. Run the commands shown.
After Step 10 all tests must pass. Stop and tell me if any step fails.
```

---

## Rules for Claude CLI (follow these in every step)

- Keep the code **simple and readable**. Copy the code blocks in this guide as they are.
- Use **plain `APIView` classes** only. Do **not** use ViewSets, routers, generic views or mixins.
- Use **ORM models in `models.py`** and plain DRF serializers.
- Put business rules (state changes, wallet, billing) in **`services.py`**. Views only check
  who is calling, validate input and call a service function.
- Do **not** add extra packages (no Celery, Redis, Docker, drf-yasg, simplejwt, django-environ,
  freezegun, signals or custom middleware). Only the three packages in `requirements.txt`.
- Do **not** add the Django admin (it is out of scope).
- Money is always `Decimal`, never `float`.
- Do not rename files, apps, fields or URLs: the tests depend on them.

---

## What we are building (summary of the assignment)

| Feature | Rule |
|---|---|
| Wallet | One per USER. View balance, mock recharge, deduct for billing. **Never negative.** |
| Start a session | Wallet must have at least **5 x per-minute cost**. |
| Mock recharge | Initiate (pending) then callback (`success` / `failed`). **Same callback twice credits once.** |
| State machine | `unassigned -> assigned -> accepted_by_provider -> in_progress -> completed` (+ `cancelled`). Invalid move: **HTTP 400**. |
| Active sessions | A user can have only **one** `in_progress` session. |
| Per-minute cost | **Fixed** when the session starts. |
| Billing | Charge finished minutes, track billed minutes, **never charge the same minute twice**. |
| Insufficient balance | Session ends automatically, wallet unchanged, `ended_by = system`, reason `Insufficient Balance`, talk time saved. |
| Auth | DRF Token auth. Roles: **USER** and **PROVIDER**. |

### Final folder structure

```
wallet_billing/
├── manage.py
├── requirements.txt
├── .gitignore
├── README.md                      (final README, Step 13)
├── docs/
│   ├── BUILD_GUIDE.md             (this file, moved in Step 13)
│   └── DESIGN.md                  (state diagram, ER diagram, decisions)
├── config/
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
├── accounts/                      (User with role, register, login, providers)
│   ├── models.py  permissions.py  serializers.py  views.py  urls.py  tests.py
├── wallet/                        (Wallet, RechargeTransaction)
│   ├── models.py  serializers.py  services.py  views.py  urls.py  tests.py
└── consultations/                 (ConsultationSession, state machine, billing)
    ├── models.py  exceptions.py  services.py  serializers.py  views.py  urls.py  tests.py
    └── management/commands/bill_active_sessions.py
```

> The sessions app is called `consultations` because Django already has a built-in app called `sessions`.

---

## Step 1: Virtual environment and packages

Create `requirements.txt`:

```text
Django>=5.2,<6.0
djangorestframework>=3.15
psycopg2-binary>=2.9
```

Run:

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

Create `.gitignore`:

```gitignore
venv/
.venv/
__pycache__/
*.pyc
.env
db.sqlite3
.idea/
.vscode/
```

---

## Step 2: PostgreSQL database

Run in `psql` as the postgres superuser (for example `sudo -u postgres psql` on Linux):

```sql
CREATE USER wallet_user WITH PASSWORD 'wallet_pass' CREATEDB;
CREATE DATABASE wallet_billing OWNER wallet_user;
```

`CREATEDB` is required: Django creates a temporary test database when tests run.

> **Claude CLI:** if `psql` is not available or the command fails, stop and ask me to create
> the database myself. Do not switch to SQLite.

---

## Step 3: Create the project and apps

Run these commands in the project folder (note the `.` at the end of `startproject`):

```bash
django-admin startproject config .
python manage.py startapp accounts
python manage.py startapp wallet
python manage.py startapp consultations
```

Delete files we do not use:

```bash
rm accounts/admin.py wallet/admin.py consultations/admin.py config/asgi.py
```

Create the folders for the billing command:

```bash
mkdir -p docs consultations/management/commands
touch consultations/management/__init__.py consultations/management/commands/__init__.py
```

---

## Step 4: Settings

Replace the whole `config/settings.py` with:

```python
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-secret-key-change-me")
DEBUG = os.environ.get("DJANGO_DEBUG", "True") == "True"
ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework.authtoken",
    "accounts",
    "wallet",
    "consultations",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    },
]

# PostgreSQL is the main database. Values come from environment variables.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("DB_NAME", "wallet_billing"),
        "USER": os.environ.get("DB_USER", "wallet_user"),
        "PASSWORD": os.environ.get("DB_PASSWORD", "wallet_pass"),
        "HOST": os.environ.get("DB_HOST", "localhost"),
        "PORT": os.environ.get("DB_PORT", "5432"),
    }
}

AUTH_USER_MODEL = "accounts.User"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.TokenAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
```

---

## Step 5: Root URLs

Replace `config/urls.py` with:

```python
from django.urls import include, path

urlpatterns = [
    path("api/accounts/", include("accounts.urls")),
    path("api/wallet/", include("wallet.urls")),
    path("api/sessions/", include("consultations.urls")),
]
```

---

## Step 6: `accounts` app (users, roles, login)

A custom `User` model with a `role` field (`USER` / `PROVIDER`) and a `per_minute_rate`
used by providers.

### `accounts/models.py`

```python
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
```

### `accounts/permissions.py` (new file)

```python
from rest_framework.permissions import BasePermission

from .models import User


class IsUserRole(BasePermission):
    message = "Only USER accounts can do this."

    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == User.ROLE_USER


class IsProviderRole(BasePermission):
    message = "Only PROVIDER accounts can do this."

    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == User.ROLE_PROVIDER
```

### `accounts/serializers.py` (new file)

```python
from rest_framework import serializers

from .models import User


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=6)

    class Meta:
        model = User
        fields = ["id", "username", "password", "role", "per_minute_rate"]

    def validate(self, data):
        if data.get("role") == User.ROLE_PROVIDER and data.get("per_minute_rate", 0) <= 0:
            raise serializers.ValidationError(
                {"per_minute_rate": "A provider must have a per-minute rate greater than 0."}
            )
        return data

    def create(self, validated_data):
        # create_user() hashes the password for us
        return User.objects.create_user(**validated_data)


class ProviderSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "per_minute_rate"]
```

### `accounts/views.py`

```python
from django.db import transaction
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from wallet.models import Wallet

from .models import User
from .serializers import ProviderSerializer, RegisterSerializer


class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            user = serializer.save()
            # Every USER gets an empty wallet at sign-up
            if user.role == User.ROLE_USER:
                Wallet.objects.create(user=user)
            token = Token.objects.create(user=user)

        return Response(
            {"user": serializer.data, "token": token.key},
            status=status.HTTP_201_CREATED,
        )


class ProviderListView(APIView):
    def get(self, request):
        providers = User.objects.filter(role=User.ROLE_PROVIDER).order_by("id")
        return Response(ProviderSerializer(providers, many=True).data)
```

### `accounts/urls.py` (new file)

Login uses DRF's built-in `obtain_auth_token` view, so we do not write a login view.

```python
from django.urls import path
from rest_framework.authtoken.views import obtain_auth_token

from .views import ProviderListView, RegisterView

urlpatterns = [
    path("register/", RegisterView.as_view()),
    path("login/", obtain_auth_token),
    path("providers/", ProviderListView.as_view()),
]
```

---

## Step 7: `wallet` app (wallet and mock recharge)

### `wallet/models.py`

```python
import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models


class Wallet(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wallet")
    balance = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            # Safety net in the database: balance can never go below zero
            models.CheckConstraint(condition=models.Q(balance__gte=0), name="wallet_balance_not_negative"),
        ]

    def __str__(self):
        return f"{self.user.username}: {self.balance}"


class RechargeTransaction(models.Model):
    STATUS_PENDING = "pending"
    STATUS_SUCCESS = "success"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_SUCCESS, "Success"),
        (STATUS_FAILED, "Failed"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recharges")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.reference} - {self.amount} - {self.status}"
```

### `wallet/serializers.py` (new file)

```python
from decimal import Decimal

from rest_framework import serializers

from .models import RechargeTransaction, Wallet


class WalletSerializer(serializers.ModelSerializer):
    class Meta:
        model = Wallet
        fields = ["balance", "updated_at"]


class RechargeCreateSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("1.00"))


class RechargeCallbackSerializer(serializers.Serializer):
    reference = serializers.UUIDField()
    status = serializers.ChoiceField(
        choices=[RechargeTransaction.STATUS_SUCCESS, RechargeTransaction.STATUS_FAILED]
    )


class RechargeTransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = RechargeTransaction
        fields = ["id", "amount", "reference", "status", "created_at"]
```

### `wallet/services.py` (new file)

The idempotency rule lives here: the wallet is credited only while the recharge is still `pending`.

```python
from django.db import transaction

from .models import RechargeTransaction, Wallet


def create_recharge(user, amount):
    """Step 1 of the mock recharge: save a pending transaction."""
    return RechargeTransaction.objects.create(user=user, amount=amount)


def process_recharge_callback(reference, new_status):
    """
    Step 2 of the mock recharge: the "payment gateway" calls us back.

    The same callback can arrive many times. We lock the recharge row and
    only act while it is still pending, so the wallet is credited once.
    Returns (recharge, was_processed_now).
    """
    with transaction.atomic():
        recharge = RechargeTransaction.objects.select_for_update().get(reference=reference)

        # Already success or failed: this is a duplicate callback, do nothing
        if recharge.status != RechargeTransaction.STATUS_PENDING:
            return recharge, False

        if new_status == RechargeTransaction.STATUS_SUCCESS:
            wallet = Wallet.objects.select_for_update().get(user=recharge.user)
            wallet.balance += recharge.amount
            wallet.save()

        recharge.status = new_status
        recharge.save()
        return recharge, True
```

### `wallet/views.py`

```python
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsUserRole

from . import services
from .models import RechargeTransaction, Wallet
from .serializers import (
    RechargeCallbackSerializer,
    RechargeCreateSerializer,
    RechargeTransactionSerializer,
    WalletSerializer,
)


class WalletView(APIView):
    permission_classes = [IsUserRole]

    def get(self, request):
        wallet = Wallet.objects.get(user=request.user)
        return Response(WalletSerializer(wallet).data)


class RechargeCreateView(APIView):
    permission_classes = [IsUserRole]

    def post(self, request):
        serializer = RechargeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        recharge = services.create_recharge(request.user, serializer.validated_data["amount"])
        return Response(RechargeTransactionSerializer(recharge).data, status=status.HTTP_201_CREATED)


class RechargeCallbackView(APIView):
    # Mock payment-gateway webhook: the gateway has no user token
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RechargeCallbackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            recharge, processed_now = services.process_recharge_callback(
                serializer.validated_data["reference"],
                serializer.validated_data["status"],
            )
        except RechargeTransaction.DoesNotExist:
            return Response({"detail": "Recharge not found."}, status=status.HTTP_404_NOT_FOUND)

        message = "Callback processed." if processed_now else "Callback already processed earlier. Nothing changed."
        return Response({"message": message, "recharge": RechargeTransactionSerializer(recharge).data})
```

### `wallet/urls.py` (new file)

```python
from django.urls import path

from .views import RechargeCallbackView, RechargeCreateView, WalletView

urlpatterns = [
    path("", WalletView.as_view()),
    path("recharge/", RechargeCreateView.as_view()),
    path("recharge/callback/", RechargeCallbackView.as_view()),
]
```

---

## Step 8: `consultations` app (state machine and billing)

### `consultations/models.py`

The state machine is the `ALLOWED_TRANSITIONS` dictionary.

```python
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
```

### `consultations/exceptions.py` (new file)

One exception for every rule break. DRF returns it as **HTTP 400** with `{"detail": "..."}`.

```python
from rest_framework.exceptions import APIException


class InvalidAction(APIException):
    """Raised for wrong state transitions and business-rule failures. DRF turns it into HTTP 400."""

    status_code = 400
    default_detail = "This action is not allowed."
    default_code = "invalid_action"
```

### `consultations/services.py` (new file)

All session rules: transitions, minimum balance, one active session, billing and auto-end.

```python
"""
All session business rules live here: state changes, wallet checks and billing.
Views only check who is calling and then call these functions.
"""
from django.db import transaction
from django.utils import timezone

from wallet.models import Wallet

from .exceptions import InvalidAction
from .models import ConsultationSession

MIN_BALANCE_MINUTES = 5  # the wallet must cover 5 minutes before a session can start


def _lock_session(session_id):
    """Read the session row and lock it until the current transaction ends."""
    return ConsultationSession.objects.select_for_update().get(id=session_id)


def _change_status(session, new_status):
    if not session.can_move_to(new_status):
        raise InvalidAction(f"Cannot move session from '{session.status}' to '{new_status}'.")
    session.status = new_status


def _complete_session(session, ended_by, reason, now):
    _change_status(session, ConsultationSession.STATUS_COMPLETED)
    session.ended_at = now
    session.ended_by = ended_by
    session.end_reason = reason
    session.talk_time_seconds = int((now - session.started_at).total_seconds())


def _charge_due_minutes(session, wallet, now):
    """
    Charge every fully finished minute that is not charged yet.
    billed_minutes remembers what is already paid, so a minute is never charged twice.
    If the wallet cannot pay a minute, the system ends the session.
    """
    finished_minutes = int((now - session.started_at).total_seconds() // 60)

    while session.billed_minutes < finished_minutes:
        if wallet.balance < session.per_minute_cost:
            _complete_session(
                session, ConsultationSession.ENDED_BY_SYSTEM,
                ConsultationSession.REASON_INSUFFICIENT_BALANCE, now,
            )
            break
        wallet.balance -= session.per_minute_cost
        session.billed_minutes += 1
        session.total_billed += session.per_minute_cost


def create_session(user):
    return ConsultationSession.objects.create(user=user)


def assign_session(session_id, provider):
    with transaction.atomic():
        session = _lock_session(session_id)
        _change_status(session, ConsultationSession.STATUS_ASSIGNED)
        session.provider = provider
        session.save()
    return session


def accept_session(session_id):
    with transaction.atomic():
        session = _lock_session(session_id)
        _change_status(session, ConsultationSession.STATUS_ACCEPTED)
        session.save()
    return session


def start_session(session_id):
    with transaction.atomic():
        session = _lock_session(session_id)
        _change_status(session, ConsultationSession.STATUS_IN_PROGRESS)

        # Locking the wallet also stops two sessions of the same user starting at the same time
        wallet = Wallet.objects.select_for_update().get(user=session.user)

        already_active = ConsultationSession.objects.filter(
            user=session.user, status=ConsultationSession.STATUS_IN_PROGRESS
        ).exists()
        if already_active:
            raise InvalidAction("You already have a session in progress.")

        cost = session.provider.per_minute_rate
        min_balance = cost * MIN_BALANCE_MINUTES
        if wallet.balance < min_balance:
            raise InvalidAction(
                f"Insufficient balance. At least {min_balance} ({MIN_BALANCE_MINUTES} minutes) "
                f"is needed to start. Current balance: {wallet.balance}."
            )

        session.per_minute_cost = cost  # fixed for the rest of the session
        session.started_at = timezone.now()
        session.save()
    return session


def bill_session(session_id):
    """
    Billing operation that can be called again and again (API or cron command).
    1. Charge all finished minutes that are not charged yet.
    2. If the wallet cannot pay the next minute, end the session now.
    """
    now = timezone.now()
    with transaction.atomic():
        session = _lock_session(session_id)
        if session.status != ConsultationSession.STATUS_IN_PROGRESS:
            raise InvalidAction(f"Only in-progress sessions can be billed. This session is '{session.status}'.")

        wallet = Wallet.objects.select_for_update().get(user=session.user)
        _charge_due_minutes(session, wallet, now)

        next_minute_unpaid = wallet.balance < session.per_minute_cost
        if session.status == ConsultationSession.STATUS_IN_PROGRESS and next_minute_unpaid:
            _complete_session(
                session, ConsultationSession.ENDED_BY_SYSTEM,
                ConsultationSession.REASON_INSUFFICIENT_BALANCE, now,
            )

        wallet.save()
        session.save()
    return session


def end_session(session_id, ended_by):
    """User or provider ends the session. Finished minutes are charged first."""
    now = timezone.now()
    with transaction.atomic():
        session = _lock_session(session_id)
        if not session.can_move_to(ConsultationSession.STATUS_COMPLETED):
            raise InvalidAction(f"Cannot end a session that is '{session.status}'.")

        wallet = Wallet.objects.select_for_update().get(user=session.user)
        _charge_due_minutes(session, wallet, now)

        # It may already be ended by the system if a minute could not be paid
        if session.status == ConsultationSession.STATUS_IN_PROGRESS:
            _complete_session(session, ended_by, f"Ended by {ended_by}", now)

        wallet.save()
        session.save()
    return session


def cancel_session(session_id, cancelled_by):
    """Cancel a session that has not started yet."""
    with transaction.atomic():
        session = _lock_session(session_id)
        _change_status(session, ConsultationSession.STATUS_CANCELLED)
        session.ended_by = cancelled_by
        session.end_reason = f"Cancelled by {cancelled_by}"
        session.ended_at = timezone.now()
        session.save()
    return session
```

### `consultations/serializers.py` (new file)

```python
from rest_framework import serializers

from .models import ConsultationSession


class ConsultationSessionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConsultationSession
        fields = [
            "id", "user", "provider", "status", "per_minute_cost",
            "started_at", "ended_at", "billed_minutes", "total_billed",
            "talk_time_seconds", "ended_by", "end_reason", "created_at",
        ]
        read_only_fields = fields


class AssignSessionSerializer(serializers.Serializer):
    provider_id = serializers.IntegerField()
```

### `consultations/views.py`

```python
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import IsProviderRole, IsUserRole

from . import services
from .models import ConsultationSession
from .serializers import AssignSessionSerializer, ConsultationSessionSerializer


def get_my_session(user, session_id):
    """A user sees only their own sessions; a provider sees only sessions assigned to them."""
    if user.role == User.ROLE_PROVIDER:
        return get_object_or_404(ConsultationSession, id=session_id, provider=user)
    return get_object_or_404(ConsultationSession, id=session_id, user=user)


def ended_by_for(user):
    if user.role == User.ROLE_PROVIDER:
        return ConsultationSession.ENDED_BY_PROVIDER
    return ConsultationSession.ENDED_BY_USER


class SessionListCreateView(APIView):
    def get(self, request):
        if request.user.role == User.ROLE_PROVIDER:
            sessions = ConsultationSession.objects.filter(provider=request.user)
        else:
            sessions = ConsultationSession.objects.filter(user=request.user)
        return Response(ConsultationSessionSerializer(sessions.order_by("-id"), many=True).data)

    def post(self, request):
        if request.user.role != User.ROLE_USER:
            return Response({"detail": "Only USER accounts can create sessions."}, status=status.HTTP_403_FORBIDDEN)

        session = services.create_session(request.user)
        return Response(ConsultationSessionSerializer(session).data, status=status.HTTP_201_CREATED)


class SessionDetailView(APIView):
    def get(self, request, session_id):
        session = get_my_session(request.user, session_id)
        return Response(ConsultationSessionSerializer(session).data)


class AssignSessionView(APIView):
    permission_classes = [IsUserRole]

    def post(self, request, session_id):
        session = get_my_session(request.user, session_id)
        serializer = AssignSessionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        provider = get_object_or_404(User, id=serializer.validated_data["provider_id"], role=User.ROLE_PROVIDER)

        session = services.assign_session(session.id, provider)
        return Response(ConsultationSessionSerializer(session).data)


class AcceptSessionView(APIView):
    permission_classes = [IsProviderRole]

    def post(self, request, session_id):
        session = get_my_session(request.user, session_id)
        session = services.accept_session(session.id)
        return Response(ConsultationSessionSerializer(session).data)


class StartSessionView(APIView):
    permission_classes = [IsUserRole]

    def post(self, request, session_id):
        session = get_my_session(request.user, session_id)
        session = services.start_session(session.id)
        return Response(ConsultationSessionSerializer(session).data)


class EndSessionView(APIView):
    def post(self, request, session_id):
        session = get_my_session(request.user, session_id)
        session = services.end_session(session.id, ended_by_for(request.user))
        return Response(ConsultationSessionSerializer(session).data)


class CancelSessionView(APIView):
    def post(self, request, session_id):
        session = get_my_session(request.user, session_id)
        session = services.cancel_session(session.id, ended_by_for(request.user))
        return Response(ConsultationSessionSerializer(session).data)


class BillSessionView(APIView):
    def post(self, request, session_id):
        session = get_my_session(request.user, session_id)
        session = services.bill_session(session.id)
        return Response(ConsultationSessionSerializer(session).data)
```

### `consultations/urls.py` (new file)

```python
from django.urls import path

from .views import (
    AcceptSessionView,
    AssignSessionView,
    BillSessionView,
    CancelSessionView,
    EndSessionView,
    SessionDetailView,
    SessionListCreateView,
    StartSessionView,
)

urlpatterns = [
    path("", SessionListCreateView.as_view()),
    path("<int:session_id>/", SessionDetailView.as_view()),
    path("<int:session_id>/assign/", AssignSessionView.as_view()),
    path("<int:session_id>/accept/", AcceptSessionView.as_view()),
    path("<int:session_id>/start/", StartSessionView.as_view()),
    path("<int:session_id>/end/", EndSessionView.as_view()),
    path("<int:session_id>/cancel/", CancelSessionView.as_view()),
    path("<int:session_id>/bill/", BillSessionView.as_view()),
]
```

### `consultations/management/commands/bill_active_sessions.py` (new file)

The periodic billing trigger. Run it every minute with cron.

```python
from django.core.management.base import BaseCommand

from consultations.exceptions import InvalidAction
from consultations.models import ConsultationSession
from consultations.services import bill_session


class Command(BaseCommand):
    help = "Bill every in-progress session. Run it every minute (for example with cron)."

    def handle(self, *args, **options):
        session_ids = ConsultationSession.objects.filter(
            status=ConsultationSession.STATUS_IN_PROGRESS
        ).values_list("id", flat=True)

        for session_id in session_ids:
            try:
                session = bill_session(session_id)
            except InvalidAction:
                continue  # the session ended between the query and the billing
            self.stdout.write(
                f"Session {session.id}: {session.billed_minutes} minutes billed, status = {session.status}"
            )
```

---

## Step 9: Migrations

```bash
python manage.py makemigrations accounts wallet consultations
python manage.py migrate
python manage.py check
```

Expected: three `0001_initial.py` migrations are created, migrate prints `OK` for each one, and
`check` prints `System check identified no issues`.

---

## Step 10: Tests

Replace the three `tests.py` files. Tests do not wait in real time: they move
`started_at` into the past to simulate minutes passing.

### `accounts/tests.py`

```python
from rest_framework.test import APITestCase

from wallet.models import Wallet

from .models import User


class AccountTests(APITestCase):
    def test_register_user_creates_wallet_and_token(self):
        response = self.client.post(
            "/api/accounts/register/",
            {"username": "ravi", "password": "pass1234", "role": "USER"},
        )
        self.assertEqual(response.status_code, 201)
        self.assertIn("token", response.data)
        self.assertTrue(Wallet.objects.filter(user__username="ravi").exists())

    def test_provider_needs_per_minute_rate(self):
        response = self.client.post(
            "/api/accounts/register/",
            {"username": "doc", "password": "pass1234", "role": "PROVIDER"},
        )
        self.assertEqual(response.status_code, 400)

    def test_login_returns_token(self):
        User.objects.create_user(username="ravi", password="pass1234")
        response = self.client.post("/api/accounts/login/", {"username": "ravi", "password": "pass1234"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("token", response.data)
```

### `wallet/tests.py` (required test 5: duplicate callback)

```python
from decimal import Decimal

from rest_framework.test import APIClient, APITestCase

from accounts.models import User

from .models import RechargeTransaction, Wallet


class WalletTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="user1", password="pass1234", role=User.ROLE_USER)
        self.wallet = Wallet.objects.create(user=self.user)
        self.user_client = APIClient()
        self.user_client.force_authenticate(user=self.user)

    def initiate_recharge(self, amount):
        response = self.user_client.post("/api/wallet/recharge/", {"amount": amount})
        self.assertEqual(response.status_code, 201)
        return response.data["reference"]

    def send_callback(self, reference, status):
        # Webhook is called without any login, like a real gateway
        return APIClient().post("/api/wallet/recharge/callback/", {"reference": reference, "status": status})

    def test_view_balance(self):
        response = self.user_client.get("/api/wallet/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Decimal(response.data["balance"]), Decimal("0.00"))

    def test_successful_recharge_credits_wallet(self):
        reference = self.initiate_recharge("500.00")
        response = self.send_callback(reference, "success")

        self.assertEqual(response.status_code, 200)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.balance, Decimal("500.00"))

    def test_failed_recharge_does_not_credit_wallet(self):
        reference = self.initiate_recharge("500.00")
        self.send_callback(reference, "failed")

        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.balance, Decimal("0.00"))
        self.assertEqual(RechargeTransaction.objects.get(reference=reference).status, "failed")

    # Required test 5
    def test_duplicate_success_callback_credits_wallet_only_once(self):
        reference = self.initiate_recharge("500.00")

        first = self.send_callback(reference, "success")
        second = self.send_callback(reference, "success")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.balance, Decimal("500.00"))

    def test_callback_with_unknown_reference_returns_404(self):
        response = self.send_callback("11111111-1111-1111-1111-111111111111", "success")
        self.assertEqual(response.status_code, 404)
```

### `consultations/tests.py` (required tests 1, 2, 3, 4 and 6 plus extra rules)

```python
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from accounts.models import User
from wallet.models import Wallet

from .models import ConsultationSession


class SessionTestBase(APITestCase):
    """Shared helpers. Provider rate is 50 per minute, so the minimum to start is 250."""

    def setUp(self):
        self.user = User.objects.create_user(username="user1", password="pass1234", role=User.ROLE_USER)
        self.wallet = Wallet.objects.create(user=self.user)
        self.provider = User.objects.create_user(
            username="provider1", password="pass1234",
            role=User.ROLE_PROVIDER, per_minute_rate=Decimal("50.00"),
        )
        self.user_client = self.client_for(self.user)
        self.provider_client = self.client_for(self.provider)

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def recharge(self, amount):
        """Recharge through the real API: initiate, then success callback."""
        response = self.user_client.post("/api/wallet/recharge/", {"amount": amount})
        APIClient().post(
            "/api/wallet/recharge/callback/",
            {"reference": response.data["reference"], "status": "success"},
        )

    def create_accepted_session(self):
        response = self.user_client.post("/api/sessions/")
        session_id = response.data["id"]
        self.user_client.post(f"/api/sessions/{session_id}/assign/", {"provider_id": self.provider.id})
        self.provider_client.post(f"/api/sessions/{session_id}/accept/")
        return session_id

    def start_session(self, session_id):
        return self.user_client.post(f"/api/sessions/{session_id}/start/")

    def pretend_session_started_ago(self, session_id, minutes, seconds=0):
        """Move started_at into the past so we do not have to wait in tests."""
        ConsultationSession.objects.filter(id=session_id).update(
            started_at=timezone.now() - timedelta(minutes=minutes, seconds=seconds)
        )

    def bill(self, session_id):
        return self.user_client.post(f"/api/sessions/{session_id}/bill/")

    def wallet_balance(self):
        self.wallet.refresh_from_db()
        return self.wallet.balance


class RequiredScenarioTests(SessionTestBase):
    # Required test 1
    def test_cannot_start_session_with_less_than_5_minutes_balance(self):
        self.recharge("200.00")  # needs 5 x 50 = 250
        session_id = self.create_accepted_session()

        response = self.start_session(session_id)

        self.assertEqual(response.status_code, 400)
        self.assertIn("Insufficient balance", response.data["detail"])
        session = ConsultationSession.objects.get(id=session_id)
        self.assertEqual(session.status, ConsultationSession.STATUS_ACCEPTED)
        self.assertEqual(self.wallet_balance(), Decimal("200.00"))

    # Required test 2
    def test_happy_path(self):
        self.recharge("500.00")
        session_id = self.create_accepted_session()
        response = self.start_session(session_id)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], ConsultationSession.STATUS_IN_PROGRESS)

        self.pretend_session_started_ago(session_id, minutes=2, seconds=10)
        response = self.bill(session_id)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["billed_minutes"], 2)

        response = self.user_client.post(f"/api/sessions/{session_id}/end/")
        self.assertEqual(response.status_code, 200)

        session = ConsultationSession.objects.get(id=session_id)
        self.assertEqual(session.status, ConsultationSession.STATUS_COMPLETED)
        self.assertEqual(session.ended_by, ConsultationSession.ENDED_BY_USER)
        self.assertEqual(session.billed_minutes, 2)
        self.assertEqual(session.total_billed, Decimal("100.00"))
        self.assertEqual(self.wallet_balance(), Decimal("400.00"))

    # Required test 3 (same numbers as the assignment example: 40 left, 50 per minute)
    def test_session_auto_ends_when_balance_runs_out(self):
        self.recharge("290.00")
        session_id = self.create_accepted_session()
        self.start_session(session_id)

        self.pretend_session_started_ago(session_id, minutes=5, seconds=5)
        response = self.bill(session_id)  # 5 minutes x 50 = 250 charged, 40 left

        self.assertEqual(response.status_code, 200)
        session = ConsultationSession.objects.get(id=session_id)
        self.assertEqual(session.status, ConsultationSession.STATUS_COMPLETED)
        self.assertEqual(session.ended_by, ConsultationSession.ENDED_BY_SYSTEM)
        self.assertEqual(session.end_reason, ConsultationSession.REASON_INSUFFICIENT_BALANCE)
        self.assertEqual(session.billed_minutes, 5)
        self.assertGreaterEqual(session.talk_time_seconds, 305)
        self.assertEqual(self.wallet_balance(), Decimal("40.00"))

    def test_late_billing_never_makes_wallet_negative(self):
        self.recharge("300.00")
        session_id = self.create_accepted_session()
        self.start_session(session_id)

        # Billing was not called for 10 minutes, but money covers only 6
        self.pretend_session_started_ago(session_id, minutes=10)
        self.bill(session_id)

        session = ConsultationSession.objects.get(id=session_id)
        self.assertEqual(session.status, ConsultationSession.STATUS_COMPLETED)
        self.assertEqual(session.ended_by, ConsultationSession.ENDED_BY_SYSTEM)
        self.assertEqual(session.billed_minutes, 6)
        self.assertEqual(self.wallet_balance(), Decimal("0.00"))

    # Required test 4
    def test_ending_session_before_start_returns_400(self):
        self.recharge("500.00")
        session_id = self.create_accepted_session()

        response = self.user_client.post(f"/api/sessions/{session_id}/end/")

        self.assertEqual(response.status_code, 400)
        self.assertIn("Cannot end a session", response.data["detail"])

    def test_starting_unassigned_session_returns_400(self):
        self.recharge("500.00")
        session_id = self.user_client.post("/api/sessions/").data["id"]

        response = self.start_session(session_id)

        self.assertEqual(response.status_code, 400)

    # Required test 6
    def test_duplicate_billing_does_not_charge_twice(self):
        self.recharge("500.00")
        session_id = self.create_accepted_session()
        self.start_session(session_id)
        self.pretend_session_started_ago(session_id, minutes=1, seconds=5)

        self.bill(session_id)
        self.bill(session_id)
        self.bill(session_id)

        session = ConsultationSession.objects.get(id=session_id)
        self.assertEqual(session.billed_minutes, 1)
        self.assertEqual(self.wallet_balance(), Decimal("450.00"))


class ExtraRuleTests(SessionTestBase):
    def test_user_cannot_have_two_sessions_in_progress(self):
        self.recharge("1000.00")
        first_id = self.create_accepted_session()
        second_id = self.create_accepted_session()
        self.start_session(first_id)

        response = self.start_session(second_id)

        self.assertEqual(response.status_code, 400)
        self.assertIn("already have a session", response.data["detail"])

    def test_provider_can_end_session(self):
        self.recharge("500.00")
        session_id = self.create_accepted_session()
        self.start_session(session_id)

        response = self.provider_client.post(f"/api/sessions/{session_id}/end/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["ended_by"], ConsultationSession.ENDED_BY_PROVIDER)

    def test_per_minute_cost_is_fixed_after_start(self):
        self.recharge("500.00")
        session_id = self.create_accepted_session()
        self.start_session(session_id)

        # Provider raises the price while the session is running
        self.provider.per_minute_rate = Decimal("100.00")
        self.provider.save()

        self.pretend_session_started_ago(session_id, minutes=1, seconds=5)
        self.bill(session_id)

        self.assertEqual(self.wallet_balance(), Decimal("450.00"))

    def test_only_provider_can_accept(self):
        session_id = self.user_client.post("/api/sessions/").data["id"]
        self.user_client.post(f"/api/sessions/{session_id}/assign/", {"provider_id": self.provider.id})

        response = self.user_client.post(f"/api/sessions/{session_id}/accept/")

        self.assertEqual(response.status_code, 403)

    def test_cancel_before_start(self):
        session_id = self.create_accepted_session()

        response = self.user_client.post(f"/api/sessions/{session_id}/cancel/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], ConsultationSession.STATUS_CANCELLED)

    def test_billing_a_completed_session_returns_400(self):
        self.recharge("500.00")
        session_id = self.create_accepted_session()
        self.start_session(session_id)
        self.user_client.post(f"/api/sessions/{session_id}/end/")

        response = self.bill(session_id)

        self.assertEqual(response.status_code, 400)
```

Run all tests:

```bash
python manage.py test -v 2
```

Expected result: **`Ran 21 tests ... OK`**.

> **Claude CLI:** if a test fails, fix the code (not the test's expected numbers) and run again.
> The expected numbers in the tests come from the assignment rules.

---

## Step 11: Manual check with curl (optional)

Start the server in one terminal:

```bash
python manage.py runserver
```

In another terminal (replace the values in `< >` with values from the responses):

```bash
B=http://127.0.0.1:8000/api

# 1. Register a user and a provider (each response contains a token)
curl -X POST $B/accounts/register/ -d username=asha -d password=pass1234 -d role=USER
curl -X POST $B/accounts/register/ -d username=drmehta -d password=pass1234 -d role=PROVIDER -d per_minute_rate=50

# 2. Recharge 500 and send the callback twice (wallet is credited once)
curl -X POST $B/wallet/recharge/ -H "Authorization: Token <USER_TOKEN>" -d amount=500
curl -X POST $B/wallet/recharge/callback/ -d reference=<REFERENCE> -d status=success
curl -X POST $B/wallet/recharge/callback/ -d reference=<REFERENCE> -d status=success
curl $B/wallet/ -H "Authorization: Token <USER_TOKEN>"

# 3. Session flow
curl -X POST $B/sessions/ -H "Authorization: Token <USER_TOKEN>"
curl -X POST $B/sessions/<ID>/end/ -H "Authorization: Token <USER_TOKEN>"        # 400: not started yet
curl -X POST $B/sessions/<ID>/assign/ -H "Authorization: Token <USER_TOKEN>" -d provider_id=<PROVIDER_ID>
curl -X POST $B/sessions/<ID>/accept/ -H "Authorization: Token <PROVIDER_TOKEN>"
curl -X POST $B/sessions/<ID>/start/ -H "Authorization: Token <USER_TOKEN>"
# wait a minute or two, then:
curl -X POST $B/sessions/<ID>/bill/ -H "Authorization: Token <USER_TOKEN>"
python manage.py bill_active_sessions
curl -X POST $B/sessions/<ID>/end/ -H "Authorization: Token <USER_TOKEN>"
```

### API summary

| Method | URL | Who | Body |
|---|---|---|---|
| POST | `/api/accounts/register/` | anyone | `username`, `password`, `role`, `per_minute_rate` (providers) |
| POST | `/api/accounts/login/` | anyone | `username`, `password` |
| GET | `/api/accounts/providers/` | logged in | - |
| GET | `/api/wallet/` | USER | - |
| POST | `/api/wallet/recharge/` | USER | `amount` |
| POST | `/api/wallet/recharge/callback/` | no auth (mock gateway) | `reference`, `status` (`success` / `failed`) |
| GET / POST | `/api/sessions/` | list: both / create: USER | - |
| GET | `/api/sessions/<id>/` | owner | - |
| POST | `/api/sessions/<id>/assign/` | USER | `provider_id` |
| POST | `/api/sessions/<id>/accept/` | PROVIDER | - |
| POST | `/api/sessions/<id>/start/` | USER | - |
| POST | `/api/sessions/<id>/bill/` | owner | - |
| POST | `/api/sessions/<id>/end/` | USER or PROVIDER | - |
| POST | `/api/sessions/<id>/cancel/` | USER or PROVIDER | - |

---

## Step 12: Design document (state diagram, ER diagram, decisions)

Create `docs/DESIGN.md` with exactly this content:

````markdown
# Design Notes

## 1. Session state diagram

```mermaid
stateDiagram-v2
    [*] --> unassigned : user creates session
    unassigned --> assigned : user assigns provider
    assigned --> accepted_by_provider : provider accepts
    accepted_by_provider --> in_progress : user starts (needs 5 x per-minute cost)
    in_progress --> completed : user ends
    in_progress --> completed : provider ends
    in_progress --> completed : system ends (Insufficient Balance)
    unassigned --> cancelled : user / provider cancels
    assigned --> cancelled : user / provider cancels
    accepted_by_provider --> cancelled : user / provider cancels
    completed --> [*]
    cancelled --> [*]
```

Any move that is not drawn above returns **HTTP 400** with a message such as
`Cannot move session from 'unassigned' to 'completed'.`

## 2. ER diagram

```mermaid
erDiagram
    USER ||--o| WALLET : has
    USER ||--o{ RECHARGE_TRANSACTION : makes
    USER ||--o{ CONSULTATION_SESSION : "books (as user)"
    USER ||--o{ CONSULTATION_SESSION : "serves (as provider)"

    USER {
        int id PK
        string username
        string role "USER or PROVIDER"
        decimal per_minute_rate "providers only"
    }
    WALLET {
        int id PK
        int user_id FK "unique"
        decimal balance "CHECK balance >= 0"
        datetime updated_at
    }
    RECHARGE_TRANSACTION {
        int id PK
        int user_id FK
        decimal amount
        uuid reference "unique"
        string status "pending / success / failed"
    }
    CONSULTATION_SESSION {
        int id PK
        int user_id FK
        int provider_id FK
        string status
        decimal per_minute_cost "fixed at start"
        datetime started_at
        datetime ended_at
        int billed_minutes
        decimal total_billed
        int talk_time_seconds
        string ended_by "user / provider / system"
        string end_reason
    }
```

## 3. Important implementation decisions

1. **Money is `Decimal`, never `float`.** All amounts use `DecimalField(decimal_places=2)`.
2. **Row locks for every money or state change.** Each service function runs inside
   `transaction.atomic()` and reads the session/wallet with `select_for_update()`.
   Two requests at the same time for the same wallet or session wait for each other
   instead of both reading an old balance.
3. **State machine is one dictionary.** `ConsultationSession.ALLOWED_TRANSITIONS` lists the
   allowed next states. Every change goes through `_change_status()`, which raises
   `InvalidAction` (HTTP 400) for anything else.
4. **Recharge callback is idempotent.** The recharge row is locked and the wallet is credited
   only while the recharge is still `pending`. A repeated callback finds `success`
   and changes nothing (still returns 200, so the gateway stops retrying).
5. **Billing counts finished minutes.** `finished_minutes = (now - started_at) // 60`.
   `billed_minutes` stores how many are already paid, so the loop only charges the
   difference. Calling billing twice for the same minute charges nothing the second time.
   A partly used last minute is not charged.
6. **Per-minute cost is copied at start.** `per_minute_cost` is taken from the provider's rate
   when the session starts. Later changes to the provider's rate do not affect it.
7. **Insufficient balance has two checks.**
   - While charging finished minutes: if a minute cannot be paid, the session ends at once
     (this covers billing that ran late).
   - After charging: if the remaining balance cannot pay the *next* minute, the session ends
     now, so the user never talks for a minute they cannot pay for.
   In both cases `ended_by = system`, `end_reason = "Insufficient Balance"`, nothing more is
   deducted, and `billed_minutes` / `talk_time_seconds` are saved.
8. **Wallet can never be negative.** The code checks before every deduction, and the database
   has a `CHECK (balance >= 0)` constraint as a second safety net.
9. **Only one in-progress session per user.** Checked in `start_session()` (while the wallet row is
   locked) and backed by a partial unique constraint in PostgreSQL.
10. **How billing is triggered.** `POST /api/sessions/<id>/bill/` bills one session, and
    `python manage.py bill_active_sessions` bills all running sessions (run every minute with cron).
    No Celery or background worker, as allowed by the assignment.
11. **Authentication.** DRF Token authentication. The `role` field on the custom `User` model
    decides USER vs PROVIDER permissions.
12. **Mock webhook is open.** `/api/wallet/recharge/callback/` needs no login because a payment
    gateway has no user token. A real gateway integration would verify its signature here.
13. **Tests do not wait in real time.** They move `started_at` into the past to simulate minutes passing.
````

---

## Step 13: Final README for the repository

This guide is not the README the reviewers should read. Do this:

1. Move this guide: `mv README.md docs/BUILD_GUIDE.md`
2. Create a new `README.md` with exactly this content:

````markdown
# Wallet-Based Per-Minute Session Billing (Django + DRF + PostgreSQL)

Backend for paid 1:1 consultation sessions: a prepaid wallet, a mock recharge with an
idempotent callback, a session state machine and per-minute billing that ends the
session automatically when the wallet runs out.

## Tech stack

- Python 3.11+
- Django 5.2, Django REST Framework (simple `APIView` classes)
- PostgreSQL
- DRF Token authentication (roles: `USER`, `PROVIDER`)

## Project structure

```
config/          settings and root urls
accounts/        custom User (role, per_minute_rate), register / login / providers
wallet/          Wallet, RechargeTransaction, recharge + callback APIs
consultations/   ConsultationSession, state machine, billing (services.py), APIs, cron command
docs/DESIGN.md   state diagram, ER diagram, implementation decisions
```

## Setup

```bash
git clone <repo-url>
cd wallet_billing
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

Create the database (run in `psql` as the postgres superuser):

```sql
CREATE USER wallet_user WITH PASSWORD 'wallet_pass' CREATEDB;
CREATE DATABASE wallet_billing OWNER wallet_user;
```

`CREATEDB` is needed because Django creates a separate test database when tests run.

Database settings are read from environment variables (defaults in brackets):
`DB_NAME` (wallet_billing), `DB_USER` (wallet_user), `DB_PASSWORD` (wallet_pass),
`DB_HOST` (localhost), `DB_PORT` (5432).

```bash
python manage.py migrate
python manage.py runserver
```

## Run the tests

```bash
python manage.py test -v 2
```

| Required scenario | Test |
|---|---|
| 1. Insufficient balance to start | `consultations.tests.RequiredScenarioTests.test_cannot_start_session_with_less_than_5_minutes_balance` |
| 2. Happy path | `consultations.tests.RequiredScenarioTests.test_happy_path` |
| 3. Balance runs out | `consultations.tests.RequiredScenarioTests.test_session_auto_ends_when_balance_runs_out` |
| 4. Invalid transition returns 400 | `consultations.tests.RequiredScenarioTests.test_ending_session_before_start_returns_400` |
| 5. Duplicate recharge callback | `wallet.tests.WalletTests.test_duplicate_success_callback_credits_wallet_only_once` |
| 6. Duplicate billing | `consultations.tests.RequiredScenarioTests.test_duplicate_billing_does_not_charge_twice` |

## API endpoints

All endpoints except register, login and the recharge callback need the header
`Authorization: Token <token>`.

| Method | URL | Who | Purpose |
|---|---|---|---|
| POST | `/api/accounts/register/` | anyone | Register (`username`, `password`, `role`, `per_minute_rate` for providers) |
| POST | `/api/accounts/login/` | anyone | Get token |
| GET | `/api/accounts/providers/` | logged in | List providers |
| GET | `/api/wallet/` | USER | View balance |
| POST | `/api/wallet/recharge/` | USER | Start mock recharge (`amount`) |
| POST | `/api/wallet/recharge/callback/` | gateway (no auth) | Mock webhook (`reference`, `status`) |
| GET / POST | `/api/sessions/` | USER / both | List my sessions / create a session |
| GET | `/api/sessions/<id>/` | owner | Session detail |
| POST | `/api/sessions/<id>/assign/` | USER | Assign a provider (`provider_id`) |
| POST | `/api/sessions/<id>/accept/` | PROVIDER | Accept |
| POST | `/api/sessions/<id>/start/` | USER | Start (needs 5 x per-minute cost) |
| POST | `/api/sessions/<id>/bill/` | owner | Bill finished minutes |
| POST | `/api/sessions/<id>/end/` | USER or PROVIDER | End |
| POST | `/api/sessions/<id>/cancel/` | USER or PROVIDER | Cancel before start |

## Periodic billing

```bash
python manage.py bill_active_sessions
```

Run it every minute with cron, for example:
`* * * * * cd /path/to/wallet_billing && venv/bin/python manage.py bill_active_sessions`

## Design

See [docs/DESIGN.md](docs/DESIGN.md) for the state diagram, the ER diagram and the
important implementation decisions.

## AI tool usage

AI tools were used while building this project: Claude (Anthropic) helped plan the
structure, draft code and tests, and write documentation. I reviewed, ran and tested all
the code, and I can explain every part of it.
````

> Before submitting, I (the developer) will review the "AI tool usage" section and edit it if needed.

---

## Step 14: Git

```bash
git init
git add .
git commit -m "Wallet-based per-minute session billing with Django, DRF and PostgreSQL"
```

> **Claude CLI:** do not add a remote and do not push. I will push it to my own repository.

---

## Final checklist (assignment requirement -> where it is done)

| Requirement | Where |
|---|---|
| Wallet per user, view balance | `wallet/models.py` `Wallet`, `WalletView` |
| Mock recharge + callback, statuses pending/success/failed | `RechargeTransaction`, `wallet/services.py` |
| Duplicate callback credits once | `process_recharge_callback()` (row lock + only while pending) |
| Wallet never negative | check in `_charge_due_minutes()` + DB `CheckConstraint` |
| Minimum 5 x per-minute cost to start | `start_session()` |
| State machine, invalid move = 400 | `ALLOWED_TRANSITIONS`, `_change_status()`, `InvalidAction` |
| Assign / accept / start / user end / provider end / system end | `consultations/services.py` + views |
| One in_progress session per user | `start_session()` + DB `UniqueConstraint` |
| Per-minute cost fixed at start | `session.per_minute_cost` set in `start_session()` |
| Billing tracks time/amount, no double charge | `billed_minutes`, `total_billed`, `_charge_due_minutes()` |
| Periodic billing trigger | `POST /api/sessions/<id>/bill/` + `bill_active_sessions` command |
| Auto-end on insufficient balance, reason saved, talk time saved | `bill_session()`, `_complete_session()` |
| USER / PROVIDER roles, token auth | `accounts` app, `IsUserRole`, `IsProviderRole` |
| 6 required tests | `wallet/tests.py`, `consultations/tests.py` |
| README, diagrams, decisions, AI disclosure | `README.md`, `docs/DESIGN.md` |
