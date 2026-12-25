"""
title: Unit — the doc reviewer's model step runs on an injected backend
kind: tests
layer: n/a
summary: doc_reviewer.propose(rules, chunk, backend=b) sends b the agent's real per-chunk prompt (its prompt.md preamble, the guide's rules and the chunk's kind, path, line, finding and text) and returns the reply parsed into a bounded edit spec, or None for a decline, an unparseable reply or a reply that names its own gate; it is built from the same prompt builder and parser the plan's propose step calls.
"""

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from agents.doc_reviewer import propose  # noqa: E402
from models import ModelBackend  # noqa: E402

pytestmark = pytest.mark.unit

_RULES = [
    {"title": "Rosters", "text_excerpt": "A Not for cell names the sibling that is."}
]
_CHUNK = {
    "id": "roster:docs/README.md:x",
    "kind": "roster",
    "path": "docs/README.md",
    "line": 12,
    "finding": "Not for: n/a",
    "text": "12: | `x.md` | X | n/a |",
}
_EDIT = {
    "file": "docs/README.md",
    "find": "| `x.md` | X | n/a |",
    "replace": "| `x.md` | X | Y — `y.md` |",
}


class _Seen(ModelBackend):
    name = "seen"

    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def run(self, prompt, **opts):
        self.prompts.append(prompt)
        return self.reply


def test_propose_sends_the_real_prompt_and_parses_the_spec():
    seen = _Seen("```json\n" + json.dumps({"edits": [_EDIT]}) + "\n```")
    assert propose(_RULES, _CHUNK, backend=seen) == {"edits": [_EDIT]}
    (prompt,) = seen.prompts
    preamble = (_ROOT / "agents" / "doc_reviewer" / "prompt.md").read_text("utf-8")
    assert prompt.startswith(preamble)
    assert "## Rosters\nA Not for cell names the sibling that is." in prompt
    assert (
        "kind: roster\npath: docs/README.md\nline: 12\nfinding: Not for: n/a\n---\n"
        "12: | `x.md` | X | n/a |" in prompt
    )


@pytest.mark.parametrize(
    "reply",
    ['{"edits": []}', "Looks fine.", json.dumps({"edits": [_EDIT], "gate": "lint"})],
    ids=["decline", "prose", "names-a-gate"],
)
def test_propose_returns_none_for_a_reply_it_cannot_apply(reply):
    assert propose(_RULES, _CHUNK, backend=_Seen(reply)) is None


def test_incomplete_reply_declines_only_this_chunk(caplog):
    from models import IncompleteReply

    class Broken(_Seen):
        def run(self, prompt, **opts):
            raise IncompleteReply("completion refused: finish_reason=length")

    assert propose(_RULES, _CHUNK, backend=Broken(None)) is None
    assert _CHUNK["path"] in caplog.text and "finish_reason=length" in caplog.text
    assert propose(_RULES, _CHUNK, backend=_Seen(json.dumps({"edits": [_EDIT]})))


def test_checkout_refusal_names_the_folder_without_host_path(tmp_path):
    from agents.doc_reviewer import review
    from scripts import corpus_level

    root = tmp_path / "reviewed-checkout"
    corpus = tmp_path / "read-checkout" / "wiki" / "corpus.json"
    with pytest.raises(corpus_level.NotACheckout) as raised:
        review(root=str(root), corpus=str(corpus))
    text = str(raised.value)
    assert "not both" in text
    assert "root reviewed-checkout, corpus read-checkout/wiki/corpus.json" in text
    assert str(tmp_path) not in text


def test_cli_checkout_refusal_names_the_folder_without_host_path(
    tmp_path, monkeypatch, capsys
):
    from scripts import doc_review as cli

    root = tmp_path / "reviewed-checkout"
    monkeypatch.setattr(cli, "ROOT", str(root))
    assert cli.main(["--root", ""]) is cli.exit_codes.ExitCode.USAGE
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "reviewed-checkout" in captured.err
    assert str(tmp_path) not in captured.err


