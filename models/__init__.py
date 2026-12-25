"""
title: Models public API
layer: backend
public_api: yes
summary: IncompleteReply and ModelStartError are public RuntimeError subclasses for unfinished replies and process start failures; get_model(name) -> a ModelBackend the agents/app run on; choose_model(name) says which model that is and whether it was the registry default; CountedModel and ModelMeter hold a run's backend to its approved model-call count, approve_resume holds a saved run to the approved model and count and approve_same_flags to the flags it was started with, and approved_cap reads that count from config/project.json; redact and declared_secrets are the one step that keeps a credential out of any text an adapter returns or raises (HIDDEN stands where it was, and the string subclass RedactedText signals that a reply must not be scored); SessionBudget holds a long-lived caller to a total across all its runs, read by approved_session_cap, which check_session_total holds the per-run cap within.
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
