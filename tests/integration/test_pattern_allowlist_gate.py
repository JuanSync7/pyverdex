"""
title: Integration — regular expression exceptions only shrink
kind: tests
layer: n/a
summary: Counts source references to re through static imports, assignments and project re-exports under check_structure.CODE_ROOTS. Imports alone do not count; an attribute, flag, annotation or callable handoff counts once at its outermost reference. Exact reasoned site counts and file/site ceilings only shrink. Project findings use the expiring tier. Dynamic imports and runtime object mutation require review; ambiguous bindings are conservatively retained.

Not counted: a compiled pattern imported from another file, self.rx.search
after self.rx = re, and a global alias bound in another function.
"""

import ast
import json
import sys
from pathlib import Path
from typing import Mapping

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
import expiring_tier  # noqa: E402

import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration

_KEY = ("pattern_allowlist", "allowed")
# Measured from the reviewed starting inventory; deleting an exception lowers
# these too. Hand edits to the policy or these bounds remain review's concern.
# A file split in two moves its sites to a second entry: the file count rises by
# one, the site count never does.
_FILE_CEILING = 90
_SITE_CEILING = 688

Origins = dict[str, set[str]]


class _References(ast.NodeVisitor):
    def __init__(
        self,
        root: Path,
        path: str,
        roots: list[str],
        exports: dict[str, Origins],
        bindings: Origins | None = None,
        *,
        export_only: bool = False,
    ) -> None:
        self.root, self.path, self.roots = root, path, roots
        self.exports = exports
        self.export_only = export_only
        self.names = {k: set(v) for k, v in (bindings or {}).items()}
        self.enclosing: Origins | None = None
        self.lines: list[int] = []

    def origin(self, node: ast.AST) -> set[str]:
        if isinstance(node, ast.Name):
            if node.id in self.names:
                return self.names[node.id]
            if self.enclosing is not None:
                return self.enclosing.get(node.id, self.enclosing.get("*", set()))
            return self.names.get("*", set())
        if isinstance(node, ast.Attribute):
            found: set[str] = set(self.names.get(ast.unparse(node), set()))
            for base in self.origin(node.value):
                if base.startswith("re") and (base == "re" or base.startswith("re.")):
                    found.add("re")
                elif base.startswith("file:"):
                    module = self.exports.get(base[5:], {})
                    found.update(module.get(node.attr, module.get("*", set())))
            return found
        if isinstance(node, ast.IfExp):
            return self.origin(node.body) | self.origin(node.orelse)
        if isinstance(node, ast.BoolOp):
            return set().union(*(self.origin(value) for value in node.values))
        return set()

    def bind(self, name: str, origins: set[str]) -> None:
        # A branch may run or not; keeping both provenances prevents an
        # innocuous-looking alternative assignment from hiding a regex use.
        self.names.setdefault(name, set()).update(origins)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.names.setdefault(alias.asname or alias.name.split(".")[0], set())
            if alias.name == "re" or alias.name.startswith("re."):
                self.bind(alias.asname or "re", {alias.name if alias.asname else "re"})
        self._project_import(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        for alias in node.names:
            if alias.name != "*":
                self.names.setdefault(alias.asname or alias.name, set())
        if (
            not node.level
            and node.module
            and (node.module == "re" or node.module.startswith("re."))
        ):
            for alias in node.names:
                if alias.name == "*":
                    # An unresolved name after a wildcard may come from re.
                    # Counting it conservatively avoids executing the import.
                    self.bind("*", {"re"})
                else:
                    self.bind(alias.asname or alias.name, {"re." + alias.name})
            return
        self._project_import(node)
        if any(alias.name == "*" for alias in node.names):
            edges = st.import_edges(str(self.root), [self.path], self.roots)
            for _, line, imported in edges:
                if line == node.lineno:
                    for name, origins in self.exports.get(imported, {}).items():
                        if not name.startswith("_"):
                            self.bind(name, origins)

    def _project_import(self, node: ast.Import | ast.ImportFrom) -> None:
        if isinstance(node, ast.ImportFrom) and node.level and not node.module:
            package = self.path.split("/")[: -node.level]
            initializer = "/".join(package + ["__init__.py"])
            for alias in node.names:
                self.bind(
                    alias.asname or alias.name,
                    self.exports.get(initializer, {}).get(alias.name, set()),
                )
        scope = ast.Module(body=[node], type_ignores=[])
        for name, (path, attr) in st.bindings(
            str(self.root), self.path, scope, self.roots
        ).items():
            self.bind(
                name,
                {"file:" + path}
                if attr is None
                else self.exports.get(path, {}).get(
                    attr, self.exports.get(path, {}).get("*", set())
                ),
            )

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load) and any(
            v == "re" or v.startswith("re.") for v in self.origin(node)
        ):
            self.lines.append(node.lineno)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if isinstance(node.ctx, ast.Load) and any(
            v == "re" or v.startswith("re.") for v in self.origin(node)
        ):
            self.lines.append(node.lineno)
        else:
            self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        self.visit(node.value)
        for target in node.targets:
            self._assign(target, node.value)

    def _assign(self, target: ast.expr, value: ast.expr) -> None:
        if isinstance(target, ast.Name):
            self.bind(target.id, self.origin(value))
        elif isinstance(target, (ast.Tuple, ast.List)) and isinstance(
            value, (ast.Tuple, ast.List)
        ):
            for left, right in zip(target.elts, value.elts, strict=False):
                self._assign(left, right)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self.visit(node.annotation)
        if node.value is not None:
            self.visit(node.value)
            self._assign(node.target, node.value)

    def visit_NamedExpr(self, node: ast.NamedExpr) -> None:
        self.visit(node.value)
        self._assign(node.target, node.value)

    def _scope(
        self,
        node: ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
        parameters: list[ast.arg],
    ) -> None:
        if self.export_only:
            return
        bindings = self.names if self.enclosing is None else self.enclosing
        child = _References(self.root, self.path, self.roots, self.exports, bindings)
        if isinstance(node, ast.ClassDef):
            # Class namespaces do not enclose methods, nested classes, lambdas
            # or comprehensions; those resolve names in the surrounding scope.
            child.enclosing = bindings
            # Class locals appear in execution order; an absent local falls
            # back to the enclosing scope until a statement binds it.
            child.names = {}
        else:
            # Function locals shadow imports even before their assignment,
            # which Python refuses at runtime.
            for part in st.scope_nodes(node):
                if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store):
                    child.names[part.id] = set()
        for arg in parameters:
            child.names[arg.arg] = set()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self._defaults(child, node.args)
        for statement in node.body:
            if isinstance(node, ast.ClassDef):
                child._keep_outer(statement)
            child.visit(statement)
        self.lines.extend(child.lines)

    def _keep_outer(self, statement: ast.stmt) -> None:
        """Give a class name that may be unbound afterwards its outer origin too."""
        definition = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        if isinstance(statement, definition):
            return
        compound = hasattr(statement, "body") or isinstance(statement, ast.Match)
        # A branch may not run, an operator may skip a walrus and del unbinds;
        # a later read of the name then finds the enclosing scope's object.
        outer = self.enclosing or {}
        for part in ast.walk(statement):
            if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Del):
                self.bind(part.id, outer.get(part.id, outer.get("*", set())))
                continue
            if isinstance(part, ast.NamedExpr):
                name = part.target.id
            elif not compound:
                continue
            elif isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store):
                name = part.id
            elif isinstance(part, ast.alias):
                name = part.asname or part.name.split(".")[0]
            elif isinstance(part, definition):
                name = part.name
            else:
                continue
            if name not in self.names:
                self.names[name] = set(outer.get(name, outer.get("*", set())))

    def _defaults(self, child: "_References", args: ast.arguments) -> None:
        positional = args.posonlyargs + args.args
        for arg, default in zip(
            positional[len(positional) - len(args.defaults) :],
            args.defaults,
            strict=True,
        ):
            child.names[arg.arg] = self.origin(default)
        for arg, keyword_default in zip(args.kwonlyargs, args.kw_defaults, strict=True):
            if keyword_default is not None:
                child.names[arg.arg] = self.origin(keyword_default)

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.names.setdefault(node.name, set())
        args = node.args
        parameters = args.posonlyargs + args.args + args.kwonlyargs
        parameters += [a for a in (args.vararg, args.kwarg) if a is not None]
        for expr in (
            node.decorator_list
            + args.defaults
            + [d for d in args.kw_defaults if d is not None]
        ):
            self.visit(expr)
        for arg in parameters:
            if arg.annotation is not None:
                self.visit(arg.annotation)
        if node.returns is not None:
            self.visit(node.returns)
        self._scope(node, parameters)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Lambda(self, node: ast.Lambda) -> None:
        args = node.args
        parameters = args.posonlyargs + args.args + args.kwonlyargs
        parameters += [a for a in (args.vararg, args.kwarg) if a is not None]
        for expr in args.defaults + [d for d in args.kw_defaults if d is not None]:
            self.visit(expr)
        bindings = self.names if self.enclosing is None else self.enclosing
        child = _References(self.root, self.path, self.roots, self.exports, bindings)
        for arg in parameters:
            child.names[arg.arg] = set()
        self._defaults(child, args)
        child.visit(node.body)
        self.lines.extend(child.lines)

    def _comprehension(
        self, node: ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp
    ) -> None:
        bindings = self.names if self.enclosing is None else self.enclosing
        child = _References(self.root, self.path, self.roots, self.exports, bindings)
        for generator in node.generators:
            for target in ast.walk(generator.target):
                if isinstance(target, ast.Name):
                    child.names[target.id] = set()
        for index, generator in enumerate(node.generators):
            (self if index == 0 else child).visit(generator.iter)
            for condition in generator.ifs:
                child.visit(condition)
        if isinstance(node, ast.DictComp):
            child.visit(node.key)
            child.visit(node.value)
        else:
            child.visit(node.elt)
        self.lines.extend(child.lines)

    visit_ListComp = _comprehension
    visit_SetComp = _comprehension
    visit_DictComp = _comprehension
    visit_GeneratorExp = _comprehension

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.names.setdefault(node.name, set())
        for expr in node.bases + node.decorator_list:
            self.visit(expr)
        for keyword in node.keywords:
            self.visit(keyword.value)
        self._scope(node, [])


