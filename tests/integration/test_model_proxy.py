"""
title: Integration — the model adapter and the environment's proxy
kind: tests
layer: backend
summary: models/openai_compatible.py is loaded with a loopback listener planted as the proxy of every scheme. An http endpoint is reached without it, so the credential never leaves the machine in clear text; an https endpoint is reached through its CONNECT tunnel, a request that names the host and port and never holds the key. No network beyond loopback.
"""

import contextlib
import importlib.util
import socket
import sys
import threading
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))

pytestmark = pytest.mark.integration


@contextlib.contextmanager
def _planted_proxy():
    """A loopback listener standing in for a proxy; yields (its URL, what each
    client sent). It answers every request 502, so no call succeeds through it."""
    seen = []
    listener = socket.create_server(("127.0.0.1", 0))

    def serve():
        while True:
            try:
                conn, _peer = listener.accept()
            except OSError:  # noqa: DROP001 -- the listener was shut down: the test is over
                return
            with conn:
                conn.settimeout(5)
                seen.append(conn.recv(65536).decode("latin-1"))
                conn.sendall(b"HTTP/1.0 502 planted\r\n\r\n")

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield "http://127.0.0.1:%d" % listener.getsockname()[1], seen
    finally:
        listener.shutdown(socket.SHUT_RDWR)
        listener.close()
        thread.join(5)
        assert not thread.is_alive(), "the proxy outlived its test"


def _post_with_the_proxy_set(monkeypatch, proxy, url):
    """POST a planted key to *url* from a fresh load of the adapter, since the
    opener reads the proxy variables once, at import."""
    from models import openai_compatible as mod

    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    for name in ("http_proxy", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, proxy)
    spec = importlib.util.spec_from_file_location("models._proxy_probe", mod.__file__)
    fresh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fresh)
    headers = {"Authorization": "Bearer planted-key"}
    with pytest.raises(RuntimeError):
        fresh._post_json(url, {"a": 1}, headers, 5.0, 1000)


def test_an_http_endpoint_is_reached_without_the_environments_proxy(monkeypatch):
    """http is admitted only to a loopback address so the key never leaves the
    machine in clear text; a proxy variable used to send it to the proxy."""
    with socket.create_server(("127.0.0.1", 0)) as closed:
        port = closed.getsockname()[1]
    with _planted_proxy() as (proxy, seen):
        _post_with_the_proxy_set(
            monkeypatch, proxy, "http://127.0.0.1:%d/v1/chat/completions" % port
        )
    assert seen == []


def test_an_https_endpoint_is_tunnelled_through_the_environments_proxy(monkeypatch):
    with _planted_proxy() as (proxy, seen):
        _post_with_the_proxy_set(
            monkeypatch, proxy, "https://api.example.test/v1/chat/completions"
        )
    (request,) = seen
    assert request.startswith("CONNECT api.example.test:443 ")
    assert "planted-key" not in request
