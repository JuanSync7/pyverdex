"""
title: Integration — a configured value is read only through the config loader
kind: tests
layer: n/a
summary: The config-read gate walks configured code roots and direct test helpers. It reports direct config-file reads, literal-key environment operations on declared variables, every unjudged environment reference, and shell references to config files. Environment syntax is closed: subscript load/assignment/delete, get/pop/setdefault/getenv with one literal text key and optional positional default, and literal membership. Only os/environ/getenv imported at module top under their own names or an alias bound once qualify; assignments, constants, class attributes and parameters are not followed. Unsupported references, including getattr(os, anything), byte APIs, mutators, dynamic keys and handoffs, are findings at the source reference. config_reads.allowed excuses direct reads by file and reason; config_reads.generic requires {reason, sites} and excuses only an exact count of unjudged sites. Missing, stale, unreasoned and out-of-walk exceptions fail; file and site ceilings bound the inventory. The config-file path heuristic still follows constants, imported path constants and same-module opening helpers, and cannot see dynamic paths, other modules' opening functions or subprocess/importlib reads. The loader itself is excluded. Fixture modules are excluded from the direct-helper walk. Finding tests use the expiring tier in generated projects; every finding is red in the template.
"""

import io
import json
import os
import re
import shutil
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
import expiring_tier  # noqa: E402
import shell_gate  # noqa: E402

import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration

_BLOCK = "config_reads"
_POLICY_ROWS = (
    (_BLOCK, "allowed"),
    (_BLOCK, "generic"),
    (_BLOCK, "roots"),
    (_BLOCK, "test_helpers_root"),
)
# The loader is the one module allowed to open a config file and read a
# declared variable, so the walk leaves it out.
_LOADER = "scripts/config_loader.py"
# keel's count of config_reads.allowed entries: a migrated module leaves the
# map and this number falls with it, so the map cannot grow back unnoticed.
# A generated project renders out the entries for files it does not ship, so
# its count is lower; tests/integration/test_copier_generation.py, which
# copier prunes, holds keel's count equal to this number.
_CEILING = 5
# Separate file and site bounds keep a reviewed exception from silently
# admitting another reference in the same file. Generated projects ship fewer.
_GENERIC_CEILING = 6
_GENERIC_SITE_CEILING = 23
# The finding tests' check ids in scripts/expiring_tier_data.py CHECKS: the
# tier judges what each one sees (red in the template, warn-then-fail in a
# generated project).
_FILE_CHECK = "config-reads-file"
_ENV_CHECK = "config-reads-variable"
# Its own id, because the tier judges a check's baseline entries against the
# findings one test hands it, and scripts/record_gate_baseline.py runs one test
# per id.
_SHELL_CHECK = "config-reads-shell"
_ALLOW = "or allowlist it in config/project.json config_reads.allowed with a reason"
_FILE_FIX = "read it through scripts/config_loader.py read and resolve, " + _ALLOW
_ENV_FIX = "read it through scripts/config_loader.py env, " + _ALLOW
_GENERIC_ALLOW = "or excuse the sites in config/project.json config_reads.generic with reason and sites"
_UNJUDGED_FIX = (
    "read the variable through scripts/config_loader.py env, naming it, "
    + _GENERIC_ALLOW
)
# A finding's rule, which says which map excuses it: allowed for a read of a
# declared file or variable, generic for a use of the environment no name can
# be read from.
_UNJUDGED_RULE = ": reads the environment unjudged"
_SHELL_FIX = "print the value with scripts/config_get.py KEY, " + _ALLOW
_SHELL_RULE = " in shell code"
# A `#` that opens a word starts a shell comment, and a word opens after a
# blank, an operator character or a backquote. One inside quotes is read as a
# comment too, which can hide a read but never invents one.
_SHELL_COMMENT = re.compile(r"(?:^|[\s;&|()<>`])#.*")


def reads_policy(manifest, where=config_loader.CONFIG_FILE):
    """{roots, test_helpers_root, allowed, generic} of a parsed config/project.json, resolved through the
    loader's rows. Raises SourceTreeError naming what is missing or malformed,
    because a gate that cannot read its policy must not pass."""
    try:
        got = config_loader.resolve(
            manifest, config_loader.rows(*_POLICY_ROWS), where, environ={}
        )
    except config_loader.ConfigError as exc:
        raise st.SourceTreeError("; ".join(exc.lines)) from exc
    roots = got[(_BLOCK, "roots")]
    test_helpers_root = got[(_BLOCK, "test_helpers_root")]
    allowed = got[(_BLOCK, "allowed")]
    generic = got[(_BLOCK, "generic")]
    if not roots:
        raise st.SourceTreeError(
            "%s: %s.roots names no code root -- zero items" % (where, _BLOCK)
        )
    bad = [r for r in roots if not r or r.startswith("/") or r.endswith("/")]
    if bad:
        raise st.SourceTreeError(
            "%s: %s.roots holds %r; each root is a repo-relative directory with no "
            "trailing slash" % (where, _BLOCK, bad[0])
        )
    if test_helpers_root.endswith("/"):
        raise st.SourceTreeError(
            "%s: %s.test_helpers_root must have no trailing slash" % (where, _BLOCK)
        )
    if not all(isinstance(v, str) for v in allowed.values()):
        raise st.SourceTreeError(
            "%s: %s.allowed maps each file to a reason string" % (where, _BLOCK)
        )
    return {
        "roots": list(roots),
        "test_helpers_root": test_helpers_root,
        "allowed": dict(allowed),
        "generic": dict(generic),
    }


