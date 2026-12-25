"""
title: Unit — project imports require Python tree evidence
kind: tests
layer: n/a
summary: Checks project import evidence, conservative path unions, delayed reads, evaluated annotations and named traversal refusals in temporary trees. Safe reads before a later config-path assignment remain excluded; unreadable source and unresolved directory evidence fail loudly.
"""

import ast
import inspect
import os
import sys
from pathlib import Path
from typing import Any

import pytest

import optional_deps
import source_tree as st

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "values",
    [
        ["out/project.json", "log.txt", "config/x.json"],
        ["out/project.json", "config/x.json"],
        ["log.txt", "config/x.json"],
        ["project.json", "out/x.json"],
    ],
)
def test_path_alternatives_do_not_mix_suffix_positions(values: list[str]) -> None:
    source = "".join("p = %r\n" % value for value in values)
    # A branch keeps all assignments relevant to the read.
    source = "if flag:\n" + "".join(
        "    " + line + "\n" for line in source.splitlines()
    )
    source += "open(p)"
    assert st.config_path_reads(ast.parse(source), ["config/project.json"]) == []


def test_overwrite_with_a_possible_config_basename_keeps_the_read() -> None:
    source = (
        'if flag:\n    n = "project.json"\nelse:\n    n = "x.json"\n'
        'def g(root):\n    p = "config/project.json"\n'
        "    p = os.path.join(root, n)\n    open(p)"
    )
    assert st.config_path_reads(ast.parse(source), ["config/project.json"]) == [
        (8, "config/project.json")
    ]


def test_division_of_bound_names_keeps_the_declared_suffix() -> None:
    source = (
        'name = "config/project.json"\n'
        "def read(root):\n    return (root / name).read_text()"
    )
    assert st.config_path_reads(ast.parse(source), ["config/project.json"]) == [
        (3, "config/project.json")
    ]


def test_split_of_a_bound_path_keeps_the_declared_suffix() -> None:
    source = (
        'name = "config/project.json"\n'
        'parts = name.split("/")\nopen(os.path.join(root, *parts))'
    )
    assert st.config_path_reads(ast.parse(source), ["config/project.json"]) == [
        (3, "config/project.json")
    ]


def test_config_nested_lambdas_raise_a_named_refusal(tmp_path: Path) -> None:
    path = tmp_path / "deep.py"
    path.write_text("lambda: " * 1000 + "0", encoding="utf-8")
    tree = st.parse(tmp_path, "deep.py")
    with pytest.raises(st.SourceTreeError, match="deep.py:.*travers"):
        st.config_path_reads(tree, ["config/project.json"])


def test_config_self_join_growth_is_refused() -> None:
    source = 'p = "start"\n'
    source += "".join('p = os.path.join(p, "s%d")\n' % i for i in range(800))
    source += "open(p)"
    with pytest.raises(st.SourceTreeError, match="analysis.*ceiling"):
        st.config_path_reads(ast.parse(source), ["config/project.json"])


