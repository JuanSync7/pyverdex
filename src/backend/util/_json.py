"""
title: Decoded JSON depth validation
layer: backend
public_api: no
summary: Checks decoded JSON containers iteratively against a caller's depth limit; excessive nesting raises JsonTooDeep before recursive consumers run.
"""

from collections.abc import Iterator

# keel's own limit, not the interpreter's: decoder recursion depth differs by
# release (2000 nested arrays raise on 3.11 and parse on 3.14). At 100, decode,
# repr, deepcopy and dumps succeed at the default recursion limit on both.
# scripts/config_loader.py JSON_MAX_DEPTH is the same number for scripts; a
# unit test holds the two equal.
JSON_MAX_DEPTH = 100


class JsonTooDeep(ValueError):
    """A decoded JSON value exceeds the reader's container depth limit."""


def check_json_depth(value: object, limit: int = JSON_MAX_DEPTH) -> None:
    """Raise JsonTooDeep above *limit* nested containers, counting the root as one.

    Scalars have depth zero. Accepts decoded JSON, whose containers are acyclic
    lists and dictionaries. Traversal keeps one iterator per ancestor rather
    than copying every child of a wide container onto a work stack.
    """
    stack: list[Iterator[object]] = [iter((value,))]
    exhausted = object()
    while stack:
        item = next(stack[-1], exhausted)
        if item is exhausted:
            stack.pop()
            continue
        if not isinstance(item, (list, dict)):
            continue
        if len(stack) > limit:
            raise JsonTooDeep("decoded JSON is nested too deeply")
        stack.append(iter(item.values() if isinstance(item, dict) else item))
