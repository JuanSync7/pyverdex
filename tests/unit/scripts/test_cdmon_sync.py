"""
title: Unit — external drift check opt-in and refusals
summary: An absent cdmon config passes with a stated opt-in diagnostic; unreadable or dangling config, a missing opted-in tool and a failing tool refuse.
"""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import cdmon_sync
import pytest
from exit_codes import ExitCode

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("installed", [False, True])
def test_absent_config_passes_with_one_stated_opt_in_line(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    *,
    installed: bool,
) -> None:
    monkeypatch.setattr(cdmon_sync, "ROOT", str(tmp_path))
    monkeypatch.setattr(
        "cdmon_sync.shutil.which", lambda _: "cdmon" if installed else None
    )
    example = tmp_path / "config/cdmon/cdmon.example.yaml"
    example.parent.mkdir(parents=True)
    example.write_text("# an example is not opt-in\n")
    assert cdmon_sync.main(["--check"]) == ExitCode.OK
    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert "drift check did not run" in captured.err
    assert "absent" in captured.err
    assert "enable" in captured.err
    assert cdmon_sync.DEFAULT_CONFIG in captured.err


@pytest.mark.parametrize("installed", [False, True])
@pytest.mark.parametrize("fault", ["unreadable", "dangling", "directory"])
def test_config_that_cannot_be_read_is_a_refusal(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    *,
    installed: bool,
    fault: str,
) -> None:
    monkeypatch.setattr(cdmon_sync, "ROOT", str(tmp_path))
    monkeypatch.setattr(
        cdmon_sync.shutil, "which", lambda _: "cdmon" if installed else None
    )
    config = tmp_path / cdmon_sync.DEFAULT_CONFIG
    config.parent.mkdir(parents=True)
    if fault == "dangling":
        config.symlink_to(tmp_path / "missing.yaml")
    elif fault == "directory":
        config.mkdir()
    else:
        config.write_text("# configured\n")

        def unreadable(*args: Any, **kwargs: Any) -> Any:
            raise PermissionError("unreadable")

        monkeypatch.setattr(cdmon_sync, "open", unreadable, raising=False)
    assert cdmon_sync.main(["--check"]) == ExitCode.USAGE
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "config" in captured.err
    assert "skipping" not in captured.err
    assert "enable" not in captured.err


def test_opted_in_project_refuses_a_missing_tool(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cdmon_sync, "ROOT", str(tmp_path))
    config = tmp_path / cdmon_sync.DEFAULT_CONFIG
    config.parent.mkdir(parents=True)
    config.write_text("# configured\n")
    monkeypatch.setattr(cdmon_sync.shutil, "which", lambda _: None)
    assert cdmon_sync.main(["--check"]) == ExitCode.BACKEND_ABSENT
    captured = capsys.readouterr()
    assert "install cdmon" in captured.err
    assert "skipping" not in captured.err


@pytest.mark.parametrize("tool_status", [0, 1, 7])
def test_opted_in_check_uses_allowlist_and_preserves_tool_status(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    tool_status: int,
) -> None:
    calls: list[tuple[list[str], dict[str, Any]]] = []
    monkeypatch.setattr(cdmon_sync, "ROOT", str(tmp_path))
    config = tmp_path / cdmon_sync.DEFAULT_CONFIG
    config.parent.mkdir(parents=True)
    config.write_text("# configured\n")
    monkeypatch.setattr("cdmon_sync.shutil.which", lambda _: "cdmon")
    monkeypatch.setattr(
        "cdmon_sync.child_env.build_child_env", lambda: {"PATH": "/bin"}
    )

    def run(argv: list[str], **kwargs: Any) -> SimpleNamespace:
        calls.append((argv, kwargs))
        return SimpleNamespace(returncode=tool_status)

    monkeypatch.setattr("cdmon_sync.subprocess.run", run)
    assert cdmon_sync.main(["build", "--check"]) == tool_status
    captured = capsys.readouterr()
    assert "skipping" not in captured.err
    if tool_status:
        assert "failed" in captured.err
    assert calls == [
        (
            ["cdmon", "lint", "--config", cdmon_sync.DEFAULT_CONFIG],
            {"cwd": str(tmp_path), "env": {"PATH": "/bin"}},
        )
    ]
