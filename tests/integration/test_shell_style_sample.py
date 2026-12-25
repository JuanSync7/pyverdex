"""
title: Integration — the shell-style guide's sample script passes every gate the guide names
kind: tests
layer: n/a
summary: docs/guides/shell-style.md §1 shows one script and says it passes every gate. This test lifts that fenced `sh` block and holds it to each gate as scripts/pad_report.sh in a fresh tree: the `title:` and `summary:` check_O reads, the `effect:` check_V demands of shell, the re-exec line check_X demands first (scripts/check_structure.py `reexec_findings`), the endings tests/integration/test_exit_gate.py `shell_findings` judges, no config file named in its code (tests/integration/test_config_reads_gate.py `shell_reads`), and the linter and the formatter's check config/project.json `shell` names, run through scripts/shell_gate.py `main` under the repository's .editorconfig, which the formatter reads. A guide with no `sh` block, or with two, is a failure. A tool on neither the interpreter's directory nor PATH skips that one case and says which tool, because keel declares neither tool as a dependency; the unreadable-file case skips as root, whom a file mode does not stop; every other case runs on any host.
"""

import io
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests" / "integration"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
import shell_gate  # noqa: E402
from child_env import build_child_env  # noqa: E402
from exit_codes import ExitCode  # noqa: E402
from test_config_reads_gate import shell_reads  # noqa: E402
from test_exit_gate import _sh_tree, shell_findings  # noqa: E402

import script_copy  # noqa: E402

pytestmark = pytest.mark.integration

_GUIDE = _ROOT / "docs" / "guides" / "shell-style.md"
_AS = "scripts/pad_report.sh"
# A name of this module's own: the copy gate (tests/integration/test_script_copy.py)
# evaluates a roster built from names and literals only.
_HELPER_SH = shell_gate.HELPER_SH
_BLOCK = re.compile(r"^```sh\n(.*?)^```$", re.MULTILINE | re.DOTALL)


def _sample() -> str:
    blocks: list[str] = _BLOCK.findall(_GUIDE.read_text(encoding="utf-8"))
    assert len(blocks) == 1, (
        "%s holds %d `sh` blocks; this test judges exactly one, its §1 sample"
        % (_GUIDE.name, len(blocks))
    )
    return blocks[0]


@pytest.fixture
def tree(tmp_path, monkeypatch):
    root = _sh_tree(tmp_path, monkeypatch, {_AS: _sample()})
    shutil.copy(str(_ROOT / ".editorconfig"), str(root / ".editorconfig"))
    # The sample sources the generated shell helper, and the linter follows the
    # source (scripts/shell_gate.py passes it `-x`): a tree without the file is
    # a finding about the tree, not about the sample.
    script_copy.copy_with_imports(root, _ROOT, [_HELPER_SH])
    # The tools run under the allowlist, which the tree's manifest must declare.
    manifest = root / "config" / "project.json"
    loaded = json.loads(manifest.read_text(encoding="utf-8"))
    loaded["child_env"] = config_loader.read(str(_ROOT), "config/project.json")[
        "child_env"
    ]
    manifest.write_text(json.dumps(loaded, sort_keys=True), encoding="utf-8")
    return root


def test_the_sample_carries_the_header_check_o_and_check_v_read():
    block = cs._shell_header(_sample())
    assert block is not None, "the sample opens with no comment block"
    policy, errs = cs._module_header_policy(
        config_loader.read(str(_ROOT), "config/project.json")
    )
    assert errs == [], errs
    meta = cs._module_meta(block, policy)
    assert meta.get("title") and meta.get("summary"), meta
    assert cs._shell_header_findings({_AS: _sample()}, policy) == []
    assert cs._shell_effect_findings(
        {_AS: _sample()}, None, None, None, None, policy
    ) == (
        [],
        [],
    )


def test_the_sample_opens_with_the_re_exec_line():
    assert cs.reexec_findings(_sample(), _AS) == []


def test_the_sample_ends_only_through_the_helper(tree):
    assert shell_findings(tree) == {"files": 1, "findings": [], "held_status": []}


def test_the_sample_names_no_config_file(tree):
    assert shell_reads(tree, _AS, config_loader.PROJECT_READS) == []


@pytest.mark.parametrize(
    ("case", "contents", "status"),
    [
        ("assigned", "pad_a,used\n", ExitCode.OK),
        ("unassigned", "pad_a,\n", ExitCode.FAILED),
        ("empty", "", ExitCode.OK),
        ("missing", None, ExitCode.USAGE),
        ("directory", None, ExitCode.USAGE),
        ("unreadable", "pad_a,used\n", ExitCode.USAGE),
        ("awk-failure", "pad_a,used\n", 7),
        ("assignment-name", "pad_a,\n", ExitCode.FAILED),
        ("option-name", "pad_a,\n", ExitCode.FAILED),
    ],
)
def test_the_sample_checks_the_csv_under_sh(
    tmp_path: Path, case: str, contents: str | None, status: int
) -> None:
    if case == "unreadable" and os.geteuid() == 0:
        pytest.skip("uid 0 can read a mode-000 file")
    csv_name = {
        "assignment-name": "name=value",
        "option-name": "-pads.csv",
    }.get(case, "pads.csv")
    csv = tmp_path / csv_name
    if case == "directory":
        csv.mkdir()
    elif contents is not None:
        csv.write_text(contents, encoding="utf-8")
    if case == "unreadable":
        csv.chmod(0)
    child_env = build_child_env()
    if case == "awk-failure":
        tools = tmp_path / "bin"
        tools.mkdir()
        awk = tools / "awk"
        awk.write_text("#!/bin/sh\nexit 7\n", encoding="utf-8")
        awk.chmod(0o700)
        child_env = build_child_env(extra={"PATH": str(tools) + ":/usr/bin:/bin"})
    # The project supplies pads.csv's config row; exercise the documented
    # body with that resolved path so the test needs no invented config key.
    sample = _sample()
    config_assignment = sample.index("\ncsv=") + 1
    body_start = sample.index("\n", config_assignment) + 1
    body = sample[body_start:]
    timeout = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(("tests", "child_timeout_seconds")),
        "config/project.json",
    )[("tests", "child_timeout_seconds")]
    proc = subprocess.run(
        [
            "sh",
            "-c",
            '. "$1"\ncsv=$2\n' + body,
            "pad-report-sample",
            str(_ROOT / "scripts" / "exit_codes.sh"),
            csv_name,
        ],
        cwd=tmp_path,
        env=child_env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    assert proc.returncode == status, proc
    if status == ExitCode.USAGE:
        assert "pad_report: cannot read pad CSV" in proc.stderr, proc
        assert csv_name in proc.stderr, proc
        assert proc.stdout == "", proc
    else:
        assert proc.stdout == ("pad_a\n" if contents == "pad_a,\n" else ""), proc


@pytest.mark.parametrize("mode", ["lint", "format-check"])
def test_the_sample_passes_the_configured_shell_tool(tree, mode, capsys):
    role = shell_gate._ROLE[mode]
    name = shell_gate.settings(str(tree), stream=io.StringIO())[role]
    if shell_gate._find(name) is None:
        pytest.skip("the %s %s is not installed here" % (role, name))
    code = shell_gate.main([mode], root=str(tree))
    assert code == ExitCode.OK, capsys.readouterr()
