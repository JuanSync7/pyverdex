"""
title: Unit — standard_checks judges __all__ from the syntax tree on any repository
kind: tests
layer: n/a
summary: The R-CODE-12 rule, proven on planted trees under tmp_path in both shapes, a keel-shaped tree (src/<pkg>/ with AGENTS.md and config/project.json beside it) and a tree with no keel file at all. Each fault the old substring read let through, __all__ only in a comment or in a string, a computed list, a name that is not bound and a name listed twice, fails the runner with its own line, and a clean package passes; on the keel-shaped tree check_structure check_C reports the same line, because it calls the same function. A run over no Python file and a run over Python with no __init__.py each exit 13 with their own message, and a root that is missing or leaves the repository exits 2.
"""

import os
import stat
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import standard_checks as sc  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit

_CLEAN = 'from .mod import f\n\n__all__ = ["f"]\n'
_MOD = "def f():\n    return 1\n"

# case -> (the __init__.py text, a phrase its finding holds)
_FAULTS = {
    "comment": ("# __all__ = ['f']\nfrom .mod import f\n", "defines no __all__"),
    "string": (
        "DOC = \"__all__ = ['f']\"\nfrom .mod import f\n",
        "defines no __all__",
    ),
    "computed": (
        'from .mod import f\n\nnames = ["f"]\n__all__ = names\n',
        "not a list or tuple literal",
    ),
    "unbound": (
        'from .mod import f\n\n__all__ = ["f", "ghost"]\n',
        "'ghost', which this module does not bind",
    ),
    "duplicate": (
        'from .mod import f\n\n__all__ = ["f", "f"]\n',
        "lists 'f' twice",
    ),
}


def _put(base, rel, text):
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _keel_shaped(tmp_path, init):
    """A tree shaped as the template lays one out: src/pkg beside AGENTS.md and a manifest."""
    _put(tmp_path, "AGENTS.md", "rules\n")
    _put(tmp_path, "CLAUDE.md", "@AGENTS.md\n")
    _put(tmp_path, "config/project.json", "{}\n")
    _put(tmp_path, "src/pkg/__init__.py", init)
    _put(tmp_path, "src/pkg/mod.py", _MOD)
    return ["src"]


def _bare(tmp_path, init):
    """A tree with no keel file at all."""
    _put(tmp_path, "lib/pkg/__init__.py", init)
    _put(tmp_path, "lib/pkg/mod.py", _MOD)
    return ["lib"]


_SHAPES = {"keel-shaped": _keel_shaped, "bare": _bare}


def _run(tmp_path, roots, capsys):
    code = sc.main(["--root", str(tmp_path), "--roots"] + roots)
    out = capsys.readouterr()
    return code, out.out, out.err


@pytest.mark.parametrize("shape", sorted(_SHAPES))
@pytest.mark.parametrize("case", sorted(_FAULTS))
def test_each_fault_fails_the_runner_on_either_tree(tmp_path, capsys, shape, case):
    text, phrase = _FAULTS[case]
    roots = _SHAPES[shape](tmp_path, text)
    code, out, err = _run(tmp_path, roots, capsys)
    assert code == ExitCode.FAILED, (out, err)
    assert phrase in out and "__init__.py:" in out, out
    assert "R-CODE-12" in err, err


@pytest.mark.parametrize("shape", sorted(_SHAPES))
def test_a_clean_package_passes_the_runner_on_either_tree(tmp_path, capsys, shape):
    roots = _SHAPES[shape](tmp_path, _CLEAN)
    code, out, err = _run(tmp_path, roots, capsys)
    assert code == ExitCode.OK, (out, err)
    assert "1 __init__.py file(s) judged, none failing" in out, out


@pytest.mark.parametrize("case", sorted(_FAULTS))
def test_check_c_reports_the_same_line_as_the_runner(tmp_path, monkeypatch, case):
    text, phrase = _FAULTS[case]
    _keel_shaped(tmp_path, text)
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    cs.check_C()
    assert len(cs.errors) == 1, cs.errors
    assert phrase in cs.errors[0] and "src/pkg/__init__.py:" in cs.errors[0], cs.errors


def test_check_c_passes_a_clean_package(tmp_path, monkeypatch):
    _keel_shaped(tmp_path, _CLEAN)
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    cs.check_C()
    assert cs.errors == []


def test_check_c_reports_an_unparseable_init_once(tmp_path, monkeypatch):
    _keel_shaped(tmp_path, "def broken(:\n")
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "_PARSE_REPORTED", set())
    cs.check_C()
    assert len(cs.errors) == 1, cs.errors
    assert "src/pkg/__init__.py" in cs.errors[0], cs.errors
    assert "cannot be parsed" in cs.errors[0], cs.errors


def test_the_runner_reports_an_unparseable_init(tmp_path, capsys):
    roots = _bare(tmp_path, "def broken(:\n")
    code, out, _ = _run(tmp_path, roots, capsys)
    assert code == ExitCode.FAILED and "cannot parse" in out, out


@pytest.mark.parametrize("statement", ["return", "nonlocal x"])
def test_invalid_module_scope_is_refused(statement):
    with pytest.raises(SyntaxError):
        sc.judge_init("__all__ = []\n" + statement + "\n")


@pytest.mark.parametrize(
    "text, phrase",
    [
        (
            '__all__ = ["f"] + ["g"]\ndef f(): pass\ndef g(): pass\n',
            "not a list or tuple literal",
        ),
        ('__all__ = ["f", g]\ndef f(): pass\ng = 1\n', "not a string literal"),
    ],
)
def test_a_computed_all_or_a_non_string_element_is_a_finding(text, phrase):
    messages = [m for _, m in sc.judge_init(text)]
    assert any(phrase in m for m in messages), messages


