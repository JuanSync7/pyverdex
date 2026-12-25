"""
title: Integration — every endpoint an enabled transport serves is named by an e2e scenario or exempt with a reason
kind: tests
layer: n/a
summary: The CONVENTIONS section 17 end-to-end gate. It derives each enabled transport's endpoints from the code, never from a list - the REST app's OpenAPI paths (written by the transport's exporter as a child), the OpenAPI paths of each HTTP app config/project.json `e2e.apps` declares (asked in a child, ids led by the app's name), each MCP server's tools (asked over its real stdio), each gRPC service's rpcs (read from its .proto files) - and fails when one is neither named by a scenario under config/project.json `e2e.scenario_dir` with `@pytest.mark.<e2e.marker>("<id>")` nor exempt in `e2e.exempt` with a reason. It fails closed: a route the app serves that its OpenAPI document cannot list, or that it leaves out although the walk saw it served, and an operation it lists that no route serves (an allowlist over a child's walk of the routes the app loads, plus a syntax pass that points at the line), a marker it cannot read, in a file `python_files` excludes, that applies to no test the reader can prove pytest collects (unresolved inherited methods and imported/assigned test-like names included), or whose tests all have source-visible unconditional skips or first applicable false-run xfail marks (read by scripts/pytest_markers.py `nonrunning_tests`, with the same limits as requirement tracing), an unknown source kind, a stale marker, a stale, redundant or reasonless exemption, and a deriver that finds nothing are each red. Unreadable files below directories pytest skips warn with their path and reason instead of stopping the scan; readable markers there name no endpoint and remain findings. Each fault-injection twin plants one fault and asserts exactly one more finding; the unreadable-file case asserts one warning for its one planted file. The REST half skips, naming the `transport` extra, without FastAPI; the MCP and proto halves still judge; an app `e2e.apps` declares never skips, because declaring it says it exists: a missing framework, directory or import is red, naming the app, the cause and the fix.
"""

import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

import pytest
from scripts.child_env import build_child_env
from scripts.pytest_markers import (
    CollectionRule,
    dir_recursed,
    file_collected,
    full_rule,
    marked_tests,
    nonrunning_tests,
)
from scripts.pytest_markers import is_marker as _is_marker

import bounded_cache
import live_server
import optional_deps
import source_tree

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
_MANIFEST = "config/project.json"

#: The config key that holds the exemptions; test_doc_drift imports its leaf.
EXEMPT_KEY = "e2e.exempt"
#: How a transport's endpoints are derived: the closed vocabulary of
#: config/project.json `e2e.sources` values.
SOURCE_KINDS = ("mcp-stdio", "none", "openapi", "proto")

_TESTS_DIR = "tests"
_HTTP_METHODS = ("delete", "get", "head", "options", "patch", "post", "put", "trace")
# OpenAPI 3 path-item keys that are not operations: allowed and ignored. Any
# other key is a shape this gate does not understand, so it is an error.
_PATH_ITEM_META = ("$ref", "description", "parameters", "servers", "summary")
# Route forms the OpenAPI document cannot show: a websocket, a mounted
# sub-application, a Starlette route, or a route hidden from the schema.
_UNDERIVABLE_CALLS = (
    "add_api_websocket_route",
    "add_route",
    "add_websocket_route",
    "mount",
    "route",
    "websocket",
    "websocket_route",
)
_HIDDEN_KEYWORD = "include_in_schema"
_UNATTACHED = "decorates no test pytest collects"
_ID = re.compile(r"^(\S+) (\S(?:.*\S)?)$")
# The id body each source kind produces; a marker in another shape names nothing
# the gate can derive, so it is an error rather than a silent miss.
_ID_BODY = {
    "mcp-stdio": re.compile(r"^[^/\s]+/[^/\s]+$"),
    "none": re.compile(r"^(?!)"),  # a `none` transport serves no endpoint
    "openapi": re.compile(
        r"^(?:%s) /\S*$" % "|".join(m.upper() for m in _HTTP_METHODS)
    ),
    "proto": re.compile(r"^/(?:[A-Za-z_][\w.]*\.)?[A-Za-z_]\w*/[A-Za-z_]\w*$"),
}
_MCP_INIT_ID, _MCP_LIST_ID = 1, 2


class GateError(Exception):
    """A configuration, derivation or marker the gate cannot judge: red."""


# --------------------------------------------------------------------- config


def load_config(root):
    """(`e2e` block, `transports` block) of config/project.json."""
    try:
        e2e, manifest = live_server.load_e2e_config(str(root))
    except live_server.LiveServerError as exc:
        raise GateError(str(exc)) from None
    transports = manifest.get("transports")
    if not isinstance(transports, dict):
        raise GateError("%s has no `transports` object" % _MANIFEST)
    return e2e, transports


def _expect(value, kind, key):
    if not isinstance(value, kind) or isinstance(value, bool):
        raise GateError(
            "%s: `%s` must be a %s, not %r" % (_MANIFEST, key, kind.__name__, value)
        )
    return value


def source_errors(e2e, transports):
    """Each way `e2e.sources` disagrees with `transports`, by key."""
    errors = []
    sources = e2e.get("sources")
    if not isinstance(sources, dict):
        return ["%s: `e2e.sources` must be an object" % _MANIFEST]
    available = transports.get("available") or {}
    errors.extend(
        "%s: `e2e.sources.%s` is missing: the enabled transport %r has no "
        "declared way to derive its endpoints" % (_MANIFEST, name, name)
        for name in transports.get("enabled") or []
        if name not in sources
    )
    for name in sorted(sources):
        if name not in available:
            errors.append(
                "%s: `e2e.sources.%s` names a transport that is not in "
                "`transports.available`" % (_MANIFEST, name)
            )
        if sources[name] not in SOURCE_KINDS:
            errors.append(
                "%s: `e2e.sources.%s` is %r, not one of %s"
                % (_MANIFEST, name, sources[name], ", ".join(SOURCE_KINDS))
            )
    return errors


# ------------------------------------------------------------------- derivers


def _rel(root, path):
    try:
        return Path(path).relative_to(root).as_posix()
    except ValueError:
        return Path(path).as_posix()


def _py_files(root, directory):
    """Every Python file under *directory* in the checkout *root*, less the trees
    its config/project.json declares left out."""
    return sorted(
        source_tree.outside_left_out(
            root,
            [p for p in Path(directory).rglob("*.py") if "__pycache__" not in p.parts],
        )
    )


def route_form_errors(root, rest_dir):
    """file:line of every route form the OpenAPI document cannot show."""
    errors = []
    for path in _py_files(root, rest_dir):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            where = "%s:%d" % (_rel(root, path), node.lineno)
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr in _UNDERIVABLE_CALLS:
                errors.append(
                    "%s: route form the gate cannot derive: `.%s(...)` serves "
                    "something the OpenAPI document does not list" % (where, func.attr)
                )
            for kw in node.keywords:
                if kw.arg != _HIDDEN_KEYWORD:
                    continue
                if not (isinstance(kw.value, ast.Constant) and kw.value.value is True):
                    errors.append(
                        "%s: route form the gate cannot derive: `%s=` other than "
                        "the literal True can hide a route from the OpenAPI document"
                        % (where, _HIDDEN_KEYWORD)
                    )
    return errors


def unlisted_route_errors(walk):
    """One error per route the app serves that its OpenAPI document cannot
    list. It is an allowlist over what the server loads (tests/live_server.py
    `app_routes`), so a route form nobody anticipated is red, not skipped: a
    route passes only as an APIRoute whose effective `include_in_schema` is
    True, or as one of the framework's own documentation routes, which the walk
    marks by the route's endpoint (an app's docs settings are not evidence: they
    keep a default path on an app that serves none)."""
    routes = walk.get("routes") if isinstance(walk, dict) else None
    if not isinstance(routes, list):
        return ["the route walk returned no `routes` list: %r" % (walk,)]
    errors = []
    for route in routes:
        if route.get("api") and route.get("in_schema") is True:
            continue
        if not route.get("api") and route.get("framework_docs") is True:
            continue
        why = (
            "it is hidden from the schema (`%s` is not True)" % _HIDDEN_KEYWORD
            if route.get("api")
            else "it is a %s, not an APIRoute" % route.get("type")
        )
        errors.append(
            "%s: route `%s` is served but the OpenAPI document cannot list it: %s"
            % (route.get("where") or "<no source>", route.get("path"), why)
        )
    return errors


def document_mismatch_errors(walk, document):
    """One error per (method, path) the walk saw an API route serve that the
    OpenAPI *document* does not list, and per operation the document lists that
    no route serves. Derivation reads the app's own document, which an app may
    cache (a route registered after `app.openapi()` is never in it) or rewrite,
    so the document alone cannot say what the app serves."""
    paths = document.get("paths") if isinstance(document, dict) else None
    if not isinstance(paths, dict):
        return ["the OpenAPI document has no `paths` object"]
    listed = {
        (key.upper(), path)
        for path, item in paths.items()
        if isinstance(item, dict)
        for key in item
        if key in _HTTP_METHODS
    }
    errors, served = [], {}
    for route in walk.get("routes") or []:
        if not (route.get("api") and route.get("in_schema") is True):
            continue
        where = route.get("where") or "<no source>"
        if not route.get("methods"):
            errors.append(
                "%s: route `%s` was walked with no methods, so it cannot be "
                "compared with the OpenAPI document" % (where, route.get("path"))
            )
        for method in route.get("methods") or []:
            served.setdefault((method.upper(), route.get("path")), where)
    for method, path in sorted(set(served) - listed):
        errors.append(
            "%s: route `%s %s` is served but the OpenAPI document does not list "
            "it: it was registered after the document was built, or the app "
            "rewrites the document" % (served[(method, path)], method, path)
        )
    errors.extend(
        "the OpenAPI document lists `%s %s` but the app serves no such route"
        % (method, path)
        for method, path in sorted(listed - set(served))
    )
    return errors


