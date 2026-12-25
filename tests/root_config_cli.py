"""
title: Test helper — discover scripts whose parsed checkout reaches the config loader
kind: tests
layer: n/a
summary: Follows AST imports, function calls and plain bindings from scripts' --root arguments to config_loader.read. A name that may hold the parsed root is judged only when assigned once, assigned the parsed root and then a fallback inside `if name is None:` or `if not name:`, or built as `parsed or fallback`; any other second assignment is refused with both lines. A loader root it cannot resolve fails with file and line: an expression it does not model, an expanded call to a helper, a reader helper called from a class, lambda or nested def when no other path reads the root, and a binding by augmented assignment, loop, with or walrus. A reader helper called from a class, lambda or nested def is refused even when another path reads the root, unless config tests.root_config.excused names its scope with a non-blank reason and exact positive integer sites count; a stale or miscounted excuse fails. Calls on call results, calls through lambda bindings and calls to functions returning a lambda or nested def are refused without requiring a known reader behind them. Coverage comparisons refuse missing, stale and empty cases.
"""

import ast
from pathlib import Path
from typing import NamedTuple

import source_tree as st

_LOADER = ("scripts/config_loader.py", "read")
_ROOT = "parsed root"
_NAMESPACE = "parsed arguments"
_FIXED = "fixed value"
_UNKNOWN = "unresolved root"
_LOADER_MODULE = "config_loader"
_EXCUSED = ("tests", "root_config", "excused")
_PATH_CALLS = {
    "str",
    "Path",
    "pathlib.Path",
    "os.fspath",
    "os.path.abspath",
    "os.path.realpath",
    "os.path.normpath",
    "os.path.expanduser",
    "os.path.dirname",
    "os.path.basename",
}


def _dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return _dotted(node.value) + "." + node.attr
    return ""


def _unmodeled(target):
    """An expression no walk resolves, standing for a binding it does not model."""
    return ast.Name(id="<unmodeled binding>", ctx=ast.Load(), lineno=target.lineno)


def _names(target):
    if isinstance(target, (ast.Tuple, ast.List)):
        for part in target.elts:
            yield from _names(part)
    elif isinstance(target, ast.Starred):
        yield from _names(target.value)
    else:
        yield target


def _other_targets(item):
    """Targets a statement binds other than by plain or annotated assignment."""
    if isinstance(item, ast.AugAssign):
        return [item.target]
    if isinstance(item, (ast.For, ast.AsyncFor)):
        return list(_names(item.target))
    if isinstance(item, ast.NamedExpr):
        return [item.target]
    if isinstance(item, ast.withitem) and item.optional_vars is not None:
        return list(_names(item.optional_vars))
    return []


def _literal_arguments(call):
    """True when every argument of *call* is built from constants alone."""
    return all(
        isinstance(node, (ast.Constant, ast.Load))
        for expression in call.args + [kw.value for kw in call.keywords]
        for node in ast.walk(expression)
    )


def _enclosing_ifs(scope):
    """{id(statement): the `if` statements whose body holds it} for one scope.

    A definition's own body is another scope, so the walk stops at it.
    """
    found = {}

    def walk(statements, ifs):
        for statement in statements:
            found[id(statement)] = ifs
            if isinstance(statement, ast.If):
                walk(statement.body, ifs + (statement,))
                walk(statement.orelse, ifs)
            elif not isinstance(
                statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
            ):
                for field in ("body", "orelse", "finalbody"):
                    walk(getattr(statement, field, []), ifs)
                for handler in getattr(statement, "handlers", []):
                    walk(handler.body, ifs)

    walk(scope.body, ())
    return found


def _is_unset_test(test, spelling):
    """True for `<spelling> is None` and `not <spelling>`."""
    if isinstance(test, ast.Compare):
        return (
            len(test.ops) == 1
            and isinstance(test.ops[0], ast.Is)
            and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value is None
            and _dotted(test.left) == spelling
        )
    return (
        isinstance(test, ast.UnaryOp)
        and isinstance(test.op, ast.Not)
        and _dotted(test.operand) == spelling
    )


def _merge(values):
    if _UNKNOWN in values:
        return _UNKNOWN
    if _ROOT in values:
        return _ROOT
    if all(value == _FIXED for value in values):
        return _FIXED
    return _UNKNOWN