@pytest.mark.parametrize(
    "text",
    [
        '__all__ = ("f",)\ndef f(): pass\n',
        '__all__: list = ["f"]\ndef f(): pass\n',
        "__all__ = []\n",
        'import os.path\n__all__ = ["os"]\n',
        'class A: pass\nB, C = 1, 2\n__all__ = ["A", "B", "C"]\n',
    ],
)
def test_each_lawful_way_to_bind_a_listed_name_passes(text):
    assert sc.judge_init(text) == []


def test_a_listed_submodule_is_bound_by_its_file(tmp_path):
    _put(tmp_path, "pkg/__init__.py", '__all__ = ["sub", "folder"]\n')
    _put(tmp_path, "pkg/sub.py", "")
    _put(tmp_path, "pkg/folder/__init__.py", "__all__ = []\n")
    text = (tmp_path / "pkg/__init__.py").read_text(encoding="utf-8")
    assert sc.judge_init(text, str(tmp_path / "pkg")) == []
    assert sc.judge_init(text) != [], "without the folder the names are unbound"


def test_a_run_over_no_python_file_exits_13_with_its_own_message(tmp_path, capsys):
    _put(tmp_path, "lib/readme.txt", "no code\n")
    code, out, err = _run(tmp_path, ["lib"], capsys)
    assert code == ExitCode.NOTHING_JUDGED, (out, err)
    assert "no Python file found" in err and out == "", (out, err)


def test_a_run_over_python_with_no_init_exits_13_with_its_own_message(tmp_path, capsys):
    _put(tmp_path, "lib/tool.py", _MOD)
    code, out, err = _run(tmp_path, ["lib"], capsys)
    assert code == ExitCode.NOTHING_JUDGED, (out, err)
    assert "no __init__.py to judge" in err, err
    assert "no Python file found" not in err, err


def test_a_missing_root_and_a_root_outside_the_repository_exit_2(tmp_path, capsys):
    _bare(tmp_path / "repo", _CLEAN)
    _put(tmp_path, "outside/pkg/__init__.py", _CLEAN)
    repo = tmp_path / "repo"
    for roots, phrase in (
        (["nope"], "is not a folder"),
        ([".."], "leaves the repository"),
    ):
        code = sc.main(["--root", str(repo), "--roots"] + roots)
        err = capsys.readouterr().err
        assert code == ExitCode.USAGE and phrase in err, (roots, err)


def test_a_dot_folder_and_a_cache_folder_are_not_walked(tmp_path, capsys):
    roots = _bare(tmp_path, _CLEAN)
    _put(tmp_path, "lib/.venv/pkg/__init__.py", "")
    _put(tmp_path, "lib/__pycache__/x/__init__.py", "")
    code, out, _ = _run(tmp_path, roots, capsys)
    assert code == ExitCode.OK and "1 __init__.py file(s)" in out, out


def test_roots_default_to_the_repository_root(tmp_path, capsys):
    _bare(tmp_path, _CLEAN)
    assert sc.main(["--root", str(tmp_path)]) == ExitCode.OK
    assert "1 __init__.py file(s)" in capsys.readouterr().out


def _unreadable(path):
    """Make *path* unreadable and return its old mode, to restore in a finally."""
    mode = stat.S_IMODE(path.stat().st_mode)
    path.chmod(0)
    return mode


_NOT_ROOT = pytest.mark.skipif(
    os.geteuid() == 0,
    reason="root reads a mode-0 folder, so the unreadable-path case cannot be planted",
)


@_NOT_ROOT
def test_an_unreadable_folder_is_could_not_judge_never_a_pass(tmp_path, capsys):
    roots = _bare(tmp_path, _CLEAN)
    _put(tmp_path, "lib/secret/__init__.py", "__all__ = ['ghost']\n")
    hidden = tmp_path / "lib" / "secret"
    mode = _unreadable(hidden)
    try:
        code, out, err = _run(tmp_path, roots, capsys)
    finally:
        hidden.chmod(mode)
    assert code == ExitCode.NOTHING_JUDGED, (out, err)
    assert "lib/secret" in out and "could not read" in out, out
    assert "none failing" not in out, out
    assert "could not judge" in err, err


@_NOT_ROOT
def test_an_unreadable_init_is_could_not_judge_never_a_pass(tmp_path, capsys):
    roots = _bare(tmp_path, _CLEAN)
    _put(tmp_path, "lib/other/__init__.py", _CLEAN)
    target = tmp_path / "lib" / "other" / "__init__.py"
    mode = _unreadable(target)
    try:
        code, out, err = _run(tmp_path, roots, capsys)
    finally:
        target.chmod(mode)
    assert code == ExitCode.NOTHING_JUDGED, (out, err)
    assert "lib/other/__init__.py" in out and "could not read" in out, out
    assert "none failing" not in out, out


@_NOT_ROOT
def test_a_finding_still_fails_the_run_beside_an_unreadable_folder(tmp_path, capsys):
    roots = _bare(tmp_path, _FAULTS["unbound"][0])
    _put(tmp_path, "lib/secret/__init__.py", _CLEAN)
    hidden = tmp_path / "lib" / "secret"
    mode = _unreadable(hidden)
    try:
        code, out, err = _run(tmp_path, roots, capsys)
    finally:
        hidden.chmod(mode)
    assert code == ExitCode.FAILED, (out, err)
    assert "does not bind" in out and "lib/secret" in out, out


