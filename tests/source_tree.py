"""
title: Test helper — the one reader of the Python tree the gate tests judge
kind: tests
layer: n/a
summary: The walk, the parse and the token readers every tree-wide gate test shares, so no two gates own a different idea of which files are the project's or of what an import points at. `glob_outside_left_out` lists the paths under a base that match a glob, less the trees the checkout declares left out, so a test-side listing of tests/, docs/ or a code home never reads the key itself; `python_files` lists every `*.py` that scripts/check_structure.py `walk` reaches (its IGNORE_DIRS keep vendored and installed code out); `parse` reads one into a syntax tree and raises SourceTreeError naming the file it cannot; `import_edges` resolves every `import` and `from ... import` to the project file it loads, through an ordered list of search roots, skipping a name the standard library owns; `unresolved_imports` lists each import of the project (an absolute name whose first segment a search root holds as a module, regular package or directory containing project Python files, or any relative name) that loads no file, so a caller can fail loudly instead of reading it as external; `scope_nodes` walks one lexical scope without entering nested definitions, `shadowed_calls` names the calls in it through a name a comprehension binds, and `bindings` resolves that scope's imported names and dotted modules to project files; `comment_starts` lists the comments that open a thought, read through tokenize so a `#` inside a string is never one; `noqa_reasons` reads each `# noqa: CODE <sep> reason` suppression, taking the codes separated by commas or spaces as ruff does. It cannot see an import made through importlib, `__import__` or a `sys.path` entry no search root names: such a name does not resolve and is treated as external.
"""

