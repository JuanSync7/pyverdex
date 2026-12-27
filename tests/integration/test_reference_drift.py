"""
title: Integration — the settings reference and the feature catalogue list what the code holds
kind: tests
layer: n/a
summary: Holds the settings reference and the feature catalogue to the code: every config key, make variable, environment variable, command-line flag and shipped feature has exactly one true row. A project that adds a setting or a script learns here that its row is missing.

config/project.json `doc_drift` names both documents. Every expected set is derived from
the code, never typed here, and a section that judges zero items fails. A test that
judges a table also plants one fault in it and expects exactly one more finding.

In a generated project the feature rows need only cover what the project has. A row for
a feature it lacks must say in its Ships cell which answer brings it.

The CONVENTIONS section 2 note on scripts cites `derived_features` and states no count,
so it cannot drift from the set. The cases that plant each fault are in
test_reference_drift_proof.py, which stays in the template.
"""

import ast
import fnmatch
import importlib
import json
import posixpath
import re
import sys
from pathlib import Path

import pytest

import bounded_cache
import optional_deps

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(_ROOT / "tests"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
from test_doc_drift import (  # noqa: E402
    DocDriftConfigError,
    copier_inventory,
    entry_policy,
    load_manifest,
)

import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration

# The settings reference owns these: its keyed sections' table columns, the
# headings that are not a JSON file's path, and the words its cells use.
_COLUMNS = (
    "Key",
    "Type",
    "Default",
    "Valid values",
    "Read by",
    "What changing it does",
    "Not for",
    "Ships",
)
_MAKE_HEADING = "Make variables"
_ENV_HEADING = "Environment variables"
_CLI_HEADING = "Command-line flags"
_JSON_SUFFIX = ".json"
_MAINTAINERS = "keel maintainers only"
_ALWAYS = "always"
_WHEN = "when "
_DYNAMIC = "dynamic"
_LOADER = "scripts/config_loader.py"
# A JSON key path's segments: `<name>` is one segment of an open-keyed map and
# `[]` one element of a list of objects.
_LIST_ELEMENT = "[]"
_WILDCARD = re.compile(r"^<[^<>]+>$")
_COMMENT_KEY = "_comment"
# A make assignment opens a line (a tab-led line is a recipe); a reference is
# `$(NAME)` or `${NAME}` that is not the shell's `$$`.
_MAKE_ASSIGN = re.compile(r"^([A-Za-z_.][A-Za-z0-9_.]*)\s*(\?=|::=|:=|\+=|=)\s*(.*)$")
_MAKE_REF = re.compile(r"(?<!\$)\$[({]([A-Z_][A-Z0-9_]*)[)}]")
# A recipe's shell parameter expansion: `$${NAME` (make's escape of `${NAME`).
_SHELL_PARAM = re.compile(r"\$\$\{([A-Z_][A-Z0-9_]*)")
# A frontend's reads of its build environment.
_JS_ENV = re.compile(r"\b(?:process\.env|import\.meta\.env)\.([A-Z_][A-Z0-9_]*)")
_JS_SUFFIXES = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".astro")
_WORKFLOW_DIR = ".github/workflows"
_WORKFLOW_SUFFIXES = (".yml", ".yaml")
_YAML_ENV = re.compile(r"^(\s*)env:\s*$")
_YAML_KEY = re.compile(r"^(\s*)([A-Za-z_][A-Za-z0-9_]*):")
# A test module reads the harness's environment (HOME, PATH), not a setting.
_TEST_MODULE = re.compile(r"^(?:test_.*|conftest)\.py$")
_ADD_ARGUMENT = "add_argument"
# The copier.yml question defaults that are jinja are computed, not literal.
_JINJA_EXPR = "{{"
# The registry constants the manifest's declarative defaults stand beside.
_REGISTRIES = (
    ("models", "models.registry", "DEFAULT_MODEL"),
    ("runtimes", "runtimes.registry", "DEFAULT_RUNTIME"),
)
_DEFAULT_KEY = "default"
# The copier.yml question keys the answer sets read.
_CHOICES_KEY = "choices"
_TYPE_KEY = "type"
_BOOL_TYPE = "bool"
_MULTISELECT_KEY = "multiselect"
_VALIDATOR_KEY = "validator"
# A suffix keeps its historical spelling; its documented unit follows the
# reader's binary multiplier rather than the decimal-looking key name.
_SIZE_UNITS = {
    "_kb": r"\b(?:kibibytes?|KiB)\b",
    "_mb": r"\b(?:mebibytes?|MiB)\b",
    "_gb": r"\b(?:gibibytes?|GiB)\b",
}
_DECIMAL_SIZE_UNIT = re.compile(
    r"\b(?:kilobytes?|megabytes?|gigabytes?|KB|MB|GB)\b", re.IGNORECASE
)


# --- the document ---------------------------------------------------------


def settings_sections(text):
    """{heading: section text} for every `## ` heading outside fenced code."""
    return {name: "\n".join(body) for name, body in cs._sections(text)}


def _first_span(cell):
    m = cs._BACKTICKED.search(cell)
    return m.group(1).strip() if m else None


def section_rows(doc, sections, heading):
    """(rows, findings): each row of the section's keyed table as {column:
    cell}, keyed by its Key cell's first code span. A section that is absent,
    holds no table with every column, holds a row with no code-span key, or
    lists a key twice is a finding."""
    if heading not in sections:
        return [], ["%s: has no `## %s` section" % (doc, heading)]
    table = cs._pipe_table(sections[heading], _COLUMNS)
    if table is None:
        return [], [
            "%s: `## %s` holds no table with the columns %s"
            % (doc, heading, ", ".join(_COLUMNS))
        ]
    header, cells = table
    rows, findings = [], []
    for raw in cells:
        row = {
            col: (
                raw[header.index(col.lower())]
                if header.index(col.lower()) < len(raw)
                else ""
            )
            for col in _COLUMNS
        }
        key = _first_span(row["Key"])
        if key is None:
            findings.append(
                "%s: `## %s` has a row whose Key cell names no code span: %r"
                % (doc, heading, row["Key"])
            )
            continue
        if any(r["key"] == key for r in rows):
            # A dict keyed by the Key cell keeps one of two rows, so the other's
            # Default would go unjudged: a key is listed once.
            findings.append(
                "%s: `## %s` lists `%s` twice; list it once" % (doc, heading, key)
            )
            continue
        row["key"] = key
        rows.append(row)
    if not rows and not findings:
        findings.append("%s: `## %s` lists no row -- zero items" % (doc, heading))
    return rows, findings


def _ships(row):
    return row["Ships"].strip().lower()


def _default_span(row):
    return _first_span(row["Default"])


def size_unit_findings(doc, sections):
    """One finding per size-key row with a decimal label or no matching
    binary unit, across every settings table; judging no size rows fails."""
    findings, judged = [], 0
    for heading, body in sections.items():
        if cs._pipe_table(body, _COLUMNS) is None:
            continue
        rows, errs = section_rows(doc, sections, heading)
        findings += errs
        for row in rows:
            for suffix, binary in _SIZE_UNITS.items():
                if not row["key"].endswith(suffix):
                    continue
                judged += 1
                text = " ".join(row[col] for col in _COLUMNS)
                if _DECIMAL_SIZE_UNIT.search(text) or not re.search(binary, text):
                    findings.append(
                        "%s: `## %s` row `%s` must name its binary unit (%s) "
                        "and use no decimal size label"
                        % (doc, heading, row["key"], suffix)
                    )
    if not judged:
        findings.append("%s: size units judged over zero rows" % doc)
    return findings


# --- JSON key paths -------------------------------------------------------


def json_key_paths(data):
    """Every leaf key path of *data* as a tuple of segments: `_comment`
    dropped at any depth, a list whose elements are all objects walked with a
    `[]` segment, and an empty object kept as a leaf of its own."""
    paths = set()

    def walk(node, prefix):
        if isinstance(node, dict):
            keys = [k for k in node if k != _COMMENT_KEY]
            if not keys:
                if prefix:
                    paths.add(prefix)
                return
            for key in keys:
                walk(node[key], prefix + (key,))
        elif isinstance(node, list) and node and all(isinstance(e, dict) for e in node):
            for element in node:
                walk(element, prefix + (_LIST_ELEMENT,))
        else:
            paths.add(prefix)

    walk(data, ())
    return paths


