"""
title: Integration — document kinds bind homes and lifecycle vocabularies
kind: tests
layer: n/a
summary: Fails a document that sits in the wrong folder for its kind or uses a status its kind does not allow. A project may add kinds but may not redefine the shipped ones.

An empty inventory fails. The cases that plant each fault are in
test_document_kinds_gate_proof.py, which stays in the template.
"""

import sys
from pathlib import Path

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