@pytest.mark.parametrize("count", [9, 12, 800])
def test_config_path_analysis_ceiling(
    count: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = st._segments
    calls = [0]

    def counted(node: ast.AST, scope: dict[str, Any]) -> Any:
        calls[0] += 1
        return original(node, scope)

    monkeypatch.setattr(st, "_segments", counted)
    source = "".join(
        'if flag:\n    p%d = "a"\nelse:\n    p%d = "b"\n' % (i, i) for i in range(count)
    )
    source += "open(os.path.join(%s, 'config', 'project.json'))" % ", ".join(
        "p%d" % i for i in range(count)
    )
    if count == 800:
        source = 'p = "start"\n'
        source += "".join('p = os.path.join(p, "s%d")\n' % i for i in range(count))
        source += "open(p)"
    with pytest.raises(st.SourceTreeError, match="analysis.*ceiling"):
        st.config_path_reads(ast.parse(source), ["config/project.json"])
    assert calls[0] <= st._PATH_ANALYSIS_LIMIT


@pytest.mark.parametrize(
    "source",
    [
        "NAMES = (%s)\n" % ", ".join('"n%d"' % i for i in range(5000)),
        "".join('N%d = "v%d"\n' % (i, i) for i in range(3000)),
        "".join('P%d = ROOT / "d" / "f%d"\n' % (i, i) for i in range(1500)),
        "".join('L%d = ["a", "b", "c"]\n' % i for i in range(2000)),
        "".join('ROWS[%d] = {"a": "b", "c": "d"}\n' % i for i in range(2000)),
    ],
    ids=["tuple", "constants", "joins", "lists", "rows"],
)
def test_a_large_file_with_one_path_per_name_is_read(source: str) -> None:
    source += 'path = "config/project.json"\nopen(path)'
    assert st.config_path_reads(ast.parse(source), ["config/project.json"]) == [
        (source.count("\n") + 1, "config/project.json")
    ]


def test_a_deep_constant_in_an_imported_module_is_a_named_refusal(
    tmp_path: Path,
) -> None:
    (tmp_path / "deep.py").write_text(
        "NAME = " + " / ".join(['"a"'] * 900), encoding="utf-8"
    )
    try:
        tree = st.parse(tmp_path, "deep.py")
    except st.SourceTreeError:
        pytest.skip("this parser refuses the nesting itself")
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(len(inspect.stack(0)) + 300)
    try:
        with pytest.raises(st.SourceTreeError, match="deep.py: .*recursion depth"):
            st.module_paths(tree)
    finally:
        sys.setrecursionlimit(limit)


def test_joined_alternatives_report_every_possible_declared_file() -> None:
    source = (
        'if flag:\n    path = "config/project.json"\n'
        'else:\n    path = "config/practices.json"\nopen(path)'
    )
    assert st.config_path_reads(
        ast.parse(source), ["config/project.json", "config/practices.json"]
    ) == [
        (5, "config/practices.json"),
        (5, "config/project.json"),
    ]


def test_many_assignments_of_one_path_are_not_refused() -> None:
    source = "".join('path = "safe%d"\n' % i for i in range(257))
    source += 'path = "config/project.json"\nopen(path)'
    assert st.config_path_reads(ast.parse(source), ["config/project.json"]) == [
        (259, "config/project.json")
    ]


def test_unrelated_format_does_not_expand_path_alternatives() -> None:
    source = "".join(
        'if flag:\n    p%d = "a"\nelse:\n    p%d = "b"\n' % (i, i) for i in range(9)
    )
    source += 'message = "{}".format(%s)\nopen("config/project.json")' % ", ".join(
        "p%d" % i for i in range(9)
    )
    assert st.config_path_reads(ast.parse(source), ["config/project.json"]) == [
        (38, "config/project.json")
    ]


@pytest.mark.parametrize(
    "rebind",
    [
        "for path in paths:\n    pass",
        "path, other = paths",
        "(path := candidate)",
        "path += suffix",
        "import m as path",
        "from m import path",
        "from m import *",
        "with context() as path:\n    pass",
        "path: object",
        "try:\n    pass\nexcept E as path:\n    pass",
        "def path():\n    pass",
        "class path:\n    pass",
        "match value:\n    case path:\n        pass",
        "match value:\n    case [*path]:\n        pass",
        "match value:\n    case {**path}:\n        pass",
        "del path",
    ],
)
def test_every_binding_keeps_the_assignment_union(rebind: str) -> None:
    source = 'path = "safe"\n' + rebind
    source += '\nopen(path)\npath = "config/project.json"'
    assert [
        path
        for _, path in st.config_path_reads(ast.parse(source), ["config/project.json"])
    ] == ["config/project.json"]


@pytest.mark.parametrize(
    "definition, consume",
    [
        ("g = (open(path) for _ in r)", "list(g)"),
        ("g = lambda: open(path)", "g()"),
        ("def g():\n    return open(path)", "g()"),
    ],
)
def test_delayed_reads_keep_later_assignments(definition: str, consume: str) -> None:
    source = 'path = "safe"\n' + definition
    source += '\npath = "config/project.json"\n' + consume
    assert [
        path
        for _, path in st.config_path_reads(ast.parse(source), ["config/project.json"])
    ] == ["config/project.json"]


@pytest.mark.parametrize(
    "definition",
    [
        'def f(value: open("config/project.json").read()): pass',
        'async def f(value: open("config/project.json").read()): pass',
        'def f(value: open("config/project.json").read(), /): pass',
        'def f(*, value: open("config/project.json").read()): pass',
        'def f(*value: open("config/project.json").read()): pass',
        'def f(**value: open("config/project.json").read()): pass',
        'def f() -> open("config/project.json").read(): pass',
    ],
)
@pytest.mark.parametrize("deferred", [False, True])
def test_function_annotations_are_reads_unless_deferred(
    *, definition: str, deferred: bool
) -> None:
    source = definition + "\n"
    if deferred:
        source = "from __future__ import annotations\n" + source
    expected = [] if deferred else [(1, "config/project.json")]
    assert st.config_path_reads(ast.parse(source), ["config/project.json"]) == expected


def test_assertion_traversal_depth_is_a_named_refusal(tmp_path: Path) -> None:
    import assertion_quality as aq

    path = tmp_path / "test_deep.py"
    path.write_text(
        "def test_deep():\n    assert " + "not " * 1100 + "True\n", encoding="utf-8"
    )
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text("{}", encoding="utf-8")
    settings = aq.Policy((".",), 3, {}, {})
    with pytest.raises(st.SourceTreeError, match="test_deep.py:.*travers"):
        aq.scan(str(tmp_path), ["test_deep.py"], (".",), 3, [""], settings=settings)


@pytest.mark.parametrize(
    "rebind",
    [
        "for path in paths:\n    pass",
        "path, other = paths",
        "(path := candidate)",
        "path += suffix",
    ],
)
def test_nonstraight_rebindings_prevent_safe_path_refinement(rebind: str) -> None:
    source = 'path = "config/project.json"\npath = "safe"\n'
    source += rebind + "\nopen(path)"
    reads = st.config_path_reads(ast.parse(source), ["config/project.json"])
    assert [path for _, path in reads] == ["config/project.json"]


@pytest.mark.parametrize(
    "expression", ["os.path.join(root, filename)", "Path(root) / filename"]
)
def test_unknown_final_segments_do_not_prove_a_safe_path(expression: str) -> None:
    source = 'path = "config/project.json"\npath = %s\nopen(path)' % expression
    assert st.config_path_reads(ast.parse(source), ["config/project.json"]) == [
        (3, "config/project.json")
    ]


@pytest.mark.parametrize(
    "assignment", ['path = "answers.yml"', 'path: str = "answers.yml"']
)
def test_later_config_path_does_not_taint_an_earlier_safe_read(assignment: str) -> None:
    source = assignment + '\nopen(path)\npath = "config/project.json"\nopen(path)'
    assert st.config_path_reads(ast.parse(source), ["config/project.json"]) == [
        (4, "config/project.json")
    ]


def test_config_reader_accepts_python_without_try_star(monkeypatch):
    monkeypatch.delattr(ast, "TryStar", raising=False)
    tree = ast.parse("try:\n    open('config/project.json')\nexcept OSError:\n    pass")
    assert st.config_path_reads(tree, ["config/project.json"]) == [
        (2, "config/project.json")
    ]


@pytest.mark.parametrize(
    "source",
    [
        "match value:\n    case 1:\n        p = 'config/project.json'\n        open(p)",
        "if flag:\n    def read():\n        open(p)\np = 'config/project.json'",
        "try:\n    def read():\n        open(p)\nexcept OSError:\n    pass\np = 'config/project.json'",
        "class Reader:\n    def read(self):\n        open(p)\np = 'config/project.json'",
        "p = 'config/project.json'\nclass Reader:\n    p = 'other'\n    def read(self):\n        open(p)",
        "p = 'other'\nfor item in items:\n    open(p)\n    p = 'config/project.json'",
        "p = 'other'\nwhile flag:\n    open(p)\n    p = 'config/project.json'",
        "p = 'config/project.json'\nq = p\np = 'other'\nopen(q)",
    ],
)
def test_config_reads_keep_every_possible_scoped_binding(source):
    assert st.config_path_reads(ast.parse(source), ["config/project.json"])


@pytest.mark.parametrize(
    "statement",
    [
        "read = lambda: open(PATH).read()",
        "def load(file):\n    return open(file)\nread = lambda: load(PATH)",
        "def read(file=open(PATH)):\n    pass",
        "def read(*, file=open(PATH)):\n    pass",
        "read = lambda file=open(PATH): file",
        "@register(open(PATH))\ndef read():\n    pass",
        "@register(open(PATH))\nclass Reader:\n    pass",
        "class Reader(make(open(PATH))):\n    pass",
        "class Reader(metaclass=make(open(PATH))):\n    pass",
        "def outer():\n    def read(file=open(PATH)):\n        pass",
    ],
)
def test_config_reads_in_definition_parts_and_lambdas_are_seen(statement):
    source = "PATH = 'config/project.json'\n" + statement
    reads = st.config_path_reads(ast.parse(source), ["config/project.json"])
    assert [path for _, path in reads] == ["config/project.json"]


def test_a_lambda_parameter_hides_the_path_of_the_same_name():
    source = "PATH = 'config/project.json'\nread = lambda PATH: open(PATH)"
    assert st.config_path_reads(ast.parse(source), ["config/project.json"]) == []


def test_config_branch_analysis_does_not_enumerate_branch_states(monkeypatch):
    original = st._segments
    calls = []

    def bounded_segments(node, scope):
        calls.append(node)
        assert len(calls) <= 1000, "branch states multiplied"
        return original(node, scope)

    monkeypatch.setattr(st, "_segments", bounded_segments)
    source = "\n".join(
        "if flag:\n    p%d = 'config/project.json'\nelse:\n    p%d = 'other'\nopen(p%d)"
        % (index, index, index)
        for index in range(18)
    )
    assert len(st.config_path_reads(ast.parse(source), ["config/project.json"])) == 18


def test_import_edges_keep_only_the_deepest_module(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg/__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "pkg/mod.py").write_text("", encoding="utf-8")
    (tmp_path / "caller.py").write_text("import pkg.mod", encoding="utf-8")
    assert st.import_edges(tmp_path, ["caller.py"], [""]) == [
        ("caller.py", 1, "pkg/mod.py")
    ]


def test_an_import_root_is_not_itself_a_loaded_package(tmp_path):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "scripts/support.py").write_text("", encoding="utf-8")
    (tmp_path / "scripts/tool.py").write_text("import support", encoding="utf-8")
    assert st.import_edges(tmp_path, ["scripts/tool.py"], ["scripts/", ""]) == [
        ("scripts/tool.py", 1, "scripts/support.py")
    ]


