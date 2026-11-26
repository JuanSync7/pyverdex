"""
title: Web server package
summary: Exports the FastAPI app factory for the API, web terminal and static frontend.

pyverdex web server: FastAPI API + pty web terminal + static frontend.
"""

from .app import create_app

__all__ = ["create_app"]
