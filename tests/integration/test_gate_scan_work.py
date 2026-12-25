"""
title: Integration — gate scans avoid repeated invariant work
kind: tests
layer: n/a
summary: Counts manifest-section gate calls and function walks across renderer propagation without running the full structure gate or rendering projects.
"""

import ast
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import check_structure as cs
import pytest
import test_check_structure_manifest_refusal as manifest_refusal

pytestmark = pytest.mark.integration
_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "section, expected", [("x", 14), ("0_3", 14), ("٣", 14), ("9999", 1), ("3", 0)]
)
def test_section_case_takes_only_the_baseline_it_compares(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    section: str,
    expected: int,
) -> None:
    (tmp_path / "config").mkdir()
    (tmp_path / "config/practices.json").write_text(
        '{"practices": []}', encoding="utf-8"
    )
    (tmp_path / "docs/adr/keel").mkdir(parents=True)
    (tmp_path / "docs/adr/keel/decision.md").write_text(
        "# Decision\n", encoding="utf-8"
    )
    calls: list[object] = []

    def gate(argv: list[str]) -> int:
        calls.append(argv)
        sys.stdout.write("config/practices.json: section finding\n")
        return expected or 1

    def findings(_root: Path) -> list[str]:
        calls.append("findings")
        return []

    monkeypatch.setattr(cs, "main", gate)
    monkeypatch.setattr(manifest_refusal, "_errors", findings)

    manifest_refusal.test_an_existing_adr_section_uses_the_grammar(
        tmp_path, capsys, section, expected
    )

    judged = ["--root", str(tmp_path)]
    assert calls == (
        ["findings", judged, "findings", judged] if not expected else [judged]
    )


@pytest.mark.skipif(
    not (_ROOT / "copier.yml").is_file(),
    reason="template-only: a generated project has no renderer derivation",
)
@pytest.mark.parametrize(
    "outer",
    [
        "def outer(inner): return inner",
        "async def outer(request): return request.getfixturevalue('inner')",
    ],
)
def test_renderer_function_names_are_walked_once_across_fixture_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outer: str
) -> None:
    import test_copier_ship_set as ship_set

    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "conftest.py").write_text(
        "import copier\nimport pytest\n"
        "@pytest.fixture\n" + outer + "\n"
        "@pytest.fixture\ndef inner(): return copier.run_copy('t', 'p')\n",
        encoding="utf-8",
    )
    (tests / "test_consumer.py").write_text(
        "import pytest\n@pytest.mark.usefixtures('outer')\ndef test_consumer(): pass\n",
        encoding="utf-8",
    )
    walks: Counter[str] = Counter()
    walk = ast.walk

    def counted_walk(node: ast.AST) -> Iterator[ast.AST]:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            walks[node.name] += 1
        return walk(node)

    monkeypatch.setattr(ship_set.ast, "walk", counted_walk)

    assert ship_set.renderer_modules(tmp_path) == {"tests/test_consumer.py"}
    assert walks == {"outer": 1, "inner": 1, "test_consumer": 1}
