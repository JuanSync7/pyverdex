"""
title: Test helper — copy a Makefile with every makefile it includes
kind: tests
layer: n/a
summary: Copies a project's Makefile and every makefile it includes into a scratch directory, so a test can run make on the copy. It copies makefiles only: the scripts and config a recipe needs are the test's to copy.
effect: writes
rerun: fixed-point
rerun_proof: template-test:tests/integration/test_makefile_copy.py

Each include keeps its relative path, because make resolves an include against its
working directory. An include it cannot follow (a required one named through a variable
or wildcard, one outside the root, an unreadable file) raises and names it.

A required include that names no file is missing from the source too, so it is left out
and make behaves the same on both. One gap remains: an optional include through a
variable is left out even when the file it names exists.
"""

import glob
import os
import posixpath
import shutil
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SCRIPTS = os.path.join(_ROOT, "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import check_structure as cs  # noqa: E402


def copy_makefiles(dest, root, as_name="Makefile"):
    """Copy root's Makefile, as *as_name*, and every makefile it includes, at
    its relative path, into *dest*. -> the relative paths written, in the order
    make reads them (the root under *as_name*).

    Each file is a whole-file overwrite, so a second call into the same *dest*
    writes the same bytes. Raises AssertionError naming every include it cannot
    reproduce under *dest*, before writing anything. An include the gate only
    WARNs about is not raised for unless the copy would differ from the source
    in a way this helper can see."""
    root, dest = str(root), str(dest)
    problems = []
    # walk_makefiles' warnings are the gate's advisory grade; the ones a copy
    # cannot reproduce are re-derived below, so they are not fatal here.
    walked = cs.walk_makefiles(root, lambda _msg: None, problems.append)
    if not walked:
        problems.append("%s has no Makefile to copy" % root)
    for relpath, text in walked:
        if posixpath.isabs(relpath) or posixpath.normpath(relpath).startswith(".."):
            problems.append(
                "`%s` lies outside %s, so a copy under %s cannot reproduce it"
                % (relpath, root, dest)
            )
        problems.extend(_opaque_include_problems(root, relpath, text))
    if problems:
        raise AssertionError(
            "cannot copy the include closure of %s/Makefile: %s"
            % (root, "; ".join(problems))
        )
    written = []
    for relpath, _text in walked:
        out_rel = as_name if relpath == "Makefile" else relpath
        target = os.path.join(dest, *out_rel.split("/"))
        parent = os.path.dirname(target)
        if not os.path.isdir(parent):
            os.makedirs(parent)
        shutil.copyfile(os.path.join(root, *relpath.split("/")), target)
        written.append(out_rel)
    return written


def _opaque_include_problems(root, relpath, text):
    """The includes in *text* named through a variable or wildcard that a copy
    cannot reproduce -> messages. A required one may name a makefile make
    needs; an optional wildcard that matches a file names one make reads. An
    optional variable include stays silent: which file it names is unknowable
    without make, and make tolerates its absence."""
    out = []
    for directive, name in cs._includes(text):
        has_var = "$" in name
        if not has_var and not any(ch in name for ch in "*?["):
            continue
        if directive == "include":
            out.append(
                "%s: `include %s` names a makefile make requires through a "
                "variable or wildcard this helper does not expand, so a copy "
                "may lack it" % (relpath, name)
            )
        elif not has_var and glob.glob(os.path.join(root, name)):
            out.append(
                "%s: `%s %s` matches makefiles this helper does not follow, so "
                "a copy would run without them" % (relpath, directive, name)
            )
    return out
