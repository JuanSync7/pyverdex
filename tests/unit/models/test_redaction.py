"""
title: Unit — credential redaction at the model adapter boundary
kind: tests
layer: backend
summary: Mirrors models/redaction.py. `redact` replaces every occurrence of each secret with `<hidden>`, longest first so one value inside another leaves no remainder, ignores an empty secret, and returns text with no secret in it unchanged; `declared_secrets` is the value of each variable config/project.json `models.credential_env` declares for an adapter, read through scripts/config_loader.py `env`, and nothing for an adapter that declares none or a variable that is unset; short non-empty declared secrets are refused, while names ending _DIR, _PATH or _FILE accept paths of any length and exclude their values from redaction. Percent-encoded and standard/urlsafe base64 forms are redacted; a replacement returns the string subclass RedactedText, which a second redaction preserves.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from models import HIDDEN, declared_secrets, redact  # noqa: E402

pytestmark = pytest.mark.unit


def test_every_occurrence_of_every_secret_is_replaced():
    assert redact("a sk-1 b sk-1 c tok-2", ("sk-1", "tok-2")) == (
        "a %s b %s c %s" % (HIDDEN, HIDDEN, HIDDEN)
    )


def test_the_longest_secret_goes_first_so_no_remainder_survives():
    assert redact("key-long-tail", ("key-long", "key-long-tail")) == HIDDEN


def test_an_empty_secret_and_a_text_without_one_change_nothing():
    assert redact("plain text", ("", "absent-value")) == "plain text"
    assert redact("plain text", ()) == "plain text"


def test_declared_secrets_are_the_values_the_manifest_names_for_the_adapter(
    monkeypatch,
):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-declared-value")
    monkeypatch.setenv("KEEL_UNDECLARED_SECRET", "undeclared-value")
    assert declared_secrets("openai-compatible") == ("sk-declared-value",)
    monkeypatch.delenv("OPENAI_API_KEY")
    assert declared_secrets("openai-compatible") == ()
    assert declared_secrets("no-such-adapter") == ()


@pytest.mark.parametrize("encoding", ["percent", "base64", "urlsafe-base64"])
def test_encoded_credentials_are_redacted(encoding):
    import base64
    from urllib.parse import quote

    secret = "sk-\u00ff\u00ff?+/canary"
    encoded = {
        "percent": quote(secret, safe=""),
        "base64": base64.b64encode(secret.encode()).decode("ascii"),
        "urlsafe-base64": base64.urlsafe_b64encode(secret.encode()).decode("ascii"),
    }[encoding]
    assert redact("echo " + encoded, (secret,)) == "echo " + HIDDEN


@pytest.mark.parametrize("length", [1, 7])
def test_short_declared_credentials_are_refused_by_variable_name(monkeypatch, length):
    from scripts.config_loader import ConfigError

    monkeypatch.setenv("OPENAI_API_KEY", "x" * length)
    with pytest.raises(ConfigError) as caught:
        declared_secrets("openai-compatible")
    assert "OPENAI_API_KEY" in str(caught.value)
    assert "8 characters" in str(caught.value)


def test_eight_character_declared_credential_is_accepted(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "12345678")
    assert declared_secrets("openai-compatible") == ("12345678",)


@pytest.mark.parametrize("name", ["CLAUDE_CONFIG_DIR", "SETTINGS_PATH", "CONFIG_FILE"])
@pytest.mark.parametrize("value", [".", "/c", ".claude", "longer/settings/path"])
def test_declared_paths_are_accepted_and_left_out_of_redaction(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    from models import redaction
    from scripts.child_env import load_policy

    policy = load_policy()._replace(credentials={"path-adapter": (name,)})
    monkeypatch.setattr(redaction, "load_policy", lambda: policy)
    monkeypatch.setattr(redaction.config_loader, "env", lambda key: value)
    assert declared_secrets("path-adapter") == ()
    reply = "Edit " + value + "/settings.json now."
    assert redact(reply, declared_secrets("path-adapter")) == reply


@pytest.mark.parametrize("value", [".", ".claude"])
def test_short_config_dir_does_not_change_reply_punctuation_or_paths(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", value)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    reply = "Edit .claude/settings.json now."
    assert redact(reply, declared_secrets("claude-code-headless")) == reply


def test_a_short_secret_that_looks_like_a_path_is_still_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scripts.config_loader import ConfigError

    monkeypatch.setenv("OPENAI_API_KEY", "/c")
    with pytest.raises(ConfigError, match="OPENAI_API_KEY"):
        declared_secrets("openai-compatible")


def test_redaction_marks_replacements_and_preserves_the_marker_on_rerun():
    from models import RedactedText

    hidden = redact("credential-canary", ("credential-canary",))
    assert isinstance(hidden, RedactedText)
    assert isinstance(redact(hidden, ()), RedactedText)
    assert not isinstance(
        redact("literal <hidden>", ("credential-canary",)), RedactedText
    )
