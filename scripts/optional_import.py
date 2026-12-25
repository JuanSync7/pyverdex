"""
title: optional_import — an absent optional dependency told apart from the project's own import failure
kind: script
layer: n/a
summary: absent_module(exc, declared) returns a sentence naming the module when exc is a ModuleNotFoundError whose `name` is a declared optional module or a parent package on a dotted component boundary and the import system itself proves that named module absent, and None for every other exception, so a caller that gets None reports a failure; environment_gap(exc, declared, root) adds a SyntaxError under an interpreter older than pyproject.toml project.requires-python's floor, which the caller must not take for a pass; enabled_extra(root, transport) names the extra an enabled transport owes, an empty string when it declares no extra, and None when the transport is not enabled; unrun_lines(what, gap, root, transport) is the verdict and the four parts of the line a --check writes when it could not run, never a pass; failure_site(exc, root) names the file and line the exception was raised in. Absence is proven without running project code: no spec for the top-level name, a top-level sys.modules entry that blocks it, or no file or directory for a dotted component in any search location below real packages. A module that exists, one that shadows its package and a package whose __init__ raises the absent name are the project's own failure, and the exception's message never decides. The shared major/minor floor reader returns None when no declared floor is readable; only check_python_version applies a 3.10 minimum. It ends no process and reads pyproject.toml plus transport configuration. Stdlib and config_loader only, 3.6-safe, because the pre-commit schema hook runs it under the host's python3. It is not a reporter (the caller writes the line through exit_codes.report) and not for a dependency whose absence is itself an error (that caller reports it).
effect: read-only
"""

import importlib.machinery
import importlib.util
import os
import re
import sys
import traceback

import config_loader

__all__ = [
    "absent_module",
    "enabled_extra",
    "environment_gap",
    "failure_site",
    "required_min",
    "unrun_lines",
]

_ENABLED = ("transports", "enabled")
_EXTRAS = ("transports", "extras")


def _interpreter():
    """The running interpreter's (major, minor); a seam the tests replace."""
    return sys.version_info[0], sys.version_info[1]


def required_min(root):
    """Return the declared (major, minor) floor from pyproject.toml, or None.

    Uses the highest >=, >, ~= or == bound, ignoring upper bounds and exclusions.
    Reads the leading major/minor regardless of a version's suffix.
    Patch versions and strictness are outside this major/minor guard.
    Missing or unreadable metadata and absent lower bounds return None.
    Unreadable integer parts return None, including the interpreter's digit limit.
    Only the version guard applies its own minimum to this result.
    Without tomllib or tomli, scans literal assignment lines instead; check_M
    requires a TOML reader to judge policy.
    """
    try:
        with open(os.path.join(root, "pyproject.toml")) as fh:
            text = fh.read()
    except (OSError, UnicodeError):  # noqa: DROP001 -- unreadable metadata declares no usable floor; callers keep syntax failures as errors
        return None
    reader = None
    try:
        import tomllib

        reader = tomllib
    except ImportError:
        try:
            import tomli

            reader = tomli
        except ImportError:  # noqa: DROP001 -- old hosts retain the documented best-effort literal scanner
            pass
    if reader is None:
        match = re.search(
            r'(?m)^[ \t]*requires-python\s*=\s*(["\'])([^"\'\n]*)\1', text
        )
        requirement = match.group(2) if match else None
    else:
        try:
            data = reader.loads(text)
        except ValueError:  # noqa: DROP001 -- invalid metadata declares no usable floor; check_M reports invalid TOML
            return None
        project = data.get("project")
        requirement = (
            project.get("requires-python") if isinstance(project, dict) else None
        )
    if not isinstance(requirement, str):
        return None
    bounds = []
    for clause in requirement.split(","):
        bound = re.match(
            r"\s*(?:>=|>|~=|==)\s*([0-9]+)(?:\.([0-9]+))?",
            clause,
        )
        if bound:
            try:
                version = (int(bound.group(1)), int(bound.group(2) or 0))
            except ValueError:  # noqa: DROP001 -- an integer beyond the interpreter's conversion limit declares no readable floor
                return None
            bounds.append(version)
    return max(bounds) if bounds else None


def _absent(name):
    """True only when the import system proves *name* is not there. Anything
    it cannot read (a module in sys.modules with no spec) is not proven."""
    parts = name.split(".")
    try:
        spec = importlib.util.find_spec(parts[0])
    except (ImportError, ValueError, AttributeError):  # noqa: DROP001 -- absent_module leaves an unreadable spec unproven so its caller reports the original import failure
        return False
    if spec is None:
        return True
    locations = spec.submodule_search_locations
    for count in range(2, len(parts) + 1):
        if locations is None:
            return False
        dotted = ".".join(parts[:count])
        if sys.modules.get(dotted) is not None:
            locations = getattr(sys.modules[dotted], "__path__", None)
            continue
        # A component name needs no imported parent; PathFinder preserves all
        # namespace locations and package/module precedence without running code.
        spec = importlib.machinery.PathFinder.find_spec(parts[count - 1], locations)
        if spec is None:
            return True
        locations = spec.submodule_search_locations
    return False


