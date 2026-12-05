import contextvars
import logging

request_id_var = contextvars.ContextVar("request_id", default="-")


class RequestIDFilter(logging.Filter):
    """Stamps every log record with the id of the request being handled."""

    def filter(self, record):
        record.request_id = request_id_var.get()
        return True