class Derivation(NamedTuple):
    """The scripts that read the parsed root, and the excused sites that let some through."""

    scripts: set
    excused: dict


def _site(key):
    """The name an excuse gives a scope: its file, then its function or `<module>`."""
    return "%s:%s" % (key[0], key[1] or "<module>")


class _Discovery:
    def __init__(self, root, search_roots, excused=None):
        self.root = root
        self.search_roots = search_roots
        self.excused = {} if excused is None else excused
        self.used = {}
        self.trees = {}
        self.scopes = {}
        self.edges = {}
        self.readers = set()
        self.unfollowed = []
        self.unfollowable = []
        self.refused = {}
        self.destinations = {"root"}

    def scope(self, key):
        if key in self.scopes:
            return self.scopes[key]
        file, name = key
        if file not in self.trees:
            self.trees[file] = st.parse(self.root, file)
        tree = self.trees[file]
        node = (
            tree
            if not name
            else next(
                (
                    n
                    for n in tree.body
                    if isinstance(n, ast.FunctionDef) and n.name == name
                ),
                None,
            )
        )
        if node is None:
            return None
        imports = st.bindings(str(self.root), file, tree, self.search_roots)
        if name:
            imports.update(st.bindings(str(self.root), file, node, self.search_roots))
        # Fixture trees need no copy of the loader: its import is the terminal
        # operation being recognized, rather than code to execute or inspect.
        for item in list(st.scope_nodes(tree)) + list(st.scope_nodes(node)):
            # The loader is named by its last dotted component, so a package
            # prefix or a relative import does not hide it.
            if isinstance(item, ast.Import):
                for alias in item.names:
                    if alias.name.split(".")[-1] == _LOADER_MODULE:
                        imports[alias.asname or alias.name] = (_LOADER[0], None)
            if isinstance(item, ast.ImportFrom):
                for alias in item.names:
                    if (item.module or "").split(".")[-1] == _LOADER_MODULE:
                        imports[alias.asname or alias.name] = (_LOADER[0], alias.name)
                    elif alias.name == _LOADER_MODULE:
                        imports[alias.asname or alias.name] = (_LOADER[0], None)
        assignments = []
        nodes = list(st.scope_nodes(node))
        guards = _enclosing_ifs(node)
        for item in nodes:
            ifs = guards.get(id(item), ())
            if isinstance(item, ast.Assign):
                assignments.extend((target, item.value, ifs) for target in item.targets)
            elif isinstance(item, ast.AnnAssign) and item.value is not None:
                assignments.append((item.target, item.value, ifs))
            else:
                # A binding the walk does not model must not leave an earlier
                # assignment of the same name standing as the only one.
                assignments.extend(
                    (target, _unmodeled(target), ifs) for target in _other_targets(item)
                )
        result = (node, imports, assignments, nodes)
        self.scopes[key] = result
        return result

    def binding(self, key, expression, before=None):
        spelling = _dotted(expression)
        if not spelling:
            return None
        assignments = self.scope(key)[2]
        before = expression.lineno if before is None else before
        found = []
        for target, value, ifs in assignments:
            # A multiline RHS still reads the old binding: Python binds the
            # target only after evaluating the entire expression.
            end = getattr(value, "end_lineno", None) or value.lineno
            if max(target.lineno, end) >= before:
                continue
            if _dotted(target) == spelling:
                found.append((key, value, None, target, ifs))
            elif isinstance(target, (ast.Tuple, ast.List)):
                for index, part in enumerate(target.elts):
                    if _dotted(part) == spelling:
                        found.append((key, value, index, target, ifs))
        if found:
            return found
        if key[1]:
            args = self.scope(key)[0].args
            if spelling in {
                arg.arg for arg in args.posonlyargs + args.args + args.kwonlyargs
            }:
                return None
            return self.binding((key[0], ""), expression, before=10**9)
        return None

    def judged_reassignment(self, bindings, values, spelling):
        """Refuse a root-carrying name assigned more than once, except the one shape whose
        outcome does not depend on which assignment ran: the parsed value, then
        a fallback inside `if <name> is None:` or `if not <name>:`.

        A merge of the assignments cannot say which one a read uses, so a
        script that reassigns its root in any other way is refused with both
        lines, never answered by whichever assignment sorts first.
        """
        ordered = sorted(
            zip(bindings, values, strict=True), key=lambda pair: pair[0][3].lineno
        )
        (first, first_value), (second, _second_value) = ordered[:2]
        fallback = any(_is_unset_test(i.test, spelling) for i in second[4])
        if len(ordered) == 2 and first_value == _ROOT and fallback:
            return
        raise AssertionError(
            "%s:%d: cannot resolve config loader root: %s is assigned at line "
            "%d and again at line %d, and the walk cannot tell which one a read "
            "uses; assign it once, or assign the parsed root and then a "
            "fallback inside `if %s is None:`"
            % (
                second[0][0],
                second[3].lineno,
                spelling,
                first[3].lineno,
                second[3].lineno,
                spelling,
            )
        )

    def symbol(self, key, expression, seen=frozenset()):
        spelling = _dotted(expression)
        token = (key, spelling)
        if not spelling or token in seen:
            return None
        seen = seen | {token}
        bindings = self.binding(key, expression)
        if bindings is not None and all(b[2] is None for b in bindings):
            found = {self.symbol(b[0], b[1], seen) for b in bindings}
            if len(found) > 1:
                raise AssertionError(
                    "%s:%d: cannot resolve %s, which is bound to different functions"
                    % (key[0], expression.lineno, spelling)
                )
            return found.pop()
        imports = self.scope(key)[1]
        parts = spelling.split(".")
        for size in range(len(parts), 0, -1):
            prefix = ".".join(parts[:size])
            if prefix not in imports:
                continue
            file, attribute = imports[prefix]
            tail = parts[size:]
            if attribute is None and len(tail) == 1:
                attribute = tail[0]
            elif tail:
                return None
            target = (file, attribute)
            if target == _LOADER:
                return target
            if attribute is None:
                return None
            scope = self.scope((file, ""))
            if any(
                isinstance(n, ast.FunctionDef) and n.name == attribute
                for n in scope[0].body
            ):
                return target
            return self.symbol((file, ""), ast.Name(id=attribute, lineno=10**9), seen)
        tree = self.trees[key[0]]
        if any(
            isinstance(n, ast.FunctionDef) and n.name == spelling for n in tree.body
        ):
            return key[0], spelling
        return None

    def callable_outside_grammar(self, key, expression, seen=frozenset()):
        """Whether a binding names a lambda or a function returning a callable."""
        if isinstance(expression, ast.Lambda):
            return True
        token = (key, _dotted(expression))
        if not token[1] or token in seen:
            return False
        bindings = self.binding(key, expression)
        if bindings is not None:
            return any(
                index is None
                and self.callable_outside_grammar(owner, value, seen | {token})
                for owner, value, index, _target, _ifs in bindings
            )
        target = self.symbol(key, expression)
        if target is None or target == _LOADER:
            return False
        nodes = self.scope(target)[3]
        inner = {
            node.name
            for node in nodes
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        return any(
            isinstance(node, ast.Return)
            and (
                isinstance(node.value, ast.Lambda)
                or isinstance(node.value, ast.Name)
                and node.value.id in inner
            )
            for node in nodes
        )

    def judge_callable(self, key, call):
        if isinstance(call.func, ast.Call) or (
            isinstance(call.func, ast.Name)
            and self.callable_outside_grammar(key, call.func)
        ):
            self.unfollowable.append((key, call))

    def graph(self, key):
        if key in self.edges:
            return
        self.edges[key] = []
        scope = self.scope(key)
        if scope is None:
            return
        for node in scope[3]:
            if isinstance(node, (ast.Lambda, ast.ClassDef, ast.AsyncFunctionDef)) or (
                key[1] and isinstance(node, ast.FunctionDef)
            ):
                for child in ast.walk(node):
                    if not isinstance(child, ast.Call):
                        continue
                    self.judge_callable(key, child)
                    callee = self.symbol(key, child.func)
                    if callee == _LOADER:
                        raise AssertionError(
                            "%s:%d: cannot resolve config loader root in %s"
                            % (key[0], child.lineno, type(node).__name__)
                        )
                    if callee is not None:
                        # Whether the callee reads the loader is known only
                        # once every edge is; script() judges these then.
                        self.graph(callee)
                        self.unfollowed.append(
                            (key, child, callee, type(node).__name__)
                        )
            if not isinstance(node, ast.Call):
                continue
            self.judge_callable(key, node)
            target = self.symbol(key, node.func)
            if target is None:
                continue
            self.edges[key].append((node, target))
            if target == _LOADER:
                self.readers.add(key)
            else:
                self.graph(target)

    def argument(self, call, index, name):
        if index < len(call.args) and not isinstance(call.args[index], ast.Starred):
            return call.args[index]
        return next((kw.value for kw in call.keywords if kw.arg == name), None)

    def value(self, key, node, parameters, seen=frozenset()):
        if node is None:
            return _FIXED
        token = (key, id(node))
        if token in seen:
            return _UNKNOWN
        seen = seen | {token}
        bindings = self.binding(key, node)
        if bindings is not None:
            values = []
            for owner, expression, index, _target, _ifs in bindings:
                value = self.value(owner, expression, parameters, seen)
                if index is not None:
                    value = (
                        value[index]
                        if isinstance(value, tuple) and index < len(value)
                        else _UNKNOWN
                    )
                values.append(value)
            if len(values) == 1:
                return values[0]
            # Only a name that may hold the parsed root is judged: when none
            # of its assignments does, every one that ran gives the same
            # answer for the root, so which one ran does not matter.
            if _ROOT in values:
                self.judged_reassignment(bindings, values, _dotted(node))
            return _merge(values)
        if isinstance(node, ast.Constant):
            return _FIXED
        if isinstance(node, ast.Name):
            return parameters.get(
                node.id, _FIXED if node.id == "__file__" else _UNKNOWN
            )
        if isinstance(node, ast.Attribute):
            base = self.value(key, node.value, parameters, seen)
            if base == _NAMESPACE:
                return _ROOT if node.attr in self.destinations else _FIXED
            return _UNKNOWN
        if isinstance(node, (ast.Tuple, ast.List)):
            return tuple(self.value(key, n, parameters, seen) for n in node.elts)
        if isinstance(node, ast.BoolOp):
            return _merge([self.value(key, n, parameters, seen) for n in node.values])
        if isinstance(node, ast.IfExp):
            return _merge(
                [self.value(key, n, parameters, seen) for n in (node.body, node.orelse)]
            )
        if isinstance(node, ast.Call):
            spelling = _dotted(node.func)
            if isinstance(node.func, ast.Attribute) and node.func.attr == "parse_args":
                return _NAMESPACE
            if spelling in _PATH_CALLS:
                return (
                    self.value(key, node.args[0], parameters, seen)
                    if node.args
                    else _FIXED
                )
            if spelling == "os.getcwd":
                return _FIXED
            if isinstance(node.func, ast.Attribute) and node.func.attr in {
                "resolve",
                "absolute",
            }:
                return self.value(key, node.func.value, parameters, seen)
            target = self.symbol(key, node.func)
            if target == ("scripts/corpus_level.py", "checkout"):
                return self.value(
                    key, self.argument(node, 0, "root"), parameters, seen
                ), _FIXED
            if target is not None and target != _LOADER:
                values = self.parameters(key, node, target, parameters, seen)
                returned = [
                    self.value(target, n.value, values, seen)
                    for n in self.scope(target)[3]
                    if isinstance(n, ast.Return)
                ]
                if returned and all(value == returned[0] for value in returned):
                    return returned[0]
        return _UNKNOWN

    def parameters(self, key, call, target, parameters, seen=frozenset()):
        args = self.scope(target)[0].args
        result = {}
        positional = args.posonlyargs + args.args
        defaults = dict(
            zip(
                (arg.arg for arg in positional[len(positional) - len(args.defaults) :]),
                args.defaults,
                strict=True,
            )
        )
        defaults.update(
            (arg.arg, default)
            for arg, default in zip(args.kwonlyargs, args.kw_defaults, strict=True)
            if default is not None
        )
        # A starred argument or a keyword expansion supplies names this walk
        # cannot read, so a parameter it may fill is unresolved, not defaulted.
        star = next(
            (i for i, arg in enumerate(call.args) if isinstance(arg, ast.Starred)),
            None,
        )

        def past_star(index):
            return star is not None and index >= star

        expanded = any(kw.arg is None for kw in call.keywords)
        named = {kw.arg for kw in call.keywords}
        for index, arg in enumerate(positional):
            expression = (
                next((kw.value for kw in call.keywords if kw.arg == arg.arg), None)
                if past_star(index)
                else self.argument(call, index, arg.arg)
            )
            if expression is not None:
                result[arg.arg] = self.value(key, expression, parameters, seen)
            elif past_star(index) or (expanded and arg.arg not in named):
                result[arg.arg] = _UNKNOWN
            elif arg.arg in defaults:
                result[arg.arg] = self.value(
                    (target[0], ""), defaults[arg.arg], {}, seen
                )
            else:
                result[arg.arg] = _UNKNOWN
        for arg in args.kwonlyargs:
            expression = self.argument(call, len(call.args), arg.arg)
            if expression is not None:
                result[arg.arg] = self.value(key, expression, parameters, seen)
            elif expanded:
                result[arg.arg] = _UNKNOWN
            elif arg.arg in defaults:
                result[arg.arg] = self.value(
                    (target[0], ""), defaults[arg.arg], {}, seen
                )
            else:
                result[arg.arg] = _UNKNOWN
        return result

    def reads_root(self, key, parameters, active=frozenset()):
        if key in active or key not in self.readers:
            return False
        active = active | {key}
        found = False
        for call, target in self.edges[key]:
            if target == _LOADER:
                expression = self.argument(call, 0, "root")
                value = (
                    self.value(key, expression, parameters)
                    if expression is not None
                    else _UNKNOWN
                )
                if value not in (_ROOT, _FIXED):
                    raise AssertionError(
                        "%s:%d: cannot resolve config loader root %s"
                        % (
                            key[0],
                            call.lineno,
                            ast.unparse(expression)
                            if expression is not None
                            else "<expanded or missing root>",
                        )
                    )
                found |= value == _ROOT
            elif target in self.readers:
                values = self.parameters(key, call, target, parameters)
                found |= self.reads_root(target, values, active)
        return found

    def script(self, file):
        tree = self.scope((file, ""))[0]
        declarations = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_argument"
            and any(
                isinstance(arg, ast.Constant) and arg.value == "--root"
                for arg in node.args
            )
        ]
        if not declarations:
            return False
        self.destinations = {
            next(
                (
                    kw.value.value
                    for kw in node.keywords
                    if kw.arg == "dest" and isinstance(kw.value, ast.Constant)
                ),
                "root",
            )
            for node in declarations
        }
        entries = [(file, "")]
        if any(isinstance(n, ast.FunctionDef) and n.name == "main" for n in tree.body):
            entries.append((file, "main"))
        for key in entries:
            self.graph(key)
        changed = True
        while changed:
            before = len(self.readers)
            self.readers.update(
                key
                for key, edges in self.edges.items()
                if any(target in self.readers for _call, target in edges)
            )
            changed = len(self.readers) != before
        found = any(self.reads_root(key, {}) for key in entries)
        # A call the walk could not follow may carry another root into the
        # loader, so a read found elsewhere does not excuse it: the call is
        # refused unless config declares its scope, with a reason, as one whose
        # root arrives at run time.
        reachable, pending = set(), list(entries)
        while pending:
            key = pending.pop()
            if key not in reachable:
                reachable.add(key)
                pending.extend(target for _call, target in self.edges.get(key, ()))
        for key, call in self.unfollowable:
            if key in reachable:
                self.refuse(key, call, "unfollowable callable syntax")
        for key, call, callee, kind in self.unfollowed:
            # Names in a class, lambda or nested def are not this scope's, so
            # only literal arguments are judged here, as the callee reads them.
            if (
                key in reachable
                and callee in self.readers
                and (
                    not _literal_arguments(call)
                    or self.reads_root(callee, self.parameters(key, call, callee, {}))
                )
            ):
                self.refuse(key, call, kind)
        return found

    def refuse(self, key, call, kind):
        site = _site(key)
        if site in self.excused:
            self.used[site] = self.excused[site]
            # One AST call can be encountered from several script entries or
            # refused by both rules; the excuse counts source sites once.
            self.refused.setdefault(site, set()).add((call.lineno, call.col_offset))
            return
        raise AssertionError(
            "%s:%d: cannot resolve config loader root in %s; rewrite it as a "
            "plain call, or, when the root arrives at run time, declare %r in "
            "config/project.json tests.root_config.excused with reason and sites"
            % (key[0], call.lineno, kind, site)
        )


