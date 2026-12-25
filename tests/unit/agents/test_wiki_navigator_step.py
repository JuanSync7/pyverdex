"""
title: Unit — the wiki navigator's model step runs on an injected backend
kind: tests
layer: n/a
summary: wiki_navigator.synthesize(question, nodes, backend=b) sends b the agent's real answer prompt (its prompt.md preamble, the question and each visible node cited by node_id), never a node outside config/project.json corpus.served_visibilities (a confidential or restricted node, one that states no level or one outside the vocabulary), and returns b's reply stripped; the plan's synthesize step calls the same function, so the eval harness judges the code answer() runs. answer(execute=True) with no approved count of model calls is a ValueError before any step runs; answer(backend_factory=f) builds its one counted backend with f from the model name, so a caller that counts calls across answers (mcp/qa_server.py's session total) sees each one, and with no factory it is models.get_model. A citation whose node names no owner_source carries None, unknown, never `none`. answer(root=r) reads each node's file under r again: in the reviewer's repro, `docs/pubguide.md` reclassified after the corpus build in each of tests/reclassify.py's ways, a dry run's prompt carries neither its summary nor its id, and nothing cites it. A root that does not exist is a RuntimeError naming its folder without a host path before the model backend is built, and a root given beside a corpus, a corpus outside some checkout's wiki/corpus.json, or one named in a folder that keeps none, is corpus_level.NotACheckout before any step. answer reads the corpus of the checkout it is named, by root or by corpus: in the reviewer's stale-copy repro it cites the guide from the copy and nothing from the reclassified checkout, a relative path taken from the caller's directory.
"""

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from agents.wiki_navigator import ContextRefused, answer, synthesize  # noqa: E402
from models import ModelBackend  # noqa: E402
from scripts import corpus_level  # noqa: E402
from scripts.tool_reports import ToolReportUnreadable  # noqa: E402

import reclassify  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("execute", [False, True], ids=["dry-run", "execute"])
@pytest.mark.parametrize(
    "out",
    ["not JSON", "", " \n\t", "{}", "[1]", None],
    ids=["non-JSON", "blank", "whitespace", "object", "non-object-member", "deep"],
)
def test_unreadable_retrieval_fails_before_model(tmp_path, monkeypatch, execute, out):
    """A broken retrieval raises the shared refusal before building a model."""
    if out is None:
        out = _nested_report()
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text("{}", "utf-8")
    seen = _Seen("should not be called")
    built = []

    def factory(name):
        built.append(name)
        return seen

    def run(args, *, root):
        return 0, out, "retrieval diagnostic"

    monkeypatch.setattr("agents.wiki_navigator._brain._run", run)
    with pytest.raises(ToolReportUnreadable, match="query_corpus") as raised:
        answer(
            "alpha",
            root=str(tmp_path),
            execute=execute,
            max_model_calls=1,
            backend_factory=factory,
        )
    assert str(tmp_path) in raised.value.parts[1]
    assert "exited 0" in raised.value.parts[1]
    assert "retrieval diagnostic" in raised.value.parts[1]
    assert all(part.strip() for part in raised.value.parts)
    assert built == [] and seen.prompts == []


def _nested_report():
    """JSON beyond the shared container limit, independent of the decoder."""
    from scripts.config_loader import JSON_MAX_DEPTH

    return "[" * (JSON_MAX_DEPTH + 1) + "0" + "]" * (JSON_MAX_DEPTH + 1)


@pytest.mark.parametrize("execute", [False, True], ids=["dry-run", "execute"])
def test_empty_retrieval_is_readable(tmp_path, monkeypatch, execute):
    """An empty list is readable; only executing without context is refused."""
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text("{}", "utf-8")
    factory, built, seen = _never_called()
    monkeypatch.setattr(
        "agents.wiki_navigator._brain._run", lambda *a, **k: (0, "[]", "")
    )
    options = {
        "root": str(tmp_path),
        "execute": execute,
        "max_model_calls": 1,
        "backend_factory": factory,
    }
    if execute:
        with pytest.raises(ContextRefused):
            answer("alpha", **options)
    else:
        got = answer("alpha", **options)
        assert got.citations == () and got.dry_run
        assert "(nothing retrieved)" in got.text
    assert built == [] and seen.prompts == []


