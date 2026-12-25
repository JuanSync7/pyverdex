"""
title: child_env_copy — write and verify the packaged copy of the child-environment helper
kind: script
layer: n/a
summary: A project whose src/ code starts a child process cannot import scripts/child_env.py once it is installed, so it declares one directory D in config/project.json packaged_child_env.path (a relative path inside a search root of import_layers.search_roots; the empty string, the default, declares none) and this script writes, under D, exactly six files: a generated __init__.py and scripts/__init__.py, the live scripts/child_env.py, scripts/config_loader.py and scripts/module_identity.py byte for byte, and config/project.json holding only what the allowlist policy reads (child_env without its _comment, make_targets unattended_vars and gate_vars, models available, credential_env and allowed_hosts) as canonical JSON. The import name is derived, never declared: D relative to the longest search root that prefixes it, slashes to dots. The declaration is refused when it is not a relative path of identifiers in the form Python normalises them to (NFKC), stands beside a search root that is absolute or has a .. part, equals or holds a search root (each root read as written with its dot parts folded and by its real location, so a link counts for where it leads), sits under tests/ or scripts/, would import, below any search root that holds it, under a name keel's own code imports (scripts, or child_env, config_loader or module_identity, bare or under scripts.), or has a second home (the same relative path, or its first name, found under another search root that Python would reach first or instead). Running with no argument writes only what differs and never deletes: an entry in D the six files do not name is refused by name, and a link is refused before the first write. --check writes nothing and exits 1 for a missing, edited, extra or stale file, a symbolic link anywhere the copy reads or writes (any component of D below the checkout, a folder under D, or one of the six files), a refused declaration, or a frozen file whose child_env_policy differs from the live manifest's; check_structure check_X calls the same inspect and accepts the derived import names only when it returns no fault. A folder of the copy that can be reached but not listed is named as unreadable before writing, with advice to restore read access. With no path declared it says so and returns success. Not for adding to an installed product's allowlist, which stays the one it was built with, and not a general import resolver. Stdlib-only apart from its sibling scripts, Python 3.6-safe because check_structure imports it under the hook interpreter.
effect: writes
rerun: fixed-point
rerun_proof: make:check-child-env-copy
"""

import argparse
import json
import keyword
import os
import sys
import unicodedata
from typing import NamedTuple

_SCRIPTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_SCRIPTS)
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import atomic_write  # noqa: E402
import child_env  # noqa: E402
import config_loader  # noqa: E402
import exit_codes as _helper  # noqa: E402

__all__ = [
    "COPIED",
    "Copy",
    "FROZEN_PARTS",
    "HELPER_MODULES",
    "KEY",
    "LIVE_NAMES",
    "derived_names",
    "frozen_text",
    "import_name",
    "inspect",
    "main",
    "messages",
    "shape_refusals",
    "wanted_files",
]

MANIFEST = "config/project.json"
# The one declaration: the directory D, "" for none.
KEY = ("packaged_child_env", "path")
# The live helpers copied byte for byte, under D/scripts/.
COPIED = ("child_env", "config_loader", "module_identity")
# What the policy reads beside the whole child_env block (minus _comment): the
# make_targets and models keys child_env_policy takes. inspect holds the subset
# to the live manifest's policy, so a key it starts reading and this lacks is a
# refusal, not a silent difference.
FROZEN_PARTS = {
    "make_targets": ("unattended_vars", "gate_vars"),
    "models": ("available", "credential_env", "allowed_hosts"),
}
# The names the live helper is imported under: `child_env` from a script that has
# scripts/ on sys.path, `scripts.child_env` from models/, agents/ and mcp/. check_X
# reads them from here, so a declaration cannot take one of them for its own name.
HELPER_MODULES = ("child_env", "scripts.child_env")
# Every name keel's own code imports a live helper file or its package under:
# scripts itself, and each copied module bare (scripts/ on sys.path) and under
# scripts. A declaration may give the copy none of them below any search root.
LIVE_NAMES = ("scripts",) + tuple(p + n for n in COPIED for p in ("", "scripts."))
# A product directory under either of these is not the product.
_NOT_UNDER = ("tests", "scripts")
_PYCACHE = "__pycache__"
_INIT = "__init__.py"
_FROZEN = MANIFEST
# The manifest block the policy is built from; its own _comment stays out of the copy.
_BLOCK = "child_env"
_PACKAGE_INIT = '''"""
title: Packaged child environment
layer: n/a
summary: The allowlisted child environment, written here by keel (scripts/child_env_copy.py). Import build_child_env from this package and pass it as env= to every process the product starts; do not edit the files under it.
"""

from .scripts.child_env import ChildEnvError, build_child_env

__all__ = ["ChildEnvError", "build_child_env"]
'''
_SCRIPTS_INIT = '''"""
title: Packaged child environment helpers
layer: n/a
summary: The three keel helpers the packaged child environment runs on, copied beside the frozen allowlist by scripts/child_env_copy.py; nothing here is edited by hand.
"""

__all__: list[str] = []
'''