import ast
import io
import os
import sys
import tokenize
from pathlib import Path
from typing import Dict, FrozenSet, Iterator, List, Optional, Tuple

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SCRIPTS = os.path.join(_ROOT, "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import changed_cache  # noqa: E402
import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402

_PY = ".py"
_INIT = "__init__.py"
# A comment that ends a sentence, so the comment line after it opens a new one.
_SENTENCE_ENDS = (".", ":", ";", "?", "!")
_NOQA = "noqa:"
# The separators a suppression's reason may follow its codes with: an em dash,
# two hyphens or a colon. A reason written straight after the codes is read too.
_REASON_SEPARATORS = ("—", "--", ":")


class SourceTreeError(AssertionError):
    """The gate cannot judge: nothing to walk, or a file it cannot parse."""


def python_files(root):
    """Every `*.py` under *root* the structure gate walks, as sorted relative
    posix paths."""
    found = []
    for dirpath, _dirnames, filenames in cs.walk(str(root)):
        for name in filenames:
            if name.endswith(_PY):
                full = os.path.join(dirpath, name)
                found.append(os.path.relpath(full, str(root)).replace(os.sep, "/"))
    return sorted(found)


def left_out_dirs(root):
    """The absolute directories the checkout *root* declares left out: the one
    answer of changed_cache.left_out_trees, for a caller that lists several
    things of one checkout and hands it to `outside_left_out` each time."""
    return changed_cache.left_out_trees(str(root)).dirs


def outside_left_out(root, paths, left_out=None):
    """*paths* less each one at or under a tree the checkout *root* declares left
    out (config/project.json structure.excluded_trees), in their order. It asks
    changed_cache.left_out_trees once per call, or takes *left_out* from a caller
    that lists several things of one checkout: a test-side listing of a code
    home hands its whole listing here and never reads the key itself."""
    if left_out is None:
        left_out = left_out_dirs(root)
    return [
        p
        for p in paths
        if not any(
            os.path.realpath(str(p)) == d
            or os.path.realpath(str(p)).startswith(d + os.sep)
            for d in left_out
        )
    ]


def glob_outside_left_out(root, base, pattern, left_out=None):
    """The paths under *base* that match the `Path.glob` *pattern*, less each one
    at or under a tree the checkout *root* declares left out, sorted. `*` lists
    the entries of one directory (what `iterdir` does) and `**/<name>` every
    match below it (what `rglob` does). It is `outside_left_out` over a glob and
    nothing else: the one lister every test-side listing of a checkout's own
    tests/, docs/ or code home calls, so none reads the key itself. A *base*
    that is not a directory lists nothing, as a glob of it does."""
    return sorted(outside_left_out(root, Path(base).glob(pattern), left_out))


def read(root, relpath):
    """The UTF-8 text of *relpath* under *root*, or SourceTreeError naming it."""
    try:
        with open(os.path.join(str(root), relpath), encoding="utf-8") as fh:
            return fh.read()
    except cs.UNREADABLE as exc:
        raise SourceTreeError("%s: cannot be read (%s)" % (relpath, exc)) from exc


def parse(root, relpath):
    """The syntax tree of *relpath* under *root*, or SourceTreeError naming it."""
    text = read(root, relpath)
    try:
        tree = ast.parse(text, filename=relpath)
    except cs.UNPARSEABLE as exc:
        raise SourceTreeError("%s: cannot be parsed (%s)" % (relpath, exc)) from exc
    # A traversal can start at any nested scope; keep its file for refusals.
    for node in ast.walk(tree):
        if isinstance(
            node,
            (
                ast.Module,
                ast.ClassDef,
                ast.FunctionDef,
                ast.AsyncFunctionDef,
                ast.Lambda,
            ),
        ):
            setattr(node, "_source_tree_path", relpath)  # noqa: B010 -- AST metadata is not declared by typeshed
    return tree


# --- the import policy ------------------------------------------------------------

CONFIG = "config/project.json"
LAYERS_BLOCK = "import_layers"


def import_layers(root):
    """config/project.json `import_layers` under *root*, validated:
    {search_roots, order, may_end_the_process}. Raises SourceTreeError naming
    what is malformed, because a gate that cannot read its policy must not
    pass."""
    try:
        got = config_loader.resolve(
            config_loader.read(str(root)),
            config_loader.rows((LAYERS_BLOCK,), (LAYERS_BLOCK, "may_end_the_process")),
            CONFIG,
            environ={},
        )
    except config_loader.ConfigError as exc:
        raise SourceTreeError("; ".join(exc.lines)) from exc
    block = got[(LAYERS_BLOCK,)]
    if not isinstance(block, dict):
        raise SourceTreeError("%s: no `%s` block" % (CONFIG, LAYERS_BLOCK))
    roots = block.get("search_roots")
    if not isinstance(roots, list) or not all(
        isinstance(r, str) and (r == "" or r.endswith("/")) for r in roots
    ):
        raise SourceTreeError(
            "%s: %s.search_roots is not a list of '' or 'dir/' strings"
            % (CONFIG, LAYERS_BLOCK)
        )
    order = block.get("order")
    layers = order if isinstance(order, list) else []
    entries = [e for layer in layers if isinstance(layer, list) for e in layer]
    if (
        not layers
        or not all(isinstance(layer, list) and layer for layer in layers)
        or not all(isinstance(e, str) and e and not e.endswith("/") for e in entries)
        or len(entries) != len(set(entries))
    ):
        raise SourceTreeError(
            "%s: %s.order is not a non-empty list of non-empty lists of distinct "
            "path prefixes" % (CONFIG, LAYERS_BLOCK)
        )
    enders = got[(LAYERS_BLOCK, "may_end_the_process")]
    if not isinstance(enders, dict) or not all(
        isinstance(k, str) and isinstance(v, str) and not blank(v)
        for k, v in enders.items()
    ):
        raise SourceTreeError(
            "%s: %s.may_end_the_process is not a map of module path to a "
            "non-blank reason" % (CONFIG, LAYERS_BLOCK)
        )
    return {"search_roots": roots, "order": order, "may_end_the_process": enders}


# --- imports -----------------------------------------------------------------------


def _resolve(root, search_roots, parts):
    """The relative path of the project file the dotted *parts* name, from the
    first search root holding `<parts>.py` or `<parts>/__init__.py`; None when
    no root holds it, which makes the name external."""
    if not parts:
        return None
    tail = "/".join(parts)
    for search_root in search_roots:
        for candidate in (search_root + tail + _PY, search_root + tail + "/" + _INIT):
            if os.path.isfile(os.path.join(str(root), candidate)):
                return candidate
    return None


def _package_parts(importer):
    """The directory segments of *importer*: the package a relative import
    in it starts from."""
    return importer.split("/")[:-1]


def _is_project_head(root, search_roots, head):
    """True when a search root holds *head* as a module, regular package or
    directory containing project Python files. Refuse unreadable evidence."""

    def unreadable(exc):
        raise SourceTreeError(
            "%s: cannot classify import head %s (%s)" % (exc.filename, head, exc)
        ) from exc

    for search_root in search_roots:
        base = os.path.join(str(root), search_root + head)
        if os.path.isfile(base + _PY) or os.path.isfile(os.path.join(base, _INIT)):
            return True
        if os.path.isdir(base) and head not in cs.IGNORE_DIRS:
            # Namespace directories lack initializers; use the same exclusions
            # as python_files so vendored code cannot establish ownership: the
            # fixed names, and the trees the checkout declares left out.
            left_out = changed_cache.left_out_trees(str(root)).dirs
            if os.path.realpath(base) in left_out:
                continue
            for dirpath, dirnames, filenames in os.walk(base, onerror=unreadable):
                dirnames[:] = [
                    d
                    for d in dirnames
                    if d not in cs.IGNORE_DIRS
                    and os.path.realpath(os.path.join(dirpath, d)) not in left_out
                ]
                if any(name.endswith(_PY) for name in filenames):
                    return True
    return False


def _targets(node, importer, root, search_roots):
    """`(found, missing)` for one import statement: the project files it loads,
    each resolved through the search roots or, for a relative import, from the
    importer's package; and the dotted names it imports from the project that
    resolve to no file."""
    out, missing = [], []
    if isinstance(node, ast.Import):
        for alias in node.names:
            parts = alias.name.split(".")
            if parts[0] in sys.stdlib_module_names:
                continue
            # `import a.b.c` binds `a` and loads each package down to `a.b.c`;
            # the deepest one the project holds is the edge.
            for size in range(len(parts), 0, -1):
                found = _resolve(root, search_roots, parts[:size])
                if found:
                    out.append(found)
                    break
            else:
                if _is_project_head(root, search_roots, parts[0]):
                    missing.append(alias.name)
        return out, missing
    if not isinstance(node, ast.ImportFrom):
        return out, missing
    anchored = _from_roots(node, importer, search_roots)
    if anchored is None:
        return out, missing
    roots, module_parts = anchored
    for alias in node.names:
        found = None
        if alias.name != "*":
            found = _resolve(root, roots, module_parts + [alias.name])
        if found is None:
            found = _resolve(root, roots, module_parts)
            if found is None and node.level and not module_parts:
                found = _resolve_package(root, roots[0])
        if found:
            out.append(found)
        elif node.level or _is_project_head(root, roots, module_parts[0]):
            missing.append("." * node.level + ".".join(module_parts + [alias.name]))
    return out, missing


def _from_roots(node, importer, search_roots):
    """`(roots, module parts)` a `from ... import` statement resolves its
    names against, or None for one the project cannot hold: a standard
    library module, or a relative import that climbs above the root."""
    module_parts = node.module.split(".") if node.module else []
    if node.level == 0:
        if not module_parts or module_parts[0] in sys.stdlib_module_names:
            return None
        return search_roots, module_parts
    package = _package_parts(importer)
    if node.level - 1 > len(package):
        return None
    package = package[: len(package) - (node.level - 1)]
    # A relative import is anchored at the repository root, never searched;
    # the package path already sits in the anchor.
    return [("/".join(package) + "/") if package else ""], module_parts


def scope_nodes(
    tree: ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
) -> Iterator[ast.AST]:
    """Nodes in one lexical scope, including its definitions but never their
    bodies, decorators or defaults. Compound statements stay in that scope.
    A comprehension's expressions are walked with it, since their calls run
    when it does and a walrus in them binds here, but never the names its
    targets bind, which belong to the comprehension alone."""
    for node, _ in _scoped(tree):
        yield node


def shadowed_calls(
    tree: ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
) -> FrozenSet[ast.Call]:
    """The calls `scope_nodes` yields whose callee is rooted in a name an
    enclosing comprehension's targets bind, so it cannot be a binding of this
    scope. Every target of a comprehension is its own everywhere in it, even
    before the generator that binds it, except in its first iterable, which
    runs outside it; a nested comprehension's first iterable runs in the outer
    one, so the outer targets are in force there."""
    return frozenset(
        node
        for node, local in _scoped(tree)
        if isinstance(node, ast.Call) and _root_name(node.func) in local
    )


def _scoped(
    tree: ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
) -> Iterator[Tuple[ast.AST, FrozenSet[str]]]:
    """Each node of `scope_nodes` with the comprehension-bound names in force
    where it runs."""

    def walk(
        node: ast.AST, local: FrozenSet[str]
    ) -> Iterator[Tuple[ast.AST, FrozenSet[str]]]:
        yield node, local
        if isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
        ):
            return
        if isinstance(
            node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
        ):
            # Every target is local to the whole comprehension, so a name a
            # later generator binds is already its own in an earlier condition.
            inner = local.union(*(_target_names(g.target) for g in node.generators))
            for index, generator in enumerate(node.generators):
                yield from walk(generator.iter, local if index == 0 else inner)
                yield from walk_target(generator.target, inner)
                for condition in generator.ifs:
                    yield from walk(condition, inner)
            elements = (
                [node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]
            )
            for element in elements:
                yield from walk(element, inner)
            return
        for child in ast.iter_child_nodes(node):
            yield from walk(child, local)

    def walk_target(
        target: ast.expr, local: FrozenSet[str]
    ) -> Iterator[Tuple[ast.AST, FrozenSet[str]]]:
        # A name reached through tuples, lists and starred parts is bound by
        # the comprehension; a subscript or attribute target runs its parts.
        if isinstance(target, ast.Name):
            return
        if isinstance(target, ast.Starred):
            yield from walk_target(target.value, local)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for element in target.elts:
                yield from walk_target(element, local)
        else:
            yield from walk(target, local)

    try:
        for statement in tree.body:
            yield from walk(statement, frozenset())
    except RecursionError as exc:
        raise SourceTreeError(
            "%s: syntax tree traversal exceeds recursion depth"
            % getattr(tree, "_source_tree_path", "<syntax tree>")
        ) from exc


