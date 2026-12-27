"""
title: Integration — every endpoint an enabled transport serves is named by an e2e scenario or exempt with a reason
kind: tests
layer: n/a
summary: Fails when an endpoint that the project serves (REST, MCP, gRPC or a declared app) is not named by an end-to-end test, or excused with a reason in config/project.json `e2e.exempt`. It is the gate behind CONVENTIONS section 17.

The endpoints come from the code, never from a list: the app's OpenAPI paths, each MCP
server's tools asked over stdio, and the rpcs in each .proto file. A test names one with
`@pytest.mark.<e2e.marker>("<id>")`.

It fails closed. These are red: a route the OpenAPI document leaves out, a marker it
cannot read, a marker on no test pytest is proven to collect, a marker whose tests are
all skipped, a stale or reasonless exemption, two MCP servers under one name, and a
source that yields nothing.

An unreadable file in a directory pytest skips only warns. A readable marker there names
no endpoint and is still a finding.

Without FastAPI the REST half skips and names the `transport` extra. An app under
`e2e.apps` never skips, because declaring it says it exists. The cases that plant each
fault are in test_e2e_coverage_proof.py, which stays in the template.
"""

import ast
import importlib.util
import json
import re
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


def test_every_mcp_server_on_disk_answers_under_a_name_of_its_own():
    """Two servers with one `serverInfo.name` give one endpoint id to two tools,
    so a scenario for the first would cover the second."""
    e2e, transports = load_config(_ROOT)
    judged = [
        t
        for t, kind in sorted(e2e["sources"].items())
        if kind == "mcp-stdio" and t in transports["available"]
    ]
    if not judged:
        pytest.skip("no available transport is derived over MCP stdio")
    for transport in judged:
        servers = _mcp_servers(_ROOT / transports["available"][transport])
        assert servers, "%s holds no server -- zero items" % transport
        endpoints, _reason = _derived(str(_ROOT), transport)
        names = {e.split(" ", 1)[1].split("/", 1)[0] for e in endpoints}
        assert len(names) == len(servers), (sorted(names), servers)


# ------------------------------------------------------- the collection rule


@pytest.fixture(scope="module")
def collect_rule(pytestconfig):
    """This session's test-collection rule, which a marker must sit under."""
    return full_rule(pytestconfig)