def row_segments(key):
    """A row key's segments: dotted, with a `[]` suffix split off as its own
    segment (`practices[].status` -> practices, [], status)."""
    segments = []
    for part in key.split("."):
        if part.endswith(_LIST_ELEMENT):
            segments.extend([part[: -len(_LIST_ELEMENT)], _LIST_ELEMENT])
        else:
            segments.append(part)
    return tuple(segments)


def _segment_matches(row_seg, seg):
    return row_seg == seg or (bool(_WILDCARD.match(row_seg)) and seg != _LIST_ELEMENT)


def row_matches(segments, path):
    """A row matches a path segment by segment; a row whose last segment is a
    `<name>` also matches its map's own path, which is a leaf when the map is
    empty."""
    if len(segments) == len(path):
        return all(_segment_matches(r, p) for r, p in zip(segments, path, strict=False))
    if len(segments) == len(path) + 1 and _WILDCARD.match(segments[-1]):
        return all(_segment_matches(r, p) for r, p in zip(segments, path, strict=False))
    return False


def row_covers(segments, path):
    """A row covers a path it matches or one inside the object it names, so a
    row for a block that may be null (`layers.app`) stands beside the rows for
    its fields."""
    if row_matches(segments, path):
        return True
    return len(path) > len(segments) and all(
        _segment_matches(r, p) for r, p in zip(segments, path, strict=False)
    )


def json_row_findings(doc, heading, rows, paths, exhaustive):
    """Each path matches exactly one row. With *exhaustive* (the template,
    where every key ships somewhere) each row matches a path unless it ships
    to keel maintainers only; without it (a generated project, whose answers
    left some keys out) the rows need only cover the paths."""
    findings = []
    if not paths:
        return ["%s: `## %s` is judged over zero key paths" % (doc, heading)]
    parsed = [(row, row_segments(row["key"])) for row in rows]
    for path in sorted(paths):
        hits = [row["key"] for row, segs in parsed if row_matches(segs, path)]
        if len(hits) != 1:
            findings.append(
                "%s: `## %s` key path %s matches %d rows (%s); it must match exactly one"
                % (doc, heading, ".".join(path), len(hits), ", ".join(hits) or "none")
            )
    if exhaustive:
        for row, segs in parsed:
            if _ships(row) == _MAINTAINERS:
                continue
            if not any(row_covers(segs, p) for p in paths):
                findings.append(
                    "%s: `## %s` row `%s` matches no key path of the file"
                    % (doc, heading, row["key"])
                )
    return findings


def json_configs():
    """The JSON files the structure gate reads as configuration, each of which
    the settings reference describes in a section headed by its path. The set
    is check_structure's, never this document's: a section the document drops
    would otherwise drop its file from the judgement."""
    return sorted(posixpath.join(*Path(p).parts) for p in cs.JSON_CONFIGS)


def json_heading_findings(doc, sections, configs):
    """Each JSON config file has a `## <path>` section, and each section
    headed by a JSON file's path is one of them."""
    if not configs:
        return ["%s: the structure gate reads zero JSON configs -- zero items" % doc]
    headed = {h for h in sections if h.endswith(_JSON_SUFFIX)}
    findings = [
        "%s: has no `## %s` section for a JSON config the structure gate reads"
        % (doc, path)
        for path in configs
        if path not in headed
    ]
    findings += [
        "%s: `## %s` names a JSON file the structure gate does not read as config"
        % (doc, heading)
        for heading in sorted(headed - set(configs))
    ]
    return findings


# --- ships: which answers a source file arrives under ---------------------


def _covers(entry, path):
    return (
        path == entry
        or path.startswith(entry + "/")
        or fnmatch.fnmatchcase(path, entry)
    )


def ships_for_paths(paths, exclude_conditions, questions):
    """What a setting read in *paths* ships as: "always" when any reader
    ships unconditionally, "when" plus the questions whose answers prune the
    rest when every reader is answer-driven, else "keel maintainers only"
    (every reader is excluded outright). A reader pruned by another reader's
    questions and more besides adds none: where it ships, so does the other.
    -> (kind, sorted questions)."""
    kinds, asked = set(), []
    for path in paths:
        covering = [c for e, c in exclude_conditions.items() if _covers(e, path)]
        if any(c == "" for c in covering):
            kinds.add(_MAINTAINERS)
        elif covering:
            kinds.add(_WHEN)
            asked.append(
                {q for q in questions for condition in covering if _names(q, condition)}
            )
        else:
            kinds.add(_ALWAYS)
    if not kinds:
        raise DocDriftConfigError("a setting with no reader cannot be placed")
    if _ALWAYS in kinds:
        return _ALWAYS, []
    if _WHEN in kinds:
        return _WHEN, sorted(
            {q for names in asked for q in names if not any(o < names for o in asked)}
        )
    return _MAINTAINERS, []


def ships_findings(doc, heading, rows, readers, exclude_conditions, questions):
    """Each row's Ships cell states what `ships_for_paths` derives from the
    files that read it: `always`, `keel maintainers only`, or `when ...`
    naming each question that prunes it, with an answer that ships one of
    those files and no answer it excludes (`ships_value_findings`)."""
    findings, claimed = [], []
    for row in rows:
        if row["key"] not in readers:
            continue
        kind, named = ships_for_paths(
            readers[row["key"]], exclude_conditions, questions
        )
        cell = _ships(row)
        ok = (
            cell == kind
            if kind != _WHEN
            else (cell.startswith(_WHEN) and all(q in row["Ships"] for q in named))
        )
        if not ok:
            findings.append(
                "%s: `## %s` row `%s` says Ships %r; its readers ship %s"
                % (
                    doc,
                    heading,
                    row["key"],
                    row["Ships"],
                    kind.strip() + (" " + ", ".join(named) if named else ""),
                )
            )
        elif kind == _WHEN:
            claimed.append(row)

    def ships_under(row, answers):
        return any(
            not excluded(path, exclude_conditions, answers)
            for path in readers[row["key"]]
        )

    return findings + ships_value_findings(
        doc, heading, claimed, questions, ships_under
    )


# --- copier answers: every combination the questions allow ----------------


@bounded_cache.bounded(str(_ROOT))
def _jinja():
    """A jinja environment that fails on a name no answer defines, so a
    template gated on a question the answer sets leave out raises instead of
    rendering the gate as false."""
    jinja2 = optional_deps.importorskip("jinja2", extra="template")
    return jinja2.Environment(
        keep_trailing_newline=True, undefined=jinja2.StrictUndefined
    )


def _choice_values(spec):
    choices = spec.get(_CHOICES_KEY) if isinstance(spec, dict) else None
    if isinstance(choices, dict):
        return list(choices.values())
    return list(choices or [])


@bounded_cache.bounded(str(_ROOT))
def _compiled(source):
    """The jinja text *source*, compiled once: the answer sets render the same
    few templates hundreds of times, and parsing is most of what each costs."""
    return _jinja().from_string(source)


def _is_bool(spec):
    return isinstance(spec, dict) and spec.get(_TYPE_KEY) == _BOOL_TYPE


def _is_multiselect(spec):
    return isinstance(spec, dict) and bool(spec.get(_MULTISELECT_KEY))


def complete_answers(questions, partial):
    """*partial* over copier.yml's defaults, in its order, each default that
    is jinja rendered from the answers before it (a computed question)."""
    answers = {}
    for name, spec in questions.items():
        if name in partial:
            answers[name] = partial[name]
            continue
        default = spec.get(_DEFAULT_KEY) if isinstance(spec, dict) else spec
        if isinstance(default, str) and _JINJA_EXPR in default:
            default = _compiled(default).render(**answers)
        answers[name] = default
    return answers


def answers_valid(questions, answers):
    """True when every question's `validator` renders empty for *answers*."""
    for spec in questions.values():
        validator = spec.get(_VALIDATOR_KEY) if isinstance(spec, dict) else None
        if validator and _compiled(validator).render(**answers).strip():
            return False
    return True


def excluded(path, exclude_conditions, answers):
    """True when an `_exclude` entry covering *path* holds under *answers*
    (an entry with no condition always holds)."""
    for entry, condition in exclude_conditions.items():
        if not _covers(entry, path):
            continue
        if not condition or _jinja().compile_expression(condition)(**answers):
            return True
    return False


