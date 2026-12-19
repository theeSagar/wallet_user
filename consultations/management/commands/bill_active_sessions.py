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