def declared_variables(manifest, where=config_loader.CONFIG_FILE):
    """The variables *manifest* and the loader's rows declare as carrying a
    value, sorted."""
    names = set(config_loader.declared_variables(manifest, where))
    names.update(k.env for k in config_loader.KEYS if k.env is not None)
    return sorted(names)


def _under(relpath, roots):
    return any(relpath == r or relpath.startswith(r + "/") for r in roots)


def _test_helper(relpath, test_helpers_root):
    parent, _, name = relpath.rpartition("/")
    return (
        parent == test_helpers_root
        and name.endswith(".py")
        and name != "conftest.py"
        and not name.startswith("test_")
    )


def direct_reads(
    root, roots, paths, variables, search_roots, *, test_helpers_root=None
):
    """{files, findings}: *files* the walked files, *findings* {file: [line]}
    for each direct read of a declared config file in *paths* or of a variable
    in *variables*, and each use of the environment no variable name can be read
    from (a key held in a name, a copy, a handoff), in line order; *search_roots* (config/project.json
    `import_layers.search_roots`) resolve the project modules whose string
    constants a path may name. Raises SourceTreeError for a walk over no root,
    no file, no declared file or no declared variable. Also judges the Python
    helpers directly under *test_helpers_root*, except conftest.py and test_*.py,
    whose config reads and writes build fixtures."""
    if not roots:
        raise st.SourceTreeError("%s: no code root to walk -- zero items" % root)
    if not paths:
        raise st.SourceTreeError("%s: no declared config file -- zero items" % root)
    if not variables:
        raise st.SourceTreeError("%s: no declared variable -- zero items" % root)
    files = [
        f
        for f in st.python_files(root)
        if (_under(f, roots) or _test_helper(f, test_helpers_root)) and f != _LOADER
    ]
    if not files:
        raise st.SourceTreeError(
            "%s: no Python file under %s -- zero items" % (root, ", ".join(roots))
        )
    wanted = set(variables)
    findings = {}
    for relpath in files:
        tree = st.parse(root, relpath)
        imported = st.imported_paths(root, tree, search_roots)
        found = [
            (line, "opens %s directly" % path, _FILE_FIX)
            for line, path in st.config_path_reads(tree, paths, imported)
        ]
        reads, unjudged = st.env_scan(tree)
        found += [
            (line, "reads the declared variable %s directly" % name, _ENV_FIX)
            for line, name in reads
            if name in wanted
        ]
        found += [
            (line, "reads the environment unjudged (%s)" % kind, _UNJUDGED_FIX)
            for line, kind in unjudged
        ]
        if found:
            findings[relpath] = [
                "%s:%d: %s — %s" % (relpath, line, rule, fix)
                for line, rule, fix in sorted(found)
            ]
    shell = shell_scripts(root, roots)
    for relpath in shell:
        named = shell_reads(root, relpath, paths)
        if named:
            findings[relpath] = [
                "%s:%d: names %s%s — %s"
                % (relpath, line, path, _SHELL_RULE, _SHELL_FIX)
                for line, path in named
            ]
    return {"files": files, "shell": shell, "findings": findings}


def shell_scripts(root, roots):
    """The shell scripts under *roots* of *root*, sorted, by
    scripts/shell_gate.py `kind` and `shell.excluded_paths` (the loader's
    defaults when *root* has no config/project.json), the generated
    exit-code helper aside, as shell_gate itself sets it aside."""
    try:
        manifest = config_loader.read(str(root))
    except config_loader.ConfigAbsent:  # noqa: DROP001 -- a tree with no config is judged with the gate's defaults
        manifest = {}
    cfg = shell_gate.settings(str(root), loaded=manifest, stream=io.StringIO())
    excluded = sorted(cfg["excluded_paths"])
    found = []
    for croot in roots:
        base = os.path.join(str(root), croot)
        if not os.path.isdir(base):
            continue
        for dirpath, _dirnames, filenames in cs.walk(base):
            for name in filenames:
                full = os.path.join(dirpath, name)
                relpath = os.path.relpath(full, str(root)).replace(os.sep, "/")
                if (
                    relpath == shell_gate.HELPER_SH
                    or os.path.islink(full)
                    or not os.path.isfile(full)
                    or shell_gate.excluded_by(relpath, excluded) is not None
                ):
                    continue
                if shell_gate.kind(relpath, full, cfg) == shell_gate.SCRIPT:
                    found.append(relpath)
    return sorted(found)


def shell_reads(root, relpath, paths):
    """[(line, path)] for each line of the shell script *relpath* whose code,
    its comment cut, names a declared config file in *paths*: a shell script
    that names one parses it itself, since config_get.py is how it reads a
    value without naming it."""
    text = (Path(root) / relpath).read_text(encoding="utf-8")
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        code = _SHELL_COMMENT.sub("", line)
        found.extend((number, path) for path in paths if path in code)
    return found


