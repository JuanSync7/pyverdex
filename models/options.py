"""
title: Model adapter options
layer: backend
public_api: no
summary: config/project.json `models.options`, read through scripts/config_loader.py from this checkout: the `base_url` and `model` a project builds an adapter with, so pointing one at another server or model is a config edit. `configured_options(adapter, accepted)` is the entry for *adapter*, empty when it has none; registry.py get_model passes it to the adapter beneath the caller's own arguments. The whole map is judged on each read against *accepted*, the arguments each registered adapter takes: a name no adapter has, or an option its adapter does not take, is config_loader.WrongValue naming it, since ignoring it would run another model than the config says. It decides no destination: a configured `base_url` goes through the adapter's own check against `models.allowed_hosts` (docs/adr/keel/K-0018-model-endpoint-host-allowlist.md).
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
