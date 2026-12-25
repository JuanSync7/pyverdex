"""
title: Unit — OpenAI-compatible model backend
kind: tests
layer: backend
summary: The adapter builds a correct chat-completions request and parses the reply, with no network. It refuses at construction an `api_key_env` config/project.json `models.credential_env` does not declare for it and a `base_url` that is not an http or https URL with a host and no user part, query or fragment, naming the argument and never a value. It describes an unexpected response body by what it is and how many members it has, never a member's name or content, replaces the credential's value in a reply with `<hidden>`, refuses an error status without the server's reason phrase, and names an endpoint in an error by scheme, host and port, never by its path. It requests the URL rebuilt from the parts it checked, and a refusal by urllib or a reply that is not JSON keeps neither the path nor the body. It sends the credential only to a base_url whose host and port config/project.json `models.allowed_hosts.openai-compatible` lists exactly (an entry with no port only on the scheme's default port; no prefix, suffix, subdomain, trailing dot, numeric respelling, IPv4-mapped address or zone id), refusing every other one before any request and before the credential variable is read, with a message naming the key and the entry to add and never the path or the key. It sends http only to a loopback address literal (127.0.0.0/8 or ::1), refusing a listed name, localhost included with the address to write instead, a private or unspecified address and a numeric respelling, before the credential variable is read and with the same message whether it is set or not, naming the scheme and host and never the path or the key; https to any listed host is unaffected. The default base_url is refused until listed, and base_url is read-only after the check.
"""

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from models import get_model  # noqa: E402
from models.openai_compatible import _checked_key_env  # noqa: E402
from scripts.child_env import load_policy  # noqa: E402

pytestmark = pytest.mark.unit

_ADAPTER = "openai-compatible"
_URL = "https://llm.example/v1"


def allowing(monkeypatch, *entries, listed=True):
    """Have the adapter read a policy whose `models.allowed_hosts` lists
    *entries* for it (or, with listed=False, does not name it at all), so a
    test states the hosts it relies on instead of inheriting the shipped list,
    which is empty."""
    from models import openai_compatible as mod

    hosts = {_ADAPTER: tuple(entries)} if listed else {}
    policy = load_policy()._replace(allowed_hosts=hosts)
    monkeypatch.setattr(mod, "load_policy", lambda root=None: policy)
    return policy


def _captured_transport(captured, reply="hi there"):
    """A fake HTTP transport: record the call, return a canned chat response."""

    def transport(url, payload, headers, timeout):
        captured["url"] = url
        captured["payload"] = payload
        captured["headers"] = headers
        captured["timeout"] = timeout
        return {"choices": [{"message": {"role": "assistant", "content": reply}}]}

    return transport


def test_run_posts_chat_completions_and_returns_the_message(monkeypatch):
    allowing(monkeypatch, "llm.example")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-123")
    captured: dict = {}
    backend = get_model(
        "openai-compatible",
        base_url="https://llm.example/v1",
        model="some-model",
        transport=_captured_transport(captured, reply="the cake is a lie"),
    )

    out = backend.run("What is the cake?")

    assert out == "the cake is a lie"  # parsed from choices[0]
    assert captured["url"] == "https://llm.example/v1/chat/completions"
    assert captured["payload"]["model"] == "some-model"
    assert captured["payload"]["messages"] == [
        {"role": "user", "content": "What is the cake?"}
    ]
    # Secret comes from the environment, never from config/constructor.
    assert captured["headers"]["Authorization"] == "Bearer sk-test-123"


def test_the_credential_is_read_through_the_config_loader(monkeypatch):
    """The key's variable is read by scripts/config_loader.py `env`, the one
    literal-name reader of a declared variable, and by nothing else."""
    from scripts import config_loader

    allowing(monkeypatch, "llm.example")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-through-the-loader")
    asked = []
    real = config_loader.env

    def spy(name, environ=None, root=None):
        asked.append(name)
        return real(name, environ, root)

    monkeypatch.setattr(config_loader, "env", spy)
    captured: dict = {}
    backend = get_model(
        "openai-compatible", base_url=_URL, transport=_captured_transport(captured)
    )
    backend.run("hi")
    assert asked == ["OPENAI_API_KEY", "OPENAI_API_KEY"], asked
    assert captured["headers"]["Authorization"] == "Bearer sk-through-the-loader"


def test_base_url_trailing_slash_is_normalised(monkeypatch):
    allowing(monkeypatch, "llm.example")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key")
    captured: dict = {}
    backend = get_model(
        "openai-compatible",
        base_url="https://llm.example/v1/",
        transport=_captured_transport(captured),
    )
    backend.run("ping")
    assert (
        captured["url"] == "https://llm.example/v1/chat/completions"
    )  # no doubled slash


