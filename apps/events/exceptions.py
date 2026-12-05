from rest_framework import status
from rest_framework.exceptions import APIException


class ScheduleConflict(APIException):
    """409: the request is well-formed but clashes with the existing schedule."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "The requested time slot conflicts with the existing schedule."
    default_code = "schedule_conflict"