@pytest.mark.parametrize(
    "body, expected",
    [
        ("p = 'config/project.json'\nopen(p)\np = 'other'", True),
        ("p = 'config/project.json'; open(p); p = 'other'", True),
        ("p = 'other'\np = 'config/project.json'\nopen(p)", True),
        ("p = 'config/project.json'\np = 'other'\nopen(p)", False),
        (
            "if condition:\n    p = 'config/project.json'\nelse:\n    p = 'other'\nopen(p)",
            True,
        ),
        ("p = 'config/project.json'\nif condition:\n    p = 'other'\nopen(p)", True),
        ("p = 'other'\nif condition:\n    p = 'config/project.json'\nopen(p)", True),
    ],
)
@pytest.mark.parametrize("in_function", [False, True])
def test_config_reads_use_bindings_at_the_read(body, expected, in_function):
    if in_function:
        body = "def read_config():\n" + "\n".join(
            "    " + line for line in body.splitlines()
        )
    reads = st.config_path_reads(ast.parse(body), ["config/project.json"])
    assert bool(reads) is expected


@pytest.mark.parametrize("head", ["mcp", "docs"])
@pytest.mark.parametrize(
    "statement", ["import {head}.types", "from {head}.types import Item"]
)
def test_directory_alone_does_not_own_an_external_import(tmp_path, head, statement):
    (tmp_path / head).mkdir()
    (tmp_path / "caller.py").write_text(statement.format(head=head), encoding="utf-8")
    assert st.unresolved_imports(tmp_path, ["caller.py"], [""]) == []
    assert st.import_edges(tmp_path, ["caller.py"], [""]) == []