def derive(root, search_roots, excused=None):
    """Scripts declaring --root whose parsed checkout reaches config_loader.read.

    Use the structure gate's walk exclusions. Follow plain assignments, imported
    aliases/re-exports, positional/keyword helper parameters, argparse namespaces,
    tuple unpacking, boolean defaults, path normalization and corpus checkout.
    A loader argument outside those forms is an error with file and line.
    *excused* maps a scope, `<file>:<function or <module>>`, to an object with
    its reason and exact sites count. A stale, blank or miscounted excuse fails.
    """
    excused = {} if excused is None else excused
    for site, entry in excused.items():
        assert (
            isinstance(entry, dict)
            and isinstance(entry.get("reason"), str)
            and entry["reason"].strip()
        ), "%s: excuse needs a reason" % site
        assert (
            set(entry) == {"reason", "sites"}
            and type(entry["sites"]) is int
            and entry["sites"] > 0
        ), "%s: excuse needs a positive integer sites count" % site
    discovery = _Discovery(root, search_roots, excused)
    scripts = {
        relative
        for relative in st.python_files(Path(root) / "scripts")
        if discovery.script("scripts/" + relative)
    }
    assert all(
        len(discovery.refused.get(site, ())) == entry["sites"]
        for site, entry in excused.items()
    ), "\n".join(
        "%s: %sexcuse count mismatch: found %d, excused %d"
        % (
            site,
            "stale " if not discovery.refused.get(site) else "",
            len(discovery.refused.get(site, ())),
            entry["sites"],
        )
        for site, entry in excused.items()
        if len(discovery.refused.get(site, ())) != entry["sites"]
    )
    return Derivation(scripts, dict(discovery.used))