def derive_openapi(root, rest_dir, e2e):
    """`rest <METHOD> <path>` for every operation in the app's OpenAPI document,
    which the transport's own exporter writes as a child process."""
    optional_deps.importorskip("fastapi", extra="transport")
    errors = route_form_errors(root, rest_dir)
    if errors:
        raise GateError("\n".join(errors))
    timeout = _expect_number(e2e.get("list_timeout_s"), "e2e.list_timeout_s")
    try:
        walk = live_server.rest_routes(str(root), str(rest_dir), timeout)
    except live_server.LiveServerError as exc:
        raise GateError(str(exc)) from None
    errors = unlisted_route_errors(walk)
    if errors:
        raise GateError("\n".join(errors))
    exporter = Path(rest_dir) / _expect(
        e2e.get("openapi_exporter"), str, "e2e.openapi_exporter"
    )
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "openapi.json"
        try:
            proc = subprocess.run(
                [sys.executable, str(exporter), "--out", str(out)],
                cwd=str(root),
                env=build_child_env(root=str(root)),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            raise GateError(
                "%s did not finish within %ss (%s `e2e.list_timeout_s`)"
                % (_rel(root, exporter), timeout, _MANIFEST)
            ) from None
        if proc.returncode != 0:
            raise GateError(
                "%s exited with code %d: %s"
                % (_rel(root, exporter), proc.returncode, proc.stderr.strip())
            )
        if not out.is_file():
            raise GateError(
                "%s exited 0 but wrote no OpenAPI document: %s"
                % (_rel(root, exporter), proc.stderr.strip())
            )
        document = json.loads(out.read_text(encoding="utf-8"))
    errors = document_mismatch_errors(walk, document)
    if errors:
        raise GateError("\n".join(errors))
    return document_endpoints("rest", document)


def document_endpoints(prefix, document):
    """`<prefix> <METHOD> <path>` for every operation in an OpenAPI *document*."""
    paths = document.get("paths")
    if not isinstance(paths, dict):
        raise GateError("the OpenAPI document has no `paths` object")
    endpoints = set()
    for path, item in paths.items():
        for key in item:
            if key in _HTTP_METHODS:
                endpoints.add("%s %s %s" % (prefix, key.upper(), path))
            elif key not in _PATH_ITEM_META:
                raise GateError(
                    "OpenAPI path %r has key %r, which is neither an HTTP method "
                    "nor a path-item field this gate knows" % (path, key)
                )
    return endpoints


def declared_apps(root, transports):
    """`e2e.apps` of *root*, judged: an app's name is the first word of its
    endpoint ids, so it must not be a transport's name, or an id would be
    read as that transport's."""
    try:
        apps = live_server.load_apps_config(str(root))
    except live_server.LiveServerError as exc:
        raise GateError(str(exc)) from None
    available = transports.get("available") or {}
    for name in sorted(apps):
        if name in available:
            raise GateError(
                "%s: `e2e.apps.%s` names a transport: an app is a name that is "
                "not a key of `transports.available`" % (_MANIFEST, name)
            )
    return apps


def derive_app(root, name, entry, e2e):
    """`<name> <METHOD> <path>` for every operation of the declared app *entry*,
    by the deriver its `kind` names (_APP_DERIVERS): the one function that knows
    the web framework. A kind with no deriver is a GateError."""
    deriver = _APP_DERIVERS.get(entry["kind"])
    if deriver is None:
        raise GateError(
            "%s: `e2e.apps.%s.kind` is %r; the kinds are %s"
            % (_MANIFEST, name, entry["kind"], ", ".join(sorted(_APP_DERIVERS)))
        )
    # A declared app is a statement that it exists, so none of this skips: an
    # app whose routes cannot be derived, for any reason, is red and says why.
    directory = Path(root) / entry["dir"]
    if not directory.is_dir():
        raise GateError(
            "%s: `e2e.apps.%s.dir` (%s) is not a directory"
            % (_MANIFEST, name, entry["dir"])
        )
    module, extra = _APP_DEPENDENCY[entry["kind"]]
    if importlib.util.find_spec(module) is None:
        raise GateError(
            "app %r (`e2e.apps.%s`, kind %r) cannot be derived: `%s` is not "
            "installed; install the `%s` extra with `%s`, or remove the app "
            "from `e2e.apps`"
            % (name, name, entry["kind"], module, extra, optional_deps.SURFACES[extra])
        )
    return deriver(root, name, entry, e2e)


def _derive_fastapi_openapi_app(root, name, entry, e2e):
    """The deriver of kind `fastapi-openapi`: the operations of the app's OpenAPI
    document, which a child process imports and asks. The same walk judges it as
    judges the REST app: a route its document cannot list is red."""
    directory = Path(root) / entry["dir"]
    errors = route_form_errors(root, directory)
    if errors:
        raise GateError("\n".join(errors))
    timeout = _expect_number(e2e.get("list_timeout_s"), "e2e.list_timeout_s")
    try:
        walk = live_server.app_routes(
            str(root),
            str(directory),
            entry["app"],
            timeout,
            kind=entry["kind"],
            factory=entry["factory"],
            document=True,
        )
    except live_server.LiveServerError as exc:
        raise GateError(str(exc)) from None
    errors = unlisted_route_errors(walk)
    if errors:
        raise GateError("\n".join(errors))
    document = walk.get("document")
    if not isinstance(document, dict):
        raise GateError("the route walk of %s returned no OpenAPI document" % name)
    errors = document_mismatch_errors(walk, document)
    if errors:
        raise GateError("\n".join(errors))
    return document_endpoints(name, document)


# The derivers by `e2e.apps.<app>.kind`; live_server.APP_KINDS is the same set.
_APP_DERIVERS = {"fastapi-openapi": _derive_fastapi_openapi_app}
# What a kind imports, and the `optional_deps.SURFACES` extra that installs it:
# a missing one is a finding for a declared app, never a skip.
_APP_DEPENDENCY = {"fastapi-openapi": ("fastapi", "transport")}


def _expect_number(value, key):
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
        raise GateError(
            "%s: `%s` must be a positive number, not %r" % (_MANIFEST, key, value)
        )
    return value


def _mcp_servers(mcp_dir):
    """The __main__-guarded scripts directly in *mcp_dir*: the rule
    test_reference_drift uses to tell a server from a library."""
    from test_reference_drift import _has_main_guard  # lazy: it imports test_doc_drift

    servers = []
    for path in sorted(Path(mcp_dir).glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        if _has_main_guard(tree):
            servers.append(path)
    return servers


def derive_mcp(root, mcp_dir, e2e):
    """`mcp <serverInfo.name>/<tool>` for every tool each server lists when
    asked over its own stdio."""
    timeout = _expect_number(e2e.get("list_timeout_s"), "e2e.list_timeout_s")
    extra = _expect(e2e.get("mcp_env"), dict, "e2e.mcp_env")
    messages = [
        {
            "jsonrpc": "2.0",
            "id": _MCP_INIT_ID,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {}},
        },
        {"jsonrpc": "2.0", "id": _MCP_LIST_ID, "method": "tools/list"},
    ]
    endpoints = set()
    for path in _mcp_servers(mcp_dir):
        where = _rel(root, path)
        try:
            replies = live_server.mcp_exchange(root, path, messages, timeout, extra)
        except live_server.LiveServerError as exc:
            raise GateError(str(exc)) from None
        by_id = {r.get("id"): r for r in replies if isinstance(r, dict)}
        info = (by_id.get(_MCP_INIT_ID) or {}).get("result", {}).get("serverInfo")
        name = info.get("name") if isinstance(info, dict) else None
        if not isinstance(name, str) or not name:
            raise GateError("%s answered initialize with no serverInfo.name" % where)
        tools = (by_id.get(_MCP_LIST_ID) or {}).get("result", {}).get("tools")
        if not isinstance(tools, list) or not tools:
            raise GateError("%s (%s) listed no tools" % (where, name))
        for tool in tools:
            if not isinstance(tool, dict) or not isinstance(tool.get("name"), str):
                raise GateError("%s (%s) listed a tool with no name" % (where, name))
            endpoints.add("mcp %s/%s" % (name, tool["name"]))
    return endpoints


def _strip_proto_comments(text):
    """*text* with `//` and `/* */` comments blanked, newlines and string
    literals kept, so offsets and line numbers still point at the source."""
    out, i, n = [], 0, len(text)
    while i < n:
        ch = text[i]
        if ch in "\"'":
            end = i + 1
            while end < n and text[end] != ch:
                end += 2 if text[end] == "\\" else 1
            out.append(text[i : end + 1])
            i = end + 1
        elif text.startswith("//", i):
            end = text.find("\n", i)
            end = n if end < 0 else end
            out.append(" " * (end - i))
            i = end
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            end = n if end < 0 else end + 2
            out.append("".join(c if c == "\n" else " " for c in text[i:end]))
            i = end
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _skip_string(text, i):
    quote, i = text[i], i + 1
    while i < len(text) and text[i] != quote:
        i += 2 if text[i] == "\\" else 1
    return i + 1


def _block_end(text, open_pos):
    """The offset just past the brace matching the one at *open_pos*."""
    depth, i = 0, open_pos
    while i < len(text):
        ch = text[i]
        if ch in "\"'":
            i = _skip_string(text, i)
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise GateError("unbalanced brace at offset %d" % open_pos)


def _statement_end(text, i, stop):
    """The offset just past the `;` that ends the statement at *i*."""
    while i < stop:
        ch = text[i]
        if ch in "\"'":
            i = _skip_string(text, i)
            continue
        if ch == "{":
            i = _block_end(text, i)
            continue
        if ch == ";":
            return i + 1
        i += 1
    return None


_PACKAGE = re.compile(r"\bpackage\s+([A-Za-z_][\w.]*)\s*;")
_SERVICE = re.compile(r"\bservice\s+([A-Za-z_]\w*)\s*\{")
_TYPE = r"\(\s*(?:stream\s+)?\.?[A-Za-z_][\w.]*\s*\)"
_RPC = re.compile(r"rpc\s+([A-Za-z_]\w*)\s*%s\s*returns\s*%s\s*([;{])" % (_TYPE, _TYPE))
_OPTION = re.compile(r"option\b")


def derive_proto(root, proto_dir):
    """`grpc /<package>.<Service>/<Rpc>` for every rpc of every service in the
    .proto files under *proto_dir*."""
    endpoints = set()
    for path in sorted(
        source_tree.outside_left_out(root, list(Path(proto_dir).rglob("*.proto")))
    ):
        where = _rel(root, path)
        text = _strip_proto_comments(path.read_text(encoding="utf-8"))
        package = _PACKAGE.search(text)
        prefix = package.group(1) + "." if package else ""
        for service in _SERVICE.finditer(text):
            body_start = service.end()
            body_end = _block_end(text, service.end() - 1) - 1
            i = body_start
            while i < body_end:
                if text[i].isspace() or text[i] == ";":
                    i += 1
                    continue
                rpc = _RPC.match(text, i)
                if rpc:
                    endpoints.add(
                        "grpc /%s%s/%s" % (prefix, service.group(1), rpc.group(1))
                    )
                    i = rpc.end()
                    if rpc.group(2) == "{":
                        i = _block_end(text, i - 1)
                    continue
                if _OPTION.match(text, i):
                    end = _statement_end(text, i, body_end)
                    if end is not None:
                        i = end
                        continue
                raise GateError(
                    "%s:%d: service %s holds a statement that is neither `rpc` nor "
                    "`option`; the gate cannot derive its endpoints"
                    % (where, text.count("\n", 0, i) + 1, service.group(1))
                )
    return endpoints


def derive_endpoints(root, transport):
    """The endpoint ids *transport* serves, by its `e2e.sources` kind. A kind
    other than `none` that finds nothing is an error, not an empty set."""
    root = Path(root)
    e2e, transports = load_config(root)
    errors = source_errors(e2e, transports)
    if errors:
        raise GateError("\n".join(errors))
    apps = declared_apps(root, transports)
    if transport in apps:
        endpoints = derive_app(root, transport, apps[transport], e2e)
        if not endpoints:
            raise GateError(
                "%s: app %r (`e2e.apps.%s`) derived zero endpoints from %s; "
                "an app that serves nothing is not declared"
                % (_MANIFEST, transport, transport, apps[transport]["dir"])
            )
        return endpoints
    if transport not in e2e["sources"]:
        raise GateError("%s: `e2e.sources.%s` is missing" % (_MANIFEST, transport))
    kind = e2e["sources"][transport]
    directory = root / transports["available"][transport]
    if kind == "none":
        return set()
    if kind == "openapi":
        endpoints = derive_openapi(root, directory, e2e)
    elif kind == "mcp-stdio":
        endpoints = derive_mcp(root, directory, e2e)
    else:
        endpoints = derive_proto(root, directory)
    if not endpoints:
        raise GateError(
            "%s: transport %r (`e2e.sources.%s` = %r) derived zero endpoints from "
            "%s; a transport that serves nothing is declared `none`"
            % (_MANIFEST, transport, transport, kind, _rel(root, directory))
        )
    return endpoints


# -------------------------------------------------------------------- markers


def id_errors(endpoint, e2e, transports, apps=()):
    """Why *endpoint* is not a well-formed id of an available transport or of a
    declared app (*apps*: their names)."""
    match = _ID.match(endpoint)
    if not match:
        return ["`%s` is not `<transport> <endpoint>`" % endpoint]
    transport, body = match.groups()
    if transport in apps:
        kind = "openapi"
    elif transport not in (transports.get("available") or {}):
        return [
            "`%s` names transport %r, which is not in `transports.available` "
            "and is no app in `e2e.apps`" % (endpoint, transport)
        ]
    else:
        kind = (e2e.get("sources") or {}).get(transport)
    pattern = _ID_BODY.get(kind)
    if pattern is None or not pattern.match(body):
        return [
            "`%s` is not an id the %r source (%s) derives" % (endpoint, transport, kind)
        ]
    return []


def _skipped_directory(root, path, rule):
    """The first ancestor pytest skips, or None when every ancestor is entered."""
    for parent in path.relative_to(root).parents:
        if parent == Path("."):
            break
        rel = parent.as_posix()
        if not dir_recursed(str(root / parent), rel, rule[3]):
            return rel
    return None


def scan_markers(
    root: Path, rule: CollectionRule
) -> tuple[dict[str, list[str]], list[str]]:
    """(named, errors): every `pytest.mark.<marker>("<id>")` under tests/ that
    applies to a test *rule* collects, as {id: [path:line, ...]}, and every
    marker the gate cannot read or that applies to no collected, running test.
    File patterns and source-visible nonrunning tests use the shared reader.
    Unreadable files below skipped directories warn with their path and reason;
    failures reading collected files propagate."""
    root = Path(root)
    e2e, transports = load_config(root)
    apps = declared_apps(root, transports)
    marker = _expect(e2e.get("marker"), str, "e2e.marker")
    scenario_dir = _expect(e2e.get("scenario_dir"), str, "e2e.scenario_dir").rstrip("/")
    named: dict[str, list[str]] = {}
    errors: list[str] = []
    for path in _py_files(root, root / _TESTS_DIR):
        rel = _rel(root, path)
        skipped = _skipped_directory(root, path, rule)
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, UnicodeError, SyntaxError, ValueError) as exc:
            if skipped is None:
                raise
            # These files cannot contribute coverage, but hiding a failed read
            # would make the explanation look complete when it is not.
            warnings.warn(
                "%s: unreadable (%s: %s); below %s, a directory pytest skips"
                % (rel, type(exc).__name__, exc, skipped),
                UserWarning,
                stacklevel=2,
            )
            continue
        called = set()
        applies = marked_tests(tree, marker, rule)
        nonrunning = nonrunning_tests(tree, rule)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _is_marker(node.func, marker):
                called.add(id(node.func))
                where = "%s:%d" % (rel, node.lineno)
                if skipped is not None:
                    errors.append(
                        "%s: an `%s` marker below %s, a directory pytest skips, "
                        "names nothing" % (where, marker, skipped)
                    )
                    continue
                if not rel.startswith(scenario_dir + "/"):
                    errors.append(
                        "%s: an `%s` marker outside %s (`e2e.scenario_dir`)"
                        % (where, marker, scenario_dir)
                    )
                    continue
                if not file_collected(rel, rule[2]):
                    errors.append(
                        "%s: an `%s` marker in a file `python_files` %s excludes "
                        "names nothing" % (where, marker, list(rule[2]))
                    )
                    continue
                tests = applies.get(id(node), [])
                if not tests:
                    errors.append(
                        "%s: an `%s` marker that %s names nothing: attach it to a "
                        "collectible test definition (`python_functions` %s, "
                        "`python_classes` %s); see "
                        "docs/guides/limits-and-troubleshooting.md for source-reading limits"
                        % (where, marker, _UNATTACHED, list(rule[0]), list(rule[1]))
                    )
                    continue
                if not set(tests) - nonrunning:
                    errors.append(
                        "%s: an `%s` marker applies only to tests that cannot run "
                        "(source-visible skip or xfail with run=False): put it "
                        "on a running scenario" % (where, marker)
                    )
                    continue
                args = node.args
                if (
                    len(args) != 1
                    or node.keywords
                    or not isinstance(args[0], ast.Constant)
                    or not isinstance(args[0].value, str)
                ):
                    errors.append(
                        "%s: `%s` takes exactly one string literal, the endpoint id"
                        % (where, marker)
                    )
                    continue
                problems = id_errors(args[0].value, e2e, transports, apps)
                if problems:
                    errors.extend("%s: %s" % (where, p) for p in problems)
                    continue
                named.setdefault(args[0].value, []).append(where)
        errors.extend(
            "%s:%d: a bare `%s` marker names no endpoint" % (rel, node.lineno, marker)
            for node in ast.walk(tree)
            if _is_marker(node, marker) and id(node) not in called
        )
    return named, sorted(errors)


