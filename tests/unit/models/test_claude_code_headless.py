"""
title: Unit — Claude Code headless backend (absent vs broken, and bounded)
kind: tests
layer: backend
summary: Mirrors models/claude_code_headless.py. The adapter runs `claude -p` through scripts/resource_limits.py run_bounded with the allowlisted environment plus the credential names config/project.json `models.credential_env` declares for it, so a planted cloud credential never reaches the CLI, and gives the prompt on stdin, whole at any size and with a NUL byte, never as an argument; a binary that is not on PATH or not executable is ModelUnavailable (absent — a caller may skip), one that fails to start for another reason or a run that exits non-zero is RuntimeError (broken — a caller must not), and a clean run returns the stripped stdout. The CLI's time limit is config/project.json `models.timeout_seconds.claude-code-headless` and its output cap `models.max_reply_bytes`: a CLI past either has its session ended and is a RuntimeError naming the key, never ModelUnavailable. A broken allowlist is a ChildEnvError, never ModelUnavailable. The credential value the child was handed is replaced by `<hidden>` in the CLI's stderr and stdout before either leaves the adapter. Each stderr line, and each word of it, is judged for house credential shapes before truncation; any match hides the whole diagnostic. The CLI is a stand-in Python script written into the test's own directory; no real CLI is started.
"""

import json
import os
import stat
import sys
import time
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from models import ModelUnavailable, get_model  # noqa: E402
from models import claude_code_headless as mod  # noqa: E402
from scripts import child_env, resource_limits  # noqa: E402

pytestmark = pytest.mark.unit


def _cli(tmp_path, body):
    """A stand-in for the CLI: an executable Python script running *body*, with
    its argv in `args`."""
    path = tmp_path / "claude-stand-in"
    path.write_text(
        "#!%s\nimport json, os, sys, time\nargs = sys.argv[1:]\n%s\n"
        % (sys.executable, body),
        encoding="utf-8",
    )
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


def _limits(monkeypatch, seconds=30.0, cap=1 << 20):
    monkeypatch.setattr(mod, "timeout_seconds", lambda adapter, root=None: seconds)
    monkeypatch.setattr(mod, "max_reply_bytes", lambda root=None: cap)


def test_a_missing_binary_is_unavailable_not_a_traceback(monkeypatch, tmp_path):
    _limits(monkeypatch)
    with pytest.raises(ModelUnavailable) as caught:
        get_model("claude-code-headless", binary=str(tmp_path / "absent")).run("hi")
    assert "not on PATH" in str(caught.value) and "fake" in str(caught.value)


def test_a_failing_run_is_a_runtime_error_and_not_unavailable(monkeypatch, tmp_path):
    """Present but broken must stay loud: a caller that skips on ModelUnavailable
    must NOT skip this."""
    _limits(monkeypatch)
    cli = _cli(tmp_path, "sys.stderr.write('boom'); sys.exit(2)")
    with pytest.raises(RuntimeError) as caught:
        get_model("claude-code-headless", binary=cli).run("hi")
    assert type(caught.value) is RuntimeError and "boom" in str(caught.value)


def test_a_clean_run_returns_the_stripped_answer_and_the_command_is_headless(
    monkeypatch, tmp_path
):
    _limits(monkeypatch)
    cli = _cli(tmp_path, "print('  ' + json.dumps([args, sys.stdin.read()]) + ' ')")
    answer = get_model("claude-code-headless", model="m1", binary=cli).run("q")
    argv, prompt = json.loads(answer)
    assert argv[:3] == ["-p", "--model", "m1"]
    assert prompt == "q"
    assert "q" not in argv  # other users can read a process's arguments


