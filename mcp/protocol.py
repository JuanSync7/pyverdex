"""
title: MCP protocol core
layer: backend
public_api: no
summary: ToolServer validates flat argument schemas before dispatch; unknown schema keywords refuse registration. A dependency-free Tool/ToolServer model and a JSON-RPC-over-stdio loop for MCP servers. run_stdio_server is a server's entry: it caps the process's address space at config/project.json `transports.serve.memory_cap_mb` and serves under scripts/resource_limits.py shutdown_owner, so SIGTERM or SIGINT while it waits for a request ends the loop at once, one during a request ends it after that response, and the process exits 0; end of stdin ends it too. Stdin is read as bytes, at most config/project.json `transports.mcp.max_request_bytes` of one line held: a line past it, one that is not UTF-8 and one that is not JSON are each answered -32700 with a null id, and the loop goes on. A tool result JSON cannot hold is a tool error, never the end of the server.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any, BinaryIO, Callable, Optional, Tuple

# The repository root, so the stdlib-only limits module imports as
# `scripts.resource_limits` whichever directory started the server.
_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(1, str(_ROOT))
from scripts import config_loader, resource_limits  # noqa: E402

__all__ = [
    "InvalidSchema",
    "Tool",
    "ToolServer",
    "handle_message",
    "run_stdio_server",
    "serve_stdio",
]

# MCP speaks JSON-RPC 2.0. We implement the small server side it needs
# (initialize / ping / tools/list / tools/call) in pure stdlib, so the base install
# stays dependency-free — the official `mcp` SDK is one optional way to host
# these same tools, never a requirement (mirrors runtimes' inprocess vs
# langgraph). The neutral Tool registry below is the part worth testing; the
# stdio loop is the thin wire binding.
PROTOCOL_VERSION = "2024-11-05"
SERVER_VERSION = "0.1.0"
# The JSON-RPC codes this transport can answer with. A transport's job is to turn
# anything a client can put on the wire into a RESPONSE — never into a traceback:
# handle_message used to take `msg.get(...)` and `params.get("name")` on faith, so a
# non-object line raised AttributeError and a `name` that was a JSON array raised
# TypeError (unhashable) straight out through serve_stdio, ending the session for
# every later request from that client.
_PARSE_ERROR = -32700
_INVALID_REQUEST = -32600
_METHOD_NOT_FOUND = -32601
_INVALID_PARAMS = -32602

_MAX_REQUEST = ("transports", "mcp", "max_request_bytes")
# The most of an over-long line held at once while the rest of it is dropped.
_DROP_BYTES = 65536


class InvalidSchema(ValueError):
    """A tool schema the validator cannot judge at registration."""


# Left out, as opposed to None: MCP declares ``arguments`` of tools/call optional,
# so an absent member means no arguments, while a member that is present is a
# value and null is not an object.
_ABSENT: Any = object()


@dataclass(frozen=True)
class Tool:
    """One callable tool: a name, a one-line description, an input JSON Schema,
    and a handler ``(arguments: dict) -> result``. The result is any JSON-able
    value (or a str); ``ToolServer`` wraps it into MCP content."""

    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[[dict[str, Any]], Any]


class ToolServer:
    """A named set of tools, plus the MCP shapes a transport needs.

    This is wire-agnostic: ``tools_list`` and ``call_tool`` return plain dicts,
    so they are exercised directly in tests with no I/O. ``serve_stdio`` (below)
    is the only part that touches stdin/stdout.
    """

    def __init__(self, name: str, tools: Tuple[Tool, ...]):
        # A schema the validator cannot judge fails here, when the server is
        # built, not on the first call that reaches it.
        for tool in tools:
            fault = _schema_fault(tool.name, tool.input_schema)
            if fault is not None:
                raise InvalidSchema(fault)
        self.name = name
        self.tools = tools
        self._by_name = {t.name: t for t in tools}

    def tools_list(self) -> list[dict[str, Any]]:
        """The MCP ``tools/list`` payload: name + description + inputSchema each."""
        return [
            {
                "name": t.name,
                "description": t.description,
                "inputSchema": t.input_schema,
            }
            for t in self.tools
        ]

    def check_arguments(self, name: Any, arguments: Any) -> Optional[str]:
        """Why *arguments* do not fit the input schema of the tool called *name*,
        or None when they fit (or when no such tool exists, which the registry
        answers on its own). This is the one place a call is judged before a
        handler runs; ``call_tool`` and the wire both ask it."""
        tool = self._by_name.get(name)
        if tool is None:
            return None
        if arguments is _ABSENT:
            arguments = {}
        return _schema_refusal(tool.name, tool.input_schema, arguments)

    def call_tool(
        self, name: Optional[str], arguments: Any = _ABSENT
    ) -> dict[str, Any]:
        """Run a tool and return an MCP ``tools/call`` result.

        Arguments that do not fit the tool's input schema are an
        ``isError: True`` result here and a ``-32602`` on the wire. Unknown tools and
        handler exceptions become ``isError: True`` tool results too. Left out,
        *arguments* are an empty object; None is a JSON null, which is not one.
        A non-string result is JSON-encoded into the text block, a value JSON has
        no form for as its ``str``, and what that text decodes to is returned
        under ``structuredContent`` for typed clients, so the response can
        always be written. A result that cannot be encoded even so (a key that
        is no string, a NaN, a cycle) is an ``isError`` that says the tool ran.
        """
        tool = None if name is None else self._by_name.get(name)
        if tool is None:
            return _error_result("unknown tool: %s" % name)
        if arguments is _ABSENT:
            arguments = {}
        refusal = self.check_arguments(name, arguments)
        if refusal is not None:
            return _error_result(refusal)
        try:
            result = tool.handler(arguments)
        except Exception as exc:  # noqa: BLE001 — surface as a protocol error, not a crash
            return _error_result("%s: %s" % (type(exc).__name__, exc))
        if isinstance(result, str):
            return {"content": [{"type": "text", "text": result}], "isError": False}
        try:
            text = json.dumps(result, sort_keys=True, default=str, allow_nan=False)
            structured = json.loads(text)
        except Exception as exc:  # noqa: BLE001 — `default` runs the value's own __str__
            return _error_result(
                "%s ran, but its result cannot be written as JSON: %s: %s"
                % (name, type(exc).__name__, exc)
            )
        return {
            "content": [{"type": "text", "text": text}],
            "isError": False,
            "structuredContent": structured,
        }


# The JSON Schema keywords the validator can judge. A schema that uses another
# one, or gives a keyword a value it does not understand, is refused whole: a
# keyword it skipped would read as "this argument is fine", and that is a check
# that cannot judge passing.
_OBJECT_KEYWORDS = frozenset(
    {"type", "properties", "required", "additionalProperties", "description"}
)
_PROPERTY_KEYWORDS = frozenset({"type", "description"})
_TYPES = ("object", "array", "string", "boolean", "integer", "number", "null")


def _json_type(value: Any) -> str:
    """The JSON type name of *value*. A bool is checked first: it is an int in
    Python and must not count as a number on the wire."""
    if isinstance(value, bool):
        return "boolean"
    if value is None:
        return "null"
    for kind, name in (
        (int, "integer"),
        (float, "number"),
        (str, "string"),
        (list, "array"),
        (dict, "object"),
    ):
        if isinstance(value, kind):
            return name
    return type(value).__name__


def _fits(expected: str, value: Any) -> bool:
    got = _json_type(value)
    if got == expected or (expected == "number" and got == "integer"):
        return True
    # JSON Schema: a number with a zero fractional part is an integer, so 1.0
    # and 1e0 fit; is_integer is False for a fraction, infinity and NaN.
    return expected == "integer" and got == "number" and value.is_integer()


def _cannot_judge(tool: str, where: str, keyword: str) -> str:
    return (
        "tool %s: cannot judge schema keyword %s at %s, so the call is not run; "
        "declare only type, properties, required and additionalProperties, or "
        "teach the validator in mcp/protocol.py the keyword" % (tool, keyword, where)
    )


def _schema_fault(tool: str, schema: Any) -> Optional[str]:
    """None when the validator understands every keyword and value of *schema*,
    else the text naming the first it does not. Asked at registration and again
    on each call, so a schema changed after registration still fails closed."""
    top = "the top level"
    if not isinstance(schema, dict):
        return _cannot_judge(tool, top, "a schema that is no object")
    if not all(isinstance(key, str) for key in schema):
        return _cannot_judge(tool, top, "a non-string keyword")
    for keyword in sorted(set(schema) - _OBJECT_KEYWORDS):
        return _cannot_judge(tool, top, keyword)
    if schema.get("type") != "object":
        return _cannot_judge(tool, top, "type other than object")
    properties = schema.get("properties", {})
    if not isinstance(properties, dict):
        return _cannot_judge(tool, top, "properties")
    for declared, spec in properties.items():
        if not isinstance(declared, str):
            return _cannot_judge(tool, top, "a non-string property name")
        where = "properties.%s" % declared
        if not isinstance(spec, dict):
            return _cannot_judge(tool, where, "a property that is no object")
        if not all(isinstance(key, str) for key in spec):
            return _cannot_judge(tool, where, "a non-string keyword")
        for keyword in sorted(set(spec) - _PROPERTY_KEYWORDS):
            return _cannot_judge(tool, where, keyword)
        kind = spec.get("type")
        if not isinstance(kind, str) or kind not in _TYPES:
            return _cannot_judge(tool, where, "type")
        if not isinstance(spec.get("description", ""), str):
            return _cannot_judge(tool, where, "description")
    required = schema.get("required", [])
    if not isinstance(required, list) or not all(isinstance(r, str) for r in required):
        return _cannot_judge(tool, top, "required")
    # `0 in (True, False)` is True in Python: only a real boolean is a boolean.
    if not isinstance(schema.get("additionalProperties", True), bool):
        return _cannot_judge(tool, top, "additionalProperties")
    if not isinstance(schema.get("description", ""), str):
        return _cannot_judge(tool, top, "description")
    return None


def _schema_refusal(tool: str, schema: Any, arguments: Any) -> Optional[str]:
    """None when *arguments* fit *schema*, else the refusal text. A refusal
    names the argument (a declared name, or the position of an undeclared one)
    and the type, and never the caller's value or an undeclared key's text."""
    fault = _schema_fault(tool, schema)
    if fault is not None:
        return fault
    properties = schema.get("properties", {})
    extra = schema.get("additionalProperties", True)
    if not isinstance(arguments, dict):
        return "arguments: expected object, got %s" % _json_type(arguments)
    for position, (key, value) in enumerate(arguments.items(), start=1):
        if key in properties:
            continue
        if extra is False:
            return (
                "arguments: undeclared argument at position %d of %d (got %s); "
                "declared: %s"
                % (
                    position,
                    len(arguments),
                    _json_type(value),
                    ", ".join(properties) or "none",
                )
            )
    for declared, spec in properties.items():
        if declared in arguments and not _fits(spec["type"], arguments[declared]):
            return "arguments.%s: expected %s, got %s" % (
                declared,
                spec["type"],
                _json_type(arguments[declared]),
            )
    for declared in schema.get("required", []):
        if declared not in arguments:
            return "arguments.%s: required and absent" % declared
    return None


def _error_result(message: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": message}], "isError": True}


def _error(msg_id: Any, code: int, message: str) -> dict[str, Any]:
    """A JSON-RPC error response. Distinct from ``_error_result``, which is a
    successful call whose TOOL failed — the two are different layers and the
    client acts on them differently."""
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def handle_message(server: ToolServer, msg: Any) -> Optional[dict[str, Any]]:
    """Map one JSON-RPC request to a response (or ``None`` for a notification).

    Notifications (no ``id``) get no reply, per JSON-RPC. ``initialize``,
    ``ping`` (an empty result, as MCP requires), ``tools/list`` and ``tools/call`` are handled; anything else is a
    ``-32601 method not found`` error.
    """
    if not isinstance(msg, dict):
        # Any JSON value is a legal LINE; only an object is a legal REQUEST.
        return _error(
            None,
            _INVALID_REQUEST,
            "request must be a JSON object, got %s" % type(msg).__name__,
        )
    msg_id = msg.get("id")
    method = msg.get("method", "")
    if msg_id is None:  # a notification — acknowledge nothing
        return None
    if method == "initialize":
        return _ok(
            msg_id,
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": server.name, "version": SERVER_VERSION},
            },
        )
    if method == "ping":
        return _ok(msg_id, {})
    if method == "tools/list":
        return _ok(msg_id, {"tools": server.tools_list()})
    if method == "tools/call":
        params = msg.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            return _error(msg_id, _INVALID_PARAMS, "params must be an object")
        name = params.get("name")
        # An ABSENT name is a well-formed request for a tool that does not exist,
        # which the registry already answers as a tool-level isError. A name of the
        # WRONG TYPE is malformed input, and it is the one that used to crash: the
        # registry is a dict, so a list or dict name is unhashable.
        if name is not None and not isinstance(name, str):
            return _error(
                msg_id,
                _INVALID_PARAMS,
                "params.name must be a string, got %s" % type(name).__name__,
            )
        # Only an ABSENT member is "no arguments"; a present one, null included,
        # is judged as sent.
        arguments = params.get("arguments", _ABSENT)
        refusal = server.check_arguments(name, arguments)
        if refusal is not None:
            return _error(msg_id, _INVALID_PARAMS, refusal)
        return _ok(msg_id, server.call_tool(name, arguments))
    return _error(msg_id, _METHOD_NOT_FOUND, "method not found: %s" % method)


def _ok(msg_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _max_request_bytes(root: Optional[str] = None) -> int:
    """transports.mcp.max_request_bytes from *root*'s config/project.json (this
    checkout when None); config_loader.WrongValue for a value out of its bound."""
    loaded = config_loader.read(str(_ROOT) if root is None else root)
    values = config_loader.resolve(
        loaded, config_loader.rows(_MAX_REQUEST), config_loader.CONFIG_FILE
    )
    limit = values[_MAX_REQUEST]
    assert isinstance(limit, int)  # the KEYS row's type
    return limit


def _read_line(rx: BinaryIO, max_bytes: int) -> Optional[bytes]:
    """The next line, b"" at the end of the stream, or None for a line of more
    than *max_bytes* bytes before its newline, read to its end and dropped."""
    line = rx.readline(max_bytes + 1)
    if len(line) <= max_bytes or line.endswith(b"\n"):
        return line
    while line and not line.endswith(b"\n"):
        line = rx.readline(_DROP_BYTES)
    return None


def _answer(server: ToolServer, line: Optional[bytes]) -> Optional[dict]:
    """The response to one line of the wire; None, a line past the limit, is a
    parse error like any other line that yields no request."""
    if line is None:
        return _error(
            None,
            _PARSE_ERROR,
            "parse error: the line is longer than config/project.json %s allows"
            % ".".join(_MAX_REQUEST),
        )
    try:
        msg = json.loads(line.decode("utf-8"))
        config_loader.check_json_depth(msg)
    except (ValueError, RecursionError) as exc:
        # JSON-RPC 2.0 answers a line it cannot parse with a null id, since
        # no id could be read; dropping it left the client waiting.
        return _error(None, _PARSE_ERROR, "parse error: %s" % exc)
    return handle_message(server, msg)


def serve_stdio(
    server: ToolServer,
    stdin: Optional[BinaryIO] = None,
    stdout: Optional[IO[str]] = None,
    owner: Optional[resource_limits.ShutdownOwner] = None,
    max_bytes: Optional[int] = None,
) -> None:
    """Run the server over newline-delimited JSON-RPC on stdin/stdout until
    stdin ends, or, with *owner*, until a stop signal: at once while waiting
    for a line, after the response while handling one. *stdin* is a binary
    stream, so a byte that is not UTF-8 is a line to refuse rather than an
    error of the read; *max_bytes* bounds one line, this checkout's
    transports.mcp.max_request_bytes when None.

    This is how an MCP client (e.g. Claude Code) launches the server as a
    subprocess. It is the thin wire binding — all behaviour lives in
    ``handle_message``/``ToolServer`` above, which tests drive directly.
    """
    rx = sys.stdin.buffer if stdin is None else stdin
    tx = stdout or sys.stdout
    limit = _max_request_bytes() if max_bytes is None else max_bytes
    while True:
        try:
            if owner is None:
                line = _read_line(rx, limit)
            else:
                with owner.idle():
                    line = _read_line(rx, limit)
        except resource_limits.ShutdownRequested:  # noqa: DROP001 -- a shutdown request ends the loop, as documented
            return
        if line == b"":
            return
        if line is not None and not line.strip():
            continue
        response = _answer(server, line)
        if response is not None:
            tx.write(json.dumps(response) + "\n")
            tx.flush()


def run_stdio_server(server: ToolServer, root: Optional[str] = None) -> None:
    """A server's entry: cap memory at *root*'s configured size (this checkout
    when None), say so on stderr, and serve stdio under a shutdown owner, one
    request line held to *root*'s transports.mcp.max_request_bytes."""
    memory_cap, _grace = resource_limits.serve_limits(root)
    max_bytes = _max_request_bytes(root)
    sys.stderr.write(resource_limits.cap_memory(memory_cap) + "\n")
    with resource_limits.shutdown_owner("MCP server %s" % server.name) as owner:
        serve_stdio(server, owner=owner, max_bytes=max_bytes)