@pytest.mark.parametrize("head", ["mcp", "docs"])
def test_a_regular_package_owns_a_missing_import(tmp_path, head):
    (tmp_path / head).mkdir()
    (tmp_path / head / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "caller.py").write_text(
        f"from {head}.missing import Item", encoding="utf-8"
    )
    assert st.unresolved_imports(tmp_path, ["caller.py"], [""]) == [
        ("caller.py", 1, f"{head}.missing.Item")
    ]


@pytest.mark.parametrize("head", ["mcp", "docs"])
def test_a_resolved_namespace_module_is_a_project_import(tmp_path, head):
    (tmp_path / head).mkdir()
    (tmp_path / head / "local.py").write_text("", encoding="utf-8")
    (tmp_path / "caller.py").write_text(f"import {head}.local", encoding="utf-8")
    assert st.import_edges(tmp_path, ["caller.py"], [""]) == [
        ("caller.py", 1, f"{head}/local.py")
    ]
    assert st.unresolved_imports(tmp_path, ["caller.py"], [""]) == []


@pytest.mark.parametrize("sibling", ["sibling.py", "nested/sibling.py"])
@pytest.mark.parametrize("importer", ["caller.py", "scripts/a.py"])
def test_a_namespace_directory_owns_missing_submodules(tmp_path, sibling, importer):
    head = tmp_path / "scripts"
    (head / sibling).parent.mkdir(parents=True)
    (head / sibling).write_text("", encoding="utf-8")
    (tmp_path / importer).write_text(
        "from scripts import gone\nimport scripts.gone2\n", encoding="utf-8"
    )
    assert st.unresolved_imports(tmp_path, [importer], ["", "scripts/"]) == [
        (importer, 1, "scripts.gone"),
        (importer, 2, "scripts.gone2"),
    ]


