"""
title: LLM backends for the judgment nodes
summary: Defines the LLMBackend interface with retry, an Anthropic API backend, a headless Claude Code backend that resumes one session, a fake backend for tests, and the factory that picks one from config.

Pluggable LLM backends for the judgment nodes, with cross-call memory.

Two real backends:

- :class:`AnthropicBackend` — the Anthropic API via ``langchain-anthropic``.
  Memory is a running message history kept on the instance.
- :class:`ClaudeCodeBackend` — the local ``claude`` CLI in headless mode
  (``claude -p ... --output-format json``). Memory is carried by Claude Code's
  own session: the first call seeds the system prompt + records the returned
  ``session_id``; subsequent calls ``--resume`` that session so the model sees
  the whole prior conversation. This is the "headless with memory between LLM
  calls" path.

One backend instance is created per engine run and shared across the
fix/generate/integrate nodes, so state accumulates across the whole run.

:class:`FakeBackend` is used by tests to exercise apply-mode without spending
tokens.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from abc import ABC, abstractmethod
from typing import Callable, Optional

from pyverdex.childenv import build_child_env

from .config import Config, ModelConfig
from .procenv import passthrough

# The adapter whose credential names the claude CLI child receives
# (config/project.json models.credential_env).
_CLAUDE_ADAPTER = "claude-code-headless"


class LLMBackend(ABC):
    """Abstract LLM backend with shared retry and backoff; subclasses implement one call and keep memory across calls."""

    name: str = "abstract"

    # diagnostics
    calls: int = 0
    # transient-failure retry policy (shared by every backend)
    max_attempts: int = 3
    retry_base_delay: float = 0.5  # seconds; exponential backoff

    @abstractmethod
    def _invoke_once(self, prompt: str, *, system: Optional[str] = None) -> str:
        """One real send; the backend retains conversational memory itself."""

    def invoke(self, prompt: str, *, system: Optional[str] = None) -> str:
        """Send a prompt with bounded retries on transient failure.

        Any exception from ``_invoke_once`` is retried up to ``max_attempts``
        with exponential backoff, then re-raised as a single clean error. The
        ``calls`` counter is bumped only on success. Memory-mutating side effects
        live in ``_invoke_once`` and happen only after the underlying call
        succeeds, so a retry never double-records history.
        """
        last: Optional[BaseException] = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                result = self._invoke_once(prompt, system=system)
            except Exception as exc:  # noqa: BLE001 - transient API/CLI failure
                last = exc
                if attempt < self.max_attempts:
                    time.sleep(self.retry_base_delay * (2 ** (attempt - 1)))
                continue
            self.calls += 1
            return result
        raise RuntimeError(
            f"{self.name} backend failed after {self.max_attempts} attempt(s): {last}"
        ) from last


class AnthropicBackend(LLMBackend):
    """Backend that calls the Anthropic API through langchain-anthropic and keeps a running message history."""

    name = "anthropic"

    def __init__(self, mc: ModelConfig) -> None:
        from langchain_anthropic import ChatAnthropic

        self._chat = ChatAnthropic(
            model=mc.model, temperature=mc.temperature, max_tokens=mc.max_tokens
        )
        self._history: list[tuple[str, str]] = []
        self._system_sent = False
        self.calls = 0

    def _invoke_once(self, prompt: str, *, system: Optional[str] = None) -> str:
        msgs: list[tuple[str, str]] = []
        send_system = bool(system) and not self._system_sent
        if send_system and system is not None:
            msgs.append(("system", system))
        msgs.extend(self._history)
        msgs.append(("human", prompt))
        resp = self._chat.invoke(msgs)  # may raise → retried, no state mutated yet
        content = resp.content
        if isinstance(content, list):
            text = "".join(
                b.get("text", "") if isinstance(b, dict) else str(b) for b in content
            )
        else:
            text = str(content)
        # only mutate memory after the call succeeds (so a retry can't double-record)
        if send_system:
            self._system_sent = True
        self._history.append(("human", prompt))
        self._history.append(("ai", text))
        return text


class ClaudeCodeBackend(LLMBackend):
    """Backend that runs the local claude CLI headless and resumes its session so later calls see earlier ones."""

    name = "claude-code"

    def __init__(self, mc: ModelConfig, *, timeout: float = 600.0) -> None:
        self._model = mc.claude_code_model  # None => use CLI default
        self._timeout = timeout
        self._session_id: Optional[str] = None
        self._bin = shutil.which("claude") or "claude"
        self.calls = 0

    def _invoke_once(self, prompt: str, *, system: Optional[str] = None) -> str:
        prompt = prompt.replace("\x00", "")  # NUL bytes are illegal in argv
        cmd = [self._bin, "-p", prompt, "--output-format", "json"]
        if self._model:
            cmd += ["--model", self._model]
        if self._session_id:
            cmd += ["--resume", self._session_id]
        elif system:
            cmd += ["--append-system-prompt", system.replace("\x00", "")]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=self._timeout,
            env=build_child_env(_CLAUDE_ADAPTER, extra=passthrough()),
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"claude headless failed rc={proc.returncode}: {proc.stderr[:300]}"
            )
        try:
            data = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"claude headless: non-JSON output ({exc}): {proc.stdout[:200]}"
            ) from exc
        if data.get("is_error"):
            raise RuntimeError(f"claude headless error: {data.get('result')}")
        # chain memory: remember the session so the next call resumes it
        self._session_id = data.get("session_id") or self._session_id
        result: str = data.get("result", "")
        return result


class FakeBackend(LLMBackend):
    """Deterministic backend for tests. ``responder(prompt) -> str``."""

    name = "fake"

    def __init__(self, responder: Callable[[str], str]) -> None:
        self._responder = responder
        self.prompts: list[str] = []
        self.calls = 0

    def _invoke_once(self, prompt: str, *, system: Optional[str] = None) -> str:
        self.prompts.append(prompt)
        return self._responder(prompt)


def backend_available(config: Config) -> bool:
    """Return True when the configured model provider can be used: an API key, the claude binary, or the fake provider."""
    provider = config.model.provider
    if provider == "anthropic":
        return bool(os.environ.get("ANTHROPIC_API_KEY"))
    if provider == "claude-code":
        return shutil.which("claude") is not None
    return provider == "fake"


def get_backend(config: Config) -> Optional[LLMBackend]:
    """Build a fresh, memory-carrying backend for one engine run (or None)."""
    if not backend_available(config):
        return None
    provider = config.model.provider
    if provider == "anthropic":
        return AnthropicBackend(config.model)
    if provider == "claude-code":
        return ClaudeCodeBackend(config.model)
    return None


__all__ = [
    "LLMBackend",
    "AnthropicBackend",
    "ClaudeCodeBackend",
    "FakeBackend",
    "get_backend",
    "backend_available",
]