# A `when` Ships cell, its code spans dropped: `when <question>`, `when
# <question>=<value>`, `when <question>!=<value>`, `when <question> is
# <value>` or `when <question> is not <value>`; ` and ` joins clauses on two
# questions that must both hold.
_SHIPS_CLAUSE = re.compile(
    r"^when ([a-z_]+)(?:(?:\s*(=|!=)\s*|\s+is\s+(not\s+)?)([\w-]+))?$"
)
# Every form _SHIPS_CLAUSE takes, as a finding names them, so a fix it asks
# for is one the reader accepts.
_SHIPS_FORMS = (
    "when <question>[=<value>], when <question>!=<value> or "
    "when <question> is [not] <value>, two joined by ` and `"
)
_TRUE, _FALSE = "true", "false"


def ships_claim(cell, questions):
    """(question, [answers it ships under], [answers it does not]) that a
    `when` Ships cell claims, each answer one question's; or a string saying
    why the cell names no answer copier.yml offers. A bare `when <question>`
    claims a yes/no question's yes, or a multiselect's every choice. Clauses
    joined by ` and ` ship under every one's answers together and not under
    the answers any one of them excludes; the first one's question is named."""
    first, joined, rest = cell.partition(" and ")
    if joined:
        one, two = ships_claim(first, questions), ships_claim(_WHEN + rest, questions)
        for claim in (one, two):
            if isinstance(claim, str):
                return claim
        if one[0] in two[1][0]:
            return "names `%s` twice" % one[0]
        return (
            one[0],
            [{**a, **b} for a in one[1] for b in two[1]],
            [{**a, **two[1][0]} for a in one[2]] + [{**one[1][0], **b} for b in two[2]],
        )
    m = _SHIPS_CLAUSE.match(cell.replace("`", "").strip().lower())
    if m is None:
        return "is not one of %s" % _SHIPS_FORMS
    name, negate, value = m.group(1), bool(m.group(2) == "!=" or m.group(3)), m.group(4)
    spec = questions.get(name)
    if spec is None:
        return "copier.yml asks no question `%s`" % name
    choices = _choice_values(spec)
    if _is_bool(spec):
        value = value or _TRUE
        if value not in (_TRUE, _FALSE):
            return "`%s` is a yes/no question; `%s` is neither %s nor %s" % (
                name,
                value,
                _TRUE,
                _FALSE,
            )
        ships, other = [{name: value == _TRUE}], [{name: value != _TRUE}]
    elif not choices:
        return "`%s` offers no choices to name" % name
    elif value is None:
        if not _is_multiselect(spec):
            return "name the `%s` choice that ships it" % name
        ships, other = [{name: list(choices)}], [{name: []}]
    else:
        match = [c for c in choices if str(c).lower() == value]
        if not match:
            return "`%s` is not a choice of `%s` (%s)" % (
                value,
                name,
                ", ".join(str(c) for c in choices),
            )
        if _is_multiselect(spec):
            ships = [{name: [match[0]]}]
            other = [{name: [c for c in choices if c != match[0]]}]
        else:
            ships = [{name: match[0]}]
            other = [{name: c} for c in choices if c != match[0]]
    if negate:
        ships, other = other, ships
    return name, ships, other


def ships_value_findings(doc, heading, rows, questions, ships_under):
    """Each `when` row's claim holds: under each answer it names, every other
    answer at copier.yml's default, *ships_under(row, answers)* is true, and
    under each answer it excludes it is false. An answer copier.yml's
    validators refuse is not judged."""
    findings = []
    for row in rows:
        if not _ships(row).startswith(_WHEN):
            continue
        claim = ships_claim(row["Ships"], questions)
        if isinstance(claim, str):
            findings.append(
                "%s: `## %s` row `%s` says Ships %r: %s"
                % (doc, heading, row["key"], row["Ships"], claim)
            )
            continue
        _name, ships, other = claim
        wrong = []
        for partial, want in [(a, True) for a in ships] + [(a, False) for a in other]:
            answers = complete_answers(questions, partial)
            if answers_valid(questions, answers) and ships_under(row, answers) != want:
                wrong.append(
                    "%s under %s"
                    % ("does not ship" if want else "ships", json.dumps(partial))
                )
        if wrong:
            findings.append(
                "%s: `## %s` row `%s` says Ships %r, yet it %s"
                % (doc, heading, row["key"], row["Ships"], "; ".join(wrong))
            )
    return findings


def copier_questions(root):
    """{question: its copier.yml mapping}, or None outside the template."""
    path = Path(root) / "copier.yml"
    if not path.is_file():
        return None
    yaml = optional_deps.importorskip("yaml", extra="template")
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(cfg, dict):
        raise DocDriftConfigError("copier.yml: top level is not a mapping")
    return {k: v for k, v in cfg.items() if not k.startswith("_")}


def _names(question, condition):
    return bool(re.search(r"\b%s\b" % re.escape(question), condition))


# --- make variables -------------------------------------------------------


def make_variables(root):
    """({name: [(operator, right-hand side)]}, {referenced names}) over every
    makefile make reads."""
    assigned, referenced = {}, set()
    makefiles = cs.walk_makefiles(str(root), lambda _m: None)
    if not makefiles:
        raise DocDriftConfigError("no Makefile to read")
    for _rel, text in makefiles:
        for line in text.split("\n"):
            if line.lstrip().startswith("#"):
                continue
            if not line.startswith("\t"):
                m = _MAKE_ASSIGN.match(line)
                if m:
                    assigned.setdefault(m.group(1), []).append(
                        (m.group(2), m.group(3).strip())
                    )
            referenced.update(_MAKE_REF.findall(line))
    return assigned, referenced


def make_findings(doc, rows, assigned, referenced, exhaustive):
    """The rows are every assigned name and every upper-case reference; a
    `?=` default is the Default cell's code span, verbatim."""
    findings = []
    names = set(assigned) | referenced
    if not names:
        return ["%s: the makefiles assign and reference zero variables" % doc]
    keyed = {row["key"]: row for row in rows}
    findings += [
        "%s: `## %s` has no row for `%s`" % (doc, _MAKE_HEADING, name)
        for name in sorted(names - set(keyed))
    ]
    findings += [
        "%s: `## %s` row `%s` is in no makefile" % (doc, _MAKE_HEADING, name)
        for name in sorted(set(keyed) - names)
        if exhaustive or _ships(keyed[name]) == _ALWAYS
    ]
    for name in sorted(set(keyed) & set(assigned)):
        for op, rhs in assigned[name]:
            if op == "?=" and _default_span(keyed[name]) != rhs:
                findings.append(
                    "%s: `## %s` row `%s` states Default %r; the makefile's is `%s`"
                    % (doc, _MAKE_HEADING, name, keyed[name]["Default"], rhs)
                )
    return findings


# --- environment variables ------------------------------------------------


def _py_files(root, roots):
    for top in roots:
        base = Path(root) / top
        if not base.is_dir():
            continue
        for dirpath, _dirs, files in cs.walk(str(base)):
            for name in sorted(files):
                if name.endswith(".py"):
                    yield Path(dirpath) / name


def _workflow_env_keys(text):
    """The keys of every `env:` mapping in a workflow, at its first indent."""
    keys, lines = set(), text.split("\n")
    for i, line in enumerate(lines):
        m = _YAML_ENV.match(line)
        if not m:
            continue
        indent, child = len(m.group(1)), None
        for nxt in lines[i + 1 :]:
            if not nxt.strip() or nxt.lstrip().startswith("#"):
                continue
            k = _YAML_KEY.match(nxt)
            depth = len(nxt) - len(nxt.lstrip())
            if depth <= indent:
                break
            if child is None:
                child = depth
            if k and depth == child:
                keys.add(k.group(2))
    return keys