def test_a_docs_only_directory_does_not_own_an_external_import(tmp_path):
    (tmp_path / "docs" / "guides").mkdir(parents=True)
    (tmp_path / "docs" / "guides" / "intro.md").write_text("Guide", encoding="utf-8")
    (tmp_path / "caller.py").write_text("import docs.external", encoding="utf-8")
    assert st.unresolved_imports(tmp_path, ["caller.py"], [""]) == []
    assert st.import_edges(tmp_path, ["caller.py"], [""]) == []


def test_unreadable_directory_evidence_refuses_naming_the_head(tmp_path, monkeypatch):
    head = tmp_path / "scripts"
    head.mkdir()
    (tmp_path / "caller.py").write_text("import scripts.gone", encoding="utf-8")
    scandir = os.scandir

    def unreadable(path):
        if os.fspath(path) == str(head):
            raise PermissionError(13, "cannot scan", str(head))
        return scandir(path)

    monkeypatch.setattr(os, "scandir", unreadable)
    with pytest.raises(st.SourceTreeError, match=r"scripts.*cannot classify"):
        st.unresolved_imports(tmp_path, ["caller.py"], [""])


# --- env_scan: closed literal grammar ----------------------------------------------


def test_optional_dependency_policy_exposes_its_literal_environment_key():
    assert optional_deps.ENV_VAR == "KEEL_REQUIRED_EXTRAS"
    names, unjudged = st.python_env_reads(Path(optional_deps.__file__))
    assert names == {"KEEL_REQUIRED_EXTRAS"}
    assert unjudged == []


def _scan(source):
    return st.env_scan(ast.parse(source))


@pytest.mark.parametrize("module", ["os.path", "os.path.posixpath"])
def test_dotted_os_import_without_alias_binds_os_for_environment_reads(module):
    assert _scan("import " + module + "\nos.environ['A']") == ([(2, "A")], [])


@pytest.mark.parametrize("module", ["os.path", "os.path.posixpath"])
def test_dotted_os_import_without_alias_binds_os_for_handoffs(module):
    assert _scan("import " + module + "\nx = os") == ([], [(2, "handoff")])