def _verdicts(text):
    """What judge_init says per name: 'cannot', 'unbound' or the message itself.

    A listed name that gets no message is bound. The key '__all__' is a finding
    about the list itself."""
    out = {}
    for _, message in sc.judge_init(text):
        key = (
            message.split("'")[1]
            if message.startswith("__all__ lists '")
            else "__all__"
        )
        if "cannot be judged" in message:
            out[key] = "cannot"
        elif "does not bind" in message:
            out[key] = "unbound"
        else:
            out[key] = message
    return out


_CANNOT = {"x": "cannot"}
_ALL_CANNOT = {"__all__": "cannot"}
_TAIL = '__all__ = ["x"]\n'

# case -> (the __init__.py text, expected verdict per name that is not bound).
# The first block is the rule's own rows; the rest are the inputs a review found
# a wrong definite verdict for, each of which must be cannot-judge or correct.
_ROWS = {
    # BOUND: an unconditional statement directly in the module body
    "def": ("def x(): pass\n" + _TAIL, {}),
    "async def": ("async def x(): pass\n" + _TAIL, {}),
    "class": ("class x: pass\n" + _TAIL, {}),
    "import": ("import x\n" + _TAIL, {}),
    "dotted import": ("import x.y\n" + _TAIL, {}),
    "from import": ("from m import x\n" + _TAIL, {}),
    "from import as": ("from m import y as x\n" + _TAIL, {}),
    "assign": ("x = 1\n" + _TAIL, {}),
    "chained assign": ("y = x = 1\n" + _TAIL, {}),
    "unpack": ("y, (x, z) = 1, (2, 3)\n" + _TAIL, {}),
    "star unpack": ("y, *x = 1, 2\n" + _TAIL, {}),
    "annotated with value": ("x: int = 1\n" + _TAIL, {}),
    "bound then a conditional rebind": (
        "import os\nx = 1\nif os.name:\n    x = 2\n" + _TAIL,
        {},
    ),
    "a function local of the same name": (
        "x = 1\ndef f():\n    x = 2\n    del x\n" + _TAIL,
        {},
    ),
    "claim 7: suppress then raise, a later binding is still reached": (
        "from contextlib import suppress\n"
        "with suppress(ValueError):\n    raise ValueError\n"
        "x = 1\n" + _TAIL,
        {},
    ),
    # UNBOUND: nothing in the module binds it, and nothing hides names
    "not bound": (_TAIL, {"x": "unbound"}),
    "bare annotation": ("x: int\n" + _TAIL, _CANNOT),
    "bound only in a function": ("def f():\n    x = 1\n" + _TAIL, {"x": "unbound"}),
    "bound only in a class": ("class K:\n    x = 1\n" + _TAIL, {"x": "unbound"}),
    "bound only in a lambda parameter": ("f = lambda x: x\n" + _TAIL, {"x": "unbound"}),
    "bound only in a comprehension": (
        "y = [x for x in range(2)]\n" + _TAIL,
        {"x": "unbound"},
    ),
    "comprehension lambda local walrus": (
        "y = [(lambda: (x := 1)) for n in range(2)]\n" + _TAIL,
        {"x": "unbound"},
    ),
    "comprehension lambda default walrus": (
        "y = [(lambda a=(x := 1): a) for n in range(2)]\n" + _TAIL,
        _CANNOT,
    ),
    "nested comprehension walrus": (
        "y = [[(x := n) for n in range(2)] for m in range(2)]\n" + _TAIL,
        _CANNOT,
    ),
    "function comprehension walrus stays local": (
        "def f():\n    return [(x := n) for n in range(2)]\n" + _TAIL,
        {"x": "unbound"},
    ),
    "function global comprehension walrus": (
        "x = 1\ndef f():\n    global x\n    return [(x := n) for n in range(2)]\n"
        + _TAIL,
        _CANNOT,
    ),
    # BOUND: in an if, try or with block, whichever branch runs
    "if False": ("if False:\n    x = 1\n" + _TAIL, {}),
    "if TYPE_CHECKING": (
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from m import x\n"
        + _TAIL,
        {},
    ),
    "if typing.TYPE_CHECKING": (
        "import typing\nif typing.TYPE_CHECKING:\n    from m import x\n" + _TAIL,
        {},
    ),
    "one branch": ("import os\nif os.name:\n    x = 1\n" + _TAIL, {}),
    "both branches": (
        "import os\nif os.name:\n    x = 1\nelse:\n    x = 2\n" + _TAIL,
        {},
    ),
    "optional import": (
        "try:\n    import x\nexcept ImportError:\n    pass\n" + _TAIL,
        {},
    ),
    "import or None": (
        "try:\n    import fast as x\nexcept ImportError:\n    x = None\n" + _TAIL,
        {},
    ),
    "only the handler": (
        "try:\n    pass\nexcept ImportError:\n    x = 1\n" + _TAIL,
        {},
    ),
    "finally": ("try:\n    pass\nfinally:\n    x = 1\n" + _TAIL, {}),
    "with block": (
        "from contextlib import suppress\n"
        "with suppress(ImportError):\n    import x\n" + _TAIL,
        {},
    ),
    "nested blocks": (
        "import os\nif os.name:\n    try:\n        import x\n"
        "    except ImportError:\n        pass\n" + _TAIL,
        {},
    ),
    "a bare annotation in a block": ("if True:\n    x: int\n" + _TAIL, _CANNOT),
    # CANNOT JUDGE: bound only by a loop, a match, a with target or a walrus
    "with target": ('with open("f") as x:\n    pass\n' + _TAIL, _CANNOT),
    "loop target": ("for x in range(2):\n    pass\n" + _TAIL, _CANNOT),
    "match": ("match 1:\n    case _:\n        x = 1\n" + _TAIL, _CANNOT),
    "claim 1: del in a loop": (
        "x = 1\nfor _ in [0]:\n    del x\n" + _TAIL,
        _CANNOT,
    ),
    "claim 1: bound in a while": (
        "while True:\n    x = 1\n    break\n" + _TAIL,
        _CANNOT,
    ),
    "claim 3: walrus": ("(x := 1)\n" + _TAIL, _CANNOT),
    "claim 3: walrus in a comprehension": (
        "y = [(x := n) for n in range(2)]\n" + _TAIL,
        _CANNOT,
    ),
    "augmented assignment alone": ("x += 1\n" + _TAIL, _CANNOT),
    # CANNOT JUDGE: the name is unbound by a del or an except
    "deleted": ("x = 1\ndel x\n" + _TAIL, _CANNOT),
    "deleted in a block": (
        "import os\nx = 1\nif os.name:\n    del x\n" + _TAIL,
        _CANNOT,
    ),
    "deleted in a tuple": ("x = y = 1\ndel (x, y)\n" + _TAIL, _CANNOT),
    "deleted by a function that declares it global": (
        "x = 1\ndef f():\n    global x\n    del x\n" + _TAIL,
        _CANNOT,
    ),
    "claim 2: except as": (
        "try:\n    pass\nexcept ValueError as x:\n    pass\n" + _TAIL,
        _CANNOT,
    ),
    "claim 2: except as over a bound name": (
        "x = 1\ntry:\n    pass\nexcept ValueError as x:\n    pass\n" + _TAIL,
        _CANNOT,
    ),
    # CANNOT JUDGE: a source of names the tree cannot show
    "star import, name not bound": ("from m import *\n" + _TAIL, _CANNOT),
    "claim 8: star import and a partial binding": (
        "from m import *\nimport os\nif os.name:\n    x = 1\n" + _TAIL,
        {},
    ),
    "star import, name bound": ("from m import *\nimport x\n" + _TAIL, {}),
    "module getattr": (
        "def __getattr__(n):\n    raise AttributeError(n)\n" + _TAIL,
        {},
    ),
    "module getattr, name deleted": (
        "def __getattr__(n):\n    raise AttributeError(n)\nx = 1\ndel x\n" + _TAIL,
        _CANNOT,
    ),
    "a getattr method is not the module's": (
        "class K:\n    def __getattr__(self, n):\n        return n\n" + _TAIL,
        {"x": "unbound"},
    ),
    "module getattr, name bound": (
        "def __getattr__(n):\n    raise AttributeError(n)\nx = 1\n" + _TAIL,
        {},
    ),
    "claim 4: exec": ("exec('x = 1')\n" + _TAIL, _CANNOT),
    "claim 4: eval": ("eval('1')\n" + _TAIL, _CANNOT),
    "claim 4: exec in a function": (
        "def f():\n    exec('global x; x = 1')\n" + _TAIL,
        _CANNOT,
    ),
    "claim 4: globals store": ("globals()['x'] = 1\n" + _TAIL, _CANNOT),
    "vars store": ("vars()['x'] = 1\n" + _TAIL, _CANNOT),
    "locals store": ("locals()['x'] = 1\n" + _TAIL, _CANNOT),
    "globals update": ("globals().update(x=1)\n" + _TAIL, _CANNOT),
    "sys.modules store": (
        "import sys\nsys.modules['x'] = 1\n" + _TAIL,
        _CANNOT,
    ),
    "setattr on the module": (
        "import sys\nsetattr(sys.modules[__name__], 'x', 1)\n" + _TAIL,
        _CANNOT,
    ),
    "a function that declares it global and binds it": (
        "def f():\n    global x\n    x = 1\n" + _TAIL,
        _CANNOT,
    ),
    # CANNOT JUDGE: an arbitrary namespace edit can remove a name, plainly bound or not
    "stop 1: exec deletes a bound name": (
        "x = 1\nexec('del x')\n" + _TAIL,
        _CANNOT,
    ),
    "stop 1: globals pop": ("x = 1\nglobals().pop('x')\n" + _TAIL, _CANNOT),
    "stop 1: del globals item": ("x = 1\ndel globals()['x']\n" + _TAIL, _CANNOT),
    "stop 1: globals read at module scope": (
        "x = 1\nn = globals()['__name__']\n" + _TAIL,
        _CANNOT,
    ),
    "stop 1: globals read in a function": (
        "x = 1\ndef f():\n    return globals()['y']\n" + _TAIL,
        _CANNOT,
    ),
    "stop 1: vars read in a class body": (
        "x = 1\nclass K:\n    v = vars()\n" + _TAIL,
        _CANNOT,
    ),
    "stop 1: eval kept in a variable": ("x = 1\nrun = eval\n" + _TAIL, _CANNOT),
    "stop 1: delattr on the module": (
        "import sys\nx = 1\ndelattr(sys.modules[__name__], 'x')\n" + _TAIL,
        _CANNOT,
    ),
    "stop 1: del sys.modules attribute": (
        "import sys\nx = 1\ndel sys.modules[__name__].x\n" + _TAIL,
        _CANNOT,
    ),
    "stop 1: sys.modules dict pop": (
        "import sys\nx = 1\nsys.modules[__name__].__dict__.pop('x')\n" + _TAIL,
        _CANNOT,
    ),
    # an add-only source cannot remove a name, so a plain binding stays bound
    "stop 1: star import and a module getattr over a plain name": (
        "from m import *\ndef __getattr__(n):\n    raise AttributeError(n)\nx = 1\n"
        + _TAIL,
        {},
    ),
}