@pytest.mark.parametrize("execute", [False, True], ids=["dry-run", "execute"])
def test_served_retrieval_keeps_citations(tmp_path, monkeypatch, execute):
    """Only served hits become citations and context in either mode."""
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text("{}", "utf-8")
    seen = _Seen("Alpha reply")
    monkeypatch.setattr(
        "agents.wiki_navigator._brain._run",
        lambda *a, **k: (0, json.dumps(_NODES), ""),
    )
    got = answer(
        "alpha",
        root=str(tmp_path),
        execute=execute,
        max_model_calls=1,
        backend_factory=lambda name: seen,
    )
    assert [c.node_id for c in got.citations] == ["docs/a.md"]
    assert got.citations[0].summary_source == "authored"
    prompt = seen.prompts[0] if execute else got.text
    assert "Alpha is the ingest service." in prompt
    assert "docs/secret.md" not in prompt and "docs/r.md" not in prompt
    assert len(seen.prompts) == int(execute)


@pytest.mark.parametrize("execute", [False, True], ids=["dry-run", "execute"])
@pytest.mark.parametrize("out", ["[]", "not JSON"], ids=["readable", "unreadable"])
def test_nonzero_query_keeps_plain_runtime_error(tmp_path, monkeypatch, execute, out):
    """The query's failed status takes precedence over decoding its stdout."""
    factory, built, seen = _never_called()
    monkeypatch.setattr(
        "agents.wiki_navigator._brain._run",
        lambda *a, **k: (7, out, "query diagnostic"),
    )
    with pytest.raises(RuntimeError, match="query_corpus failed") as caught:
        answer(
            "alpha",
            root=str(tmp_path),
            execute=execute,
            max_model_calls=1,
            backend_factory=factory,
        )
    assert type(caught.value) is RuntimeError
    assert "rc=7" in str(caught.value) and "query diagnostic" in str(caught.value)
    assert built == [] and seen.prompts == []


_NODES = [
    {
        "node_id": "docs/a.md",
        "path": "docs/a.md",
        "summary": "Alpha is the ingest service.",
        "summary_source": "authored",
        "visibility": "internal",
    },
    {
        "node_id": "docs/secret.md",
        "path": "docs/secret.md",
        "summary": "The vault key.",
        "summary_source": "authored",
        "visibility": "confidential",
    },
    {
        "node_id": "docs/r.md",
        "path": "docs/r.md",
        "summary": "Restricted plan.",
        "summary_source": "authored",
        "visibility": "restricted",
    },
]


class _Seen(ModelBackend):
    name = "seen"

    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def run(self, prompt, **opts):
        self.prompts.append(prompt)
        return self.reply


def test_synthesize_sends_the_real_prompt_and_strips_the_reply():
    seen = _Seen("  Alpha ingests events [docs/a.md].\n")
    assert synthesize("What is alpha?", _NODES, backend=seen) == (
        "Alpha ingests events [docs/a.md]."
    )
    (prompt,) = seen.prompts
    assert "# Question\nWhat is alpha?" in prompt
    assert "- [authored] docs/a.md (docs/a.md): Alpha is the ingest service." in prompt
    preamble = (_ROOT / "agents" / "wiki_navigator" / "prompt.md").read_text("utf-8")
    assert prompt.startswith(preamble)


def test_synthesize_never_sends_a_confidential_or_restricted_node():
    seen = _Seen("x")
    synthesize("What is the vault key?", _NODES, backend=seen)
    (prompt,) = seen.prompts
    assert "docs/secret.md" not in prompt and "The vault key." not in prompt
    assert "docs/r.md" not in prompt