def _target_names(target: ast.expr) -> FrozenSet[str]:
    """The names a comprehension target binds: bare names, through tuples,
    lists and starred parts, never inside a subscript or an attribute."""
    if isinstance(target, ast.Name):
        return frozenset({target.id})
    if isinstance(target, ast.Starred):
        return _target_names(target.value)
    if isinstance(target, (ast.Tuple, ast.List)):
        return frozenset().union(*(_target_names(e) for e in target.elts))
    return frozenset()


def _root_name(node: ast.expr) -> Optional[str]:
    """`a` for a callee `a`, `a.b` or `a.b.c`, else None."""
    while isinstance(node, ast.Attribute):
        node = node.value
    return node.id if isinstance(node, ast.Name) else None


def bindings(
    root: str,
    importer: str,
    tree: ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
    search_roots: List[str],
) -> Dict[str, Tuple[str, Optional[str]]]:
    """{name: (file, attribute)} for each name an import in *tree*, the
    syntax tree of *importer*, binds to a project file. `import a.b as m` and
    `from pkg import mod` bind a module, whose attribute is None; `from mod
    import f as g` binds `g` to `(mod's file, "f")`. `import a.b` binds `a`,
    to `a`'s own file when it has one, and also records `a.b` for dotted
    resolution. Only imports in this scope are read; nested function and class
    bodies own separate bindings. A standard library name, and a name no
    search root holds, bind nothing."""
    out: Dict[str, Tuple[str, Optional[str]]] = {}
    for node in scope_nodes(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if parts[0] in sys.stdlib_module_names:
                    continue
                bound = parts if alias.asname else parts[:1]
                found = _resolve(root, search_roots, bound)
                if found:
                    out[alias.asname or parts[0]] = (found, None)
                if not alias.asname:
                    for size in range(2, len(parts) + 1):
                        found = _resolve(root, search_roots, parts[:size])
                        if found:
                            out[".".join(parts[:size])] = (found, None)
            continue
        if not isinstance(node, ast.ImportFrom):
            continue
        anchored = _from_roots(node, importer, search_roots)
        if anchored is None:
            continue
        roots, module_parts = anchored
        for alias in node.names:
            if alias.name == "*":
                continue
            local = alias.asname or alias.name
            module = _resolve(root, roots, module_parts + [alias.name])
            if module:
                out[local] = (module, None)
                continue
            found = _resolve(root, roots, module_parts)
            if found:
                out[local] = (found, alias.name)
    return out


def _resolve_package(root, anchor):
    """`from . import name` where *name* is no submodule: the edge is the
    package's own `__init__.py`, when it has one."""
    candidate = anchor + _INIT
    if os.path.isfile(os.path.join(str(root), candidate)):
        return candidate
    return None


def import_edges(root, files, search_roots):
    """Every import in *files* that loads another project file, as a sorted
    list of `(importer, lineno, imported)` relative paths. A name the standard
    library owns is never resolved to a project file, and a name no search
    root holds is external and left out; an edge from a file to itself is
    left out too."""
    edges = set()
    for importer in files:
        tree = parse(root, importer)
        for node in ast.walk(tree):
            for imported in _targets(node, importer, root, search_roots)[0]:
                if imported != importer:
                    edges.add((importer, node.lineno, imported))
    return sorted(edges)


def unresolved_imports(root, files, search_roots):
    """Every import in *files* that names the project yet loads no file, as a
    sorted list of `(importer, lineno, dotted name)`. An absolute import names
    the project when a search root holds its first segment as a module, regular
    package or directory containing project Python files; a relative import
    always does. Unreadable directory evidence raises SourceTreeError."""
    misses = set()
    for importer in files:
        tree = parse(root, importer)
        for node in ast.walk(tree):
            for name in _targets(node, importer, root, search_roots)[1]:
                misses.add((importer, node.lineno, name))
    return sorted(misses)


# --- comments ----------------------------------------------------------------------


def _comment_tokens(root, relpath):
    """`(lineno, text, trailing)` for every COMMENT token in *relpath*;
    *trailing* is True when code stands before it on its line."""
    text = read(root, relpath)
    out = []
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError) as exc:
        raise SourceTreeError("%s: cannot be tokenized (%s)" % (relpath, exc)) from exc
    for tok in tokens:
        if tok.type == tokenize.COMMENT:
            row, col = tok.start
            out.append((row, tok.string, bool(tok.line[:col].strip())))
    return out


