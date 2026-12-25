"""
title: Unit — MCP protocol boundary (malformed input is an error, not a crash)
kind: tests
layer: backend
summary: handle_message took `msg.get(...)` and `params.get("name")` on faith, so one malformed JSON-RPC line ended the session: a non-object message raised AttributeError, and a `name` that was a JSON array or object raised TypeError (unhashable) out of call_tool. serve_stdio wraps only json.loads, so either killed the loop for every subsequent request from that client. A transport must reject what it cannot parse with the error code JSON-RPC defines for it (-32600 invalid request, -32602 invalid params) and keep serving — validate at the boundary you own, and never let a caller's bad input take the server down. With a shutdown owner, serve_stdio ends on SIGTERM: at once while it waits for a line, after the response while it handles one. Stdin is read as bytes: a line that is not UTF-8, and one past config/project.json `transports.mcp.max_request_bytes`, never held whole, is -32700 and the loop goes on; a tool result JSON cannot hold is a tool error; ping gets an empty result.
"""

import datetime
import io
import json
import os
import signal
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "mcp"))

import protocol as p  # noqa: E402

pytestmark = pytest.mark.unit

_INVALID_REQUEST = -32600
_INVALID_PARAMS = -32602


@pytest.fixture()
def server():
    return p.ToolServer(name="probe", tools=[])


_ABSENT = object()


def _call(name, arguments=_ABSENT):
    """A tools/call request. With no *arguments* the member is left out of the
    request; an explicit None is the JSON null, and a falsy value stays what it
    is, so each reaches the server as the client sent it."""
    params = {"name": name}
    if arguments is not _ABSENT:
        params["arguments"] = arguments
    return {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}


def _wire(*lines):
    """*lines* as a client writes them to the server's stdin: bytes."""
    return io.BytesIO(
        b"".join((x if isinstance(x, bytes) else x.encode()) + b"\n" for x in lines)
    )


def _replies(server, stdin, **limits):
    out = io.StringIO()
    p.serve_stdio(server, stdin=stdin, stdout=out, **limits)
    return [json.loads(line) for line in out.getvalue().splitlines()]


# --- a message that is not a JSON-RPC object ---------------------------------


@pytest.mark.parametrize(
    "msg", [5, [1, 2], "hi", None, True], ids=["int", "list", "str", "null", "bool"]
)
def test_non_object_message_is_an_invalid_request_not_an_exception(server, msg):
    """Reproduced before the fix: AttributeError: 'int' object has no attribute
    'get'. Any JSON value is a legal line on the wire; only an object is a legal
    JSON-RPC request, and saying so is the transport's job."""
    response = p.handle_message(server, msg)
    assert response is not None, "a malformed request must be answered, not ignored"
    assert response["error"]["code"] == _INVALID_REQUEST, response
    assert response["id"] is None, "an unparseable request has no id to echo"


# --- a name the tool registry cannot look up ---------------------------------


@pytest.mark.parametrize(
    "name", [["x"], {"a": 1}, 5, True], ids=["list", "dict", "int", "bool"]
)
def test_unhashable_or_non_string_tool_name_is_invalid_params(server, name):
    """Reproduced before the fix: TypeError: unhashable type: 'list', raised out
    of handle_message and through serve_stdio, ending the session."""
    response = p.handle_message(server, _call(name))
    assert response["error"]["code"] == _INVALID_PARAMS, response


def test_params_that_are_not_an_object_are_invalid_params(server):
    """`msg.get("params") or {}` kept a list as a list, so the very next
    `.get` raised."""
    msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": [1, 2]}
    assert p.handle_message(server, msg)["error"]["code"] == _INVALID_PARAMS


def test_a_missing_name_is_still_a_tool_result_not_a_protocol_error(server):
    """The one shape that always behaved: an ABSENT name is a well-formed request
    for a tool that does not exist, which is a tool-level isError, not -32602.
    Kept so the fix does not over-reach into working behaviour."""
    msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {}}
    result = p.handle_message(server, msg)["result"]
    assert result["isError"] is True
    assert "unknown tool" in result["content"][0]["text"]


# --- the loop must survive it ------------------------------------------------


