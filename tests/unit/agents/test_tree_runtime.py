"""
title: Unit — an agent's run is capped by the checkout it works on
kind: tests
layer: n/a
summary: runtime_for reads runtimes.max_steps from the given root for both engines, takes this checkout's when the root has no manifest, and lets a refused manifest raise. Each agent that runs a Plan over a root is driven on a second checkout whose cap is one step, and must stop there. The wiki navigator over a root whose manifest cannot be read refuses through its retrieval child, which names the checkout.
@covers agents/tree_runtime.py
"""

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from agents import gated_edits  # noqa: E402
from agents.index_enforcer import enforce  # noqa: E402
from agents.tree_runtime import runtime_for  # noqa: E402
from agents.wiki_navigator import answer  # noqa: E402
from runtimes import READ_ONLY, Step, get_runtime  # noqa: E402
from scripts import config_loader  # noqa: E402

pytestmark = pytest.mark.unit

_CAPPED = "exceeded 1 steps"


def _checkout(tmp_path, text='{"runtimes": {"max_steps": 1}}'):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(text, encoding="utf-8")
    return str(tmp_path)


@pytest.mark.parametrize("engine", ["inprocess", "langgraph"])
def test_the_cap_is_the_given_checkouts(tmp_path, engine):
    assert runtime_for(engine, _checkout(tmp_path)).max_steps == 1


def test_a_checkout_with_no_manifest_takes_this_ones_cap(tmp_path):
    assert runtime_for(None, str(tmp_path)).max_steps == get_runtime().max_steps


@pytest.mark.parametrize("text", ["{", '{"runtimes": {"max_steps": 0}}'])
def test_a_refused_manifest_raises_and_is_not_replaced_by_this_ones(tmp_path, text):
    with pytest.raises(config_loader.ConfigError):
        runtime_for(None, _checkout(tmp_path, text))


def test_the_wiki_navigator_runs_under_its_roots_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "agents.wiki_navigator._brain._run", lambda *a, **k: (0, "[]", "")
    )
    with pytest.raises(RuntimeError, match=_CAPPED):
        answer("alpha", root=_checkout(tmp_path))


def test_the_wiki_navigator_leaves_an_unreadable_manifest_to_its_retrieval(tmp_path):
    root = _checkout(tmp_path, "{")
    (tmp_path / "wiki").mkdir()
    (tmp_path / "wiki" / "corpus.json").write_text('{"nodes": {}}', encoding="utf-8")
    with pytest.raises(RuntimeError) as refused:
        answer("alpha", root=root)
    assert tmp_path.name in str(refused.value)
    assert "cannot be read as JSON" in str(refused.value)


def test_the_index_enforcer_runs_under_its_roots_cap(tmp_path, monkeypatch):
    corpus = tmp_path / "wiki" / "corpus.json"
    corpus.parent.mkdir()
    corpus.write_text(json.dumps({"nodes": []}), encoding="utf-8")
    monkeypatch.setattr("agents.index_enforcer._brain._run", lambda args: (0, "[]", ""))
    with pytest.raises(RuntimeError, match=_CAPPED):
        enforce(root=_checkout(tmp_path))


def test_the_gated_loop_runs_under_its_roots_cap(tmp_path):
    plan = gated_edits.loop_plan(
        "a_loop",
        (Step("review", READ_ONLY, lambda state: {"chunks": []}),),
        baseline=lambda state: {"baseline_green": True},
        propose=lambda state: pytest.fail("nothing to propose"),
        apply=lambda state: pytest.fail("nothing to apply"),
    )
    with pytest.raises(RuntimeError, match=_CAPPED):
        gated_edits.run_loop(
            plan,
            {"root": _checkout(tmp_path), "execute": False, "model": None},
            identity={},
            runtime=None,
            checkpointer=None,
            run_key="job",
            max_model_calls=None,
            check_saved=lambda saved, where: None,
        )
