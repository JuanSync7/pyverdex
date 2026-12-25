"""
title: Test helper — copy recipe scripts and listed files with their imports
kind: tests
layer: n/a
summary: copy_with_imports copies the files a fixture lists, and every literal relative .py or .sh path named by the recipes it is given, from a project root into a scratch directory, each at its own relative path, together with every project module a listed Python file imports, followed to its end; imports_closure is the list it copies, including loaded parent package initializers and their imports. An import resolves the way the copied file meets it at run time: first against the importer's own directory (a script's directory is the head of its sys.path), then against scripts/, which every tests/ helper and scripts/jobs/ module puts on its path, then against the repo root, which a module importing `from scripts import x` or `from scripts.x import y` puts on its path. An import of the project that none of these holds raises AssertionError naming the importer and the module, before anything is written, never a silent skip: an absolute import is the project's when one of those roots holds its first segment as a module or a directory, and a relative import always is. tests/source_tree.py import_edges reads the imports, so an import inside a function counts and a standard-library or installed name never resolves to a project file. A fixture that lists its entry scripts this way keeps starting when one of them begins importing a new sibling; a hand-kept list does not. A listed file that does not exist raises AssertionError naming it, before anything is written. Recipe paths are literal, including quoted paths and shell substitutions; computed recipe paths must be listed explicitly, and a recipe path with a `..` part raises AssertionError naming it, since its copy would land outside the scratch directory. It cannot see an import made through importlib or `__import__`, or one a module finds through a sys.path entry other than those three; that file stays the calling test's to list.
effect: writes
rerun: fixed-point
rerun_proof: tests/integration/test_script_copy.py
"""

import ast
import os
import posixpath
import re
import shutil

import source_tree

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
                    (statement.module or "") + "." + alias.name
                    for alias in statement.names
                ]
            else:
                names = []
            anchor = ""
            for prefix in search_roots if names else []:
                if not imported.startswith(prefix):
                    continue
                module = imported[len(prefix) : -len(_PY)].replace("/", ".")
                module = module.removesuffix(".__init__")
                if any(
                    name == module or name.startswith(module + ".") for name in names
                ):
                    anchor = prefix.rstrip("/")
                    break
            while directory and directory != anchor:
                initializer = directory + "/__init__.py"
                if os.path.isfile(os.path.join(root, initializer)):
                    loaded.append(initializer)
                directory = posixpath.dirname(directory)
            for target in loaded:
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