def test_serve_stdio_keeps_serving_after_a_malformed_line(server):
    """The consequence that made this a blocker rather than a wart: one bad line
    from any client silently ended the session for every request after it."""
    lines = [
        json.dumps(5),  # not an object
        json.dumps(_call(["x"])),  # unhashable name
        "{not json at all",  # unparseable
        json.dumps({"jsonrpc": "2.0", "id": 9, "method": "tools/list"}),  # valid
    ]
    out = io.StringIO()
    p.serve_stdio(server, stdin=_wire(*lines), stdout=out)

    replies = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
    assert replies[-1]["id"] == 9, (
        "the valid request after the malformed ones was never answered: %s" % replies
    )
    assert "tools" in replies[-1]["result"]


def test_an_unparseable_line_is_answered_with_a_parse_error(server):
    """JSON-RPC 2.0 answers a line that is not JSON with -32700 and a null id;
    dropping it leaves the client waiting on a reply that never comes."""
    out = io.StringIO()
    p.serve_stdio(server, stdin=_wire("{not json at all"), stdout=out)

    replies = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
    assert len(replies) == 1, replies
    assert replies[0]["id"] is None, replies
    assert replies[0]["error"]["code"] == -32700, replies


def test_valid_traffic_is_unchanged(server):
    """Regression guard: the boundary check must not alter well-formed calls."""
    init = p.handle_message(
        server, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
    )
    assert init["result"]["serverInfo"]["name"] == "probe"
    assert p.handle_message(server, {"jsonrpc": "2.0", "method": "note"}) is None
    unknown = p.handle_message(server, {"jsonrpc": "2.0", "id": 2, "method": "nope"})
    assert unknown["error"]["code"] == -32601


# --- a stop signal ends the loop between requests ----------------------------


class _SignallingStdin:
    """Lines to serve, with SIGTERM sent to this process at the read whose
    index is *signal_at*, standing in for a read the signal interrupts."""

    def __init__(self, lines, signal_at):
        self._lines = list(lines)
        self._signal_at = signal_at
        self.reads = 0

    def readline(self, _size=-1):
        self.reads += 1
        if self.reads == self._signal_at:
            os.kill(os.getpid(), signal.SIGTERM)
        return self._lines.pop(0).encode() + b"\n" if self._lines else b""


def _list_request(msg_id):
    return json.dumps({"jsonrpc": "2.0", "id": msg_id, "method": "tools/list"})


def test_sigterm_while_waiting_for_a_line_ends_the_loop_at_once(server, capsys):
    stdin = _SignallingStdin([_list_request(1), _list_request(2)], signal_at=2)
    out = io.StringIO()
    with p.resource_limits.shutdown_owner("MCP server probe") as owner:
        p.serve_stdio(server, stdin=stdin, stdout=out, owner=owner)
    replies = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [reply["id"] for reply in replies] == [1]
    assert stdin.reads == 2
    assert "MCP server probe: stopping on SIGTERM" in capsys.readouterr().err


def test_sigterm_during_a_request_ends_the_loop_after_its_response(capsys):
    def stop_mid_call(_arguments):
        os.kill(os.getpid(), signal.SIGTERM)
        return "done"

    tool = p.Tool("slow", "signals mid-call", {"type": "object"}, stop_mid_call)
    busy = p.ToolServer(name="probe", tools=(tool,))
    stdin = _SignallingStdin([json.dumps(_call("slow")), _list_request(2)], 0)
    out = io.StringIO()
    with p.resource_limits.shutdown_owner("MCP server probe") as owner:
        p.serve_stdio(busy, stdin=stdin, stdout=out, owner=owner)
    (reply,) = [json.loads(line) for line in out.getvalue().splitlines()]
    assert reply["result"]["content"][0]["text"] == "done"
    assert stdin.reads == 1, "the request after the stop was read"


def test_end_of_stdin_ends_the_loop(server):
    out = io.StringIO()
    with p.resource_limits.shutdown_owner("MCP server probe") as owner:
        p.serve_stdio(server, stdin=_wire(_list_request(1)), stdout=out, owner=owner)
    assert json.loads(out.getvalue())["id"] == 1