def named_endpoints(root, rule):
    """{id: [path:line, ...]}; a marker the gate cannot read is an error."""
    named, errors = scan_markers(root, rule)
    if errors:
        raise GateError("\n".join(errors))
    return named


# ------------------------------------------------------------------- findings


def _reason_ok(reason):
    return isinstance(reason, str) and bool(reason.strip())


def unnamed(endpoints, named, exempt):
    """Each endpoint no scenario names and no reasoned exemption covers."""
    return sorted(
        "unnamed endpoint `%s`: no e2e scenario names it and %s `%s` does not "
        "exempt it with a reason" % (e, _MANIFEST, EXEMPT_KEY)
        for e in endpoints
        if e not in named and not (e in exempt and _reason_ok(exempt[e]))
    )


def stale_findings(endpoints, named, exempt, transports, unjudged=()):
    """Markers and exemptions that name nothing served, and exemptions that are
    redundant or carry no reason. Ids of an *unjudged* transport (its deriver
    skipped) are not called stale: the gate does not know what it serves."""

    def judged(endpoint):
        return endpoint.split(" ", 1)[0] not in unjudged

    out = [
        "stale marker `%s` at %s: no enabled transport or declared app (%s) "
        "serves it" % (endpoint, ", ".join(named[endpoint]), ", ".join(transports))
        for endpoint in sorted(named)
        if endpoint not in endpoints and judged(endpoint)
    ]
    for endpoint in sorted(exempt):
        if endpoint not in endpoints and judged(endpoint):
            out.append(
                "stale exemption `%s` in %s `%s`: no enabled transport or "
                "declared app (%s) serves it"
                % (endpoint, _MANIFEST, EXEMPT_KEY, ", ".join(transports))
            )
        if endpoint in named:
            out.append(
                "redundant exemption `%s` in %s `%s`: a scenario names it at %s"
                % (endpoint, _MANIFEST, EXEMPT_KEY, ", ".join(named[endpoint]))
            )
        if not _reason_ok(exempt[endpoint]):
            out.append(
                "reasonless exemption `%s` in %s `%s`: it exempts nothing until it "
                "says why the endpoint has no scenario"
                % (endpoint, _MANIFEST, EXEMPT_KEY)
            )
    return out


def findings(endpoints, named, exempt, transports, unjudged=()):
    """Every finding, sorted: unnamed endpoints and stale, redundant or
    reasonless markers and exemptions."""
    return sorted(
        unnamed(endpoints, named, exempt)
        + stale_findings(endpoints, named, exempt, transports, unjudged)
    )


def _exempt(e2e):
    return _expect(e2e.get("exempt"), dict, EXEMPT_KEY)


@bounded_cache.bounded(str(_ROOT))
def _derived(root, transport):
    """(endpoints, skip reason or None): derivation is a child process per
    server, so each transport is derived once per session."""
    try:
        return frozenset(derive_endpoints(root, transport)), None
    except pytest.skip.Exception as exc:
        return frozenset(), str(exc)


def _all_derived(root):
    _e2e, transports = load_config(root)
    names = _judged(root, transports)
    endpoints, skipped = set(), {}
    for name in names:
        found, reason = _derived(str(root), name)
        if reason is not None:
            skipped[name] = reason
        endpoints |= found
    return endpoints, skipped, names


