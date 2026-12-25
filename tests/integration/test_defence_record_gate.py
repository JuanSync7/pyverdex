"""
title: Integration — design and spec documents answer for the features they serve
kind: tests
layer: n/a
summary: DT-1 to DT-6 read documents through check_structure's Markdown readers and requirement ids through traceability.read_specs. Findings use the expiring tier. Structure cannot judge a question's quality or the truth of an answer; make doc-review holds DT-7.
"""

import datetime
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
import expiring_tier  # noqa: E402
import expiring_tier_data  # noqa: E402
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


_GREEN = """---
kind: spec
---
# Example
## REQ-0001 The contract
The answer.
## Defence record
| Feature | Question | Answered in | Verdict | Change or cut |
|---|---|---|---|---|
| REQ-0001 | What about a \\| b? | REQ-0001 The contract | defended | — |
| limits | What is excluded? | Will not do | gap | Cut: persistence is outside this contract |
## Will not do
Persistence is outside this contract because the value lives in memory.
"""


def test_a_record_with_escaped_pipe_and_an_explicit_scope_cut_is_green() -> None:
    assert _record_findings("docs/specs/example.md", _GREEN, ["REQ-0001"]) == []


@pytest.mark.parametrize(
    "delimiter",
    [
        "|---|oops|---|---|---|",
        "|---|---|---|---|oops|",
        "|---|---|---|---|",
        "|---|---|---|---|---|---|",
        "|---|:|---|---|---|",
    ],
)
def test_every_record_delimiter_cell_and_its_count_must_be_valid(
    tmp_path: Path, delimiter: str
) -> None:
    root = _project(tmp_path)
    (root / "docs/specs/own.md").write_text(
        _GREEN.replace("|---|---|---|---|---|", delimiter), encoding="utf-8"
    )
    assert any("DT-2" in finding for finding in _findings(root))


@pytest.mark.parametrize("delimiter", ["|-|-|-|-|-|", "|:-:| -: | :- |---|:----:|"])
def test_record_delimiters_keep_the_shared_readers_dash_and_alignment_grammar(
    delimiter: str,
) -> None:
    text = _GREEN.replace("|---|---|---|---|---|", delimiter)
    assert _record_findings("docs/specs/example.md", text, ["REQ-0001"]) == []


def test_campaign_body_horizontal_rules_do_not_hide_its_record(
    tmp_path: Path,
) -> None:
    root = _project(tmp_path)
    text = """---
kind: design
---
# Campaign plan
## CMP-1 Reader repair
---
### Answer
The reader keeps the complete campaign body.
### Defence record
| Feature | Question | Answered in | Verdict | Change or cut |
|---|---|---|---|---|
| Reader | Is the body complete? | Answer | defended | — |

---
### Slices
| Slice | Deliverable |
|---|---|
| CMP-1.S1 | Repair the reader |
"""
    (root / "docs/own.md").write_text(text, encoding="utf-8")
    assert _findings(root) == []


@pytest.mark.parametrize(
    "extra",
    [
        "hidden | Question? | Nowhere | partly | —",
        "\n| Feature | Question | Answered in | Verdict | Change or cut |\n"
        "|---|---|---|---|---|\n| hidden | Question? | Nowhere | partly | — |",
    ],
)
def test_unconsumed_record_table_lines_are_red(extra: str) -> None:
    text = _GREEN.replace("## Will not do", extra + "\n## Will not do")
    findings = _record_findings("docs/own.md", text)
    extra_start = _GREEN.split("## Will not do")[0].count("\n") + 1
    for number, line in enumerate(extra.splitlines(), extra_start):
        if "|" in line:
            assert any(
                finding.startswith("docs/own.md:%d: DT-2" % number)
                for finding in findings
            ), findings


def test_table_examples_in_fences_and_inline_code_are_not_record_rows() -> None:
    example = "hidden | Question? | Nowhere | partly | —"
    text = _GREEN.replace(
        "## Will not do",
        "\n```md\n" + example + "\n```\n`" + example + "`\n## Will not do",
    )
    assert _record_findings("docs/own.md", text) == []


def test_closed_atx_record_heading_uses_the_shared_heading_reader() -> None:
    text = _GREEN.replace("## Defence record", "## Defence record ##")
    assert _record_findings("docs/own.md", text, ["REQ-0001"]) == []


