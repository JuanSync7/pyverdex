"""
title: Integration — design and spec documents answer for the features they serve
kind: tests
layer: n/a
summary: Fails a design or spec document whose defence record is missing or malformed (rules DT-1 to DT-6). The record asks a question about each feature and names the heading that answers it. In a project the findings go through the expiring tier.

The gate reads structure only. Whether a question is good or an answer true is for `make
doc-review` (DT-7). The cases that plant each fault are in
test_defence_record_gate_proof.py, which stays in the template.
"""

import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
import expiring_tier  # noqa: E402
import traceability  # noqa: E402
from document_kinds_data import DOCUMENT_KINDS  # noqa: E402

pytestmark = pytest.mark.integration

_COLUMNS = ("feature", "question", "answered in", "verdict", "change or cut")
_EMPTY = ("defence_record", "no_documents")
_EXEMPT = ("defence_record", "exempt")


def _finding(path: str, line: int, rule: str, fix: str) -> str:
    return "%s:%d: %s — %s" % (path, line, rule, fix)


def _is_delimiter(line: str, columns: int) -> bool:
    """Whether every cell is dashes with optional alignment colons, one per column.
    The shared table reader looks only at the first cell; a renderer shows a row
    with a bad or missing cell as text, not as a table."""
    cells = cs._pipe_cells(line)
    dashes = [cell.removeprefix(":").removesuffix(":") for cell in cells]
    return len(cells) == columns and all(d and not d.strip("-") for d in dashes)


def _record_findings(
    path: str,
    text: str,
    requirements: Sequence[str] = (),
    campaign_lines: Sequence[int] = (),
) -> list[str]:
    """Structural findings for one document; answer quality belongs to review."""
    lines = cs._unfenced_lines(text)
    headings = list(cs._markdown_headings(lines))
    names = {name for _, _, name in headings}
    scopes = []
    if campaign_lines:
        for start in sorted(set(campaign_lines)):
            end = next(
                (
                    line - 1
                    for line, depth, _ in headings
                    if line > start and depth <= 2
                ),
                len(lines),
            )
            scopes.append((start, end, 3))
    else:
        scopes.append((0, len(lines), 2))
    findings: list[str] = []
    features: set[str] = set()
    for start, end, level in scopes:
        # The campaign's own heading stays first: a body that opens with ---
        # would otherwise be read as frontmatter and blanked.
        scoped = "\n".join(lines[max(start - 1, 0) : end])
        records = [
            body
            for name, body in cs._sections(scoped, level=level)
            if name == "Defence record"
        ]
        at = next(
            (
                line
                for line, depth, name in headings
                if start < line <= end and depth == level and name == "Defence record"
            ),
            start + 1,
        )
        if len(records) != 1:
            findings.append(
                _finding(
                    path,
                    at,
                    "DT-2 missing or repeated Defence record",
                    "write one %s Defence record in this scope" % ("#" * level),
                )
            )
            continue
        # The record's heading line opens the text for the same reason, so line
        # 1 of body is line "at" of the document.
        body = "\n".join([lines[at - 1], *records[0]])
        row_lines: list[int] = []
        consumed_lines: list[int] = []
        table = cs._pipe_table(
            body, _COLUMNS, row_lines=row_lines, consumed_lines=consumed_lines
        )
        if table is not None and not _is_delimiter(
            lines[at + consumed_lines[1] - 2], len(table[0])
        ):
            table = None
        findings.extend(
            _finding(
                path,
                at + number - 1,
                "DT-2 unconsumed record table line",
                "put every record row in the single five-column table with edge pipes",
            )
            for number, line in enumerate(cs._prose_lines(body), 1)
            if number not in consumed_lines and "|" in line.replace("\\|", "")
        )
        if table is None or tuple(table[0]) != _COLUMNS or not table[1]:
            findings.append(
                _finding(
                    path,
                    at,
                    "DT-2 missing five-column record rows",
                    "write Feature, Question, Answered in, Verdict, Change or cut and a row",
                )
            )
            continue
        for index, row in enumerate(table[1]):
            row_at = at + row_lines[index] - 1
            if len(row) != 5 or not row[0] or not row[1]:
                findings.append(
                    _finding(
                        path,
                        row_at,
                        "DT-2 incomplete record row",
                        "supply five cells with a feature and a question",
                    )
                )
                continue
            feature, _, answer, verdict, action = row
            features.add(feature)
            if not answer or answer not in names:
                findings.append(
                    _finding(
                        path,
                        row_at,
                        "DT-4 Answered in heading %r does not exist" % answer,
                        "name the exact heading in this document that answers the question",
                    )
                )
            if verdict not in ("defended", "gap"):
                findings.append(
                    _finding(
                        path,
                        row_at,
                        "DT-5 invalid Verdict %r" % verdict,
                        "write defended or gap",
                    )
                )
            if verdict == "gap" and not any(
                action.startswith(label) and action[len(label) :].strip()
                for label in ("Change:", "Cut:")
            ):
                findings.append(
                    _finding(
                        path,
                        row_at,
                        "DT-6 gap has no change or cut",
                        "name a design change with Change: or a scope cut with Cut:",
                    )
                )
    findings.extend(
        _finding(
            path,
            1,
            "DT-3 requirement %s has no Feature row" % requirement,
            "add a question row whose Feature is this requirement id",
        )
        for requirement in requirements
        if requirement not in features
    )
    return findings


