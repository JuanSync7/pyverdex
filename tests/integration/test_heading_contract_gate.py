"""
title: Integration — heading contracts and copied document skeletons
kind: tests
layer: n/a
summary: The heading-contract gate checks root README and new ADR heading order, and holds folder README skeletons to the kind registry. Zero judged documents fail. The cases that plant each fault are in tests/integration/test_heading_contract_gate_proof.py, which stays in the template.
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


def _groups(kind: str) -> list[tuple[str, ...]]:
    """The kind's headings in order; the names inside one group take any order."""
    return [
        (item,) if isinstance(item, str) else tuple(item)
        for item in DOCUMENT_KINDS[kind].get("headings", ())
    ]


def _skeleton(kind: str) -> str:
    """The copyable headings from one kind row; S1 owns defence validation."""
    row = DOCUMENT_KINDS[kind]
    headings = [name for group in _groups(kind) for name in group]
    if row["defence_record"]:
        headings.append("Defence record")
    return "<!-- heading-contract: %s -->\n```markdown\n%s```" % (
        kind,
        "".join("## %s\n" % heading for heading in headings),
    )


def _findings(root: Path) -> list[str]:
    """Ordered headings and exact copyable skeletons; an empty walk fails."""
    cutoff = ("adr", "template_contract_from")
    try:
        manifest = config_loader.read(str(root))
        config_loader.resolve(
            manifest, config_loader.rows(cutoff), config_loader.CONFIG_FILE, environ={}
        )
    except config_loader.ConfigError as exc:
        return [
            "config/project.json:1: heading-contract — " + line for line in exc.lines
        ]
    left_out = changed_cache.left_out_trees(str(root), manifest).dirs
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
            findings.append(
                "%s:1: heading-contract — repair the link; it resolves to nothing"
                % display
            )
            continue
        if not inside:
            findings.append(
                "%s:1: heading-contract — keep document sources inside the tree"
                % display
            )
            continue
        try:
            text = full.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            findings.append("%s:1: heading-contract — restore readable UTF-8" % display)
            continue
        front, _ = corpus_level.split_frontmatter(text)
        # The root README's twin is what a generated project receives, and
        # is_governed does not know it.
        root_readme = path in ("README.md", "README.md.jinja")
        if not root_readme and not corpus_level.is_governed(
            path.split("/")[0] if "/" in path else "", full.name, front
        ):
            continue
        kind = front.get("kind", "") if front else ""
        required: list[tuple[str, ...]] = []
        if root_readme:
            required = _groups("readme")
        elif kind == "adr":
            policy, errors = cs.adr_policy(manifest)
            if errors:
                findings.extend(
                    "config/project.json:1: heading-contract — " + error
                    for error in errors
                )
                continue
            # Only the template's K- number space has an immutable legacy exemption.
            number = full.name.removeprefix("K-").split("-", 1)[0]
            legacy = (
                full.parent.as_posix() == (root / policy["template_dir"]).as_posix()
                and policy["template_prefix"] == "K-"
                and full.name.startswith("K-")
                and number.isascii()
                and number.isdigit()
                and len(number) == policy["number_digits"]
                and int(number) < policy["template_contract_from"]
            )
            if not legacy:
                required = _groups("adr")
        count += bool(required)
        headings = [
            (line, name)
            for line, depth, name in cs._markdown_headings(cs._unfenced_lines(text))
            if depth == 2
        ]
        positions = {name: line for line, name in reversed(headings)}
        previous = 0
        for group in required:
            reached = previous
            for heading in group:
                line = positions.get(heading)
                if line is None:
                    findings.append(
                        "%s:1: heading-contract — add ## %s in registry order"
                        % (display, heading)
                    )
                elif line <= previous:
                    findings.append(
                        "%s:%d: heading-contract — move ## %s into registry order"
                        % (display, line, heading)
                    )
                else:
                    reached = max(reached, line)
            previous = reached
        if full.name in ("README.md", "README.md.jinja"):
            folder = full.relative_to(root).parent.as_posix()
            for held, row in DOCUMENT_KINDS.items():
                if held == "readme" or not (
                    row.get("headings") or row.get("defence_record")
                ):
                    continue
                if folder not in row["homes"]:
                    continue
                count += 1
                if (
                    text.count("<!-- heading-contract: %s -->" % held) != 1
                    or "\n%s\n" % _skeleton(held) not in "\n%s\n" % text
                ):
                    findings.append(
                        "%s:1: heading-contract — restore the %s skeleton from scripts/document_kinds_data.py"
                        % (display, held)
                    )
    if not count:
        findings.append(
            ".:1: heading-contract — judged zero documents; add a root README"
        )
    return findings


def test_documents_meet_heading_contracts() -> None:
    red = expiring_tier.apply("heading-contract", _findings(_ROOT), str(_ROOT))
    assert not red, "\n".join(red)