def absent_module(exc, declared):
    """A sentence naming the module when *exc* is a ModuleNotFoundError for a
    module in *declared* or its parent package that the import system proves
    absent, else None, and None means the project's own code failed. A parent
    matches only at a dotted component boundary. An ImportError that is not a
    ModuleNotFoundError, an unrelated name, a child of a declared name and a
    name the import system finds (a module shadowing its package, a package
    raising the absent name) are all None: the message text and the name alone
    never decide. The sentence names the module proved absent."""
    if not isinstance(exc, ModuleNotFoundError):
        return None
    name = exc.name
    if (
        name is None
        or not any(
            module == name or module.startswith(name + ".") for module in declared
        )
        or not _absent(name)
    ):
        return None
    return "the optional module %s is not installed" % name


def environment_gap(exc, declared, root):
    """A sentence naming what this host lacks when *exc* says only that, else
    None, and None means the project's own code failed.

    An absent declared module or its parent package (absent_module) is one
    gap. A SyntaxError is the other, and only with a readable floor and an
    interpreter older than *root*'s pyproject.toml declares: the host cannot parse
    the project, so nothing is known about what the caller checks. A caller
    must not report a pass for either; a check says so and fails or judges nothing.
    """
    absent = absent_module(exc, declared)
    if absent is not None:
        return absent
    if isinstance(exc, SyntaxError):
        floor = required_min(root)
        running = _interpreter()
        if floor is not None and running < floor:
            return "Python %d.%d is older than the %d.%d the project declares" % (
                running + floor
            )
    return None


def enabled_extra(root, transport):
    """The extra config/project.json `transports.extras` names for *transport*
    when `transports.enabled` lists it: an omitted entry returns "" (enabled
    with no extra), and a disabled transport returns None.
    Raises config_loader.ConfigError for an unreadable manifest or an enabled
    transport with a present malformed extras entry; the caller returns CONFIG."""
    values = config_loader.resolve(
        config_loader.read(root),
        config_loader.rows(_ENABLED, _EXTRAS),
        config_loader.CONFIG_FILE,
    )
    if transport not in values[_ENABLED]:
        return None
    if transport not in values[_EXTRAS]:
        return ""
    return values[_EXTRAS][transport]


def unrun_lines(what, gap, root, transport):
    """(verdict, what, on what, what next), the four parts of the line a
    --check writes when it could not run on this host (*gap* is what
    environment_gap said). The caller hands them to exit_codes.report with the
    member the verdict names: "failed" is FAILED (the manifest enables
    *transport*, with its extra named when it declares one),
    "nothing_judged" is NOTHING_JUDGED (it does not, so the gate should not
    have reached the check), "config" is CONFIG (the manifest cannot say).
    Never a pass: a contract that was not compared is not a contract that
    matched."""
    try:
        extra = enabled_extra(root, transport)
    except config_loader.ConfigError as exc:
        return (
            "config",
            "%s could not run and the manifest cannot say whether it must" % what,
            "; ".join(exc.lines) or config_loader.CONFIG_FILE,
            "repair %s, then run it again" % config_loader.CONFIG_FILE,
        )
    if extra is None:
        return (
            "nothing_judged",
            "%s judged nothing: %s" % (what, gap),
            "%s transports.enabled does not list %s"
            % (config_loader.CONFIG_FILE, transport),
            "leave this check out of a gate for a project that does not serve "
            "%s, or enable the transport" % transport,
        )
    if extra == "":
        return (
            "failed",
            "%s could not run, so nothing was compared: %s" % (what, gap),
            "%s transports.enabled lists %s, which declares no extra"
            % (config_loader.CONFIG_FILE, transport),
            "repair the enabled transport's dependencies or run it under the project interpreter",
        )
    return (
        "failed",
        "%s could not run, so nothing was compared: %s" % (what, gap),
        "%s transports.enabled lists %s, which owes the %r extra"
        % (config_loader.CONFIG_FILE, transport, extra),
        "install the %r extra (config/project.json transports.extras), or run "
        "it under the project interpreter" % extra,
    )


def failure_site(exc, root):
    """The file and line *exc* was raised in, as `path:line` (the path relative
    to *root* when it lies below it), or a stated unknown."""
    path, line = None, None
    if isinstance(exc, SyntaxError):
        path, line = exc.filename, exc.lineno
    else:
        for frame in traceback.extract_tb(exc.__traceback__):
            if not frame.filename.startswith("<"):
                path, line = frame.filename, frame.lineno
    if not path:
        return "a file that could not be determined"
    real_root = os.path.realpath(root)
    real_path = os.path.realpath(path)
    if real_path.startswith(real_root + os.sep):
        path = os.path.relpath(real_path, real_root)
    return "%s:%s" % (path, line)
