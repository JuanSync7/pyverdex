"""
title: Credential redaction at the adapter boundary
layer: backend
public_api: yes
summary: declared_secrets reads the non-empty values of the variables config/project.json models.credential_env declares for an adapter through scripts/config_loader.py, refusing a value shorter than eight characters with a ConfigError naming its variable, excluding path variables ending _DIR, _PATH or _FILE from secrets and redaction. redact replaces literal values and their percent-encoded (urllib.parse.quote with safe="") and standard/urlsafe base64 UTF-8 forms with HIDDEN, longest first in one pass; other re-encodings and split copies are not covered. RedactedText retains the string contract and signals a replacement across the adapter boundary, so evals refuse to score it. It reads the environment and writes nothing.
"""

from __future__ import annotations

import base64
import re
from collections.abc import Iterable
from urllib.parse import quote

from scripts import config_loader
from scripts.child_env import load_policy

__all__ = ["HIDDEN", "RedactedText", "declared_secrets", "redact"]

# What stands where a credential's value was.
HIDDEN = "<hidden>"


class RedactedText(str):
    """Text in which credential redaction replaced something, never to be scored.

    Adapters retain the string contract while evals can detect a replacement
    before a doer strips or parses the reply. A literal HIDDEN is no signal.
    """

    __slots__ = ()


def declared_secrets(adapter: str) -> tuple[str, ...]:
    """The values this process holds for the credential variables
    config/project.json `models.credential_env` declares for *adapter*: each
    read through scripts/config_loader.py `env`, none for an adapter that
    declares no variable, and no entry for one that is unset or empty.
    Refuse a non-empty secret shorter than eight characters by variable name:
    redacting one would corrupt otherwise unrelated replies. Path variables
    ending _DIR, _PATH or _FILE are not secrets and are excluded.
    """
    names = load_policy().credentials.get(adapter, ())
    secrets = []
    for name in names:
        value = config_loader.env(name)
        if not value or name.endswith(("_DIR", "_PATH", "_FILE")):
            continue
        if len(value) < 8:
            raise config_loader.ConfigError(
                None,
                [
                    "%s must contain at least 8 characters for credential redaction"
                    % name
                ],
            )
        secrets.append(value)
    return tuple(secrets)


def redact(text: str, secrets: Iterable[str]) -> str:
    """Replace literal, percent-encoded (quote safe=""), and standard/urlsafe
    base64 UTF-8 forms of each secret with HIDDEN; other re-encodings are not
    covered. Empty secrets are skipped. Match longest first in one pass so
    overlapping forms leave no remainder and replacements are not redacted.
    Return RedactedText when anything was replaced, retaining an input marker.
    """
    forms: set[str] = set()
    for secret in secrets:
        if not secret:
            continue
        encoded = secret.encode("utf-8")
        forms.update(
            (
                secret,
                quote(secret, safe=""),
                base64.b64encode(encoded).decode("ascii"),
                base64.urlsafe_b64encode(encoded).decode("ascii"),
            )
        )
    if not forms:
        return text
    pattern = "|".join(re.escape(s) for s in sorted(forms, key=lambda s: (-len(s), s)))
    hidden, count = re.subn(pattern, lambda _: HIDDEN, text)
    return RedactedText(hidden) if count or isinstance(text, RedactedText) else hidden
