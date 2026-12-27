"""
title: Generate tests — taking the code out of a model's reply
summary: Checks that the code block is taken out of a model's reply whatever prose surrounds it: the largest fenced block wins, a block of another language is not opened, an unclosed fence falls back to the whole text, and a reply with no fence is used as it is.
"""

import pytest

from pyverdex.skills import generate
from scratch_cwd import (
    scratch_cwd,  # noqa: F401 -- autouse: this file's tests run from a scratch working folder
)

_F = "```"


@pytest.mark.parametrize(
    ("reply", "code"),
    [
        ("def test_a():\n    assert 1\n", "def test_a():\n    assert 1\n"),
        (f"Here you go:\n{_F}python\nx = 1\n{_F}\nDone.", "x = 1\n"),
        (f"{_F}py\nx = 1\n{_F}", "x = 1\n"),
        (f"{_F}\nx = 1\n{_F}", "x = 1\n"),
        # trailing spaces and blank lines after the opening fence are not code
        (f"{_F}python  \n\n    x = 1\n{_F}", "x = 1\n"),
        # the largest block wins
        (
            f"{_F}python\na = 1\n{_F}\ntext\n{_F}python\nb = 1\nc = 2\n{_F}",
            "b = 1\nc = 2\n",
        ),
        # an unclosed fence: the whole reply, as before
        (f"{_F}python\nx = 1\n", f"{_F}python\nx = 1\n"),
        # a fence with no line break after it opens nothing
        (f"{_F}python x = 1{_F}", f"{_F}python x = 1{_F}\n"),
        ("", "\n"),
        ("\x00x = 1", "x = 1\n"),
    ],
)
def test_the_code_is_taken_out_of_the_reply(reply, code):
    assert generate._strip_code(reply) == code


def test_a_block_of_another_language_is_not_opened_as_python():
    """Its closing fence is the next thing that can open a block, so what
    follows it up to the next fence is what gets read."""
    reply = f"{_F}js\nlet a;\n{_F}\nprose\n{_F}python\nx = 1\n{_F}"
    assert generate._strip_code(reply) == "prose\n"
