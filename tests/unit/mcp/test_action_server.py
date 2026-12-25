"""
title: Unit — action server argument types
kind: tests
layer: backend
summary: Rejects wrong argument types before any doer call; only boolean true requests a write, and false or an omitted execute stays a dry run. `out` is accepted only as `wiki/INDEX.md`, judged before a dry run answers, and an index reached through a symlink is refused the same way. A spy replaces the doer in every case.
"""

import sys
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import Mock

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "mcp"))

import action_server  # noqa: E402
from protocol import handle_message  # noqa: E402
from scripts.jobs import rebuild_index as index_job  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.fixture()
def action(monkeypatch):
    doer = Mock(return_value=(0, "index preview", ""))
    monkeypatch.setattr(action_server, "_run_doer", doer)
    return action_server.build_action_server(), doer


@pytest.mark.parametrize("execute", ["false", "true", 1, 0, None, [], {}])
def test_execute_refuses_non_booleans_before_any_doer_call(action, execute):
    server, doer = action
    response = handle_message(
        server,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "rebuild_index", "arguments": {"execute": execute}},
        },
    )

    doer.assert_not_called()
    assert response["error"]["code"] == -32602
    assert "execute" in response["error"]["message"]
    assert "boolean" in response["error"]["message"]


@pytest.mark.parametrize("out", [True, False, 1, 0, None, [], {}])
def test_out_refuses_non_strings_before_any_doer_call(action, out):
    server, doer = action
    response = handle_message(
        server,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "rebuild_index",
                "arguments": {"out": out, "execute": True},
            },
        },
    )

    doer.assert_not_called()
    assert response["error"]["code"] == -32602
    assert "out" in response["error"]["message"]
    assert "string" in response["error"]["message"]


@pytest.mark.parametrize("arguments", [{}, {"execute": False}])
def test_false_or_missing_execute_only_previews(action, arguments):
    server, doer = action
    result = server.call_tool("rebuild_index", arguments)

    assert result["isError"] is False
    assert result["structuredContent"]["executed"] is False
    doer.assert_called_once_with(
        str(_ROOT), ["--out", "-", "--link-base", str(_ROOT / "wiki")], None
    )


def test_true_execute_requests_the_write_after_the_preview(action):
    server, doer = action
    result = server.call_tool(
        "rebuild_index", {"out": "wiki/INDEX.md", "execute": True}
    )

    assert result["isError"] is False
    assert result["structuredContent"]["executed"] is True
    assert doer.call_args_list == [
        ((str(_ROOT), ["--out", "-", "--link-base", str(_ROOT / "wiki")], None), {}),
        ((str(_ROOT), ["--out", "wiki/INDEX.md"], None), {}),
    ]


def test_relative_root_is_bound_to_callers_directory(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.chdir(tmp_path)
    doer = Mock(return_value=(0, "index preview", ""))
    monkeypatch.setattr(action_server, "_run_doer", doer)
    server = action_server.build_action_server(root="project", limits_root="limits")
    # A library caller can change directory after constructing the server.
    monkeypatch.chdir(root)
    result = server.call_tool("rebuild_index", {"execute": True})
    assert result["isError"] is False
    assert doer.call_args_list == [
        (
            (
                str(root),
                ["--out", "-", "--link-base", str(root / "wiki")],
                str(tmp_path / "limits"),
            ),
            {},
        ),
        (
            (
                str(root),
                ["--out", "wiki/INDEX.md"],
                str(tmp_path / "limits"),
            ),
            {},
        ),
    ]


def test_preview_and_byte_count_match_executed_index(tmp_path, monkeypatch):
    out = "wiki/INDEX.md"
    (tmp_path / "README.md").write_text("---\ntitle: Café\n---\n", encoding="utf-8")

    def run_doer(root, args, limits_root):
        stdout = StringIO()
        with redirect_stdout(stdout):
            rc = index_job.main(["--root", root] + args)
        return rc, stdout.getvalue(), ""

    monkeypatch.setattr(action_server, "_run_doer", run_doer)
    server = action_server.build_action_server(root=str(tmp_path))
    dry_run = server.call_tool("rebuild_index", {"out": out})
    assert dry_run["isError"] is False
    preview = dry_run["structuredContent"]
    assert not (tmp_path / out).exists()
    executed = server.call_tool("rebuild_index", {"out": out, "execute": True})
    assert executed["isError"] is False
    content = (tmp_path / out).read_bytes()
    assert preview["preview"] == content.decode("utf-8")[:200]
    assert preview["bytes"] == executed["structuredContent"]["bytes"] == len(content)


@pytest.mark.parametrize("execute", [True, False])
@pytest.mark.parametrize(
    "out",
    [
        "AGENTS.md",
        ".git/hooks/pre-commit",
        "wiki/AGENTS.md",
        "wiki/generated/INDEX.md",
        "../wiki/INDEX.md",
        "/etc/x",
        "-",
        "",
        str(_ROOT / "wiki" / "INDEX.md"),
    ],
)
def test_any_path_but_the_index_is_refused_before_any_doer_call(action, out, execute):
    """A dry run used to name the path as its target without judging it, and an
    execute wrote any file of the checkout."""
    server, doer = action
    result = server.call_tool("rebuild_index", {"out": out, "execute": execute})

    doer.assert_not_called()
    assert result["isError"] is True
    assert "out must be wiki/INDEX.md" in result["content"][0]["text"]


@pytest.mark.parametrize("execute", [True, False])
@pytest.mark.parametrize("linked", ["index", "directory"])
def test_an_index_reached_through_a_link_is_refused_before_any_doer_call(
    monkeypatch, tmp_path, linked, execute
):
    doer = Mock(return_value=(0, "index preview", ""))
    monkeypatch.setattr(action_server, "_run_doer", doer)
    tree = tmp_path / "tree"
    tree.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    if linked == "index":
        (tree / "wiki").mkdir()
        (tree / "AGENTS.md").write_text("rules\n", encoding="utf-8")
        (tree / "wiki" / "INDEX.md").symlink_to(tree / "AGENTS.md")
    else:
        (tree / "wiki").symlink_to(outside, target_is_directory=True)
    server = action_server.build_action_server(root=str(tree))
    result = server.call_tool("rebuild_index", {"execute": execute})

    doer.assert_not_called()
    assert result["isError"] is True
    assert "reached through a symlink" in result["content"][0]["text"]