def _judged(root, transports):
    """The names whose endpoints the gate derives: each enabled transport, then
    each declared app."""
    return list(transports.get("enabled") or []) + sorted(
        declared_apps(root, transports)
    )


def _enabled():
    try:
        return _judged(_ROOT, load_config(_ROOT)[1])
    except GateError:  # noqa: DROP001 -- the placeholder names the missing block, so the parametrized test fails on it
        return ["<config/project.json has no e2e block>"]


# ---------------------------------------------------------------------- gates


@pytest.mark.parametrize("transport", _enabled())
def test_every_endpoint_of_an_enabled_transport_is_named_or_exempt(
    transport, collect_rule
):
    e2e, _transports = load_config(_ROOT)
    found, reason = _derived(str(_ROOT), transport)
    if reason is not None:
        pytest.skip(reason)
    if e2e["sources"].get(transport) == "none":
        # Declared to serve nothing of its own (an edge proxy): nothing to name.
        assert found == frozenset()
        return
    assert found, "%s derived no endpoints" % transport
    gaps = unnamed(found, named_endpoints(_ROOT, collect_rule), _exempt(e2e))
    assert not gaps, "\n".join(gaps)


def test_no_marker_or_exemption_names_an_endpoint_that_does_not_exist(collect_rule):
    e2e, _transports = load_config(_ROOT)
    endpoints, skipped, enabled = _all_derived(_ROOT)
    problems = stale_findings(
        endpoints,
        named_endpoints(_ROOT, collect_rule),
        _exempt(e2e),
        enabled,
        tuple(skipped),
    )
    assert not problems, "\n".join(problems)
    if skipped:
        pytest.skip(
            "markers and exemptions of %s not judged stale: %s"
            % (", ".join(sorted(skipped)), "; ".join(skipped.values()))
        )


# ------------------------------------------------------ fault-injection twins


@pytest.fixture(scope="module")
def collect_rule(pytestconfig):
    """This session's test-collection rule, which a marker must sit under."""
    return full_rule(pytestconfig)


def _rest_endpoints():
    found, reason = _derived(str(_ROOT), "rest")
    if reason is not None:
        pytest.skip(reason)
    return set(found)


def _baseline(rule, endpoints=None, named=None, planted=None):
    """The findings over this tree, with *planted* exemptions added on top of
    the ones the project declares: a twin plants one fault, it does not wipe
    the project's own entries."""
    e2e, transports = load_config(_ROOT)
    endpoints = _all_derived(_ROOT)[0] if endpoints is None else endpoints
    named = named_endpoints(_ROOT, rule) if named is None else named
    exempt = dict(_exempt(e2e), **(planted or {}))
    return findings(endpoints, named, exempt, _judged(_ROOT, transports))


def _a_named_endpoint(endpoints, named):
    """One endpoint this tree serves and a scenario names, chosen from the tree
    rather than typed, so the twins hold in any project."""
    both = sorted(set(endpoints) & set(named))
    assert both, "no endpoint is both served and named -- zero items"
    return both[0]


def _write_config(root, mutate):
    data = json.loads((_ROOT / _MANIFEST).read_text(encoding="utf-8"))
    mutate(data)
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / _MANIFEST).write_text(json.dumps(data), encoding="utf-8")
    return root


def _shadow_root(tmp_path, copy):
    """A root that symlinks every top-level entry of the real one except the
    directory *copy* (a relative path), which it copies so a test can plant a
    fault in it without touching the tree."""
    shadow = tmp_path / "root"
    parts = Path(copy).parts
    here, real = shadow, _ROOT
    for depth, part in enumerate(parts):
        here.mkdir(parents=True, exist_ok=True)
        for entry in sorted(real.iterdir()):
            if entry.name in (part, ".git"):
                continue
            (here / entry.name).symlink_to(entry)
        here, real = here / part, real / part
        if depth == len(parts) - 1:
            shutil.copytree(
                str(real), str(here), ignore=shutil.ignore_patterns("__pycache__")
            )
    return shadow


def test_a_planted_route_with_no_scenario_is_exactly_one_more_finding(
    tmp_path, collect_rule
):
    rest = load_config(_ROOT)[1]["available"]["rest"]
    baseline = _baseline(collect_rule)
    shadow = _shadow_root(tmp_path, rest)
    with open(str(shadow / rest / "app.py"), "a", encoding="utf-8") as fh:
        fh.write(
            '\n\n@app.get("/__planted__")\ndef planted() -> dict:\n'
            '    return {"planted": True}\n'
        )
    planted = derive_endpoints(shadow, "rest")
    endpoints = (_all_derived(_ROOT)[0] - _rest_endpoints()) | planted
    after = _baseline(collect_rule, endpoints=endpoints)
    added = sorted(set(after) - set(baseline))
    assert len(after) == len(baseline) + 1, after
    assert len(added) == 1 and "`rest GET /__planted__`" in added[0], added


def test_a_stale_exemption_is_red(collect_rule):
    baseline = _baseline(collect_rule)
    after = _baseline(collect_rule, planted={"rest GET /no-such-route": "r"})
    added = sorted(set(after) - set(baseline))
    assert len(after) == len(baseline) + 1, after
    assert added[0].startswith("stale exemption `rest GET /no-such-route`"), added


def test_a_redundant_or_reasonless_exemption_is_red(collect_rule):
    endpoints = _rest_endpoints() | _all_derived(_ROOT)[0]
    named = named_endpoints(_ROOT, collect_rule)
    baseline = _baseline(collect_rule, endpoints=endpoints, named=named)

    target = _a_named_endpoint(endpoints, named)

    redundant = _baseline(
        collect_rule, endpoints=endpoints, named=named, planted={target: "r"}
    )
    added = sorted(set(redundant) - set(baseline))
    assert len(redundant) == len(baseline) + 1, redundant
    assert added[0].startswith("redundant exemption `%s`" % target), added

    without = {k: v for k, v in named.items() if k != target}
    base_without = _baseline(collect_rule, endpoints=endpoints, named=without)
    reasonless = _baseline(
        collect_rule, endpoints=endpoints, named=without, planted={target: " "}
    )
    added = sorted(set(reasonless) - set(base_without))
    assert len(reasonless) == len(base_without) + 1, reasonless
    assert added[0].startswith("reasonless exemption `%s`" % target), added