def reference_sites(
    root: Path, files: list[str], roots: list[str]
) -> dict[str, list[int]]:
    """Count static references, resolving cyclic re-exports to a fixed point."""
    trees = {path: st.parse(str(root), path) for path in files}
    exports: dict[str, Origins] = {path: {} for path in files}
    while True:
        changed = False
        for path, tree in trees.items():
            scan = _References(
                root, path, roots, exports, exports[path], export_only=True
            )
            scan.visit(tree)
            if scan.names != exports[path]:
                exports[path] = scan.names
                changed = True
        if not changed:
            break
    result: dict[str, list[int]] = {}
    for path, tree in trees.items():
        scan = _References(root, path, roots, exports, exports[path])
        scan.visit(tree)
        if scan.lines:
            result[path] = sorted(scan.lines)
    return result


def _pattern_inventory(root: Path) -> tuple[list[str], list[str]]:
    """Return additional references and stale entries; invalid inputs fail closed."""
    manifest = config_loader.read(str(root))
    allowed = config_loader.resolve(
        manifest, config_loader.rows(_KEY), config_loader.CONFIG_FILE, environ={}
    )[_KEY]
    if (
        len(allowed) > _FILE_CEILING
        or sum(entry["sites"] for entry in allowed.values()) > _SITE_CEILING
    ):
        raise st.SourceTreeError(
            "config/project.json:1: pattern_allowlist.allowed exceeds the reviewed "
            "file/site ceiling — remove exceptions; never raise the ceiling"
        )
    files = [p for p in st.python_files(root) if p.split("/", 1)[0] in cs.CODE_ROOTS]
    if not files:
        raise st.SourceTreeError("pattern allowlist: no Python files — zero items")
    sites = {
        path: lines
        for path, lines in reference_sites(
            root, st.python_files(root), st.import_layers(root)["search_roots"]
        ).items()
        if path in files
    }
    additional: list[str] = []
    stale: list[str] = []
    for path in sorted(set(sites) | set(allowed)):
        lines = sites.get(path, [])
        entry = allowed.get(path)
        ceiling = entry["sites"] if entry else 0
        if len(lines) > ceiling:
            additional.extend(
                f"{path}:{line}: uses re beyond its recorded count — replace text "
                "matching with a parser or string operation; the allowlist only shrinks"
                for line in lines
            )
        elif len(lines) < ceiling:
            stale.append(
                f"{path}:{lines[0] if lines else 1}: re count is {len(lines)}, "
                f"below recorded {ceiling} — lower pattern_allowlist.allowed sites "
                "and the ceilings, or delete the entry at zero"
            )
    return additional, stale


