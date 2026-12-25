"""
title: Backend util
layer: backend
public_api: yes
summary: Generic, domain-agnostic helpers (no domain knowledge here).
"""

from ._json import JSON_MAX_DEPTH, JsonTooDeep, check_json_depth

__all__ = ["JSON_MAX_DEPTH", "JsonTooDeep", "check_json_depth"]