def _copy_scenarios(tmp_path):
    """A root with the real config and a copy of the scenario dir only."""
    e2e, _transports = load_config(_ROOT)
    root = _write_config(tmp_path / "root", lambda data: None)
    shutil.copytree(
        str(_ROOT / e2e["scenario_dir"]),
        str(root / e2e["scenario_dir"]),
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    return root, root / e2e["scenario_dir"]


def test_a_marker_naming_no_endpoint_is_red(tmp_path, collect_rule):
    root, scenarios = _copy_scenarios(tmp_path)
    (scenarios / "test_gone.py").write_text(
        "import pytest\n\n\n@pytest.mark.endpoint('rest GET /gone')\n"
        "def test_gone():\n    pass\n",
        encoding="utf-8",
    )
    baseline = _baseline(collect_rule)
    after = _baseline(collect_rule, named=named_endpoints(root, collect_rule))
    added = sorted(set(after) - set(baseline))
    assert len(after) == len(baseline) + 1, after
    assert added[0].startswith(
        "stale marker `rest GET /gone` at tests/e2e/test_gone.py:4"
    )


@pytest.mark.parametrize(
    "where, source, expected",
    [
        (
            "tests/e2e/test_x.py",
            "ID = 'rest GET /health'\n@pytest.mark.endpoint(ID)\n",
            "one string literal",
        ),
        (
            "tests/e2e/test_x.py",
            "N = 'health'\n@pytest.mark.endpoint(f'rest GET /{N}')\n",
            "one string literal",
        ),
        (
            "tests/integration/test_x.py",
            "@pytest.mark.endpoint('rest GET /health')\n",
            "outside tests/e2e",
        ),
        (
            "tests/e2e/test_x.py",
            "@pytest.mark.endpoint('soap X')\n",
            "not in `transports.available`",
        ),
        (
            "tests/e2e/test_x.py",
            "@pytest.mark.endpoint('rest get /health')\n",
            "not an id",
        ),
        (
            "tests/e2e/test_x.py",
            "@pytest.mark.endpoint('rest GET /health ')\n",
            "is not `<transport> <endpoint>`",
        ),
        (
            "tests/e2e/test_x.py",
            "pytestmark = pytest.mark.endpoint\n",
            "bare `endpoint`",
        ),
    ],
    ids=[
        "name-arg",
        "f-string",
        "outside-scenario-dir",
        "unknown-transport",
        "lower-case-method",
        "trailing-space",
        "bare-marker",
    ],
)
def test_a_marker_the_gate_cannot_read_is_red(
    tmp_path, where, source, expected, collect_rule
):
    root, _scenarios = _copy_scenarios(tmp_path)
    target = root / where
    target.parent.mkdir(parents=True, exist_ok=True)
    body = "import pytest\n\n" + source + "def test_x():\n    pass\n"
    target.write_text(body, encoding="utf-8")
    line = source.count("\n")  # the marker sits on the source's last line
    _named, errors = scan_markers(root, collect_rule)
    assert len(errors) == 1, errors
    assert errors[0].startswith("%s:%d: " % (where, line + 2)), errors
    assert expected in errors[0], errors
    with pytest.raises(GateError, match=re.escape(where)):
        named_endpoints(root, collect_rule)


@pytest.mark.parametrize(
    "fault",
    [
        "\n@app.websocket('/ws')\nasync def ws(socket):\n    pass\n",
        "\napp.mount('/static', app)\n",
        "\n@app.get('/h', include_in_schema=False)\ndef hidden() -> dict:\n    return {}\n",
        "\nFLAG = True\n@app.get('/h', include_in_schema=FLAG)\ndef hidden() -> dict:\n    return {}\n",
    ],
    ids=["websocket", "mount", "hidden-literal", "hidden-name"],
)
def test_a_route_form_the_gate_cannot_derive_is_red(tmp_path, fault):
    rest = load_config(_ROOT)[1]["available"]["rest"]
    copy = tmp_path / "rest"
    shutil.copytree(
        str(_ROOT / rest), str(copy), ignore=shutil.ignore_patterns("__pycache__")
    )
    assert route_form_errors(tmp_path, copy) == []
    app = copy / "app.py"
    before = app.read_text(encoding="utf-8")
    app.write_text(before + fault, encoding="utf-8")
    errors = route_form_errors(tmp_path, copy)
    assert len(errors) == 1, errors
    assert "route form the gate cannot derive" in errors[0], errors
    match = re.match(r"^rest/app\.py:(\d+): ", errors[0])
    assert match, errors
    planted_line = (
        before.count("\n")
        + next(n for n, text in enumerate(fault.split("\n")) if "app." in text)
        + 1
    )
    assert int(match.group(1)) == planted_line, (errors, planted_line)


@pytest.mark.parametrize(
    "source, line",
    [
        ("_UNUSED = pytest.mark.endpoint('rest GET /health')\n", 3),
        (
            "if False:\n    @pytest.mark.endpoint('rest GET /health')\n"
            "    def test_never():\n        pass\n",
            4,
        ),
        ("@pytest.mark.endpoint('rest GET /health')\ndef helper():\n    pass\n", 3),
        (
            "@pytest.mark.endpoint('rest GET /health')\nclass Helper:\n"
            "    def test_x(self):\n        pass\n",
            3,
        ),
        (
            "def test_outer():\n    @pytest.mark.endpoint('rest GET /health')\n"
            "    def test_inner():\n        pass\n",
            4,
        ),
        (
            "@pytest.mark.parametrize('x', [pytest.param(1, "
            "marks=pytest.mark.endpoint('rest GET /health'))])\n"
            "def test_x(x):\n    pass\n",
            3,
        ),
    ],
    ids=[
        "unused-variable",
        "if-false",
        "helper-function",
        "helper-class",
        "nested-function",
        "param-marks",
    ],
)
def test_a_marker_attached_to_no_collected_test_is_red(
    tmp_path, collect_rule, source, line
):
    root, scenarios = _copy_scenarios(tmp_path)
    (scenarios / "test_x.py").write_text("import pytest\n\n" + source, encoding="utf-8")
    named, errors = scan_markers(root, collect_rule)
    assert len(errors) == 1, errors
    assert errors[0].startswith("tests/e2e/test_x.py:%d: " % line), errors
    assert _UNATTACHED in errors[0], errors
    assert not [w for ws in named.values() for w in ws if "test_x.py" in w], named


def test_a_marker_on_a_collected_test_names_its_endpoint(tmp_path, collect_rule):
    root, scenarios = _copy_scenarios(tmp_path)
    (scenarios / "test_x.py").write_text(
        "import pytest\n\n"
        "pytestmark = [pytest.mark.e2e, pytest.mark.endpoint('rest GET /a')]\n\n\n"
        "@pytest.mark.endpoint('rest GET /b')\n"
        "class TestThings:\n"
        "    pytestmark = pytest.mark.endpoint('rest GET /c')\n\n"
        "    @pytest.mark.endpoint('rest GET /d')\n"
        "    def test_one(self):\n        pass\n\n\n"
        "@pytest.mark.endpoint('rest GET /e')\n"
        "async def test_two():\n    pass\n",
        encoding="utf-8",
    )
    named, errors = scan_markers(root, collect_rule)
    assert errors == [], errors
    mine = {
        e: ws for e, ws in named.items() if any("tests/e2e/test_x.py" in w for w in ws)
    }
    assert sorted(mine) == ["rest GET /%s" % c for c in "abcde"], named


@pytest.mark.parametrize(
    "source, credited",
    [
        ("pytestmark = pytest.mark.endpoint('rest GET /sample')\n", False),
        (
            "@pytest.mark.endpoint('rest GET /sample')\n"
            "class TestEmpty:\n    def helper(self): pass\n",
            False,
        ),
        (
            "class TestEmpty:\n"
            "    pytestmark = pytest.mark.endpoint('rest GET /sample')\n",
            False,
        ),
        (
            "pytestmark: object = pytest.mark.endpoint('rest GET /sample')\n"
            "def test_one(): pass\n",
            True,
        ),
        (
            "class TestBox:\n"
            "    pytestmark: object = pytest.mark.endpoint('rest GET /sample')\n"
            "    def test_one(self): pass\n",
            True,
        ),
    ],
    ids=[
        "empty-module",
        "empty-class",
        "empty-class-mark",
        "annotated-module",
        "annotated-class",
    ],
)
def test_endpoint_scope_requires_a_collected_test(
    tmp_path: Path, collect_rule: CollectionRule, source: str, *, credited: bool
) -> None:
    root = _write_config(tmp_path, lambda data: None)
    target = root / "tests/e2e/test_scope.py"
    target.parent.mkdir(parents=True)
    target.write_text("import pytest\n" + source, encoding="utf-8")
    named, errors = scan_markers(root, collect_rule)
    if credited:
        assert named == {
            "rest GET /sample": [
                "tests/e2e/test_scope.py:2"
                if source.startswith("pytestmark")
                else "tests/e2e/test_scope.py:3"
            ]
        }
        assert errors == []
    else:
        assert named == {}
        assert len(errors) == 1 and _UNATTACHED in errors[0], errors


@pytest.mark.parametrize(
    "source",
    [
        "class Base:\n    def test_one(self): pass\n"
        "@pytest.mark.skip\nclass TestChild(Base): pass\n",
        "class Base:\n    @pytest.mark.skip\n    def test_one(self): pass\n"
        "class TestChild(Base): pass\n",
        "pytestmark = [pytest.mark.endpoint('rest GET /sample'), pytest.mark.skip]\n"
        "class Base:\n    def test_one(self): pass\nclass TestChild(Base): pass\n",
        "pytest.skip('off', allow_module_level=True)\n"
        "class Base:\n    def test_one(self): pass\nclass TestChild(Base): pass\n",
        "@unittest.skip('off')\nclass TestChild(unittest.TestCase):\n"
        "    def test_one(self): pass\n",
        "class TestChild(unittest.TestCase): pass\n",
        "from helper import TestClient\n",
        "from helper import make\ntest_client = make()\n",
        "from helper import Base\nclass TestChild(Base): pass\n",
        "class First:\n    test_one = None\n"
        "class Second:\n    def test_one(self): pass\n"
        "class TestChild(First, Second): pass\n",
        "class Base:\n    __test__ = False\n    def test_one(self): pass\n"
        "class TestChild(Base):\n    def test_two(self): pass\n",
    ],
    ids=[
        "class-skip",
        "method-skip",
        "module-mark",
        "module-skip",
        "skipped-testcase",
        "empty-testcase",
        "imported-nontest",
        "assigned-nontest",
        "imported-base",
        "mro-shadow",
        "inherited-test-false",
    ],
)
def test_endpoint_scope_requires_proven_running_tests(tmp_path, collect_rule, source):
    root = _write_config(tmp_path, lambda data: None)
    target = root / "tests/e2e/test_scope.py"
    target.parent.mkdir(parents=True)
    target.write_text(
        "import pytest\nimport unittest\n"
        "pytestmark = pytest.mark.endpoint('rest GET /sample')\n" + source,
        encoding="utf-8",
    )
    named, errors = scan_markers(root, collect_rule)
    assert named == {}
    assert errors


@pytest.mark.parametrize("placement", ["decorator", "class", "module"])
def test_endpoint_scope_includes_inherited_tests(
    tmp_path: Path, collect_rule: CollectionRule, placement: str
) -> None:
    root = _write_config(tmp_path, lambda data: None)
    target = root / "tests/e2e/test_inherited.py"
    target.parent.mkdir(parents=True)
    source = "import pytest\nclass Base:\n    def test_one(self): pass\n"
    mark = "pytest.mark.endpoint('rest GET /sample')"
    if placement == "module":
        source += "pytestmark = %s\n" % mark
    if placement == "decorator":
        source += "@%s\n" % mark
    source += "class TestChild(Base):\n"
    source += "    pytestmark = %s\n" % mark if placement == "class" else "    pass\n"
    target.write_text(source, encoding="utf-8")
    named, errors = scan_markers(root, collect_rule)
    assert set(named) == {"rest GET /sample"}
    assert errors == []


@pytest.mark.parametrize(
    "location, files, norecurse, venv, credited, explanation",
    [
        ("helpers.py", ("test_*.py",), (), False, False, "python_files"),
        ("test_sample.py", ("case_*.py",), (), False, False, "python_files"),
        ("case_sample.py", ("case_*.py",), (), False, True, ""),
        ("test_sample.py", ("tests/e2e/*.py",), (), False, True, ""),
        ("scen.py", ("e2e/*.py",), (), False, True, ""),
        (
            "omitted/test_sample.py",
            ("*.py",),
            ("omitted",),
            False,
            False,
            "pytest skips",
        ),
        ("environment/test_sample.py", ("*.py",), (), True, False, "pytest skips"),
    ],
    ids=[
        "helper-file",
        "renamed-files-excluded",
        "renamed-files-collected",
        "path-pattern",
        "suffix-path-pattern",
        "norecursedirs",
        "virtualenv",
    ],
)
def test_endpoint_files_follow_pytest_collection(
    *,
    tmp_path: Path,
    collect_rule: CollectionRule,
    location: str,
    files: tuple[str, ...],
    norecurse: tuple[str, ...],
    venv: bool,
    credited: bool,
    explanation: str,
) -> None:
    root = _write_config(tmp_path, lambda data: None)
    target = root / "tests/e2e" / location
    target.parent.mkdir(parents=True)
    if venv:
        (target.parent / "pyvenv.cfg").write_text("", encoding="utf-8")
    target.write_text(
        "import pytest\n@pytest.mark.endpoint('rest GET /sample')\n"
        "def test_one(): pass\n",
        encoding="utf-8",
    )
    rule = collect_rule._replace(files=files, norecurse=norecurse)
    named, errors = scan_markers(root, rule)
    if credited:
        assert named == {"rest GET /sample": ["tests/e2e/%s:2" % location]}
        assert errors == []
    else:
        assert named == {}
        assert len(errors) == 1 and explanation in errors[0], errors


@pytest.mark.parametrize(
    "source, credited",
    [
        ("@pytest.mark.skip\ndef test_one(): pass\n", False),
        ("@pytest.mark.skip(reason='off')\ndef test_one(): pass\n", False),
        ("@pytest.mark.xfail(run=False)\ndef test_one(): pass\n", False),
        ("pytestmark = pytest.mark.skip\ndef test_one(): pass\n", False),
        ("@pytest.mark.skip\nclass TestBox:\n    def test_one(self): pass\n", False),
        (
            "@pytest.mark.skip\nclass Base: pass\nclass TestBox(Base):\n    def test_one(self): pass\n",
            False,
        ),
        ("pytest.skip('off', allow_module_level=True)\ndef test_one(): pass\n", False),
        ("@pytest.mark.parametrize('x', [])\ndef test_one(x): pass\n", False),
        (
            "@pytest.mark.parametrize('x', [pytest.param(1, marks=pytest.mark.skip)])\ndef test_one(x): pass\n",
            False,
        ),
        ("@pytest.mark.skip\ndef test_off(): pass\ndef test_live(): pass\n", True),
        ("@pytest.mark.xfail\ndef test_one(): pass\n", True),
        (
            "@pytest.mark.xfail(False, run=False, reason='live')\ndef test_one(): pass\n",
            True,
        ),
        (
            "pytestmark = pytest.mark.xfail(run=False)\n@pytest.mark.xfail\ndef test_one(): pass\n",
            True,
        ),
        (
            "@pytest.mark.parametrize('x', [pytest.param(1, marks=pytest.mark.skip), 2])\ndef test_one(x): pass\n",
            True,
        ),
    ],
    ids=[
        "bare-skip",
        "skip-call",
        "xfail-false-run",
        "module-skip",
        "class-skip",
        "base-skip",
        "module-level-skip",
        "empty-parameters",
        "skipped-parameters",
        "live-sibling",
        "running-xfail",
        "false-xfail",
        "closest-xfail",
        "live-parameter",
    ],
)
def test_endpoint_markers_require_a_source_visible_running_test(
    tmp_path: Path, collect_rule: CollectionRule, source: str, *, credited: bool
) -> None:
    root = _write_config(tmp_path, lambda data: None)
    target = root / "tests/e2e/test_running.py"
    target.parent.mkdir(parents=True)
    module_skip = ""
    if source.startswith("pytest.skip("):
        module_skip, source = source.split("\n", 1)
        module_skip += "\n"
    target.write_text(
        "import pytest\n" + module_skip + "@pytest.mark.endpoint('rest GET /sample')\n"
        "class TestScenario:\n"
        + "".join("    " + line + "\n" for line in source.splitlines()),
        encoding="utf-8",
    )
    named, errors = scan_markers(root, collect_rule)
    if credited:
        assert named == {"rest GET /sample": ["tests/e2e/test_running.py:2"]}
        assert errors == []
    else:
        assert named == {}
        assert len(errors) == 1 and "cannot run" in errors[0], errors


_ELSEWHERE = "elsewhere_routes"


@pytest.mark.parametrize(
    "fault, elsewhere, served",
    [
        (
            "\nfrom starlette.responses import PlainTextResponse\n"
            "from starlette.routing import Route\n"
            "app.router.routes.append(Route('/__raw__', lambda r: "
            "PlainTextResponse('x')))\n",
            None,
            "/__raw__",
        ),
        (
            "\n@app.get('/__hidden__', **{'include_in_schema': False})\n"
            "def hidden() -> dict:\n    return {}\n",
            None,
            "/__hidden__",
        ),
        (
            "\nfrom %s import router as _elsewhere\napp.include_router(_elsewhere)\n"
            % _ELSEWHERE,
            "from fastapi import APIRouter\nrouter = APIRouter()\n"
            "@router.get('/__elsewhere__', include_in_schema=False)\n"
            "def hidden() -> dict:\n    return {}\n",
            "/__elsewhere__",
        ),
        (
            "\nfrom %s import install\ninstall(app)\n" % _ELSEWHERE,
            "from fastapi import APIRouter\nrouter = APIRouter()\n"
            "@router.get('/__hidden_router__')\n"
            "def shown() -> dict:\n    return {}\n"
            "def install(app):\n"
            "    app.include_router(router, include_in_schema=False)\n",
            "/__hidden_router__",
        ),
    ],
    ids=["starlette-route", "kwargs-hidden", "imported-hidden", "router-hidden"],
)
def test_a_served_route_the_openapi_document_does_not_list_is_red(
    tmp_path, fault, elsewhere, served
):
    # Each fault is invisible to the syntax pass over the REST directory: the
    # route form is not a call it knows, or it lives in a module outside the
    # directory. The walk over the app the server loads still sees it.
    optional_deps.importorskip("fastapi", extra="transport")
    rest = load_config(_ROOT)[1]["available"]["rest"]
    shadow = _shadow_root(tmp_path, rest)
    if elsewhere is not None:
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / ("%s.py" % _ELSEWHERE)).write_text(elsewhere, encoding="utf-8")
        fault = "\nimport sys\nsys.path.insert(0, %r)\n%s" % (str(outside), fault)
    with open(str(shadow / rest / "app.py"), "a", encoding="utf-8") as fh:
        fh.write(fault)
    assert route_form_errors(shadow, shadow / rest) == []
    with pytest.raises(GateError) as caught:
        derive_endpoints(shadow, "rest")
    message = str(caught.value)
    assert "`%s`" % served in message, message
    assert message.count("\n") == 0, message  # exactly one finding


