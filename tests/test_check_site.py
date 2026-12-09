"""Local-only consistency checks that must not run against CI fixture IDs."""

import pytest

from check_site import validate_editorial_person_ids


@pytest.mark.parametrize(
    "field",
    ["person_biographies", "person_married_names"],
)
def test_editorial_person_ids_must_exist(field):
    with pytest.raises(ValueError, match=field):
        validate_editorial_person_ids({field: {"missing-id": "текст"}}, {"t01": object()})


def test_editorial_person_ids_accept_known_people():
    validate_editorial_person_ids(
        {
            "person_biographies": {"t01": "текст"},
            "person_married_names": {"t02": "текст"},
        },
        {"t01": object(), "t02": object()},
    )
