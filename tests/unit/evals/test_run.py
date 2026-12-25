"""
title: Unit — eval replay and the capped live run
kind: tests
layer: n/a
summary: replay drives each case's real doer against a recording backend, so a case whose prompt hash matches is scored, a case whose prompt changed is stale with the new hash named, and a doer that calls the model twice is an error; run_live refuses a null model and a case count above evals.live.max_calls before the backend factory runs, turns an unknown model name or a bad option into a config refusal, stops at an absent backend and marks the rest not-run, so a later suite is absent too, records any other exception as that case's error, raises SpendCapExceeded when a doer breaches the cap mid-run, and writes into each candidate the reply the backend returned, not the doer's output, so a promoted candidate replays green. An option the adapter refuses with a ValueError is a config refusal, and a case detail has each passed secret, or by default the value of each credential variable declared for the model, replaced by `<hidden>`, and in the reply a candidate records; a reply with a replacement is unjudged without scoring, produces no candidate, and fails the run at any threshold, including when an adapter redacted it before a doer strips it. No disk, no network: backends are small in-memory classes.
"""

import hashlib
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from evals import (  # noqa: E402
    DOERS,
    ConfigError,
    EvalConfig,
    SpendCapExceeded,
    Suite,
    parse_cases,
    parse_config,
    prompt_sha256,
    replay,
    run_live,
    sha256_text,
)
from models import ModelBackend, ModelUnavailable  # noqa: E402

pytestmark = pytest.mark.unit

SOURCE = "evals/datasets/unit.jsonl"


def _sha(text):
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _line(case_id, text, response, prompt_hash=None, expected="ACK"):
    return json.dumps(
        {
            "schema_version": 1,
            "id": case_id,
            "input": {"doer": "prompt", "text": text},
            "scorer": {"name": "exact", "params": {"expected": expected}},
            "recorded": {
                "response": response,
                "sha256": _sha(response),
                "prompt_sha256": prompt_hash or prompt_sha256("prompt", text),
                "source": "authored",
                "model": None,
            },
        },
        sort_keys=True,
    )


def _suite(*lines):
    cases = parse_cases("\n".join(lines) + "\n", source=SOURCE, schema_version=1)
    return Suite("unit", SOURCE, cases)


@pytest.mark.parametrize("doer", ["doc_reviewer", "practice_refactor"])
def test_live_declined_incomplete_reply_keeps_reason_and_continues(doer):
    from models import IncompleteReply

    inputs = {
        "doc_reviewer": {
            "rules": [],
            "chunk": {
                "path": "docs/a.md",
                "kind": "stamp",
                "line": 1,
                "finding": "stale",
                "text": "old",
            },
        },
        "practice_refactor": {
            "practice": "p",
            "practice_def": {},
            "node": {"path": "docs/a.md", "visibility": "internal"},
        },
    }
    row = json.loads(_line("a", json.dumps(inputs[doer]), "ACK"))
    row["input"]["doer"] = doer
    row["recorded"]["prompt_sha256"] = prompt_sha256(doer, row["input"]["text"])
    suite = _suite(json.dumps(row), _line("b", "next", "ACK"))
    backend = _Scripted([IncompleteReply("finish_reason=length"), "ACK"])
    result = run_live([suite], _config(), backend_factory=_Factory(backend))
    first, second = result.results[0].cases
    assert first.outcome == "error" and "finish_reason=length" in first.detail
    assert second.outcome == "pass"
    assert len(result.candidates[0][1]) == 1


def _config(model="fake", max_calls=10, options=None):
    manifest = {
        "evals": {
            "case_schema": "config/evals/eval-case.schema.json",
            "report_schema": "config/evals/eval-report.schema.json",
            "dataset_dir": "evals/datasets",
            "report_dir": ".evidence/evals",
            "threshold": 1.0,
            "live": {
                "model": model,
                "max_calls": max_calls,
                "model_options": options or {},
            },
        }
    }
    schema = {"properties": {"schema_version": {"const": 1}}}
    return parse_config(manifest, lambda _rel: schema)