def test_an_unknown_source_or_undeclared_transport_is_red(tmp_path):
    def sources(mutate):
        def apply(data):
            mutate(data["e2e"]["sources"])

        return apply

    root = _write_config(tmp_path / "a", sources(lambda s: s.update(rest="graphql")))
    with pytest.raises(GateError, match=re.escape("`e2e.sources.rest` is 'graphql'")):
        derive_endpoints(root, "rest")

    root = _write_config(tmp_path / "b", sources(lambda s: s.pop("mcp")))
    with pytest.raises(GateError, match=re.escape("`e2e.sources.mcp` is missing")):
        derive_endpoints(root, "rest")

    root = _write_config(tmp_path / "c", sources(lambda s: s.update(soap="none")))
    with pytest.raises(
        GateError, match=re.escape("`e2e.sources.soap` names a transport")
    ):
        derive_endpoints(root, "mcp")

    def empty_grpc(data):
        # Declared here, so the twin holds in a project that did not choose grpc.
        data["transports"]["available"]["grpc"] = "empty_grpc"
        data["e2e"]["sources"]["grpc"] = "proto"

    root = _write_config(tmp_path / "d", empty_grpc)
    (root / "empty_grpc").mkdir()
    with pytest.raises(GateError, match="derived zero endpoints"):
        derive_endpoints(root, "grpc")

    def empty_mcp(data):
        data["transports"]["available"]["mcp"] = "empty_mcp"

    root = _write_config(tmp_path / "e", empty_mcp)
    (root / "empty_mcp").mkdir()
    (root / "empty_mcp" / "library.py").write_text("X = 1\n", encoding="utf-8")
    with pytest.raises(GateError, match="derived zero endpoints"):
        derive_endpoints(root, "mcp")


def _rpc_names(root, proto_dir):
    """Every `rpc <Name>` token in the .proto files under *proto_dir*, read
    with a plain pattern independent of the parser (comments not stripped, so
    it may only over-count)."""
    names = set()
    for path in sorted(
        source_tree.outside_left_out(root, list(Path(proto_dir).rglob("*.proto")))
    ):
        names.update(re.findall(r"\brpc\s+(\w+)", path.read_text(encoding="utf-8")))
    return names


def test_proto_derivation_reads_the_shipped_service_and_rejects_unknown_statements(
    tmp_path,
):
    # Each shipped proto transport (none in a project that did not choose one):
    # every rpc it declares is derived, as a well-formed id. The synthetic
    # files below pin the parser itself.
    e2e, transports = load_config(_ROOT)
    for transport, kind in sorted(e2e["sources"].items()):
        if kind != "proto" or transport not in transports["available"]:
            continue
        proto_dir = _ROOT / transports["available"][transport]
        derived = derive_proto(_ROOT, proto_dir)
        assert derived, "%s derived no rpc" % transport
        assert not [e for d in derived for e in id_errors(d, e2e, transports)]
        assert {d.rsplit("/", 1)[1] for d in derived} <= _rpc_names(_ROOT, proto_dir)

    (tmp_path / "ok.proto").write_text(
        'syntax = "proto3";\n'
        "/* package not.this; */\n"
        "service A {\n"
        "  option deprecated = true;  // service B { rpc Ghost(X) returns (Y); }\n"
        "  rpc One(stream .x.Req) returns (stream Res) {\n"
        '    option (google.api.http) = { get: "/v1/{name}" };\n'
        "  }\n"
        "  ;\n"
        "  rpc Two(Req) returns (Res);\n"
        "}\n"
        "service B { rpc Three(Req) returns (Res); }\n",
        encoding="utf-8",
    )
    assert derive_proto(tmp_path, tmp_path) == {
        "grpc /A/One",
        "grpc /A/Two",
        "grpc /B/Three",
    }

    (tmp_path / "bad.proto").write_text(
        "package p;\nservice S {\n  rpc Ok(A) returns (B);\n  stream Foo;\n}\n",
        encoding="utf-8",
    )
    with pytest.raises(GateError, match=re.escape("bad.proto:4: service S")):
        derive_proto(tmp_path, tmp_path)


def test_mcp_derivation_asks_each_server_over_stdio_and_times_out_closed(tmp_path):
    e2e, transports = load_config(_ROOT)
    mcp_dir = _ROOT / transports["available"]["mcp"]
    derived = derive_mcp(_ROOT, mcp_dir, e2e)
    assert not [e for d in derived for e in id_errors(d, e2e, transports)]
    # Each server is asked: one serverInfo name per __main__-guarded script.
    servers = {d.split(" ", 1)[1].split("/", 1)[0] for d in derived}
    assert len(servers) == len(_mcp_servers(mcp_dir)) > 0, (servers, derived)

    root = _write_config(tmp_path / "root", lambda data: None)
    servers = tmp_path / "servers"
    servers.mkdir()
    (servers / "hang.py").write_text(
        "import os, sys, time\n"
        "if __name__ == '__main__':\n"
        "    open(sys.argv[0] + '.pid', 'w').write(str(os.getpid()))\n"
        "    time.sleep(120)\n",
        encoding="utf-8",
    )
    with pytest.raises(GateError, match=re.escape("e2e.list_timeout_s")):
        derive_mcp(root, servers, dict(e2e, list_timeout_s=1))
    pid = int((servers / "hang.py.pid").read_text(encoding="utf-8"))
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)  # killed with its group, and reaped

    (servers / "hang.py").unlink()
    (servers / "noisy.py").write_text(
        "if __name__ == '__main__':\n    print('starting up')\n", encoding="utf-8"
    )
    with pytest.raises(GateError, match="not JSON-RPC"):
        derive_mcp(root, servers, e2e)