def pattern_findings(root: Path) -> list[str]:
    """Return all exact-count violations, without changing their tier."""
    additional, stale = _pattern_inventory(root)
    return sorted(additional + stale)


def test_pattern_policy_is_declared() -> None:
    allowed = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(_KEY),
        config_loader.CONFIG_FILE,
    )[_KEY]
    if (_ROOT / "copier.yml").is_file():
        assert len(allowed) == _FILE_CEILING, "lower the reviewed file ceiling"
        assert sum(entry["sites"] for entry in allowed.values()) == _SITE_CEILING, (
            "lower the reviewed site ceiling"
        )


def test_references_in_the_tree_match_the_shrinking_allowlist() -> None:
    additional, stale = _pattern_inventory(_ROOT)
    red = expiring_tier.apply("pattern-allowlist", additional, str(_ROOT))
    red.extend(stale)
    assert not red, "\n".join(red)


def _project(
    tmp_path: Path,
    sources: dict[str, str],
    allowed: Mapping[str, object] | None = None,
    *,
    template: bool = True,
) -> Path:
    root = tmp_path / "project"
    (root / "config").mkdir(parents=True)
    manifest = {
        "pattern_allowlist": {"allowed": {} if allowed is None else allowed},
        "import_layers": {
            "search_roots": ["", "src/"],
            "order": [["src", "tests", "scripts"]],
        },
        "expiring_tier": {
            "baseline": "config/gate-baseline.json",
            "expires": "2027-01-31",
        },
    }
    (root / "config/project.json").write_text(json.dumps(manifest), encoding="utf-8")
    if template:
        (root / "copier.yml").write_text("", encoding="utf-8")
    for path, text in sources.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return root