def test_missing_api_key_means_no_auth_header(monkeypatch):
    """A keyless endpoint (e.g. a local Ollama/vLLM server) is valid: send no
    Authorization header rather than 'Bearer None'."""
    allowing(monkeypatch, "llm.example")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    captured: dict = {}
    backend = get_model(
        "openai-compatible", base_url=_URL, transport=_captured_transport(captured)
    )
    backend.run("ping")
    assert "Authorization" not in captured["headers"]


def test_optional_params_pass_through(monkeypatch):
    allowing(monkeypatch, "llm.example")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key")
    captured: dict = {}
    backend = get_model(
        "openai-compatible", base_url=_URL, transport=_captured_transport(captured)
    )
    backend.run("ping", temperature=0.0, max_tokens=16)
    assert captured["payload"]["temperature"] == 0.0
    assert captured["payload"]["max_tokens"] == 16


def test_unexpected_response_shape_raises(monkeypatch):
    allowing(monkeypatch, "llm.example")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key")

    def bad_transport(url, payload, headers, timeout):
        return {"error": {"message": "nope"}}  # no 'choices'

    backend = get_model("openai-compatible", base_url=_URL, transport=bad_transport)
    with pytest.raises(RuntimeError):
        backend.run("ping")


# --- absent vs broken over the default (urllib) transport ------------------------


def test_an_unreachable_endpoint_is_unavailable(monkeypatch):
    import urllib.error

    from models import ModelUnavailable
    from models import openai_compatible as mod

    def refuse(req, timeout):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(mod, "_urlopen", refuse)
    with pytest.raises(ModelUnavailable) as caught:
        mod._post_json("http://localhost:1/v1/chat/completions", {}, {}, 1.0, 1 << 20)
    assert str(caught.value) == "http://localhost:1: URLError"


def test_an_endpoint_that_answers_with_an_error_is_broken_not_absent(monkeypatch):
    """HTTP 500 means the server is there and failing; skipping would hide a defect."""
    import urllib.error

    from models import ModelUnavailable
    from models import openai_compatible as mod

    def fail(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 500, "boom", {}, None)

    monkeypatch.setattr(mod, "_urlopen", fail)
    with pytest.raises(RuntimeError) as caught:
        mod._post_json("http://h/v1/chat/completions", {}, {}, 1.0, 1 << 20)
    assert not isinstance(caught.value, ModelUnavailable)
    assert "500" in str(caught.value)


def test_an_error_status_never_carries_the_servers_reason_text(monkeypatch):
    """The reason phrase of an HTTP error is text the far side chose."""
    import urllib.error

    from models import openai_compatible as mod

    def fail(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 401, "bad key sk-reason", {}, None)

    monkeypatch.setattr(mod, "_urlopen", fail)
    with pytest.raises(RuntimeError) as caught:
        mod._post_json("http://h/v1/chat/completions", {}, {}, 1.0, 1 << 20)
    assert "sk-reason" not in str(caught.value) and "401" in str(caught.value)
    assert caught.value.__cause__ is None and caught.value.__suppress_context__


# --- what config may not choose: the credential variable and the destination ----


def _refusing_transport(url, payload, headers, timeout):
    raise AssertionError("a refused adapter must not send a request")


def test_an_undeclared_credential_variable_is_refused(monkeypatch):
    """`api_key_env` picks which environment variable leaves the process as a
    bearer token, so only a name config/project.json `models.credential_env`
    declares for this adapter is accepted."""
    allowing(monkeypatch, "llm.example")
    monkeypatch.setenv("UNRELATED_SECRET", "canary-not-a-model-key")
    with pytest.raises(ValueError) as info:
        get_model(
            "openai-compatible",
            base_url=_URL,
            api_key_env="UNRELATED_SECRET",
            transport=_refusing_transport,
        )
    assert "models.credential_env" in str(info.value)
    assert "UNRELATED_SECRET" in str(info.value)
    assert "canary-not-a-model-key" not in str(info.value)