def test_run_stdio_server_caps_memory_then_serves_under_an_owner(
    server, monkeypatch, tmp_path, capsys
):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps(
            {
                "transports": {
                    "serve": {"memory_cap_mb": 256},
                    "mcp": {"max_request_bytes": 77},
                }
            }
        ),
        encoding="utf-8",
    )
    caps = []
    served = []
    monkeypatch.setattr(
        p.resource_limits,
        "cap_memory",
        lambda mb: caps.append(mb) or "memory cap: seen",
    )
    monkeypatch.setattr(
        p,
        "serve_stdio",
        lambda srv, owner=None, max_bytes=None: served.append(
            (srv, owner.name, max_bytes)
        ),
    )
    p.run_stdio_server(server, root=str(tmp_path))
    assert caps == [256]
    assert served == [(server, "MCP server probe", 77)]
    assert "memory cap: seen" in capsys.readouterr().err


@pytest.mark.parametrize("extra", [0, 1])
def test_protocol_json_depth_boundary(server, extra):
    from scripts import config_loader

    depth = config_loader.JSON_MAX_DEPTH + extra
    text = (
        '{"jsonrpc":"2.0","id":9,"method":"tools/list","pad":'
        + "[" * (depth - 1)
        + "0"
        + "]" * (depth - 1)
        + "}"
    )
    out = io.StringIO()
    p.serve_stdio(server, stdin=_wire(text, _list_request(10)), stdout=out)
    replies = [json.loads(line) for line in out.getvalue().splitlines()]
    if extra:
        assert replies[0] == {
            "jsonrpc": "2.0",
            "id": None,
            "error": {
                "code": -32700,
                "message": "parse error: JSON nesting exceeds keel's limit",
            },
        }
    else:
        assert replies[0]["id"] == 9
        assert "tools" in replies[0]["result"]
    assert replies[1]["id"] == 10


# --- arguments are held to the declared input schema before the handler runs ---

_SCHEMA = {
    "type": "object",
    "properties": {
        "flag": {"type": "boolean"},
        "name": {"type": "string"},
        "count": {"type": "integer"},
        "ratio": {"type": "number"},
        "items": {"type": "array"},
        "opts": {"type": "object"},
    },
    "required": ["name"],
    "additionalProperties": False,
}
_SECRET = "SECRET-VALUE-9f3"


@pytest.fixture()
def probe():
    ran = []

    def handler(args):
        ran.append(args)
        return {"ok": True}

    tool = p.Tool("probe", "a probe", _SCHEMA, handler)
    return p.ToolServer("probe", (tool,)), ran


@pytest.mark.parametrize(
    "arguments, argument, kind",
    [
        ({"name": "a", "flag": "false"}, "flag", "string"),
        ({"name": "a", "flag": 1}, "flag", "integer"),
        ({"name": 5}, "name", "integer"),
        ({"name": True}, "name", "boolean"),
        ({"name": "a", "count": True}, "count", "boolean"),
        ({"name": "a", "count": 1.5}, "count", "number"),
        ({"name": "a", "ratio": "1"}, "ratio", "string"),
        ({"name": "a", "items": {}}, "items", "object"),
        ({"name": "a", "opts": []}, "opts", "array"),
        ({"name": None}, "name", "null"),
    ],
)
def test_a_wrong_type_is_refused_naming_the_argument_and_the_type_before_the_handler(
    probe, arguments, argument, kind
):
    server, ran = probe

    result = server.call_tool("probe", arguments)

    assert result["isError"] is True
    text = result["content"][0]["text"]
    assert "arguments.%s" % argument in text and "got %s" % kind in text
    assert ran == []  # the handler never saw it


def test_the_caller_value_is_never_echoed_in_a_refusal(probe):
    server, ran = probe

    wrong = server.call_tool("probe", {"name": ["a"], "flag": _SECRET})
    unknown = server.call_tool("probe", {"name": "a", _SECRET: _SECRET})

    for result in (wrong, unknown):
        assert result["isError"] is True
        assert _SECRET not in result["content"][0]["text"]
    assert ran == []


def test_an_undeclared_argument_is_refused_by_position_and_type_not_by_its_text(probe):
    server, ran = probe

    result = server.call_tool("probe", {"name": "a", _SECRET: [1]})

    assert result["isError"] is True
    text = result["content"][0]["text"]
    assert "position 2 of 2" in text and "got array" in text
    assert ran == []


