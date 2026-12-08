"""Rules for event cover photos."""
import uuid
from pathlib import Path

from django.core.exceptions import ValidationError

MAX_COVER_BYTES = 2 * 1024 * 1024
ALLOWED_EXTENSIONS = ("jpg", "jpeg", "png", "webp")


def cover_upload_to(instance, filename):
    # Random name: never trust the client's filename, and URLs cannot be guessed.
    return f"covers/{uuid.uuid4().hex}{Path(filename).suffix.lower()}"


def validate_cover_size(file):
    if getattr(file, "_committed", False):  # already stored, nothing new was uploaded
        return
    if file.size > MAX_COVER_BYTES:
        raise ValidationError("The photo must be 2 MB or smaller.")