Copy = NamedTuple(
    "Copy",
    [
        # the declared D ("" when none), its import name (None when refused)
        ("path", str),
        ("name", object),
        # a declaration that cannot be used: the writer returns CONFIG for these
        ("refusals", list),
        # (kind, message), kind one of missing, stale, extra, link: what --check fails on
        ("faults", list),
    ],
)


def _is_name(part):
    return part.isidentifier() and not keyword.iskeyword(part)


def _roots(manifest):
    """The import_layers.search_roots entries as written, or None."""
    layers = manifest.get("import_layers") if isinstance(manifest, dict) else None
    roots = layers.get("search_roots") if isinstance(layers, dict) else None
    if isinstance(roots, list) and all(isinstance(r, str) for r in roots):
        return roots
    return None


def _bare(entry):
    """A search root in the one form every comparison here uses: empty and dot
    parts dropped, "" for the checkout itself. A .. part is kept as written:
    dropping it with the part before it is wrong where that part is a link."""
    return "/".join(part for part in entry.split("/") if part not in ("", "."))


def _seen(path, roots, root):
    """(search root as written, name) for each root that touches *path*: name
    is None for a root at or inside it, else the dotted name *path* has below
    that root. Each root is read twice, folded as written and by its real
    location under *root*, so a dot part and a link are each seen for what
    they reach. A root that is not a plain relative entry never gets here."""
    for other in roots:
        bare = _bare(other)
        readings = (
            ("/" + path, "/" + bare if bare else "", "/"),
            (
                os.path.realpath(os.path.join(root, path)),
                os.path.realpath(os.path.join(root, bare)).rstrip(os.sep),
                os.sep,
            ),
        )
        for mine, there, sep in readings:
            if (there + sep).startswith(mine + sep):
                yield other, None
            elif mine.startswith(there + sep):
                yield other, mine[len(there) + 1 :].replace(sep, ".")


def _home(path, roots):
    """The longest search root that holds *path* by whole segments, else None."""
    best = None
    for root in roots:
        bare = _bare(root)
        inside = bare == "" or path == bare or path.startswith(bare + "/")
        if inside and (best is None or len(bare) > len(_bare(best))):
            best = root
    return best


