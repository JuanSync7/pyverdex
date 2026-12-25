"""
title: Unit — Python source check boundaries
kind: tests
layer: n/a
summary: Scope, class-header, command and source-decoding regressions keep Python checks from hiding defects or reporting unrelated names as defects; a refused visibility walk preserves other findings.
"""

import ast
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import traceability as tr  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("foreign_first", [True, False])
def test_exception_imports_stay_in_their_function(*, foreign_first: bool) -> None:
    foreign = "def foreign():\n    from vendor import Error\n    raise Error()\n"
    owned = "def owned():\n    from json import Error\n    raise Error()\n"
    source = foreign + owned if foreign_first else owned + foreign
    found = cs._foreign_exception_raises(ast.parse(source), set(), {"json"}, set())
    assert found == [(3 if foreign_first else 6, "Error")]


def test_an_import_in_a_sibling_does_not_bind_an_unimported_raise() -> None:
    source = (
        "def first():\n    from vendor import Error\n    raise Error()\n"
        "def second():\n    raise Error()\n"
    )
    assert cs._foreign_exception_raises(ast.parse(source), set(), set(), set()) == [
        (3, "Error")
    ]


@pytest.mark.parametrize(
    "source",
    [
        "try:\n    from vendor import Error\nexcept ImportError:\n"
        "    from othervendor import Error\nraise Error()\n",
        "if flag:\n    from vendor import Error\nelse:\n"
        "    from vendor.errors import Error\nraise Error()\n",
        "try:\n    from vendor import Error\nexcept ImportError:\n"
        "    class Error(Exception):\n        pass\nraise Error()\n",
        "try:\n    from vendor import Error\nexcept ImportError:\n"
        "    Error = Exception\nraise Error()\n",
        "try:\n    import vendor\nexcept ImportError:\n"
        "    vendor = None\nraise vendor.Error()\n",
        "if flag:\n    from vendor import Error\nelse:\n"
        "    from json import Error\nraise Error()\n",
        "if flag:\n    from json import Error\nelse:\n"
        "    from vendor import Error\nraise Error()\n",
    ],
)
def test_exception_ambiguity_judges_every_import_candidate(source: str) -> None:
    found = cs._foreign_exception_raises(ast.parse(source), set(), {"json"}, set())
    name = "vendor" if "raise vendor." in source else "Error"
    assert found == [(len(source.splitlines()), name)]


@pytest.mark.parametrize(
    "source",
    [
        "try:\n    import os\nexcept ImportError:\n    os = None\nos.mkdir('x')\n",
        "import os\ndef f():\n    global os\n    os = m\nos.mkdir('x')\n",
    ],
)
def test_writer_ambiguity_keeps_import_candidates(source: str) -> None:
    assert cs._write_sites(ast.parse(source)) == [
        (len(source.splitlines()), "os.mkdir")
    ]


@pytest.mark.parametrize(
    "expression",
    [
        "[0 for subprocess in subprocess.run([])]",
        "{0 for subprocess in subprocess.run([])}",
        "{0: 0 for subprocess in subprocess.run([])}",
        "(0 for subprocess in subprocess.run([]))",
    ],
)
def test_first_comprehension_iterable_uses_enclosing_scope(expression: str) -> None:
    findings = cs.spawn_findings("import subprocess\n" + expression, "scripts/job.py")
    assert len(findings) == 1 and "env=" in findings[0], findings


def test_comprehension_loop_binding_keeps_environment_taint() -> None:
    source = (
        "import os\nfrom child_env import build_child_env\n"
        "[build_child_env(extra=value) for value in os.environ]\n"
    )
    findings = cs.spawn_findings(source, "scripts/job.py")
    assert any("parent's environment" in finding for finding in findings)


@pytest.mark.parametrize("waiver_line", ["base", "closing"])
def test_frozen_waiver_covers_the_complete_class_header(waiver_line: str) -> None:
    source = (
        "# practice: frozen-config\nclass Config(\n    object,"
        + ("  # practice-ok: external contract" if waiver_line == "base" else "")
        + "\n):"
        + ("  # practice-ok: external contract" if waiver_line == "closing" else "")
        + "\n    pass\n"
    )
    assert (
        cs._frozen_config_violations(
            ast.parse(source),
            source,
            "practice: frozen-config",
            cs._practice_ok_lines(source),
        )
        == []
    )


def test_a_decorator_waiver_does_not_waive_the_class_header() -> None:
    source = (
        "# practice: frozen-config\n@decorate  # practice-ok: decorator only\n"
        "class Config:\n    pass\n"
    )
    assert cs._frozen_config_violations(
        ast.parse(source),
        source,
        "practice: frozen-config",
        cs._practice_ok_lines(source),
    ) == [(3, "Config")]