@pytest.mark.parametrize(
    "content, reason",
    [(b"\xff\n", "UnicodeDecodeError"), (b"def broken(:\n", "SyntaxError")],
    ids=["non-utf8", "syntax-error"],
)
def test_an_unreadable_file_below_a_skipped_directory_is_explained(
    tmp_path, pytestconfig, content, reason
):
    root, scenarios = _copy_scenarios(tmp_path)
    rule = full_rule(pytestconfig)._replace(norecurse=("aaa_skipped",))
    skipped = scenarios / "aaa_skipped" / "nested"
    skipped.mkdir(parents=True)
    bad = skipped / "test_bad.py"
    bad.write_bytes(content)
    source = (
        "import pytest\n@pytest.mark.endpoint('rest GET /__skipped__')\n"
        "def test_one(): pass\n"
    )
    (skipped / "test_good.py").write_text(source, encoding="utf-8")
    (scenarios / "test_readable.py").write_text(
        source.replace("/__skipped__", "/__collected__"), encoding="utf-8"
    )
    assert len(list(skipped.glob("*.py"))) == 2
    with pytest.warns(UserWarning, match="unreadable") as explanation:
        named, errors = scan_markers(root, rule)
    assert len(explanation) == 1
    message = str(explanation[0].message)
    assert bad.relative_to(root).as_posix() in message, message
    assert reason in message, message
    assert "pytest skips" in message, message
    assert len(named["rest GET /__collected__"]) == 1, named
    assert "rest GET /__skipped__" not in named, named
    assert len(errors) == 1, errors
    assert "aaa_skipped/nested/test_good.py:2" in errors[0], errors
    assert "pytest skips" in errors[0], errors

    (skipped / "test_good.py").unlink()
    with pytest.warns(UserWarning, match="unreadable"):
        covered = named_endpoints(root, rule)
    assert len(covered["rest GET /__collected__"]) == 1, covered
    collected = scenarios / "test_readable.py"
    collected.write_bytes(content)
    with (
        pytest.warns(UserWarning, match="unreadable"),
        pytest.raises((UnicodeDecodeError, SyntaxError)) as caught,
    ):
        scan_markers(root, rule)
    assert type(caught.value).__name__ == reason


# ------------------------------------------------------------- declared apps

_APP_FASTAPI = (
    "from fastapi import FastAPI\n\n"
    "app = FastAPI()\n\n\n"
    "@app.get('/one')\ndef one() -> dict:\n    return {}\n\n\n"
    "@app.post('/two')\ndef two() -> dict:\n    return {}\n"
)
_APP_FACTORY = (
    "from fastapi import FastAPI\n\n\n"
    "def build():\n    made = FastAPI()\n\n"
    "    @made.get('/built')\n    def built() -> dict:\n        return {}\n\n"
    "    return made\n"
)
_ENTRY = {
    "dir": "second",
    "app": "app:app",
    "factory": False,
    "kind": "fastapi-openapi",
}


def _app_root(tmp_path, apps, files, enabled=()):
    """A scratch project root: the real manifest with `e2e.apps` set to *apps*
    and the transports narrowed to *enabled*, so only the declared apps derive,
    plus *files* (relative path: text)."""

    def mutate(data):
        data["e2e"]["apps"] = apps
        data["transports"]["enabled"] = list(enabled)

    root = _write_config(tmp_path / "root", mutate)
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


@pytest.mark.parametrize("startup", ["event", "lifespan"])
@pytest.mark.parametrize("registration", ["direct", "router"])
def test_a_route_registered_at_startup_without_a_scenario_is_reported(
    tmp_path, startup, registration
):
    optional_deps.importorskip("fastapi", extra="transport")
    source = (
        "from contextlib import asynccontextmanager\n"
        "from fastapi import FastAPI, APIRouter\n\n"
        "def late() -> dict:\n    return {}\n\n"
        "router = APIRouter()\nrouter.add_api_route('/late', late)\n\n"
    )
    register = (
        "app.add_api_route('/late', late)"
        if registration == "direct"
        else "app.include_router(router)"
    )
    if startup == "event":
        source += (
            "app = FastAPI()\n@app.on_event('startup')\n"
            "async def start():\n    %s\n" % register
        )
    else:
        source += (
            "@asynccontextmanager\nasync def lifespan(app):\n"
            "    %s\n    yield\n\napp = FastAPI(lifespan=lifespan)\n" % register
        )
    source += "\n@app.get('/early')\ndef early() -> dict:\n    return {}\n"
    root = _app_root(tmp_path, {"second": _ENTRY}, {"second/app.py": source})
    endpoints = derive_endpoints(root, "second")
    assert endpoints == {"second GET /early", "second GET /late"}
    got = findings(
        endpoints, {"second GET /early": ["test_early.py:1"]}, {}, {"second"}
    )
    assert len(got) == 1 and "`second GET /late`" in got[0], got


@pytest.mark.parametrize("startup", ["event", "lifespan"])
def test_a_declared_app_whose_lifespan_fails_is_red(tmp_path, startup):
    optional_deps.importorskip("fastapi", extra="transport")
    source = _APP_FASTAPI
    if startup == "event":
        source += (
            "\n@app.on_event('startup')\nasync def start():\n"
            "    raise RuntimeError('startup refused')\n"
        )
    else:
        source += (
            "\nfrom contextlib import asynccontextmanager\n"
            "@asynccontextmanager\nasync def lifespan(app):\n"
            "    raise RuntimeError('startup refused')\n    yield\n"
            "app.router.lifespan_context = lifespan\n"
        )
    root = _app_root(tmp_path, {"second": _ENTRY}, {"second/app.py": source})
    with pytest.raises(GateError, match="(?s)second.*startup refused"):
        derive_endpoints(root, "second")


@pytest.mark.parametrize("path", ["/files/{name:path}", "/items/{id:int}"])
@pytest.mark.parametrize("included", [False, True])
def test_converter_routes_match_their_openapi_paths(tmp_path, path, included):
    optional_deps.importorskip("fastapi", extra="transport")
    source = (
        "from fastapi import FastAPI, APIRouter\napp = FastAPI()\n"
        "router = APIRouter()\n"
        "@%s.get(%r)\ndef item() -> dict:\n    return {}\n"
        % ("router" if included else "app", path)
    )
    if included:
        source += "app.include_router(router, prefix='/v1')\n"
    root = _app_root(tmp_path, {"second": _ENTRY}, {"second/app.py": source})
    expected = "/files/{name}" if "name" in path else "/items/{id}"
    assert derive_endpoints(root, "second") == {
        "second GET " + ("/v1" if included else "") + expected
    }


def test_a_declared_apps_routes_are_derived_under_its_own_name(tmp_path):
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(
        tmp_path,
        {
            "second": _ENTRY,
            "third": dict(_ENTRY, dir="third", app="app:build", factory=True),
        },
        {"second/app.py": _APP_FASTAPI, "third/app.py": _APP_FACTORY},
    )
    endpoints, skipped, names = _all_derived(root)
    assert endpoints == {
        "second GET /one",
        "second POST /two",
        "third GET /built",
    }, endpoints
    assert not skipped and names == ["second", "third"], (skipped, names)


def test_a_declared_apps_route_with_no_scenario_is_exactly_one_finding(
    tmp_path, collect_rule
):
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(
        tmp_path,
        {"second": _ENTRY},
        {
            "second/app.py": _APP_FASTAPI,
            "tests/e2e/test_second.py": "import pytest\n\n\n"
            "@pytest.mark.endpoint('second GET /one')\n"
            "def test_one():\n    pass\n",
        },
    )
    endpoints, _skipped, names = _all_derived(root)
    named = named_endpoints(root, collect_rule)
    assert sorted(named) == ["second GET /one"], named
    got = findings(endpoints, named, {}, names)
    assert len(got) == 1 and "`second POST /two`" in got[0], got


@pytest.mark.parametrize(
    "apps, files, message",
    [
        ({"rest": _ENTRY}, {"second/app.py": _APP_FASTAPI}, "names a transport"),
        ({"two words": _ENTRY}, {"second/app.py": _APP_FASTAPI}, "no whitespace"),
        (
            {"second": dict(_ENTRY, extra=1)},
            {"second/app.py": _APP_FASTAPI},
            "`e2e.apps.second.extra`",
        ),
        (
            {"second": dict(_ENTRY, factory="no")},
            {"second/app.py": _APP_FASTAPI},
            "`e2e.apps.second.factory` must be a boolean",
        ),
        (
            {"second": dict(_ENTRY, app="app")},
            {"second/app.py": _APP_FASTAPI},
            "`e2e.apps.second.app` must be `module:attribute`",
        ),
        ({"second": dict(_ENTRY, dir="/abs")}, {}, "`e2e.apps.second.dir`"),
        (
            {"second": dict(_ENTRY, kind="flask")},
            {"second/app.py": _APP_FASTAPI},
            "`e2e.apps.second.kind` must be one of fastapi-openapi",
        ),
        (
            {"second": {k: v for k, v in _ENTRY.items() if k != "kind"}},
            {"second/app.py": _APP_FASTAPI},
            "`e2e.apps.second.kind` must be one of fastapi-openapi",
        ),
        ({"second": _ENTRY}, {}, "is not a directory"),
        (
            {"second": _ENTRY},
            {"second/app.py": "from fastapi import FastAPI\napp = FastAPI()\n"},
            "derived zero endpoints",
        ),
    ],
    ids=[
        "collides-with-a-transport",
        "name-with-a-space",
        "unknown-key",
        "factory-not-a-bool",
        "app-not-an-import-path",
        "kind-unknown",
        "kind-missing",
        "dir-not-relative",
        "dir-missing",
        "serves-nothing",
    ],
)
def test_a_declared_app_the_gate_cannot_judge_is_red(tmp_path, apps, files, message):
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(tmp_path, apps, files)
    with pytest.raises(GateError) as caught:
        derive_endpoints(root, next(iter(apps)))
    assert message in str(caught.value), str(caught.value)


