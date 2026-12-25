"""
title: REST API (FastAPI)
layer: backend
public_api: no
summary: Thin FastAPI transport over the backend domain; auto OpenAPI. A browser page on another origin may read GET answers only when config/project.json `transports.rest.cors_origins` lists that origin (scripts/config_loader.py cors_origins); an empty list adds no CORS header.
"""

from __future__ import annotations

import runpy
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

_ROOT = Path(__file__).resolve().parents[2]
_imports = runpy.run_path(str(_ROOT / "scripts" / "import_paths.py"))
with _imports["project_imports"](str(_ROOT)):
    from scripts import config_loader
    from scripts.import_paths import load_module

    if TYPE_CHECKING:
        from api.rest_fastapi.schemas import ThingIn, ThingOut
    else:
        schemas = load_module(
            str(Path(__file__).with_name("schemas.py")), "_keel_rest_schemas"
        )
        ThingIn, ThingOut = schemas.ThingIn, schemas.ThingOut
    from backend import do_thing
    from backend.shared import project_identity

# Titled after THIS project, read from config/project.json (the manifest check_H
# already keeps true). Not a copier answer: an answer is fixed at generation and
# goes stale on the first rename, and a literal here means every generated project
# serves the template's name — which is what it did.
_NAME, _TITLE = project_identity(str(_ROOT))
app = FastAPI(title="%s API" % _TITLE, version="0.0.0")

# A frontend that proxies /api is on this origin and needs no entry; one that
# calls the API across origins does. GET only: a listed page reads, never writes.
_ORIGINS = config_loader.cors_origins(str(_ROOT))
if _ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_ORIGINS,
        allow_methods=["GET"],
        allow_headers=["*"],
    )

# Mount the read-only showcase API (overview/features/checks/wiki/search) when this
# project kept the showcase. `copier.yml`'s `showcase` answer prunes the read model
# and this router together, so decide on the FILE's presence rather than catching
# ImportError: a showcase that is present but broken must still fail loudly instead
# of the app quietly starting with fewer routes than it should have.
if (Path(__file__).resolve().parent / "showcase_api.py").is_file():
    with _imports["project_imports"](str(_ROOT)):
        showcase = load_module(
            str(Path(__file__).with_name("showcase_api.py")), "_keel_rest_showcase"
        )
        app.include_router(showcase.build_showcase_router(str(_ROOT)))


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/things", response_model=ThingOut)
def create_thing(body: ThingIn) -> ThingOut:
    thing = do_thing(body.name, body.value)  # delegate to the domain
    return ThingOut(name=thing.name, value=thing.value)