def test_synthesize_with_nothing_visible_says_so():
    seen = _Seen("x")
    with pytest.raises(ContextRefused, match="no context nodes"):
        synthesize("q", _NODES[1:], backend=seen)
    assert seen.prompts == []


@pytest.mark.parametrize(
    "level", [None, "unreadable-readme", "secret"], ids=["unstated", "marker", "typo"]
)
def test_synthesize_never_sends_a_node_outside_the_vocabulary(level):
    """A node that states no level, or one outside the vocabulary, is dropped:
    the old `or "internal"` fallback served it as open."""
    node = dict(_NODES[0], node_id="docs/odd.md", summary="Odd body.")
    if level is None:
        del node["visibility"]
    else:
        node["visibility"] = level
    seen = _Seen("x")
    with pytest.raises(ContextRefused, match="no context nodes"):
        synthesize("q", [node], backend=seen)
    assert seen.prompts == []


def test_synthesize_reads_the_configured_levels(monkeypatch):
    """With `corpus.served_visibilities` read as `["public"]`, the internal node
    goes too, so the navigator acts on the key rather than a literal of its own."""
    from scripts import config_loader

    monkeypatch.setattr(
        config_loader, "served_visibilities", lambda root: frozenset({"public"})
    )
    seen = _Seen("x")
    with pytest.raises(ContextRefused, match="no context nodes"):
        synthesize("What is alpha?", _NODES, backend=seen)
    assert seen.prompts == []


def test_synthesize_takes_the_levels_it_is_given():
    seen = _Seen("x")
    synthesize("q", _NODES, backend=seen, served=frozenset({"confidential"}))
    assert "docs/secret.md" in seen.prompts[0] and "docs/a.md" not in seen.prompts[0]


def test_an_execute_answer_with_no_approved_count_is_refused_before_any_step():
    with pytest.raises(ValueError, match="max_model_calls"):
        answer("what is keel?", execute=True, model="fake", corpus="/nonexistent")


def _one_node_corpus(tmp_path):
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "project.json").write_text("{}", "utf-8")
    node = dict(_NODES[0], kind="doc", title="Alpha", text_excerpt="", tags=["alpha"])
    node.update(owner="alice", owner_source="frontmatter", visibility="public")
    node.update(anchor=None, lineno=None, parent=None, children=[], links=[])
    (tmp_path / "docs").mkdir(exist_ok=True)
    (tmp_path / node["path"]).write_text("---\nvisibility: public\n---\n", "utf-8")
    path = tmp_path / "wiki" / "corpus.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        json.dumps({"schema_version": 1, "leave_out": [], "nodes": [node]}), "utf-8"
    )
    return str(path)


@pytest.mark.parametrize("question", ["--help", "--root=elsewhere", "-alpha"])
def test_option_shaped_question_is_retrieved_as_text(tmp_path, question):
    path = Path(_one_node_corpus(tmp_path))
    corpus = json.loads(path.read_text("utf-8"))
    corpus["nodes"][0].update(title=question, tags=[question.lstrip("-")])
    path.write_text(json.dumps(corpus), "utf-8")

    got = answer(question, corpus=str(path))

    assert got.dry_run
    assert [citation.node_id for citation in got.citations] == ["docs/a.md"]
    assert "# Question\n" + question + "\n" in got.text


def test_an_execute_answer_builds_its_backend_with_the_factory_it_is_given(tmp_path):
    built, seen = [], _Seen("Alpha ingests events [docs/a.md].")

    def factory(name):
        built.append(name)
        return seen

    got = answer(
        "what is alpha",
        execute=True,
        model="fake",
        corpus=_one_node_corpus(tmp_path),
        max_model_calls=1,
        backend_factory=factory,
    )
    assert built == ["fake"] and len(seen.prompts) == 1
    assert got.text == "Alpha ingests events [docs/a.md]." and not got.dry_run