def shape_refusals(path, roots, root):
    """Every reason *path*, a non-empty declared D, cannot be used, as sentences;
    [] when it can. *roots* is import_layers.search_roots (None when unusable)
    and *root* the checkout whose directories a second home would sit in."""
    where = "%s %s" % (".".join(KEY), config_loader.shown(path))
    if path.startswith("/") or "\\" in path or path.endswith("/"):
        return [
            "%s must be a relative path with forward slashes and no trailing "
            "slash" % where
        ]
    parts = path.split("/")
    if ".." in parts:
        return ["%s must not hold a .. part" % where]
    bad = [p for p in parts if not _is_name(p)]
    if bad:
        return [
            "%s: %s is not a Python identifier, so the import name cannot be "
            "derived" % (where, config_loader.shown(bad[0]))
        ]
    renamed = [p for p in parts if unicodedata.normalize("NFKC", p) != p]
    if renamed:
        return [
            "%s: %s is not in NFKC form, which Python normalises an identifier "
            "to, so the import name would differ from the directory"
            % (where, config_loader.shown(renamed[0]))
        ]
    if roots is None:
        return [
            "%s cannot be placed: import_layers.search_roots is not a list of "
            "strings" % where
        ]
    # Folding a .. part on paper differs from the file system when a link stands
    # before it, and a reader that joins an absolute entry to the checkout gets
    # the entry alone, so neither spelling can be judged for where it leads.
    odd = [r for r in roots if r.startswith("/") or ".." in r.split("/")]
    if odd:
        return [
            "%s cannot be placed beside the search root %s, which is not a plain "
            "relative entry: it is absolute or has a .. part, and where that leads "
            "depends on the links it crosses and on what reads it"
            % (where, config_loader.shown(odd[0]))
        ]
    for other, name in _seen(path, roots, root):
        if name is None and _bare(other) == path:
            return ["%s is a search root itself, not a directory inside one" % where]
        if name is None:
            return [
                "%s holds the search root %s, as written or by where it leads, "
                "through which a file of the copy would import under a second "
                "name" % (where, config_loader.shown(other))
            ]
        if name in LIVE_NAMES:
            return [
                "%s would import as %s below the search root %s, a name keel's "
                "own code imports (the live helper, a module it loads by name, "
                "or the scripts package), so the copy could be taken for the "
                "live file: declare a directory whose import name is none of %s"
                % (
                    where,
                    config_loader.shown(name),
                    config_loader.shown(other),
                    ", ".join(config_loader.shown(m) for m in LIVE_NAMES),
                )
            ]
    if parts[0] in _NOT_UNDER:
        return [
            "%s is under %s/, which is not the product: declare a directory "
            "inside the product's code" % (where, parts[0])
        ]
    home = _home(path, roots)
    if home is None:
        return ["%s is under no import_layers.search_roots entry" % where]
    own = _bare(home)
    rel = path[len(own) + 1 :] if own else path
    names = rel.split("/")
    out = []
    for index in range(1, len(names) + 1):
        module = os.path.join(root, own, *names[:index]) + ".py"
        if os.path.isfile(module):
            out.append(
                "%s is shadowed by the module %s beside its package prefix"
                % (where, module)
            )
    for other in roots:
        if _bare(other) == own:
            continue
        base = os.path.join(root, _bare(other), *names)
        if os.path.isdir(base) or os.path.isfile(base + ".py"):
            out.append(
                "%s has a second home: %s under the search root %s is the same "
                "import name"
                % (where, config_loader.shown(rel), config_loader.shown(other))
            )
    for other in roots[: roots.index(home)]:
        first = os.path.join(root, _bare(other), names[0])
        if os.path.isdir(first) or os.path.isfile(first + ".py"):
            out.append(
                "%s is shadowed: the search root %s, which Python reads before "
                "%s, holds %s, so that name would import there"
                % (
                    where,
                    config_loader.shown(other),
                    config_loader.shown(home),
                    config_loader.shown(names[0]),
                )
            )
    return out


def import_name(path, roots):
    """The dotted import name of directory *path*, or None when no search root
    holds it. Callers hold shape_refusals to [] first."""
    home = _home(path, roots)
    if home is None:
        return None
    own = _bare(home)
    rel = path[len(own) + 1 :] if own else path
    return rel.replace("/", ".")


def frozen_text(manifest):
    """The frozen config/project.json: only what the allowlist policy reads, as
    canonical JSON (sorted keys, indent 2, final newline)."""
    frozen = {}
    block = manifest.get(_BLOCK) if isinstance(manifest, dict) else None
    if isinstance(block, dict):
        frozen[_BLOCK] = {k: v for k, v in block.items() if k != "_comment"}
    for name, keys in FROZEN_PARTS.items():
        part = manifest.get(name) if isinstance(manifest, dict) else None
        if isinstance(part, dict):
            kept = {k: part[k] for k in keys if k in part}
            if kept:
                frozen[name] = kept
    return json.dumps(frozen, sort_keys=True, indent=2) + "\n"