# the rows whose cannot-judge message names the operation's line and its own fix
_EDIT_ROWS = sorted(case for case in _ROWS if case.startswith("stop 1: ")) + [
    "claim 4: exec",
    "claim 4: eval",
    "claim 4: exec in a function",
    "claim 4: globals store",
    "vars store",
    "locals store",
    "globals update",
    "sys.modules store",
    "setattr on the module",
]
_EDIT_ROWS.remove("stop 1: star import and a module getattr over a plain name")
_EDIT_FIX = (
    "remove the dynamic namespace edit, or keep this package's __init__.py free of it"
)
_STATIC_FIX = ("by a plain top-level statement", "remove it from __all__")


@pytest.mark.parametrize("case", sorted(_ROWS))
def test_each_listed_name_gets_the_verdict_its_row_gives(case):
    text, expected = _ROWS[case]
    assert _verdicts(text) == expected, case


@pytest.mark.parametrize("case", sorted(_ROWS))
def test_a_cannot_judge_message_names_the_name_and_the_fix(case):
    text, expected = _ROWS[case]
    findings = sc.judge_init(text)
    assert len(findings) == len(expected), (case, findings)
    for _, message in findings:
        if "cannot be judged" in message:
            assert "'x'" in message, message
            if case in _EDIT_ROWS:
                continue
            for part in _STATIC_FIX:
                assert part in message, message
        else:
            assert "does not bind" in message and "cannot be judged" not in message