def _findings(root: Path) -> list[str]:
    manifest = config_loader.read(str(root))
    settings = config_loader.resolve(
        manifest,
        config_loader.rows(_EMPTY, _EXEMPT),
        config_loader.CONFIG_FILE,
        environ={},
    )
    reason = settings[_EMPTY]
    exempt = settings[_EXEMPT]
    policy = traceability.load_policy(manifest)
    work_policy, work_errors = cs.work_naming_policy(manifest)
    documents = []
    for directory, _, filenames in cs.sorted_walk(str(root / "docs")):
        for filename in filenames:
            if not filename.endswith(".md"):
                continue
            full = Path(directory) / filename
            text = full.read_text(encoding="utf-8")
            front, _ = cs.split_frontmatter(text)
            if front is not None and DOCUMENT_KINDS.get(front.get("kind", ""), {}).get(
                "defence_record", False
            ):
                documents.append(
                    (full.relative_to(root).as_posix(), text, front["kind"])
                )
    inventory = {path: text for path, text, _ in documents}
    findings: list[str] = []
    for path in sorted(exempt):
        if path not in inventory:
            findings.append(
                _finding(
                    path,
                    1,
                    "DT-1 stale exemption",
                    "remove the stale defence_record.exempt entry",
                )
            )
        elif any(
            name == "Defence record"
            for _, _, name in cs._markdown_headings(cs._unfenced_lines(inventory[path]))
        ):
            findings.append(
                _finding(
                    path,
                    1,
                    "DT-1 stale exemption",
                    "remove the defence_record.exempt entry and keep the record",
                )
            )
    selected = [
        path for path, _, kind in documents if kind == "spec" and path not in exempt
    ]
    while True:
        try:
            catalogue = traceability.read_specs(str(root), policy, paths=selected)
            break
        except traceability.TraceError as exc:
            detail = str(exc)
            path = next(path for path in selected if detail.startswith(path + ":"))
            _, _, remainder = detail[len(path) :].partition(":")
            number, _, message = remainder.partition(":")
            findings.append(
                _finding(
                    path,
                    int(number) if number.isdigit() else 1,
                    "DT-3 unreadable requirements: " + message.strip(),
                    "repair the spec's requirement or criterion syntax",
                )
            )
            selected.remove(path)
    requirements: dict[str, list[str]] = {}
    for requirement in catalogue.requirements.values():
        path = requirement.where.rsplit(":", 1)[0]
        requirements.setdefault(path, []).append(requirement.id)
    count = len(documents)
    for path, text, kind in documents:
        if path in exempt:
            continue
        campaigns = []
        if kind == "design" and work_policy is not None:
            plan = cs.parse_plan(text, work_policy, cs.work_owner(manifest))
            campaigns = [
                table["scope"]["line"]
                for table in plan["tables"]
                if table["scope"] is not None
                and any(
                    line == table["scope"]["line"] and depth == 2
                    for line, depth, _ in cs._markdown_headings(
                        cs._unfenced_lines(text)
                    )
                )
            ]
        findings.extend(
            _record_findings(path, text, requirements.get(path, ()), campaigns)
        )
    if work_errors:
        findings.extend(
            _finding(
                "config/project.json",
                1,
                "DT-1 " + error,
                "restore the work_naming policy",
            )
            for error in work_errors
        )
    if count == 0 and not reason:
        findings.append(
            _finding(
                "config/project.json",
                1,
                "DT-1 zero design or spec documents",
                "write a document or give defence_record.no_documents a reason",
            )
        )
    if count and reason:
        findings.append(
            _finding(
                "config/project.json",
                1,
                "DT-1 stale no_documents reason",
                "set defence_record.no_documents to null while documents exist",
            )
        )
    return findings


def test_design_and_spec_documents_have_defence_records() -> None:
    red = expiring_tier.apply("defence-record", _findings(_ROOT), str(_ROOT))
    assert not red, "\n".join(red)