@pytest.mark.parametrize(
    "prompt",
    ["x" * (1 << 20) + "\u2603", "a\0b", "--tools default"],
    ids=["past-one-argument-and-a-pipe-buffer", "nul-byte", "looks-like-a-flag"],
)
def test_a_prompt_no_argument_can_carry_reaches_the_cli_whole(
    monkeypatch, tmp_path, prompt
):
    """One argument holds at most 128 KiB on Linux and no NUL byte: the first
    read as an absent CLI, which callers skip with exit 0, the second raised
    ValueError. The output first shows neither side waits on a full pipe."""
    _limits(monkeypatch, cap=1 << 23)
    cli = _cli(
        tmp_path,
        "sys.stdout.write(' ' * (1 << 20)); sys.stdout.flush()\n"
        "print(json.dumps([args, sys.stdin.buffer.read().decode('utf-8')]))",
    )
    argv, received = json.loads(
        get_model("claude-code-headless", binary=cli).run(prompt)
    )
    assert received == prompt
    assert prompt not in argv


def test_a_cli_that_may_not_be_run_is_unavailable(monkeypatch, tmp_path):
    _limits(monkeypatch)
    cli = tmp_path / "claude-stand-in"
    cli.write_text("#!/bin/sh\n", encoding="utf-8")
    cli.chmod(0o644)
    with pytest.raises(ModelUnavailable, match="cannot start"):
        get_model("claude-code-headless", binary=str(cli)).run("q")


def test_a_cli_that_is_there_and_cannot_start_is_broken_not_absent(
    monkeypatch, tmp_path
):
    """A caller skips an absent CLI and exits 0, so a start that fails for any
    other reason must not read as one: here a file of no format the kernel
    runs."""
    _limits(monkeypatch)
    cli = tmp_path / "claude-stand-in"
    cli.write_bytes(b"\x00not a program")
    cli.chmod(0o755)
    with pytest.raises(RuntimeError, match="cannot run") as caught:
        get_model("claude-code-headless", binary=str(cli)).run("q")
    assert not isinstance(caught.value, ModelUnavailable)


def _argv(tmp_path, monkeypatch):
    _limits(monkeypatch)
    cli = _cli(tmp_path, "print(json.dumps(args))")
    return json.loads(get_model("claude-code-headless", binary=cli).run("q"))


def test_the_cli_is_text_only_by_construction(monkeypatch, tmp_path):
    """The model may not read, write or run anything because the invocation
    says so, not because of whatever settings the CLI finds on the host."""
    argv = _argv(tmp_path, monkeypatch)
    assert argv[argv.index("--tools") + 1] == ""  # no built-in tool at all
    assert argv[argv.index("--permission-prompts") + 1] == "none"
    for flag in (
        "--restricted",  # ignores user, project and local settings files
        "--safe-mode",  # no hooks, plugins, skills or CLAUDE.md
        "--strict-mcp-config",  # no MCP server, none configured with it
        "--no-session-persistence",
    ):
        assert flag in argv


def test_the_cli_runs_in_an_empty_directory_that_is_removed_after(
    monkeypatch, tmp_path
):
    _limits(monkeypatch)
    cli = _cli(
        tmp_path,
        "print(json.dumps([os.getcwd(), os.listdir(os.getcwd())]))",
    )
    where, listing = json.loads(get_model("claude-code-headless", binary=cli).run("q"))
    assert listing == []
    assert Path(where) != Path.cwd() and Path(where) != _ROOT
    assert not Path(where).exists()


def test_the_cli_child_gets_the_allowlist_plus_this_adapters_credentials(
    monkeypatch, tmp_path
):
    _limits(monkeypatch)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key-one-long")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret-two")
    monkeypatch.setenv("KEEL_PLANTED_SECRET", "planted-three")
    # The reply is redacted, so the child says whether it holds the value
    # instead of echoing it.
    cli = _cli(
        tmp_path,
        "env = dict(os.environ); env['ANTHROPIC_API_KEY'] = "
        "env['ANTHROPIC_API_KEY'] == 'key-one-long'; print(json.dumps(env))",
    )
    env = json.loads(get_model("claude-code-headless", binary=cli).run("q"))
    assert env["ANTHROPIC_API_KEY"] is True and env["PATH"] == os.environ["PATH"]
    assert "AWS_SECRET_ACCESS_KEY" not in env and "KEEL_PLANTED_SECRET" not in env