def allowlist_findings(
    root, roots, allowed, findings, *, test_helpers_root=None, key="allowed"
):
    """One line per `config_reads.<key>` entry that is not a live exception:
    a blank reason, a file that is absent or outside *roots*, a file with no
    finding of its kind, or a generic count that differs from its sites. *key* is `allowed` for a direct read of a
    declared file or variable and `generic` for a use of the environment no
    name can be read from; each map excuses only its own kind."""
    generic = key == "generic"
    live = {
        relpath
        for relpath, lines in findings.items()
        if any((_UNJUDGED_RULE in line) is generic for line in lines)
    }
    out = []
    for relpath in sorted(allowed):
        where = "config/project.json config_reads.%s %s" % (key, relpath)
        entry = allowed[relpath]
        reason = entry["reason"] if generic else entry
        if st.blank(reason):
            out.append("%s: gives no reason; say why it still reads that way" % where)
        if not (Path(root) / relpath).is_file():
            out.append("%s: no such file; delete the entry" % where)
        elif not (_under(relpath, roots) or _test_helper(relpath, test_helpers_root)):
            out.append(
                "%s: is outside config_reads.roots and the direct helpers in "
                "config_reads.test_helpers_root, so the gate never walks it; "
                "delete the entry" % where
            )
        elif relpath not in live:
            ceiling = "_GENERIC_CEILING" if generic else "_CEILING"
            out.append(
                "%s: makes no %s any more; delete the entry and lower %s in "
                "tests/integration/test_config_reads_gate.py"
                % (
                    where,
                    "unjudged use of the environment" if generic else "direct read",
                    ceiling,
                )
            )
        elif generic:
            sites = sum(_UNJUDGED_RULE in line for line in findings[relpath])
            if sites != entry["sites"]:
                out.append(
                    "%s: has %d unjudged sites, expected %d; review every site and update sites"
                    % (where, sites, entry["sites"])
                )
    return out


# --- the tree itself -------------------------------------------------------------

_RESULT = {}


def _tree():
    if not _RESULT:
        manifest = config_loader.read(str(_ROOT))
        policy = reads_policy(manifest)
        result = direct_reads(
            _ROOT,
            policy["roots"],
            config_loader.PROJECT_READS,
            declared_variables(manifest),
            st.import_layers(_ROOT)["search_roots"],
            test_helpers_root=policy["test_helpers_root"],
        )
        _RESULT.update(policy=policy, **result)
    return _RESULT


def _unexcused(rules, check):
    """The red findings of *rules* (a rule, or a tuple of them) no allowlist
    entry excuses, judged by scripts/expiring_tier.py as *check*: all of them in
    the template, and in a generated project those its baseline does not hold
    within the grace. A use of the environment no name can be read from is
    excused by `generic` alone, every other finding by `allowed`."""
    tree = _tree()
    policy = tree["policy"]
    rules = (rules,) if isinstance(rules, str) else rules
    found = []
    for relpath, lines in sorted(tree["findings"].items()):
        for line in lines:
            if not any(rule in line for rule in rules):
                continue
            if _UNJUDGED_RULE in line:
                entry = policy["generic"].get(relpath)
                sites = sum(_UNJUDGED_RULE in item for item in lines)
                excused = entry is not None and sites == entry["sites"]
            else:
                excused = relpath in policy["allowed"]
            if not excused:
                found.append(line)
    return expiring_tier.apply(check, found, str(_ROOT))


def test_no_code_root_reads_a_config_file_outside_the_loader():
    unexcused = _unexcused(": opens ", _FILE_CHECK)
    assert not unexcused, "\n".join(unexcused)


def test_no_code_root_reads_a_declared_variable_outside_the_loader():
    unexcused = _unexcused(
        (": reads the declared variable ", _UNJUDGED_RULE), _ENV_CHECK
    )
    assert not unexcused, "\n".join(unexcused)


def test_no_shell_script_names_a_config_file_outside_the_loader(tmp_path):
    if not _tree()["shell"]:
        # A tree with no shell script would pass over zero files, and a skip
        # fails a generated project's gate, so the rule proves here instead
        # that it fails a read of each file this project declares.
        root = tmp_path / "planted"
        planted = "%s/run.sh" % _tree()["policy"]["roots"][0]
        (root / planted).parent.mkdir(parents=True)
        (root / planted).write_text(
            "".join("cat %s\n" % path for path in _PATHS), encoding="utf-8"
        )
        assert _PATHS, "config_loader.PROJECT_READS declares no file"
        assert shell_reads(root, planted, _PATHS) == [
            (number, path) for number, path in enumerate(_PATHS, 1)
        ]
    unexcused = _unexcused(_SHELL_RULE, _SHELL_CHECK)
    assert not unexcused, "\n".join(unexcused)


def test_every_allowlist_entry_is_a_live_exception_with_a_reason():
    tree = _tree()
    found = allowlist_findings(
        _ROOT,
        tree["policy"]["roots"],
        tree["policy"]["allowed"],
        tree["findings"],
        test_helpers_root=tree["policy"]["test_helpers_root"],
    )
    assert not found, "\n".join(found)


def test_every_generic_entry_is_a_live_exception_with_a_reason():
    tree = _tree()
    found = allowlist_findings(
        _ROOT,
        tree["policy"]["roots"],
        tree["policy"]["generic"],
        tree["findings"],
        test_helpers_root=tree["policy"]["test_helpers_root"],
        key="generic",
    )
    assert not found, "\n".join(found)


