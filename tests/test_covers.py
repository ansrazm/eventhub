from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from .conftest import client_for

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def upload(name="photo.png", content=None):
    if content is None:
        buffer = BytesIO()
        Image.new("RGB", (8, 8), "purple").save(buffer, "PNG")
        content = buffer.getvalue()
    return SimpleUploadedFile(name, content, content_type="image/png")


def patch_cover(organizer, event, file):
    return client_for(organizer).patch(f"/api/v1/events/{event.pk}/", {"cover": file}, format="multipart")


def test_owner_uploads_cover_with_a_random_name(organizer, event):
    assert patch_cover(organizer, event, upload()).status_code == 200
    event.refresh_from_db()
    assert event.cover.name.startswith("covers/") and "photo" not in event.cover.name


@pytest.mark.parametrize("file", [
    upload("fake.png", b"<script>alert(1)</script>"),
    upload("big.png", upload().read() + b"0" * (2 * 1024 * 1024)),
    upload("photo.gif"),
])
def test_bad_uploads_are_rejected(organizer, event, file):
    response = patch_cover(organizer, event, file)
    assert response.status_code == 400 and "cover" in response.json()
