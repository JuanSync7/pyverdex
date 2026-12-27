"""
title: Models public API
layer: backend
public_api: yes
summary: What the agents and the app import to talk to a model: `get_model(name)` builds the configured backend, and the rest limits its calls, keeps credentials out of its replies and names its failures.

`choose_model` says which model a name means and whether it was the default.
`approve_resume` and `approve_same_flags` hold a saved run to what was approved.
RedactedText marks a reply that must not be scored.
"""

from .budget import (
    CAP_KEY,
    SESSION_CAP_KEY,
    CallCapReached,
    CountedModel,
    ModelMeter,
    RunNotApproved,
    SessionBudget,
    SessionCapReached,
    approve_resume,
    approve_same_flags,
    approved_cap,
    approved_session_cap,
    check_session_total,
)
from .contracts import IncompleteReply, ModelBackend, ModelStartError, ModelUnavailable
from .redaction import HIDDEN, RedactedText, declared_secrets, redact
from .registry import ModelChoice, choose_model, get_model, list_models

__all__ = [
    "HIDDEN",
    "CAP_KEY",
    "CallCapReached",
    "CountedModel",
    "IncompleteReply",
    "ModelBackend",
    "ModelChoice",
    "ModelMeter",
    "ModelStartError",
    "ModelUnavailable",
    "RedactedText",
    "RunNotApproved",
    "SESSION_CAP_KEY",
    "SessionBudget",
    "SessionCapReached",
    "approve_resume",
    "approve_same_flags",
    "approved_cap",
    "approved_session_cap",
    "check_session_total",
    "choose_model",
    "declared_secrets",
    "get_model",
    "list_models",
    "redact",
]