def test_dotted_os_import_with_alias_binds_only_the_alias():
    assert _scan(
        "import os.path as p\nos.environ['A']\nx = os\np.environ['A']\ny = p"
    ) == (
        [],
        [],
    )


@pytest.mark.parametrize(
    "expression",
    [
        "ENV['A']",
        "ENV.get('A')",
        "ENV.get('A', None)",
        "ENV.pop('A')",
        "ENV.pop('A', None)",
        "ENV.setdefault('A')",
        "ENV.setdefault('A', 'x')",
        "'A' in ENV",
        "ENV['A'] = 'x'",
        "del ENV['A']",
    ],
)
@pytest.mark.parametrize(
    "prefix, mapping",
    [
        ("import os", "os.environ"),
        ("import os as o", "o.environ"),
        ("from os import environ", "environ"),
        ("from os import environ as E", "E"),
    ],
)
def test_judged_mapping_shapes(expression, prefix, mapping):
    assert _scan(prefix + "\n" + expression.replace("ENV", mapping)) == ([(2, "A")], [])


@pytest.mark.parametrize("arguments", ["'A'", "'A', None"])
@pytest.mark.parametrize(
    "prefix, getter",
    [
        ("import os", "os.getenv"),
        ("import os as o", "o.getenv"),
        ("from os import getenv", "getenv"),
        ("from os import getenv as g", "g"),
    ],
)
def test_judged_getter_shapes(arguments, prefix, getter):
    assert _scan(prefix + "\n" + getter + "(" + arguments + ")") == ([(2, "A")], [])


@pytest.mark.parametrize(
    "source, sites",
    [
        # The four reviewer following holes are refused at the source reference.
        ("import os\nattr = input()\ngetattr(os, attr)['A']", [(3, "handoff")]),
        ("import os\nclass C:\n    e = os.environ\nC.e['A']", [(3, "handoff")]),
        (
            "import os\nK = 'B'\nclass C:\n    x = os.environ[K]\n    K = 'A'",
            [(4, "dynamic-key")],
        ),
        (
            "import os\ndef f(environ):\n    environ = os.environ\n    return environ['A']",
            [(3, "handoff")],
        ),
        ("import os\nos.environ[key]", [(2, "dynamic-key")]),
        ("import os\nos.environ.get(key)", [(2, "dynamic-key")]),
        ("import os\nos.getenv(key)", [(2, "dynamic-key")]),
        ("import os\nkey in os.environ", [(2, "dynamic-key")]),
        ("import os\n'A' not in os.environ", [(2, "dynamic-key")]),
        ("import os\nK = 'A'\nos.environ[K]", [(3, "dynamic-key")]),
        ("import os\nos.environ[b'A']", [(2, "dynamic-key")]),
        ("import os\nos.getenv(key='A')", [(2, "dynamic-key")]),
        ("import os\nos.environ.get(*args)", [(2, "dynamic-key")]),
        ("import os\nos.environ.get('A', **kw)", [(2, "dynamic-key")]),
        ("import os\nos.environ['A'] += 'x'", [(2, "dynamic-key")]),
        ("import os\nos.environb[b'A']", [(2, "handoff")]),
        ("import os\nos.getenvb(b'A')", [(2, "handoff")]),
        ("import os\nos.putenv('A', 'x')", [(2, "handoff")]),
        ("import os\nos.unsetenv('A')", [(2, "handoff")]),
        ("import os\ngetattr(os, 'environ')['A']", [(2, "handoff")]),
        ("import os\ngetattr(os, 'path')", [(2, "handoff")]),
        ("import os\ne = os.environ\ne['A']", [(2, "handoff")]),
        ("import os\ng = os.getenv\ng('A')", [(2, "handoff")]),
        ("import os\ne, g = os.environ, os.getenv", [(2, "handoff"), (2, "handoff")]),
        ("import os\nf(os.environ)", [(2, "handoff")]),
        ("import os\nf(os.getenv)", [(2, "handoff")]),
        ("import os\nf(os.environ.get)", [(2, "handoff")]),
        ("import os\ndef f():\n    return os.environ", [(3, "handoff")]),
        ("import os\nos.environ", [(2, "handoff")]),
        ("import os\nos.environ.copy()", [(2, "whole-environment")]),
        ("import os\nos.environ.items()", [(2, "whole-environment")]),
        ("import os\nos.environ.keys()", [(2, "whole-environment")]),
        ("import os\nos.environ.values()", [(2, "whole-environment")]),
        ("import os\nos.environ.update(A='1')", [(2, "whole-environment")]),
        ("import os\nos.environ.clear()", [(2, "whole-environment")]),
        ("import os\ndict(os.environ)", [(2, "whole-environment")]),
        ("import os\nfor k in os.environ:\n    pass", [(2, "whole-environment")]),
        ("import os\n[k for k in os.environ]", [(2, "whole-environment")]),
        ("import os\n{**os.environ}", [(2, "whole-environment")]),
        ("import os\nos.environ | {}", [(2, "whole-environment")]),
        ("import os\nos.environ == {}", [(2, "whole-environment")]),
        ("def f():\n    import os as o\n    return o.environ['A']", [(3, "handoff")]),
        ("from os import environb as E\nE[b'A']", [(2, "handoff")]),
        ("import os as o\no = other\no.environ['A']", [(3, "handoff")]),
        ("from os import environ as E\nE = {}\nE['A']", [(3, "handoff")]),
    ],
)
def test_unjudged_shapes(source, sites):
    assert _scan(source) == ([], sites)