def test_prompt_hash_runs_the_real_doer():
    assert prompt_sha256("prompt", "Reply ACK.") == _sha("Reply ACK.")
    triage_hash = prompt_sha256("triage", "disk full")
    assert triage_hash != _sha("disk full")
    assert triage_hash == prompt_sha256("triage", "disk full")


def test_replay_drives_the_real_doer_and_flags_a_stale_prompt():
    good = _line("good", "Reply ACK.", "ACK\n")
    stale = _line("stale", "Reply ACK now.", "ACK", prompt_hash=_sha("Reply ACK."))
    low = _line("low", "Reply ACK.", "NAK")
    (result,) = replay([_suite(good, stale, low)], 1.0)
    by_id = {o.id: o for o in result.cases}
    assert by_id["good"].outcome == "pass", by_id["good"]
    assert by_id["low"].outcome == "fail", by_id["low"]
    assert by_id["stale"].outcome == "stale", by_id["stale"]
    assert _sha("Reply ACK now.") in by_id["stale"].detail
    assert result.result == "fail"
    assert result.reasons == ["below-threshold", "stale-recording"]
    assert (result.passed, result.total) == (1, 3)

    twice = dict(DOERS, prompt=lambda text, b: b.run(text) + b.run(text))
    (result,) = replay([_suite(good)], 1.0, doers=twice)
    assert result.cases[0].outcome == "error", result.cases[0]
    assert "twice" in result.cases[0].detail

    never = dict(DOERS, prompt=lambda text, b: "ACK")
    (result,) = replay([_suite(good)], 1.0, doers=never)
    assert result.cases[0].outcome == "error", result.cases[0]


class _Factory:
    """Records each backend construction and hands out *backend*."""

    def __init__(self, backend=None, exc=None):
        self.backend = backend
        self.exc = exc
        self.calls = []

    def __call__(self, name, **options):
        self.calls.append((name, options))
        if self.exc is not None:
            raise self.exc
        return self.backend


class _Scripted(ModelBackend):
    """Answers prompts from a script; an exception in the script is raised."""

    name = "scripted"

    def __init__(self, script):
        self.script = list(script)
        self.prompts = []

    def run(self, prompt, **opts):
        self.prompts.append(prompt)
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def _three():
    return [
        _suite(
            _line("a", "Reply ACK a.", "ACK"),
            _line("b", "Reply ACK b.", "ACK"),
            _line("c", "Reply ACK c.", "ACK"),
        )
    ]


def test_live_refuses_over_cap_before_constructing_a_backend():
    factory = _Factory(_Scripted(["ACK"] * 3))
    with pytest.raises(SpendCapExceeded) as info:
        run_live(_three(), _config(max_calls=2), backend_factory=factory)
    assert factory.calls == []
    assert (info.value.cases, info.value.cap, info.value.calls) == (3, 2, 0)

    with pytest.raises(ConfigError) as info:
        run_live(_three(), _config(model=None), backend_factory=factory)
    assert "evals.live.model" in str(info.value)
    assert factory.calls == []

    with pytest.raises(ConfigError) as info:
        run_live(_three(), _config(), backend_factory=_Factory(exc=KeyError("x")))
    assert "evals.live.model" in str(info.value)
    assert "model_options" not in str(info.value)

    with pytest.raises(ConfigError) as info:
        run_live(_three(), _config(), backend_factory=_Factory(exc=TypeError("x")))
    assert "evals.live.model_options" in str(info.value)

    factory = _Factory(_Scripted(["ACK"] * 3))
    run = run_live(
        _three(), _config(max_calls=3, options={"k": 1}), backend_factory=factory
    )
    assert factory.calls == [("fake", {"k": 1})]
    assert run.calls == 3
    assert [o.outcome for o in run.results[0].cases] == ["pass", "pass", "pass"]


