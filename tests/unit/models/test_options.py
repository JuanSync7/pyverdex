"""
title: Unit — model adapter options from config
kind: tests
layer: backend
summary: config/project.json `models.options` maps an adapter to the `base_url` and `model` get_model builds it with, a caller's own argument winning one by one. An adapter get_model does not have, an option the adapter does not take, an option outside the two and a blank value are each a config_loader.WrongValue naming the entry, never ignored. A configured `base_url` meets the same host rule as an argument: one whose host `models.allowed_hosts` does not list is refused before any request and before the credential is read, and a listed one receives it. Every project is a scratch config; the shipped map is empty, so each adapter keeps its own defaults.
"""

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from models import get_model, openai_compatible, options  # noqa: E402
from scripts import child_env, config_loader  # noqa: E402

pytestmark = pytest.mark.unit

_HTTP = "openai-compatible"
_URL = "https://llm.example/v1"


@pytest.fixture
def project(tmp_path, monkeypatch):
    """project(options, hosts) makes get_model read a scratch config."""

    def build(configured, hosts=("llm.example",)):
        manifest = json.loads((_ROOT / config_loader.CONFIG_FILE).read_text("utf-8"))
        manifest["models"]["options"] = configured
        manifest["models"]["allowed_hosts"] = {_HTTP: list(hosts)}
        path = tmp_path / config_loader.CONFIG_FILE
        path.parent.mkdir()
        path.write_text(json.dumps(manifest), encoding="utf-8")
        monkeypatch.setattr(options, "_REPO", str(tmp_path))
        policy = child_env.load_policy(str(tmp_path))
        monkeypatch.setattr(openai_compatible, "load_policy", lambda root=None: policy)

    return build


def test_the_configured_endpoint_and_model_are_the_ones_called(project, monkeypatch):
    project({_HTTP: {"base_url": _URL, "model": "house-model"}})
    monkeypatch.setenv("OPENAI_API_KEY", "scratch-credential")
    seen = []

    def transport(url, payload, headers, timeout):
        seen.append((url, payload["model"], headers["Authorization"]))
        return {"choices": [{"message": {"content": "hi"}}]}

    assert get_model(_HTTP, transport=transport).run("hello") == "hi"
    assert seen == [
        (_URL + "/chat/completions", "house-model", "Bearer scratch-credential")
    ]


def test_an_unlisted_configured_host_is_refused_before_the_credential_is_read(
    project, monkeypatch
):
    project({_HTTP: {"base_url": "https://elsewhere.example/v1"}})
    monkeypatch.setattr(
        config_loader, "env", lambda *a, **k: pytest.fail("the credential was read")
    )
    with pytest.raises(ValueError, match=r"models\.allowed_hosts\.openai-compatible"):
        get_model(_HTTP, transport=lambda *a: pytest.fail("a request was made"))


def test_a_caller_s_argument_wins_and_leaves_the_other_option(project):
    project({_HTTP: {"base_url": _URL, "model": "house-model"}})
    backend = get_model(_HTTP, model="mine")
    assert (backend.base_url, backend.model) == (_URL, "mine")


def test_the_cli_adapter_takes_a_configured_model(project):
    project({"claude-code-headless": {"model": "house-model"}})
    assert get_model().model == "house-model"


@pytest.mark.parametrize(
    "configured, said",
    [
        ({"openai_compatible": {"model": "m"}}, "openai_compatible"),
        ({"claude-code-headless": {"base_url": _URL}}, "base_url"),
        ({_HTTP: {"api_key": "sk-scratch"}}, _HTTP),
        ({_HTTP: {"model": " "}}, _HTTP),
        ({_HTTP: {"model": 4}}, _HTTP),
        ({_HTTP: "m"}, _HTTP),
        (["m"], "object"),
    ],
)
def test_an_option_nothing_would_use_is_refused_by_name(
    project, configured, said, capsys
):
    project(configured)
    with pytest.raises(config_loader.WrongValue) as caught:
        get_model("fake")
    (line,) = caught.value.lines
    assert "models.options" in line and said in line, line
    assert "sk-scratch" not in line
    assert line in capsys.readouterr().err


def test_the_shipped_map_is_empty_so_every_adapter_keeps_its_defaults():
    if not (_ROOT / "copier.yml").is_file():
        pytest.skip("a generated project: its options are its own")
    loaded = config_loader.read(str(_ROOT))
    assert loaded["models"]["options"] == {}
