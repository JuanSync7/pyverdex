"""
title: Unit — check_structure check_C (package boundary and __all__)
kind: tests
layer: n/a
summary: check_C requires a package boundary and one direct top-level __all__ assignment. Outside src/ the same rule only warns, and an absent or empty __init__.py is lawful. The whole-module AST rejects any other occurrence with a cannot-judge diagnostic and its line, including nested uses and annotation-only declarations. Comments and string contents are not occurrences. Interpreter deferrals name check_C and remain warnings.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    """run_checks rebinds module state; monkeypatch restores keel's afterwards."""
    for name in ("ROOT", "errors", "warnings", "GOVERNED"):
        monkeypatch.setattr(cs, name, getattr(cs, name))
    monkeypatch.setattr(cs, "_CONFIG_READ", dict(cs._CONFIG_READ))
    monkeypatch.setattr(cs, "_READ_REPORTED", set(cs._READ_REPORTED))
    monkeypatch.setattr(cs, "_PARSE_REPORTED", set(cs._PARSE_REPORTED))
    monkeypatch.setattr(cs, "CHECKS", (("C", cs.check_C),))


def _judge(tmp_path, init_text):
    """check_C's findings for a one-package src/ tree whose __init__.py is *init_text*."""
    package = tmp_path / "src" / "pkg"
    package.mkdir(parents=True)
    (package / "mod.py").write_text("X = 1\n", encoding="utf-8")
    (package / "__init__.py").write_text(init_text, encoding="utf-8")
    return [m for _l, tier, m in cs.run_checks(str(tmp_path), project_checks=False)]


@pytest.mark.parametrize(
    "init_text",
    [
        'X = 1\n__all__ = ["X"]\n',
        'X = 1\n__all__: list = ["X"]\n',
        'X = 1\n__all__ = ("X",)\n',
        "__all__ = []\n",
        'from .mod import X\n__all__ = ["X"]\n',
    ],
    ids=["list", "annotated", "tuple", "empty", "after-import"],
)
def test_a_module_level_assignment_of_all_passes(tmp_path, init_text):
    assert _judge(tmp_path, init_text) == []


def test_a_computed_all_is_refused_because_its_names_cannot_be_read(tmp_path):
    errs = _judge(tmp_path, 'X = 1\nif True:\n    pass\n__all__ = sorted(["X"])\n')
    assert len(errs) == 1, errs
    assert "src/pkg/__init__.py:4:" in errs[0], errs
    assert "not a list or tuple literal" in errs[0], errs


@pytest.mark.parametrize(
    "init_text",
    [
        '"""The public API is listed in __all__ below."""\nX = 1\n',
        "# __all__ lives in the other file\nX = 1\n",
        'NOTE = "__all__ = [1]"\nX = 1\n',
        "__all___extra = 1\n",
        "x.__all__ = ['X']\n",
    ],
    ids=[
        "docstring",
        "comment",
        "string",
        "other-name",
        "attribute",
    ],
)
def test_the_word_without_a_module_level_assignment_is_an_error(tmp_path, init_text):
    errs = _judge(tmp_path, init_text)
    assert len(errs) == 1, errs
    assert "src/pkg/__init__.py" in errs[0] and "__all__" in errs[0], errs
    assert "cannot judge" not in errs[0], errs


@pytest.mark.parametrize(
    "init_text",
    [
        '__all__ = ["X"]\n__all__ += ["Y"]\n',
        '__all__ = ["X"]\n__all__.extend(["Y"])\n',
        '__all__ = ["X"]\n__all__.append("Y")\n',
        '__all__ = ["X"]\n__all__.remove("X")\n',
        '__all__ += ["Y"]\n',
        "__all__ = []\n__all__ += mod.__all__\n",
    ],
    ids=["aug", "extend", "append", "remove", "aug-alone", "aug-of-module"],
)
def test_an_all_that_is_changed_after_its_assignment_is_one_the_check_cannot_judge(
    tmp_path, init_text
):
    errs = _judge(tmp_path, init_text)
    assert len(errs) == 1, errs
    assert "src/pkg/__init__.py:" in errs[0] and "cannot judge" in errs[0], errs


def test_an_init_that_does_not_parse_is_one_error_naming_the_file(tmp_path):
    errs = _judge(tmp_path, "__all__ = [\n")
    assert len(errs) == 1, errs
    assert "src/pkg/__init__.py" in errs[0] and "cannot be parsed" in errs[0], errs


@pytest.mark.parametrize("order", ["CQ", "QC"])
def test_a_dangling_init_is_one_specific_finding_in_either_order(
    tmp_path, monkeypatch, order
):
    package = tmp_path / "src" / "pkg"
    package.mkdir(parents=True)
    (package / "mod.py").write_text("X = 1\n", encoding="utf-8")
    (package / "__init__.py").symlink_to(package / "absent.py")
    checks = {"C": cs.check_C, "Q": cs.check_Q}
    monkeypatch.setattr(cs, "CHECKS", tuple((key, checks[key]) for key in order))
    for _ in range(2):
        findings = cs.run_checks(str(tmp_path), project_checks=False)
        assert len(findings) == 1, findings
        assert findings[0][1] == "error", findings
        assert "src/pkg/__init__.py: is a dangling symlink" in findings[0][2]


