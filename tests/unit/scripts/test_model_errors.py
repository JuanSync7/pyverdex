"""
title: Model failures at agent entry points
summary: Named incomplete replies and child start failures produce a failed exit report with the reason, rather than a traceback or a successful unavailable-model skip.
"""

import importlib
import io

import pytest

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("error_name", ["IncompleteReply", "ModelStartError"])
@pytest.mark.parametrize(
    "module,agent,args",
    [
        ("scripts.doc_review", "review", []),
        ("scripts.refactor_practice", "refactor", ["p"]),
        ("scripts.hooks.on_stop_doc_review", "review", []),
        ("scripts.hooks.on_stop_triage", "triage", ["payload"]),
    ],
)
def test_named_model_errors_are_reported(
    monkeypatch, capsys, tmp_path, module, agent, args, error_name
):
    import models

    cli = importlib.import_module(module)
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(""))
    error = getattr(models, error_name)

    def broken(*args, **kwargs):
        raise error("model failure reason")

    monkeypatch.setattr(cli, agent, broken)
    if module in ("scripts.doc_review", "scripts.refactor_practice"):
        args = [*args, "--root", str(tmp_path)]
    assert cli.main(args) == 1
    captured = capsys.readouterr()
    assert "model failure reason" in captured.err
    assert "Traceback" not in captured.err and "skipping" not in captured.out
