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
