#!/usr/bin/env python3
"""
title: Preflight local gate installs
kind: script
layer: n/a
summary: Checks the selected Python environment, recorded scanner, applicable shell tools and each frontend journey's browser without running gates or installing anything; shared guards own their diagnostics, and any refused install exits 2. Successful checks are silent. With `--browsers` as its first argument it judges only the named apps' journey browsers, the verdict scripts/doctor.py asks for per app.
effect: read-only
"""

import contextlib
import io
import json
import os
import re
import subprocess
import sys

_SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import check_python_version  # noqa: E402
import config_loader  # noqa: E402
import git_tree  # noqa: E402
import scan_secrets  # noqa: E402
import shell_gate  # noqa: E402
from child_env import ChildEnvError, build_child_env  # noqa: E402
from exit_codes import ExitCode, finish, report  # noqa: E402

ROOT = os.path.dirname(_SCRIPTS)
_BROWSER = ("layers", "frontend", "journey", "browser_executable")
# scripts/doctor.py asks for one app's browser verdict apart from the rest.
_BROWSERS_ONLY = "--browsers"
_PROBE_TIMEOUT = ("layers", "frontend", "browser_probe", "timeout_seconds")
_PROBE_STDERR = ("layers", "frontend", "browser_probe", "stderr_max_chars")
# Node prints loader frames before the cause; prefer Error classes or error: lines.
# Node's diagnostic grammar is parser code, not a project-tunable setting.
_PROBE_ERROR_LINE = re.compile(r"^(?:\w*Error\b(?: \[\w+\])?|(?i:error)):")
# Chromium's default headless journey uses the headless-shell executable, not
# chromium.executablePath()'s full browser. Ask the installed, pinned runner's
# registry so revision, platform and PLAYWRIGHT_BROWSERS_PATH stay its decision.
_BROWSER_PATH = """
const bundle = require.resolve('playwright-core/lib/coreBundle', {paths: [process.cwd()]});
const {registry} = require(bundle).registry;
process.stdout.write(registry.findExecutable('chromium-headless-shell').executablePath());
"""


def _probe_refused(folder, app, stderr, max_chars):
    """Refuse a failed browser probe with its installed runner version and remedy."""
    metadata = os.path.join(
        folder, "node_modules", "@playwright", "test", "package.json"
    )
    try:
        with open(metadata, encoding="utf-8") as stream:
            package = json.load(stream)
        config_loader.check_json_depth(package)
        version = package["version"]
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        RecursionError,
    ):  # noqa: DROP001 -- metadata only enriches the refusal naming its unreadable path
        version = None
    if isinstance(version, str) and version.strip():
        installed = "installed Playwright version %s" % config_loader.shown(
            version, bare=True
        )
    else:
        installed = (
            "installed Playwright version is unreadable at %s"
            % config_loader.shown(metadata, bare=True)
        )
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    detail = next(
        (line for line in lines if _PROBE_ERROR_LINE.search(line)),
        lines[0] if lines else "",
    )
    if len(detail) > max_chars:
        mark = "..."[:max_chars]
        detail = detail[: max_chars - len(mark)] + mark
    if detail:
        installed += "; " + config_loader.shown(detail, bare=True)
    return report(
        ExitCode.USAGE,
        "scripts/preflight.py _BROWSER_PATH probe failed (%s)" % installed,
        app,
        "update the probe in scripts/preflight.py or set "
        "layers.frontend.journey.browser_executable to an installed executable, then rerun",
    )