@pytest.mark.parametrize("case", sorted(_EDIT_ROWS))
def test_an_arbitrary_namespace_edit_names_its_line_and_its_own_fix(case):
    text, _ = _ROWS[case]
    [(_, message)] = sc.judge_init(text)
    assert "cannot be judged" in message and _EDIT_FIX in message, message
    line = next(
        n
        for n, row in enumerate(text.splitlines(), 1)
        if "exec" in row
        or "globals" in row
        or "vars" in row
        or "locals" in row
        or "eval" in row
        or "sys.modules" in row
        or "setattr" in row
        or "delattr" in row
    )
    assert "line %d" % line in message, (line, message)


# __all__ itself: judged only when it is assigned once, directly in the module body,
# to a literal; any other reference at module scope cannot be judged.
_ALL_ROWS = {
    "augmented": ('__all__ = ["f"]\n__all__ += ["g"]\ndef f(): pass\n', _ALL_CANNOT),
    "append": ('__all__ = ["f"]\n__all__.append("g")\ndef f(): pass\n', _ALL_CANNOT),
    "claim 5: the method read, not called": (
        '__all__ = ["f"]\ndef f(): pass\nsaved = __all__.append\n',
        _ALL_CANNOT,
    ),
    "attribute read": (
        '__all__ = ["f"]\ndef f(): pass\nn = __all__.count("f")\n',
        _ALL_CANNOT,
    ),
    "item store": ('__all__ = ["f"]\ndef f(): pass\n__all__[0] = "g"\n', _ALL_CANNOT),
    "slice store": (
        '__all__ = ["f"]\ndef f(): pass\n__all__[:] = ["f"]\n',
        _ALL_CANNOT,
    ),
    "item del": ('__all__ = ["f"]\ndef f(): pass\ndel __all__[0]\n', _ALL_CANNOT),
    "del": ('__all__ = ["f"]\ndef f(): pass\ndel __all__\n', _ALL_CANNOT),
    "read": ('__all__ = ["f"]\ndef f(): pass\nn = len(__all__)\n', _ALL_CANNOT),
    "comprehension reads it": (
        '__all__ = ["f"]\ndef f(): pass\nx = [n for n in __all__]\n',
        _ALL_CANNOT,
    ),
    "second assignment": (
        '__all__ = ["f"]\n__all__ = ["f"]\ndef f(): pass\n',
        _ALL_CANNOT,
    ),
    "assigned in an if": (
        'if True:\n    __all__ = ["f"]\ndef f(): pass\n',
        _ALL_CANNOT,
    ),
    "tuple target": ('__all__, y = ["f"], 1\ndef f(): pass\n', _ALL_CANNOT),
    "concatenation from another module": (
        'from m import __all__ as other\n__all__ = ["f"] + other\ndef f(): pass\n',
        {"__all__": "__all__ is not a list or tuple literal"},
    ),
    "import as __all__": (
        "from m import y as __all__\ndef f(): pass\n",
        _ALL_CANNOT,
    ),
    "def __all__": ("def __all__(): pass\ndef f(): pass\n", _ALL_CANNOT),
    "function that declares it global and stores": (
        '__all__ = ["f"]\ndef f(): pass\ndef rebind():\n    global __all__\n    __all__ = ["g"]\n',
        _ALL_CANNOT,
    ),
    # a def or class body counts only when it declares `global __all__`
    # any occurrence beyond the one assignment, at any depth, cannot be judged
    "stop 2: function that mutates it, never called": (
        '__all__ = ["f"]\ndef f(): pass\ndef late():\n    __all__.append("g")\n',
        _ALL_CANNOT,
    ),
    "stop 2: function that mutates it, called at module scope": (
        '__all__ = ["f"]\ndef f(): pass\ndef late():\n    __all__.append("g")\nlate()\n',
        _ALL_CANNOT,
    ),
    "stop 2: class body appends": (
        '__all__ = ["x"]\nx = 1\nclass K:\n    __all__.append("missing")\n',
        _ALL_CANNOT,
    ),
    "stop 2: lambda reads it": (
        '__all__ = ["f"]\ndef f(): pass\nk = lambda: __all__\n',
        _ALL_CANNOT,
    ),
    "class body that reads it": (
        '__all__ = ["f"]\ndef f(): pass\nclass K:\n    n = len(__all__)\n',
        _ALL_CANNOT,
    ),
    # a local or a parameter of that name is not told from the module's: cannot judge
    "comprehension target": (
        '__all__ = ["f"]\ndef f(): pass\nx = [1 for __all__ in range(2)]\n',
        _ALL_CANNOT,
    ),
    "function parameter": (
        '__all__ = ["f"]\ndef f(__all__): return __all__\n',
        _ALL_CANNOT,
    ),
    "function parameter, unused": (
        '__all__ = ["f"]\ndef f(__all__): pass\n',
        _ALL_CANNOT,
    ),
    "lambda parameter": (
        '__all__ = ["f"]\ndef f(): pass\nk = lambda __all__: __all__.pop()\n',
        _ALL_CANNOT,
    ),
    "function local": (
        '__all__ = ["f"]\ndef f():\n    __all__ = ["x"]\n    return __all__\n',
        _ALL_CANNOT,
    ),
    "class local": (
        '__all__ = ["f"]\ndef f(): pass\nclass K:\n    __all__ = ["y"]\n',
        _ALL_CANNOT,
    ),
    "bare annotation": (
        '__all__: list\n__all__ = ["f"]\ndef f(): pass\n',
        _ALL_CANNOT,
    ),
    "nonlocal declaration": (
        '__all__ = ["f"]\ndef f():\n    __all__ = []\n    def g():\n        nonlocal __all__\n    return g\n',
        _ALL_CANNOT,
    ),
}


