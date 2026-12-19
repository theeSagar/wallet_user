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
