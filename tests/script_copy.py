"""
title: Test helper — copy recipe scripts and listed files with their imports
kind: tests
layer: n/a
summary: Copies the scripts a test needs into a scratch directory, together with every project module they import. A test that lists its files by hand breaks when a script gains an import; one that uses this does not.
effect: writes
rerun: fixed-point
rerun_proof: template-test:tests/integration/test_script_copy.py

An import is resolved as the copied file would meet it at run time: first beside the
importer, then in scripts/, then from the repository root. A project import that none of
these holds, a missing listed file, or a recipe path with a `..` part raises
AssertionError naming it, before anything is written.

It cannot see an import made through importlib or `__import__`, one found through any
other sys.path entry, or a recipe path computed at run time. The calling test lists
those files itself.
"""

import ast
import os
import posixpath
import re
import shutil

import bounded_cache
import source_tree

_CHECKOUT = os.path.realpath(os.path.join(os.path.dirname(__file__), os.pardir))
_PY = ".py"
# Every tests/ helper and scripts/jobs/ module puts scripts/ on its sys.path.
_SHARED_ROOT = "scripts/"
# A module importing `from scripts import x` puts the repo root on its sys.path.
_REPO_ROOT = ""
# Recipe paths may sit inside quotes or a shell substitution, so shell-word
# splitting would lose scripts/config_get.py in value="$$($(PY) ... )".
_RECIPE_SCRIPT = re.compile(
    r"(?<![\w./-])(?:\./)?((?:[\w.-]+/)+[\w.-]+\.(?:py|sh))(?=[^\w./-]|$)"
)


def _loads(root, importer):
    """Every project file that running *importer* loads, parent packages'
    initializers included. Raises AssertionError as imports_closure does."""
    found = []
    own = posixpath.dirname(importer)
    search_roots = [own + "/" if own else "", _SHARED_ROOT, _REPO_ROOT]
    unresolved = source_tree.unresolved_imports(root, [importer], search_roots)
    if unresolved:
        raise AssertionError(
            "cannot copy from %s: %s"
            % (
                root,
                "; ".join(
                    "%s:%d imports %s, which no file holds" % miss
                    for miss in unresolved
                ),
            )
        )
    statements = {
        node.lineno: node
        for node in ast.walk(source_tree.parse(root, importer))
        if isinstance(node, (ast.Import, ast.ImportFrom))
    }
    for _importer, lineno, imported in source_tree.import_edges(
        root, [importer], search_roots
    ):
        loaded = [imported]
        directory = posixpath.dirname(imported)
        # A search root is a sys.path entry, not a loaded package. Parent
        # packages belong to execution copies, not to policy import edges.
        statement = statements[lineno]
        if isinstance(statement, ast.Import):
            names = [alias.name for alias in statement.names]
        elif not statement.level:
            names = [statement.module or ""] + [
                (statement.module or "") + "." + alias.name for alias in statement.names
            ]
        else:
            names = []
        anchor = ""
        for prefix in search_roots if names else []:
            if not imported.startswith(prefix):
                continue
            module = imported[len(prefix) : -len(_PY)].replace("/", ".")
            module = module.removesuffix(".__init__")
            if any(name == module or name.startswith(module + ".") for name in names):
                anchor = prefix.rstrip("/")
                break
        while directory and directory != anchor:
            initializer = directory + "/__init__.py"
            if os.path.isfile(os.path.join(root, initializer)):
                loaded.append(initializer)
            directory = posixpath.dirname(directory)
        found.extend(loaded)
    return tuple(found)


# Each scratch project a test builds asks for the same scripts again, and parsing them
# took 84% of the traceability gate's test file.
_checkout_loads = bounded_cache.bounded(_CHECKOUT)(_loads)


def _loaded_by(root, importer):
    """*_loads*, remembered for this checkout only: a scratch root is edited between
    calls, and the checkout is not edited while its tests run."""
    if os.path.realpath(root) == _CHECKOUT:
        return _checkout_loads(_CHECKOUT, importer)
    return _loads(root, importer)


def imports_closure(root, relpaths, *, recipes=()):
    """*relpaths* and every project module a listed `.py` imports, transitively,
    as a sorted list of relative paths under *root*. Literal relative Python
    and shell script paths in *recipes* join the entry files. Raises AssertionError
    naming each listed file *root* does not hold, and each import of the
    project no file holds with the file that makes it."""
    root = str(root)
    relpaths = set(relpaths)
    for recipe in recipes:
        relpaths.update(_RECIPE_SCRIPT.findall(recipe))
    outside = sorted(rel for rel in relpaths if ".." in rel.split("/"))
    if outside:
        raise AssertionError(
            "cannot copy from %s: path leaves the root %s" % (root, ", ".join(outside))
        )
    missing = [
        rel
        for rel in relpaths
        if not os.path.isfile(os.path.join(root, *rel.split("/")))
    ]
    if missing:
        raise AssertionError(
            "cannot copy from %s: no such file %s" % (root, ", ".join(sorted(missing)))
        )
    seen = set(relpaths)
    todo = sorted(rel for rel in seen if rel.endswith(_PY))
    while todo:
        importer = todo.pop()
        for target in _loaded_by(root, importer):
            if target not in seen:
                seen.add(target)
                todo.append(target)
    return sorted(seen)


def copy_with_imports(dest, root, relpaths, *, recipes=()):
    """Copy *imports_closure* of *relpaths* and *recipes* into *dest*, each at
    its relative path. -> the relative paths written, sorted.

    Each file is a whole-file overwrite, so a second call into the same *dest*
    writes the same bytes."""
    dest = str(dest)
    written = imports_closure(root, relpaths, recipes=recipes)
    for rel in written:
        target = os.path.join(dest, *rel.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy(os.path.join(str(root), *rel.split("/")), target)
    return written
