"""
title: Unit — the REST app's cross-origin rule
kind: tests
layer: backend
summary: api/rest_fastapi/app.py answers a browser on another origin only when config/project.json `transports.rest.cors_origins` lists that origin, GET only; with an empty or absent list no answer names an origin, so a page elsewhere cannot read the API. The app is copied beside a scratch config and driven in process, so the project's own list decides nothing here. In the template, the shipped list admits the Astro dev server, whose `PUBLIC_API_BASE` flow calls the API across origins, and admits no other host.
"""

import json
import runpy
import sys
from pathlib import Path

import pytest

import optional_deps
from script_copy import copy_with_imports

optional_deps.importorskip("fastapi", extra="transport")
optional_deps.importorskip("httpx", extra="dev")

from fastapi.testclient import TestClient  # noqa: E402
from scripts import config_loader  # noqa: E402

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
# app.py loads the last two by path, which the helper does not follow.
_COPIED = [
    "api/rest_fastapi/app.py",
    "api/rest_fastapi/schemas.py",
    "scripts/import_paths.py",
]
_DEV = "http://localhost:4321"
_ALLOW = "access-control-allow-origin"


@pytest.fixture
def client(tmp_path, monkeypatch):
    """client(transports block) -> a TestClient over a copy of app.py whose
    config holds that block."""
    # app.py loads its DTO module under this name: contained here.
    monkeypatch.setitem(sys.modules, "_keel_rest_schemas", None)
    monkeypatch.delitem(sys.modules, "_keel_rest_schemas")

    def build(transports):
        api = tmp_path / "api" / "rest_fastapi"
        copy_with_imports(tmp_path, _ROOT, _COPIED)
        (tmp_path / "config").mkdir()
        (tmp_path / config_loader.CONFIG_FILE).write_text(
            json.dumps({"name": "cors-test", "transports": transports}),
            encoding="utf-8",
        )
        return TestClient(runpy.run_path(str(api / "app.py"))["app"])

    return build


def _get(client, origin):
    answer = client.get("/health", headers={"origin": origin})
    assert answer.status_code == 200
    return answer.headers.get(_ALLOW)


@pytest.mark.parametrize("transports", [{}, {"rest": {"cors_origins": []}}])
def test_no_origin_is_allowed_unless_one_is_listed(client, transports):
    assert _get(client(transports), _DEV) is None


def test_only_a_listed_origin_is_allowed_and_only_to_get(client):
    api = client({"rest": {"cors_origins": [_DEV]}})
    assert _get(api, _DEV) == _DEV
    for other in ("http://localhost:4322", "http://127.0.0.1:4321", "null"):
        assert _get(api, other) is None, other
    post = api.options(
        "/things",
        headers={"origin": _DEV, "access-control-request-method": "POST"},
    )
    assert post.status_code == 400
    assert "POST" not in post.headers["access-control-allow-methods"]


def test_every_origin_is_a_choice_the_project_writes(client):
    assert _get(client({"rest": {"cors_origins": ["*"]}}), "https://x.example") == "*"


@pytest.mark.parametrize(
    "origins",
    [
        "http://localhost:4321",
        ["localhost:4321"],
        ["http://localhost:4321/"],
        ["http://Localhost:4321"],
        ["https://site.example/app"],
        ["https://*.site.example"],
        ["https://user:pw@site.example"],
        ["https://site.example?x"],
        ["https://site.example:443"],
        ["http://site.example:80"],
        ["https://site.example:0"],
        ["ftp://site.example"],
        ["http://"],
        ["*", "https://site.example"],
        ["https://site.example", "https://site.example"],
        [""],
        None,
    ],
)
def test_an_entry_no_browser_sends_as_an_origin_is_refused(client, origins):
    """Each would match no request, so the page it was written for stays
    blocked with nothing saying why."""
    with pytest.raises(config_loader.ConfigError, match=r"transports\.rest\.cors_"):
        client({"rest": {"cors_origins": origins}})


def test_the_shipped_list_admits_the_docs_dev_server_and_no_other_host():
    if not (_ROOT / "copier.yml").is_file():
        pytest.skip("a generated project: the list is the project's own")
    assert config_loader.cors_origins(str(_ROOT)) == (_DEV, "http://127.0.0.1:4321")