@pytest.mark.parametrize(
    "text, lines",
    [
        ("import re\nre.search('x', 'y')\n", [2]),
        ("import re as rx\nrx.search('x', 'y', rx.I)\n", [2, 2]),
        ("from re import search as s\ns('x', 'y')\n", [2]),
        ("import re\nrx = re\ns = rx.search\ns('x', 'y')\n", [2, 3, 4]),
        ("from re import search\nf = search\nmap(f, [])\n", [2, 3]),
        ("import re\ndef f():\n    return re.search('x', 'y')\n", [3]),
        ("import re\nclass C:\n    x = re.I\n    re = None\n", [3]),
        ("import re\nclass C:\n    re = None\n    x = re.I\n", []),
        ("import re\nclass C:\n    if flag:\n        re = None\n    x = re.I\n", [5]),
        (
            "import re\nclass C:\n    re = None\n    if flag:\n        re = 1\n"
            "    x = re.I\n",
            [],
        ),
        (
            "import re\nclass C:\n    if flag:\n        def re(): pass\n    x = re.I\n",
            [5],
        ),
        (
            "import re\nclass C:\n    if flag:\n        class re: pass\n    x = re.I\n",
            [5],
        ),
        ("import re\nclass C:\n    flag and (re := 1)\n    x = re.I\n", [4]),
        ("import re\nclass C:\n    re = 1\n    del re\n    x = re.I\n", [5]),
        (
            "import re\nclass C:\n    match flag:\n        case 1:\n"
            "            re = None\n    x = re.I\n",
            [6],
        ),
        (
            "import re\nclass C:\n    try:\n        import fast as re\n"
            "    except ImportError:\n        x = re.I\n",
            [6],
        ),
        (
            "import re\nclass C:\n    re = None\n    def f(self):\n        return re.I\n",
            [5],
        ),
        ("class C:\n    import re\n    def f(self):\n        return re.I\n", []),
        (
            "class C:\n    import re as rx\n"
            "    def f(self, flag=rx.I):\n        return rx.I\n",
            [3],
        ),
        (
            "import re\nclass C:\n    re = None\n    f = lambda: re.I\n"
            "    xs = [re.I for _ in []]\n",
            [4, 5],
        ),
        (
            "def outer():\n    import re\n    class C:\n        re = None\n"
            "        class D:\n            value = re.I\n"
            "        def f(self):\n            return re.I\n",
            [6, 8],
        ),
        ("def f():\n    import re as rx\n    return rx.I\n", [3]),
        ("def f(re):\n    return re.I\n", []),
        ("import re\ndef f(re):\n    return re.I\n", []),
        ("import re\ndef f():\n    re = object()\n    return re.I\n", []),
        ("x = 'import re; re.search(x)'\n# re.match\n", []),
        ("import re\ndef f(x: re.Pattern) -> re.Match:\n    pass\n", [2, 2]),
        (
            "import re\na, b = re.search, re.match\na('x','y'); b('x','y')\n",
            [2, 2, 3, 3],
        ),
        ("import re\ndef f(rx=re):\n    return rx.I\n", [2, 3]),
        ("import re\nf = lambda *, rx=re: rx.I\n", [2, 2]),
        ("import re\nrx = re if flag else object()\nrx.I\n", [2, 3]),
        ("import re\nrx = flag and re\nrx.I\n", [2, 3]),
        ("from re import *\n", []),
        ("from re import *\nsearch('x','y')\nmatch('x','y')\n", [2, 3]),
        ("from re._compiler import compile as c\nc('x', 0)\n", [2]),
        ("import re\nf = lambda re: re.I\n", []),
        ("import re\nf = lambda: re.I\n", [2]),
        ("import re\nx = [re.I for re in []]\nre.I\n", [3]),
        ("import re\nx = [v for v in re.findall('x','y')]\n", [2]),
    ],
)
def test_static_references_count_once_per_use(
    tmp_path: Path, text: str, lines: list[int]
) -> None:
    root = _project(tmp_path, {"src/mod.py": text})
    assert (
        reference_sites(root, ["src/mod.py"], ["", "src/"]).get("src/mod.py", [])
        == lines
    )


