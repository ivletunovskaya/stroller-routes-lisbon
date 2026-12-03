import pytest

from stroller.stairs import is_street_stair


@pytest.mark.parametrize(
    ("tags", "street"),
    [
        ({}, True),
        ({"name": "Calçada do Duque"}, True),
        ({"indoor": "no", "covered": "no"}, True),
        ({"level": "0"}, True),
        ({"conveying": "no"}, True),
        ({"indoor": "yes"}, False),
        ({"indoor": "corridor"}, False),
        ({"level": "0;-1"}, False),  # metro entrance on Praça da Figueira
        ({"level": "-1"}, False),
        ({"conveying": "yes"}, False),
    ],
)
def test_street_stairs_are_kept_and_indoor_ones_dropped(tags, street):
    assert is_street_stair(tags) is street
