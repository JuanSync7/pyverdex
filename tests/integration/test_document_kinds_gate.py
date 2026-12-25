"""
title: Integration — document kinds bind homes and lifecycle vocabularies
kind: tests
layer: n/a
summary: The document-kind-home gate judges every governed Markdown document against one registry. Projects may add kinds with homes and statuses but may not rebind shipped kinds. An empty inventory fails.
"""

import json
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import changed_cache  # noqa: E402
import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
import corpus_level  # noqa: E402
import expiring_tier  # noqa: E402
from document_kinds_data import DOCUMENT_KINDS  # noqa: E402

pytestmark = pytest.mark.integration


def _findings(root: Path) -> list[str]:
    """Bindings for every governed path; no inventory is a failure."""
    try:
        manifest = config_loader.read(str(root))
        kinds = cs.document_kind_registry(manifest)
    except config_loader.ConfigError as exc:
        return ["config/project.json:1: " + line for line in exc.lines]
    left_out = changed_cache.left_out_trees(str(root), manifest).dirs
    # A project may put its own kinds, and the folders it adds to a shipped
    # kind, outside the usual governed folders.
    widened = {kind for kind, row in kinds.items() if DOCUMENT_KINDS.get(kind) != row}
    findings: list[str] = []
    count = 0
    for path in corpus_level.walk_markdown(
        str(root), (".md", ".md.jinja"), leave_out=left_out
    ):
        full = root / path
        display = config_loader.shown(path, bare=True)
        try:
            inside = full.resolve().is_relative_to(root.resolve())
        except (OSError, RuntimeError):
            findings.append("%s:1: link that resolves to nothing; repair it" % display)
            continue
        if not inside:
            findings.append(
                "%s:1: document outside the tree; keep its source inside" % display
            )
            continue
        try:
            text = full.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            findings.append(
                "%s:1: unreadable document; restore readable UTF-8" % display
            )
            continue
        front, _ = corpus_level.split_frontmatter(text)
        top = path.split("/")[0] if "/" in path else ""
        kind = front.get("kind", "") if front else ""
        if not corpus_level.is_governed(top, full.name, front) and kind not in widened:
            continue
        count += 1
        twin = path.endswith(".jinja")
        if twin and cs._is_templated(kind):
            continue  # each rendered document is judged where it lands
        row = kinds.get(kind)
        if row is None:
            findings.append(
                "%s:1: kind %s has no registry row; use a kind from "
                "scripts/document_kinds_data.py or add one to document_kinds.extra"
                % (display, config_loader.quoted(kind))
            )
            continue
        folder = full.relative_to(root).parent.as_posix()
        if not any(
            home == "**"
            or folder == home
            or (home != "." and folder.startswith(home + "/"))
            for home in row["homes"]
        ):
            findings.append(
                "%s:1: kind %s has an invalid home; allowed folders: %s"
                % (
                    display,
                    config_loader.quoted(kind),
                    config_loader.listed(row["homes"]),
                )
            )
        status = front.get("status", "") if front else ""
        if status not in row["statuses"] and not (twin and cs._is_templated(status)):
            findings.append(
                "%s:1: kind %s has invalid status %s; allowed statuses: %s"
                % (
                    display,
                    config_loader.quoted(kind),
                    config_loader.quoted(status),
                    config_loader.listed(row["statuses"]),
                )
            )
    if not count:
        findings.append(
            ".:1: document-kind-home judged zero governed documents; add a labeled document"
        )
    return findings


def test_governed_documents_use_their_kind_homes_and_statuses() -> None:
    red = expiring_tier.apply("document-kind-home", _findings(_ROOT), str(_ROOT))
    assert not red, "\n".join(red)


def _project(root: Path, extra: Any = None) -> None:
    (root / "config").mkdir(exist_ok=True)
    (root / "config/project.json").write_text(
        json.dumps({"document_kinds": {"extra": {} if extra is None else extra}}),
        encoding="utf-8",
    )