def _body(comment):
    """A comment's text after its `#` marks, stripped."""
    return comment.lstrip("#").strip()


def _is_rule(body):
    """True for a comment with no letter or digit: a blank `#` or a ruled line."""
    return not any(ch.isalnum() for ch in body)


def comment_starts(root, relpath):
    """`(lineno, text)` of every comment in *relpath* that opens a thought: a
    trailing comment, the first line of a run of comment lines, or a comment
    line after one that ends a sentence (`. : ; ? !`) or holds no word."""
    out = []
    previous = None  # (lineno, body) of the comment line before this one
    for lineno, text, trailing in _comment_tokens(root, relpath):
        body = _body(text)
        opens = (
            trailing
            or previous is None
            or previous[0] != lineno - 1
            or previous[1].endswith(_SENTENCE_ENDS)
            or _is_rule(previous[1])
        )
        if opens:
            out.append((lineno, text))
        previous = (lineno, body)
    return out


def _noqa_part(comment):
    """The text after `noqa:` when *comment* holds a suppression, else None.
    A suppression opens the comment or follows a `#` inside it."""
    pieces = comment.split("#")
    for index in range(1, len(pieces)):
        if pieces[index].strip().lower().startswith(_NOQA):
            # The reason may itself hold a `#`, so it is everything after.
            rest = "#".join(pieces[index:]).strip()
            return rest[len(_NOQA) :]
    return None


def _code_end(rest, start):
    """The end of the rule code at *start* in *rest*, else *start*. A code is
    ruff's shape: capital letters, then digits (`BLE001`, `E722`)."""
    i = start
    while i < len(rest) and "A" <= rest[i] <= "Z":
        i += 1
    letters_end = i
    while i < len(rest) and "0" <= rest[i] <= "9":
        i += 1
    if letters_end == start or i == letters_end:
        return start
    return i


def _split_codes(rest):
    """`(codes, remainder)`: the rule codes at the start of *rest*, separated
    by commas or spaces as ruff reads them, and the text after the last one.
    A second code is never the start of the reason, because ruff honours it."""
    codes = []
    i = 0
    while i < len(rest) and rest[i] == " ":
        i += 1
    end = _code_end(rest, i)
    while end != i:
        codes.append(rest[i:end])
        i = end
        j = i
        while j < len(rest) and (rest[j] == "," or rest[j].isspace()):
            j += 1
        end = _code_end(rest, j)
        if end != j:
            i = j
    return codes, rest[i:]


def noqa_reasons(root, relpath):
    """{lineno: (codes, reason)} for every `# noqa: CODE[, CODE] <sep> reason`
    in *relpath*; *reason* is the stripped text after the separator, and is
    empty when the suppression gives none."""
    out = {}
    for lineno, text, _trailing in _comment_tokens(root, relpath):
        rest = _noqa_part(text)
        if rest is None:
            continue
        codes, remainder = _split_codes(rest)
        remainder = remainder.strip()
        for separator in _REASON_SEPARATORS:
            if remainder.startswith(separator):
                remainder = remainder[len(separator) :].strip()
                break
        out[lineno] = (tuple(codes), remainder)
    return out


def blank(reason):
    """True when *reason* holds no letter or digit: punctuation is no reason."""
    return not any(ch.isalnum() for ch in reason)


# --- environment reads -------------------------------------------------------------

# Only these text forms have judged literal-key syntax. Bytes and mutators
# still enter the inventory, so unsupported references cannot disappear.
_ENV_MEMBERS = ("environ", "environb", "getenv", "getenvb", "putenv", "unsetenv")
_ENV_CALLS = ("get", "pop", "setdefault")
DYNAMIC_KEY = "dynamic-key"
WHOLE_ENVIRONMENT = "whole-environment"
HANDOFF = "handoff"
UNJUDGED_KINDS = (DYNAMIC_KEY, WHOLE_ENVIRONMENT, HANDOFF)
_WHOLE_CALLS = (
    "dict",
    "list",
    "set",
    "frozenset",
    "tuple",
    "sorted",
    "iter",
    "reversed",
    "enumerate",
    "len",
)


def module_strings(tree):
    """{NAME: value} for every module-level `NAME = "literal"`."""
    out = {}
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    out[target.id] = node.value.value
    return out


def _constant(node):
    """The text of a string or bytes literal *node* as a variable name; None for
    anything else, and for bytes that are not UTF-8: no string stands for them,
    and one decoded with replacement characters would name another variable."""
    if isinstance(node, ast.Constant):
        if isinstance(node.value, str):
            return node.value
        if isinstance(node.value, bytes):
            try:
                return node.value.decode("utf-8")
            except UnicodeDecodeError:  # noqa: DROP001 -- string_of cannot name non-UTF-8 bytes; reference-drift cli_flags reports an unreadable argument name
                return None
    return None


def _env_imports(tree):
    """Imported spellings, eligible imports and whether hasattr is unbound.

    This inventory counts bindings; it never follows an assigned value.
    A conflicting binding anywhere makes the spelling unjudged.
    """
    imported = {}
    counts = {}
    top = set(tree.body)
    eligible = set()
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names = [node.id]
        elif isinstance(node, ast.arg):
            names = [node.arg]
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [node.name]
        elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
            names = [node.name] if node.name else []
        elif isinstance(node, ast.MatchMapping):
            names = [node.rest] if node.rest else []
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                name = alias.asname or alias.name.split(".")[0]
                names.append(name)
                kind = None
                if isinstance(node, ast.Import) and (
                    alias.name == "os"
                    or (alias.name.startswith("os.") and alias.asname is None)
                ):
                    kind = "os"
                elif (
                    isinstance(node, ast.ImportFrom)
                    and node.level == 0
                    and node.module == "os"
                    and alias.name in _ENV_MEMBERS
                ):
                    kind = alias.name
                if kind is not None:
                    imported[name] = kind
                    if node in top and kind in ("os", "environ", "getenv"):
                        eligible.add(name)
        for name in names:
            counts[name] = counts.get(name, 0) + 1
    return (
        imported,
        {name for name in eligible if counts[name] == 1},
        "hasattr" not in counts and "*" not in counts,
    )