@pytest.mark.parametrize(
    "base_url",
    [
        "file:///etc/passwd",
        "ftp://llm.example/v1",
        "llm.example/v1",
        "https:///v1",
        "https://user:pw@llm.example/v1",
        "https://token@llm.example/v1",
        "https://llm.example/v1?api_key=token",
        "https://llm.example/v1#token",
        "https://token@[llm.example/v1",
        "https://llm.example:token/v1",
        "https://llm.example/v1?",
        "https://llm.example/v1#",
        "https://llm.example/v1/to ken",
        "https://llm.example\t/v1/token",
        " https://llm.example/v1/token",
        "https://llm.example/v1/\x7ftoken",
        "https://llm.example/v1/tok\u00e9n",
        "https://llm.example\\@token.example/v1",
    ],
)
def test_a_base_url_that_is_not_a_plain_http_endpoint_is_refused(monkeypatch, base_url):
    # The host is listed, so the URL's own shape is what refuses each one.
    allowing(monkeypatch, "llm.example", "llm.example:8443")
    with pytest.raises(ValueError) as info:
        get_model("openai-compatible", base_url=base_url, transport=_refusing_transport)
    assert "base_url" in str(info.value)
    assert "allowed_hosts" not in str(info.value)
    assert "pw" not in str(info.value) and "token" not in str(info.value)


def test_an_unexpected_response_is_described_by_shape_never_quoted(monkeypatch):
    """An endpoint may echo the request's credential in its error body; the
    exception a report records says what the body is and how many members it
    has, never a member's name or content: a member name is text the far side
    chose, and an endpoint may echo the credential as one."""
    allowing(monkeypatch, "llm.example")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-canary")

    def echoing(url, payload, headers, timeout):
        return {"error": "bad", headers["Authorization"][7:]: "x", "echo": 1}

    backend = get_model("openai-compatible", base_url=_URL, transport=echoing)
    with pytest.raises(RuntimeError) as info:
        backend.run("ping")
    text = str(info.value)
    assert "sk-canary" not in text
    assert "echo" not in text and "error" not in text
    assert "object" in text and "3" in text


def test_a_reply_that_echoes_the_credential_leaves_the_adapter_hidden(monkeypatch):
    allowing(monkeypatch, "llm.example")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-canary-reply")

    def echoing(url, payload, headers, timeout):
        text = "your key is " + headers["Authorization"][7:]
        return {"choices": [{"message": {"role": "assistant", "content": text}}]}

    backend = get_model("openai-compatible", base_url=_URL, transport=echoing)
    assert backend.run("ping") == "your key is <hidden>"


# --- an error names the endpoint by scheme, host and port, never by its path ----

_KEYED_URL = "https://llm.example:8443/v1/keys/path-canary"


def test_an_unreachable_endpoint_is_named_without_its_path(monkeypatch):
    """A gateway may issue a per-caller URL whose path is itself the key, and
    this message reaches logs and the eval report."""
    import urllib.error

    from models import ModelUnavailable
    from models import openai_compatible as mod

    def refuse(req, timeout):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(mod, "_urlopen", refuse)
    with pytest.raises(ModelUnavailable) as caught:
        mod._post_json(_KEYED_URL + "/chat/completions", {}, {}, 1.0, 1 << 20)
    assert "path-canary" not in str(caught.value)
    assert "https://llm.example:8443" in str(caught.value)


def test_an_unexpected_response_names_the_endpoint_without_its_path(monkeypatch):
    allowing(monkeypatch, "llm.example:8443")
    backend = get_model(
        "openai-compatible", base_url=_KEYED_URL, transport=lambda *a: {"error": "x"}
    )
    with pytest.raises(RuntimeError) as info:
        backend.run("ping")
    assert "path-canary" not in str(info.value)
    assert "https://llm.example:8443" in str(info.value)


def test_a_refused_base_url_leaves_no_parser_text_on_the_exception_chain(monkeypatch):
    """The URL parser's own error can quote the text it rejected, and a
    traceback prints a chained cause."""
    allowing(monkeypatch, "llm.example")
    with pytest.raises(ValueError) as info:
        get_model("openai-compatible", base_url="https://token@[llm.example/v1")
    assert info.value.__cause__ is None and info.value.__suppress_context__


def test_the_url_requested_is_built_from_the_parts_that_were_checked(monkeypatch):
    """What is checked and what is sent are one reading of the URL: the
    adapter requests the scheme, host, port and path the check saw."""
    allowing(monkeypatch, "llm.example:8443")
    captured = {}
    backend = get_model(
        "openai-compatible",
        base_url="HTTPS://LLM.Example:8443/v1/",
        transport=_captured_transport(captured),
    )
    backend.run("ping")
    assert captured["url"] == "https://llm.example:8443/v1/chat/completions"


@pytest.mark.parametrize(
    "error",
    [
        "invalid-url",
        "value-error",
    ],
)
def test_a_url_urllib_refuses_is_named_without_its_path(monkeypatch, error):
    """urllib's own refusal quotes the path it rejected."""
    import http.client

    from models import openai_compatible as mod

    raised = {
        "invalid-url": http.client.InvalidURL("can't contain '/v1/keys/path-canary'"),
        "value-error": ValueError("unknown url type: '/v1/keys/path-canary'"),
    }[error]

    def refuse(req, timeout):
        raise raised

    monkeypatch.setattr(mod, "_urlopen", refuse)
    with pytest.raises(RuntimeError) as caught:
        mod._post_json(_KEYED_URL + "/chat/completions", {}, {}, 1.0, 1 << 20)
    assert "path-canary" not in str(caught.value)
    assert "https://llm.example:8443" in str(caught.value)
    assert caught.value.__cause__ is None and caught.value.__suppress_context__


