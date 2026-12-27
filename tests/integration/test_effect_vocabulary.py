"""
title: Integration — effect vocabularies agree across format owners and runtime
summary: Fails when the words for what a step does to the world (its effect) differ between the tool-spec format, the module-header format and the runtime. A project may add a word to a format but may not lose one.

A missing or empty source fails rather than skips.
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


def _assert_parity(
    vocabularies: Mapping[str, Sequence[str]], *, template: bool = True
) -> None:
    """Require every named source and exact agreement of its nonempty words.

    Outside the *template* a project may add its own word to a format's owner
    file, so there each format holds at least the runtime's words."""
    assert set(vocabularies) == set(_SOURCES), "missing effect vocabulary source"
    for source, words in vocabularies.items():
        assert words, "%s: empty effect vocabulary" % source
        assert all(isinstance(word, str) and word.strip() for word in words), source
        assert len(set(words)) == len(words), "%s: duplicate effect word" % source
    if not template:
        for source in (_TOOL, _MODULE):
            lost = sorted(set(vocabularies[_RUNTIME]) - set(vocabularies[source]))
            assert not lost, "%s lacks the runtime's %r" % (source, lost)
        return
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
        },
        template=(_ROOT / "copier.yml").is_file(),
    )


@pytest.mark.parametrize("source", [_TOOL, _MODULE])
def test_a_project_may_add_a_word_to_a_format_and_lose_none(source: str) -> None:
    words = ("read-only", "writes", "model-call")
    vocabularies: dict[str, tuple[str, ...]] = dict.fromkeys(_SOURCES, words)
    vocabularies[source] += ("sends-mail",)
    _assert_parity(vocabularies, template=False)
    vocabularies[source] = (*words[1:], "sends-mail")
    with pytest.raises(AssertionError, match="read-only"):
        _assert_parity(vocabularies, template=False)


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