def _literal_key(node):
    """A text literal only; a bound constant or bytes is outside the grammar."""
    return (
        node.value
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        else None
    )


def _env_use(node, kind, parents):
    """The literal key and site kind of one direct environment reference."""
    parent = parents.get(node)
    if kind == "environ" and isinstance(parent, ast.Subscript) and parent.value is node:
        outer = parents.get(parent)
        key = None if isinstance(outer, ast.AugAssign) else _literal_key(parent.slice)
        return key, DYNAMIC_KEY
    if kind == "environ" and isinstance(parent, ast.Compare):
        key = None
        if (
            len(parent.ops) == 1
            and isinstance(parent.ops[0], ast.In)
            and parent.comparators[0] is node
        ):
            key = _literal_key(parent.left)
        return key, DYNAMIC_KEY if any(
            isinstance(op, (ast.In, ast.NotIn)) for op in parent.ops
        ) else WHOLE_ENVIRONMENT
    call = parent
    if kind == "environ" and isinstance(parent, ast.Attribute):
        if parent.attr not in _ENV_CALLS:
            return None, WHOLE_ENVIRONMENT
        call = parents.get(parent)
        if not isinstance(call, ast.Call) or call.func is not parent:
            return None, HANDOFF
    elif kind != "getenv" or not isinstance(call, ast.Call) or call.func is not node:
        if (
            isinstance(parent, (ast.For, ast.AsyncFor, ast.comprehension))
            and parent.iter is node
        ):
            return None, WHOLE_ENVIRONMENT
        if isinstance(parent, (ast.BinOp, ast.Starred)):
            return None, WHOLE_ENVIRONMENT
        if isinstance(parent, ast.Dict) and any(
            k is None and v is node
            for k, v in zip(parent.keys, parent.values, strict=True)
        ):
            return None, WHOLE_ENVIRONMENT
        if (
            isinstance(parent, ast.Call)
            and isinstance(parent.func, ast.Name)
            and parent.func.id in _WHOLE_CALLS
        ):
            return None, WHOLE_ENVIRONMENT
        return None, HANDOFF
    key = None
    if (
        not call.keywords
        and 1 <= len(call.args) <= 2
        and not any(isinstance(arg, ast.Starred) for arg in call.args)
    ):
        key = _literal_key(call.args[0])
    return key, DYNAMIC_KEY


def string_of(node, constants):
    """The string *node* spells: a literal (bytes read as UTF-8, as `environb`
    names are), or a name in *constants*; else None."""
    text = _constant(node)
    if text is not None:
        return text
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    return None


def env_scan(tree):
    """Sorted `(reads, unjudged)` sites under a closed literal syntax grammar.

    Judged shapes are text-key subscripts (load, assignment, delete), get,
    pop, setdefault, getenv and `"key" in environ`. Only module-top imports
    of os/environ/getenv, under their own names or one alias bound once,
    qualify. No assignment, constant, attribute or parameter is followed.
    Every other environment reference, including getattr(os, anything), is
    an unjudged site. Passing the os module itself to another expression is
    an unjudged handoff, except a literal attribute-existence probe through
    the unshadowed builtin hasattr. Repeated sites on one line remain separate.
    Dotted os imports without an alias bind os too. Indirect access through
    os.__dict__["environ"], os.path.os or sys.modules["os"] is not seen.
    """
    imported, eligible, builtin_hasattr = _env_imports(tree)
    parents = {
        child: parent
        for parent in ast.walk(tree)
        for child in ast.iter_child_nodes(parent)
    }
    reads, unjudged = [], []
    for node in ast.walk(tree):
        kind, allowed = None, False
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and imported.get(node.value.id) == "os"
            and node.attr in _ENV_MEMBERS
        ):
            kind = node.attr
            allowed = node.value.id in eligible
        elif (
            isinstance(node, ast.Name)
            and isinstance(node.ctx, ast.Load)
            and imported.get(node.id) in _ENV_MEMBERS
        ):
            kind = imported[node.id]
            allowed = node.id in eligible
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "getattr"
            and node.args
            and isinstance(node.args[0], ast.Name)
            and imported.get(node.args[0].id) == "os"
        ):
            kind = "getattr"
        elif (
            isinstance(node, ast.Name)
            and isinstance(node.ctx, ast.Load)
            and imported.get(node.id) == "os"
        ):
            parent = parents.get(node)
            if isinstance(parent, ast.Attribute) and parent.value is node:
                continue
            if (
                isinstance(parent, ast.Call)
                and isinstance(parent.func, ast.Name)
                and parent.func.id == "getattr"
                and parent.args
                and parent.args[0] is node
            ):
                continue
            if (
                builtin_hasattr
                and isinstance(parent, ast.Call)
                and isinstance(parent.func, ast.Name)
                and parent.func.id == "hasattr"
                and len(parent.args) == 2
                and parent.args[0] is node
                and not parent.keywords
                and _literal_key(parent.args[1]) is not None
            ):
                continue
            kind = "module"
        if kind is None:
            continue
        key, site_kind = (
            _env_use(node, kind, parents)
            if allowed and kind in ("environ", "getenv")
            else (None, HANDOFF)
        )
        if key is not None:
            reads.append((node.lineno, key))
        else:
            unjudged.append((node.lineno, site_kind))
    return sorted(reads), sorted(unjudged)


def python_env_reads(path):
    """`(names, unjudged)` for the file at *path*: the set of variable names
    it reads by a name it spells, and the sorted unjudged sites (env_scan)."""
    tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
    reads, unjudged = env_scan(tree)
    return {name for _lineno, name in reads}, unjudged


# --- config-file reads -------------------------------------------------------------

# The callables that build a path from segments: os.path/posixpath/ntpath
# `join` and the pathlib constructors. `str.join` matches too, harmlessly: its
# one argument is an iterable, never a constant segment.
_JOINERS = ("join", "Path", "PurePath", "PosixPath", "PurePosixPath")
_JOINPATH = "joinpath"
_OPEN = "open"
_SPLIT = "split"
# Methods of a path object that read the file it names.
_PATH_READERS = ("read_text", "read_bytes", "open")
# Refuse uncertain analysis instead of letting path combinations exhaust the gate.
_PATH_ANALYSIS_LIMIT = 4096