@pytest.mark.parametrize("case", sorted(_ALL_ROWS))
def test_each___all___reference_gets_the_verdict_its_row_gives(case):
    text, expected = _ALL_ROWS[case]
    assert _verdicts(text) == expected, case


def test_a_local_all_alone_cannot_be_told_from_the_modules():
    [(line, message)] = sc.judge_init("def f():\n    __all__ = ['x']\n")
    assert line == 2 and "cannot be judged" in message, (line, message)


def test_a_submodule_beside_is_not_bound_where_a_namespace_edit_can_remove_it(
    tmp_path,
):
    _put(tmp_path, "pkg/sub.py", "")
    text = 'import sys\ndelattr(sys.modules[__name__], "sub")\n__all__ = ["sub"]\n'
    [(_, message)] = sc.judge_init(text, str(tmp_path / "pkg"))
    assert "cannot be judged" in message and _EDIT_FIX in message, message


def test_a_cannot_judge_all_names_its_line_and_the_fix():
    text = '__all__ = ["f"]\ndef f(): pass\n__all__ += ["g"]\n'
    [(line, message)] = sc.judge_init(text)
    assert line == 3, message
    assert "cannot be judged" in message and "one assignment" in message, message


def test_a_site_the_tree_cannot_show_leaves_a_bound_name_passing():
    text = 'from .mod import *\nimport os\ndef __getattr__(n): raise AttributeError(n)\n__all__ = ["os"]\n'
    assert sc.judge_init(text) == []


def test_a_submodule_beside_the_init_is_bound_even_where_the_tree_cannot_judge(
    tmp_path,
):
    _put(tmp_path, "pkg/__init__.py", 'from m import *\n__all__ = ["sub"]\n')
    _put(tmp_path, "pkg/sub.py", "")
    text = (tmp_path / "pkg/__init__.py").read_text(encoding="utf-8")
    assert sc.judge_init(text, str(tmp_path / "pkg")) == []


def test_check_d_reports_the_unparseable_init_that_check_c_skips(tmp_path, monkeypatch):
    _keel_shaped(tmp_path, "def broken(:\n")
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "_PARSE_REPORTED", set())
    monkeypatch.setattr(cs, "_PARSE_DEFERRED", set())
    monkeypatch.setattr(cs, "_declared_python_floor", lambda: (3, 10))
    cs.check_D()
    assert len(cs.errors) == 1, cs.errors
    assert "src/pkg/__init__.py" in cs.errors[0], cs.errors
    assert "cannot be parsed" in cs.errors[0], cs.errors


def test_ordinary_modules_attribute_is_not_a_namespace_edit():
    source = 'class Container:\n    modules = {}\nc = Container()\nc.modules.clear()\n__all__ = ["Container"]\n'
    assert sc.judge_init(source) == []


@pytest.mark.parametrize(
    "binding, target",
    [
        ("import sys as runtime", "runtime.modules"),
        ("from sys import modules", "modules"),
        ("from sys import modules as loaded", "loaded"),
    ],
)
def test_imported_sys_modules_edits_are_namespace_edits(binding, target):
    source = binding + "\nvalue = 1\n" + target + '.clear()\n__all__ = ["value"]\n'
    assert any("edit of sys.modules" in message for _, message in sc.judge_init(source))


@pytest.mark.parametrize(
    "expression",
    [
        "lambda: globals().clear()",
        "[globals().clear() for _ in [0]]",
        "lambda: sys.modules.clear()",
        "[sys.modules.clear() for _ in [0]]",
    ],
)
def test_deferred_namespace_edits_remain_visible(expression):
    source = "import sys\nvalue = 1\nedit = " + expression + '\n__all__ = ["value"]\n'
    assert sc.judge_init(source)


def test_local_parameter_does_not_resolve_to_imported_sys():
    source = (
        'import sys\ndef helper(sys):\n    sys.modules.clear()\n__all__ = ["helper"]\n'
    )
    assert sc.judge_init(source) == []