@pytest.mark.parametrize("kind", ["def", "async def"])
def test_function_closing_header_waiver_with_an_inline_body(kind: str) -> None:
    source = (
        kind + " f(\n    value: Tensor,\n): return value  # practice-ok: reviewed\n"
    )
    assert cs._naked_tensor_params(ast.parse(source), source, {"Tensor"}) == []


def test_a_decorator_waiver_does_not_waive_the_function_header() -> None:
    source = (
        "@decorate(  # practice-ok: decorator only\n    option=True,\n)\n"
        "def f(value: Tensor):\n    return value\n"
    )
    assert cs._naked_tensor_params(ast.parse(source), source, {"Tensor"}) == [
        (4, "value", "Tensor")
    ]


@pytest.mark.parametrize(
    "argument", ["frozen=False", "frozen=None", "frozen=flag", "**options"]
)
def test_attrs_frozen_requires_a_true_override(argument: str) -> None:
    source = (
        "from attrs import frozen\n@frozen(%s)\n"
        "class Config:  # practice: frozen-config\n    value: int\n" % argument
    )
    assert cs._frozen_config_violations(
        ast.parse(source), source, "practice: frozen-config", set()
    ) == [(3, "Config")]


@pytest.mark.parametrize(
    "header",
    [
        "class Config(\n    object,\n):  # practice: frozen-config\n",
        "class Config(\n    object,  # practice: frozen-config\n):\n",
    ],
)
def test_markers_cover_the_whole_class_header(header: str) -> None:
    source = header + "    pass\n"
    assert cs._frozen_config_violations(
        ast.parse(source), source, "practice: frozen-config", set()
    ) == [(1, "Config")]


@pytest.mark.parametrize(
    "body",
    [
        "def f(subprocess=subprocess.run([])):\n    pass\n",
        "@subprocess.run([])\ndef f(subprocess):\n    pass\n",
        "class Job(subprocess.run([])):\n    subprocess = None\n",
        "class Job:\n    subprocess.run([])\n    subprocess = None\n",
        "class Job:\n    subprocess = subprocess.run([])\n",
        "class Job:\n    subprocess: object = subprocess.run([])\n",
        "class Job:\n    for subprocess in subprocess.run([]):\n        pass\n",
        "class Job:\n    with subprocess.run([]) as subprocess:\n        pass\n",
        "class Job:\n    def f(subprocess=subprocess.run([])):\n        pass\n",
        "class Job:\n    (subprocess := subprocess.run([]))\n",
        "def f(*, subprocess=subprocess.run([])):\n    pass\n",
        "f = lambda subprocess=subprocess.run([]): subprocess\n",
        "def f(subprocess: subprocess.run([])):\n    pass\n",
    ],
    ids=[
        "default",
        "decorator",
        "base",
        "class-body",
        "class-assignment-value",
        "class-annotated-assignment-value",
        "class-loop-iterable",
        "class-context-expression",
        "class-method-default",
        "class-named-expression-value",
        "kw-default",
        "lambda",
        "annotation",
    ],
)
def test_definition_expressions_use_the_enclosing_bindings(body: str) -> None:
    findings = cs.spawn_findings("import subprocess\n" + body, "scripts/job.py")
    assert len(findings) == 1 and "env=" in findings[0], findings


@pytest.mark.parametrize(
    "script, expected", [("pkg/__main__.py", True), ("pkg/__init__.py", False)]
)
def test_module_commands_run_the_package_main(script: str, *, expected: bool) -> None:
    assert cs._command_runs("python3 -m pkg", script) is expected


@pytest.mark.parametrize("name", ["__main__", "__init__"])
def test_module_commands_can_explicitly_name_a_package_file(name: str) -> None:
    assert cs._command_runs("python3 -m pkg." + name, "pkg/" + name + ".py")


@pytest.mark.parametrize(
    "source",
    [
        "def open(path, mode):\n    pass\nopen('x', 'w')\n",
        "def f(open):\n    open('x', 'w')\n",
        "class os:\n    pass\nos.mkdir('x')\n",
        "def f(os):\n    os.mkdir('x')\n",
        "class Path:\n    pass\nPath('x').write_text('value')\n",
        "def f(Path):\n    Path('x').write_text('value')\n",
    ],
)
def test_writer_lookalikes_are_not_filesystem_writes(source: str) -> None:
    assert cs._write_sites(ast.parse(source)) == []


