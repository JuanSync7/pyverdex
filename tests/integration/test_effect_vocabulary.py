"""
title: Integration — effect vocabularies agree across format owners and runtime
summary: Reads the tool-spec and module-header effect enums and the runtime's public EFFECTS. Each format keeps its own vocabulary; all currently agree with no format-only words. Missing, empty or divergent sources fail rather than skip. In-memory counterexamples exercise each source independently without changing the checkout.
"""

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
from runtimes import EFFECTS

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
_TOOL = "config/tool_spec/tool-spec.schema.json"
_MODULE = "config/module_header/module-header.schema.json"
_RUNTIME = "runtimes/contracts.py EFFECTS"
_SOURCES = (_TOOL, _MODULE, _RUNTIME)


def _assert_parity(vocabularies: Mapping[str, Sequence[str]]) -> None:
    """Require every named source and exact agreement of its nonempty words."""
    assert set(vocabularies) == set(_SOURCES), "missing effect vocabulary source"
    for source, words in vocabularies.items():
        assert words, "%s: empty effect vocabulary" % source
        assert all(isinstance(word, str) and word.strip() for word in words), source
        assert len(set(words)) == len(words), "%s: duplicate effect word" % source
    # No format currently needs extra words. Any future exception must name
    # its words and reason here so an unrelated addition still fails parity.
    expected = set(vocabularies[_TOOL])
    for source in (_MODULE, _RUNTIME):
        assert set(vocabularies[source]) == expected, "%s differs from %s: %r != %r" % (
            source,
            _TOOL,
            sorted(vocabularies[source]),
            sorted(expected),
        )


def test_effect_words_agree_across_all_three_owners() -> None:
    tool = json.loads((_ROOT / _TOOL).read_text(encoding="utf-8"))
    module = json.loads((_ROOT / _MODULE).read_text(encoding="utf-8"))
    _assert_parity(
        {
            _TOOL: tool["properties"]["tool_effect"]["enum"],
            _MODULE: module["properties"]["effect"]["enum"],
            _RUNTIME: EFFECTS,
        }
    )


@pytest.mark.parametrize("source", _SOURCES)
@pytest.mark.parametrize("fault", ["missing", "empty", "added", "removed"])
def test_any_one_source_changing_alone_fails(source: str, fault: str) -> None:
    vocabularies: dict[str, tuple[str, ...]] = dict.fromkeys(
        _SOURCES, ("read-only", "writes", "model-call")
    )
    if fault == "missing":
        del vocabularies[source]
    elif fault == "empty":
        vocabularies[source] = ()
    elif fault == "added":
        vocabularies[source] += ("format-only",)
    else:
        vocabularies[source] = vocabularies[source][1:]
    with pytest.raises(AssertionError):
        _assert_parity(vocabularies)


def test_agreement_does_not_depend_on_enum_order() -> None:
    _assert_parity(
        {
            _TOOL: ("read-only", "writes", "model-call"),
            _MODULE: ("writes", "model-call", "read-only"),
            _RUNTIME: ("model-call", "read-only", "writes"),
        }
    )