@pytest.mark.parametrize(
    "body",
    [
        "class C:\n    sys = object()\n    def edit():\n        sys.modules.clear()\n",
        "edit = [sys for sys in [sys.modules.clear()]]\n",
    ],
)
def test_class_and_comprehension_bindings_do_not_hide_outer_namespace_edits(body):
    source = "import sys\nvalue = 1\n" + body + '__all__ = ["value"]\n'
    assert sc.judge_init(source)


@pytest.mark.parametrize(
    "binding, target",
    [
        ("import os\nX = os.sys.modules[__name__]", "X"),
        ("from os import sys", "sys.modules[__name__]"),
        ("", '__import__("sys").modules[__name__]'),
        ("X = resolve_module()", "X"),
    ],
)
@pytest.mark.parametrize(
    "edit",
    [
        'delattr({target}, "C")',
        'setattr({target}, "C", 0)',
        "del {target}.C",
        'del {target}.__dict__["C"]',
    ],
)
def test_unresolved_namespace_edit_cannot_certify_exports(binding, target, edit):
    source = (
        binding
        + "\nclass C: pass\n"
        + edit.format(target=target)
        + '\n__all__ = ["C"]\n'
    )
    assert sc.judge_init(source)


@pytest.mark.parametrize(
    "edit", ['delattr(C, "value")', 'setattr(C, "value", 0)', "del C.value"]
)
def test_edits_to_a_plain_class_are_distinct_from_module_edits(edit):
    source = "class C:\n    value = 1\n" + edit + '\n__all__ = ["C"]\n'
    assert sc.judge_init(source) == []


@pytest.mark.parametrize(
    "body",
    [
        "def f():\n    d = {'a': 1}\n    del d['a']\n",
        "CACHE = {}\ndef f(k):\n    del CACHE[k]\n",
        "class D:\n    def close(self):\n        del self._h\n",
        "def f(self, v):\n    setattr(self, 'x', v)\n",
        "def f(self, name, v):\n    setattr(self, name, v)\n",
        "def f(o):\n    del o.__dict__['x']\n",
        "def f(registry):\n    registry.modules.pop('x')\n",
    ],
)
def test_an_edit_that_names_no_export_is_ordinary_code(body):
    source = "class C: pass\n" + body + '__all__ = ["C"]\n'
    assert sc.judge_init(source) == []


@pytest.mark.parametrize(
    "binding, target",
    [
        ("import sys\nm = sys", "m.modules"),
        ("import sys\nm = sys.modules", "m"),
        ("import os", "os.sys.modules"),
        ("from os import sys", "sys.modules"),
        ("", '__import__("sys").modules'),
    ],
)
def test_an_alias_of_sys_does_not_hide_a_namespace_edit(binding, target):
    source = (
        binding
        + "\nclass C: pass\n"
        + target
        + '[__name__].__dict__.pop("C")\n__all__ = ["C"]\n'
    )
    assert sc.judge_init(source)


@pytest.mark.parametrize(
    "binding",
    [
        "ns: dict = sys.modules[__name__].__dict__",
        "runtime: object = sys\nns = runtime.modules[__name__].__dict__",
        "(ns := sys.modules[__name__].__dict__)",
        "ns, = (sys.modules[__name__].__dict__,)",
        "[ns] = [sys.modules[__name__].__dict__]",
        "for ns in [sys.modules[__name__].__dict__]:\n    ns.pop('x')",
        "with manager(sys.modules[__name__].__dict__) as ns:\n    ns.pop('x')",
        "edits = [ns.pop('x') for ns in [sys.modules[__name__].__dict__]]",
        "edit = lambda: (ns := sys.modules[__name__].__dict__).pop('x')",
        "match sys.modules[__name__].__dict__:\n    case ns:\n        ns.pop('x')",
    ],
)
def test_namespace_alias_binding_forms_cannot_hide_deletion(binding):
    source = "import sys\nx = 1\n" + binding + "\nns.pop('x')\n__all__ = ['x']\n"
    findings = sc.judge_init(source)
    assert findings
    assert all("cannot be judged" in message for _, message in findings)


@pytest.mark.parametrize("parameter", ["m", "*m", "**m", "*, m", "m=None"])
@pytest.mark.parametrize("binding", ["m =", "m: object ="])
def test_parameter_rebound_to_namespace_remains_an_alias(parameter, binding):
    source = (
        "import sys\nx = 1\ndef remove("
        + parameter
        + "):\n    "
        + binding
        + " sys.modules[__name__]\n    m.__dict__.pop('x')\n"
        + "__all__ = ['x']\n"
    )
    assert any("edit of sys.modules" in message for _, message in sc.judge_init(source))


@pytest.mark.parametrize(
    "body",
    [
        "major, minor = sys.version_info[:2]",
        "for p in sys.path:\n    pass",
        "os.environ['K'] = sys.executable",
        "self.n = sys.maxsize",
        "with open(sys.argv[0]) as f:\n    pass",
        "match sys.platform:\n    case _: pass",
        "for n in list(sys.modules):\n    pass",
        "ys = [p for p in sys.path]",
        "modules = [sys.modules['other']]",
        "consume(sys.modules['other'].__dict__)",
        "ns = D",
        "ns: dict = D",
        "(ns := D)",
        "n = len(D)",
        "present = 'x' in D",
        "absent = 'y' not in D",
        "for k in D:\n    pass",
        "ys = [k for k in D]",
        "n = D.get('x')",
        "n = D['x']",
        "m = sys.modules[__name__]\nys = [1 for m in [{}] if m.pop('x', 1)]",
        "ys = [1 for D in [{}] if D.pop('x', 1)]",
        "ys = [1 for D in [{}] for k in D if D.pop('x', 1)]",
    ],
)
def test_namespace_reads_and_plain_aliases_are_accepted(body):
    source = "import sys\nimport os\nx = 1\nD = sys.modules[__name__].__dict__\n"
    assert sc.judge_init(source + body + "\n" + _TAIL) == []