def env_readers(root, manifest):
    """{variable: {files that read it}} over the code roots' non-test Python,
    the frontends' sources, the makefiles' recipes, the workflows' `env:`
    blocks, `make_targets.unattended_vars` (what WRITE_GUARD reads),
    `models.credential_env` (what an adapter's child is given) and each
    variable a scripts/config_loader.py `KEYS` row names (what `resolve`
    reads)."""
    readers = {}

    def add(name, path):
        readers.setdefault(name, set()).add(path)

    roots = [r for r in cs.CODE_ROOTS if (Path(root) / r).is_dir()]
    for path in _py_files(root, roots):
        if _TEST_MODULE.match(path.name):
            continue
        rel = path.relative_to(root).as_posix()
        names, _unjudged = st.python_env_reads(path)
        for name in names:
            add(name, rel)
    # A variable a loader row declares is read by the loader's `resolve`, which
    # takes the name from the row, so no literal read spells it.
    for key in config_loader.KEYS:
        if key.env:
            add(key.env, _LOADER)
    for dirpath, _dirs, files in cs.walk(str(Path(root) / "src")):
        for fname in sorted(files):
            if fname.endswith(_JS_SUFFIXES):
                full = Path(dirpath) / fname
                rel = full.relative_to(root).as_posix()
                for name in _JS_ENV.findall(full.read_text(encoding="utf-8")):
                    add(name, rel)
    for rel, text in cs.walk_makefiles(str(root), lambda _m: None):
        for name in _SHELL_PARAM.findall(text):
            add(name, rel)
    workflows = Path(root) / _WORKFLOW_DIR
    if workflows.is_dir():
        for wf in sorted(workflows.iterdir()):
            if wf.suffix in _WORKFLOW_SUFFIXES:
                for name in _workflow_env_keys(wf.read_text(encoding="utf-8")):
                    add(name, wf.relative_to(root).as_posix())
    for name in (manifest.get("make_targets") or {}).get("unattended_vars") or []:
        add(name, "Makefile")
    for names in ((manifest.get("models") or {}).get("credential_env") or {}).values():
        for name in names:
            add(name, "models")
    return readers


def env_unjudged(root, manifest):
    """Each unjudged environment site outside the loader or an exact counted
    config_reads.generic exception. A changed count exposes every site; a
    stale code-root exception with zero sites is a finding too."""
    excused = (manifest.get("config_reads") or {}).get("generic") or {}
    roots = [r for r in cs.CODE_ROOTS if (Path(root) / r).is_dir()]
    found = []
    for path in _py_files(root, roots):
        if _TEST_MODULE.match(path.name):
            continue
        rel = path.relative_to(root).as_posix()
        if rel == _LOADER:
            continue
        _names, unjudged = st.python_env_reads(path)
        entry = excused.get(rel)
        if entry is not None and len(unjudged) == entry["sites"]:
            continue
        if entry is not None and not unjudged:
            found.append(
                "%s:0: has 0 unjudged sites, expected %d; delete the generic entry"
                % (rel, entry["sites"])
            )
        found += [
            "%s:%d: reads the environment unjudged (%s); read the variable through "
            "scripts/config_loader.py env, naming it, or excuse the file in "
            "config/project.json config_reads.generic with reason and sites"
            % (rel, line, kind)
            for line, kind in unjudged
        ]
    return found


def env_findings(doc, rows, readers, exhaustive):
    """Every variable read has a row; a row no reader names is marked
    `dynamic` in its Type cell (a name the code builds), or, in a generated
    project, does not ship always."""
    if not readers:
        return ["%s: the code reads zero environment variables" % doc]
    keyed = {row["key"]: row for row in rows}
    findings = [
        "%s: `## %s` has no row for `%s`, which %s reads"
        % (doc, _ENV_HEADING, name, ", ".join(sorted(readers[name])))
        for name in sorted(set(readers) - set(keyed))
    ]
    for name in sorted(set(keyed) - set(readers)):
        row = keyed[name]
        if _DYNAMIC in row["Type"].lower():
            continue
        if exhaustive or _ships(row) == _ALWAYS:
            findings.append(
                "%s: `## %s` row `%s` is read nowhere and is not marked `%s`"
                % (doc, _ENV_HEADING, name, _DYNAMIC)
            )
    return findings


# --- command-line flags ---------------------------------------------------


def _resolve_flag(node, constants, path, root):
    """A flag spelled as a literal, a module constant, or `module.CONSTANT`
    of a sibling module; None when it is none of those."""
    text = st.string_of(node, constants)
    if text is not None:
        return text
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        for base in (
            path.parent,
            Path(root) / "scripts",
            Path(root) / "scripts" / "jobs",
        ):
            module = base / (node.value.id + ".py")
            if module.is_file():
                tree = ast.parse(module.read_text(encoding="utf-8"), str(module))
                return st.module_strings(tree).get(node.attr)
    return None


def cli_flags(root):
    """({"<script> <flag or dest>": default node or None}, findings) for every
    `add_argument` call in the code roots."""
    flags, findings = {}, []
    roots = [r for r in cs.CODE_ROOTS if (Path(root) / r).is_dir()]
    for path in _py_files(root, roots):
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        constants = st.module_strings(tree)
        rel = path.relative_to(root).as_posix()
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == _ADD_ARGUMENT
            ):
                continue
            if not node.args:
                findings.append(
                    "%s:%d: an add_argument with no name" % (rel, node.lineno)
                )
                continue
            flag = _resolve_flag(node.args[0], constants, path, root)
            if flag is None:
                findings.append(
                    "%s:%d: an add_argument whose name this gate cannot read"
                    % (rel, node.lineno)
                )
                continue
            default = next(
                (k.value for k in node.keywords if k.arg == _DEFAULT_KEY), None
            )
            flags["%s %s" % (rel, flag)] = default
    return flags, findings


def _expected_default(node):
    """The Default cell a flag's `default=` stands for: its source when it is
    a literal, "" when it is computed, None when there is none."""
    if node is None:
        return None
    try:
        ast.literal_eval(node)
    except ValueError:  # noqa: DROP001 -- a default that is not a literal states no source
        return ""
    return ast.unparse(node)


def cli_findings(doc, rows, flags, exhaustive):
    """The rows are every flag; a literal default is the Default cell's code
    span, verbatim; a flag with no `default=` has an empty Default cell; a
    computed one names something."""
    if not flags:
        return ["%s: the code roots declare zero command-line flags" % doc]
    keyed = {row["key"]: row for row in rows}
    findings = [
        "%s: `## %s` has no row for `%s`" % (doc, _CLI_HEADING, key)
        for key in sorted(set(flags) - set(keyed))
    ]
    findings += [
        "%s: `## %s` row `%s` is declared nowhere" % (doc, _CLI_HEADING, key)
        for key in sorted(set(keyed) - set(flags))
        if exhaustive or _ships(keyed[key]) == _ALWAYS
    ]
    for key in sorted(set(keyed) & set(flags)):
        want, cell = _expected_default(flags[key]), keyed[key]["Default"].strip()
        if want is None and cell.lower() not in cs._EMPTY_CELLS:
            findings.append(
                "%s: `## %s` row `%s` states Default %r; it has none (write —)"
                % (doc, _CLI_HEADING, key, cell)
            )
        elif want == "" and cell.lower() in cs._EMPTY_CELLS:
            findings.append(
                "%s: `## %s` row `%s` has a computed default; say what it is"
                % (doc, _CLI_HEADING, key)
            )
        elif want and _first_span(cell) != want:
            findings.append(
                "%s: `## %s` row `%s` states Default %r; the code's is `%s`"
                % (doc, _CLI_HEADING, key, cell, want)
            )
    return findings


def cli_readers(flags):
    return {key: {key.split(" ", 1)[0]} for key in flags}


# --- mypy ratchet reader -------------------------------------------------


def mypy_ratchet_reference_findings(doc, rows):
    """The ratchet rows describe recorded costs and required exit conditions,
    without promising a gate that measures the backlog."""
    prefix = "rulesets.mypy.ratchet.<root>."
    keyed = {row["key"]: row for row in rows}
    findings = []
    for field, claims in (
        ("errors", ("recorded measurement", "no gate measures")),
        ("removed_when", ("exit condition", "non-empty", "nothing checks")),
    ):
        key = prefix + field
        row = keyed.get(key)
        if row is None:
            findings.append("%s: missing row `%s`" % (doc, key))
            continue
        effect = row["What changing it does"].lower()
        wrong = ["missing %r" % claim for claim in claims if claim not in effect]
        if "the test fails when it holds more" in effect:
            wrong.append("promises a measuring test")
        if "tests/integration/test_gate_scope.py" not in row["Read by"]:
            wrong.append("`Read by` does not name tests/integration/test_gate_scope.py")
        if field == "errors" and ">= 1" not in row["Valid values"]:
            wrong.append("`Valid values` does not say >= 1")
        if wrong:
            findings.append(
                "%s: row `%s` overstates what test_gate_scope enforces "
                "(it does not measure mypy errors): %s" % (doc, key, "; ".join(wrong))
            )
    return findings