def test_answer_keeps_the_read_checkouts_served_levels_through_synthesis(tmp_path):
    path = Path(_one_node_corpus(tmp_path))
    corpus = json.loads(path.read_text("utf-8"))
    corpus["nodes"][0]["visibility"] = "confidential"
    path.write_text(json.dumps(corpus), "utf-8")
    (tmp_path / "docs" / "a.md").write_text(
        "---\nvisibility: confidential\n---\n", "utf-8"
    )
    config = tmp_path / "config" / "project.json"
    config.parent.mkdir(exist_ok=True)
    config.write_text(
        json.dumps({"corpus": {"served_visibilities": ["confidential"]}}), "utf-8"
    )
    seen = _Seen("Alpha reply")
    got = answer(
        "what is alpha",
        corpus=str(path),
        execute=True,
        max_model_calls=1,
        backend_factory=lambda name: seen,
    )
    assert [c.node_id for c in got.citations] == ["docs/a.md"]
    assert "Alpha is the ingest service." in seen.prompts[0]


@pytest.mark.parametrize("stored", ["absent", None, "", "frontmatter"])
def test_a_citation_says_unknown_when_its_node_names_no_owner_source(tmp_path, stored):
    """A corpus row with no owner_source says nothing about its owner, so the
    citation's source is None, never `none`, the claim that nothing owns it."""
    path = _one_node_corpus(tmp_path)
    corpus = json.loads(Path(path).read_text("utf-8"))
    if stored == "absent":
        del corpus["nodes"][0]["owner_source"]
    else:
        corpus["nodes"][0]["owner_source"] = stored
    Path(path).write_text(json.dumps(corpus), "utf-8")
    got = answer("what is alpha", corpus=path)
    assert [c.node_id for c in got.citations] == ["docs/a.md"], got.citations
    want = "frontmatter" if stored == "frontmatter" else None
    assert got.citations[0].owner_source == want


def _second_doc(root):
    """A public doc at `guides/open.md` that the reclassify does not reach."""
    (root / "guides").mkdir(exist_ok=True)
    (root / "guides" / "open.md").write_text(
        "---\ntitle: Open\nsummary: About open.\nid: open\nvisibility: public\n"
        "---\n# Open\n",
        encoding="utf-8",
    )


def _never_called():
    """(factory, prompts): a backend factory that records each model it
    builds, and the prompts its backend is sent."""
    built, seen = [], _Seen("never sent")

    def factory(name):
        built.append(name)
        return seen

    return factory, built, seen


def test_a_root_that_does_not_exist_raises_with_no_model_call(tmp_path):
    """query_corpus refuses a root that does not exist, so retrieval fails
    and answer() raises before the model is called rather than handing it an
    empty context."""
    factory, built, seen = _never_called()
    root = tmp_path / "nowhere"
    with pytest.raises(RuntimeError, match="query_corpus failed") as raised:
        answer(
            "what is alpha",
            execute=True,
            model="fake",
            max_model_calls=1,
            backend_factory=factory,
            root=str(root),
        )
    assert root.name in str(raised.value)
    assert str(tmp_path) not in str(raised.value)
    assert built == [] and seen.prompts == []


@pytest.mark.parametrize("given", ["both", "outside-wiki", "missing", "empty-root"])
def test_a_corpus_that_is_not_its_roots_own_is_refused_with_no_model_call(
    tmp_path, given
):
    """A root given beside a corpus, or a corpus that is not some checkout's
    wiki/corpus.json, could pair one checkout's corpus with another's files,
    a corpus named in a folder that keeps none would answer from nothing,
    and an empty root would answer from this checkout as if none were given,
    so answer() raises NotACheckout, a ValueError, before any step."""
    factory, built, seen = _never_called()
    corpus = _one_node_corpus(tmp_path)
    if given == "both":
        kwargs = {"corpus": corpus, "root": str(tmp_path)}
    elif given == "missing":
        (tmp_path / "d").mkdir()
        kwargs = {"corpus": str(tmp_path / "d" / "wiki" / "corpus.json")}
    elif given == "empty-root":
        kwargs = {"root": ""}
    else:
        moved = tmp_path / "corpus.json"
        Path(corpus).rename(moved)
        kwargs = {"corpus": str(moved)}
    with pytest.raises(corpus_level.NotACheckout):
        answer(
            "what is alpha",
            execute=True,
            model="fake",
            max_model_calls=1,
            backend_factory=factory,
            **kwargs,
        )
    assert built == [] and seen.prompts == []


