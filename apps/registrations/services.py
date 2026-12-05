import logging

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.events.models import Event

from .exceptions import AlreadyRegistered, EventFull, RegistrationClosed
from .models import Registration

logger = logging.getLogger(__name__)


def register_user(event_id, user) -> Registration:
    """Register `user` for the event, enforcing capacity and uniqueness.

    The event row is locked (SELECT ... FOR UPDATE) for the whole transaction, so
    concurrent requests for the last seat are serialised: exactly one wins, the rest
    get a clean 409 instead of overbooking the event.
    """
    with transaction.atomic():
        event = Event.objects.select_for_update().get(pk=event_id)

        if event.status != Event.Status.PUBLISHED:
            raise RegistrationClosed(f"Registration is closed: the event is {event.status}.")
        if event.end_time <= timezone.now():
            raise RegistrationClosed("Registration is closed: the event has already ended.")

        existing = Registration.objects.filter(event=event, user=user).first()
        if existing and existing.status == Registration.Status.CONFIRMED:
            logger.info("duplicate registration blocked event=%s user=%s", event.pk, user.pk)
            raise AlreadyRegistered()

        confirmed = event.registrations.filter(status=Registration.Status.CONFIRMED).count()
        if confirmed >= event.capacity:
            logger.warning("event full, registration rejected event=%s user=%s capacity=%s",
                           event.pk, user.pk, event.capacity)
            raise EventFull()

        if existing:  # re-registering after a cancellation reuses the same row
            existing.status = Registration.Status.CONFIRMED
            existing.cancelled_at = None
            existing.save(update_fields=["status", "cancelled_at"])
            logger.info("registration reactivated event=%s user=%s", event.pk, user.pk)
            return existing
        reg = Registration.objects.create(event=event, user=user)
        logger.info(
            "registration created event=%s user=%s seat=%s/%s", event.pk, user.pk, confirmed + 1, event.capacity
        )
        return reg


def cancel_registration(event_id, user) -> Registration:
    with transaction.atomic():
        reg = (
            Registration.objects.select_for_update()
            .filter(event_id=event_id, user=user, status=Registration.Status.CONFIRMED)
            .first()
        )
        if not reg:
            raise NotFound("You have no active registration for this event.")
        reg.status = Registration.Status.CANCELLED
        reg.cancelled_at = timezone.now()
        reg.save(update_fields=["status", "cancelled_at"])
        logger.info("registration cancelled event=%s user=%s", event_id, user.pk)
        return reg
