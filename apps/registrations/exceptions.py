from rest_framework import status
from rest_framework.exceptions import APIException


class RegistrationConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Registration conflict."
    default_code = "registration_conflict"


class EventFull(RegistrationConflict):
    default_detail = "This event is full."
    default_code = "event_full"


class AlreadyRegistered(RegistrationConflict):
    default_detail = "You are already registered for this event."
    default_code = "already_registered"


class RegistrationClosed(RegistrationConflict):
    default_detail = "Registration is closed for this event."
    default_code = "registration_closed"