@pytest.mark.parametrize(
    "consumer",
    [
        "from pkg import rx\nrx.search('x','y')\n",
        "import pkg\npkg.rx.search('x','y')\n",
        "import pkg as p\np.rx.search('x','y')\n",
        "from pkg import search as s\ns('x','y')\n",
        "from pkg.bridge import s\ns('x','y')\n",
        "import pkg.bridge\npkg.bridge.s('x','y')\n",
        "from pkg.bridge import *\ns('x','y')\n",
    ],
)
def test_reexports_and_aliases_follow_project_imports(
    tmp_path: Path, consumer: str
) -> None:
    sources = {
        "src/pkg/__init__.py": "import re as rx\nfrom re import search\n",
        "src/pkg/bridge.py": "from . import search as s\n",
        "src/consumer.py": consumer,
    }
    root = _project(tmp_path, sources)
    found = reference_sites(root, sorted(sources), ["", "src/"])
    assert found["src/consumer.py"] == [2]


@pytest.mark.parametrize("count", [0, 1, 2, 3])
def test_exact_count_refuses_growth_and_requires_shrink(
    tmp_path: Path, count: int
) -> None:
    root = _project(
        tmp_path,
        {"src/mod.py": "import re\n" + "re.search('x','y')\n" * count},
        {"src/mod.py": {"reason": "recognises a token grammar", "sites": 2}},
    )
    findings = pattern_findings(root)
    if count == 2:
        assert findings == []
    elif count > 2:
        assert len(findings) == count
        for line, finding in zip(range(2, count + 2), findings, strict=True):
            assert f"src/mod.py:{line}:" in finding
            assert "beyond its recorded count" in finding
            assert "replace text matching" in finding
    else:
        assert len(findings) == 1 and f"re count is {count}" in findings[0]
        assert "lower" in findings[0]


def test_new_files_are_not_covered_by_another_files_allowance(tmp_path: Path) -> None:
    root = _project(tmp_path, {"src/new.py": "import re\nre.I\n"})
    assert pattern_findings(root)[0].startswith("src/new.py:2:")