def test_live_absent_stops_and_marks_the_rest_not_run():
    backend = _Scripted([ModelUnavailable("gone"), "ACK", "ACK"])
    run = run_live(_three(), _config(), backend_factory=_Factory(backend))
    assert [o.outcome for o in run.results[0].cases] == ["absent", "not-run", "not-run"]
    assert run.calls == 1
    assert run.candidates == [] or all(not lines for _s, lines in run.candidates)
    assert run.results[0].result == "absent"

    # The absence carries into every later suite: a suite none of whose cases
    # ran is absent too, never a pass over zero judged cases.
    first, *rest = _three()[0].cases
    suites = [Suite("a-suite", SOURCE, [first]), Suite("b-suite", SOURCE, rest)]
    backend = _Scripted([ModelUnavailable("gone"), "ACK", "ACK"])
    run = run_live(suites, _config(), backend_factory=_Factory(backend))
    assert [(r.name, r.passed, r.total, r.result, r.reasons) for r in run.results] == [
        ("a-suite", 0, 1, "absent", ["backend-absent"]),
        ("b-suite", 0, 2, "absent", ["backend-absent"]),
    ]
    assert [o.outcome for o in run.results[1].cases] == ["not-run", "not-run"]
    assert run.calls == 1

    backend = _Scripted(["ACK", RuntimeError("boom"), "NAK"])
    run = run_live(_three(), _config(), backend_factory=_Factory(backend))
    outcomes = {o.id: o for o in run.results[0].cases}
    assert [outcomes[i].outcome for i in "abc"] == ["pass", "error", "fail"]
    assert "RuntimeError" in outcomes["b"].detail
    ((suite, lines),) = run.candidates
    assert suite == "unit"
    assert [c["id"] for c in lines] == ["a", "c"]
    rec = lines[1]["recorded"]
    assert rec == {
        "response": "NAK",
        "sha256": _sha("NAK"),
        "prompt_sha256": _sha("Reply ACK c."),
        "source": "model",
        "model": "fake",
    }
    assert lines[1]["input"] == {"doer": "prompt", "text": "Reply ACK c."}
    assert lines[1]["schema_version"] == 1

    twice = dict(DOERS, prompt=lambda text, b: b.run(text) + b.run(text))
    backend = _Scripted(["A", "CK"] * 3)
    with pytest.raises(SpendCapExceeded) as info:
        run_live(
            _three(),
            _config(max_calls=3),
            backend_factory=_Factory(backend),
            doers=twice,
        )
    assert info.value.calls == 3
    assert len(backend.prompts) == 3


def test_live_turns_an_option_the_adapter_refuses_into_a_config_refusal():
    factory = _Factory(exc=ValueError("api_key_env is not declared"))
    with pytest.raises(ConfigError) as info:
        run_live(_three(), _config(), backend_factory=factory)
    assert "evals.live.model_options" in str(info.value)


def test_live_details_never_carry_a_declared_credential_value(monkeypatch):
    """A backend's exception text reaches the report; the value of a variable
    config/project.json `models.credential_env` declares for the model is cut
    from it first."""
    backend = _Scripted(
        [RuntimeError("server said Bearer canary-key"), ModelUnavailable("canary-key")]
    )
    run = run_live(
        _three(),
        _config(),
        backend_factory=_Factory(backend),
        secrets=("canary-key",),
    )
    details = [o.detail for o in run.results[0].cases]
    assert [o.outcome for o in run.results[0].cases][:2] == ["error", "absent"]
    assert all("canary-key" not in d for d in details), details
    assert "<hidden>" in details[0] and "<hidden>" in details[1], details

    # With no secrets passed, the values come from the names declared for the
    # configured model.
    monkeypatch.setenv("OPENAI_API_KEY", "sk-declared-canary")
    backend = _Scripted([RuntimeError("echo sk-declared-canary"), "ACK", "ACK"])
    run = run_live(
        _three(),
        _config(model="openai-compatible"),
        backend_factory=_Factory(backend),
    )
    detail = {o.id: o for o in run.results[0].cases}["a"].detail
    assert "sk-declared-canary" not in detail and "<hidden>" in detail, detail


