"""
title: Unit — decoded JSON depth validation
kind: tests
layer: backend
summary: Checks scalar, list, object and mixed container depths through backend.util, including empty containers and a wide shallow value.
"""

import pytest

from backend.util import JSON_MAX_DEPTH, JsonTooDeep, check_json_depth

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("value", [None, "[[[", 1, True])
def test_scalars_have_zero_container_depth(value):
    assert check_json_depth(value, 0) is None


@pytest.mark.parametrize("value", [[], {}, [1], {"x": 1}])
def test_the_root_container_counts_even_when_empty(value):
    assert check_json_depth(value, 1) is None
    with pytest.raises(JsonTooDeep):
        check_json_depth(value, 0)


@pytest.mark.parametrize("leaf", [[], {}])
def test_mixed_containers_check_every_branch(leaf):
    value = {"shallow": 0, "deep": [{"leaf": leaf}], "last": []}
    assert check_json_depth(value, 4) is None
    with pytest.raises(JsonTooDeep):
        check_json_depth(value, 3)


def test_width_does_not_count_as_depth():
    assert check_json_depth([{} for _ in range(1000)], 2) is None


def test_the_default_limit_is_keels_own_and_matches_the_scripts_limit():
    from scripts import config_loader

    assert JSON_MAX_DEPTH == config_loader.JSON_MAX_DEPTH
    assert check_json_depth(_nest(JSON_MAX_DEPTH)) is None
    with pytest.raises(JsonTooDeep):
        check_json_depth(_nest(JSON_MAX_DEPTH + 1))


def _nest(depth):
    value: object = 0
    for _ in range(depth):
        value = [value]
    return value