def wanted_files(root, manifest):
    """({path under D: bytes} the six files hold, [refusals]). A live helper
    that cannot be read is a refusal, and the frozen file is refused when its
    child_env_policy differs from the live manifest's."""
    files = {
        _INIT: _PACKAGE_INIT.encode("utf-8"),
        os.path.join("scripts", _INIT): _SCRIPTS_INIT.encode("utf-8"),
    }
    refusals = []
    for name in COPIED:
        live = os.path.join(root, "scripts", name + ".py")
        try:
            with open(live, "rb") as fh:
                files[os.path.join("scripts", name + ".py")] = fh.read()
        except OSError as exc:
            refusals.append(
                "scripts/%s.py cannot be read (%s), so there is nothing to copy"
                % (name, exc.strerror or exc.__class__.__name__)
            )
    text = frozen_text(manifest)
    files[_FROZEN] = text.encode("utf-8")
    live_policy = child_env.child_env_policy(manifest)
    if live_policy[0] is None:
        refusals.append(
            "%s child_env policy is refused, so no copy of it can be written: %s"
            % (MANIFEST, "; ".join(live_policy[1]))
        )
    elif child_env.child_env_policy(json.loads(text)) != live_policy:
        refusals.append(
            "the frozen %s gives a child_env policy that differs from %s: "
            "FROZEN_PARTS lacks a key the policy reads" % (_FROZEN, MANIFEST)
        )
    return files, refusals


def _listing(directory):
    """The entry names in *directory*, or None when it is not a directory."""
    if os.path.islink(directory) or not os.path.isdir(directory):
        return None
    return sorted(os.listdir(directory))


def _is_plain_dir(path, found):
    """True when *path* is a real directory; a link or a non-directory adds its
    fault to *found* and returns False."""
    if os.path.islink(path):
        found.append(
            (
                "link",
                "%s is a symbolic link; the copy is never read or written through "
                "one, so remove it by hand" % path,
            )
        )
        return False
    if os.path.lexists(path) and not os.path.isdir(path):
        found.append(("extra", "%s is not a directory" % path))
        return False
    return True


def _on_disk(root, path, files):
    """[(kind, message)] for what the declared directory *path* below *root* holds
    against the wanted *files* ({path under it: bytes}). Never deletes: an
    unexpected entry is named. Never follows a link: each component of *path*
    below *root* (a checkout reached through a linked path is fine, so *root*
    itself is not judged), each folder the files need and each file must be
    itself, and a link is a fault of its own kind that stops the descent."""
    found = []
    here = root
    for part in path.split("/"):
        here = os.path.join(here, part)
        if os.path.lexists(here) and not _is_plain_dir(here, found):
            return found
    directory = os.path.join(root, path)
    children = {"": set()}
    for rel in files:
        parts = rel.split(os.sep)
        for i in range(len(parts)):
            folder = os.sep.join(parts[:i])
            children.setdefault(folder, set()).add(parts[i])
    blocked = set()
    for folder in sorted(children):
        here = os.path.join(directory, folder) if folder else directory
        if not _is_plain_dir(here, found):
            blocked.add(folder)
            continue
        try:
            entries = _listing(here)
        except OSError as exc:
            found.append(
                (
                    "unreadable",
                    "%s cannot be listed (%s)"
                    % (here, exc.strerror or exc.__class__.__name__),
                )
            )
            blocked.add(folder)
            continue
        strays = sorted(set(entries or ()) - children[folder] - {_PYCACHE})
        found.extend(
            (
                "extra",
                "%s is not one of the six files keel writes here; remove it "
                "(this script deletes nothing)" % os.path.join(here, entry),
            )
            for entry in strays
        )
    for rel in sorted(files):
        if os.path.dirname(rel) in blocked:
            continue
        full = os.path.join(directory, rel)
        if os.path.islink(full):
            found.append(("link", "%s is a symbolic link, not a file" % full))
            continue
        try:
            with open(full, "rb") as fh:
                have = fh.read()
        except FileNotFoundError:  # noqa: DROP001 -- an absent file is the fault reported
            found.append(("missing", "%s is missing" % full))
            continue
        except OSError as exc:
            found.append(("stale", "%s cannot be read (%s)" % (full, exc.strerror)))
            continue
        if have != files[rel]:
            found.append(("stale", "%s differs from what keel writes" % full))
    return found