def test_a_reply_never_carries_a_secret_into_a_scorer_detail_or_a_candidate():
    """Credential-bearing replies are unjudged and produce no candidate."""
    suite = _suite(_line("a", "Reply ACK a.", "ACK"))
    backend = _Scripted(["not ACK but canary-key"])
    run = run_live(
        [suite],
        _config(),
        backend_factory=_Factory(backend),
        secrets=("canary-key",),
    )
    (outcome,) = run.results[0].cases
    assert outcome.outcome == "unjudged" and "canary-key" not in outcome.detail
    assert outcome.detail == "unjudged: reply contained a credential"
    assert run.candidates == []


def test_the_declared_secrets_are_read_through_the_config_loader(monkeypatch):
    """Each credential variable is read by scripts/config_loader.py `env`, so
    a name config/project.json does not declare is refused, never read."""
    from scripts import config_loader

    asked = []
    real = config_loader.env

    def spy(name, environ=None, root=None):
        asked.append(name)
        return real(name, environ, root)

    monkeypatch.setattr(config_loader, "env", spy)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-loader-canary")
    backend = _Scripted([RuntimeError("echo sk-loader-canary"), "ACK", "ACK"])
    run = run_live(
        _three(),
        _config(model="openai-compatible"),
        backend_factory=_Factory(backend),
    )
    detail = {o.id: o for o in run.results[0].cases}["a"].detail
    assert "sk-loader-canary" not in detail and "<hidden>" in detail, detail
    assert asked == ["OPENAI_API_KEY"], asked


def test_live_records_the_model_reply_not_the_doer_output():
    # Replay hands recorded.response to the doer as the model's reply, so a
    # candidate must carry that reply; a doer that parses or strips it would
    # otherwise record its own output, and a promotion would lose the reply.
    shouting = dict(DOERS, prompt=lambda text, b: b.run(text).strip().upper())
    suite = _suite(_line("a", "Reply ACK a.", "ack"))
    backend = _Scripted(["  ack\n"])
    run = run_live(
        [suite], _config(), backend_factory=_Factory(backend), doers=shouting
    )
    assert [o.outcome for o in run.results[0].cases] == ["pass"]
    ((_suite_name, (cand,)),) = run.candidates
    assert cand["recorded"]["response"] == "  ack\n"
    assert cand["recorded"]["sha256"] == _sha("  ack\n")
    promoted = _suite(json.dumps(cand, sort_keys=True))
    assert [o.outcome for o in replay([promoted], 1.0, doers=shouting)[0].cases] == [
        "pass"
    ]


@pytest.mark.parametrize(
    "secret, reply, scorer",
    [
        ("A", "ACK", {"name": "exact", "params": {"expected": "ACK"}}),
        (
            "credential-canary",
            "credential-canary",
            {"name": "contains", "params": {"substring": "hidden"}},
        ),
    ],
)
def test_a_redacted_reply_is_unjudged_never_scored(secret, reply, scorer):
    from dataclasses import replace

    line = json.loads(_line("a", "Reply ACK.", "ACK"))
    line["scorer"] = scorer
    cfg = replace(_config(), threshold=0.01)
    run = run_live(
        [_suite(json.dumps(line))],
        cfg,
        backend_factory=_Factory(_Scripted([reply])),
        secrets=(secret,),
    )
    (outcome,) = run.results[0].cases
    assert outcome.outcome == "unjudged"
    assert outcome.detail == "unjudged: reply contained a credential"
    assert outcome.response_sha256 is None
    assert run.results[0].result == "fail"
    assert run.candidates == []


def test_a_reply_redacted_by_the_adapter_is_unjudged_after_doer_strips_it(monkeypatch):
    from models import get_model
    from models import openai_compatible as adapter
    from scripts.child_env import load_policy

    policy = load_policy()._replace(
        allowed_hosts={"openai-compatible": ("llm.example",)}
    )
    monkeypatch.setattr(adapter, "load_policy", lambda: policy)
    monkeypatch.setenv("OPENAI_API_KEY", "credential-canary")
    backend = get_model(
        "openai-compatible",
        base_url="https://llm.example/v1",
        transport=lambda *a: {
            "choices": [{"message": {"content": "credential-canary"}}]
        },
    )
    doers = dict(DOERS, prompt=lambda text, b: b.run(text).strip())
    run = run_live(
        [_suite(_line("a", "Reply ACK.", "ACK"))],
        _config(model="openai-compatible"),
        backend_factory=_Factory(backend),
        doers=doers,
    )
    assert run.results[0].cases[0].outcome == "unjudged"
    assert run.candidates == []