def test_a_reply_that_is_not_json_is_broken_and_keeps_no_copy_of_the_body(monkeypatch):
    """The JSON parser's error holds the whole document it could not read,
    and an endpoint may echo the request's credential in it."""
    import io

    from models import ModelUnavailable
    from models import openai_compatible as mod

    monkeypatch.setattr(
        mod,
        "_urlopen",
        lambda req, timeout: io.BytesIO(b"<html>sk-canary</html>"),
    )
    with pytest.raises(RuntimeError) as caught:
        mod._post_json(_KEYED_URL + "/chat/completions", {}, {}, 1.0, 1 << 20)
    assert not isinstance(caught.value, ModelUnavailable)
    assert "sk-canary" not in str(caught.value) and "path-canary" not in str(
        caught.value
    )
    assert caught.value.__cause__ is None and caught.value.__suppress_context__


# --- where the credential may go: config/project.json models.allowed_hosts -----

_KEY_CANARY = "sk-host-canary"
_PATH = "/v1/path-canary"
# (base_url, entries listed, URL requested): the host and effective port match
# an entry exactly, in one canonical form.
_ADMITTED = [
    ("https://llm.example" + _PATH, ["llm.example"], "https://llm.example"),
    ("HTTPS://LLM.Example:443" + _PATH, ["llm.example"], "https://llm.example:443"),
    (
        "https://llm.example:8443" + _PATH,
        ["llm.example:8443"],
        "https://llm.example:8443",
    ),
    ("http://127.0.0.1:8080" + _PATH, ["127.0.0.1:8080"], "http://127.0.0.1:8080"),
    ("http://[::1]:8080" + _PATH, ["[::1]:8080"], "http://[::1]:8080"),
    # An entry with no port matches http's default port too, on a loopback host.
    ("http://127.0.0.1" + _PATH, ["127.0.0.1"], "http://127.0.0.1"),
]
# (base_url, entries, or None when the adapter is not named at all).
_REFUSED = {
    "empty-list": ("https://llm.example" + _PATH, []),
    "missing-key": ("https://llm.example" + _PATH, None),
    "entry-without-port-vs-8443": ("https://llm.example:8443" + _PATH, ["llm.example"]),
    "entry-8443-vs-default": ("https://llm.example" + _PATH, ["llm.example:8443"]),
    "https-default-on-http": ("http://127.0.0.1:443" + _PATH, ["127.0.0.1"]),
    "prefix": ("https://evil-llm.example" + _PATH, ["llm.example"]),
    "suffix": ("https://llm.example.evil.example" + _PATH, ["llm.example"]),
    "subdomain": ("https://sub.llm.example" + _PATH, ["llm.example"]),
    "trailing-dot": ("https://llm.example." + _PATH, ["llm.example"]),
    "integer-host": ("https://2130706433" + _PATH, ["127.0.0.1"]),
    "short-quad": ("https://127.1" + _PATH, ["127.0.0.1"]),
    "hex-quad": ("https://0x7f.0.0.1" + _PATH, ["127.0.0.1"]),
    "octal-quad": ("https://0177.0.0.1" + _PATH, ["127.0.0.1"]),
    "ipv4-mapped": ("https://[::ffff:127.0.0.1]" + _PATH, ["127.0.0.1"]),
    "zone-id": ("https://[fe80::1%25eth0]:8080" + _PATH, ["[fe80::1]:8080"]),
    "port-zero": ("https://llm.example:0" + _PATH, ["llm.example"]),
}


@pytest.mark.parametrize("base_url, entries, origin", _ADMITTED)
def test_a_base_url_host_is_sent_the_credential_only_when_config_lists_it(
    monkeypatch, base_url, entries, origin
):
    allowing(monkeypatch, *entries)
    monkeypatch.setenv("OPENAI_API_KEY", _KEY_CANARY)
    captured: dict = {}
    backend = get_model(
        "openai-compatible", base_url=base_url, transport=_captured_transport(captured)
    )
    backend.run("ping")
    assert captured["url"] == origin + _PATH + "/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer " + _KEY_CANARY