def test_removed_and_out_of_scope_entries_are_stale(tmp_path: Path) -> None:
    allowed = {
        path: {"reason": "token grammar", "sites": 1}
        for path in ("src/gone.py", "notes/mod.py")
    }
    root = _project(tmp_path, {"src/live.py": "x = 1\n"}, allowed)
    assert len(pattern_findings(root)) == 2
    assert all("delete the entry" in line for line in pattern_findings(root))


@pytest.mark.parametrize(
    "entry",
    [
        None,
        "reason",
        {},
        {"reason": " ", "sites": 1},
        {"reason": "grammar", "sites": 0},
        {"reason": "grammar", "sites": True},
        {"reason": "grammar", "sites": 1.5},
    ],
)
def test_bad_entries_fail_closed(tmp_path: Path, entry: object) -> None:
    root = _project(tmp_path, {"src/mod.py": "x = 1\n"}, {"src/mod.py": entry})
    with pytest.raises(config_loader.ConfigError, match="pattern_allowlist"):
        pattern_findings(root)


def test_empty_and_unparseable_walks_fail_closed(tmp_path: Path) -> None:
    root = _project(tmp_path, {})
    with pytest.raises(st.SourceTreeError, match="zero items"):
        pattern_findings(root)
    (root / "src").mkdir()
    (root / "src/bad.py").write_text("def broken(\n", encoding="utf-8")
    with pytest.raises(st.SourceTreeError, match="src/bad.py"):
        pattern_findings(root)


def test_inventory_cannot_exceed_its_reviewed_ceiling(tmp_path: Path) -> None:
    root = _project(
        tmp_path,
        {"src/mod.py": "x = 1\n"},
        {"src/mod.py": {"reason": "token grammar", "sites": _SITE_CEILING + 1}},
    )
    with pytest.raises(st.SourceTreeError, match="ceiling"):
        pattern_findings(root)


def test_inventory_cannot_exceed_its_reviewed_file_ceiling(tmp_path: Path) -> None:
    root = _project(
        tmp_path,
        {"src/mod.py": "x = 1\n"},
        {
            f"src/mod{index}.py": {"reason": "token grammar", "sites": 1}
            for index in range(_FILE_CEILING + 1)
        },
    )
    with pytest.raises(st.SourceTreeError, match="file/site ceiling"):
        pattern_findings(root)