def test_the_generic_list_stays_within_its_ceiling():
    generic = _tree()["policy"]["generic"]
    assert len(generic) <= _GENERIC_CEILING, (
        "config/project.json config_reads.generic holds %d entries, more than "
        "the %d tests/integration/test_config_reads_gate.py _GENERIC_CEILING "
        "allows; read the variable through scripts/config_loader.py env, naming it, "
        "instead" % (len(generic), _GENERIC_CEILING)
    )


def test_the_generic_site_count_stays_within_its_ceiling():
    generic = _tree()["policy"]["generic"]
    sites = sum(entry["sites"] for entry in generic.values())
    assert 0 < sites <= _GENERIC_SITE_CEILING, (sites, _GENERIC_SITE_CEILING)


def test_the_allowlist_only_shrinks():
    allowed = _tree()["policy"]["allowed"]
    assert len(allowed) <= _CEILING, (
        "config/project.json config_reads.allowed holds %d entries, more than "
        "the %d tests/integration/test_config_reads_gate.py _CEILING allows; read "
        "the new one through scripts/config_loader.py instead"
        % (len(allowed), _CEILING)
    )


# --- fixtures: each rule can fail ---------------------------------------------------

_PATHS = config_loader.PROJECT_READS
_MCP_MODEL = "KEEL_MCP_MODEL"
# A fixture project resolves `from src import x` from its root, as keel's own
# import_layers.search_roots does with its '' entry.
_SEARCH = [""]


def _run_date_variable():
    """The variable keel's config/project.json `evidence.run_date.env` names."""
    manifest = config_loader.read(str(_ROOT))
    return manifest["evidence"]["run_date"]["env"]


# A sibling module a planted read may import a path constant from; it holds
# the constants and reads nothing, so it is never a finding itself.
_NAMES = (
    "import os\n"
    "MANIFEST = 'config/project.json'\n"
    "README = 'README.md'\n"
    "PRACTICES = os.path.join('config', 'practices.json')\n"
    "NOTES = os.path.join('docs', 'notes.md')\n"
)


def _project(tmp_path, text):
    root = tmp_path / "proj"
    (root / "src").mkdir(parents=True)
    (root / "src" / "mod.py").write_text(text, encoding="utf-8")
    (root / "src" / "names.py").write_text(_NAMES, encoding="utf-8")
    return root


def _findings(tmp_path, text):
    variables = [_MCP_MODEL, _run_date_variable()]
    result = direct_reads(_project(tmp_path, text), ["src"], _PATHS, variables, _SEARCH)
    return [line for lines in result["findings"].values() for line in lines]


@pytest.mark.parametrize(
    "name, red",
    [
        ("policy_helper.py", True),
        ("test_policy.py", False),
        ("conftest.py", False),
        ("nested/policy_helper.py", False),
    ],
)
def test_only_direct_test_helpers_are_walked(tmp_path, monkeypatch, name, red):
    root = _project(tmp_path, "x = 1\n")
    (root / "config").mkdir()
    shutil.copyfile(_ROOT / "config" / "project.json", root / "config" / "project.json")
    relpath = "tests/" + name
    helper = root / relpath
    helper.parent.mkdir(parents=True, exist_ok=True)
    helper.write_text("open('config/project.json')\n", encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "_ROOT", root)
    monkeypatch.setattr(sys.modules[__name__], "_RESULT", {})
    tree = _tree()
    assert (relpath in tree["findings"]) is red, tree["findings"]
    if red:
        assert "opens config/project.json directly" in tree["findings"][relpath][0]