def _browsers(root, apps, loaded):
    """Require each frontend journey's cached browser or configured executable."""
    if not apps:
        return ExitCode.OK
    values = config_loader.resolve(
        loaded,
        config_loader.rows(_BROWSER, _PROBE_TIMEOUT, _PROBE_STDERR),
        config_loader.CONFIG_FILE,
    )
    override = values[_BROWSER]
    for app in apps:
        folder = os.path.join(root, app)
        executable = override
        if executable is None:
            try:
                proc = subprocess.run(
                    ["node", "-e", _BROWSER_PATH],
                    cwd=folder,
                    env=build_child_env(root=root),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    universal_newlines=True,
                    # A local registry lookup should be quick; a hung Node must not stall verify.
                    timeout=values[_PROBE_TIMEOUT],
                )
            except subprocess.TimeoutExpired as exc:
                return report(
                    ExitCode.USAGE,
                    "node did not answer within the limit (%s seconds)" % exc.timeout,
                    app,
                    "check the node on PATH, then rerun make preflight",
                )
            except OSError as exc:
                if not (isinstance(exc, FileNotFoundError) and exc.filename == "node"):
                    return report(
                        ExitCode.USAGE,
                        "node could not be started (%s)"
                        % config_loader.shown(str(exc), bare=True),
                        app,
                        "check the node on PATH, then rerun make preflight",
                    )
                return report(
                    ExitCode.USAGE,
                    "node cannot locate the journey browser (%s)"
                    % config_loader.shown(str(exc), bare=True),
                    app,
                    "install Node.js and run `make fe-install` and `make fe-browsers`, then rerun",
                )
            if proc.returncode or not proc.stdout.strip():
                return _probe_refused(folder, app, proc.stderr, values[_PROBE_STDERR])
            executable = proc.stdout.strip()
        path = os.path.join(folder, executable)
        if not executable or not os.path.isfile(path) or not os.access(path, os.X_OK):
            return report(
                ExitCode.USAGE,
                "the journey browser is not installed at %s"
                % config_loader.shown(path, bare=True),
                app,
                "run `make fe-browsers`; if layers.frontend.journey.browser_executable "
                "is set, install that executable or set it to null to use the cache",
            )
    return ExitCode.OK


def _refused(root):
    """Report that preflight refused a required local install."""
    return report(
        ExitCode.USAGE,
        "a required local install is unavailable",
        root,
        "follow the advice above, then rerun make preflight",
    )


def main(argv=None, root=None):
    """Check local verify requirements, returning success silently or refusing with advice."""
    args = sys.argv[1:] if argv is None else argv
    if args == ["--help"]:
        sys.stdout.write(
            "Check local verify installs without running gates; arguments are frontend app directories. "
            "With %s before them, only their journey browsers are checked.\n"
            % _BROWSERS_ONLY
        )
        return ExitCode.OK
    root = ROOT if root is None else root
    try:
        loaded = config_loader.read(root)
        if args[:1] == [_BROWSERS_ONLY]:
            return _browsers(root, args[1:], loaded)
        # Imports needing the project floor happen only after the 3.6-safe guard.
        with contextlib.redirect_stdout(io.StringIO()):
            if check_python_version.main() != ExitCode.OK:
                return _refused(root)
            import check_venv

            if check_venv.main(root=root, loaded=loaded) != ExitCode.OK:
                return _refused(root)
        status = scan_secrets.check_install(root, scan_secrets.settings(root))
        if status != ExitCode.OK:
            return _refused(root)
        status = shell_gate.check_install(
            root, shell_gate.settings(root, loaded=loaded)
        )
        if status != ExitCode.OK:
            return _refused(root)
        if _browsers(root, args, loaded) != ExitCode.OK:
            return _refused(root)
        return ExitCode.OK
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "preflight: the project settings are refused",
            "; ".join(exc.lines),
            "fix config/project.json, then rerun make preflight",
        )
    except (
        ChildEnvError,
        git_tree.PathEscape,
        git_tree.NoGitError,
        git_tree.GitFailedError,
        OSError,
        subprocess.TimeoutExpired,
    ) as exc:
        return report(
            ExitCode.USAGE,
            "a local install could not be checked (%s)"
            % config_loader.shown(str(exc), bare=True),
            root,
            "fix the named input, then rerun make preflight",
        )


if __name__ == "__main__":
    finish(main())