@pytest.mark.parametrize(
    "fault, served",
    [
        (
            "\n\n@app.get('/h', include_in_schema=False)\ndef hidden() -> dict:\n"
            "    return {}\n",
            "second/app.py:",
        ),
        (
            "\nfrom starlette.responses import PlainTextResponse\n"
            "from starlette.routing import Route\n"
            "app.router.routes.append(Route('/__raw__', lambda r: "
            "PlainTextResponse('x')))\n",
            "`/__raw__`",
        ),
    ],
    ids=["hidden-by-keyword", "starlette-route"],
)
def test_a_route_a_declared_apps_document_cannot_list_is_red(tmp_path, fault, served):
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(
        tmp_path, {"second": _ENTRY}, {"second/app.py": _APP_FASTAPI + fault}
    )
    with pytest.raises(GateError) as caught:
        derive_endpoints(root, "second")
    assert served in str(caught.value), str(caught.value)


def test_every_app_kind_the_config_allows_has_one_deriver():
    # The vocabulary is closed in live_server; the gate's table of derivers is
    # keyed by the same words, so a kind cannot be allowed with no deriver.
    assert set(_APP_DERIVERS) == set(live_server.APP_KINDS), (
        sorted(_APP_DERIVERS),
        live_server.APP_KINDS,
    )


def test_a_dir_that_resolves_outside_the_project_is_red(tmp_path):
    # A relative spelling with no `..` can still lead out through a link: the
    # confinement is judged on the resolved path, not on how it is written.
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(tmp_path, {"second": _ENTRY}, {})
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "app.py").write_text(_APP_FASTAPI, encoding="utf-8")
    (root / "second").symlink_to(outside, target_is_directory=True)
    with pytest.raises(GateError) as caught:
        derive_endpoints(root, "second")
    message = str(caught.value)
    assert "`e2e.apps.second.dir`" in message, message
    assert "outside the project root" in message, message


def test_a_dir_that_is_a_link_inside_the_project_is_derived(tmp_path):
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(tmp_path, {"second": _ENTRY}, {"real/app.py": _APP_FASTAPI})
    (root / "second").symlink_to(root / "real", target_is_directory=True)
    assert derive_endpoints(root, "second") == {"second GET /one", "second POST /two"}


def test_an_app_module_named_like_an_imported_module_is_refused(tmp_path):
    # `json` is imported before the app is, so `import json` would hand back the
    # standard library's module and the gate would judge the wrong thing.
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(
        tmp_path,
        {"second": dict(_ENTRY, app="json:app")},
        {"second/json.py": _APP_FASTAPI},
    )
    with pytest.raises(GateError) as caught:
        derive_endpoints(root, "second")
    message = str(caught.value)
    assert "json" in message and "clashes" in message, message
    assert "second" in message, message


_APP_TRIMMED_DOCUMENT = (
    _APP_FASTAPI + "\n_made = app.openapi\n\n\ndef _trimmed() -> dict:\n"
    "    document = _made()\n    document['paths'].pop('/two')\n"
    "    return document\n\n\napp.openapi = _trimmed\n"
)
_APP_PADDED_DOCUMENT = (
    _APP_FASTAPI + "\n_made = app.openapi\n\n\ndef _padded() -> dict:\n"
    "    document = _made()\n    document['paths']['/ghost'] = {'get': {}}\n"
    "    return document\n\n\napp.openapi = _padded\n"
)


@pytest.mark.parametrize(
    "source, finding",
    [
        (_APP_TRIMMED_DOCUMENT, "route `POST /two` is served but the OpenAPI document"),
        (_APP_PADDED_DOCUMENT, "lists `GET /ghost` but the app serves no such route"),
    ],
    ids=["served-but-left-out-of-the-document", "listed-but-not-served"],
)
def test_a_served_route_and_its_document_that_disagree_are_red(
    tmp_path, source, finding
):
    # Derivation reads the app's own OpenAPI document, which an app may cache
    # or rewrite (the installed FastAPI drops its cache when a route is added,
    # so the plants rewrite the document), so what the walk saw served is
    # compared with what it lists.
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(tmp_path, {"second": _ENTRY}, {"second/app.py": source})
    with pytest.raises(GateError) as caught:
        derive_endpoints(root, "second")
    message = str(caught.value)
    assert finding in message, message
    assert message.count("\n") == 0, message  # exactly one finding


def test_the_rest_apps_document_that_leaves_out_a_served_route_is_red(tmp_path):
    optional_deps.importorskip("fastapi", extra="transport")
    rest = load_config(_ROOT)[1]["available"]["rest"]
    shadow = _shadow_root(tmp_path, rest)
    with open(str(shadow / rest / "app.py"), "a", encoding="utf-8") as fh:
        fh.write(
            "\n_made = app.openapi\n\n\ndef _trimmed() -> dict:\n"
            "    document = _made()\n    document['paths'].pop('/health')\n"
            "    return document\n\n\napp.openapi = _trimmed\n"
        )
    with pytest.raises(GateError) as caught:
        derive_endpoints(shadow, "rest")
    message = str(caught.value)
    assert "route `GET /health` is served but the OpenAPI document" in message, message


@pytest.fixture
def no_framework(monkeypatch):
    """A project that does not serve REST (so it owes no `transport` extra, and
    the dependency guard would skip) on a machine with no FastAPI."""
    monkeypatch.setitem(sys.modules, "fastapi", None)
    monkeypatch.setattr(optional_deps, "served_extras", lambda loaded=None: set())
    monkeypatch.delenv(optional_deps.ENV_VAR, raising=False)


def test_a_declared_app_whose_framework_is_missing_is_red_not_skipped(
    tmp_path, no_framework
):
    root = _app_root(tmp_path, {"second": _ENTRY}, {"second/app.py": _APP_FASTAPI})
    with pytest.raises(GateError) as caught:
        _all_derived(root)
    message = str(caught.value)
    assert "second" in message and "`fastapi` is not installed" in message, message
    assert "pip install" in message, message  # the fix


def test_a_declared_apps_missing_directory_is_red_when_the_framework_is_missing_too(
    tmp_path, no_framework
):
    root = _app_root(tmp_path, {"second": _ENTRY}, {})
    with pytest.raises(GateError) as caught:
        derive_endpoints(root, "second")
    assert "is not a directory" in str(caught.value), str(caught.value)


def test_a_declared_app_that_fails_to_import_is_red(tmp_path):
    optional_deps.importorskip("fastapi", extra="transport")
    root = _app_root(
        tmp_path, {"second": _ENTRY}, {"second/app.py": "raise RuntimeError('boom')\n"}
    )
    with pytest.raises(GateError) as caught:
        _all_derived(root)
    assert "boom" in str(caught.value), str(caught.value)


def test_a_marker_naming_an_undeclared_app_is_red(tmp_path, collect_rule):
    root = _app_root(
        tmp_path,
        {"second": _ENTRY},
        {
            "tests/e2e/test_x.py": "import pytest\n\n\n"
            "@pytest.mark.endpoint('other GET /one')\n"
            "def test_one():\n    pass\n",
        },
    )
    with pytest.raises(GateError) as caught:
        named_endpoints(root, collect_rule)
    assert "names transport 'other'" in str(caught.value), str(caught.value)


# --------------------------------------------- the framework's own docs routes

_OWN_DOCS_ROUTE = (
    "\nfrom starlette.responses import PlainTextResponse\n"
    "from starlette.routing import Route\n"
    "app.router.routes[:] = [\n"
    "    r for r in app.router.routes\n"
    "    if getattr(r, 'path', None) not in "
    "('/openapi.json', '/docs', '/docs/oauth2-redirect', '/redoc')\n"
    "]\n"
    "app.router.routes.append(Route('/docs', lambda r: PlainTextResponse('mine')))\n"
)


def test_a_project_route_at_a_docs_path_is_red_though_the_framework_serves_none(
    tmp_path,
):
    # `FastAPI(openapi_url=None)` serves no docs route yet keeps a default
    # `docs_url`, so the app's settings are not evidence a route at that path is
    # the framework's: the route's own endpoint is.
    optional_deps.importorskip("fastapi", extra="transport")
    rest = load_config(_ROOT)[1]["available"]["rest"]
    shadow = _shadow_root(tmp_path, rest)
    with open(str(shadow / rest / "app.py"), "a", encoding="utf-8") as fh:
        fh.write(_OWN_DOCS_ROUTE)
    assert route_form_errors(shadow, shadow / rest) == []
    with pytest.raises(GateError) as caught:
        derive_endpoints(shadow, "rest")
    message = str(caught.value)
    assert "route `/docs`" in message, message
    assert message.count("\n") == 0, message  # exactly one finding


@pytest.mark.parametrize(
    "source, credited",
    [
        ("@pytest.fixture\ndef test_client(): pass\n", False),
        ("@pytest.fixture()\ndef test_client(): pass\n", False),
        ("from pytest import fixture as f\n@f\ndef test_client(): pass\n", False),
        ("class TestC:\n    @property\n    def test_a(self): pass\n", False),
        (
            "class B:\n    def test_a(self): pass\nclass TestC(B): pass\nB.__test__ = False\n",
            False,
        ),
        ("class TestC:\n    def test_a(self): pass\nTestC.__test__ = False\n", False),
        ("@pytest.mark.skipif(True, reason='off')\ndef test_a(): pass\n", False),
        ("@unittest.skipIf(True, 'off')\ndef test_a(): pass\n", False),
        ("@unittest.skipUnless(False, 'off')\ndef test_a(): pass\n", False),
        (
            "from helper import Base\nclass TestC(Base):\n    def test_a(self): pass\n",
            True,
        ),
        (
            "from typing import Generic, TypeVar\nT = TypeVar('T')\nclass TestC(Generic[T]):\n    def test_a(self): pass\n",
            True,
        ),
    ],
)
def test_endpoint_review_collection_and_skip_forms(
    tmp_path, collect_rule, source, credited
):
    root = _write_config(tmp_path, lambda data: None)
    target = root / "tests/e2e/test_review.py"
    target.parent.mkdir(parents=True)
    target.write_text(
        "import pytest\nimport unittest\n"
        "pytestmark = pytest.mark.endpoint('rest GET /sample')\n"
        + source
        + "\n@pytest.mark.skip\ndef test_off(): pass\n",
        encoding="utf-8",
    )
    named, errors = scan_markers(root, collect_rule)
    assert bool(named) is credited
    assert bool(errors) is not credited