@pytest.mark.parametrize(
    "source, expected",
    [
        (
            "def custom(open):\n    open('x', 'w')\n"
            "def writer():\n    open('x', 'w')\n",
            [(4, "open('w')")],
        ),
        (
            "import os\ndef custom(os):\n    os.mkdir('x')\n"
            "def writer():\n    os.mkdir('x')\n",
            [(5, "os.mkdir")],
        ),
        (
            "from pathlib import Path\ndef custom(Path):\n"
            "    Path('x').write_text('value')\n"
            "def writer():\n    Path('x').write_text('value')\n",
            [(5, "Path().write_text")],
        ),
        (
            "def custom(open):\n    open('x', 'w')\nopen('x', 'w')\n",
            [(3, "open('w')")],
        ),
    ],
)
def test_writer_shadowing_stays_in_its_scope(
    source: str, expected: list[tuple[int, str]]
) -> None:
    assert cs._write_sites(ast.parse(source)) == expected


def test_project_check_parser_recursion_is_a_finding(tmp_path: Path) -> None:
    path = tmp_path / "deep.py"
    path.write_text(
        "value = " + "+" * 100000 + "1\ndef check(root):\n    return []\n",
        encoding="utf-8",
    )
    warnings, errors = cs._run_project_check(str(path), "deep_check")
    assert warnings == []
    assert len(errors) == 1 and any(
        refusal in errors[0] for refusal in ("RecursionError", "MemoryError")
    )


@pytest.mark.parametrize(
    "expression", ["-" * 100000 + "1", "2**" * 3000 + "1"], ids=["unary", "power"]
)
def test_project_check_reports_parser_memory_refusals(
    tmp_path: Path, expression: str
) -> None:
    path = tmp_path / "deep.py"
    path.write_text(expression, encoding="utf-8")
    warnings, errors = cs._run_project_check(str(path), "deep_check")
    assert warnings == []
    assert len(errors) == 1 and "MemoryError" in errors[0]


def test_project_check_catches_a_compiler_depth_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "deep.py"
    path.write_text("def check(root):\n    return []\n", encoding="utf-8")

    def refused(*args: object, **kwargs: object) -> None:
        raise RecursionError("compiler depth")

    monkeypatch.setattr(cs, "compile", refused, raising=False)
    assert cs._run_project_check(str(path), "deep_check") == (
        [],
        ["does not compile (RecursionError: compiler depth)"],
    )


def test_class_body_uses_an_already_bound_shadow() -> None:
    source = (
        "import subprocess\nclass Job:\n    subprocess = None\n    subprocess.run([])\n"
    )
    assert cs.spawn_findings(source, "scripts/job.py") == []


def test_default_expression_keeps_its_enclosing_environment_taint() -> None:
    source = (
        "import subprocess, os\nfrom child_env import build_child_env\n"
        "parent = os.environ\ndef f(parent=None, "
        "result=subprocess.run([], env=build_child_env(extra=parent))):\n    pass\n"
    )
    findings = cs.spawn_findings(source, "scripts/job.py")
    assert any("parent's environment" in finding for finding in findings)


def test_class_assignment_keeps_its_enclosing_environment_taint() -> None:
    source = (
        "import subprocess, os\nfrom child_env import build_child_env\n"
        "parent = os.environ\nclass Job:\n"
        "    parent = subprocess.run([], env=build_child_env(extra=parent))\n"
    )
    findings = cs.spawn_findings(source, "scripts/job.py")
    assert any("parent's environment" in finding for finding in findings)


def test_project_check_accepts_utf8_bom(tmp_path: Path) -> None:
    path = tmp_path / "marked.py"
    path.write_text("\ufeffdef check(root):\n    return []\n", encoding="utf-8")
    assert cs._run_project_check(str(path), "marked_check") == ([], [])


def test_traceability_reads_utf8_bom(tmp_path: Path) -> None:
    (tmp_path / "marked.py").write_text("\ufeffvalue = 1\n", encoding="utf-8")
    assert tr._read(str(tmp_path), "marked.py") == "value = 1\n"


def test_check_d_does_not_compute_environment_taint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "src" / "consumer.py"
    source.parent.mkdir()
    source.write_text("import pkg\npkg._private\n", encoding="utf-8")
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    calls = []
    monkeypatch.setattr(cs._Module, "_taint", lambda self: calls.append(self))
    cs.check_D()
    assert calls == []


def test_check_a_reports_a_refused_chain_and_keeps_judging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "AGENTS.md").write_text("# Missing metadata\n", encoding="utf-8")
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "warnings", [])
    monkeypatch.setattr(cs, "GOVERNED", [])

    def refused(root: str) -> None:
        raise cs.corpus_level.ChainWalkRefused("blocked")

    monkeypatch.setattr(cs, "walked_paths", refused)
    cs.check_A()
    assert any(
        "cannot list visibility-chain directory: blocked" in e for e in cs.errors
    )
    assert any("frontmatter" in e and "AGENTS.md" in e for e in cs.errors)