def test_the_credential_never_leaves_the_adapter_in_an_error_or_a_reply(
    monkeypatch, tmp_path
):
    """The CLI's stderr and stdout are text the far side shaped: the credential
    value the adapter handed the child is replaced before either leaves."""
    _limits(monkeypatch)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key-canary-9")
    broken = _cli(
        tmp_path,
        "sys.stderr.write('rejected ' + os.environ['ANTHROPIC_API_KEY']); sys.exit(2)",
    )
    with pytest.raises(RuntimeError) as caught:
        get_model("claude-code-headless", binary=broken).run("q")
    assert "key-canary-9" not in str(caught.value) and "<hidden>" in str(caught.value)
    (tmp_path / "ok").mkdir()
    echoing = _cli(tmp_path / "ok", "print('echo ' + os.environ['ANTHROPIC_API_KEY'])")
    assert get_model("claude-code-headless", binary=echoing).run("q") == "echo <hidden>"


def test_a_cli_past_its_time_limit_is_ended_and_broken_not_absent(
    monkeypatch, tmp_path
):
    _limits(monkeypatch, seconds=1.0)
    cli = _cli(tmp_path, "time.sleep(60)")
    started = time.monotonic()
    with pytest.raises(resource_limits.ChildTimedOut) as caught:
        get_model("claude-code-headless", binary=cli).run("q")
    assert time.monotonic() - started < 15
    assert not isinstance(caught.value, ModelUnavailable)
    assert "models.timeout_seconds.claude-code-headless" in str(caught.value)


def test_a_cli_reply_past_the_cap_is_ended_and_refused(monkeypatch, tmp_path):
    _limits(monkeypatch, cap=100)
    cli = _cli(
        tmp_path, "sys.stdout.write('x' * 5000); sys.stdout.flush(); time.sleep(60)"
    )
    with pytest.raises(resource_limits.ChildOutputTooLarge) as caught:
        get_model("claude-code-headless", binary=cli).run("q")
    assert not isinstance(caught.value, ModelUnavailable)
    assert "models.max_reply_bytes" in str(caught.value)


def test_the_limits_default_to_this_adapter_s_configured_values(monkeypatch):
    asked = []

    def fake(argv, timeout, max_output_bytes, **kw):
        asked.append((timeout, max_output_bytes, kw["credentials_for"]))
        return resource_limits.subprocess.CompletedProcess(argv, 0, "ok", "")

    monkeypatch.setattr(
        mod,
        "timeout_seconds",
        lambda adapter, root=None: {"claude-code-headless": 12.0}[adapter],
    )
    monkeypatch.setattr(mod, "max_reply_bytes", lambda root=None: 34)
    monkeypatch.setattr(mod, "run_bounded", fake)
    assert get_model("claude-code-headless").run("q") == "ok"
    assert asked == [(12.0, 34, "claude-code-headless")]


def test_a_broken_allowlist_is_loud_and_not_unavailable(monkeypatch, tmp_path):
    """A caller that skips on ModelUnavailable must not skip a broken config."""
    _limits(monkeypatch)

    def broken(**_kw):
        raise child_env.ChildEnvError("config/project.json has no child_env block")

    monkeypatch.setattr(resource_limits, "build_child_env", broken)
    cli = _cli(tmp_path, "print('ok')")
    with pytest.raises(child_env.ChildEnvError):
        get_model("claude-code-headless", binary=cli).run("q")


def test_unavailable_is_a_runtime_error_so_old_callers_still_catch_it():
    assert issubclass(ModelUnavailable, RuntimeError)


