"""
title: Integration — heading contracts and copied document skeletons
kind: tests
layer: n/a
summary: The heading-contract gate checks root README and new ADR heading order, and holds folder README skeletons to the kind registry. Zero judged documents fail.
"""

import datetime
import json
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


def _project(root: Path, cutoff: object = 5) -> None:
    (root / "config").mkdir(exist_ok=True)
    (root / "config/project.json").write_text(
        json.dumps(
            {
                "expiring_tier": {
                    "baseline": "config/gate-baseline.json",
                    "expires": "2027-01-31",
                },
                "adr": {
                    "project_dir": "docs/adr",
                    "template_dir": "docs/adr/keel",
                    "template_prefix": "K-",
                    "number_digits": 4,
                    "template_adrs": [],
                    "template_contract_from": cutoff,
                },
            }
        ),
        encoding="utf-8",
    )


def _doc(root: Path, path: str, kind: str, body: str) -> None:
    full = root / path
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text("---\nkind: %s\n---\n%s" % (kind, body), encoding="utf-8")


def _adr_body() -> str:
    return (
        "## Context\n\n## Decision\n\n## Consequences\n\n## Alternatives considered\n"
    )


def test_root_readme_missing_heading_is_red(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(tmp_path, "README.md", "readme", "# Project\n")
    assert "README.md:" in "\n".join(_findings(tmp_path))


@pytest.mark.parametrize("number,red", [(4, False), (5, True), (6, True)])
def test_template_cutoff_boundary(tmp_path: Path, number: int, *, red: bool) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/adr/keel/K-%04d-choice.md" % number, "adr", "## Context\n")
    findings = "\n".join(_findings(tmp_path))
    assert ("Alternatives considered" in findings) is red


@pytest.mark.parametrize("cutoff", [1, 5, 9999])
def test_project_first_adr_has_no_cutoff(tmp_path: Path, cutoff: int) -> None:
    _project(tmp_path, cutoff)
    _doc(tmp_path, "docs/adr/0001-choice.md", "adr", "## Context\n")
    assert "Alternatives considered" in "\n".join(_findings(tmp_path))


@pytest.mark.parametrize(
    "body",
    [_adr_body(), "## Extra\n" + _adr_body().replace("## Decision", "## Decision ##")],
)
def test_complete_ordered_contract_passes(tmp_path: Path, body: str) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/adr/0001-choice.md", "adr", body)
    assert _findings(tmp_path) == []


def test_consequences_and_alternatives_take_either_order(tmp_path: Path) -> None:
    _project(tmp_path)
    head = "## Context\n## Decision\n"
    tail = "## Alternatives considered\n## Consequences\n"
    _doc(tmp_path, "docs/adr/0001-choice.md", "adr", head + tail)
    assert _findings(tmp_path) == []
    _doc(tmp_path, "docs/adr/0001-choice.md", "adr", tail + head)
    assert "move ##" in "\n".join(_findings(tmp_path))


def test_order_is_judged(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(
        tmp_path,
        "docs/adr/0001-choice.md",
        "adr",
        "## Decision\n## Context\n## Consequences\n## Alternatives considered\n",
    )
    assert "order" in "\n".join(_findings(tmp_path))


@pytest.mark.parametrize(
    "wrapper", ["```markdown\n%s```\n", "~~~markdown\n%s~~~\n", "<!--\n%s-->\n"]
)
def test_hidden_headings_do_not_count(tmp_path: Path, wrapper: str) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/adr/0001-choice.md", "adr", wrapper % _adr_body())
    assert "Alternatives considered" in "\n".join(_findings(tmp_path))


def test_zero_documents_fails(tmp_path: Path) -> None:
    _project(tmp_path)
    assert "zero documents" in "\n".join(_findings(tmp_path))


@pytest.mark.parametrize("cutoff", [0, -1, True, "5", None])
def test_invalid_cutoff_fails_as_config(tmp_path: Path, cutoff: object) -> None:
    _project(tmp_path, cutoff)
    assert "config/project.json:1:" in "\n".join(_findings(tmp_path))


def test_skeleton_drift_is_red(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(
        tmp_path,
        "docs/adr/README.md",
        "doc",
        "<!-- heading-contract: adr -->\n```markdown\n## Context\n```\n",
    )
    assert "skeleton" in "\n".join(_findings(tmp_path))


def test_roster_heading_is_not_judged(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(
        tmp_path, "docs/adr/0001-choice.md", "adr", _adr_body() + "## What ships here\n"
    )
    assert _findings(tmp_path) == []


def test_design_defence_is_not_judged_twice(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/design/choice.md", "design", "# Choice\n")
    _doc(tmp_path, "docs/design/README.md", "doc", _skeleton("design"))
    assert _findings(tmp_path) == []


@pytest.mark.parametrize("missing", DOCUMENT_KINDS["readme"]["headings"])
def test_each_root_heading_is_required(tmp_path: Path, missing: str) -> None:
    _project(tmp_path)
    body = "".join(
        "## %s\n" % name
        for name in DOCUMENT_KINDS["readme"]["headings"]
        if name != missing
    )
    _doc(tmp_path, "README.md", "readme", body)
    assert missing in "\n".join(_findings(tmp_path))


@pytest.mark.parametrize(
    "kind,folder",
    [("adr", "docs/adr"), ("spec", "docs/specs"), ("design", "docs/design")],
)
def test_exact_registry_skeleton_passes(tmp_path: Path, kind: str, folder: str) -> None:
    _project(tmp_path)
    _doc(tmp_path, folder + "/README.md", "doc", _skeleton(kind))
    assert _findings(tmp_path) == []


@pytest.mark.parametrize(
    "kind,folder",
    [("adr", "docs/adr"), ("spec", "docs/specs"), ("design", "docs/design")],
)
def test_missing_registry_skeleton_fails(
    tmp_path: Path, kind: str, folder: str
) -> None:
    _project(tmp_path)
    _doc(tmp_path, folder + "/README.md", "doc", "# Folder\n")
    assert kind + " skeleton" in "\n".join(_findings(tmp_path))


def test_cutoff_does_not_exempt_an_adr_outside_the_template_space(
    tmp_path: Path,
) -> None:
    _project(tmp_path, 9999)
    _doc(tmp_path, "docs/adr/K-0001-choice.md", "adr", "## Context\n")
    assert "Alternatives considered" in "\n".join(_findings(tmp_path))


def test_cutoff_does_not_exempt_another_template_prefix(tmp_path: Path) -> None:
    _project(tmp_path, 9999)
    manifest = config_loader.read(str(tmp_path))
    manifest["adr"]["template_prefix"] = "T-"
    (tmp_path / "config/project.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    _doc(tmp_path, "docs/adr/keel/T-0001-choice.md", "adr", "## Context\n")
    assert "Alternatives considered" in "\n".join(_findings(tmp_path))


def test_adr_policy_accepts_optional_cutoff_and_keeps_default(tmp_path: Path) -> None:
    _project(tmp_path, 9)
    manifest = config_loader.read(str(tmp_path))
    policy, errors = cs.adr_policy(manifest)
    assert not errors and policy["template_contract_from"] == 9
    del manifest["adr"]["template_contract_from"]
    policy, errors = cs.adr_policy(manifest)
    assert not errors and policy["template_contract_from"] == 5


def test_generated_project_finding_needs_a_baseline_before_it_warns(
    tmp_path: Path,
) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/adr/0001-choice.md", "adr", "## Context\n")
    findings = _findings(tmp_path)
    day = datetime.date(2026, 12, 23)
    assert expiring_tier.judge("heading-contract", findings, str(tmp_path), day).red
    baseline = {
        "checks": {
            "heading-contract": [expiring_tier.identity(line) for line in findings]
        },
        "commit": "fixture",
    }
    (tmp_path / "config/gate-baseline.json").write_text(
        json.dumps(baseline), encoding="utf-8"
    )
    verdict = expiring_tier.judge("heading-contract", findings, str(tmp_path), day)
    assert not verdict.red and verdict.warned == findings


def test_generated_project_contracts_pass_without_template_marker(
    tmp_path: Path,
) -> None:
    _project(tmp_path)
    _doc(
        tmp_path,
        "README.md",
        "readme",
        "".join("## %s\n" % name for name in DOCUMENT_KINDS["readme"]["headings"]),
    )
    _doc(tmp_path, "docs/adr/0001-choice.md", "adr", _adr_body())
    for kind in ("adr", "spec", "design"):
        folder = DOCUMENT_KINDS[kind]["homes"][0]
        _doc(tmp_path, folder + "/README.md", "doc", _skeleton(kind))
    assert _findings(tmp_path) == []


def test_a_valid_skeleton_does_not_hide_a_second_drifted_copy(tmp_path: Path) -> None:
    _project(tmp_path)
    body = _skeleton("adr") + "\n" + _skeleton("adr").replace("## Decision\n", "")
    _doc(tmp_path, "docs/adr/README.md", "doc", body)
    assert "adr skeleton" in "\n".join(_findings(tmp_path))


def test_the_root_readme_twin_is_judged(tmp_path: Path) -> None:
    _project(tmp_path)
    body = "".join("## %s\n" % name for name in DOCUMENT_KINDS["readme"]["headings"])
    _doc(tmp_path, "README.md", "readme", body)
    _doc(tmp_path, "README.md.jinja", "readme", body)
    assert _findings(tmp_path) == []
    _doc(tmp_path, "README.md.jinja", "readme", body.replace("Quickstart", "Start"))
    findings = _findings(tmp_path)
    assert len(findings) == 1
    assert findings[0].startswith("README.md.jinja:1:") and "Quickstart" in findings[0]


def test_a_k_name_under_another_template_prefix_is_judged(tmp_path: Path) -> None:
    _project(tmp_path, 9999)
    manifest = config_loader.read(str(tmp_path))
    manifest["adr"]["template_prefix"] = "T-"
    (tmp_path / "config/project.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    _doc(tmp_path, "docs/adr/keel/K-0001-choice.md", "adr", "## Context\n")
    assert "Alternatives considered" in "\n".join(_findings(tmp_path))


def test_a_document_held_to_no_contract_does_not_count(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/x.md", "doc", "# Plain\n")
    assert "zero documents" in "\n".join(_findings(tmp_path))


def test_a_skeleton_with_text_on_its_closing_fence_is_not_exact(tmp_path: Path) -> None:
    _project(tmp_path)
    _doc(tmp_path, "docs/design/README.md", "doc", _skeleton("design") + "\n")
    assert _findings(tmp_path) == []
    longer = _skeleton("design") + "oops\n## Stale\n" + chr(96) * 3 + "\n"
    _doc(tmp_path, "docs/design/README.md", "doc", longer)
    findings = _findings(tmp_path)
    assert len(findings) == 1 and "restore the design skeleton" in findings[0]
