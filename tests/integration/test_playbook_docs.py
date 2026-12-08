"""
title: Integration — the documents that name the playbook make targets name real ones
kind: tests
layer: n/a
summary: The documents that tell a person how to sync or check playbook copies (scripts/README.md and its template twin, playbooks/AGENT.md, playbooks/README.md) are held to the Makefile. Every `make <target>` they name is a target the Makefile defines, and every `make sync-playbook-copies` they name carries both variables its recipe requires, VAULT= and PLAYBOOK=, because the recipe exits 2 without either. The scan reads only these documents: other documents name targets that a campaign plan or a downstream example mentions and are not this file's to judge.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
_ALWAYS = ("scripts/README.md", "playbooks/AGENT.md", "playbooks/README.md")
# The template twin exists only in a template checkout; a generated project
# carries the rendered README.md alone.
_DOCS = _ALWAYS + tuple(
    twin for twin in ("scripts/README.md.jinja",) if (_ROOT / twin).is_file()
)
_SYNC = "sync-playbook-copies"
_COMMAND = re.compile(r"`make ([a-z][a-z0-9_-]*)([^`]*)`")


def _targets():
    text = (_ROOT / "Makefile").read_text(encoding="utf-8")
    return set(re.findall(r"^([A-Za-z0-9][A-Za-z0-9_.-]*):", text, re.MULTILINE))


def _commands(doc):
    text = (_ROOT / doc).read_text(encoding="utf-8")
    return [(m.group(1), m.group(2)) for m in _COMMAND.finditer(text)]


def test_the_recipe_requires_the_two_variables_the_documents_name():
    text = (_ROOT / "Makefile").read_text(encoding="utf-8")
    recipe = text.split(_SYNC + ":", 1)[1].split("\n\n", 1)[0]
    assert 'test -n "$(VAULT)" && test -n "$(PLAYBOOK)"' in recipe


@pytest.mark.parametrize("doc", _DOCS)
def test_every_make_target_a_playbook_document_names_exists(doc):
    named = _commands(doc)
    assert named, "%s names no make target -- zero items" % doc
    missing = sorted({name for name, _rest in named} - _targets())
    assert missing == [], "%s names make targets the Makefile lacks: %s" % (
        doc,
        missing,
    )


def test_the_documents_under_test_are_present():
    for doc in _ALWAYS:
        assert (_ROOT / doc).is_file(), doc


@pytest.mark.parametrize("doc", _DOCS)
def test_a_sync_command_in_a_playbook_document_names_both_variables(doc):
    for name, rest in _commands(doc):
        if name == _SYNC:
            assert "VAULT=" in rest and "PLAYBOOK=" in rest, (doc, name + rest)