@pytest.mark.parametrize(
    "namespace",
    ["D", "sys.modules[__name__]", "sys.modules[__name__].__dict__"],
)
@pytest.mark.parametrize(
    "body",
    [
        "def remove(ns={ns}):\n    ns.pop('x')",
        "def remove(*, ns={ns}):\n    ns.pop('x')",
        "remove = lambda ns={ns}: ns.pop('x')",
        "ns = {ns} if condition else None",
        "ns = None or {ns}",
        "h = [{ns}]",
        "h = []\nh += [{ns}]",
        "class C:\n    ns = {ns}",
        "class C:\n    (ns := {ns})",
        "C.ns = {ns}",
        "consume({ns})",
        "consume(ns={ns})",
        "consume((ns := {ns}))",
        "found = {ns} in sink",
        "found = {ns} not in sink",
        "found = 'x' in {ns} in sink",
        "ns, = ({ns},)",
        "with manager({ns}) as ns:\n    pass",
        "match {ns}:\n    case ns: pass",
        "def expose():\n    return {ns}",
        "ys = [1 for k in [0] if {ns}.pop('x') for D in [dict()]]",
    ],
)
def test_namespace_occurrences_outside_aliases_and_reads_are_refused(namespace, body):
    source = "import sys\nx = 1\nD = sys.modules[__name__].__dict__\n"
    findings = sc.judge_init(source + body.format(ns=namespace) + "\n" + _TAIL)
    assert len(findings) == 1
    assert "cannot be judged" in findings[0][1]
    assert _EDIT_FIX in findings[0][1]


@pytest.mark.parametrize(
    "body",
    [
        "pop = sys.modules[__name__].__dict__.pop\npop('x')",
        "sys.modules[__name__].__delattr__('x')",
        "def a():\n    global m\n    m = sys.modules[__name__]\n"
        "def b():\n    m.__dict__.pop('x')",
        "def a():\n    global s\n    s = sys\n"
        "def b():\n    s.modules[__name__].__dict__.pop('x')",
        "s, z = sys, 1\ns.modules[__name__].__dict__.pop('x')",
        "for s in [sys]:\n    s.modules[__name__].__dict__.pop('x')",
        "r, z = sys.modules, 0\nr[__name__].__dict__.pop('x')",
        "sys.modules.get(__name__).__dict__.pop('x')",
        "importlib.import_module(__name__).__dict__.pop('x')",
        "getattr(sys, 'modules')[__name__].__dict__.pop('x')",
        "getattr(sys.modules[__name__], '__dict__').pop('x')",
        "getattr(sys.modules[__name__], name).pop('x')",
        "getattr(sys.modules[__name__], '__delattr__')('x')",
    ],
)
def test_a_module_reached_through_an_unfollowed_form_is_refused(body):
    source = "import importlib\nimport sys\nx = 1\n" + body + "\n__all__ = ['x']\n"
    findings = sc.judge_init(source)
    assert findings
    assert all("cannot be judged" in message for _, message in findings)


@pytest.mark.parametrize(
    "body",
    [
        "n = getattr(sys.modules[__name__], 'x')",
        "def __getattr__(name):\n    return getattr(sys.modules[__name__], 'x')",
        "n = hasattr(sys.modules[__name__], 'x')",
        "names = dir(sys.modules[__name__])",
        "names = sorted(sys.modules[__name__].__dict__)",
        "here = sys.modules[__name__] is None",
        "n = sys.modules[__name__].x",
        "n = sys.modules[__name__].__doc__",
        "loaded = 'json' in sys.modules",
        "m = sys.modules.get('json')",
        "def get(name):\n    return name\nn = get(__name__)",
        "found = __name__ in sys.modules is not None",
        "frozen = getattr(sys, 'frozen', False)",
        "out = sys.__stdout__",
        "runtime = sys\nn = runtime.maxsize",
    ],
)
def test_a_read_of_sys_or_the_module_is_accepted(body):
    assert sc.judge_init("import sys\nx = 1\n" + body + "\n" + _TAIL) == []


_STAR = "from .mod import *\n__all__ = ['f']\n"


def test_a_name_only_a_star_import_may_supply_is_a_note_that_fails_nothing(
    tmp_path, capsys, monkeypatch
):
    roots = _keel_shaped(tmp_path, _STAR)
    code, out, err = _run(tmp_path, roots, capsys)
    assert code == ExitCode.OK, (out, err)
    assert "note: src/pkg/__init__.py:2: __all__ lists 'f'" in out, out
    assert "a star import may supply it" in out, out
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "warnings", [])
    cs.check_C()
    assert cs.errors == []
    [message] = cs.warnings
    assert "src/pkg/__init__.py:2:" in message and "a star import" in message, message


def test_a_caller_with_no_place_for_notes_gets_them_as_findings(tmp_path):
    [(line, message)] = sc.judge_init(_STAR)
    assert line == 2 and "cannot be judged" in message, message
    _keel_shaped(tmp_path, _STAR)
    _, _, findings, _ = sc.judge_roots(str(tmp_path), [str(tmp_path / "src")])
    assert [(path, line) for path, line, _ in findings] == [("src/pkg/__init__.py", 2)]