def test_the_helper_directory_comes_from_policy(tmp_path, monkeypatch):
    root = _project(tmp_path, "x = 1\n")
    manifest = config_loader.read(str(_ROOT))
    manifest[_BLOCK]["test_helpers_root"] = "test_support"
    (root / "config").mkdir()
    (root / "config" / "project.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    for directory in ("tests", "test_support"):
        helper = root / directory / "helper.py"
        helper.parent.mkdir()
        helper.write_text("open('config/project.json')\n", encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "_ROOT", root)
    monkeypatch.setattr(sys.modules[__name__], "_RESULT", {})
    tree = _tree()
    assert set(tree["findings"]) == {"test_support/helper.py"}, tree["findings"]


@pytest.mark.parametrize("value", [None, [], "", "/tests", "../tests", "tests/"])
def test_an_absent_or_malformed_helper_root_is_refused_by_name(value):
    block = {"roots": ["src"], "allowed": {}}
    if value is not None:
        block["test_helpers_root"] = value
    with pytest.raises(st.SourceTreeError, match=r"config_reads\.test_helpers_root"):
        reads_policy({_BLOCK: block})


_PLANTED = [
    ("open('config/project.json')\n", 1, "opens config/project.json"),
    (
        "import json, os\n"
        "def f(root):\n"
        "    return json.load(open(os.path.join(root, 'config', 'project.json')))\n",
        3,
        "opens config/project.json",
    ),
    (
        "import os\nP = os.path.join('config', 'project.json')\nopen(P)\n",
        3,
        "opens config/project.json",
    ),
    (
        "from pathlib import Path\n"
        "def f(root):\n"
        "    return Path(root, 'config', 'practices.json').read_text()\n",
        3,
        "opens config/practices.json",
    ),
    (
        "from pathlib import Path\n"
        "def f(root):\n"
        "    with (Path(root) / 'config' / 'project.json').open() as fh:\n"
        "        return fh.read()\n",
        3,
        "opens config/project.json",
    ),
    (
        "import io, os\n"
        "_MANIFEST = ('config', 'project.json')\n"
        "def f(root):\n"
        "    return io.open(os.path.join(root, *_MANIFEST)).read()\n",
        4,
        "opens config/project.json",
    ),
    (
        "import os\n"
        "_MANIFEST = os.path.join('config', 'project.json')\n"
        "def f(root):\n"
        "    path = os.path.join(root, _MANIFEST)\n"
        "    with open(path, 'rb') as fh:\n"
        "        return fh.read()\n",
        5,
        "opens config/project.json",
    ),
    (
        "import json, os\n"
        "ROOT = '.'\n"
        "def _read_json(path):\n"
        "    with open(path, encoding='utf-8') as fh:\n"
        "        return json.load(fh)\n"
        "def f():\n"
        "    return _read_json(os.path.join(ROOT, 'config', 'practices.json'))\n",
        7,
        "opens config/practices.json",
    ),
    (
        "from pathlib import Path\n"
        "def f(root):\n"
        "    return Path(root).joinpath('config', 'project.json').read_bytes()\n",
        3,
        "opens config/project.json",
    ),
    (
        "import os\n"
        "_MANIFEST = 'config/project.json'\n"
        "def f(root):\n"
        "    with open(os.path.join(root, *_MANIFEST.split('/'))) as fh:\n"
        "        return fh.read()\n",
        4,
        "opens config/project.json",
    ),
    (
        "import os\n"
        "from src import names\n"
        "def f(root):\n"
        "    return open(os.path.join(root, *names.MANIFEST.split('/'))).read()\n",
        4,
        "opens config/project.json",
    ),
    (
        "import os\n"
        "from src import names\n"
        "def f(root):\n"
        "    return open(os.path.join(root, names.PRACTICES)).read()\n",
        4,
        "opens config/practices.json",
    ),
    (
        "import os\n"
        "from src.names import MANIFEST\n"
        "def f(root):\n"
        "    return open(os.path.join(root, MANIFEST)).read()\n",
        4,
        "opens config/project.json",
    ),
    (
        "import os\n"
        "from src.names import PRACTICES as P\n"
        "def f(root):\n"
        "    return open(os.path.join(root, P)).read()\n",
        4,
        "opens config/practices.json",
    ),
    ("import os\nm = os.environ['KEEL_MCP_MODEL']\n", 2, "variable KEEL_MCP_MODEL"),
    (
        "import os\nm = os.environ.get('KEEL_MCP_MODEL', '')\n",
        2,
        "variable KEEL_MCP_MODEL",
    ),
    (
        "import os\n_NAME = 'KEEL_MCP_MODEL'\nset_ = _NAME in os.environ\n",
        3,
        "reads the environment unjudged",
    ),
    ("import os\nd = os.getenv(%r)\n", 2, "variable %s"),
    ("from os import getenv\nd = getenv(%r)\n", 2, "variable %s"),
    (
        "import os\nd = 'KEEL_MCP_MODEL' not in os.environ\n",
        2,
        "reads the environment unjudged",
    ),
    (
        "from os import environ as env\nd = env['KEEL_MCP_MODEL']\n",
        2,
        "variable KEEL_MCP_MODEL",
    ),
    (
        "import os\ne = os.environ\nd = e.get('KEEL_MCP_MODEL')\n",
        2,
        "reads the environment unjudged",
    ),
]


@pytest.mark.parametrize(
    "text, line, rule",
    _PLANTED,
    ids=[
        "open of the literal path",
        "json.load of an open of a join",
        "open of a module-level bound join",
        "Path read_text of the practices file",
        "Path division then .open",
        "io.open of a starred parts tuple",
        "open of a name bound in the function",
        "a same-module helper that opens its parameter",
        "Path.joinpath then read_bytes",
        "a starred split of a module constant",
        "a starred split of another module's constant",
        "another module's constant built by a join",
        "a constant imported by name from another module",
        "a joined constant imported under another name",
        "environ subscript",
        "environ.get",
        "membership through a module constant",
        "getenv of the run-date variable",
        "a bare getenv imported from os",
        "not in environ",
        "environ imported under another name",
        "a name assigned from os.environ",
    ],
)
def test_a_planted_direct_read_is_red(tmp_path, text, line, rule):
    if "%r" in text:
        variable = _run_date_variable()
        text, rule = text % variable, rule % variable
    found = _findings(tmp_path, text)
    assert len(found) == 1, found
    assert found[0].startswith("src/mod.py:%d: " % line), found
    assert rule in found[0], found
    assert "scripts/config_loader.py" in found[0], found
    excuse = "generic" if "reads the environment unjudged" in rule else "allowed"
    assert "config_reads." + excuse in found[0], found


@pytest.mark.parametrize(
    "text",
    [
        "import os\nP = os.path.join('config', 'project.json')\n"
        "t = os.path.getmtime(P)\nok = os.path.isfile(P)\n",
        "PROJECT_READS = ('config/project.json', 'config/practices.json')\n",
        '"""Reads config/project.json `evidence`, never opening it here."""\n',
        "import os\n"
        "def f(root):\n"
        "    return open(os.path.join(root, 'config', 'evidence', "
        "'gate-evidence.schema.json')).read()\n",
        "import os\n"
        "def f(root):\n"
        "    return open(os.path.join(root, 'tests', 'fixtures', 'project.json'))\n",
        "import subprocess\n"
        "subprocess.run(['git', 'cat-file', 'blob', 'HEAD:config/project.json'])\n",
        "print('config/project.json is the manifest')\n",
        "import os\nh = os.environ.get('HOME')\n",
        "import os\n"
        "def f(root):\n"
        "    path = os.path.join(root, 'config', 'project.json')\n"
        "    path = os.path.join(root, 'README.md')\n"
        "    return open(path).read()\n",
        "def f(path):\n    return open(path).read()\n",
        "import os\n"
        "from src import names\n"
        "def f(root):\n"
        "    return open(os.path.join(root, *names.README.split('/'))).read()\n",
        "import os\n"
        "from src import names\n"
        "def f(root):\n"
        "    return open(os.path.join(root, names.NOTES)).read()\n",
        "import os\n"
        "from src.names import README\n"
        "def f(root):\n"
        "    return open(os.path.join(root, README)).read()\n",
    ],
    ids=[
        "getmtime and isfile of a bound path",
        "a tuple of declared paths",
        "a docstring naming the path",
        "an open of a schema file",
        "a file of the same name elsewhere",
        "a git cat-file blob",
        "a message naming the path",
        "an undeclared variable",
        "a name rebound to another path",
        "a helper never handed a config path",
        "another module's constant naming another file",
        "another module's joined constant naming another file",
        "a constant imported by name naming another file",
    ],
)
def test_a_read_that_is_no_direct_config_read_is_not_a_finding(tmp_path, text):
    assert _findings(tmp_path, text) == []


@pytest.mark.parametrize(
    "text, line, kind",
    [
        (
            "import os\ndef f(name):\n    return os.environ.get(name)\n",
            3,
            "dynamic-key",
        ),
        ("import os\nenv = dict(os.environ)\n", 2, "whole-environment"),
        (
            "import os\nimport subprocess\nsubprocess.run('x', env=os.environ)\n",
            3,
            "handoff",
        ),
    ],
    ids=["a name held in a parameter", "a copy of the environment", "a handoff"],
)
def test_an_environment_read_no_name_can_be_read_from_is_a_finding(
    tmp_path, text, line, kind
):
    found = _findings(tmp_path, text)
    assert len(found) == 1, found
    assert found[0].startswith("src/mod.py:%d: " % line), found
    assert "reads the environment unjudged (%s)" % kind in found[0], found
    assert "config_reads.generic" in found[0], found


def _gate_root(tmp_path, monkeypatch, text, allowed=None, generic=None):
    """A copy of keel's manifest, with *allowed* and *generic* as its excuses,
    holding one source file *text*, set as the tree the gate judges."""
    root = _project(tmp_path, text)
    manifest = config_loader.read(str(_ROOT))
    manifest[_BLOCK]["allowed"] = allowed or {}
    manifest[_BLOCK]["generic"] = generic or {}
    (root / "config").mkdir()
    (root / "config" / "project.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    # copier.yml marks the template, where every finding is red.
    (root / "copier.yml").write_text("", encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "_ROOT", root)
    monkeypatch.setattr(sys.modules[__name__], "_RESULT", {})
    return root


_UNJUDGED_SOURCE = "import os\ndef f(name):\n    return os.environ.get(name)\n"
_REASON = "builds a child's environment from names it is handed"


def test_an_unjudged_site_is_red_unless_its_file_is_in_generic(tmp_path, monkeypatch):
    _gate_root(tmp_path, monkeypatch, _UNJUDGED_SOURCE)
    red = _unexcused(_UNJUDGED_RULE, _ENV_CHECK)
    assert len(red) == 1 and red[0].startswith("src/mod.py:3: "), red
    # The allowed map excuses a direct read, never a use no name can be read from.
    _gate_root(
        tmp_path / "allowed",
        monkeypatch,
        _UNJUDGED_SOURCE,
        allowed={"src/mod.py": _REASON},
    )
    assert len(_unexcused(_UNJUDGED_RULE, _ENV_CHECK)) == 1
    _gate_root(
        tmp_path / "generic",
        monkeypatch,
        _UNJUDGED_SOURCE,
        generic={"src/mod.py": {"reason": _REASON, "sites": 1}},
    )
    assert _unexcused(_UNJUDGED_RULE, _ENV_CHECK) == []


def test_a_generic_entry_does_not_excuse_a_named_declared_read(tmp_path, monkeypatch):
    text = "import os\nm = os.environ.get(%r)\n" % _run_date_variable()
    _gate_root(
        tmp_path,
        monkeypatch,
        text,
        generic={"src/mod.py": {"reason": _REASON, "sites": 1}},
    )
    red = _unexcused(": reads the declared variable ", _ENV_CHECK)
    assert len(red) == 1 and "src/mod.py:2: " in red[0], red


def test_the_variable_test_judges_an_unjudged_site_too(tmp_path, monkeypatch):
    _gate_root(tmp_path, monkeypatch, _UNJUDGED_SOURCE)
    with pytest.raises(AssertionError, match="reads the environment unjudged"):
        test_no_code_root_reads_a_declared_variable_outside_the_loader()


def test_a_stale_or_unreasoned_generic_entry_is_red(tmp_path):
    root = _project(tmp_path, _UNJUDGED_SOURCE)
    (root / "src" / "clean.py").write_text("x = 1\n", encoding="utf-8")
    (root / "src" / "named.py").write_text(
        "import os\nm = os.environ['A']\n", encoding="utf-8"
    )
    (root / "other").mkdir()
    (root / "other" / "out.py").write_text("x = 1\n", encoding="utf-8")
    result = direct_reads(root, ["src"], _PATHS, [_MCP_MODEL], _SEARCH)
    ok = allowlist_findings(
        root,
        ["src"],
        {"src/mod.py": {"reason": _REASON, "sites": 1}},
        result["findings"],
        key="generic",
    )
    assert ok == []
    for generic, expected in (
        ({"src/mod.py": " -- "}, "src/mod.py: gives no reason"),
        ({"src/gone.py": _REASON}, "src/gone.py: no such file"),
        ({"other/out.py": _REASON}, "other/out.py: is outside config_reads.roots"),
        ({"src/clean.py": _REASON}, "src/clean.py: makes no unjudged use"),
        # a file whose only finding is a named read is no generic reader
        ({"src/named.py": _REASON}, "src/named.py: makes no unjudged use"),
    ):
        found = allowlist_findings(
            root,
            ["src"],
            {path: {"reason": reason, "sites": 1} for path, reason in generic.items()},
            result["findings"],
            key="generic",
        )
        assert len(found) == 1 and expected in found[0], (generic, found)
        assert "config_reads.generic" in found[0], found


def test_a_stale_or_unreasoned_allowlist_entry_is_red(tmp_path):
    root = _project(tmp_path, "open('config/project.json')\n")
    (root / "src" / "clean.py").write_text("x = 1\n", encoding="utf-8")
    (root / "other").mkdir()
    (root / "other" / "out.py").write_text("x = 1\n", encoding="utf-8")
    result = direct_reads(root, ["src"], _PATHS, [_MCP_MODEL], _SEARCH)
    reason = "the reader is migrated in a later slice"
    assert (
        allowlist_findings(root, ["src"], {"src/mod.py": reason}, result["findings"])
        == []
    )
    for allowed, expected in (
        ({"src/mod.py": " -- "}, "src/mod.py: gives no reason"),
        ({"src/gone.py": reason}, "src/gone.py: no such file"),
        ({"other/out.py": reason}, "other/out.py: is outside config_reads.roots"),
        ({"src/clean.py": reason}, "src/clean.py: makes no direct read any more"),
    ):
        found = allowlist_findings(root, ["src"], allowed, result["findings"])
        assert len(found) == 1 and expected in found[0], (allowed, found)


def test_a_policy_with_a_missing_or_wrong_key_is_refused_by_name():
    with pytest.raises(st.SourceTreeError, match=r"\[not set\] config_reads\.allowed"):
        reads_policy({_BLOCK: {"roots": ["src"]}})
    with pytest.raises(st.SourceTreeError, match=r"config_reads\.roots is string"):
        reads_policy(
            {_BLOCK: {"roots": "src", "allowed": {}, "test_helpers_root": "tests"}}
        )
    with pytest.raises(st.SourceTreeError, match="reason string"):
        reads_policy(
            {
                _BLOCK: {
                    "roots": ["src"],
                    "allowed": {"src/a.py": 1},
                    "test_helpers_root": "tests",
                }
            }
        )
    assert reads_policy(
        {_BLOCK: {"roots": ["src"], "allowed": {}, "test_helpers_root": "tests"}}
    ) == {
        "roots": ["src"],
        "test_helpers_root": "tests",
        "allowed": {},
        "generic": {},
    }
    assert reads_policy(
        {
            _BLOCK: {
                "roots": ["src"],
                "allowed": {},
                "generic": {
                    "src/a.py": {"reason": "builds an environment", "sites": 1}
                },
                "test_helpers_root": "tests",
            }
        }
    )["generic"] == {"src/a.py": {"reason": "builds an environment", "sites": 1}}
    with pytest.raises(st.SourceTreeError, match=r"config_reads\.generic"):
        reads_policy(
            {
                _BLOCK: {
                    "roots": ["src"],
                    "allowed": {},
                    "generic": {"src/a.py": 1},
                    "test_helpers_root": "tests",
                }
            }
        )


def test_a_walk_over_zero_files_or_zero_declared_names_fails(tmp_path):
    root = _project(tmp_path, "x = 1\n")
    with pytest.raises(st.SourceTreeError, match="zero items"):
        reads_policy(
            {_BLOCK: {"roots": [], "allowed": {}, "test_helpers_root": "tests"}}
        )
    with pytest.raises(st.SourceTreeError, match="no code root"):
        direct_reads(root, [], _PATHS, [_MCP_MODEL], _SEARCH)
    with pytest.raises(st.SourceTreeError, match="no Python file under absent"):
        direct_reads(root, ["absent"], _PATHS, [_MCP_MODEL], _SEARCH)
    with pytest.raises(st.SourceTreeError, match="no declared variable"):
        direct_reads(root, ["src"], _PATHS, [], _SEARCH)
    with pytest.raises(st.SourceTreeError, match="no declared config file"):
        direct_reads(root, ["src"], (), [_MCP_MODEL], _SEARCH)
    assert direct_reads(root, ["src"], _PATHS, [_MCP_MODEL], _SEARCH)["files"] == [
        "src/mod.py",
        "src/names.py",
    ]


def test_the_live_walk_covers_files_and_declared_variables():
    """The live gate judged something: files under its roots and a declared
    variable set that holds the run-date variable."""
    tree = _tree()
    assert tree["files"], "no file walked -- zero items"
    manifest = config_loader.read(str(_ROOT))
    assert _run_date_variable() in declared_variables(manifest)


# --- shell scripts ---------------------------------------------------------------


def _shell_findings(tmp_path, name, body):
    root = _project(tmp_path, "x = 1\n")
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    result = direct_reads(root, ["src", "scripts"], _PATHS, [_MCP_MODEL], _SEARCH)
    return result, [line for lines in result["findings"].values() for line in lines]


@pytest.mark.parametrize(
    "name, body, line, path",
    [
        (
            "src/run.sh",
            '#!/bin/sh\ncfg="$root/config/project.json"\n',
            2,
            "config/project.json",
        ),
        (
            "src/run.sh",
            "#!/bin/sh\n# formatter\njq -r .shell.formatter config/practices.json\n",
            3,
            "config/practices.json",
        ),
        (
            "src/run.bash",
            "python3 -c 'import json; json.load(open(\"config/project.json\"))'\n",
            1,
            "config/project.json",
        ),
        (
            "src/tool",
            "#!/bin/bash\ntag=v1#rc; cat config/project.json\n",
            2,
            "config/project.json",
        ),
    ],
    ids=[
        "a path in a variable",
        "jq on the practices file",
        "a python one-liner",
        "a shebang script with no suffix",
    ],
)
def test_a_planted_shell_read_is_red(tmp_path, name, body, line, path):
    result, found = _shell_findings(tmp_path, name, body)
    assert result["shell"] == [name], result["shell"]
    assert len(found) == 1, found
    assert found[0].startswith("%s:%d: names %s in shell code" % (name, line, path))
    assert "scripts/config_get.py" in found[0], found
    assert "config_reads.allowed" in found[0], found


@pytest.mark.parametrize(
    "name, body, walked",
    [
        (
            "src/run.sh",
            "#!/bin/sh\n# reads config/project.json through config_get\n",
            ["src/run.sh"],
        ),
        (
            "src/run.sh",
            "v=$(python3 scripts/config_get.py shell.formatter)  # not config/project.json\n",
            ["src/run.sh"],
        ),
        ("scripts/exit_codes.sh", "# config/project.json\nx=config/project.json\n", []),
        ("src/run.bats", "x=config/project.json\n", []),
        ("src/run.sh.jinja", "x=config/project.json\n", []),
        ("docs/run.sh", "x=config/project.json\n", []),
    ],
    ids=[
        "a comment line",
        "a trailing comment",
        "the exit-code helper",
        "a shell test",
        "a template source",
        "outside the roots",
    ],
)
def test_a_shell_line_that_reads_no_config_file_is_not_a_finding(
    tmp_path, name, body, walked
):
    result, found = _shell_findings(tmp_path, name, body)
    assert result["shell"] == walked, result["shell"]
    assert found == [], found


@pytest.mark.parametrize("operator", list(";&|()<>`"))
def test_a_comment_after_an_operator_is_cut_as_the_shell_cuts_it(tmp_path, operator):
    body = "true %s# config/project.json\n" % operator
    assert (
        shell_reads(_planted(tmp_path, body), "src/run.sh", ["config/project.json"])
        == []
    )


@pytest.mark.parametrize(
    "body",
    ["n=$#; cat config/project.json\n", "n=${#x} config/project.json\n"],
    ids=["$#", "${#x}"],
)
def test_a_hash_inside_a_word_opens_no_comment(tmp_path, body):
    assert shell_reads(
        _planted(tmp_path, body), "src/run.sh", ["config/project.json"]
    ) == [(1, "config/project.json")]


def _planted(tmp_path, body):
    script = tmp_path / "src" / "run.sh"
    script.parent.mkdir(parents=True)
    script.write_text(body, encoding="utf-8")
    return tmp_path


def test_an_allowlisted_shell_script_is_a_live_exception(tmp_path):
    result, _found = _shell_findings(tmp_path, "src/run.sh", "x=config/project.json\n")
    reason = "it predates config_get"
    root = tmp_path / "proj"
    assert (
        allowlist_findings(root, ["src"], {"src/run.sh": reason}, result["findings"])
        == []
    )


@pytest.mark.parametrize("sites", [1, 3])
def test_generic_site_count_drift_is_red(tmp_path, monkeypatch, sites):
    text = "import os\nos.environ[first]\nos.environ[second]\n"
    root = _gate_root(
        tmp_path,
        monkeypatch,
        text,
        generic={"src/mod.py": {"reason": _REASON, "sites": sites}},
    )
    red = _unexcused(_UNJUDGED_RULE, _ENV_CHECK)
    assert len(red) == 2, red
    found = allowlist_findings(
        root,
        ["src"],
        {"src/mod.py": {"reason": _REASON, "sites": sites}},
        _tree()["findings"],
        key="generic",
    )
    assert any("2 unjudged sites" in line for line in found), found