# --- registry defaults ----------------------------------------------------


def registry_findings(doc, rows, manifest):
    """`models.default` and `runtimes.default` state the manifest's value as
    their Default and name the registry constant that decides, with its
    value."""
    findings = []
    keyed = {row["key"]: row for row in rows}
    for block, module, constant in _REGISTRIES:
        key = "%s.%s" % (block, _DEFAULT_KEY)
        row = keyed.get(key)
        if row is None:
            findings.append("%s: has no `%s` row" % (doc, key))
            continue
        declared = (manifest.get(block) or {}).get(_DEFAULT_KEY)
        if _default_span(row) != declared:
            findings.append(
                "%s: row `%s` states Default %r; the manifest's is `%s`"
                % (doc, key, row["Default"], declared)
            )
        value = getattr(importlib.import_module(module), constant)
        text = " ".join(row[c] for c in _COLUMNS)
        if "%s.%s" % (module, constant) not in text or value not in text:
            findings.append(
                "%s: row `%s` does not name `%s.%s` (`%s`), which decides"
                % (doc, key, module, constant, value)
            )
    return findings


# --- the feature catalogue ------------------------------------------------

# The feature catalogue owns these: its tables' columns, the Ships grammar its
# cells use, and the shapes a key derived from the tree takes. The directory
# names are CONVENTIONS §2 rows; the copier-job directory is conflict_guard's.
_FEATURE_COLUMNS = (
    "Feature",
    "What it does and why",
    "How to run",
    "Settings",
    "Limits / not for",
    "Deep doc",
    "Ships",
)
_FEATURE_KEY = "Feature"
_LIMITS = "Limits / not for"
_SETTINGS_CELL = "Settings"
_CHECK_KEY = "check_%s"
_MAKE_KEY = "make %s"
_EFFECT_SPAN = re.compile(r"^\[[a-z]+(?:,[a-z]+)*\]$")
_CATALOGUE_COLUMNS = ("Script", "Gate?")
_REGISTRY_LISTS = (
    ("model", "models.registry", "list_models"),
    ("runtime", "runtimes.registry", "list_runtimes"),
)
_AGENTS_DIR = "agents"
_MCP_DIR = "mcp"
# A gate test is a file of this name directly in the integration directory; a
# shared script module is a file under the scripts directory that a module
# outside the tests directory imports. The two groups' names, and the section
# of the catalogue and the CONVENTIONS section 2 note that point at them.
_GATE_TEST_DIR = "tests/integration"
_GATE_TEST_NAME = "test_*_gate.py"
_SCRIPTS_DIR = "scripts/"
_TESTS_DIR = "tests/"
_GATE_TEST_GROUP = "gate test"
_SHARED_GROUP = "shared script module"
_SHARED_SECTION = "Shared script modules"
_SCRIPTS_NOTE = "Note: `scripts/`"
_SKILLS_DIR = ".claude/skills"
_GUARD_CALL = "exit_if_conflicted"
_MAIN = "__main__"
# A key of one of these shapes names something the tree derives; any other key
# (a discipline, a placeholder, a product row) is the author's.
_DERIVED_SHAPES = (
    re.compile(r"^check_[A-Z]$"),
    re.compile(r"^make [A-Za-z0-9_][A-Za-z0-9_.-]*$"),
    re.compile(r"^(?:model|runtime):\S+$"),
    re.compile(r"^%s/[^/\s]+/$" % re.escape(_AGENTS_DIR)),
    re.compile(r"^%s/[^/\s]+/$" % re.escape(_SKILLS_DIR)),
    re.compile(r"^%s/[^/\s]+\.ya?ml$" % re.escape(_WORKFLOW_DIR)),
    re.compile(r"^[\w./-]+\.py$"),
)


def feature_rows(doc, text):
    """(rows, findings): every row of every `## ` section's feature table as
    {column: cell}, keyed by its Feature cell's first code span and tagged
    with its section. A row with no code-span key, a key listed twice, and a
    document with no row are findings."""
    rows, findings, seen = [], [], {}
    for heading, body in cs._sections(text):
        table = cs._pipe_table("\n".join(body), _FEATURE_COLUMNS)
        if table is None:
            continue
        header, cells = table
        for raw in cells:
            row = {}
            for col in _FEATURE_COLUMNS:
                at = header.index(col.lower())
                row[col] = raw[at] if at < len(raw) else ""
            key = _first_span(row[_FEATURE_KEY])
            if key is None:
                findings.append(
                    "%s: `## %s` has a row whose Feature cell names no code span: %r"
                    % (doc, heading, row[_FEATURE_KEY])
                )
                continue
            if key in seen:
                findings.append(
                    "%s: `%s` has a row in `## %s` and in `## %s`; list it once"
                    % (doc, key, seen[key], heading)
                )
                continue
            seen[key] = heading
            row["key"], row["section"] = key, heading
            rows.append(row)
    if not rows and not findings:
        findings.append(
            "%s: holds no table with the columns %s -- zero items"
            % (doc, ", ".join(_FEATURE_COLUMNS))
        )
    return rows, findings


def _is_derived_shape(key):
    return any(shape.match(key) for shape in _DERIVED_SHAPES)


def _rel(root, path):
    return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()


def _has_main_guard(tree):
    for node in tree.body:
        if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
            names = [node.test.left, *node.test.comparators]
            if any(
                isinstance(n, ast.Name) and n.id == "__name__" for n in names
            ) and any(isinstance(n, ast.Constant) and n.value == _MAIN for n in names):
                return True
    return False


