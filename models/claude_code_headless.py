"""
title: Claude Code headless backend
layer: backend
public_api: no
summary: Runs a prompt, given on stdin, via the Claude Code CLI in headless mode, text-only by construction: the argv disables every built-in tool (`--tools ""`), ignores user, project and local settings files (`--restricted`), hooks, plugins, skills and CLAUDE.md (`--safe-mode`) and MCP servers (`--strict-mcp-config`), denies any permission prompt (`--permission-prompts none`) and saves no session, and the child's working directory is an empty temporary directory removed after the call, so what the model may do is decided here and never by the settings the CLI finds; the CLI's help documents no flag that caps turns, and with no tool a call is one turn. The credential value the child was handed is replaced by `<hidden>` in its stderr and stdout before either leaves (models/redaction.py). A stderr carrying a house credential shape on any line (scripts/child_env.py carries_credential with the loaded policy, judged line by line) is hidden whole before the error takes its first 500 characters. It runs through scripts/resource_limits.py run_bounded, with the allowlisted environment plus the credential names config/project.json `models.credential_env` declares for this adapter (scripts/child_env.py). The CLI runs in a session of its own for at most `models.timeout_seconds.claude-code-headless` seconds, with at most `models.max_reply_bytes` bytes on each stream (models/limits.py); past either its whole session is sent SIGKILL and the call is ChildTimedOut or ChildOutputTooLarge, both RuntimeError naming the key. An explicitly relative binary is resolved against the caller's directory before changing cwd; a bare name uses PATH. Non-text stdout is refused by type name only. A missing binary, or one this user may not run, is ModelUnavailable (absent); a path through a file is absent too; other start errors raise public ModelStartError with the error code; a non-zero exit is RuntimeError (broken); a broken allowlist is ChildEnvError, never ModelUnavailable.
"""

from __future__ import annotations

import errno
import tempfile
from pathlib import Path

from scripts.child_env import carries_credential, load_policy
from scripts.resource_limits import run_bounded

from .contracts import ModelBackend, ModelStartError, ModelUnavailable
from .limits import max_reply_bytes, timeout_seconds
from .redaction import HIDDEN, declared_secrets, redact

__all__ = ["ClaudeCodeHeadless"]

# How much of a failing CLI's stderr an error carries: enough to name the
# failure, short enough that one stack trace cannot fill a report.
_STDERR_CHARS = 500

# What makes a call text-only, one flag per line of the CLI's own `--help`. The
# flags are fixed here and not configurable: the calling agent's prompt says it
# cannot run tools or write files, and these are what make that true whatever
# user settings, project `.claude/` or MCP configuration the host holds.
_TEXT_ONLY = (
    # `--tools`: "Built-in tools to make available: "" for none". With no tool
    # the model has nothing to take a second turn for, so one counted call is
    # one turn; the help documents no flag that caps turns, so none is passed.
    "--tools",
    "",
    # `--restricted`: "removes the built-in tools that run commands or code ...
    # and ignores user, project and local settings files".
    "--restricted",
    # `--safe-mode`: "Start with all customizations (CLAUDE.md, skills,
    # installed plugins, hooks, MCP servers, custom commands and agents ...)
    # disabled".
    "--safe-mode",
    # `--strict-mcp-config`: "Only use MCP servers from --mcp-config", and none
    # is passed.
    "--strict-mcp-config",
    # `--permission-prompts none`: "anything that would prompt is denied
    # automatically", so nothing waits on a person who is not there.
    "--permission-prompts",
    "none",
    # `--no-session-persistence`: "Don't save sessions to disk".
    "--no-session-persistence",
)


class ClaudeCodeHeadless(ModelBackend):
    """Adapter that shells out to `claude -p` (headless, non-interactive).

    Replace flags/parsing to match your installed Claude Code version.
    API keys come from the environment, never from config files, and the CLI
    sees only the ones config/project.json `models.credential_env` names for
    this adapter: a cloud or forge credential in the parent stays there.
    """

    name = "claude-code-headless"

    def __init__(self, model: str = "claude-opus-4-8", binary: str = "claude"):
        self.model = model
        self.binary = binary

    def run(self, prompt: str, **opts) -> str:
        secrets = declared_secrets(self.name)
        # A bare name uses PATH; an explicit path belongs to the caller's cwd,
        # not to the empty directory used to isolate the CLI's settings.
        binary = (
            str(Path(self.binary).absolute()) if "/" in self.binary else self.binary
        )
        # The prompt goes on stdin, which `claude -p` reads when no argument
        # names one: an argument holds at most 128 KiB on Linux, takes no NUL
        # byte, and is readable by every user of the host.
        cmd = [binary, "-p", "--model", self.model, *_TEXT_ONLY]
        # A broken allowlist is ChildEnvError, which is no OSError: a config
        # defect a caller must see, never an absent model it may skip.
        # An empty directory of its own: a CLI that finds a project there
        # would read its CLAUDE.md and settings, which are not this call's.
        try:
            isolated = tempfile.TemporaryDirectory(prefix="keel-headless-")
        except OSError as exc:
            raise ModelStartError(
                "no temporary directory for the model process (%s)"
                % errno.errorcode.get(exc.errno or 0, type(exc).__name__)
            ) from None
        with isolated as empty:
            try:
                proc = run_bounded(
                    cmd,
                    timeout_seconds(self.name),
                    max_reply_bytes(),
                    cwd=empty,
                    stdin_text=prompt,
                    credentials_for=self.name,
                    timeout_source="config/project.json models.timeout_seconds.%s"
                    % self.name,
                    output_source="config/project.json models.max_reply_bytes",
                )
            except (FileNotFoundError, NotADirectoryError) as exc:
                # Absent, not broken: nothing to run here. A doer that catches this
                # says so and exits 0; a traceback would read as a failed run.
                raise ModelUnavailable(
                    f"claude binary {self.binary!r} is not on PATH -- install Claude "
                    "Code, or select another backend (`models/`, e.g. `fake`)"
                ) from exc
            except PermissionError as exc:
                raise ModelUnavailable(f"cannot start {self.binary!r}: {exc}") from exc
            except OSError as exc:
                # The binary is there and may be run, so this is a defect to show,
                # not an absence a caller skips with exit 0.
                raise ModelStartError(
                    "cannot run the model process (%s)"
                    % errno.errorcode.get(exc.errno or 0, type(exc).__name__)
                ) from None
        if proc.returncode != 0:
            # Present but failing: the run itself is the defect. Not swallowed.
            # The CLI's stderr is text the far side shaped and may echo the
            # credential it was handed: cut before it is bounded, so a value
            # split by the bound cannot survive as a prefix.
            policy = load_policy()
            shown = (
                HIDDEN
                if any(
                    carries_credential("stderr", part, policy)
                    for line in proc.stderr.splitlines()
                    # A pattern anchored to a whole value misses a key quoted
                    # inside a sentence, so each word is judged as well.
                    for part in (line, *line.split())
                )
                else redact(proc.stderr.strip(), secrets)
            )
            raise RuntimeError(
                "claude headless failed (exit %d): %s"
                % (proc.returncode, shown[:_STDERR_CHARS])
            )
        if not isinstance(proc.stdout, str):
            raise RuntimeError("non-text reply: %s" % type(proc.stdout).__name__)
        return redact(proc.stdout.strip(), secrets)