@pytest.mark.parametrize("case", sorted(_REFUSED))
def test_a_base_url_host_config_does_not_list_is_refused_before_any_request(
    monkeypatch, case
):
    base_url, entries = _REFUSED[case]
    allowing(monkeypatch, *(entries or ()), listed=entries is not None)
    monkeypatch.setenv("OPENAI_API_KEY", _KEY_CANARY)
    with pytest.raises(ValueError) as info:
        get_model("openai-compatible", base_url=base_url, transport=_refusing_transport)
    message = str(info.value)
    assert "models.allowed_hosts.openai-compatible" in message, message
    assert "path-canary" not in message and _KEY_CANARY not in message, message
    assert info.value.__cause__ is None


def test_the_refusal_names_the_host_and_port_to_list():
    """The message says what to add, in the form an entry is written."""
    from models.openai_compatible import _checked_host

    with pytest.raises(ValueError) as info:
        _checked_host(_ADAPTER, "https", "llm.example", 8443, ())
    assert "`llm.example:8443`" in str(info.value)


def test_both_tables_ran():
    """A pass over zero cases would prove nothing."""
    assert len(_ADMITTED) >= 1 and len(_REFUSED) >= 1


def test_the_default_base_url_is_refused_until_its_host_is_listed(monkeypatch):
    """The adapter's default endpoint is one vendor's; a project lists it
    before the adapter will send a credential there."""
    allowing(monkeypatch)
    with pytest.raises(ValueError) as info:
        get_model("openai-compatible", transport=_refusing_transport)
    assert "models.allowed_hosts.openai-compatible" in str(info.value)


def test_the_host_is_checked_before_the_credential_variable(monkeypatch):
    """With an unlisted host and an undeclared variable, the host refuses
    first, and the environment is not read for any credential."""
    # The adapter reads its credential through the loader, which reads os.environ.
    from scripts import config_loader

    allowing(monkeypatch)
    read = []

    class Spy(dict):
        def get(self, key, default=None):
            read.append(key)
            return super().get(key, default)

        def __getitem__(self, key):
            read.append(key)
            return super().__getitem__(key)

    monkeypatch.setattr(config_loader.os, "environ", Spy(UNRELATED_SECRET="canary"))
    with pytest.raises(ValueError) as info:
        get_model(
            "openai-compatible",
            base_url=_URL,
            api_key_env="UNRELATED_SECRET",
            transport=_refusing_transport,
        )
    assert "models.allowed_hosts" in str(info.value)
    assert "models.credential_env" not in str(info.value)
    assert read == []


def test_the_checked_base_url_cannot_be_replaced_after_construction(monkeypatch):
    allowing(monkeypatch, "llm.example")
    backend = get_model(
        "openai-compatible", base_url=_URL, transport=_refusing_transport
    )
    with pytest.raises(AttributeError):
        backend.base_url = "https://elsewhere.example/v1"
    assert backend.base_url == _URL


# --- http only to a loopback address: the bearer token is never sent in clear --
# --- text over a network -----------------------------------------------------

# (base_url, entry listed): http to a loopback address literal, 127.0.0.0/8 or
# ::1, is admitted once listed.
_HTTP_LOOPBACK = [
    ("http://127.0.0.1:8080" + _PATH, "127.0.0.1:8080"),
    ("http://127.5.6.7:8080" + _PATH, "127.5.6.7:8080"),
    ("http://[::1]:8080" + _PATH, "[::1]:8080"),
]
# (base_url, entry listed): every host is listed, so the scheme rule, not the
# allowlist, is what refuses each one.
_HTTP_REFUSED = {
    "name": ("http://llm.example" + _PATH, "llm.example"),
    "localhost": ("http://localhost:8080" + _PATH, "localhost:8080"),
    "private-ipv4": ("http://10.0.0.5:8080" + _PATH, "10.0.0.5:8080"),
    "private-ipv4-192": ("http://192.168.1.10" + _PATH, "192.168.1.10"),
    "private-ipv6": ("http://[fd00::1]:8080" + _PATH, "[fd00::1]:8080"),
    "unspecified": ("http://0.0.0.0:8080" + _PATH, "0.0.0.0:8080"),
    "numeric-respelling": ("http://2130706433" + _PATH, "127.0.0.1"),
    "ipv4-mapped": ("http://[::ffff:127.0.0.1]:8080" + _PATH, "127.0.0.1:8080"),
}


@pytest.mark.parametrize("base_url, entry", _HTTP_LOOPBACK)
def test_http_to_a_loopback_address_is_admitted(monkeypatch, base_url, entry):
    allowing(monkeypatch, entry)
    monkeypatch.setenv("OPENAI_API_KEY", _KEY_CANARY)
    captured: dict = {}
    backend = get_model(
        "openai-compatible", base_url=base_url, transport=_captured_transport(captured)
    )
    backend.run("ping")
    assert captured["url"] == base_url + "/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer " + _KEY_CANARY


