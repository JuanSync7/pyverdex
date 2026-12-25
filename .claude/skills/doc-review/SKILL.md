---
name: doc-review
description: Review the documentation against docs/guides/doc-style.md — stale `updated:` stamps, backticked paths that resolve to nothing, and every roster's `Not for` cell — and, when asked, apply one gated edit per finding. Use when the user asks to check, review, freshen, or tidy the docs, to make the READMEs say what ships, or to find documentation drift. Dry-run by default; every applied edit is gated on `make check-docs` and restored file by file if red.
---

# Doc review

This skill is a **thin, vendor-specific trigger** over a vendor-agnostic doer. It
holds no logic — it only says "run the doc-review doer" and how to read the
result. The reasoning lives in `agents/doc_reviewer/` (model from `models/`), the
deterministic facts in `scripts/jobs/review_docs.py`, the gate in `make check-docs`.
See `docs/guides/doc-style.md`.

## When to use
The user wants the documentation *reviewed* — kept current, unambiguous, with every
roster cell true — not the gate run (that is `make check`, on every commit) and not
prose written from scratch.

## How to run

1. **Dry-run first** (default — gathers the findings, retrieves the rules, gates the
   read-only baseline, calls no model, writes nothing):
   ```
   make doc-review
   ```
   or, for the full report: `.venv/bin/python scripts/doc_review.py --json`. Read
   `stale`, `unresolved`, `rosters`, and `candidates` (the chunks the model would be
   asked about, in order). `preview` is the exact prompt the first chunk would get.
   If `stale` is above 0, run `make restamp-docs` first: a stale stamp is never a
   chunk, and it keeps `make check-docs` red, so `baseline_green` is false and an
   execute run would stop before its first edit.

2. **Execute** once the dry-run looks right (one bounded edit per chunk, applied
   through the gated `apply_refactor`, which **restores** each file of an edit
   that turns `make check-docs` red, one file at a time; a restore that fails
   stops the run with a named error):
   ```
   .venv/bin/python scripts/doc_review.py --execute --json
   ```
   An execute run makes up to `--max-chunks` model calls, and it refuses with
   exit 2 unless `config/project.json` `agents.max_model_calls` approves that
   many (the default 0 approves none). Each call is counted, and a run whose
   work needs more stops at the bound with exit 1; rerun to resume it. A saved
   run on another model, or with more left than the bound, is refused with
   exit 2 naming the snapshot. Ask the user before raising the cap:
   model calls cost money.

3. **Report** `applied` (files whose edit passed the gate) vs `skipped` (chunks
   the model declined, or whose edit was rolled back). `declined` lists the
   skipped chunks the model answered with no edit. A chunk is *done* only if
   the gate stayed green — never on self-assessment.

## Rules
- Default to dry-run; only pass `--execute` after the preview is reviewed.
- Never bypass the doer with a raw edit — the gate is the definition of done
  (root `AGENTS.md`; CONVENTIONS §17).
- Pick the model with `--model <name>` from the `models/` registry; never name a
  provider here. If no model is available the doer says so and exits 0.
- What the gate already fails on (a dead link, a roster that names a missing
  member) is not this skill's job: fix it, then review.