@pytest.mark.parametrize("extra", [0, 1], ids=["at-limit", "past-limit"])
def test_model_depth_boundary(extra):
    from backend.util import JSON_MAX_DEPTH

    depth = JSON_MAX_DEPTH + extra
    reply = json.dumps({"edits": [_EDIT]})[:-1] + ', "extra":' + "[" * (depth - 1)
    reply += "0" + "]" * (depth - 1) + "}"
    result = propose(_RULES, _CHUNK, backend=_Seen(reply))
    if extra:
        assert result is None
    else:
        assert result["edits"] == [_EDIT]


@pytest.mark.parametrize("extra", [0, 1], ids=["at-limit", "past-limit"])
def test_visibility_corpus_depth_boundary(tmp_path, monkeypatch, extra):
    from agents.doc_reviewer import review
    from scripts import config_loader

    from backend.util import JSON_MAX_DEPTH

    depth = JSON_MAX_DEPTH + extra
    monkeypatch.setattr(config_loader, "served_visibilities", lambda root: {"public"})
    path = tmp_path / "wiki" / "corpus.json"
    path.parent.mkdir()
    node = {"path": "doc.md", "visibility": "public"}
    path.write_text(
        json.dumps({"nodes": [node]})[:-1]
        + ', "extra":'
        + "[" * (depth - 1)
        + "0"
        + "]" * (depth - 1)
        + "}",
        encoding="utf-8",
    )
    (tmp_path / "doc.md").write_text("---\nvisibility: public\n---\nText\n")

    def run(args, **kwargs):
        if args[0] == "scripts/jobs/review_docs.py":
            return (
                0,
                json.dumps(
                    {
                        "findings": [],
                        "rosters": [],
                        "change_openers": None,
                        "unresolved_mentions": [
                            {"path": "doc.md", "line": 4, "mention": "missing"}
                        ],
                    }
                ),
                "",
            )
        if args[0] == "scripts/query_corpus.py":
            return 0, "[]", ""
        return 0, '{"ok": true}', ""

    monkeypatch.setattr("agents.doc_reviewer._brain._run", run)
    result = review(root=str(tmp_path))
    if extra:
        assert result.withheld == (
            (
                "mention:doc.md:4",
                f"the corpus at {path} cannot be read (decoded JSON is nested too deeply), "
                "so no file's level is known",
            ),
        )
        assert result.candidates == ()
    else:
        assert result.withheld == ()
        assert result.candidates == ("mention:doc.md:4",)


@pytest.mark.parametrize(
    "written", ["policy/style.md", "./policy/style.md", "policy//style.md"]
)
def test_review_reads_the_configured_style_guide(tmp_path, monkeypatch, written):
    from agents.doc_reviewer import review

    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(
        json.dumps({"agents": {"doc_style_guide": written}}), encoding="utf-8"
    )
    target = tmp_path / "policy/style.md"
    target.parent.mkdir()
    target.write_text("configured rules", encoding="utf-8")
    import hashlib

    seen = []

    class Runtime:
        def run(self, *args, **kwargs):
            seen.append(kwargs["identity"])
            raise RuntimeError("identity captured")

    monkeypatch.setattr("agents.gated_edits.runtime_for", lambda *a, **k: Runtime())
    with pytest.raises(RuntimeError, match="identity captured"):
        review(root=str(tmp_path))
    assert seen[0]["policy/style.md"] == hashlib.sha256(target.read_bytes()).hexdigest()


@pytest.mark.parametrize("guide", ["../outside.md", "/outside.md", "linked.md"])
def test_review_refuses_a_guide_outside_the_repository(tmp_path, guide):
    from agents.doc_reviewer import review
    from scripts import config_loader

    root = tmp_path / "project"
    (root / "config").mkdir(parents=True)
    outside = tmp_path / "outside.md"
    outside.write_text("outside", encoding="utf-8")
    (root / "linked.md").symlink_to(outside)
    (root / "config/project.json").write_text(
        json.dumps({"agents": {"doc_style_guide": guide}}), encoding="utf-8"
    )
    with pytest.raises(config_loader.ConfigError):
        review(root=str(root))