def test_a_missing_required_argument_is_refused_naming_it(probe):
    server, ran = probe

    result = server.call_tool("probe", {"flag": True})

    assert result["isError"] is True
    assert "arguments.name" in result["content"][0]["text"]
    assert "required" in result["content"][0]["text"]
    assert ran == []


@pytest.mark.parametrize(
    "arguments", [[1], "x", 5, True], ids=["list", "str", "int", "bool"]
)
def test_arguments_that_are_not_an_object_are_refused(probe, arguments):
    server, ran = probe

    result = server.call_tool("probe", arguments)

    assert result["isError"] is True
    assert "arguments" in result["content"][0]["text"]
    assert ran == []


def test_absent_arguments_are_an_empty_object(probe):
    """MCP's tools/call declares `arguments` optional: the member may be left
    out, and then the call has no arguments. A member that is present is a
    value, and null is not an object."""
    server, ran = probe
    seen = []
    optional = p.Tool(
        "free",
        "no required",
        {"type": "object", "properties": {}},
        lambda a: seen.append(a) or a,
    )
    free = p.ToolServer("s", (optional,))

    assert free.call_tool("free")["isError"] is False
    assert seen == [{}]
    omitted = p.handle_message(free, _call("free"))
    assert "error" not in omitted and seen == [{}, {}]
    assert server.call_tool("probe")["isError"] is True  # name is required
    assert ran == []


def test_explicit_null_arguments_are_invalid_params_and_the_handler_never_runs():
    seen = []
    optional = p.Tool(
        "free", "no required", {"type": "object", "properties": {}}, seen.append
    )
    free = p.ToolServer("s", (optional,))

    response = p.handle_message(free, _call("free", None))

    assert response["error"]["code"] == _INVALID_PARAMS
    assert "arguments" in response["error"]["message"]
    assert "null" in response["error"]["message"]
    assert free.call_tool("free", None)["isError"] is True
    assert seen == []


@pytest.mark.parametrize(
    "arguments", [0, False, "", [], None], ids=["0", "false", "empty", "list", "null"]
)
def test_a_falsy_arguments_value_is_never_turned_into_an_empty_object(probe, arguments):
    server, ran = probe

    response = p.handle_message(server, _call("probe", arguments))

    assert response["error"]["code"] == _INVALID_PARAMS
    assert ran == []


def test_a_schema_keyword_the_validator_cannot_judge_is_refused_at_registration():
    schema = {
        "type": "object",
        "properties": {"n": {"type": "string", "pattern": "^a"}},
    }

    with pytest.raises(p.InvalidSchema) as refused:
        p.ToolServer("s", (p.Tool("odd", "odd", schema, lambda a: a),))

    assert "pattern" in str(refused.value) and "cannot judge" in str(refused.value)


def test_a_valid_call_reaches_the_handler_unchanged(probe):
    server, ran = probe
    arguments = {
        "name": "a",
        "flag": False,
        "count": 2,
        "ratio": 2,
        "items": [],
        "opts": {},
    }

    result = server.call_tool("probe", arguments)

    assert result["isError"] is False and ran == [arguments]


def test_the_wire_answers_a_refused_call_as_invalid_params(probe):
    server, ran = probe

    response = p.handle_message(server, _call("probe", {"name": "a", "flag": "false"}))

    assert response["error"]["code"] == _INVALID_PARAMS
    assert "arguments.flag" in response["error"]["message"]
    assert ran == []


def test_schema_argument_refusal_uses_the_same_error_channels(probe):
    server, ran = probe
    arguments = {"name": "a", "flag": "false"}
    direct = server.call_tool("probe", arguments)
    wire = p.handle_message(server, _call("probe", arguments))
    assert direct["isError"] is True
    assert wire["error"]["code"] == _INVALID_PARAMS
    assert direct["content"][0]["text"] == wire["error"]["message"]
    assert ran == []


@pytest.mark.parametrize("error", [RuntimeError, ValueError])
def test_handler_exceptions_remain_tool_errors_with_exception_text(error):
    def broken(_args):
        raise error("handler diagnostic")

    server = p.ToolServer("s", (p.Tool("t", "t", {"type": "object"}, broken),))
    response = p.handle_message(server, _call("t", {}))
    assert response["result"]["isError"] is True
    assert (
        response["result"]["content"][0]["text"]
        == "%s: handler diagnostic" % error.__name__
    )