@pytest.mark.parametrize("error", [RuntimeError, ModelUnavailable])
def test_a_redacted_reply_is_retained_unjudged_when_the_doer_refuses_it(error):
    def refusing(text, backend):
        backend.run(text)
        raise error("cannot parse redacted reply")

    run = run_live(
        [_suite(_line("a", "Reply ACK.", "ACK"))],
        _config(),
        backend_factory=_Factory(_Scripted(["credential-canary"])),
        doers=dict(DOERS, prompt=refusing),
        secrets=("credential-canary",),
    )
    assert run.results[0].cases[0].outcome == "unjudged"
    assert run.results[0].cases[0].detail == "unjudged: reply contained a credential"
    assert run.candidates == []
    assert run.results[0].result == "fail"


@pytest.mark.parametrize(
    "reply, adapter_redacts, outcome",
    [
        ("credential-canary", False, "unjudged"),
        ("<hidden>", True, "unjudged"),
        ("<hidden>", False, "pass"),
        ("NAK", False, "fail"),
    ],
)
def test_only_judged_unchanged_live_answers_can_be_promoted(
    reply: str, outcome: str, *, adapter_redacts: bool
) -> None:
    from models import RedactedText, get_model

    text = "Reply ACK."
    line = {
        "schema_version": 1,
        "id": "a",
        "input": {"doer": "prompt", "text": text},
        "scorer": {"name": "contains", "params": {"substring": "hidden"}},
        "recorded": {
            "response": "<hidden>",
            "sha256": sha256_text("<hidden>"),
            "prompt_sha256": prompt_sha256("prompt", text),
            "source": "authored",
            "model": None,
        },
    }
    suite = Suite(
        "unit", SOURCE, parse_cases(json.dumps(line), source=SOURCE, schema_version=1)
    )
    cfg = EvalConfig(
        case_schema="config/evals/eval-case.schema.json",
        report_schema="config/evals/eval-report.schema.json",
        dataset_dir="evals/datasets",
        report_dir=".evidence/evals",
        threshold=1.0,
        live_model="fake",
        live_max_calls=1,
    )
    answer = RedactedText(reply) if adapter_redacts else reply
    run = run_live(
        [suite],
        cfg,
        backend_factory=lambda *a, **k: get_model("fake", reply=answer),
        secrets=("credential-canary",),
    )
    assert run.results[0].cases[0].outcome == outcome
    if outcome == "unjudged":
        assert run.candidates == []
        return
    ((_name, (candidate,)),) = run.candidates
    promoted = Suite(
        "unit",
        SOURCE,
        parse_cases(json.dumps(candidate), source=SOURCE, schema_version=1),
    )
    assert replay([promoted], 1.0)[0].cases[0].outcome == outcome


@pytest.mark.parametrize("mode", ["replay", "live"])
def test_deep_second_json_reply_fails_only_that_case(mode):
    from dataclasses import replace

    deep = '{"n":1,"extra":' + "[" * 1000 + "0" + "]" * 1000 + "}"
    suite = _suite(
        *[
            _line(name, "Reply ACK.", "ACK")
            for name in ("a-before", "b-deep", "c-after")
        ]
    )
    suite.cases[1] = replace(
        suite.cases[1],
        scorer_name="json_fields",
        params={"fields": {"n": 1}},
        response=deep,
        response_sha256=sha256_text(deep),
    )
    if mode == "replay":
        (result,) = replay([suite], 0.5)
    else:
        replies = iter(["ACK", deep, "ACK"])

        class Backend(ModelBackend):
            name = "fake"

            def run(self, prompt, **opts):
                return next(replies)

        run = run_live(
            [suite], _config(), backend_factory=lambda *a, **k: Backend(), secrets=()
        )
        (result,) = run.results
        assert run.calls == 3
    assert [case.outcome for case in result.cases] == ["pass", "fail", "pass"]
    assert "not JSON" in result.cases[1].detail