def test_explicit_relative_binary_resolves_before_changing_cwd(monkeypatch):
    from types import SimpleNamespace

    caller = Path.cwd()
    seen = []

    def run(cmd, *args, **kwargs):
        seen.append((cmd[0], kwargs["cwd"]))
        return SimpleNamespace(returncode=0, stdout="ACK", stderr="")

    monkeypatch.setattr(mod, "run_bounded", run)
    assert get_model("claude-code-headless", binary="./bin/claude").run("q") == "ACK"
    assert seen[0][0] == str(caller / "bin/claude")
    assert seen[0][1] != str(caller)


@pytest.mark.parametrize("reply", [{"echo": "sk-content-canary"}, None, 7])
def test_non_text_cli_stdout_is_refused_without_content(monkeypatch, reply):
    from types import SimpleNamespace

    monkeypatch.setattr(
        mod,
        "run_bounded",
        lambda *a, **k: SimpleNamespace(returncode=0, stdout=reply, stderr=""),
    )
    with pytest.raises(
        RuntimeError, match="^non-text reply: " + type(reply).__name__ + "$"
    ):
        get_model("claude-code-headless").run("hi")


@pytest.mark.parametrize(
    "diagnostic",
    [
        "Authorization: Bearer undeclared-canary",
        "-----BEGIN PRIVATE KEY-----",
        "CLI failed\n-----BEGIN PRIVATE KEY-----\nkey material",
        "CLI failed\nBearer undeclared-canary-123\nretry later",
        "CLI failed\r\n" + "Aa12" * 10 + "\r\nretry later",
        "Invalid API key: " + "Aa12" * 10,
        "prefix " + "x" * 500 + " Authorization: Bearer undeclared-canary",
        pytest.param("x" * 200000, id="oversized-line"),
    ],
)
def test_failing_cli_hides_credential_shapes_before_truncation(
    monkeypatch: pytest.MonkeyPatch, diagnostic: str
) -> None:
    from types import SimpleNamespace

    monkeypatch.setattr(
        mod,
        "run_bounded",
        lambda *a, **k: SimpleNamespace(returncode=2, stdout="", stderr=diagnostic),
    )
    with pytest.raises(RuntimeError) as caught:
        get_model("claude-code-headless").run("hi")
    assert str(caught.value) == "claude headless failed (exit 2): <hidden>"


def test_oversized_stderr_keeps_the_child_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    monkeypatch.setattr(
        mod,
        "run_bounded",
        lambda *a, **k: SimpleNamespace(returncode=3, stdout="", stderr="x" * 200000),
    )
    with pytest.raises(
        RuntimeError, match=r"^claude headless failed \(exit 3\): <hidden>$"
    ):
        get_model("claude-code-headless").run("hi")


@pytest.mark.parametrize("number", [7, 5, 8, 12, 24])
def test_start_failure_other_than_absence_is_loud(monkeypatch, number):
    import errno

    from models import ModelStartError

    def broken(*args, **kwargs):
        raise OSError(number, "start failed")

    monkeypatch.setattr(mod, "run_bounded", broken)
    with pytest.raises(ModelStartError) as caught:
        get_model("claude-code-headless").run("q")
    assert errno.errorcode[number] in str(caught.value)
    assert number in (
        errno.E2BIG,
        errno.EIO,
        errno.ENOEXEC,
        errno.ENOMEM,
        errno.EMFILE,
    )


@pytest.mark.parametrize("number", [13, 20])
def test_non_executable_binary_is_unavailable(monkeypatch, number):
    def broken(*args, **kwargs):
        raise OSError(number, "cannot execute")

    monkeypatch.setattr(mod, "run_bounded", broken)
    with pytest.raises(ModelUnavailable):
        get_model("claude-code-headless").run("q")


def test_no_temporary_directory_is_a_start_error(monkeypatch):
    import errno

    from models import ModelStartError
    from models import claude_code_headless as mod

    def full(prefix):
        raise OSError(errno.ENOSPC, "no space left", "/private/path")

    monkeypatch.setattr(mod.tempfile, "TemporaryDirectory", full)
    with pytest.raises(ModelStartError, match="ENOSPC") as caught:
        mod.ClaudeCodeHeadless().run("q")
    assert "/private/path" not in str(caught.value)