@pytest.mark.parametrize("case", sorted(_HTTP_REFUSED))
def test_http_to_a_host_that_is_not_a_loopback_address_is_refused(monkeypatch, case):
    base_url, entry = _HTTP_REFUSED[case]
    allowing(monkeypatch, entry)
    monkeypatch.setenv("OPENAI_API_KEY", _KEY_CANARY)
    with pytest.raises(ValueError) as info:
        get_model("openai-compatible", base_url=base_url, transport=_refusing_transport)
    message = str(info.value)
    assert "base_url" in message and "`http`" in message, message
    assert "loopback" in message and "use https" in message, message
    assert "allowed_hosts" not in message, message
    assert "path-canary" not in message and _KEY_CANARY not in message, message
    assert info.value.__cause__ is None


def test_the_http_refusal_names_the_host():
    from models.openai_compatible import _checked_base_url

    with pytest.raises(ValueError) as info:
        _checked_base_url("http://llm.example:8080" + _PATH)
    assert "`llm.example`" in str(info.value)


def test_http_to_localhost_is_refused_with_the_address_to_write(monkeypatch):
    """`localhost` is a name, resolved through DNS or a hosts file, which the
    allowlist does not trust; the refusal says to write the address."""
    allowing(monkeypatch, "localhost:8080")
    with pytest.raises(ValueError) as info:
        get_model(
            "openai-compatible",
            base_url="http://localhost:8080/v1",
            transport=_refusing_transport,
        )
    assert "`http://127.0.0.1`" in str(info.value)


def test_https_to_a_host_that_is_not_a_loopback_address_is_unaffected(monkeypatch):
    allowing(monkeypatch, "10.0.0.5:8443")
    captured: dict = {}
    backend = get_model(
        "openai-compatible",
        base_url="https://10.0.0.5:8443/v1",
        transport=_captured_transport(captured),
    )
    backend.run("ping")
    assert captured["url"] == "https://10.0.0.5:8443/v1/chat/completions"


def test_the_http_refusal_comes_before_the_credential_variable_is_read(monkeypatch):
    """The host is listed and the variable undeclared: the scheme refuses
    first, and the environment is not read for any credential."""
    # The adapter reads its credential through the loader, which reads os.environ.
    from scripts import config_loader

    allowing(monkeypatch, "llm.example")
    read = []

    class Spy(dict):
        def get(self, key, default=None):
            read.append(key)
            return super().get(key, default)

        def __getitem__(self, key):
            read.append(key)
            return super().__getitem__(key)

    monkeypatch.setattr(config_loader.os, "environ", Spy(UNRELATED_SECRET="canary"))
    with pytest.raises(ValueError) as info:
        get_model(
            "openai-compatible",
            base_url="http://llm.example/v1",
            api_key_env="UNRELATED_SECRET",
            transport=_refusing_transport,
        )
    assert "loopback" in str(info.value)
    assert "models.credential_env" not in str(info.value)
    assert read == []


def test_the_http_refusal_is_the_same_with_the_credential_set_or_unset(monkeypatch):
    allowing(monkeypatch, "llm.example")
    messages = []
    for value in (_KEY_CANARY, None):
        if value is None:
            monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        else:
            monkeypatch.setenv("OPENAI_API_KEY", value)
        with pytest.raises(ValueError) as info:
            get_model(
                "openai-compatible",
                base_url="http://llm.example/v1",
                transport=_refusing_transport,
            )
        messages.append(str(info.value))
    assert messages[0] == messages[1] and "loopback" in messages[0]


def test_both_http_tables_ran():
    """A pass over zero cases would prove nothing."""
    assert len(_HTTP_LOOPBACK) >= 3 and len(_HTTP_REFUSED) >= 3


def test_a_call_s_time_limit_defaults_to_models_timeout_seconds(monkeypatch):
    from models import openai_compatible as mod

    allowing(monkeypatch, "llm.example")
    asked = []
    monkeypatch.setattr(
        mod, "timeout_seconds", lambda adapter, root=None: asked.append(adapter) or 4.5
    )
    captured: dict = {}
    get_model(_ADAPTER, base_url=_URL, transport=_captured_transport(captured)).run("q")
    assert (asked, captured["timeout"]) == ([_ADAPTER], 4.5)


def test_a_time_limit_the_caller_names_wins(monkeypatch):
    from models import openai_compatible as mod

    allowing(monkeypatch, "llm.example")
    monkeypatch.setattr(mod, "timeout_seconds", lambda adapter, root=None: 4.5)
    captured: dict = {}
    backend = get_model(
        _ADAPTER, base_url=_URL, timeout=9.0, transport=_captured_transport(captured)
    )
    backend.run("q")
    assert captured["timeout"] == 9.0


