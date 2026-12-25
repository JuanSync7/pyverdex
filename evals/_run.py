"""
title: Eval runs — replay recorded responses, or a capped live run through the model registry
layer: n/a
public_api: no
summary: replay drives every case's real doer against a backend that answers with the case's recorded response, so the prompt the code sends today is hashed and compared with the recording (a mismatch is stale, never scored) and no model is called. A scorer's ScoringRefused is recorded through _error as that case's error in replay and run_live, and run_live omits its unjudged candidate; any other exception a scorer raises propagates out of replay and run_live, so a live run that hits one returns no candidates. run_live checks the null model and the call cap before it constructs a backend, builds the one config/project.json `evals.live` names through models.get_model, counts every call and stops at the cap (a models.CountedModel subclass), marks the rest of the run not-run once the backend is absent, lets a scripts/config_loader.py ConfigError raised by the backend (such as a models.timeout_seconds entry read at the call) stop the run, since it would fail every case alike, records any remaining exception from the doer call or the prompt-count check as that case's error, and returns a candidate case line for each judged answer, recording the model's reply (which replay hands back to the doer) rather than the doer's output; it never edits a dataset. An option the adapter refuses (a ValueError, such as a credential variable config/project.json `models.credential_env` does not declare) is a config refusal before any call, naming the model through scripts/config_loader.py `quoted` (hidden when it holds an `@`), and the value of each variable declared there for the model is replaced by `<hidden>` (models.redact) in every live case detail and any candidate reply, since a backend's text may echo it. A reply redacted by the adapter or this harness is unjudged with detail "unjudged: reply contained a credential" and no scored hash; its suite fails regardless of the threshold. A doer that refuses to parse a redacted reply retains that unjudged outcome. Redacted and unjudged answers produce no promotion candidate. Only unchanged replies are scored.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from models import (
    CallCapReached,
    CountedModel,
    IncompleteReply,
    ModelBackend,
    ModelUnavailable,
    RedactedText,
    declared_secrets,
    get_model,
    redact,
)
from scripts import config_loader

from ._config import ConfigError, EvalConfig
from ._dataset import Case, Suite
from ._doers import DOERS, Doer, sha256_text
from ._report import Outcome, SuiteResult, verdict
from ._scorers import SCORERS, ScoringRefused

__all__ = ["LiveRun", "SpendCapExceeded", "replay", "run_live"]

# An exception message is cut to this many characters in a case detail: enough
# to name the failure, short enough that one stack of HTML cannot fill a report.
_DETAIL = 200

BackendFactory = Callable[..., ModelBackend]


class SpendCapExceeded(CallCapReached):
    """A live run would make, or tried to make, more model calls than
    config/project.json `evals.live.max_calls` allows."""

    def __init__(self, cases: int, cap: int, calls: int) -> None:
        super().__init__(
            cap,
            calls,
            "%d case(s) against evals.live.max_calls = %d (%d call(s) made)"
            % (cases, cap, calls),
        )
        self.cases = cases


@dataclass(frozen=True)
class LiveRun:
    """What a live run produced: per-suite results, the model calls it made,
    and a candidate case line per judged case, grouped by suite name."""

    results: list[SuiteResult]
    calls: int
    candidates: list[tuple[str, list[dict[str, object]]]] = field(default_factory=list)


class _Recording(ModelBackend):
    """Replays one case: records the prompt sent and answers with the recorded
    response; a second call is an error, since a case judges one answer."""

    name = "replay"

    def __init__(self, response: str) -> None:
        self.response = response
        self.prompts: list[str] = []

    def run(self, prompt: str, **opts: object) -> str:
        if self.prompts:
            raise RuntimeError("doer called the model twice")
        self.prompts.append(prompt)
        return self.response


class _Counting(CountedModel):
    """The live backend held to the cap (models.CountedModel), keeping the
    prompts sent, and the replies received, for the current case."""

    def __init__(self, inner: ModelBackend, cases: int, cap: int) -> None:
        super().__init__(inner, cap)
        self.cases = cases
        self.prompts: list[str] = []
        self.replies: list[str] = []
        self.incomplete_reply: IncompleteReply | None = None

    def refusal(self) -> SpendCapExceeded:
        return SpendCapExceeded(self.cases, self.cap, self.calls)

    def run(self, prompt: str, **opts: object) -> str:
        try:
            reply = super().run(prompt, **opts)
        except IncompleteReply as exc:
            # An edit doer may decline this reply; the case must still retain
            # the model's reason and must never publish a recording of it.
            self.incomplete_reply = exc
            raise
        # Kept after the call: a call that raised is that case's error, and
        # its prompt is never read.
        self.prompts.append(prompt)
        self.replies.append(reply)
        return reply


def _error(case: Case, exc: BaseException, secrets: Sequence[str] = ()) -> Outcome:
    detail = "%s: %s" % (type(exc).__name__, _detail(exc, secrets))
    return Outcome(case.id, "error", case.scorer_name, detail, None)


def _detail(exc: BaseException, secrets: Sequence[str]) -> str:
    # Cut before truncating, so a value split by the cut cannot survive as a
    # prefix.
    return redact(str(exc), secrets)[:_DETAIL]


def _scored(case: Case, response: str) -> Outcome:
    ok, detail = SCORERS[case.scorer_name].score(response, case.params)
    return Outcome(
        case.id,
        "pass" if ok else "fail",
        case.scorer_name,
        detail,
        sha256_text(response),
    )


def _unjudged(case: Case) -> Outcome:
    return Outcome(
        case.id,
        "unjudged",
        case.scorer_name,
        "unjudged: reply contained a credential",
        None,
    )


def _suite_result(
    suite: Suite, outcomes: list[Outcome], threshold: float
) -> SuiteResult:
    names = [o.outcome for o in outcomes]
    passed = names.count("pass")
    result, reasons = verdict(passed, len(outcomes), threshold, names)
    return SuiteResult(
        suite.name,
        suite.dataset,
        len(outcomes),
        passed,
        result,
        reasons,
        sorted(outcomes, key=lambda o: o.id),
    )


def _one_prompt(prompts: Sequence[str]) -> str:
    if len(prompts) != 1:
        raise RuntimeError(
            "doer sent %d prompts; a case judges exactly one" % len(prompts)
        )
    return prompts[0]


def _replay_case(case: Case, doers: Mapping[str, Doer]) -> Outcome:
    rec = _Recording(case.response)
    try:
        response = doers[case.doer](case.text, rec)
        prompt = _one_prompt(rec.prompts)
    except Exception as exc:  # noqa: BLE001 — any doer failure is this case's error
        return _error(case, exc)
    sent = sha256_text(prompt)
    if sent != case.prompt_sha256:
        return Outcome(
            case.id,
            "stale",
            case.scorer_name,
            "prompt is now %s, recorded %s; re-record the case"
            % (sent, case.prompt_sha256),
            None,
        )
    try:
        return _scored(case, response)
    except ScoringRefused as exc:
        return _error(case, exc)


def replay(
    suites: Sequence[Suite], threshold: float, *, doers: Mapping[str, Doer] = DOERS
) -> list[SuiteResult]:
    """Judge every case's recorded response through its real doer; makes no
    model call."""
    return [
        _suite_result(s, [_replay_case(c, doers) for c in s.cases], threshold)
        for s in suites
    ]


def _candidate(
    case: Case, response: str, prompt: str, model: str, version: int
) -> dict[str, object]:
    return {
        "schema_version": version,
        "id": case.id,
        "input": {"doer": case.doer, "text": case.text},
        "scorer": {"name": case.scorer_name, "params": dict(case.params)},
        "recorded": {
            "response": response,
            "sha256": sha256_text(response),
            "prompt_sha256": sha256_text(prompt),
            "source": "model",
            "model": model,
        },
    }


def _backend(cfg: EvalConfig, model: str, factory: BackendFactory) -> ModelBackend:
    try:
        return factory(model, **cfg.live_model_options)
    except KeyError as exc:
        # `from None`: the cause's message holds the configured text this
        # line hides.
        raise ConfigError(
            "config/project.json: `evals.live.model` %s is not a registered model (%s)"
            % (config_loader.quoted(model), config_loader.shown(str(exc), bare=True))
        ) from None
    except (TypeError, ValueError) as exc:
        # TypeError: an option the adapter does not take. ValueError: one it
        # takes and refuses, such as an undeclared credential variable.
        # `from None` for the reason above.
        raise ConfigError(
            "config/project.json: `evals.live.model_options` do not fit %s (%s)"
            % (config_loader.quoted(model), config_loader.shown(str(exc), bare=True))
        ) from None


def run_live(
    suites: Sequence[Suite],
    cfg: EvalConfig,
    *,
    backend_factory: BackendFactory = get_model,
    doers: Mapping[str, Doer] = DOERS,
    secrets: Sequence[str] | None = None,
) -> LiveRun:
    """Run every case on the model config/project.json `evals.live` names.
    Raises ConfigError for a null, unknown or misconfigured model and
    SpendCapExceeded for a run above `evals.live.max_calls`, the count check
    happening before any backend is built. *secrets* are the values cut from
    every case detail (default: what the environment holds for the model's
    declared credential variables). Replies with any replacement are unjudged,
    fail the run, and produce no promotion candidate or scorer call. Only
    replies that a scorer judged produce candidates."""
    model = cfg.live_model
    if model is None:
        raise ConfigError(
            "config/project.json: `evals.live.model` is null; name a model to run live"
        )
    total = sum(len(s.cases) for s in suites)
    if total > cfg.live_max_calls:
        raise SpendCapExceeded(total, cfg.live_max_calls, 0)
    counting = _Counting(
        _backend(cfg, model, backend_factory), total, cfg.live_max_calls
    )
    if secrets is None:
        secrets = declared_secrets(model)
    results: list[SuiteResult] = []
    candidates: list[tuple[str, list[dict[str, object]]]] = []
    absent = False
    for suite in suites:
        outcomes: list[Outcome] = []
        lines: list[dict[str, object]] = []
        for case in suite.cases:
            if absent:
                outcomes.append(
                    Outcome(
                        case.id,
                        "not-run",
                        case.scorer_name,
                        "backend absent earlier in the run",
                        None,
                    )
                )
                continue
            counting.prompts = []
            counting.replies = []
            counting.incomplete_reply = None
            try:
                # The candidate must be safe to write; a replaced reply cannot
                # be judged because replacing text can change any verdict.
                response = redact(doers[case.doer](case.text, counting), secrets)
                if counting.incomplete_reply is not None:
                    raise counting.incomplete_reply
                prompt = _one_prompt(counting.prompts)
            except (SpendCapExceeded, config_loader.ConfigError):
                # The run's fault, not this case's: a refused setting (such as
                # a models.timeout_seconds entry read at the call) would fail
                # every case the same way, so it stops the run.
                raise
            except Exception as exc:  # noqa: BLE001 — any other failure is this case's error
                # Parsing a redacted reply can fail before the doer returns.
                # Keep the credential refusal, with no promotable recording.
                if len(counting.prompts) == len(counting.replies) == 1:
                    reply = redact(counting.replies[0], secrets)
                    if isinstance(reply, RedactedText):
                        outcomes.append(_unjudged(case))
                        continue
                if isinstance(exc, ModelUnavailable):
                    absent = True
                    outcomes.append(
                        Outcome(
                            case.id,
                            "absent",
                            case.scorer_name,
                            _detail(exc, secrets),
                            None,
                        )
                    )
                else:
                    outcomes.append(_error(case, exc, secrets))
                continue
            (reply,) = (redact(r, secrets) for r in counting.replies)
            if isinstance(response, RedactedText) or isinstance(reply, RedactedText):
                outcomes.append(_unjudged(case))
                continue
            try:
                outcomes.append(_scored(case, response))
            except ScoringRefused as exc:
                outcomes.append(_error(case, exc, secrets))
                continue
            # The candidate records the model's reply, not the doer's output:
            # replay hands recorded.response to the doer as that reply, and a
            # doer that parses or strips it would otherwise record its own.
            # Unjudged text must never become a valid replay recording.
            lines.append(_candidate(case, reply, prompt, model, cfg.schema_version))
        results.append(_suite_result(suite, outcomes, cfg.threshold))
        if lines:
            candidates.append((suite.name, lines))
    return LiveRun(results, counting.calls, candidates)
