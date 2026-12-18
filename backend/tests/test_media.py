"""T-0b-6: media path configurable + degraded health (0b exit check).

override_settings(MEDIA_ROOT=tmp) → default-storage write lands under it and
the dir is auto-created; default MEDIA_ROOT resolves to backend/media
(BASE_DIR rule, decision 5); read-only media path → health 200 degraded
with components.media == "error".
"""

import os
from pathlib import Path

import pytest
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import override_settings

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.mark.django_db
def test_media_root_configurable_and_degraded_health(client, tmp_path):
    # Default MEDIA_ROOT resolves to backend/media.
    assert Path(settings.MEDIA_ROOT) == BACKEND_DIR / "media"

    # Configurable root: writes land under it; the dir is auto-created.
    media = tmp_path / "media"
    with override_settings(MEDIA_ROOT=media):
        name = default_storage.save("probe.txt", ContentFile(b"probe"))
        assert default_storage.path(name) == str(media / "probe.txt")
    assert media.is_dir()

    # Read-only media path → health 200 degraded, components.media error.
    read_only = tmp_path / "read-only-media"
    read_only.mkdir()
    os.chmod(read_only, 0o555)
    try:
        with override_settings(MEDIA_ROOT=read_only):
            response = client.get("/api/health")
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "degraded"
            assert data["components"]["media"] == "error"
            assert data["components"]["db"] == "ok"
    finally:
        os.chmod(read_only, 0o755)
