"""
title: Unit — AAD router authentication
summary: Declared authentication requires a caller-supplied dependency that runs before the surface; the unauthenticated default stays public.
"""

from unittest.mock import Mock

import pytest

import optional_deps

optional_deps.importorskip("fastapi", extra="transport")
optional_deps.importorskip("httpx", extra="dev")

from api.rest_fastapi.aad import build_aad_router  # noqa: E402
from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.agent_surface import AgentCard, AgentReply, AgentSurface  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.fixture
def surface():
    surface = Mock(spec=AgentSurface)
    surface.card.return_value = AgentCard(slug="auth-test", name="Auth test")
    surface.ask.return_value = AgentReply(answer="accepted")
    surface.health.return_value = {"status": "ok"}
    return surface


@pytest.mark.parametrize("auth_kind", ["api_key", "bearer"])
def test_declared_auth_requires_dependency(surface, auth_kind):
    with pytest.raises(ValueError, match="auth_dependency"):
        build_aad_router(surface, auth_kind=auth_kind)
    surface.ask.assert_not_called()


@pytest.mark.parametrize("auth_kind", ["api_key", "bearer"])
def test_rejected_dependency_prevents_ask(surface, auth_kind):
    def reject():
        raise HTTPException(status_code=401, detail="credentials required")

    app = FastAPI()
    app.include_router(
        build_aad_router(surface, auth_kind=auth_kind, auth_dependency=reject)
    )
    with TestClient(app) as client:
        response = client.post("/ask", json={"question": "hello"})
        assert response.status_code == 401
        assert response.json() == {"detail": "credentials required"}
    surface.ask.assert_not_called()


@pytest.mark.parametrize("auth_kind", ["api_key", "bearer"])
def test_passing_dependency_allows_ask(surface, auth_kind):
    calls = []

    async def accept():
        calls.append("authenticated")

    def answer(question):
        assert calls == ["authenticated"]
        return AgentReply(answer=question)

    surface.ask.side_effect = answer
    app = FastAPI()
    app.include_router(
        build_aad_router(surface, auth_kind=auth_kind, auth_dependency=accept)
    )
    with TestClient(app) as client:
        response = client.post("/ask", json={"question": "hello"})
        assert response.status_code == 200
        assert response.json()["answer"] == "hello"
        descriptor = client.get("/.well-known/aion-agent.json")
        assert descriptor.json()["transport"]["auth"]["kind"] == auth_kind
        assert client.get("/health").status_code == 200
        assert calls == ["authenticated"]
    surface.ask.assert_called_once_with("hello")


def test_none_default_is_public(surface):
    app = FastAPI()
    app.include_router(build_aad_router(surface))
    with TestClient(app) as client:
        response = client.post("/ask", json={"question": "hello"})
        assert response.status_code == 200
        assert response.json()["answer"] == "accepted"
        descriptor = client.get("/.well-known/aion-agent.json")
        assert descriptor.json()["transport"]["auth"]["kind"] == "none"
    surface.ask.assert_called_once_with("hello")


def test_none_refuses_dependency(surface):
    with pytest.raises(ValueError, match="auth_kind"):
        build_aad_router(surface, auth_kind="none", auth_dependency=lambda: None)


@pytest.mark.parametrize("auth_kind", ["basic", "API_KEY", ""])
def test_unknown_auth_kind_is_refused(surface, auth_kind):
    with pytest.raises(ValueError, match="auth_kind"):
        build_aad_router(surface, auth_kind=auth_kind, auth_dependency=lambda: None)