@pytest.mark.parametrize(
    "source, what",
    [
        ("flag = False\nif flag:\n    open = print\nopen(p, 'w')\n", "open('w')"),
        ("from .compat import Path\nPath('x').write_text('v')\n", "Path().write_text"),
        ("from . import os\nos.remove('x')\n", "os.remove"),
        (
            "import os\nclass A:\n    if flag:\n        os = None\n    os.remove('x')\n",
            "os.remove",
        ),
        ("import io\nopen = io.open\nopen(p, 'w')\n", "open('w')"),
        (
            "import pathlib\nPath = pathlib.Path\nPath('x').write_text('v')\n",
            "Path().write_text",
        ),
        (
            "import importlib\nshutil = importlib.import_module('shutil')\nshutil.copy('x', 'y')\n",
            "shutil.copy",
        ),
        ("if flag:\n    def open(*args): pass\nopen(p, 'w')\n", "open('w')"),
    ],
)
def test_only_proven_local_definitions_hide_writers(source: str, what: str) -> None:
    assert cs._write_sites(ast.parse(source)) == [(len(source.splitlines()), what)]


@pytest.mark.parametrize(
    "binding",
    [
        "if flag:\n        Error = KeyError",
        "if flag:\n        class Error(Exception): pass",
        "Error = KeyError",
        "from .compat import Error",
        "from . import Error",
    ],
)
def test_class_exception_bindings_keep_possible_foreign_origins(binding: str) -> None:
    source = (
        "from vendor import Error\nclass A:\n    " + binding + "\n    raise Error()\n"
    )
    expected = [(len(source.splitlines()), "Error")]
    assert (
        cs._foreign_exception_raises(ast.parse(source), set(), set(), set()) == expected
    )


@pytest.mark.parametrize(
    "binding", ["class Error(Exception): pass", "def Error(): pass"]
)
def test_proven_local_exceptions_stay_silent(binding: str) -> None:
    source = (
        "from vendor import Error\nclass A:\n    " + binding + "\n    raise Error()\n"
    )
    assert cs._foreign_exception_raises(ast.parse(source), set(), set(), set()) == []


@pytest.mark.parametrize(
    "source",
    [
        "def f(x: Tensor):\n    # shape: (B, C)\n    return x\n",
        "# shape: (B, C)\n@decorate\ndef f(x: Tensor):\n    return x\n",
        "@decorate\n# shape: (B, C)\ndef f(x: Tensor):\n    return x\n",
        "def f(x: Tensor):\n    # practice-ok: reviewed\n    return x\n",
        "@decorate  # shape: (B, C)\ndef f(x: Tensor):\n    return x\n",
    ],
)
def test_tensor_comments_keep_the_original_header_span(source: str) -> None:
    assert cs._naked_tensor_params(ast.parse(source), source, {"Tensor"}) == []


@pytest.mark.parametrize("check", ["writers", "exceptions"])
def test_deep_lambda_scopes_are_judged(check: str) -> None:
    source = "from vendor import Error\n" + "lambda: " * 1200 + "0\n"
    source += "open('x', 'w')\nraise Error()\n"
    tree = ast.parse(source)
    if check == "writers":
        assert cs._write_sites(tree) == [(3, "open('w')")]
    else:
        assert cs._foreign_exception_raises(tree, set(), set(), set()) == [(4, "Error")]


@pytest.mark.parametrize(
    "source",
    [
        "open('x', 'w')\ndef open(*args): pass\n",
        "class A:\n    open('x', 'w')\n    def open(*args): pass\n",
    ],
)
def test_a_later_definition_cannot_hide_an_earlier_write(source: str) -> None:
    line = 2 if source.startswith("class") else 1
    assert cs._write_sites(ast.parse(source)) == [(line, "open('w')")]


@pytest.mark.parametrize(
    "source, name",
    [
        (
            "from vendor import Error\nflag = False\nif flag:\n"
            "    Error = KeyError\nraise Error()\n",
            "Error",
        ),
        ("from .compat import Error\nraise Error()\n", None),
        ("from . import Error\nraise Error()\n", None),
        (
            "import vendor\nclass A:\n    if flag:\n"
            "        vendor = None\n    raise vendor.Error()\n",
            "vendor",
        ),
        (
            "from vendor import Error\nError = compat.Error\nraise Error()\n",
            "Error",
        ),
        (
            "from vendor import Error\nError = pathlib.Path\nraise Error()\n",
            "Error",
        ),
        (
            "import vendor\nvendor = importlib.import_module('vendor')\n"
            "raise vendor.Error()\n",
            "vendor",
        ),
        ("def f(Error):\n    raise Error()\n", None),
        ("class Error(Exception): pass\nraise Error()\n", None),
        ("def Error(): pass\nraise Error()\n", None),
    ],
)
def test_exception_binding_matrix(source: str, name: str | None) -> None:
    expected = [(len(source.splitlines()), name)] if name else []
    assert (
        cs._foreign_exception_raises(ast.parse(source), set(), set(), set()) == expected
    )