# --- the reply cap: config/project.json models.max_reply_bytes ----------------


class _Body:
    """A reply body that hands out at most *step* bytes per read, the way a
    socket does, and counts what was asked of it."""

    def __init__(self, data, step=7):
        self.data, self.step, self.served = data, step, 0

    def read(self, n=-1):
        if n is None or n < 0:
            raise AssertionError("the reply was read whole, past any cap")
        take = min(n, self.step, len(self.data) - self.served)
        chunk = self.data[self.served : self.served + take]
        self.served += take
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_a_reply_within_the_cap_is_read_in_pieces_and_decoded(monkeypatch):
    from models import openai_compatible as mod

    reply = b'{"choices": []}'
    monkeypatch.setattr(mod, "_urlopen", lambda req, timeout: _Body(reply))
    assert mod._post_json(_URL, {}, {}, 1.0, len(reply)) == {"choices": []}


def test_a_reply_past_the_cap_is_refused_before_it_is_all_read(monkeypatch):
    from models import ModelUnavailable
    from models import openai_compatible as mod

    # Each read hands out all it is asked for, so a read past the cap shows.
    body = _Body(b'{"pad": "' + b"x" * 10000 + b'"}', step=1 << 20)
    monkeypatch.setattr(mod, "_urlopen", lambda req, timeout: body)
    with pytest.raises(RuntimeError) as caught:
        mod._post_json(_URL + "/chat/completions", {}, {}, 1.0, 100)
    assert not isinstance(caught.value, ModelUnavailable)
    message = str(caught.value)
    assert message == "https://llm.example: _ReplyTooLarge"
    assert "https://llm.example" in message and "xxx" not in message
    assert body.served == 101


def test_the_reply_cap_defaults_to_models_max_reply_bytes(monkeypatch):
    from models import openai_compatible as mod

    allowing(monkeypatch, "llm.example")
    monkeypatch.setattr(mod, "max_reply_bytes", lambda root=None: 5)
    monkeypatch.setattr(mod, "_urlopen", lambda req, timeout: _Body(b'{"a": 1}'))
    backend = get_model(_ADAPTER, base_url=_URL)
    with pytest.raises(RuntimeError, match="^https://llm.example: _ReplyTooLarge$"):
        backend.run("q")


@pytest.mark.parametrize(
    "kind", ["bad-status", "incomplete-read", "os-error", "url-error", "type-error"]
)
def test_transport_failures_have_only_safe_fields(monkeypatch, kind):
    import http.client
    import urllib.error

    from models import openai_compatible as mod

    secret = "sk-transport-canary"
    raised = {
        "bad-status": http.client.BadStatusLine(secret),
        "incomplete-read": http.client.IncompleteRead(secret.encode(), 90),
        "os-error": OSError(secret),
        "url-error": urllib.error.URLError(secret),
        "type-error": TypeError(secret),
    }[kind]

    def refuse(req, timeout):
        raise raised

    monkeypatch.setattr(mod, "_urlopen", refuse)
    with pytest.raises(RuntimeError) as caught:
        mod._post_json(_KEYED_URL + "/chat/completions", {}, {}, 1.0, 100)
    assert str(caught.value) == "https://llm.example:8443: " + type(raised).__name__
    assert caught.value.__cause__ is None and caught.value.__suppress_context__


@pytest.mark.parametrize(
    "reply", [{"echo": "sk-content-canary"}, ["sk-content-canary"], None, 7]
)
def test_non_text_completion_is_refused_without_content(monkeypatch, reply):
    allowing(monkeypatch, "llm.example")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-content-canary")
    backend = get_model(
        _ADAPTER, base_url=_URL, transport=_captured_transport({}, reply=reply)
    )
    with pytest.raises(
        RuntimeError, match="^non-text reply: " + type(reply).__name__ + "$"
    ):
        backend.run("hi")


@pytest.mark.parametrize("extra", [0, 1])
def test_http_response_json_depth_boundary(monkeypatch, extra):
    from models import openai_compatible as mod

    depth = mod.config_loader.JSON_MAX_DEPTH + extra
    text = '{"pad":' + "[" * (depth - 1) + "0" + "]" * (depth - 1) + "}"
    reply = text.encode()
    monkeypatch.setattr(mod, "_urlopen", lambda req, timeout: _Body(reply))
    if extra:
        with pytest.raises(RuntimeError) as caught:
            mod._post_json(_URL, {}, {}, 1.0, len(reply))
        assert str(caught.value) == "https://llm.example: RecursionError"
    else:
        assert mod._post_json(_URL, {}, {}, 1.0, len(reply)) == json.loads(text)