def inspect(root, manifest):
    """The packaged copy's state for the project at *root*, whose parsed
    config/project.json is *manifest*: a Copy. Reads; writes nothing."""
    try:
        path = config_loader.resolve(manifest, config_loader.rows(KEY), MANIFEST)[KEY]
    except config_loader.ConfigError as exc:
        return Copy("", None, list(exc.lines), [])
    if path == "":
        return Copy("", None, [], [])
    roots = _roots(manifest)
    refusals = shape_refusals(path, roots, root)
    if refusals:
        return Copy(path, None, refusals, [])
    name = import_name(path, roots)
    files, refusals = wanted_files(root, manifest)
    if refusals:
        return Copy(path, name, refusals, [])
    return Copy(path, name, [], _on_disk(root, path, files))


def messages(copy):
    """Every sentence a failing Copy says, refusals first."""
    return list(copy.refusals) + [m for _, m in copy.faults]


def derived_names(copy):
    """The import names check_X accepts for the helper: both, only when a path
    is declared and verification found nothing."""
    if copy.name is None or copy.refusals or copy.faults:
        return ()
    return (copy.name, copy.name + ".scripts.child_env")


def main(argv=None, root=None):
    """Write the packaged copy, or with --check only say whether it is current."""
    ap = argparse.ArgumentParser(
        description="Write the packaged copy of the child-environment helper "
        "under the directory config/project.json packaged_child_env.path names"
    )
    ap.add_argument(
        "--check",
        action="store_true",
        help="write nothing; exit 1 if the copy is missing, edited, stale or has "
        "an extra entry",
    )
    args = ap.parse_args(argv)
    root = ROOT if root is None else str(root)
    try:
        manifest = config_loader.read(root)
    except config_loader.ConfigError as exc:
        return _helper.report(
            _helper.ExitCode.USAGE
            if config_loader.is_conflict(exc)
            else _helper.ExitCode.CONFIG,
            "child_env_copy: cannot read the manifest",
            MANIFEST + ": " + "; ".join(exc.lines),
            "correct it as the line says",
        )
    copy = inspect(root, manifest)
    if copy.refusals:
        return _helper.report(
            _helper.ExitCode.CONFIG,
            "child_env_copy: the declaration cannot be used",
            "; ".join(copy.refusals),
            "correct %s in %s, then run the target again" % (".".join(KEY), MANIFEST),
        )
    if copy.path == "":
        print("no packaged copy declared: %s is empty" % ".".join(KEY))
        return _helper.ExitCode.OK
    if args.check:
        if copy.faults:
            return _helper.report(
                _helper.ExitCode.FAILED,
                "child_env_copy: the packaged copy is not current",
                "; ".join(m for _, m in copy.faults),
                "run make child-env-copy",
            )
        print("packaged copy up to date: %s" % copy.path)
        return _helper.ExitCode.OK
    links = [m for kind, m in copy.faults if kind == "link"]
    if links:
        return _helper.report(
            _helper.ExitCode.USAGE,
            "child_env_copy: a path the copy would write through is a link",
            "; ".join(links),
            "remove the link by hand (this script deletes nothing), then run "
            "make child-env-copy",
        )
    unreadable = [m for kind, m in copy.faults if kind == "unreadable"]
    if unreadable:
        return _helper.report(
            _helper.ExitCode.USAGE,
            "child_env_copy: a folder of the copy is unreadable",
            "; ".join(unreadable),
            "make the named folder readable, then run make child-env-copy",
        )
    extra = [m for kind, m in copy.faults if kind == "extra"]
    if extra:
        return _helper.report(
            _helper.ExitCode.USAGE,
            "child_env_copy: the directory holds entries it did not write",
            "; ".join(extra),
            "move or remove them yourself, then run make child-env-copy",
        )
    files, _ = wanted_files(root, manifest)
    wrote = 0
    try:
        for rel in sorted(files):
            if atomic_write.write_if_changed(
                os.path.join(root, copy.path, rel), files[rel]
            ):
                wrote += 1
    except OSError as exc:
        return _helper.report(
            _helper.ExitCode.USAGE,
            "child_env_copy: cannot write the copy",
            "%s (%s)" % (copy.path, exc.strerror or exc.__class__.__name__),
            "make the directory writable, then run make child-env-copy",
        )
    print(
        "wrote %d file(s) under %s" % (wrote, copy.path)
        if wrote
        else "packaged copy unchanged: %s" % copy.path
    )
    return _helper.ExitCode.OK


if __name__ == "__main__":
    _helper.finish(main())