def _calls(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if (isinstance(func, ast.Attribute) and func.attr == name) or (
                isinstance(func, ast.Name) and func.id == name
            ):
                return True
    return False


def _parse(path):
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def copier_jobs(root):
    """Each script in conflict_guard's job directory that runs its guard: the
    copier jobs, found where copier.yml is absent too."""
    import conflict_guard  # noqa: PLC0415 -- stdlib-only; its import runs nothing

    jobs_dir = Path(root) / Path(conflict_guard.FINISH_SCRIPT).parent
    if not jobs_dir.is_dir():
        return set()
    return {
        _rel(root, path)
        for path in sorted(jobs_dir.glob("*.py"))
        if _calls(_parse(path), _GUARD_CALL)
    }


def checker_scripts(root, makefiles):
    """Every script `make check-all` reaches, and every script the catalogue
    of deterministic checks lists in its Script column."""
    rules = {}
    for _rel_path, text in makefiles:
        for target, (prereqs, recipe) in cs._make_rules(text).items():
            got = rules.setdefault(target, ([], []))
            got[0].extend(prereqs)
            got[1].extend(recipe)
    scripts = set(cs._scripts_reachable_from(rules, cs._CHECK_ALL))
    catalogue = Path(root) / cs._CATALOGUE_DOC
    if catalogue.is_file():
        table = cs._pipe_table(
            catalogue.read_text(encoding="utf-8"), _CATALOGUE_COLUMNS
        )
        if table is not None:
            header, cells = table
            at = header.index(_CATALOGUE_COLUMNS[0].lower())
            for raw in cells:
                if at < len(raw):
                    scripts.update(cs._PY_SCRIPT.findall(raw[at]))
    return {s for s in scripts if (Path(root) / s).is_file()}


def gate_tests(root):
    """Every gate test: each `test_*_gate.py` directly in the integration
    directory, among the files tests/source_tree.py `python_files` lists."""
    return {
        rel
        for rel in st.python_files(root)
        if posixpath.dirname(rel) == _GATE_TEST_DIR
        and fnmatch.fnmatch(posixpath.basename(rel), _GATE_TEST_NAME)
    }


def shared_script_modules(root):
    """Every scripts module another module imports, from the import graph
    tests/source_tree.py `import_edges` resolves through config/project.json
    `import_layers.search_roots`. An import from the tests directory does not
    make a module shared: a test imports what it judges."""
    files = st.python_files(root)
    search_roots = st.import_layers(root)["search_roots"]
    return {
        imported
        for importer, _line, imported in st.import_edges(root, files, search_roots)
        if imported.startswith(_SCRIPTS_DIR) and not importer.startswith(_TESTS_DIR)
    }


def listed_homes(root):
    """{"agent", "skill": the sorted directories, "workflow": the sorted entries}
    that `derived_features` lists by name under agents/, the skills folder and the
    workflow folder of the checkout *root*, less the trees its
    config/project.json declares left out. The MCP listing names files opened as
    Python, so it needs no filter."""
    root = Path(root)
    left_out = st.left_out_dirs(root)

    def under(directory):
        return st.glob_outside_left_out(root, directory, "*", left_out)

    return {
        "agent": under(root / _AGENTS_DIR),
        "skill": under(root / _SKILLS_DIR),
        "workflow": under(root / _WORKFLOW_DIR),
    }


def derived_features(root):
    """({key: [reader paths]}, {make key: effect span}, {group: count}): every
    feature the tree itself declares, keyed the way the catalogue keys it --
    each check letter, each `## `-annotated make target with the label its
    help opens with, each checker and copier job, each gate test, each scripts
    module another module imports, each agent directory, each MCP server with
    a `__main__` guard, each model and runtime the registries list, each
    workflow and each agent skill."""
    root = Path(root)
    readers, labels, counts = {}, {}, {}
    homes = listed_homes(root)

    def add(group, found):
        counts[group] = len(found)
        readers.update(found)

    checker = _rel(root, cs.__file__)
    add("check", {_CHECK_KEY % letter: [checker] for letter, _ in cs.CHECKS})
    warnings = []
    makefiles = cs.walk_makefiles(str(root), warnings.append)
    make = {}
    for rel_path, text in makefiles:
        for rule in cs.make_target_rules(text):
            if rule.help is None:
                continue
            key = _MAKE_KEY % rule.target
            make[key] = [rel_path]
            found = cs.parse_effect_labels(rule.help)[0]
            labels[key] = "[%s]" % ",".join(found) if found else None
    add("make target", make)
    add("checker", {s: [s] for s in checker_scripts(root, makefiles)})
    add("copier job", {s: [s] for s in copier_jobs(root)})
    add(_GATE_TEST_GROUP, {s: [s] for s in gate_tests(root)})
    add(_SHARED_GROUP, {s: [s] for s in shared_script_modules(root)})
    add(
        "agent",
        {
            "%s/%s/" % (_AGENTS_DIR, d.name): ["%s/%s" % (_AGENTS_DIR, d.name)]
            for d in homes["agent"]
            if d.is_dir() and not d.name.startswith(("_", "."))
        },
    )
    mcp = root / _MCP_DIR
    add(
        "MCP server",
        {
            _rel(root, p): [_rel(root, p)]
            for p in (sorted(mcp.glob("*.py")) if mcp.is_dir() else [])
            if _has_main_guard(_parse(p))
        },
    )
    for prefix, module, lister in _REGISTRY_LISTS:
        mod = importlib.import_module(module)
        reader = _rel(root, mod.__file__)
        add(prefix, {"%s:%s" % (prefix, n): [reader] for n in getattr(mod, lister)()})
    add(
        "workflow",
        {
            _rel(root, p): [_rel(root, p)]
            for p in homes["workflow"]
            if p.suffix in _WORKFLOW_SUFFIXES
        },
    )
    add(
        "skill",
        {
            "%s/%s/" % (_SKILLS_DIR, d.name): ["%s/%s" % (_SKILLS_DIR, d.name)]
            for d in homes["skill"]
            if d.is_dir()
        },
    )
    return readers, labels, counts


def feature_findings(doc, rows, readers, labels, exhaustive):
    """Every derived feature has a row, and each make target's row states the
    effect label its help opens with. A derived-shaped row the tree does not
    derive is a finding in the template (*exhaustive*); in a generated
    project it is one only when its Ships says `always`, because a row whose
    feature this project's answers pruned says so in Ships."""
    keyed = {row["key"]: row for row in rows}
    findings = [
        "%s: lists no row for `%s`" % (doc, key)
        for key in sorted(readers)
        if key not in keyed
    ]
    for row in rows:
        key = row["key"]
        if key in readers or not _is_derived_shape(key):
            continue
        if exhaustive:
            findings.append(
                "%s: `## %s` row `%s` names nothing the tree has"
                % (doc, row["section"], key)
            )
        elif _ships(row) == _ALWAYS:
            findings.append(
                "%s: `## %s` row `%s` names nothing this project has, yet Ships "
                "says always; say which answer ships it" % (doc, row["section"], key)
            )
    for key, label in sorted(labels.items()):
        row = keyed.get(key)
        if row is None:
            continue
        spans = [
            s
            for s in cs._BACKTICKED.findall(row[_FEATURE_KEY])
            if _EFFECT_SPAN.match(s)
        ]
        if spans != [label]:
            findings.append(
                "%s: row `%s` states the effect label %s; its `## ` help opens with %s"
                % (doc, key, ", ".join(spans) or "none", label)
            )
    return findings


def limits_findings(doc, rows):
    """Every row says where the feature stops or what it is not for."""
    return [
        "%s: `## %s` row `%s` has an empty `%s` cell"
        % (doc, row["section"], row["key"], _LIMITS)
        for row in rows
        if row[_LIMITS].strip().lower() in cs._EMPTY_CELLS
    ]


def ships_grammar_findings(doc, rows, questions):
    """Each Ships cell is `always`, `keel maintainers only` or a `when` clause
    `ships_claim` reads (`when <question>[=<value>]`, `!=<value>`, or `is
    [not] <value>`, two joined by ` and `); where copier.yml is readable (*questions* not None) the
    question is one it asks and the value one it offers."""
    findings = []
    for row in rows:
        cell = _ships(row)
        if cell in (_ALWAYS, _MAINTAINERS):
            continue
        clauses = cell.replace("`", "").strip().split(" and ")
        clauses[1:] = [_WHEN + clause for clause in clauses[1:]]
        if not all(_SHIPS_CLAUSE.match(clause) for clause in clauses):
            findings.append(
                "%s: row `%s` says Ships %r; write always, %s, %s"
                % (doc, row["key"], row["Ships"], _MAINTAINERS, _SHIPS_FORMS)
            )
        elif questions is not None:
            claim = ships_claim(cell, questions)
            if isinstance(claim, str):
                findings.append(
                    "%s: row `%s` says Ships %r: %s"
                    % (doc, row["key"], row["Ships"], claim)
                )
    return findings


def settings_link_findings(doc, rows, settings_rel, anchors):
    """A Settings cell that is not empty links into the settings reference,
    and every link it holds lands on one of that document's headings."""
    findings = []
    target = posixpath.relpath(settings_rel, posixpath.dirname(doc) or ".")
    for row in rows:
        cell = row[_SETTINGS_CELL]
        if cell.strip().lower() in cs._EMPTY_CELLS:
            continue
        links = [
            (m.group(1) or m.group(2) or "").strip() for m in cs._MD_LINK.finditer(cell)
        ]
        if not links:
            findings.append(
                "%s: row `%s` names settings without linking to %s"
                % (doc, row["key"], settings_rel)
            )
        for link in links:
            path, _, frag = link.partition("#")
            if path != target or frag not in anchors:
                findings.append(
                    "%s: row `%s` links %s, which is no heading of %s"
                    % (doc, row["key"], link, settings_rel)
                )
    return findings


# --- fixtures -------------------------------------------------------------


@pytest.fixture(scope="module")
def manifest():
    return load_manifest(_ROOT)


@pytest.fixture(scope="module")
def settings(manifest):
    """(relpath, text) of the settings reference the manifest names."""
    rel = entry_policy(manifest)["settings_reference"]
    path = _ROOT / rel
    if not path.is_file():
        raise DocDriftConfigError(
            "doc_drift.settings_reference names %s, which does not exist" % rel
        )
    return rel, path.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def sections(settings):
    return settings_sections(settings[1])


@pytest.fixture(scope="module")
def inventory():
    return copier_inventory(_ROOT)


def _is_template(inventory):
    return inventory is not None


def _all_rows(doc, sections):
    rows, findings = [], []
    for heading in json_configs():
        got, errs = section_rows(doc, sections, heading)
        rows += got
        findings += errs
    return rows, findings


# --- JSON keys ------------------------------------------------------------


def test_settings_size_keys_name_binary_units(settings, sections):
    findings = size_unit_findings(settings[0], sections)
    assert not findings, "\n".join(findings)


def test_settings_rows_cover_every_json_key_path(settings, sections, inventory):
    doc, _text = settings
    headings = json_configs()
    findings = json_heading_findings(doc, sections, headings)
    for heading in headings:
        if heading not in sections:
            continue
        rows, errs = section_rows(doc, sections, heading)
        findings += errs
        source = _ROOT / heading
        if not source.is_file():
            findings.append(
                "%s: `## %s` names a file that does not exist" % (doc, heading)
            )
            continue
        paths = json_key_paths(json.loads(source.read_text(encoding="utf-8")))
        findings += json_row_findings(
            doc, heading, rows, paths, _is_template(inventory)
        )
    assert not findings, "\n".join(findings)


# --- make variables -------------------------------------------------------


def test_settings_rows_list_every_make_variable(settings, sections, inventory):
    doc, _text = settings
    assigned, referenced = make_variables(_ROOT)
    rows, findings = section_rows(doc, sections, _MAKE_HEADING)
    exhaustive = _is_template(inventory)
    findings += make_findings(doc, rows, assigned, referenced, exhaustive)
    assert not findings, "\n".join(findings)
    victim = sorted(referenced - set(assigned))[0]
    dropped = [r for r in rows if r["key"] != victim]
    assert len(make_findings(doc, dropped, assigned, referenced, exhaustive)) == 1
    unknown = "%s_UNSET" % victim
    assert unknown not in set(assigned) | referenced
    extra = dict(
        next(r for r in rows if r["key"] == victim), key=unknown, Ships=_ALWAYS
    )
    assert (
        len(make_findings(doc, [*rows, extra], assigned, referenced, exhaustive)) == 1
    )
    soft = sorted(n for n, ops in assigned.items() if any(op == "?=" for op, _ in ops))[
        0
    ]
    broken = [dict(r, Default="`changed`") if r["key"] == soft else r for r in rows]
    assert len(make_findings(doc, broken, assigned, referenced, exhaustive)) == 1


# --- environment variables ------------------------------------------------


def _assert_ships_twin(doc, heading, rows, readers, inventory):
    """Twin: the first row whose readers do not all ship, claimed always."""
    questions = copier_questions(_ROOT)
    conditions = inventory["exclude_conditions"]
    victim = next(
        r
        for r in rows
        if r["key"] in readers
        and ships_for_paths(readers[r["key"]], conditions, questions)[0] != _ALWAYS
    )
    flipped = [dict(r, Ships=_ALWAYS) if r is victim else r for r in rows]
    found = ships_findings(doc, heading, flipped, readers, conditions, questions)
    assert len(found) == 1, found


def test_settings_rows_list_every_environment_variable(
    settings, sections, inventory, manifest
):
    doc, _text = settings
    readers = env_readers(_ROOT, manifest)
    rows, findings = section_rows(doc, sections, _ENV_HEADING)
    exhaustive = _is_template(inventory)
    findings += env_findings(doc, rows, readers, exhaustive)
    findings += env_unjudged(_ROOT, manifest)
    if _is_template(inventory):
        findings += ships_findings(
            doc,
            _ENV_HEADING,
            rows,
            readers,
            inventory["exclude_conditions"],
            copier_questions(_ROOT),
        )
    assert not findings, "\n".join(findings)
    victim = sorted(readers)[0]
    dropped = [r for r in rows if r["key"] != victim]
    assert len(env_findings(doc, dropped, readers, exhaustive)) == 1
    # Twin: a row no reader names is a finding until its Type says `dynamic`.
    unread = "%s_UNREAD" % victim
    assert unread not in readers
    extra = dict(
        next(r for r in rows if r["key"] == victim),
        key=unread,
        Type="string",
        Ships=_ALWAYS,
    )
    assert len(env_findings(doc, [*rows, extra], readers, exhaustive)) == 1
    extra["Type"] = "string; %s" % _DYNAMIC
    assert env_findings(doc, [*rows, extra], readers, exhaustive) == []
    if _is_template(inventory):
        _assert_ships_twin(doc, _ENV_HEADING, rows, readers, inventory)


# --- command-line flags ---------------------------------------------------


def test_settings_rows_list_every_cli_flag(settings, sections, inventory):
    doc, _text = settings
    flags, findings = cli_flags(_ROOT)
    rows, errs = section_rows(doc, sections, _CLI_HEADING)
    exhaustive = _is_template(inventory)
    findings += errs + cli_findings(doc, rows, flags, exhaustive)
    if _is_template(inventory):
        findings += ships_findings(
            doc,
            _CLI_HEADING,
            rows,
            cli_readers(flags),
            inventory["exclude_conditions"],
            copier_questions(_ROOT),
        )
    assert not findings, "\n".join(findings)
    victim = sorted(flags)[0]
    dropped = [r for r in rows if r["key"] != victim]
    assert len(cli_findings(doc, dropped, flags, exhaustive)) == 1
    if _is_template(inventory):
        _assert_ships_twin(doc, _CLI_HEADING, rows, cli_readers(flags), inventory)
    unknown = "%s-undeclared" % victim
    assert unknown not in flags
    extra = dict(
        next(r for r in rows if r["key"] == victim), key=unknown, Ships=_ALWAYS
    )
    assert len(cli_findings(doc, [*rows, extra], flags, exhaustive)) == 1
    computed = sorted(k for k, v in flags.items() if _expected_default(v) == "")[0]
    blank = [dict(r, Default="—") if r["key"] == computed else r for r in rows]
    assert len(cli_findings(doc, blank, flags, exhaustive)) == 1
    bare = sorted(k for k, v in flags.items() if v is None)[0]
    claimed = [dict(r, Default="`x`") if r["key"] == bare else r for r in rows]
    assert len(cli_findings(doc, claimed, flags, exhaustive)) == 1
    literal = sorted(k for k, v in flags.items() if _expected_default(v))[0]
    broken = [dict(r, Default="`changed`") if r["key"] == literal else r for r in rows]
    assert len(cli_findings(doc, broken, flags, exhaustive)) == 1


# --- registry defaults ----------------------------------------------------


def test_mypy_ratchet_reference_matches_reader(settings, sections, monkeypatch):
    """The cost reader accepts any positive recorded count without running a
    measurement, and the reference states exactly that limit."""
    gate_scope = importlib.import_module("test_gate_scope")
    reader = gate_scope.test_every_mypy_ratchet_entry_states_its_cost_and_its_exit
    entry = {"errors": 1, "removed_when": "the root joins scope"}
    monkeypatch.setattr(
        gate_scope,
        "_practices",
        lambda: {"rulesets": {"mypy": {"ratchet": {"scripts": entry}}}},
    )

    def refuse_measurement(*args, **kwargs):
        pytest.fail("the ratchet field reader started a measuring subprocess")

    monkeypatch.setattr(gate_scope.subprocess, "run", refuse_measurement)
    for count in (1, 10**9):
        entry["errors"] = count
        reader()
    for invalid in (0, -1, "1"):
        entry["errors"] = invalid
        with pytest.raises(AssertionError, match="count >= 1"):
            reader()
    entry["errors"] = 1
    entry["removed_when"] = " "
    with pytest.raises(AssertionError, match="needs `removed_when`"):
        reader()

    doc, _text = settings
    rows, findings = section_rows(doc, sections, "config/practices.json")
    findings += mypy_ratchet_reference_findings(doc, rows)
    assert not findings, "\n".join(findings)
    # Each false claim is one finding, including the original measuring promise.
    key = "rulesets.mypy.ratchet.<root>.errors"
    for column, wrong in (
        ("What changing it does", "the test fails when it holds more"),
        ("Valid values", "a non-negative integer"),
    ):
        broken = [dict(r, **{column: wrong}) if r["key"] == key else r for r in rows]
        assert len(mypy_ratchet_reference_findings(doc, broken)) == 1
    exit_key = "rulesets.mypy.ratchet.<root>.removed_when"
    broken = [
        dict(r, **{"What changing it does": "States an exit condition."})
        if r["key"] == exit_key
        else r
        for r in rows
    ]
    assert len(mypy_ratchet_reference_findings(doc, broken)) == 1


def test_registry_defaults_are_stated_against_the_manifest(
    settings, sections, manifest
):
    doc, _text = settings
    rows, findings = _all_rows(doc, sections)
    findings += registry_findings(doc, rows, manifest)
    assert not findings, "\n".join(findings)
    key = "%s.%s" % (_REGISTRIES[0][0], _DEFAULT_KEY)
    broken = [dict(r, Default="`changed`") if r["key"] == key else r for r in rows]
    assert len(registry_findings(doc, broken, manifest)) == 1
    # Twin: the row stops naming the registry constant that decides.
    constant = "%s.%s" % _REGISTRIES[0][1:]
    unnamed = [
        {c: v.replace(constant, "") for c, v in r.items()} if r["key"] == key else r
        for r in rows
    ]
    assert len(registry_findings(doc, unnamed, manifest)) == 1


# --- the feature catalogue ------------------------------------------------


@pytest.fixture(scope="module")
def features(manifest):
    """(relpath, text) of the feature catalogue the manifest names."""
    rel = entry_policy(manifest)["features_reference"]
    path = _ROOT / rel
    if not path.is_file():
        raise DocDriftConfigError(
            "doc_drift.features_reference names %s, which does not exist" % rel
        )
    return rel, path.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def derived():
    return derived_features(_ROOT)


def _feature_rows(features):
    rows, findings = feature_rows(*features)
    assert rows, "\n".join(findings) or "no feature row -- zero items"
    return rows, findings


def test_the_feature_catalogue_lists_every_derived_feature(
    features, derived, manifest, inventory
):
    doc, _text = features
    readers, labels, counts = derived
    assert readers, "no feature derived from the tree -- zero items"
    rows, findings = _feature_rows(features)
    exhaustive = _is_template(inventory)
    if exhaustive:
        findings += [
            "%s: no %s derived from the template -- zero items" % (doc, group)
            for group, count in sorted(counts.items())
            if not count
        ]
        import conflict_guard  # noqa: PLC0415

        jobs = copier_jobs(_ROOT)
        expected = set(inventory["scripts"]) | {conflict_guard.FINISH_SCRIPT}
        if jobs != expected:
            findings.append(
                "the scripts that run %s (%s) are not copier.yml's jobs plus %s (%s)"
                % (
                    _GUARD_CALL,
                    ", ".join(sorted(jobs)),
                    conflict_guard.FINISH_SCRIPT,
                    ", ".join(sorted(expected)),
                )
            )
    findings += feature_findings(doc, rows, readers, labels, exhaustive)
    assert not findings, "\n".join(findings)


def test_every_gate_test_and_shared_script_module_has_a_row(
    features, derived, inventory
):
    doc, _text = features
    readers, labels, counts = derived
    rows, _ = _feature_rows(features)
    exhaustive = _is_template(inventory)
    groups = {_GATE_TEST_GROUP: gate_tests(_ROOT)}
    groups[_SHARED_GROUP] = shared_script_modules(_ROOT)
    base = len(feature_findings(doc, rows, readers, labels, exhaustive))
    for group, members in sorted(groups.items()):
        assert members, "no %s derived from the tree -- zero items" % group
        assert counts.get(group) == len(members), (group, counts.get(group))
        assert members <= set(readers), sorted(members - set(readers))
        # Twin: a member whose row is dropped is exactly one more finding.
        victim = sorted(members)[0]
        dropped = [r for r in rows if r["key"] != victim]
        assert len(dropped) == len(rows) - 1, "%s has no row to drop" % victim
        found = feature_findings(doc, dropped, readers, labels, exhaustive)
        assert len(found) == base + 1, found


def _note_paragraph(text, opening):
    """The paragraph of *text* that opens with *opening*, as one line."""
    lines = text.splitlines()
    for at, line in enumerate(lines):
        if line.startswith(opening):
            para = []
            for rest in lines[at:]:
                if not rest.strip():
                    break
                para.append(rest.strip())
            return " ".join(para)
    return None


# A cardinal written in words: the note says where the set is derived, so a
# count in it, in words or as the derived size, is a second, unchecked copy of
# the derivation. Digits in general are not refused, since the note cites an
# ADR number.
_COUNT_WORDS = [
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
]


def test_the_scripts_note_cites_its_derivation(features, derived):
    doc, _text = features
    _readers, _labels, counts = derived
    text = (_ROOT / cs._CONVENTIONS_DOC).read_text(encoding="utf-8")
    note = _note_paragraph(text, _SCRIPTS_NOTE)
    assert note is not None, "%s has no paragraph opening %r" % (
        cs._CONVENTIONS_DOC,
        _SCRIPTS_NOTE,
    )
    me = _rel(_ROOT, __file__)
    for needed in (me, derived_features.__name__, doc, _SHARED_SECTION):
        assert needed in note, "the scripts note does not name %r: %s" % (
            needed,
            note,
        )
    words = "".join(c if c.isalnum() else " " for c in note.lower()).split()
    size = str(counts[_SHARED_GROUP])
    counted = sorted({w for w in words if w in _COUNT_WORDS or w == size})
    assert not counted, "the scripts note states a count %s: %s" % (counted, note)
    sections = {heading for heading, _body in cs._sections(_text)}
    assert _SHARED_SECTION in sections, "%s has no `## %s` section" % (
        doc,
        _SHARED_SECTION,
    )


def test_every_feature_row_states_its_limits(features):
    doc, _text = features
    rows, findings = _feature_rows(features)
    findings += limits_findings(doc, rows)
    assert not findings, "\n".join(findings)
    victim = rows[0]["key"]
    blank = [dict(r, **{_LIMITS: " — "}) if r["key"] == victim else r for r in rows]
    assert len(limits_findings(doc, blank)) == 1


def test_every_ships_cell_is_well_formed(features):
    doc, _text = features
    rows, findings = _feature_rows(features)
    questions = copier_questions(_ROOT)
    findings += ships_grammar_findings(doc, rows, questions)
    assert not findings, "\n".join(findings)
    victim = rows[0]["key"]
    broken = [dict(r, Ships="sometimes") if r["key"] == victim else r for r in rows]
    said = ships_grammar_findings(doc, broken, questions)
    assert len(said) == 1
    # The finding names every form the reader takes, so the fix it asks for
    # is one the reader accepts.
    for form in ("[=<value>]", "!=<value>", "is [not] <value>"):
        assert form in said[0], said
    if questions is not None:
        unasked = sorted(questions)[0] + "_unasked"
        assert unasked not in questions
        wrong = [
            dict(r, Ships=_WHEN + unasked) if r["key"] == victim else r for r in rows
        ]
        assert len(ships_grammar_findings(doc, wrong, questions)) == 1
        # Twin: a value the question does not offer.
        offered = next(
            n for n, spec in sorted(questions.items()) if _choice_values(spec)
        )
        unoffered = "%s-unoffered" % _choice_values(questions[offered])[0]
        wrong = [
            dict(r, Ships="%s%s=%s" % (_WHEN, offered, unoffered))
            if r["key"] == victim
            else r
            for r in rows
        ]
        assert len(ships_grammar_findings(doc, wrong, questions)) == 1


def test_every_settings_link_lands_on_a_heading(features, settings):
    doc, _text = features
    settings_rel, settings_text = settings
    anchors = cs._anchors(settings_text)
    assert anchors, "%s has no heading -- zero items" % settings_rel
    rows, findings = _feature_rows(features)
    linked = [
        r for r in rows if r[_SETTINGS_CELL].strip().lower() not in cs._EMPTY_CELLS
    ]
    assert linked, "%s: no row names a setting -- zero items" % doc
    findings += settings_link_findings(doc, rows, settings_rel, anchors)
    assert not findings, "\n".join(findings)
    victim = linked[0]["key"]
    target = posixpath.relpath(settings_rel, posixpath.dirname(doc))
    broken = [
        dict(r, Settings="[x](%s#no-such-heading)" % target)
        if r["key"] == victim
        else r
        for r in rows
    ]
    assert len(settings_link_findings(doc, broken, settings_rel, anchors)) == 1
    unlinked = [
        dict(r, Settings="`some.key`") if r["key"] == victim else r for r in rows
    ]
    assert len(settings_link_findings(doc, unlinked, settings_rel, anchors)) == 1
