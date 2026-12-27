---
schema: keel-doc/1
title: API — REST (FastAPI)
kind: api
layer: backend
status: template
owner: TBD
public_api: api/rest_fastapi/openapi.json
tags: []
summary: Thin FastAPI REST transport; auto-generates the OpenAPI contract.
id: api-rest-fastapi-readme
created: 2026-06-17
updated: 2026-12-27
visibility: internal
canonical: true
---

# API — REST (FastAPI)

Thin FastAPI REST transport; auto-generates the OpenAPI contract.

A FastAPI app that exposes the domain over REST and auto-generates
the OpenAPI document. For a direct install, run `pip install -r requirements.txt`
from `api/rest_fastapi/`. From the project root, read the configured port and serve:

```bash
port="$(python3 scripts/config_get.py transports.rest.port)" || exit "$?"
python3 api/rest_fastapi/serve.py --port "$port" --reload
```

From the project root, `make run-api` reads
`config/project.json` `transports.rest.port` through `scripts/config_get.py`
and passes it to `serve.py --port` with `--reload`; the shipped default is 8000.
The API docs are at `/docs`. In a checkout, the project's
`transport` extra holds the same packages and `pip install -e ".[dev]"` brings
it; `make check-venv` fails a venv without them, and
tests/integration/test_transport_requirements_gate.py holds the extra and `requirements.txt`
equal.

- `app.py` — routes; each calls `backend.do_thing` (thin). A page on another
  origin may read GET answers only when config/project.json
  `transports.rest.cors_origins` lists that origin.
- `schemas.py` — Pydantic HTTP DTOs that MIRROR `src/shared/`.
- `openapi.json` — checked-in contract snapshot.
- `export_openapi.py` — regenerates `openapi.json` from the app.
- `serve.py` — the server entry: caps the process's memory and owns its stop
  signals through `scripts/resource_limits.py`, so SIGTERM drains the calls in
  flight for config/project.json `transports.serve.shutdown_grace_seconds` and
  exits 0.
- `aad/` — optional **agent-surface adapter**: exposes a neutral
  `AgentSurface` (`src/backend/agent_surface/`) as a discoverable agent over
  the AAD wire format (one dialect; see `docs/guides/agent-surface.md`).