def derive_scripts(root, search_roots, excused=None):
    """The scripts of derive(), without the sites that excused some of them."""
    return derive(root, search_roots, excused).scripts


def excused_sites(root):
    """config/project.json tests.root_config.excused under *root*, through the loader."""
    got = st.config_loader.resolve(
        st.config_loader.read(str(root)),
        st.config_loader.rows(_EXCUSED),
        st.CONFIG,
        environ={},
    )
    return got[_EXCUSED]


def select_cases(root, cases):
    """Keep every listed template case, including missing scripts, without raising.

    A tree with copier.yml requires every listed script: retain missing rows so
    the CLI test fails on its named script during execution and the discovery
    comparison reports it as listed but not derived. Generated projects may omit
    those scripts: exclude them with reasons the CLI test exposes as skips.
    Both consumers apply this rule during execution, never during collection.
    """
    root = Path(root)
    if (root / "copier.yml").is_file():
        return list(cases), {}
    missing = {
        script for script, _extra in cases if not (root / "scripts" / script).is_file()
    }
    excluded = {
        script: (
            "scripts/%s: absent in generated project; "
            "the copier template checks every listed script" % script
        )
        for script in sorted(missing)
    }
    return [row for row in cases if row[0] not in missing], excluded


def check_cases(derived, listed, exemptions=None):
    """Fail when discovery is empty or its script set differs from CLI cases."""
    exemptions = {} if exemptions is None else exemptions
    for name, reason in exemptions.items():
        assert isinstance(reason, str) and reason.strip(), (
            "%s: exemption needs a reason" % name
        )
        assert name in listed - derived, "%s: stale exemption" % name
    findings = [] if derived else ["root-config discovery found zero scripts"]
    findings.extend(
        "scripts/%s: derived but not parametrized" % name
        for name in sorted(derived - listed)
    )
    findings.extend(
        "scripts/%s: parametrized but not derived" % name
        for name in sorted(listed - derived - exemptions.keys())
    )
    assert not findings, "\n".join(findings)