# --- the validator's case table: each JSON value against each declared type ---

_VALUES = {
    "null": "null",
    "true": "true",
    "false": "false",
    "zero": "0",
    "one": "1",
    "float-one": "1.0",
    "exponent-one": "1e0",
    "negative-float-integer": "-2.0",
    "fraction": "1.5",
    "string": '"s"',
    "empty-string": '""',
    "array": "[]",
    "object": "{}",
}
# For each declared type, the JSON texts that fit it. JSON Schema reads a number
# with a zero fractional part as an integer, and a boolean as neither number.
_FITS = {
    "object": {"object"},
    "array": {"array"},
    "string": {"string", "empty-string"},
    "boolean": {"true", "false"},
    "integer": {
        "zero",
        "one",
        "float-one",
        "exponent-one",
        "negative-float-integer",
    },
    "number": {
        "zero",
        "one",
        "float-one",
        "exponent-one",
        "negative-float-integer",
        "fraction",
    },
    "null": {"null"},
}


def _one_property(kind):
    ran = []
    tool = p.Tool(
        "t",
        "t",
        {"type": "object", "properties": {"v": {"type": kind}}},
        lambda a: ran.append(a) or {},
    )
    return p.ToolServer("s", (tool,)), ran


@pytest.mark.parametrize("kind", sorted(_FITS))
@pytest.mark.parametrize("label", sorted(_VALUES))
def test_each_json_value_against_each_declared_type(kind, label):
    server, ran = _one_property(kind)
    value = json.loads(_VALUES[label])

    result = server.call_tool("t", {"v": value})

    fits = label in _FITS[kind]
    assert result["isError"] is (not fits), (kind, label, result)
    assert ran == ([{"v": value}] if fits else [])
    if not fits:
        assert "arguments.v: expected %s" % kind in result["content"][0]["text"]


@pytest.mark.parametrize("kind", sorted(_FITS))
def test_the_wire_agrees_with_call_tool_on_every_value(kind):
    server, _ = _one_property(kind)
    for label, text in _VALUES.items():
        arguments = {"v": json.loads(text)}
        response = p.handle_message(server, _call("t", arguments))
        assert ("error" not in response) is (label in _FITS[kind]), (kind, label)


def _free(schema, ran):
    return p.ToolServer("s", (p.Tool("t", "t", schema, lambda a: ran.append(a) or {}),))


@pytest.mark.parametrize(
    "arguments, extra_key, refused",
    [
        ({"a": "x"}, "absent", False),
        ({"a": "x", "z": 1}, "absent", False),
        ({"a": "x", "z": 1}, True, False),
        ({"a": "x", "z": 1}, False, True),
        ({"a": "x"}, False, False),
        ({"z": 1}, False, True),
        ({}, False, True),
    ],
    ids=[
        "declared-only",
        "extra-default-allows",
        "extra-allowed",
        "extra-refused",
        "declared-only-closed",
        "missing-and-extra",
        "missing-required",
    ],
)
def test_extra_missing_and_required_arguments(arguments, extra_key, refused):
    ran = []
    schema = {
        "type": "object",
        "properties": {"a": {"type": "string"}},
        "required": ["a"],
    }
    if extra_key != "absent":
        schema["additionalProperties"] = extra_key

    result = _free(schema, ran).call_tool("t", arguments)

    assert result["isError"] is refused
    assert ran == ([] if refused else [arguments])


@pytest.mark.parametrize(
    "arguments", [[], "a", 1, 1.5, True, False, None], ids=lambda a: repr(a)
)
def test_arguments_that_are_no_object_are_invalid_params_on_the_wire(arguments):
    ran = []
    server = _free({"type": "object", "properties": {}}, ran)

    response = p.handle_message(server, _call("t", arguments))

    assert response["error"]["code"] == _INVALID_PARAMS
    assert "expected object" in response["error"]["message"]
    assert ran == []


