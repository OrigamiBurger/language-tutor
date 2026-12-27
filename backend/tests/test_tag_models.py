"""T-1a-7: HIST-1 tag storage/filtering; 1a decision 6 (lowercase
normalization, safe delete — sessions and other tags survive)."""

import pytest

from sessions.models import Session, Tag


@pytest.mark.django_db
def test_tag_normalization_filter_and_safe_delete():
    """T-1a-7: get_or_create dedupes case-insensitively; filtering works; tag delete is safe."""
    first, created_first = Tag.objects.get_or_create(name="Verbs")
    second, created_second = Tag.objects.get_or_create(name="verbs")
    assert created_first is True
    assert created_second is False
    assert Tag.objects.count() == 1
    assert second.name == "verbs"  # lowercase-normalized (decision 6)
    assert first.pk == second.pk

    other, _ = Tag.objects.get_or_create(name="Food")
    s1 = Session.objects.create(title="one")
    s2 = Session.objects.create(title="two")
    s1.tags.add(second)
    s1.tags.add(other)
    s2.tags.add(second)

    # Filter sessions by tag works (HIST-1).
    assert list(Session.objects.filter(tags=second).order_by("pk")) == [s1, s2]

    # Deleting the tag removes only its through-rows.
    second.delete()
    assert not Tag.objects.filter(name="verbs").exists()
    assert Session.objects.count() == 2  # sessions survive
    assert list(s1.tags.all()) == [other]  # their other tags intact
    assert s2.tags.count() == 0
