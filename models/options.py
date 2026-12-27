"""
title: Model adapter options
layer: backend
public_api: no
summary: Reads config/project.json `models.options`: the server address and model name a project sets for an adapter, so changing either is a config edit and not a code change.

A name no adapter has, or an option its adapter does not take, is refused, since
ignoring it would run another model than the config says. A configured `base_url`
still goes through the adapter's own `models.allowed_hosts` check.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Collection, Mapping

from scripts import config_loader

__all__ = ["configured_options"]

_OPTIONS = ("models", "options")
_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _refuse(entry: str, why: str) -> config_loader.WrongValue:
    line = "%s: models.options.%s %s" % (
        config_loader.CONFIG_FILE,
        config_loader.shown(entry, bare=True),
        why,
    )
    # The loader's contract for a ConfigError: its lines are on stderr.
    sys.stderr.write(line + "\n")
    return config_loader.WrongValue(config_loader.CONFIG_FILE, [line])


def configured_options(
    adapter: str, accepted: Mapping[str, Collection[str]]
) -> dict[str, str]:
    """The options config/project.json gives *adapter*; *accepted* maps every
    registered adapter to the argument names it takes."""
    table = config_loader.resolve(
        config_loader.read(_REPO),
        config_loader.rows(_OPTIONS),
        config_loader.CONFIG_FILE,
    )[_OPTIONS]
    for name in sorted(table):
        if name not in accepted:
            raise _refuse(
                name, "names no registered adapter; one of %s" % sorted(accepted)
            )
        for option in sorted(set(table[name]) - set(accepted[name])):
            raise _refuse(name, "sets `%s`, which that adapter does not take" % option)
    return dict(table.get(adapter, {}))