def test_nested_schema_keywords_are_a_registration_refusal_not_a_silent_pass():
    nested = {
        "type": "object",
        "properties": {
            "o": {"type": "object", "properties": {"k": {"type": "string"}}}
        },
    }

    with pytest.raises(p.InvalidSchema) as refused:
        _free(nested, [])

    assert "properties.o" in str(refused.value)


_MALFORMED = {
    "mixed-keywords": {"type": "object", 1: True, "unknown": True},
    "mixed-property-keywords": {
        "type": "object",
        "properties": {"a": {"type": "string", 1: True, "unknown": True}},
    },
    "non-string-property-name": {
        "type": "object",
        "properties": {1: {"type": "string"}, "a": {"type": "string"}},
    },
    "schema-none": None,
    "schema-list": [],
    "schema-string": "object",
    "no-type": {"properties": {}},
    "type-array": {"type": "array"},
    "type-list": {"type": ["object"]},
    "properties-none": {"type": "object", "properties": None},
    "properties-list": {"type": "object", "properties": []},
    "spec-none": {"type": "object", "properties": {"a": None}},
    "spec-string": {"type": "object", "properties": {"a": "string"}},
    "spec-no-type": {"type": "object", "properties": {"a": {}}},
    "spec-type-none": {"type": "object", "properties": {"a": {"type": None}}},
    "spec-type-list": {"type": "object", "properties": {"a": {"type": ["string"]}}},
    "spec-type-unknown": {"type": "object", "properties": {"a": {"type": "str"}}},
    "spec-description-number": {
        "type": "object",
        "properties": {"a": {"type": "string", "description": 5}},
    },
    "required-none": {"type": "object", "required": None},
    "required-string": {"type": "object", "required": "a"},
    "required-number-member": {"type": "object", "required": [1]},
    "required-object": {"type": "object", "required": {"a": 1}},
    "extra-zero": {"type": "object", "additionalProperties": 0},
    "extra-one": {"type": "object", "additionalProperties": 1},
    "extra-none": {"type": "object", "additionalProperties": None},
    "extra-string": {"type": "object", "additionalProperties": "false"},
    "extra-schema": {"type": "object", "additionalProperties": {"type": "string"}},
    "keyword-ref": {"type": "object", "$ref": "#/x"},
}


@pytest.mark.parametrize("label", sorted(_MALFORMED))
def test_a_malformed_schema_is_refused_at_registration(label):
    with pytest.raises(p.InvalidSchema) as refused:
        _free(_MALFORMED[label], [])

    assert "cannot judge" in str(refused.value)


@pytest.mark.parametrize("label", sorted(_MALFORMED))
def test_a_schema_malformed_after_registration_refuses_the_call_and_keeps_serving(
    label,
):
    """The registry holds the schema by reference, so a schema changed after
    registration still reaches the validator: every call is refused, and the
    loop answers the next request."""
    ran = []
    schema = {"type": "object", "properties": {"a": {"type": "string"}}}
    server = _free(schema, ran)
    server.tools[0].input_schema.clear()
    bad = _MALFORMED[label]
    if isinstance(bad, dict):
        server.tools[0].input_schema.update(bad)
    else:
        object.__setattr__(server.tools[0], "input_schema", bad)
    lines = [
        json.dumps(_call("t", {"a": "x"})),
        json.dumps({"jsonrpc": "2.0", "id": 9, "method": "tools/list"}),
    ]

    first, second = _replies(server, _wire(*lines))
    assert first["error"]["code"] == _INVALID_PARAMS
    assert "cannot judge" in first["error"]["message"]
    assert second["id"] == 9
    assert ran == []


# --- what else a client or a tool can put on the wire --------------------------


def test_a_line_that_is_not_utf_8_is_a_parse_error_and_the_loop_goes_on(server):
    """Reproduced before the fix with stdin decoding strictly: the
    UnicodeDecodeError left readline, outside the parse guard."""
    first, second = _replies(server, _wire(b'{"id": "\xff"}', _list_request(2)))
    assert (first["id"], first["error"]["code"]) == (None, -32700)
    assert second["id"] == 2


