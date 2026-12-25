"""
title: Unit — structure checks reject planted faults through their entrypoints
summary: Small temporary-tree twins plant each check's own fault and assert its diagnostic. Every case requires at least one error or warning from its check.
"""

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Give each check its own tree and read/report state."""
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "warnings", [])
    monkeypatch.setattr(cs, "_CONFIG_READ", {})
    monkeypatch.setattr(cs, "_READ_REPORTED", set())
    return tmp_path


def _write(root, path, text):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def test_missing_package_boundary_fails(repo):
    _write(repo, "src/pkg/mod.py", "value = 1\n")
    cs.check_C()
    assert len(cs.errors) == 1 and "no __init__.py" in cs.errors[0], cs.errors


def test_export_without_docstring_fails(repo):
    _write(repo, "src/pkg/mod.py", '__all__ = ["f"]\ndef f(): return 1\n')
    cs.check_E()
    assert len(cs.errors) == 1, cs.errors
    assert "exported symbol 'f' has no docstring" in cs.errors[0], cs.errors


def test_foreign_exception_boundary_fails(repo):
    _write(
        repo,
        "src/pkg/mod.py",
        "from vendor import VendorError\ndef f(): raise VendorError()\n",
    )
    cs.check_J()
    assert len(cs.errors) == 1, cs.errors
    assert "raises third-party exception 'VendorError'" in cs.errors[0], cs.errors


def test_mutable_marked_config_fails(repo):
    _write(
        repo,
        "config/practices.json",
        json.dumps({"tokens": {"config_marker": "practice: frozen-config"}}),
    )
    _write(repo, "src/pkg/mod.py", "# practice: frozen-config\nclass Settings: pass\n")
    cs.check_K()
    assert len(cs.errors) == 1, cs.errors
    assert "class 'Settings' declares" in cs.errors[0], cs.errors
    assert "not provably immutable" in cs.errors[0], cs.errors


def test_rebound_frozen_alias_names_the_rebinding_line(repo):
    _write(
        repo,
        "config/practices.json",
        json.dumps({"tokens": {"config_marker": "practice: frozen-config"}}),
    )
    _write(
        repo,
        "src/pkg/mod.py",
        "from attrs import frozen as seal\ndef seal(cls): return cls\n"
        "# practice: frozen-config\n@seal\nclass Settings: pass\n",
    )
    cs.check_K()
    assert len(cs.errors) == 1, cs.errors
    assert "name 'seal' is rebound at line 2" in cs.errors[0], cs.errors


def test_tensor_without_shape_warns(repo):
    _write(
        repo,
        "config/project.json",
        json.dumps({"practices": {"profiles": {"cuda": True}}}),
    )
    _write(
        repo,
        "config/practices.json",
        json.dumps({"tokens": {"tensor_base_types": ["Tensor"]}}),
    )
    _write(repo, "src/pkg/mod.py", "def f(x: Tensor): pass\n")
    cs.check_L()
    assert len(cs.warnings) == 1, cs.warnings
    assert "parameter 'x' is a naked Tensor" in cs.warnings[0], cs.warnings


def _agent_pair(root, claude_bytes):
    """A directory with AGENTS.md and a regular CLAUDE.md of *claude_bytes*."""
    _write(root, "AGENTS.md", "# Rules\n")
    (root / "CLAUDE.md").write_bytes(claude_bytes)


def test_import_line_claude_file_passes(repo):
    _agent_pair(repo, b"@AGENTS.md\n")
    cs.check_I()
    assert cs.errors == [], cs.errors


@pytest.mark.parametrize(
    "content",
    [b"# Copied rules\n", b"@AGENTS.md\nextra text\n", b""],
    ids=["copied rules", "import line plus extra text", "empty"],
)
def test_claude_file_with_other_bytes_fails(repo, content):
    _agent_pair(repo, content)
    cs.check_I()
    assert len(cs.errors) == 1, cs.errors
    assert "CLAUDE.md: must hold exactly" in cs.errors[0], cs.errors
    assert "@AGENTS.md" in cs.errors[0] and "one newline" in cs.errors[0], cs.errors


def test_claude_import_line_without_newline_fails(repo):
    _agent_pair(repo, b"@AGENTS.md")
    cs.check_I()
    assert len(cs.errors) == 1, cs.errors
    assert "must hold exactly" in cs.errors[0], cs.errors
    assert "one newline" in cs.errors[0], cs.errors


def test_claude_symlink_fails_even_when_it_resolves_to_the_import_line(repo):
    """A link is refused for being a link: its target's bytes are not judged."""
    _write(repo, "AGENTS.md", "# Rules\n")
    _write(repo, "ONE.md", "@AGENTS.md\n")
    (repo / "CLAUDE.md").symlink_to("AGENTS.md")
    cs.check_I()
    assert len(cs.errors) == 1, cs.errors
    assert "CLAUDE.md: is a symlink" in cs.errors[0], cs.errors
    assert "regular file" in cs.errors[0] and "@AGENTS.md" in cs.errors[0], cs.errors


def test_claude_file_without_sibling_rules_file_fails(repo):
    (repo / "CLAUDE.md").write_bytes(b"@AGENTS.md\n")
    cs.check_I()
    assert len(cs.errors) == 1, cs.errors
    assert "CLAUDE.md: has no sibling AGENTS.md" in cs.errors[0], cs.errors


def test_rules_file_without_claude_file_fails(repo):
    _write(repo, "AGENTS.md", "# Rules\n")
    cs.check_I()
    assert len(cs.errors) == 1, cs.errors
    assert "AGENTS.md: has no sibling CLAUDE.md" in cs.errors[0], cs.errors
    assert "@AGENTS.md" in cs.errors[0], cs.errors


def test_undeclared_template_twin_fails(repo):
    _write(repo, "README.md.jinja", "# Twin\n")
    cs.check_N()
    assert cs.errors and any("undeclared" in e for e in cs.errors), cs.errors


def test_dead_document_link_fails(repo):
    _write(repo, "docs/a.md", "See [missing](missing.md).\n")
    cs.check_Q()
    assert len(cs.errors) == 1 and "missing.md" in cs.errors[0], cs.errors


def test_catalogue_of_absent_script_fails(repo):
    _write(
        repo,
        "docs/guides/deterministic-checks.md",
        "## The checks\n\n| Check | Script | Gate? |\n|---|---|---|\n"
        "| Missing | `scripts/absent.py` | error |\n",
    )
    _write(repo, "Makefile", "check-all:\n\t@true\n")
    cs.check_R()
    assert cs.errors and any("does not exist" in e for e in cs.errors), cs.errors


def test_absent_practice_mechanism_fails(repo):
    _write(
        repo,
        "config/practices.json",
        json.dumps(
            {
                "practices": [
                    {"id": "fault", "enforced_by": ["script:scripts/absent.py"]}
                ]
            }
        ),
    )
    cs.check_T()
    assert len(cs.errors) == 1 and "absent.py" in cs.errors[0], cs.errors


def test_unreachable_policy_fails(repo):
    _write(
        repo,
        "config/practices.json",
        json.dumps(
            {"practices": [{"id": "fault", "enforced_by": ["doc:docs/policy.md"]}]}
        ),
    )
    _write(repo, "AGENTS.md", "# Rules\n")
    _write(repo, "docs/policy.md", "# Unreachable policy\n")
    cs.check_U()
    assert len(cs.errors) == 1 and "docs/policy.md" in cs.errors[0], cs.errors