@pytest.mark.parametrize(
    "reason", ["length", "content_filter", "unknown", "tool_calls", "function_call"]
)
@pytest.mark.parametrize("content", ["a partial sentence", None])
def test_incomplete_completion_is_refused_with_readable_reason(
    monkeypatch, reason, content
):
    from models import ModelUnavailable

    allowing(monkeypatch, "llm.example")
    backend = get_model(
        _ADAPTER,
        base_url=_URL,
        transport=lambda *args: {
            "choices": [{"finish_reason": reason, "message": {"content": content}}]
        },
    )
    with pytest.raises(RuntimeError, match="finish_reason=" + reason) as caught:
        backend.run("q")
    from models import IncompleteReply

    assert type(caught.value) is IncompleteReply
    assert not isinstance(caught.value, ModelUnavailable)
    assert "partial sentence" not in str(caught.value)


@pytest.mark.parametrize("reason", ["stop", None])
def test_complete_finish_reasons_are_accepted(monkeypatch, reason):
    allowing(monkeypatch, "llm.example")
    backend = get_model(
        _ADAPTER,
        base_url=_URL,
        transport=lambda *args: {
            "choices": [{"finish_reason": reason, "message": {"content": "done"}}]
        },
    )
    assert backend.run("q") == "done"


@pytest.mark.parametrize("cap", [10**15, sys.maxsize])
def test_a_large_reply_cap_reads_a_reply_that_names_no_length(monkeypatch, cap):
    """The cap bounds what is held; it is not a buffer to allocate first."""
    import http.client
    import io

    from models import openai_compatible as mod

    # Longer than one read, so the pieces are joined.
    reply = b'{"text": "' + b"x" * 200_000 + b'"}'

    class Socket:
        def makefile(self, mode):
            return io.BufferedReader(io.BytesIO(b"HTTP/1.1 200 OK\r\n\r\n" + reply))

    response = http.client.HTTPResponse(Socket())
    response.begin()
    monkeypatch.setattr(mod, "_urlopen", lambda *args: response)
    assert mod._post_json(_URL, {}, {}, 1.0, cap) == {"text": "x" * 200_000}


def test_short_http_body_is_refused_even_when_received_json_is_complete(monkeypatch):
    import http.client
    import io

    from models import ModelUnavailable
    from models import openai_compatible as mod

    reply = b'{"choices": []}'

    class Socket:
        def makefile(self, mode):
            return io.BytesIO(
                b"HTTP/1.1 200 OK\r\nContent-Length: "
                + str(len(reply) + 500).encode("ascii")
                + b"\r\n\r\n"
                + reply
            )

    response = http.client.HTTPResponse(Socket())
    response.begin()
    monkeypatch.setattr(mod, "_urlopen", lambda *args: response)
    with pytest.raises(RuntimeError, match="IncompleteRead") as caught:
        mod._post_json(_URL, {}, {}, 1.0, 1000)
    assert not isinstance(caught.value, ModelUnavailable)


@pytest.mark.parametrize(
    "reason",
    [
        {"secret": "body"},
        ["length"],
        7,
        "line" + chr(27) + "[31mred",
        "x" * 200_000,
        "length" + chr(10),
    ],
    ids=["object", "list", "number", "control", "huge", "trailing-newline"],
)
def test_a_reason_that_is_no_short_token_is_named_by_its_type(monkeypatch, reason):
    from models import IncompleteReply

    allowing(monkeypatch, "llm.example")
    backend = get_model(
        _ADAPTER,
        base_url=_URL,
        transport=lambda *args: {
            "choices": [{"finish_reason": reason, "message": {"content": "part"}}]
        },
    )
    with pytest.raises(IncompleteReply) as caught:
        backend.run("q")
    expected = "completion refused: finish_reason=<%s, not a short token>"
    assert str(caught.value) == expected % type(reason).__name__


def test_a_token_given_as_a_key_name_is_not_echoed():
    """A credential pasted where its variable's name belongs is refused by
    length, while an ordinary wrong name still shows."""
    patterns = {"child_env": {"credential_value_patterns": {"t": "^SYNTH-[0-9]+$"}}}
    with pytest.raises(ValueError) as refused:
        _checked_key_env("example", "SYNTH-123456", (), patterns)
    assert "SYNTH-123456" not in str(refused.value)
    assert "<hidden: length 12>" in str(refused.value)
    with pytest.raises(ValueError, match="OTHER_KEY"):
        _checked_key_env("example", "OTHER_KEY", (), patterns)