def test_stdin_defaults_to_the_process_s_bytes_not_its_decoder(server, monkeypatch):
    strict = io.TextIOWrapper(_wire(b"\xff", _list_request(2)), encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", strict)
    first, second = _replies(server, None)
    assert first["error"]["code"] == -32700
    assert second["id"] == 2


def _probe(result):
    tool = p.Tool("probe", "returns it", {"type": "object"}, lambda _args: result)
    return p.ToolServer(name="probe", tools=(tool,))


def test_a_result_holding_a_date_is_answered_with_its_text():
    """The text block already wrote a date as its text; structuredContent held
    the date itself, and writing the response ended the server."""
    probe = _probe({"day": datetime.date(2026, 1, 2)})
    first, second = _replies(probe, _wire(json.dumps(_call("probe")), _list_request(2)))
    assert first["result"]["isError"] is False
    assert first["result"]["structuredContent"] == {"day": "2026-01-02"}
    assert json.loads(first["result"]["content"][0]["text"]) == {"day": "2026-01-02"}
    assert second["id"] == 2


def _circular():
    loop = []
    loop.append(loop)
    return loop


@pytest.mark.parametrize(
    "result",
    [{("a", 1): 1}, {"n": float("nan")}, _circular()],
    ids=["tuple-key", "nan", "circular"],
)
def test_a_result_json_cannot_hold_is_a_tool_error_and_the_loop_goes_on(result):
    first, second = _replies(
        _probe(result), _wire(json.dumps(_call("probe")), _list_request(2))
    )
    assert first["result"]["isError"] is True
    text = first["result"]["content"][0]["text"]
    assert "probe ran" in text and "JSON" in text
    assert second["id"] == 2


def test_ping_is_answered_with_an_empty_result(server):
    ping = {"jsonrpc": "2.0", "id": 7, "method": "ping"}
    assert p.handle_message(server, ping) == {"jsonrpc": "2.0", "id": 7, "result": {}}


class _EndlessLine:
    """A client that sends *total* bytes with no newline, then one request. It
    counts the most bytes any one read asked for."""

    def __init__(self, total, then):
        self._left = total
        self._then = [then.encode() + b"\n"]
        self.largest = 0

    def readline(self, size=-1):
        assert size > 0, "a read with no bound"
        self.largest = max(self.largest, size)
        if self._left > 0:
            sent = min(size, self._left)
            self._left -= sent
            return b"x" * (sent - 1) + (b"x" if self._left else b"\n")
        return self._then.pop() if self._then else b""


def test_a_line_past_the_limit_is_refused_unread_and_the_loop_goes_on(server):
    stdin = _EndlessLine(total=10_000_000, then=_list_request(2))
    first, second = _replies(server, stdin, max_bytes=1000)
    assert (first["id"], first["error"]["code"]) == (None, -32700)
    assert "transports.mcp.max_request_bytes" in first["error"]["message"]
    assert second["id"] == 2
    assert stdin.largest <= 65536


@pytest.mark.parametrize("over", [0, 1])
def test_the_limit_counts_a_line_s_bytes_without_its_newline(server, over):
    line = _list_request(1)
    (reply,) = _replies(server, _wire(line), max_bytes=len(line) - over)
    assert ("error" in reply) is bool(over)


def test_sigterm_during_a_line_past_the_limit_ends_the_loop_at_once(server):
    class _Stopping(_EndlessLine):
        reads = 0

        def readline(self, size=-1):
            self.reads += 1
            if self.reads == 3:
                os.kill(os.getpid(), signal.SIGTERM)
            return super().readline(size)

    stdin = _Stopping(total=10_000_000, then=_list_request(2))
    with p.resource_limits.shutdown_owner("MCP server probe") as owner:
        assert _replies(server, stdin, max_bytes=10, owner=owner) == []
    assert stdin.reads == 3


@pytest.mark.parametrize("value", [0, "1", None, True])
def test_a_request_limit_out_of_bound_is_refused_before_serving(
    server, tmp_path, monkeypatch, value
):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({"transports": {"mcp": {"max_request_bytes": value}}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(p.resource_limits, "cap_memory", lambda mb: "")
    monkeypatch.setattr(p, "serve_stdio", lambda *a, **k: pytest.fail("it served"))
    with pytest.raises(
        p.config_loader.WrongValue, match=r"transports\.mcp\.max_request_bytes"
    ):
        p.run_stdio_server(server, root=str(tmp_path))