def test_the_corpus_is_the_roots_own_and_a_relative_root_is_the_callers(
    tmp_path, monkeypatch
):
    """The reviewer's stale-copy repro: checkout `a` made its guide
    confidential and rebuilt its corpus; `b` is a copy taken before. With no
    corpus given, answer(root=b) reads b's corpus, which cites the guide b's
    files still state public, and answer(root=a) reads a's, which cites
    nothing. A relative root is the caller's directory's, not the child's."""
    a, b = reclassify.stale_copy(tmp_path, "The pubguide body.")
    monkeypatch.chdir(tmp_path)
    guide = {"pubguide", "pubguide#part"}
    for root in (str(b), "b"):
        assert {c.node_id for c in answer("pubguide", root=root).citations} == guide
    for root in (str(a), "a"):
        assert answer("pubguide", root=root).citations == ()
    # Named by its corpus, a checkout is the directory that keeps it.
    for corpus in (str(b / "wiki" / "corpus.json"), "b/wiki/corpus.json"):
        assert {c.node_id for c in answer("pubguide", corpus=corpus).citations} == guide
    for corpus in (str(a / "wiki" / "corpus.json"), "a/wiki/corpus.json"):
        assert answer("pubguide", corpus=corpus).citations == ()


@pytest.mark.parametrize("how", reclassify.HOWS)
def test_a_node_whose_file_now_states_a_stricter_level_is_not_sent(tmp_path, how):
    """The reviewer's repro: the scratch corpus says `docs/pubguide.md` is
    public; once the file is reclassified on disk (*how*), a dry run's
    retrieved context carries neither its summary nor its id. A second
    public doc stays, so the root still holds a file the corpus names when
    the guide is gone."""
    _second_doc(tmp_path)
    reclassify.public_project(tmp_path, "The pubguide body.")
    corpus = str(tmp_path / "wiki" / "corpus.json")

    def context():
        got = answer("pubguide", corpus=corpus)
        # The question names the id too, so only the context is searched.
        return got.text.split("# Retrieved context")[1], got.citations

    sent, cited = context()
    # The repro is the leak's shape only if the guide is sent before.
    assert "About pubguide." in sent and "pubguide" in sent and cited
    reclassify.reclassify(tmp_path / reclassify.GUIDE, how)
    sent, cited = context()
    assert "About pubguide." not in sent and "pubguide" not in sent
    assert cited == ()


@pytest.mark.parametrize("nodes", [[], _NODES[1:]], ids=["empty", "withheld"])
def test_synthesize_refuses_empty_context_without_a_model_call(nodes):
    seen = _Seen("should not be called")
    with pytest.raises(ContextRefused, match="no.*retrieved") as caught:
        synthesize("q", nodes, backend=seen)
    assert all(part.strip() for part in caught.value.parts)
    assert seen.prompts == []


def test_answer_refuses_an_empty_corpus_before_building_a_model(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text("{}", "utf-8")
    (tmp_path / "wiki").mkdir()
    (tmp_path / "wiki" / "corpus.json").write_text('{"nodes": []}', "utf-8")
    built = []
    seen = _Seen("should not be called")

    def factory(name):
        built.append(name)
        return seen

    with pytest.raises(ContextRefused, match="no.*retrieved") as caught:
        answer(
            "q",
            root=str(tmp_path),
            execute=True,
            max_model_calls=1,
            backend_factory=factory,
        )
    assert len(caught.value.parts) == 3
    assert tmp_path.name in caught.value.parts[1]
    assert "make site-data" in caught.value.parts[2]
    assert built == []
    assert seen.prompts == []