def _homes(root: Path, homes: Any) -> None:
    """A manifest that only gives shipped kinds extra folders."""
    (root / "config").mkdir(exist_ok=True)
    (root / "config/project.json").write_text(
        json.dumps({"document_kinds": {"extra_homes": homes}}), encoding="utf-8"
    )


def _doc(root: Path, path: str, kind: str, status: str) -> Path:
    full = root / path
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(
        "---\nschema: keel-doc/1\ntitle: T\nkind: %s\nlayer: n/a\nstatus: %s\n"
        "owner: someone\nsummary: S\nid: %s\ncreated: 2026-01-01\n"
        "updated: 2026-01-01\nvisibility: internal\ncanonical: true\n---\n# T\n"
        % (kind, status, full.stem),
        encoding="utf-8",
    )
    return full


def test_spec_in_guides_names_kind_and_allowed_homes(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/guides/wrong.md", "spec", "draft")
    findings = "\n".join(_findings(tmp_path))
    assert "docs/guides/wrong.md" in findings
    assert "spec" in findings and "docs/specs" in findings


def test_adr_stable_names_kind_and_allowed_statuses(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/adr/0001-wrong.md", "adr", "stable")
    findings = "\n".join(_findings(tmp_path))
    assert "docs/adr/0001-wrong.md" in findings
    assert "adr" in findings and "proposed" in findings and "accepted" in findings


def test_a_project_cannot_rebind_a_shipped_kind(tmp_path: Path) -> None:
    _project(tmp_path, {"spec": {"homes": ["docs/guides"], "statuses": ["draft"]}})
    _doc(tmp_path, "docs/specs/good.md", "spec", "draft")
    findings = "\n".join(_findings(tmp_path))
    assert "spec" in findings and "keel" in findings


@pytest.mark.parametrize("kind,row", DOCUMENT_KINDS.items())
def test_each_shipped_row_accepts_its_homes_and_statuses(
    tmp_path: Path, kind: str, row: Any
) -> None:
    _project(tmp_path)
    for home in row["homes"]:
        folder = "elsewhere" if home == "**" else home
        for status in row["statuses"]:
            _doc(tmp_path, folder + "/README.md", kind, status)
            assert _findings(tmp_path) == []


def test_a_plain_document_may_sit_in_a_directory_the_project_declares(
    tmp_path: Path,
) -> None:
    _project(tmp_path)
    _doc(tmp_path, "field-notes/README.md", "doc", "draft")
    assert _findings(tmp_path) == []


def test_adding_a_project_kind_keeps_an_unknown_kinds_finding(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/wrong.md", "nonsense", "draft")
    before = _findings(tmp_path)
    _project(tmp_path, {"note": {"homes": ["docs/notes"], "statuses": ["open"]}})
    assert len(before) == 1 and _findings(tmp_path) == before


@pytest.mark.parametrize("path", ["docs/specs/nested/good.md", "docs/specs/good.md"])
def test_folder_binding_includes_descendants(tmp_path: Path, path: str) -> None:
    _project(tmp_path)
    _doc(tmp_path, path, "spec", "draft")
    assert _findings(tmp_path) == []


@pytest.mark.parametrize(
    "path", ["docs/specs-other/wrong.md", "docs/guide/specs/wrong.md"]
)
def test_folder_binding_uses_whole_segments(tmp_path: Path, path: str) -> None:
    _project(tmp_path)
    _doc(tmp_path, path, "spec", "draft")
    assert "allowed folders" in "\n".join(_findings(tmp_path))


@pytest.mark.parametrize(
    "status", ["accepted", "proposed", "superseded", "unknown", ""]
)
def test_general_kinds_do_not_accept_adr_statuses(tmp_path: Path, status: str) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/specs/wrong.md", "spec", status)
    assert "allowed statuses" in "\n".join(_findings(tmp_path))


def test_unknown_kind_is_red(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/unknown.md", "unknown", "draft")
    assert "kind 'unknown' has no registry row" in "\n".join(_findings(tmp_path))


def test_zero_governed_documents_is_red(tmp_path: Path) -> None:
    _project(tmp_path)
    (tmp_path / "notes.md").write_text("Ungoverned notes.\n", encoding="utf-8")
    assert "zero governed documents" in "\n".join(_findings(tmp_path))


def test_project_kind_accepts_multiple_homes_and_its_own_statuses(
    tmp_path: Path,
) -> None:
    _project(
        tmp_path,
        {
            "project-note": {
                "homes": ["notes", "decisions"],
                "statuses": ["open", "closed"],
            }
        },
    )
    for folder, status in [("notes", "open"), ("decisions/nested", "closed")]:
        _doc(tmp_path, folder + "/note.md", "project-note", status)
    assert _findings(tmp_path) == []
    _doc(tmp_path, "wrong/note.md", "project-note", "draft")
    findings = "\n".join(_findings(tmp_path))
    assert "allowed folders" in findings and "allowed statuses" in findings
    assert "notes" in findings and "closed" in findings


def test_root_home_does_not_authorize_descendants(tmp_path: Path) -> None:
    _project(tmp_path, {"project-note": {"homes": ["."], "statuses": ["open"]}})
    _doc(tmp_path, "note.md", "project-note", "open")
    assert _findings(tmp_path) == []
    _doc(tmp_path, "nested/note.md", "project-note", "open")
    assert "allowed folders" in "\n".join(_findings(tmp_path))


@pytest.mark.parametrize("kind", DOCUMENT_KINDS)
def test_even_an_identical_shipped_row_cannot_be_rebound(
    tmp_path: Path, kind: str
) -> None:
    row = DOCUMENT_KINDS[kind]
    _project(
        tmp_path,
        {kind: {"homes": list(row["homes"]), "statuses": list(row["statuses"])}},
    )
    findings = "\n".join(_findings(tmp_path))
    assert "document_kinds.extra" in findings
    # Wildcard rows are not valid project homes, so the shape refusal may precede rebinding.
    assert "keel" in findings or "canonical relative folders" in findings


@pytest.mark.parametrize(
    "row",
    [
        None,
        [],
        {},
        {"homes": [], "statuses": ["open"]},
        {"homes": ["notes"], "statuses": []},
        {"homes": ["notes", "notes"], "statuses": ["open"]},
        {"homes": ["notes"], "statuses": ["open", "open"]},
        {"homes": ["notes"], "statuses": [3]},
        {"homes": ["notes"], "statuses": ["Open"]},
        {"homes": ["notes"], "statuses": ["open"], "extra": True},
    ],
)
def test_malformed_extension_rows_are_config_faults(tmp_path: Path, row: Any) -> None:
    _project(tmp_path, {"project-note": row})
    assert "document_kinds.extra" in "\n".join(_findings(tmp_path))


@pytest.mark.parametrize(
    "home",
    [
        "/absolute",
        "../outside",
        "a/../b",
        "a//b",
        "a/./b",
        "a/",
        "a\\b",
        "**",
        "a/*",
        "",
        "a\x00b",
        "C:/outside",
    ],
)
def test_extension_homes_are_canonical_relative_folders(
    tmp_path: Path, home: str
) -> None:
    _project(tmp_path, {"project-note": {"homes": [home], "statuses": ["open"]}})
    assert "document_kinds.extra" in "\n".join(_findings(tmp_path))


def test_plain_project_needs_no_keel_only_path(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(tmp_path, "README.md", "readme", "stable")
    assert not (tmp_path / "copier.yml").exists()
    assert _findings(tmp_path) == []


def test_check_a_reads_project_kind_membership(tmp_path: Path) -> None:
    _project(
        tmp_path, {"project-note": {"homes": ["docs/notes"], "statuses": ["open"]}}
    )
    full = _doc(tmp_path, "docs/notes/good.md", "project-note", "open")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(cs, "ROOT", str(tmp_path))
        patch.setattr(cs, "errors", [])
        cs.check_frontmatter(str(full), {})
        assert not cs.errors
        full.write_text(
            full.read_text()
            .replace("kind: project-note", "kind: unknown")
            .replace("status: open", "status: wrong"),
            encoding="utf-8",
        )
        cs.check_frontmatter(str(full), {})
        assert any("invalid kind 'unknown'" in error for error in cs.errors)
        assert any("invalid status 'wrong'" in error for error in cs.errors)


def test_check_a_and_defence_gate_share_the_registry() -> None:
    assert not hasattr(cs, "KINDS") and not hasattr(cs, "STATUSES")
    assert {kind for kind, row in DOCUMENT_KINDS.items() if row["defence_record"]} == {
        "design",
        "spec",
    }


def test_binding_diagnostics_hide_sensitive_path_text(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/specs@private/wrong.md", "spec", "draft")
    findings = "\n".join(_findings(tmp_path))
    assert "docs/specs@private" not in findings
    assert "<hidden: it holds an @>" in findings


def test_a_project_adds_a_folder_to_a_shipped_kind(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/plans/one.md", "design", "draft")
    assert "allowed folders" in "\n".join(_findings(tmp_path))
    _homes(tmp_path, {"design": ["docs/plans"]})
    assert _findings(tmp_path) == []
    _doc(tmp_path, "docs/design/two.md", "design", "draft")
    assert _findings(tmp_path) == []
    _doc(tmp_path, "docs/plans/three.md", "design", "accepted")
    assert "invalid status" in "\n".join(_findings(tmp_path))


@pytest.mark.parametrize(
    "homes",
    [
        {"nonsense": ["docs/plans"]},
        {"design": []},
        {"design": "docs/plans"},
        {"design": ["../plans"]},
        {"design": ["**"]},
        ["design"],
    ],
)
def test_a_wrong_extra_home_is_a_config_fault(tmp_path: Path, homes: Any) -> None:
    _homes(tmp_path, homes)
    assert "document_kinds.extra_homes" in "\n".join(_findings(tmp_path))


def test_an_added_home_outside_the_governed_folders_is_judged(tmp_path: Path) -> None:
    _homes(tmp_path, {"design": ["notes"]})
    _doc(tmp_path, "docs/design/one.md", "design", "draft")
    _doc(tmp_path, "notes/two.md", "design", "draft")
    assert _findings(tmp_path) == []
    _doc(tmp_path, "notes/two.md", "design", "accepted")
    assert "invalid status" in "\n".join(_findings(tmp_path))
    _doc(tmp_path, "notes/two.md", "design", "draft")
    _homes(tmp_path, {"design": ["elsewhere"]})
    assert "allowed folders" in "\n".join(_findings(tmp_path))


def test_a_template_expression_is_judged_only_once_rendered(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/one.md.jinja", "doc", "{{ 'stable' }}")
    # Only a "form" key puts a twin whose kind is an expression in the gate.
    twin = _doc(tmp_path, "docs/two.md.jinja", "{{ kind }}", "stable")
    text = twin.read_text(encoding="utf-8").replace("title: T", "title: T\nform: guide")
    twin.write_text(text, encoding="utf-8")
    assert _findings(tmp_path) == []
    twin.write_text(text.replace("{{ kind }}", "nonsense"), encoding="utf-8")
    assert "no registry row" in "\n".join(_findings(tmp_path))
    twin.unlink()
    _doc(tmp_path, "README.md", "{{ kind }}", "stable")
    assert "no registry row" in "\n".join(_findings(tmp_path))
    _doc(tmp_path, "docs/one.md", "doc", "{{ 'stable' }}")
    assert "invalid status" in "\n".join(_findings(tmp_path))
    _doc(tmp_path, "docs/one.md", "doc", "stable")
    _doc(tmp_path, "docs/one.md.jinja", "doc", "accepted")
    assert "invalid status" in "\n".join(_findings(tmp_path))


def test_a_link_that_names_itself_is_a_finding(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/one.md", "doc", "stable")
    (tmp_path / "docs/loop.md").symlink_to("loop.md")
    findings = _findings(tmp_path)
    assert len(findings) == 1
    assert "docs/loop.md:1: " in findings[0]
