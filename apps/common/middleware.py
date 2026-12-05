import logging
import re
import time
import uuid

from .logging import request_id_var

logger = logging.getLogger("apps.request")
_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class RequestLogMiddleware:
    """Assigns a request id (honouring a sane incoming X-Request-ID), times the request
    and writes one structured access-log line per request."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.headers.get("X-Request-ID", "")
        rid = incoming if _SAFE_ID.match(incoming) else uuid.uuid4().hex
        token = request_id_var.set(rid)
        start = time.perf_counter()
        try:
            response = self.get_response(request)
        except Exception:
            logger.exception("%s %s -> unhandled exception", request.method, request.path)
            raise
        else:
            elapsed_ms = (time.perf_counter() - start) * 1000
            user = getattr(request, "user", None)
            uid = user.pk if user is not None and user.is_authenticated else "anon"
            level = logging.WARNING if response.status_code >= 400 else logging.INFO
            logger.log(
                level, "%s %s -> %s in %.1fms user=%s",
                request.method, request.path, response.status_code, elapsed_ms, uid,
            )
            response["X-Request-ID"] = rid
            return response
        finally:
            request_id_var.reset(token)