@pytest.mark.parametrize(
    "rule,text",
    [
        ("DT-2", _GREEN.replace("## Defence record", "## Other")),
        ("DT-3", _GREEN.replace("| REQ-0001 |", "| other |")),
        ("DT-4", _GREEN.replace("| REQ-0001 The contract |", "| Missing heading |")),
        ("DT-5", _GREEN.replace("| defended |", "| partly |")),
        ("DT-6", _GREEN.replace("Cut: persistence is outside this contract", "—")),
    ],
)
def test_one_broken_rule_is_red_with_a_file_line_and_fix(rule: str, text: str) -> None:
    findings = _record_findings("docs/specs/example.md", text, ["REQ-0001"])
    assert sum(": " + rule in line for line in findings) == 1, findings
    assert findings[0].startswith("docs/specs/example.md:")
    assert ": " + rule in findings[0] and " — " in findings[0]
    assert expiring_tier.identity(findings[0]) is not None


@pytest.mark.parametrize("answer", ["", "defence record", "REQ-0001"])
def test_answered_in_is_an_exact_nonempty_heading(answer: str) -> None:
    text = _GREEN.replace("| REQ-0001 The contract |", "| %s |" % answer)
    assert any("DT-4" in line for line in _record_findings("docs/a.md", text))


@pytest.mark.parametrize("verdict", ["", "Defended", "unknown"])
def test_only_the_two_ruled_verdict_words_pass(verdict: str) -> None:
    text = _GREEN.replace("| defended |", "| %s |" % verdict)
    assert any("DT-5" in line for line in _record_findings("docs/a.md", text))