def test_generated_project_records_findings_in_the_existing_tier(
    tmp_path: Path,
) -> None:
    import datetime

    root = _project(
        tmp_path, {"src/mod.py": "import re\nre.search('x','y')\n"}, template=False
    )
    findings = pattern_findings(root)
    (root / "config/gate-baseline.json").write_text(
        json.dumps(
            {
                "commit": "template-version",
                "checks": {
                    "pattern-allowlist": [
                        expiring_tier.identity(line) for line in findings
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    before = expiring_tier.judge(
        "pattern-allowlist", findings, str(root), datetime.date(2027, 1, 1)
    )
    assert before.warned == findings and not before.red
    after = expiring_tier.judge(
        "pattern-allowlist", findings, str(root), datetime.date(2027, 1, 31)
    )
    assert after.red and not after.warned
    assert expiring_tier.judge(
        "pattern-allowlist", findings * 2, str(root), datetime.date(2027, 1, 1)
    ).red
    assert expiring_tier.judge(
        "pattern-allowlist", [], str(root), datetime.date(2027, 1, 1)
    ).red


@pytest.mark.parametrize(
    "count, recorded, warned, red, stale",
    [(2, 0, 2, 1, 0), (4, 0, 3, 1, 0), (3, 2, 3, 0, 0)],
    ids=["removed-use", "added-use", "changed-shipped-count"],
)
def test_baseline_identity_survives_count_changes(
    tmp_path: Path, count: int, recorded: int, warned: int, red: int, stale: int
) -> None:
    import datetime

    source = "import re\n" + "re.I\n" * 3
    allowed = (
        {"src/mod.py": {"reason": "recognises a token grammar", "sites": 1}}
        if recorded
        else None
    )
    root = _project(tmp_path, {"src/mod.py": source}, allowed, template=False)
    findings, _ = _pattern_inventory(root)
    (root / "config/gate-baseline.json").write_text(
        json.dumps(
            {
                "commit": "template-version",
                "checks": {
                    "pattern-allowlist": [
                        expiring_tier.identity(line) for line in findings
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    (root / "src/mod.py").write_text("import re\n" + "re.I\n" * count, encoding="utf-8")
    if recorded:
        manifest = config_loader.read(str(root))
        manifest["pattern_allowlist"]["allowed"]["src/mod.py"] = {
            "reason": "recognises a token grammar",
            "sites": recorded,
        }
        (root / "config/project.json").write_text(
            json.dumps(manifest), encoding="utf-8"
        )
    additional, stale_entries = _pattern_inventory(root)
    verdict = expiring_tier.judge(
        "pattern-allowlist", additional, str(root), datetime.date(2027, 1, 1)
    )
    assert len(verdict.warned) == warned
    assert len(verdict.red) == red
    assert len(stale_entries) == stale
    if count == 2:
        assert "which no finding matches; delete the entry" in verdict.red[0]
    elif count == 4:
        assert verdict.red[0].startswith("src/mod.py:5:")
        assert "does not record it" in verdict.red[0]


@pytest.mark.parametrize(
    "partial",
    [
        {"showcase": True, "frontend_stack": "astro"},
        {"showcase": True, "frontend_stack": "react-vite"},
        {"showcase": False, "frontend_stack": "react-vite"},
        {"showcase": False, "frontend_stack": "none"},
    ],
)
@pytest.mark.skipif(
    not (_ROOT / "copier.yml").is_file(),
    reason="not a copier template — this is a generated project",
)
def test_template_records_exactly_the_shipped_exceptions(
    partial: dict[str, object],
) -> None:
    import jinja2
    from test_doc_drift import copier_inventory
    from test_reference_drift import complete_answers, copier_questions, excluded

    inventory = copier_inventory(_ROOT)
    questions = copier_questions(_ROOT)
    answers = complete_answers(questions, partial)
    source = (_ROOT / "config/project.json.jinja").read_text(encoding="utf-8")
    rendered = json.loads(
        jinja2.Environment(undefined=jinja2.StrictUndefined)
        .from_string(source)
        .render(**answers)
    )
    original = config_loader.read(str(_ROOT))["pattern_allowlist"]["allowed"]
    expected = {
        path: entry
        for path, entry in original.items()
        if not excluded(path, inventory["exclude_conditions"], answers)
    }
    assert rendered["pattern_allowlist"]["allowed"] == expected


def test_a_missing_policy_is_refused(tmp_path: Path) -> None:
    root = _project(tmp_path, {"src/mod.py": "x = 1\n"})
    (root / "config/project.json").write_text("{}", encoding="utf-8")
    with pytest.raises(config_loader.ConfigError, match="pattern_allowlist"):
        pattern_findings(root)


def test_reexport_cycles_converge_without_dropping_provenance(tmp_path: Path) -> None:
    sources = {
        "src/a.py": "from b import rx\nrx.I\n",
        "src/b.py": "from a import rx\nimport re as rx\n",
    }
    root = _project(tmp_path, sources)
    assert reference_sites(root, sorted(sources), ["", "src/"])["src/a.py"] == [2]


def test_a_filename_cannot_move_a_stale_count_into_the_grace_tier(
    tmp_path: Path,
) -> None:
    path = "src/uses re beyond.py"
    root = _project(
        tmp_path,
        {path: "x = 1\n"},
        {path: {"reason": "token grammar", "sites": 1}},
    )
    additional, stale = _pattern_inventory(root)
    assert additional == [] and len(stale) == 1
    assert "delete the entry" in stale[0]


@pytest.mark.parametrize(
    "consumer",
    [
        "from bridge import search\nsearch('x','y')\n",
        "from bridge import *\nsearch('x','y')\n",
    ],
)
def test_wildcard_reexports_retain_regex_provenance(
    tmp_path: Path, consumer: str
) -> None:
    sources = {"src/bridge.py": "from re import *\n", "src/use.py": consumer}
    root = _project(tmp_path, sources)
    assert reference_sites(root, sorted(sources), ["", "src/"])["src/use.py"] == [2]
