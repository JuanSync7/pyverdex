"""
title: Integration — regular expression exceptions only shrink
kind: tests
layer: n/a
summary: Fails new uses of regular expressions: each file that uses `re` is listed in config/project.json `pattern_allowlist` with a reason and an exact count, and the counts may only go down. Parsers and string operations are preferred.

An import alone does not count. A flag, an annotation or a function handed on counts
once, and an ambiguous name is counted to be safe. Dynamic imports are for review. In a
project the findings use the expiring tier. The cases that plant each fault are in
test_pattern_allowlist_gate_proof.py, which stays in the template.

Not counted: a compiled pattern imported from another file, self.rx.search
after self.rx = re, and a global alias bound in another function.
"""

import ast
import sys
from pathlib import Path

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
_SITE_CEILING = 659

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
