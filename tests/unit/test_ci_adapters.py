"""
title: Unit — CI adapter templates accept only bare allowed fields
summary: Both configured templates refuse malformed or executable format syntax with a named repair and no configured text; shipped templates and literal braces keep their rendering.
"""

import json
from pathlib import Path
from typing import Any

import config_loader
import pytest

import ci_adapters

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[2]
_KEYS = ["marker", "gitlab_image"]
_REFUSED = [
    ("{0}", "positional"),
    ("{}", "positional"),
    ("{unknown}", "unknown field"),
    ("{", "malformed braces"),
    ("}", "malformed braces"),
    ("{FIELD!r}", "conversion"),
    ("{FIELD!s}", "conversion"),
    ("{FIELD!a}", "conversion"),
    ("{FIELD:>20}", "format spec"),
    ("{FIELD:}", "format spec"),
    ("{FIELD:{unknown}}", "format spec"),
    ("{FIELD.__class__}", "attribute"),
    ("{FIELD[0]}", "index"),
]


@pytest.fixture
def pipeline_config(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    config = config_loader.read(str(_ROOT))
    monkeypatch.setattr(config_loader, "read", lambda root: config)
    return config


def _render(key: str) -> str:
    if key == "marker":
        return ci_adapters.marker(_ROOT, "github")
    image: str = ci_adapters.gitlab_document(_ROOT)["test"]["image"]
    return image


@pytest.mark.parametrize("key", _KEYS)
@pytest.mark.parametrize("form, cause", _REFUSED)
def test_configured_template_refuses_unsafe_fields_with_repair(
    pipeline_config: dict[str, Any], key: str, form: str, cause: str
) -> None:
    field = "adapter" if key == "marker" else "python"
    pipeline_config["ci_pipeline"][key] = form.replace("FIELD", field)
    with pytest.raises(AssertionError) as refused:
        _render(key)
    message = str(refused.value)
    assert "ci_pipeline." + key in message
    assert cause in message
    assert "allowed fields:" in message
    allowed = (
        {"adapter"} if key == "marker" else {"python", "node_major", "runner_images"}
    )
    for name in allowed:
        assert name in message
    assert "repair" in message
    assert "bare named fields" in message


@pytest.mark.parametrize("key", _KEYS)
def test_refusal_omits_configured_text(
    pipeline_config: dict[str, Any], key: str
) -> None:
    secret = "private-template-value"
    template = secret + "{private_field}"
    pipeline_config["ci_pipeline"][key] = template
    with pytest.raises(AssertionError) as refused:
        _render(key)
    message = str(refused.value)
    assert template not in message
    assert secret not in message
    assert "private_field" not in message


def test_shipped_values_render_unchanged(pipeline_config: dict[str, Any]) -> None:
    assert ci_adapters.marker(_ROOT, "github") == "# keel-adapter: github"
    assert ci_adapters.marker(_ROOT, "gitlab") == "# keel-adapter: gitlab"
    toolchain = pipeline_config["toolchain"]
    assert _render("gitlab_image") == "ci-image.example.invalid/python%s-node%s" % (
        toolchain["python"],
        toolchain["node_major"],
    )


def test_github_document_requires_read_only_contents() -> None:
    assert ci_adapters.github_document(_ROOT).get("permissions") == {"contents": "read"}


def test_github_document_cancels_only_the_same_workflow_and_ref() -> None:
    assert ci_adapters.github_document(_ROOT).get("concurrency") == {
        "group": "${{ github.workflow }}-${{ github.ref }}",
        "cancel-in-progress": True,
    }


@pytest.mark.parametrize("permission", ["write-all", {"pages": "write"}])
def test_workflow_write_permissions_name_the_file_and_key(
    tmp_path: Path, permission: object
) -> None:
    folder = tmp_path / ".github/workflows"
    folder.mkdir(parents=True)
    (folder / "sample.yaml").write_text(
        json.dumps({"permissions": permission, "jobs": {}})
    )
    faults = ci_adapters.workflow_faults(tmp_path)
    assert any("sample.yaml" in fault and "permissions" in fault for fault in faults)


def test_workflow_job_must_not_inherit_repository_default_permissions(
    tmp_path: Path,
) -> None:
    folder = tmp_path / ".github/workflows"
    folder.mkdir(parents=True)
    (folder / "sample.yml").write_text("jobs:\n  docs:\n    steps: []\n")
    faults = ci_adapters.workflow_faults(tmp_path)
    assert any(
        "sample.yml" in fault and "jobs.docs.permissions" in fault for fault in faults
    ), faults


def test_job_permissions_can_replace_missing_workflow_permissions(
    tmp_path: Path,
) -> None:
    folder = tmp_path / ".github/workflows"
    folder.mkdir(parents=True)
    (folder / "sample.yml").write_text(
        "jobs:\n  docs:\n    permissions: {}\n    steps: []\n"
    )
    assert ci_adapters.workflow_faults(tmp_path) == []


@pytest.mark.parametrize("surface", ["step", "job"])
@pytest.mark.parametrize(
    "reference",
    [
        "vendor/action@v2",
        "vendor/repo/.github/workflows/reuse.yml@main",
        "vendor/action@" + "a" * 39 + " # v2",
        "vendor/action@" + "g" * 40 + " # v2",
        "vendor/action@" + "a" * 40,
        "actions/checkout@main",
        "vendor/action@" + "a" * 40 + " # release v2.3.4",
        "vendor/action@" + "a" * 40 + " # v2.3.4 trailing text",
    ],
)
def test_unpinned_workflow_references_name_file_and_reference(
    tmp_path: Path, surface: str, reference: str
) -> None:
    folder = tmp_path / ".github/workflows"
    folder.mkdir(parents=True)
    use = "    uses: " if surface == "job" else "    steps:\n      - uses: "
    (folder / "sample.yml").write_text("jobs:\n  test:\n" + use + reference + "\n")
    faults = ci_adapters.workflow_faults(tmp_path)
    assert any(
        "sample.yml" in fault and reference.split(" #")[0] in fault for fault in faults
    ), faults


@pytest.mark.parametrize("surface", ["step", "job"])
@pytest.mark.parametrize(
    "reference",
    [
        "actions/checkout@v7",
        "actions/cache/restore@v4",
        "actions/cache/subpath/action@v4",
        "./.github/actions/local",
        "./.github/workflows/local.yml",
        "vendor/action@" + "a" * 40 + " # v2.3.4",
        "vendor/repo/.github/workflows/reuse.yml@" + "F" * 40 + " # v1",
    ],
)
def test_allowed_workflow_references_and_job_writes(
    tmp_path: Path, surface: str, reference: str
) -> None:
    folder = tmp_path / ".github/workflows"
    folder.mkdir(parents=True)
    use = "    uses: " if surface == "job" else "    steps:\n      - uses: "
    (folder / "sample.yml").write_text(
        "permissions: {contents: read}\njobs:\n  test:\n"
        "    permissions: {contents: write}\n" + use + reference + "\n"
    )
    assert ci_adapters.workflow_faults(tmp_path) == []


def test_workflow_check_refuses_an_empty_workflow_set(tmp_path: Path) -> None:
    assert "no workflow files" in ci_adapters.workflow_faults(tmp_path)[0]


def test_workflow_check_allows_absent_pages_and_canary(tmp_path: Path) -> None:
    folder = tmp_path / ".github/workflows"
    folder.mkdir(parents=True)
    (folder / "scheduled.yml").write_text(
        "permissions: {contents: read}\njobs:\n  review:\n"
        "    steps:\n      - uses: actions/checkout@v7\n"
    )
    assert ci_adapters.workflow_faults(tmp_path) == []


@pytest.mark.parametrize("key", _KEYS)
@pytest.mark.parametrize("template", ["literal", "{{literal:}}", "{{{FIELD}}}:{FIELD}"])
def test_literals_escaped_braces_and_repeated_fields_render(
    pipeline_config: dict[str, Any], key: str, template: str
) -> None:
    field = "adapter" if key == "marker" else "python"
    value = "github" if key == "marker" else pipeline_config["toolchain"]["python"]
    template = template.replace("FIELD", field)
    pipeline_config["ci_pipeline"][key] = template
    assert _render(key) == template.format(**{field: value})


def _workflow(root: Path, text: str) -> list[str]:
    folder = root / ".github/workflows"
    folder.mkdir(parents=True)
    (folder / "own.yml").write_text("permissions: {contents: read}\n" + text)
    return ci_adapters.workflow_faults(root)


def test_a_project_without_workflows_has_nothing_to_judge(tmp_path: Path) -> None:
    (tmp_path / ".copier-answers.yml").write_text("ci_pipeline: gitlab\n")
    assert ci_adapters.workflow_faults(tmp_path) == []


@pytest.mark.parametrize(
    "text, key",
    [
        ("jobs: [a]\n", "jobs:"),
        ("name: x\n", "jobs:"),
        ("jobs: {a: null}\n", "jobs.a:"),
        ("jobs: {a: {steps: [null]}}\n", "jobs.a.steps:"),
        ("jobs: {a: {steps: [x]}}\n", "jobs.a.steps:"),
        ("jobs: {a: {steps: x}}\n", "jobs.a.steps:"),
    ],
)
def test_a_malformed_workflow_is_a_named_fault(
    tmp_path: Path, text: str, key: str
) -> None:
    faults = _workflow(tmp_path, text)
    assert len(faults) == 1 and "own.yml: " + key in faults[0], faults


def test_a_job_may_hold_an_identity_token_without_deploying(tmp_path: Path) -> None:
    text = "jobs: {a: {permissions: {id-token: write}, steps: []}}\n"
    assert _workflow(tmp_path, text) == []


@pytest.mark.parametrize("digest, count", [("a" * 64, 0), ("a" * 40, 1)])
def test_a_docker_step_is_pinned_by_its_digest(
    tmp_path: Path, digest: str, count: int
) -> None:
    text = "jobs:\n  a:\n    steps:\n      - uses: docker://img@sha256:%s\n" % digest
    assert len(_workflow(tmp_path, text)) == count