@pytest.mark.parametrize(
    "source, line",
    [
        ("def f(a, a): pass\n__all__ = ['f']\n", 1),
        ("def f():\n    nonlocal missing\n__all__ = ['f']\n", 2),
    ],
)
def test_an_init_refused_by_symbol_analysis_is_one_parse_error(tmp_path, source, line):
    errs = _judge(tmp_path, source)
    assert len(errs) == 1, errs
    assert "src/pkg/__init__.py:%d:" % line in errs[0], errs
    assert "cannot be parsed" in errs[0], errs


def test_a_package_with_python_files_and_no_init_is_still_an_error(tmp_path):
    package = tmp_path / "src" / "pkg"
    package.mkdir(parents=True)
    (package / "mod.py").write_text("X = 1\n", encoding="utf-8")
    errs = [m for _l, _t, m in cs.run_checks(str(tmp_path), project_checks=False)]
    assert len(errs) == 1 and "no __init__.py" in errs[0], errs


@pytest.mark.parametrize(
    "tail",
    [
        "if True:\n    __all__.extend(['undocumented'])\n",
        "def f():\n    __all__.append('undocumented')\n",
        "class C:\n    __all__ = []\n",
        "__all__ = ['other']\n",
        "exports = __all__\n",
        "del __all__\n",
        "def __all__(): pass\n",
        "from other import exports as __all__\n",
        "def f(__all__): pass\n",
        "def f():\n    global __all__\n",
    ],
)
def test_all_must_occur_once_even_in_nested_code(tmp_path, tail):
    errs = _judge(tmp_path, "__all__ = []\n" + tail)
    assert len(errs) == 1, errs
    assert "cannot judge" in errs[0], errs
    assert (
        "__all__ must occur exactly once, as one plain top-level assignment" in errs[0]
    )
    assert "src/pkg/__init__.py:2:" in errs[0] or "src/pkg/__init__.py:3:" in errs[0]


def test_old_interpreter_deferral_names_check_c_without_an_error(tmp_path):
    config = tmp_path / "config"
    config.mkdir()
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nrequires-python = ">=99.0"\n', encoding="utf-8"
    )
    errs = _judge(tmp_path, "type Public[T] = list[T\n")
    assert len(errs) == 1, errs
    assert cs.errors == []
    assert "src/pkg/__init__.py" in errs[0] and "check_C" in errs[0], errs
    assert cs.main(["--root", str(tmp_path)]) == cs.exit_codes.ExitCode.OK


@pytest.mark.parametrize(
    "init_text",
    [
        "if True:\n    __all__ = []\n",
        "__all__ = other = []\n",
        "(__all__,) = ([],)\n",
        "from other import __all__\n",
        "def __all__(): pass\n",
        "__all__: list\n",
        "def f():\n    __all__ = ['X']\n",
        "class K:\n    __all__ = ['X']\n",
    ],
)
def test_a_single_occurrence_outside_a_plain_assignment_cannot_be_judged(
    tmp_path, init_text
):
    errs = _judge(tmp_path, init_text)
    assert len(errs) == 1, errs
    assert "cannot judge" in errs[0], errs
    assert (
        "__all__ must occur exactly once, as one plain top-level assignment" in errs[0]
    )


def _outside_src(tmp_path, root, init_text):
    """(tier, message) of each check_C finding for <root>/pkg/__init__.py."""
    package = tmp_path / root / "pkg"
    package.mkdir(parents=True)
    (package / "mod.py").write_text("X = 1\n", encoding="utf-8")
    if init_text is not None:
        (package / "__init__.py").write_text(init_text, encoding="utf-8")
    found = cs.run_checks(str(tmp_path), project_checks=False)
    return [(tier, message) for _letter, tier, message in found]


@pytest.mark.parametrize("root", [r for r in cs.CODE_ROOTS if r != "src"])
@pytest.mark.parametrize(
    "init_text, phrase",
    [
        ("from .mod import X\n# __all__ = ['X']\n", "defines no __all__"),
        ("__all__ = ['ghost']\n", "'ghost', which this module does not bind"),
        ("__all__ = []\n__all__ += ['X']\n", "check_C cannot judge exports"),
        ("__all__ = sorted(['X'])\n", "not a list or tuple literal"),
    ],
    ids=["comment", "unbound", "changed", "computed"],
)
def test_a_code_root_outside_src_is_judged_as_a_warning(
    tmp_path, root, init_text, phrase
):
    [(tier, message)] = _outside_src(tmp_path, root, init_text)
    assert tier == "warning", message
    assert "%s/pkg/__init__.py:" % root in message and phrase in message, message


@pytest.mark.parametrize(
    "init_text",
    [None, "", "# marker\n", '"""Tests."""\n', "from .mod import X\n__all__ = ['X']\n"],
    ids=["no-init", "empty", "comment-only", "docstring-only", "clean"],
)
def test_a_code_root_outside_src_needs_no_init_and_may_leave_it_empty(
    tmp_path, init_text
):
    assert _outside_src(tmp_path, "tests", init_text) == []


@pytest.mark.parametrize("init_text", ["", '"""A package."""\n'])
def test_an_empty_src_init_is_still_an_error(tmp_path, init_text):
    [message] = _judge(tmp_path, init_text)
    assert "defines no __all__" in message, message
    assert cs.errors == [message]