def _split(text):
    """The segments of a path string, either separator, `.` and empty dropped."""
    return [p for p in text.replace("\\", "/").split("/") if p not in ("", ".")]


def _callee(func):
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _segments(node, scope):
    """The path segments *node* spells, None standing for one it cannot read;
    None overall when *node* is no path expression. *scope* is
    {"paths": {name: segments}, "parts": {name: [str]}}: names bound to a path
    expression, and names bound to a tuple of string constants (read only
    through `*name`); "modules" is {name: {NAME: segments}}, the module-level
    path constants (module_paths) of the project module each imported name
    binds."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return _split(node.value)
    if isinstance(node, ast.Name):
        return scope["paths"].get(node.id)
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        found = scope["modules"].get(node.value.id, {}).get(node.attr)
        return None if found is None else list(found)
    if isinstance(node, ast.Call):
        name = _callee(node.func)
        head = []
        if name == _JOINPATH and isinstance(node.func, ast.Attribute):
            head = _segments(node.func.value, scope) or [None]
        elif name not in _JOINERS:
            return None
        out = list(head)
        for arg in node.args:
            if isinstance(arg, ast.Starred):
                parts = _parts(arg.value, scope)
                out.extend(parts if parts is not None else [None])
            else:
                seg = _segments(arg, scope)
                out.extend(seg if seg is not None else [None])
        return out
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left = _segments(node.left, scope)
        right = _segments(node.right, scope)
        if left is None and right is None:
            return None
        return (left or [None]) + (right or [None])
    return None


def _parts(node, scope):
    """The segments of a tuple of string constants, literal or bound to a
    name; None for anything else."""
    if isinstance(node, ast.Name):
        return scope["parts"].get(node.id)
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == _SPLIT
    ):
        # `*TEXT.split("/")`: the segments of the text, which _split takes
        # apart on either separator already.
        seg = _segments(node.func.value, scope)
        return seg if seg is not None and None not in seg else None
    if isinstance(node, (ast.Tuple, ast.List)) and all(
        isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.elts
    ):
        return [p for e in node.elts for p in _split(e.value)]
    return None


def _declared(segments, declared):
    """The declared path whose segments end *segments*, else None."""
    if not segments:
        return None
    for path, parts in declared:
        n = len(parts)
        if len(segments) >= n and segments[-n:] == parts:
            return path
    return None


def _read_paths(call):
    """The expressions a call reads a file from: the argument of `open`,
    `io.open` and the like, and the object of `.read_text()`, `.read_bytes()`
    and `.open()`."""
    func = call.func
    out = []
    first = call.args[0] if call.args else None
    if first is None:
        first = next((k.value for k in call.keywords if k.arg == "file"), None)
    if isinstance(func, ast.Name) and func.id == _OPEN and first is not None:
        out.append(first)
    elif isinstance(func, ast.Attribute):
        if func.attr in _PATH_READERS:
            out.append(func.value)
        if func.attr == _OPEN and first is not None:
            out.append(first)
    return out


def _bind(scope, target, value):
    """Record or forget *target* in *scope* by what *value* is."""
    if not isinstance(target, ast.Name):
        return
    name = target.id
    parts = _parts(value, scope)
    seg = _segments(value, scope)
    scope["paths"].pop(name, None)
    scope["parts"].pop(name, None)
    if parts is not None and not isinstance(value, ast.Name):
        scope["parts"][name] = parts
        return
    if seg is not None:
        scope["paths"][name] = seg


def _assigns(body):
    """The `name = value` pairs a body binds, in source order, not entering a
    nested function or class."""
    out = []
    stack = list(body)
    while stack:
        node = stack.pop(0)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(node, ast.Assign):
            out.extend((node.lineno, target, node.value) for target in node.targets)
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            out.append((node.lineno, node.target, node.value))
        stack.extend(ast.iter_child_nodes(node))
    return sorted(out, key=lambda item: item[0])


def _mentions(node, names):
    return any(isinstance(n, ast.Name) and n.id in names for n in ast.walk(node))


def _param_names(func):
    args = func.args
    return [a.arg for a in getattr(args, "posonlyargs", []) + args.args]


def _opening_params(functions):
    """{function name: {parameter index}} for each module-level function that
    opens what a parameter names, directly or through another such function,
    to a fixed point."""
    opens = {name: set() for name in functions}
    changed = True
    while changed:
        changed = False
        for name, func in functions.items():
            params = _param_names(func)
            # A local name built from a parameter carries it.
            carriers = {p: {p} for p in params}
            for _line, target, value in _assigns(func.body):
                if isinstance(target, ast.Name):
                    for p in params:
                        if _mentions(value, carriers[p]):
                            carriers[p].add(target.id)
            for node in ast.walk(func):
                if not isinstance(node, ast.Call):
                    continue
                handed = list(_read_paths(node))
                callee = _callee(node.func)
                if isinstance(node.func, ast.Name) and callee in opens:
                    handed += _handed(node, functions[callee], opens[callee])
                for index, p in enumerate(params):
                    if index in opens[name]:
                        continue
                    if any(_mentions(expr, carriers[p]) for expr in handed):
                        opens[name].add(index)
                        changed = True
    return opens


def _handed(call, func, indexes):
    """The arguments *call* passes at the parameter *indexes* of *func*."""
    params = _param_names(func)
    out = []
    for index in sorted(indexes):
        if index < len(call.args) and not isinstance(call.args[index], ast.Starred):
            out.append(call.args[index])
        out.extend(
            keyword.value
            for keyword in call.keywords
            if index < len(params) and keyword.arg == params[index]
        )
    return out


def module_paths(tree):
    """{NAME: segments} for every module-level name *tree* binds to a path
    expression (a string constant, or a join or pathlib construction of
    constants and of names bound so before it), None standing for a segment
    it cannot read, as _segments spells it."""
    scope = {"paths": {}, "parts": {}, "modules": {}}
    try:
        for _line, target, value in _assigns(tree.body):
            _bind(scope, target, value)
    except RecursionError as exc:
        raise SourceTreeError(
            "%s: syntax tree traversal exceeds recursion depth"
            % getattr(tree, "_source_tree_path", "<syntax tree>")
        ) from exc
    return scope["paths"]


def _import_pairs(node):
    """`(bound name, dotted parts, imported name or None)` for each name a
    module-level absolute import statement binds: `import a.b as n` binds
    the module a.b; `from a import b` binds b, which is either the module
    a.b or the name b of module a, so the imported name rides along."""
    if isinstance(node, ast.Import):
        # `import a.b` binds `a`, not `a.b`, so only an aliased dotted
        # import names the module itself.
        return [
            (alias.asname or alias.name, alias.name.split("."), None)
            for alias in node.names
            if alias.asname or "." not in alias.name
        ]
    if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
        return [
            (
                alias.asname or alias.name,
                node.module.split(".") + [alias.name],
                alias.name,
            )
            for alias in node.names
            if alias.name != "*"
        ]
    return []


def imported_paths(root, tree, search_roots):
    """{"modules": {name: {NAME: segments}}, "names": {name: segments}} for
    the module-level absolute imports in *tree* that reach a project module
    through *search_roots*: "modules" for a name bound to a module (its
    module_paths), "names" for a name bound to one of a module's path
    constants (`from a import NAME [as n]`)."""
    modules = {}
    names = {}
    for node in tree.body:
        for bound, parts, imported in _import_pairs(node):
            if parts[0] in sys.stdlib_module_names:
                continue
            found = _resolve(root, search_roots, parts)
            if found is not None:
                modules[bound] = module_paths(parse(root, found))
                continue
            if imported is None:
                continue
            owner = _resolve(root, search_roots, parts[:-1])
            if owner is not None:
                segments = module_paths(parse(root, owner)).get(imported)
                if segments is not None:
                    names[bound] = segments
    return {"modules": modules, "names": names}


def _with_definition_parts(owner, *, annotations):
    """The nodes of *owner*'s scope, with the parts of a nested definition that
    run in it: decorators, defaults, evaluated annotations, bases and class keywords. A lambda's body
    is its own scope, so it is an owner here and never a part."""
    statements = [ast.Expr(owner.body)] if isinstance(owner, ast.Lambda) else owner.body
    pending = [ast.Module(body=list(statements), type_ignores=[])]
    nodes = []
    while pending:
        part = pending.pop()
        # Synthetic scopes must retain the source name if their walk refuses.
        setattr(  # noqa: B010 -- AST metadata is not declared by typeshed
            part,
            "_source_tree_path",
            getattr(owner, "_source_tree_path", "<syntax tree>"),
        )
        for node in scope_nodes(part):
            nodes.append(node)
            parts = list(getattr(node, "decorator_list", ()))
            if isinstance(node, ast.ClassDef):
                parts += node.bases + [keyword.value for keyword in node.keywords]
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                parts += node.args.defaults
                parts += [part for part in node.args.kw_defaults if part is not None]
                if annotations and not isinstance(node, ast.Lambda):
                    args = node.args
                    parameters = args.posonlyargs + args.args + args.kwonlyargs
                    parameters += [
                        arg for arg in (args.vararg, args.kwarg) if arg is not None
                    ]
                    parts += [
                        arg.annotation
                        for arg in parameters
                        if arg.annotation is not None
                    ]
                    if node.returns is not None:
                        parts.append(node.returns)
            if parts:
                pending.append(
                    ast.Module(body=[ast.Expr(part) for part in parts], type_ignores=[])
                )
    return nodes


def config_path_reads(tree, declared, imported=None):
    """Sorted `(line, declared path)` reads, or a named analysis refusal."""
    try:
        return _config_path_reads(tree, declared, imported)
    except RecursionError as exc:
        raise SourceTreeError(
            "%s: syntax tree traversal exceeds recursion depth"
            % getattr(tree, "_source_tree_path", "<syntax tree>")
        ) from exc


def _config_path_reads(tree, declared, imported):
    """`(lineno, path)` for every read in *tree* of a file in *declared*
    (repo-relative posix paths), sorted. A read is an `open`/`io.open`/`.open`
    call, or `.read_text`/`.read_bytes`/`.open` on a path object, whose path
    is a string constant naming the file, a join or pathlib construction of
    constants whose last segments are its parts (a `*NAME` of a tuple of
    constants, or `*TEXT.split(...)` of such a string, included), a name bound
    to one anywhere in its binding scope, a path constant
    of another project module bound by name (`from mod import NAME`), or
    `mod.NAME` of such a constant (*imported* is imported_paths); or a call
    to a module-level function of *tree* that opens the parameter the path is
    handed to. A path handed in from outside, opened by a function of
    another module, or built from a value that is not a constant is not seen;
    neither is a probe such as getmtime or exists, which reads no content.
    Class bindings are invisible to methods. A lambda's body is read as a
    function's; a decorator, default or base in the scope around it. Only a straight sequence ending
    in a known safe path before the read refines the assignment union. Other
    bindings or deletes and delayed reads prevent that refinement. Complete path
    alternatives preserve suffix correlation; a work ceiling bounds expansion.
    Function annotations are read unless future annotations defers them.
    """
    wanted = [(p, _split(p)) for p in sorted(declared)]
    if not wanted:
        raise SourceTreeError("no declared config file to look for -- zero items")
    imported = imported or {}
    module = {
        "paths": {
            name: {tuple(parts)} for name, parts in imported.get("names", {}).items()
        },
        "parts": {},
        "modules": dict(imported.get("modules", {})),
    }
    functions = {
        node.name: node
        for node in scope_nodes(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    opens = _opening_params(functions)
    found = set()
    suffix_size = max(len(parts) for _, parts in wanted)
    remaining = _PATH_ANALYSIS_LIMIT

    def charge(amount):
        nonlocal remaining
        remaining -= amount
        if remaining < 0:
            raise SourceTreeError(
                "%s: config-path analysis exceeds work ceiling"
                % getattr(tree, "_source_tree_path", "<syntax tree>")
            )

    def variants(expression, scope):
        # A complete alternative keeps segments from different paths apart.
        # Charge before allocating combinations and before evaluating expressions.
        # Only multiplied alternatives cost: a long literal, or a file of many
        # constants, has one state per expression and grows linearly.
        states = [{"paths": {}, "parts": {}, "modules": scope["modules"]}]
        if isinstance(expression, ast.Call):
            if _callee(expression.func) not in _JOINERS + (_JOINPATH, _SPLIT):
                return states
        elif not isinstance(
            expression, (ast.Name, ast.Constant, ast.Attribute, ast.Tuple, ast.List)
        ) and not (
            isinstance(expression, ast.BinOp) and isinstance(expression.op, ast.Div)
        ):
            return states
        nodes = list(ast.walk(expression))
        names = {node.id for node in nodes if isinstance(node, ast.Name)}
        for name in sorted(names):
            for kind in ("paths", "parts"):
                values = scope[kind].get(name, ())
                if not values:
                    continue
                if len(states) * len(values) > 1:
                    charge(len(states) * len(values))
                states = [
                    dict(state, **{kind: dict(state[kind], **{name: list(value)})})
                    for state in states
                    for value in values
                ]
        if len(states) > 1:
            charge(len(states) * len(nodes))
        return states

    annotations = not any(
        isinstance(node, ast.ImportFrom)
        and node.module == "__future__"
        and any(alias.name == "annotations" for alias in node.names)
        for node in tree.body
    )

    def visit(owner, enclosing, lexical):
        nonlocal remaining
        # Independent scopes need not spend each other's analysis allowance.
        remaining = _PATH_ANALYSIS_LIMIT
        nodes = _with_definition_parts(owner, annotations=annotations)
        body = [] if isinstance(owner, ast.Lambda) else owner.body
        assignments = _assigns(body)
        scope = {
            "paths": dict(enclosing["paths"]),
            "parts": dict(enclosing["parts"]),
            "modules": enclosing["modules"],
        }
        local = {
            node.id
            for node in nodes
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
        }
        local.update(
            node.name
            for node in nodes
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        )
        if isinstance(owner, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            args = owner.args
            local.update(
                arg.arg for arg in args.posonlyargs + args.args + args.kwonlyargs
            )
            local.update(
                arg.arg for arg in (args.vararg, args.kwarg) if arg is not None
            )
        for name in local:
            scope["paths"].pop(name, None)
            scope["parts"].pop(name, None)
        # Each name holds the union of assignments in its binding scope.
        # Keeping only a declared path's suffix makes loop propagation finite.
        changed = True
        while changed:
            changed = False
            for _, target, value in assignments:
                if not isinstance(target, ast.Name):
                    continue
                for state in variants(value, scope):
                    _bind(state, target, value)
                    for kind in ("paths", "parts"):
                        if target.id not in state[kind]:
                            continue
                        option = tuple(state[kind][target.id][-suffix_size:])
                        values = scope[kind].setdefault(target.id, set())
                        if option not in values:
                            scope[kind][target.id] = values | {option}
                            changed = True

        direct = {id(stmt) for stmt in body}
        straight = {}
        straight_targets = set()
        for stmt in nodes:
            if isinstance(stmt, ast.Assign):
                pairs = [(target, stmt.value) for target in stmt.targets]
            elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
                pairs = [(stmt.target, stmt.value)]
            else:
                continue
            for target, value in pairs:
                if isinstance(target, ast.Name):
                    straight.setdefault(target.id, []).append((stmt, value))
                    straight_targets.add(target)

        # A store outside a plain assignment can change the path after the
        # apparent safe assignment. Keep the union when sequence is unproven.
        nonstraight = {
            node.id
            for node in nodes
            if isinstance(node, ast.Name)
            and isinstance(node.ctx, (ast.Store, ast.Del))
            and node not in straight_targets
        }

        for node in nodes:
            if isinstance(
                node,
                (
                    ast.FunctionDef,
                    ast.AsyncFunctionDef,
                    ast.ClassDef,
                    ast.ExceptHandler,
                ),
            ):
                if node.name is not None:
                    nonstraight.add(node.name)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                nonstraight.update(
                    alias.asname or alias.name.split(".")[0] for alias in node.names
                )
                if any(alias.name == "*" for alias in node.names):
                    nonstraight.update(straight)
            elif (
                isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name is not None
            ):
                nonstraight.add(node.name)
            elif isinstance(node, ast.MatchMapping) and node.rest is not None:
                nonstraight.add(node.rest)
        delayed = {
            call
            for node in nodes
            if isinstance(node, ast.GeneratorExp)
            for call in ast.walk(node)
            if isinstance(call, ast.Call)
        }

        def overwritten(expr, call):
            if (
                not isinstance(expr, ast.Name)
                or expr.id in nonstraight
                or call in delayed
            ):
                return False
            pairs = straight.get(expr.id, [])
            # Refine only a straight sequence with a known safe final path. Aliases,
            # branches, loops and reads in nested scopes keep the full union.
            if not pairs or any(id(stmt) not in direct for stmt, _ in pairs):
                return False
            earlier = [
                (stmt, value)
                for stmt, value in pairs
                if (stmt.lineno, stmt.col_offset) < (call.lineno, call.col_offset)
            ]
            if not earlier:
                return False
            last = max(earlier, key=lambda pair: (pair[0].lineno, pair[0].col_offset))[
                1
            ]
            if any(
                isinstance(node, ast.Name) and node.id in straight
                for node in ast.walk(last)
            ):
                return False
            segments = [_segments(last, state) for state in variants(last, scope)]
            return bool(segments) and all(
                seg
                and _declared(seg, wanted) is None
                and (
                    None not in seg
                    or (
                        seg[-1] is not None
                        and all(seg[-1] != parts[-1] for _, parts in wanted)
                    )
                )
                for seg in segments
            )

        for node in nodes:
            if not isinstance(node, ast.Call):
                continue
            exprs = list(_read_paths(node))
            callee = _callee(node.func)
            if isinstance(node.func, ast.Name) and opens.get(callee):
                exprs += _handed(node, functions[callee], opens[callee])
            for expr in exprs:
                if overwritten(expr, node):
                    continue
                for state in variants(expr, scope):
                    segments = _segments(expr, state)
                    for candidate in wanted:
                        path = _declared(segments, [candidate])
                        if path is not None:
                            found.add((node.lineno, path))
        child_lexical = lexical if isinstance(owner, ast.ClassDef) else scope
        for node in nodes:
            if isinstance(
                node,
                (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda),
            ):
                parent = scope if isinstance(node, ast.ClassDef) else child_lexical
                visit(node, parent, child_lexical)

    visit(tree, module, module)
    return sorted(found)
