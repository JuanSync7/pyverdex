---
schema: keel-doc/1
title: Running evals
kind: eval
layer: n/a
status: template
owner: TBD
summary: How to replay the eval suites, run them live under the call cap, read the report, author a case with its hashes, and promote a live answer into the dataset.
id: evals-readme-run
created: 2026-06-17
updated: 2026-12-25
visibility: internal
canonical: true
---

# Running evals

`README.md` in this directory says what the harness is and why. This page is
the how-to. Every setting named here is a config/project.json `evals` key;
`docs/reference/settings.md` lists each one with its default.

## Replay: `make eval`

```sh
make eval            # scripts/run_evals.py --mode replay
```

It reads every `.jsonl` file in `evals.dataset_dir` (`evals/datasets`), runs
each case's doer against its recorded response, and writes the report to
`<evals.report_dir>/replay.json` (`.evidence/evals/replay.json`). It makes no
model call and reads no credential. `make verify` runs it after `test`.

It refuses to run (exit 2) when `evals.report_dir` is a path git does not
ignore, because a report there would dirty the tree. Where git is not
installed, or no repository holds the project, there is no tree to dirty and
it runs. A git command that ran and failed is neither: it refuses with exit 2
and quotes git's status and stderr.

## Reading the report

The report follows `config/evals/eval-report.schema.json`.

- `result` is `pass`, `fail`, `absent` or `refused`. A report whose result is
  `incomplete` was left by a run that crashed. A run that refuses the
  config/project.json `evals` block writes no report and deletes the earlier
  one, so a missing report after exit 14 (`CONFIG`) is that refusal; the
  message names the key. A merge-conflict hunk is exit 2 (`USAGE`).
- `reasons` says why, from a closed list: `below-threshold`, `case-error`,
  `stale-recording`, `backend-absent`, `cap-exceeded`, `refused`, `incomplete`, `case-unjudged`.
- `suites[].cases[]` gives each case's `outcome` and a one-line `detail`.
- `spend_basis` is `billed`, `notional` or `unknown`. Declare each adapter's
  basis in config/project.json `evals.spend_basis.<adapter>`; the loader
  defaults an undeclared adapter to `unknown` and refuses every other value,
  including a declaration for an adapter the run does not select.
- `calls` counts model calls. The harness measures no spend or token
  amounts, so the report holds none.

A `stale` outcome means the code now sends a different prompt than the one the
response was recorded for. Its detail names the new prompt hash.

## Authoring a case

One line per case, keys sorted, no spaces after separators:

```json
{"id":"my-case","input":{"doer":"prompt","text":"Reply ACK."},"recorded":{"model":null,"prompt_sha256":"sha256:…","response":"ACK","sha256":"sha256:…","source":"authored"},"schema_version":1,"scorer":{"name":"exact","params":{"expected":"ACK"}}}
```

Compute both hashes with the library, never by hand:

```sh
PYTHONPATH=. python -c 'from evals import prompt_sha256, sha256_text; print(prompt_sha256("prompt", "Reply ACK.")); print(sha256_text("ACK"))'
```

`prompt_sha256` runs the real doer, so the hash matches what replay will send.
Alternatively, write the case with any valid hash, run `make eval`, and copy
the new hash from the stale case's detail.

`recorded.response` is the model's reply as the model would send it, not the
doer's answer: replay hands it to the doer, which builds the answer the scorer
judges. For `prompt` and `triage` the two are the same text. Each other agent's
doer is named after the agent's package (`doc_reviewer`, `index_enforcer`,
`practice_refactor`, `wiki_navigator`), and its `input.text` is one JSON object
holding exactly that agent's model-step inputs; a key missing, an extra key or a
value of the wrong type is that case's error, before any model call. A doer
that proposes an edit answers with the parsed spec as canonical JSON, or `null`
when the reply declines, so the scorer judges what the agent would apply, and a
reply wrapped in a code fence judges the same as a bare one.

## Live: `make eval-live`

```sh
make eval-live       # scripts/run_evals.py --mode live
```

Before the first live run, set four keys:

1. `evals.live.model`: a name from `models.list_models()` (default `null`, which
   refuses the run).
2. `evals.live.model_options`: keyword arguments for that adapter, such as
   `base_url` and `model` for `openai-compatible`; one left out is the
   project's `models.options`, then the adapter's default. These options choose where
   the adapter's credential is sent, so `openai-compatible` refuses (exit 2,
   before any call) an `api_key_env` that config/project.json
   `models.credential_env.openai-compatible` does not list, and a `base_url`
   that is not an http or https URL with a host and no user part, query or fragment, written without a space, a control character, a backslash or a non-ASCII letter.
3. `models.allowed_hosts.openai-compatible`: list the host of that
   `base_url`, as `host`, or `host:port` for a port other than the scheme's
   default (`models/README.md` gives the form). The list ships empty, so the
   adapter refuses every host (exit 2, before any call) until you list one,
   and it refuses a redirect rather than follow it. Anyone who can edit
   `config/project.json` can still list a host of their choosing and receive
   the declared key: review a change to this list or to `model_options` as
   you would a change to a credential. The list is defence in depth, not a
   sandbox.
4. `evals.live.max_calls`: at least the number of cases. The default is `0`,
   which approves no calls. The cap is checked before any call, and a run that
   would exceed it is refused (exit 2).

The cost of one case is unknown in advance: it depends on the model, the
endpoint and the prompt length. The report counts the calls made in `calls`.

A live run deletes `<evals.report_dir>/live-candidates/` and then writes one
candidate line per judged case to
`<evals.report_dir>/live-candidates/<suite>.jsonl`, with the model's reply in
`recorded.response`, so a promoted line replays as the model answered. It
never edits the dataset. `models.redact` replaces each declared credential's
literal, percent-encoded (`urllib.parse.quote` with `safe=""`), and standard/urlsafe
base64 UTF-8 forms in case details and candidate replies. Other re-encodings
and split copies are not covered. A declared non-empty credential shorter than
eight characters is a config refusal naming its variable.

A reply redacted by an adapter or the harness is not scored. Its outcome is
`unjudged`, its detail is `unjudged: reply contained a credential`, and its
scored response hash is null. The suite fails with `case-unjudged` regardless
of the threshold. Redacted replies and answers a scorer refused produce no
promotion candidate: replay cannot recover whether such an answer was judged.

An incomplete model reply is a case error with its finish reason, including
when an edit agent declines it. The next case continues and the failed case
produces no promotion candidate. A model process start failure is also a case
error, carrying its error code.

## Promoting a live answer

1. Copy one line from `.evidence/evals/live-candidates/<suite>.jsonl` over the
   line with the same id in `evals/datasets/<suite>.jsonl`.
2. Review the diff. It is one line, and its `recorded.source` is `model`.
3. Run `make eval`.

## Exit codes

| Code | Meaning |
|------|---------|
| 0 | Every suite passed |
| 1 | A suite failed: `below-threshold`, `case-error`, `stale-recording` or `case-unjudged` |
| 2 | Usage or other refusal: a config merge-conflict hunk, a malformed or empty dataset, the call cap, a null or unknown model, invalid model options, an `evals.report_dir` git does not ignore, or a git command that ran and failed |
| 11 | The live backend is absent (live only): `BACKEND_ABSENT` |
| 14 | Configuration refused: an invalid `evals` setting or a setting the live model reads (`CONFIG`) |

The shared exit-code table is in
[`docs/guides/limits-and-troubleshooting.md`](../docs/guides/limits-and-troubleshooting.md#exit-codes).