@pytest.mark.parametrize(
    "body",
    [
        "other = os\nother.environ['A']",
        "other = os\nother.getenv('A')",
        "first = second = os\nsecond.environ['A']",
        "other: object = os\nother.environ['A']",
        "consume(os)",
        "def f(module=os):\n    return module.environ['A']",
        "def f():\n    return os",
    ],
)
def test_module_handoffs_are_unjudged_at_the_source(body):
    reads, sites = _scan("import os\n" + body)
    assert reads == []
    assert sites == [(2 if not body.startswith("def f():") else 3, "handoff")]


def test_aliased_module_handoffs_are_unjudged_too():
    assert _scan("import os as system\nother = system\nother.getenv('A')") == (
        [],
        [(2, "handoff")],
    )


def test_a_builtin_attribute_existence_probe_does_not_hand_off_the_module():
    assert _scan("import os\nhasattr(os, 'waitid')") == ([], [])


@pytest.mark.parametrize(
    "source",
    [
        "import os\nhasattr = consume\nhasattr(os, 'waitid')",
        "import os\ndef f(hasattr):\n    hasattr(os, 'waitid')",
        "import os\nfrom other import hasattr\nhasattr(os, 'waitid')",
        "import os\nfrom other import *\nhasattr(os, 'waitid')",
        "import os\ndef hasattr(module, name):\n    pass\nhasattr(os, 'waitid')",
        "import os\nhasattr(os, name)",
    ],
)
def test_only_literal_unshadowed_existence_probes_avoid_a_handoff(source):
    reads, sites = _scan(source)
    assert reads == []
    assert sites == [(len(source.splitlines()), "handoff")]


@pytest.mark.parametrize(
    "source",
    [
        "def f(environ):\n    return environ['A']",
        "def f(getenv):\n    return getenv('A')",
        "f = lambda environ: environ.get('A')",
        "environ = {}\nenviron['A']",
        "getenv = lambda key: key\ngetenv('A')",
        "import config\nconfig.environ['A']",
        "def f(self):\n    return self.environ['A']",
    ],
)
def test_unrelated_names_are_not_environment_references(source):
    assert _scan(source) == ([], [])


def test_literal_empty_key_is_judged():
    assert _scan("import os\nos.environ['']") == ([(2, "")], [])


def test_python_env_reads_returns_names_and_sites(tmp_path):
    path = tmp_path / "m.py"
    path.write_text(
        "import os\nos.environ[key]\nos.getenv('A')\ndict(os.environ)\n",
        encoding="utf-8",
    )
    assert st.python_env_reads(path) == (
        {"A"},
        [(2, "dynamic-key"), (4, "whole-environment")],
    )