def _project(tmp_path: Path) -> Path:
    (tmp_path / "config").mkdir()
    manifest = {
        "name": "fixture",
        "defence_record": {"no_documents": None, "exempt": {}},
        "expiring_tier": {
            "baseline": "config/gate-baseline.json",
            "expires": "2027-01-15",
        },
        "traceability": {
            "id_prefixes": [
                {
                    "prefix": "REQ-",
                    "family": "requirement",
                    "digits": 4,
                    "source": "self",
                }
            ],
            "specs_root": "docs/specs",
            "tests_root": "tests",
            "marker": "req",
            "gaps": {},
            "no_requirements": None,
            "matrix_path": ".evidence/traceability/matrix.json",
            "matrix_schema": "config/traceability/matrix.schema.json",
            "statuses": ["proposed"],
            "ears_modal": "shall",
            "ears_patterns": [
                {"pattern": "ubiquitous", "opener": "The", "separator": None}
            ],
        },
        "work_naming": {
            "plan_kinds": ["design"],
            "slice_column": "Slice",
            "campaign_id": "CMP-<n>",
            "slice_id": "CMP-<n>.S<m>",
            "backlog_id": "^[A-Z]+-[1-9][0-9]*$",
            "slice_trailer": "Slice",
            "backlog_trailer": "Backlog",
            "adoption_boundary": None,
        },
    }
    (tmp_path / "config/project.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    (tmp_path / "docs/specs").mkdir(parents=True)
    return tmp_path


def _exempt(root: Path, path: str, reason: str) -> None:
    manifest = config_loader.read(str(root))
    manifest["defence_record"]["exempt"] = {path: reason}
    (root / "config/project.json").write_text(json.dumps(manifest), encoding="utf-8")


def test_exemptions_default_to_an_empty_object() -> None:
    settings = config_loader.resolve(
        {}, config_loader.rows(_EXEMPT), config_loader.CONFIG_FILE, environ={}
    )
    assert settings[_EXEMPT] == {}


@pytest.mark.parametrize("kind", ["design", "spec"])
def test_a_reasoned_older_document_is_exempt_from_dt2_to_dt6(
    tmp_path: Path, kind: str
) -> None:
    root = _project(tmp_path)
    (root / "docs/own.md").write_text(
        "---\nkind: %s\n---\n## REQ-0001 Older contract\n" % kind,
        encoding="utf-8",
    )
    _exempt(root, "docs/own.md", "Approved before the defence record rule existed.")
    assert _findings(root) == []


@pytest.mark.parametrize(
    "text,fix",
    [
        (None, "remove the stale defence_record.exempt entry"),
        (
            "---\nkind: doc\nform: guide\n---\n",
            "remove the stale defence_record.exempt entry",
        ),
        (_GREEN, "remove the defence_record.exempt entry and keep the record"),
    ],
    ids=["missing-document", "wrong-kind", "record-present"],
)
def test_a_stale_exemption_names_the_document_and_fix(
    tmp_path: Path, text: str | None, fix: str
) -> None:
    root = _project(tmp_path)
    if text is not None:
        (root / "docs/own.md").write_text(text, encoding="utf-8")
    _exempt(root, "docs/own.md", "Approved before the defence record rule existed.")
    findings = _findings(root)
    stale = [line for line in findings if "DT-1 stale exemption" in line]
    assert stale == ["docs/own.md:1: DT-1 stale exemption — " + fix], findings
    assert expiring_tier.identity(stale[0]) is not None


@pytest.mark.parametrize("reason", ["", "   "])
def test_the_loader_refuses_a_blank_exemption_reason(
    tmp_path: Path, reason: str
) -> None:
    root = _project(tmp_path)
    _exempt(root, "docs/own.md", reason)
    with pytest.raises(config_loader.WrongValue, match=r"defence_record\.exempt"):
        _findings(root)


def test_zero_documents_needs_a_reason_and_a_stale_reason_is_red(
    tmp_path: Path,
) -> None:
    root = _project(tmp_path)
    assert any("DT-1 zero" in line for line in _findings(root))
    manifest = config_loader.read(str(root))
    manifest["defence_record"]["no_documents"] = "No design or specification yet."
    (root / "config/project.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert _findings(root) == []
    (root / "docs/own.md").write_text(
        _GREEN.replace("kind: spec", "kind: design"), encoding="utf-8"
    )
    assert any("DT-1 stale" in line for line in _findings(root))


def test_a_project_own_design_missing_its_record_is_red_then_warns_once_recorded(
    tmp_path: Path,
) -> None:
    root = _project(tmp_path)
    (root / "docs/own.md").write_text(
        "---\nkind: design\n---\n## Design\nAn answer.\n", encoding="utf-8"
    )
    findings = _findings(root)
    assert len(findings) == 1 and "DT-2" in findings[0]
    day = expiring_tier.load_policy(str(root)).expires - datetime.timedelta(days=1)
    before = expiring_tier.judge("defence-record", findings, str(root), today=day)
    assert len(before.red) == 1 and before.warned == []
    checks: dict[str, list[str]] = {name: [] for name in expiring_tier_data.CHECKS}
    for line in findings:
        identity = expiring_tier.identity(line)
        assert identity is not None
        checks["defence-record"].append(identity)
    baseline = expiring_tier.load_policy(str(root)).baseline
    (root / baseline).write_text(
        json.dumps({"checks": checks, "commit": "v1"}), encoding="utf-8"
    )
    after = expiring_tier.judge("defence-record", findings, str(root), today=day)
    assert after.red == [] and after.warned == findings
    with pytest.warns(expiring_tier.ExpiringTierWarning) as caught:
        assert (
            expiring_tier.apply("defence-record", findings, str(root), today=day) == []
        )
    assert len(caught) == 1


def test_campaign_records_are_scoped_to_each_campaign() -> None:
    record = _GREEN[_GREEN.index("## Defence record") :].replace("## ", "### ")
    text = "## First\n" + record + "\n## Second\n### Design\nAnswer."
    second = text.splitlines().index("## Second") + 1
    findings = _record_findings("docs/plan.md", text, campaign_lines=[1, second])
    assert sum("DT-2" in line for line in findings) == 1, findings


def test_fenced_and_commented_records_do_not_count() -> None:
    for text in ("```md\n" + _GREEN + "\n```", "<!--\n" + _GREEN + "\n-->"):
        assert any("DT-2" in line for line in _record_findings("docs/a.md", text))


def test_pipe_table_keeps_escaped_pipes_as_cell_text() -> None:
    assert cs._pipe_table(
        "| Question | Answer |\n|---|---|\n| a \\| b | yes |\n", ["Question"]
    ) == (["question", "answer"], [["a | b", "yes"]])


def test_sections_reads_campaign_records_at_the_requested_level() -> None:
    text = "## Campaign\n### Defence record\nanswer\n### Next\nbody\n"
    assert cs._sections(text, level=3) == [
        ("Defence record", ["answer"]),
        ("Next", ["body", ""]),
    ]
    assert cs._sections(text) == [
        ("Campaign", ["### Defence record", "answer", "### Next", "body", ""])
    ]


@pytest.mark.parametrize("action", ["", "—", "Change:", "Cut:   ", "later"])
def test_a_gap_needs_a_nonempty_explicit_change_or_cut(action: str) -> None:
    text = _GREEN.replace("Cut: persistence is outside this contract", action)
    assert any("DT-6" in line for line in _record_findings("docs/a.md", text))


def test_every_spec_requirement_is_read_through_the_catalogue(tmp_path: Path) -> None:
    root = _project(tmp_path)
    spec = "---\nkind: spec\n---\n## REQ-0009 A different requirement\n"
    (root / "docs/specs/own.md").write_text(spec, encoding="utf-8")
    findings = _findings(root)
    assert any("DT-3 requirement REQ-0009" in line for line in findings)


def test_a_nested_design_is_selected_by_frontmatter_not_its_name(
    tmp_path: Path,
) -> None:
    root = _project(tmp_path)
    nested = root / "docs/other/nested"
    nested.mkdir(parents=True)
    (nested / "ordinary.md").write_text(
        "---\nkind: design\n---\n## Answer\nA design.\n", encoding="utf-8"
    )
    (nested / "design.md").write_text(
        "---\nkind: doc\nform: guide\n---\nkind: design\n", encoding="utf-8"
    )
    findings = _findings(root)
    assert len(findings) == 1 and findings[0].startswith(
        "docs/other/nested/ordinary.md:"
    )


def test_a_spec_outside_the_trace_root_still_needs_its_requirement_row(
    tmp_path: Path,
) -> None:
    root = _project(tmp_path)
    text = _GREEN.replace("| REQ-0001 |", "| other |")
    (root / "docs/outside.md").write_text(text, encoding="utf-8")
    assert any("DT-3 requirement REQ-0001" in line for line in _findings(root))


def test_fixture_design_and_spec_pass_in_a_project_without_template_internals(
    tmp_path: Path,
) -> None:
    root = _project(tmp_path)
    for path, kind in (("docs/specs/own.md", "spec"), ("docs/design/own.md", "design")):
        destination = root / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            _GREEN.replace("kind: spec", "kind: " + kind), encoding="utf-8"
        )
    assert _findings(root) == []


def test_a_single_campaign_under_h1_uses_a_document_level_record(
    tmp_path: Path,
) -> None:
    root = _project(tmp_path)
    text = _GREEN.replace("kind: spec", "kind: design").replace(
        "# Example",
        "# CMP-1 A campaign\n## Slices\n| Slice | Gap |\n|---|---|\n| CMP-1.S1 | A gap |",
    )
    (root / "docs/own.md").write_text(text, encoding="utf-8")
    assert _findings(root) == []


def test_a_record_row_location_ignores_an_earlier_table() -> None:
    text = _GREEN.replace(
        "## Defence record\n",
        "## Defence record\n| Other | Table |\n|---|---|\n| a | b |\n\n",
    ).replace("| defended |", "| wrong |")
    line = next(i for i, row in enumerate(text.splitlines(), 1) if "| wrong |" in row)
    findings = _record_findings("docs/own.md", text)
    assert [finding for finding in findings if "DT-5" in finding] == [
        "docs/own.md:%d: DT-5 invalid Verdict 'wrong' — write defended or gap" % line
    ]
    assert sum("DT-2 unconsumed" in finding for finding in findings) == 3


@pytest.mark.parametrize(
    "heading,line",
    [
        ("## UNKNOWN-0001 Contract", 4),
        ("## REQ-0001 Contract\n- AC-oops: broken", 5),
    ],
)
def test_spec_parse_errors_are_tiered_findings_and_other_specs_are_still_read(
    tmp_path: Path, heading: str, line: int
) -> None:
    root = _project(tmp_path)
    (root / "docs/bad.md").write_text(
        "---\nkind: spec\n---\n" + heading + "\n", encoding="utf-8"
    )
    (root / "docs/good.md").write_text(
        _GREEN.replace("| REQ-0001 |", "| other |"), encoding="utf-8"
    )
    findings = _findings(root)
    errors = [line for line in findings if "DT-3 unreadable requirements" in line]
    assert len(errors) == 1 and errors[0].startswith("docs/bad.md:%d:" % line), findings
    assert expiring_tier.identity(errors[0]) is not None
    assert any(
        line.startswith("docs/good.md:") and "DT-3 requirement REQ-0001" in line
        for line in findings
    ), findings
    assert expiring_tier.judge("defence-record", findings, str(root)).red


def test_spec_parse_error_baseline_identity_survives_a_line_move(
    tmp_path: Path,
) -> None:
    root = _project(tmp_path)
    spec = root / "docs/bad.md"
    text = "---\nkind: spec\n---\n## UNKNOWN-0001 Contract\n"
    spec.write_text(text, encoding="utf-8")
    original = _findings(root)
    error = next(line for line in original if "DT-3 unreadable" in line)
    checks: dict[str, list[str]] = {name: [] for name in expiring_tier_data.CHECKS}
    identity = expiring_tier.identity(error)
    assert identity is not None
    checks["defence-record"].append(identity)
    policy = expiring_tier.load_policy(str(root))
    (root / policy.baseline).write_text(
        json.dumps({"checks": checks, "commit": "v1"}), encoding="utf-8"
    )
    spec.write_text(text.replace("## UNKNOWN", "\n## UNKNOWN"), encoding="utf-8")
    moved = next(line for line in _findings(root) if "DT-3 unreadable" in line)
    assert moved.startswith("docs/bad.md:5:"), moved
    assert expiring_tier.identity(moved) == identity
    verdict = expiring_tier.judge(
        "defence-record",
        [moved],
        str(root),
        today=policy.expires - datetime.timedelta(days=1),
    )
    assert verdict.red == [] and verdict.warned == [moved]


@pytest.mark.parametrize(
    "case",
    [
        test_zero_documents_needs_a_reason_and_a_stale_reason_is_red,
        test_a_project_own_design_missing_its_record_is_red_then_warns_once_recorded,
        test_fixture_design_and_spec_pass_in_a_project_without_template_internals,
    ],
)
def test_fixture_cases_ignore_a_zero_document_project_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: Callable[[Path], None]
) -> None:
    ambient = tmp_path / "ambient"
    ambient.mkdir()
    _project(ambient)
    manifest = config_loader.read(str(ambient))
    manifest["name"] = "ambient"
    manifest["defence_record"]["no_documents"] = "No design or specification yet."
    manifest["expiring_tier"]["expires"] = "2027-01-15"
    (ambient / "config/project.json").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "_ROOT", ambient)
    target = tmp_path / "case"
    target.mkdir()
    case(target)
    built = config_loader.read(str(target))
    assert built["name"] == "fixture"


def test_a_later_campaigns_record_does_not_cover_an_earlier_campaign() -> None:
    record = _GREEN[_GREEN.index("## Defence record") :].replace("## ", "### ")
    text = "## First\n### Design\nAnswer.\n## Second\n" + record
    findings = _record_findings("docs/plan.md", text, campaign_lines=[1, 4])
    missing = [line for line in findings if "DT-2 missing or repeated" in line]
    assert len(missing) == 1 and missing[0].startswith("docs/plan.md:2:"), findings


def test_the_record_header_must_hold_exactly_the_five_columns_in_order() -> None:
    head = "| Feature | Question | Answered in | Verdict | Change or cut |"
    for wrong in (
        "| Question | Feature | Answered in | Verdict | Change or cut |",
        "| feature | Question | Answered in | Verdict | Change or cut | Note |",
    ):
        text = _GREEN.replace(head, wrong)
        assert text != _GREEN
        if wrong.count("|") == 7:
            text = text.replace("|---|---|---|---|---|", "|---|---|---|---|---|---|")
        findings = _record_findings("docs/a.md", text, ["REQ-0001"])
        assert any("five-column record rows" in line for line in findings), findings
