"""
title: config_loader — the one way a configured value enters a process
kind: script
layer: n/a
summary: Every configured value comes through here: a key of config/project.json or config/practices.json, or an environment variable the config declares. KEYS is the one table of declared keys, each row a Key giving its path (a tuple of segments, since a segment may hold a dot), its type from the closed set TYPES, its default or NONE (required exactly when the default is NONE, so a default of null stays distinct from no default), whether it is a secret, a one-line meaning, the variable that may set it, the file it lives in (None for a variable-only row) and an optional bound. `read(root, relpath)` is the one open and parse of a config file: a missing file is ConfigAbsent, and an OSError, bytes that are not UTF-8, text that is not JSON (a NaN constant, a byte-order mark and a key written twice in one object included), or a top level that is not an object is ConfigUnreadable, each line naming *relpath* as `shown` with *bare* gives it (a caller may configure it) and an OSError by its reason without the file name, chained to nothing, so a traceback hides it too, and naming a merge-conflict hunk an update left by its line through scripts/jobs/conflict_guard.py's grammar, loaded by path (when it cannot load, the parse error says the markers were not checked). `refusal_cause(exc)` recovers a loader refusal through explicit exception causes without reading again, preserving ConfigAbsent for an optional caller. `is_conflict(exc)` is true for a ConfigUnreadable that names a hunk, the one refusal an entry point ends as USAGE (the user resolves the update) while every other refusal is CONFIG. `resolve(loaded, rows, where)` walks the rows in sorted path order. Precedence: a row that names a variable takes that variable when it is set and not empty, else the file's value; a row with no variable reads the file only; a variable-only row reads its variable only; an empty variable is not set. A set value of the wrong type omits its value and members; a value-bound refusal shows at most 256 characters, hiding configured child_env.credential_value_patterns matches as a length using only the already loaded data (no recursive load). A refusal is one line `<where>: <key> is <JSON type>[ <value>]; accepted: <what>` (a null shown by its type alone), a refused list of strings ending `; refused members: <each member refused on its own>` or, when only a repeat is refused, `; repeated members: <them>`, naming the environment and the variable instead when the value came from a variable, the value never shown for a secret, and a string holding an `@` anywhere, which may begin a URL user part (a credential under any key name) however the URL is spelled, shown as `<hidden: it holds an @>`, as is any other text the project wrote that a message names and that holds one: a refused member, an entry name, a key written twice, and a key name on a declared variable's path (an adapter name). `shown(value, bare=False)` is that rule for a caller that builds its own message from configured text: `<hidden: it holds an @>` when an `@` sits anywhere in it, else its canonical JSON, or with *bare* a string with terminal controls and line separators escaped (a segment of a dotted key path); `quoted(value)` stands where a `%r` would sit and prints exactly what `%r` prints, its escapes and a non-string's own spelling included, unless an `@` sits anywhere in it, when it is the hidden form (a string's in single quotes); `listed(values)` a list shown member by member and `joined(values)` items such as paths each as shown with *bare*, joined with `, `, so a harmless neighbour of a hidden member still shows; child_env's refusals, check_structure's findings and scripts/launch.py's refusals pass every configured value, member and key name through these and keep no copy of the rule. A list or object is judged whole, every string inside it at any depth and every key name included, so one `@` anywhere hides the whole member while its harmless neighbours still show. A URL bound refuses whitespace, a control character, `@`, `?`, `#`, a backslash, and a value urllib cannot split or whose port it cannot read, so a malformed URL is a refusal and never a traceback. An unset key with a default takes it and writes `[using default] <key> = <canonical JSON value>  (not set; to change it, set <key> in <where>)` to stderr once per (where, key) per process, a secret's value written `<hidden>`. Each unset required key is `[not set] <key>  (required, no default; set <key> in <where>)`; every wrong and every not-set line is written before one raise, WrongValue when any value is wrong, else NotSet carrying the sorted keys. A row under a declared nullable subtree (`_NULLABLE_SUBTREES`: config/project.json `layers.frontend`, which a copier project with no frontend omits) is unset when that subtree is absent or null, so it takes its default; a null or other non-object at any other parent of a row is refused. Decoded JSON past JSON_MAX_DEPTH (100 nested objects or arrays, a scalar at depth zero) and decoder RecursionError are ConfigUnreadable naming the file. The iterative check_json_depth walk is shared by script readers; it raises RecursionError so each reader keeps its own refusal. A configured value past the same limit or RecursionError copying it is WrongValue naming source and key, neither echoing the value or exception text; a default past the limit raises RecursionError because it is code. When a value exceeds the same limit or canonical JSON or repr raises RecursionError, shown and quoted use <hidden: nested too deep to show>, quoted in single quotes for a string, after the iterative @ check; refused and repeated members deduplicate by canonical text or, when rendering fails, by identity, never deep equality or hidden text. It never ends the process: the entry point that called it returns report(ExitCode.CONFIG, ...). `env(name)` is the one literal-name read of a declared variable and refuses a name neither a row nor the config declares (declared_variables). `is_owner_token` and `is_unowned` are CONVENTIONS §12's owner grammar and its `TBD` placeholder in any letter case, shared by the default-owner row's bound, check_F and the corpus build. `is_iso_date(value)` is the one test of a calendar date written YYYY-MM-DD, shared by the date rows' bounds and check_A. `checkout_name(root, relpath)` names a checkout folder joined to an optional relative path without exposing its absolute host path; served_visibilities and corpus retrieval diagnostics share it. `VISIBILITY_ORDER` is CONVENTIONS §1's visibility vocabulary, least restrictive first, and `served_visibilities(root)` resolves `corpus.served_visibilities`, the levels every corpus reader the project serves may show, refusing a level outside that vocabulary or one written twice with a line naming the checkout folder and config/project.json, never its absolute host path; `is_served(node, served)` is the one served-or-not decision every such reader makes (a node that states no level is not served); `strictest_visibility` ranks stated levels (a value outside the vocabulary outranks every member), `chain_level` is the level the corpus gives a node from its own and its README chain's stated levels (the strictest, else `internal`), and `is_served_now(node, served, stated_now)` is the decision of a reader that checks a node's file now (CONVENTIONS §1 lists them): the stricter of the node's corpus level and the level its file states now (scripts/corpus_level.py stated_now) must be served, and a file whose level cannot be read is not; and `cut_hidden(node, shown)` drops the ids of nodes outside *shown* from a served node's links, children and parent. It registers itself under both `config_loader` and `scripts.config_loader`, and as the `config_loader` attribute of the `scripts` package that holds it, so either import name, in either order, gives one module, one announced set and one set of exception classes; a packaged copy imported under a package other than `scripts` (scripts/child_env_copy.py) claims neither name. Never run, stdlib-only and 3.6-safe: child_env and check_structure read through it under the hook interpreter. It refuses non-finite numbers, including exponent overflow anywhere in a file, naming the file and key path with array indexes; numeric rows also refuse non-finite values passed directly to resolve. It reads and writes nothing else, and it caches nothing, so the same file and environment give the same values and lines.
effect: read-only
"""

# NB: stdlib only, no `from __future__ import annotations`, no f-strings, no
# walrus, no dataclass, no `list[str]` or `X | None` annotations: it sits in
# the bottom import layer, which the 3.6 hook interpreter runs
# (tests/integration/test_gate_scope.py `_bottom_import_layer`).

import copy
import datetime
import importlib.util
import ipaddress
import json
import keyword
import math
import ntpath
import os
import posixpath
import re
import string
import sys
import threading
import urllib.parse
from typing import (
    IO,
    TYPE_CHECKING,
    Any,
    Callable,
    Collection,
    Dict,
    FrozenSet,
    Iterable,
    List,
    Mapping,
    NamedTuple,
    Optional,
    Pattern,
    Set,
    Tuple,
)

if TYPE_CHECKING or __package__:
    from .module_identity import register_module
else:
    from module_identity import register_module

__all__ = [
    "AUDIT_SEVERITIES",
    "CONFIG_FILE",
    "ENV_TYPES",
    "JSON_MAX_DEPTH",
    "KEYS",
    "NONE",
    "OWNER_GRAMMAR",
    "PRACTICES_FILE",
    "PROJECT_READS",
    "TYPES",
    "VARIABLE_SOURCES",
    "VISIBILITY_ORDER",
    "ConfigAbsent",
    "ConfigError",
    "ConfigUnreadable",
    "Key",
    "NotSet",
    "WrongValue",
    "chain_level",
    "check_json_depth",
    "changelog_headings",
    "checkout_name",
    "compile_pattern",
    "cut_hidden",
    "declared_variables",
    "env",
    "is_advisory_id",
    "is_conflict",
    "is_iso_date",
    "is_null_spelling",
    "is_repo_path",
    "is_served",
    "is_served_now",
    "is_owner_token",
    "is_unowned",
    "joined",
    "listed",
    "quoted",
    "read",
    "refusal_cause",
    "refusal_value",
    "resolve",
    "rows",
    "served_visibilities",
    "shown",
    "strictest_visibility",
]

CONFIG_FILE = os.path.join("config", "project.json")
PRACTICES_FILE = os.path.join("config", "practices.json")
# The fixed project files this module reads, as root-relative literals for
# scripts/jobs/conflict_guard.py, which collects the name by syntax tree: a
# copier job whose imports reach here refuses, naming the file, when an update
# leaves one conflicted.
PROJECT_READS = ("config/project.json", "config/practices.json")
# Paths that are only defaults of a KEYS row: the module hands them on and
# never opens them, so a conflict in one must not stop a job that reads config.
PROJECT_PATHS_NOT_READ = (
    (
        "config/agent_surface/aad-v1.0.schema.json",
        "the default of agent_surface.schema, opened by its reader",
    ),
    (
        "docs/guides/doc-style.md",
        "the default of agents.doc_style_guide, opened by its reader",
    ),
)
# Copier can omit this object, and projects may state its absence as null.
# Other non-object parents remain configuration errors.
_NULLABLE_SUBTREES = frozenset(((CONFIG_FILE, ("layers", "frontend")),))
# The merge-conflict grammar, loaded by path only when a file does not parse:
# importing it would put scripts/jobs on every caller's import path.
_GRAMMAR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "jobs", "conflict_guard.py"
)
_FINISH_DOC = "docs/guides/generate-and-upgrade.md, 'Finish an update that stopped'"
_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_HIDDEN = "<hidden>"
_ENVIRONMENT = "the environment"
_DEFAULT_LINE = "[using default] %s = %s  (not set; to change it, set %s in %s)\n"
_NOT_SET_LINE = "[not set] %s  (required, no default; set %s in %s)"
_DECODE_DEPTH = "%s cannot be read as JSON (nested too deep)"
_COPY_DEPTH = "%s: %s is nested too deep to copy"
# At depth 100 and default recursion limit 1000, decode, repr, deepcopy and
# dumps all succeed on Python 3.11.13 and 3.14.5 (2026-12-17).
JSON_MAX_DEPTH = 100
# (where, path) for each default announced in this process: the line is a
# start-up fact, and a process that resolves a key twice has one fact to tell.
_ANNOUNCED: Set[Tuple[str, Tuple[str, ...]]] = set()


class _NoDefault(object):
    """The marker for a key with no default, distinct from a default of None
    (JSON null), which is a value a key may legitimately default to."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "NONE"


NONE = _NoDefault()


class ConfigError(Exception):
    """A configured value cannot be used. `path` is the config file it names
    (None for a variable) and `lines` the one-line messages, already written
    to the stream when resolve raised it. Not a RuntimeError, so a caller that
    skips an absent backend on RuntimeError cannot skip broken config."""

    def __init__(self, path: Optional[str], lines: List[str]) -> None:
        super(ConfigError, self).__init__("; ".join(lines))
        self.path = path
        self.lines = list(lines)


class ConfigAbsent(ConfigError):
    """The config file does not exist."""


class ConfigUnreadable(ConfigError):
    """The config file exists and cannot be used: unreadable, not UTF-8, not
    JSON, nested beyond the decoder's recursion limit, a key twice in one
    object, or a top level that is not an object.
    `conflict_line` is the first merge-conflict hunk's line, or None;
    `unchecked` is why the markers were not checked, or None."""

    def __init__(
        self,
        path: str,
        lines: List[str],
        conflict_line: Optional[int] = None,
        unchecked: Optional[str] = None,
    ) -> None:
        super(ConfigUnreadable, self).__init__(path, lines)
        self.conflict_line = conflict_line
        self.unchecked = unchecked


class WrongValue(ConfigError):
    """A set key holds a value its row does not accept."""


# Keel caps configured patterns at 64 Ki characters to bound parse-tree allocation
# before calling the compiler; this is not a compiler limit or a matching-time bound.
_PATTERN_MAX_CHARS = 65536


def compile_pattern(
    pattern: str,
    key: str,
    where: str,
    flags: int = 0,
    *,
    refuse_syntax: bool = True,
) -> Pattern[str]:
    """Compile configured *pattern*, or raise WrongValue naming source, key
    and repair without the pattern or compiler message. Refuse inputs longer
    than 65536 characters before compilation, syntax, depth and size faults.
    With *refuse_syntax* false, re.error escapes so a caller modelling another
    regex dialect can report an unverified pattern. Matching time is not bounded
    here; invalid caller flags and unexpected ValueErrors escape."""

    def refusal(fault: str) -> WrongValue:
        return WrongValue(
            where,
            [
                "%s: %s %s; correct %s to a valid, smaller regular expression"
                % (shown(where, bare=True), key, fault, key)
            ],
        )

    if len(pattern) > _PATTERN_MAX_CHARS:
        raise refusal("exceeds keel's %d character limit" % _PATTERN_MAX_CHARS)
    try:
        return re.compile(pattern, flags)
    except re.error:
        if not refuse_syntax:
            raise
        raise refusal("has invalid regular expression syntax") from None
    except RecursionError:
        raise refusal("is nested too deep to compile") from None
    except OverflowError:
        raise refusal("has a repetition or size too large to compile") from None
    except ValueError as exc:
        # Python's decimal conversion limit can reject a repetition count
        # before the regex parser's overflow check. Other ValueErrors, including
        # incompatible caller flags, are programming faults rather than config.
        if not str(exc).startswith("Exceeds the limit (") or (
            "for integer string conversion" not in str(exc)
        ):
            raise
        raise refusal("has a repetition count too large to compile") from None


class NotSet(ConfigError):
    """Required keys are unset; `keys` are their paths, sorted."""

    def __init__(
        self, path: Optional[str], lines: List[str], keys: List[Tuple[str, ...]]
    ) -> None:
        super(NotSet, self).__init__(path, lines)
        self.keys = list(keys)


_KeyFields = NamedTuple(
    "_KeyFields",
    [
        ("path", Tuple[str, ...]),
        ("type", str),
        ("default", object),
        ("secret", bool),
        ("meaning", str),
        ("env", Optional[str]),
        ("file", Optional[str]),
        # (predicate, what it accepts), for a bound the type alone cannot say.
        ("accepts", Optional[Tuple[Callable[[Any], bool], str]]),
    ],
)


class Key(_KeyFields):
    """One declared key: path, type, default (NONE for none), secret, meaning,
    the variable that may set it, its file (None for a variable-only row), and
    an optional (predicate, text) bound."""

    __slots__ = ()

    @property
    def required(self) -> bool:
        """True when the key has no default, so an unset key is refused."""
        return self.default is NONE


def _is_str(value: object) -> bool:
    return isinstance(value, str)


def _is_nonempty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_int(value: object) -> bool:
    # bool is an int to isinstance; a count of `true` is a typo, not 1.
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: object) -> bool:
    return _is_int(value) or (isinstance(value, float) and math.isfinite(value))


def _is_bool(value: object) -> bool:
    return isinstance(value, bool)


def _is_list_of_str(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _is_list_of_object(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(v, dict) for v in value)


def _is_object(value: object) -> bool:
    return isinstance(value, dict)


def _is_repo_path(value: object) -> bool:
    # Both spellings of absolute, so a Windows `C:/x` or `\\x` written on one
    # host cannot escape the project on another.
    if not _is_nonempty_str(value):
        return False
    text = str(value)
    if "\x00" in text:
        return False
    if posixpath.isabs(text) or ntpath.isabs(text) or ntpath.splitdrive(text)[0]:
        return False
    return ".." not in text.replace("\\", "/").split("/")


def is_repo_path(value: object) -> bool:
    """True when *value* is a valid `repo_path` value: the one rule the KEYS
    rows of that type apply, for a reader that holds a path outside a row."""
    return _is_repo_path(value)


_BASE_TYPES = (
    ("str", _is_str, "a string"),
    ("nonempty_str", _is_nonempty_str, "a non-empty string"),
    ("int", _is_int, "an integer"),
    ("number", _is_number, "a number"),
    ("bool", _is_bool, "true or false"),
    ("list_of_str", _is_list_of_str, "a list of strings"),
    ("list_of_object", _is_list_of_object, "a list of objects"),
    ("object", _is_object, "an object"),
    (
        "repo_path",
        _is_repo_path,
        "a non-empty repo-relative path, not absolute and with no `..` part",
    ),
)
_NULLABLE = "_or_null"


def _or_null(check: Callable[[object], bool]) -> Callable[[object], bool]:
    def nullable(value: object) -> bool:
        return value is None or check(value)

    return nullable


def _types() -> Dict[str, Tuple[Callable[[object], bool], str]]:
    out: Dict[str, Tuple[Callable[[object], bool], str]] = {}
    for name, check, text in _BASE_TYPES:
        out[name] = (check, text)
        out[name + _NULLABLE] = (_or_null(check), text + ", or null")
    return out


# The closed set of row types: name -> (check, what it accepts). Each base type
# has a `_or_null` twin, so null is a value only where a row says so.
TYPES = _types()
# A variable's value is a string, so a row a variable may set has a string type.
ENV_TYPES = frozenset(
    name
    for name in TYPES
    if name.replace(_NULLABLE, "") in ("str", "nonempty_str", "repo_path")
)


def _row(
    path: Tuple[str, ...],
    type_: str,
    default: object,
    meaning: str,
    *,
    secret: bool = False,
    env: Optional[str] = None,
    file: Optional[str] = CONFIG_FILE,
    accepts: Optional[Tuple[Callable[[Any], bool], str]] = None,
) -> Key:
    return Key(path, type_, default, secret, meaning, env, file, accepts)


def _in_unit_interval(value: Any) -> bool:
    return bool(0 < value <= 1)


def _not_negative(value: Any) -> bool:
    return bool(value >= 0)


def _heading_categories(value: Any) -> bool:
    return (
        bool(value)
        and all(
            name.strip() == name
            and bool(name)
            and "\n" not in name
            and "\r" not in name
            for name in value
        )
        and len({name.casefold() for name in value}) == len(value)
    )


def _at_least_one(value: Any) -> bool:
    return bool(value >= 1)


# A week. The slowest full `make verify` measured 3 h 12 min, so a longer
# limit is a mistyped value, not a slow suite; and it keeps the deadline inside
# what time.sleep, select and threading take (10**400 raised OverflowError).
_GATE_TIMEOUT_MAX = 604800
# An hour. The grace only has to outlast a test's own stop of a server it
# started (e2e.server.stop_timeout_s), and a cleanup that needs longer is a
# hang; the same overflow applies.
_GATE_GRACE_MAX = 3600


def _gate_timeout(value: Any) -> bool:
    return bool(1 <= value <= _GATE_TIMEOUT_MAX)


def _gate_grace(value: Any) -> bool:
    return bool(1 <= value <= _GATE_GRACE_MAX)


def _seconds_by_target(value: Any) -> bool:
    # Empty means every target uses the default; bool seconds are a typo.
    return all(
        isinstance(name, str)
        and bool(name.strip())
        and type(seconds) is int
        and 1 <= seconds <= _MOST_SECONDS
        for name, seconds in value.items()
    )


def _null_or_at_least_one(value: Any) -> bool:
    return value is None or bool(value >= 1)


def _port(value: Any) -> bool:
    return bool(1 <= value <= 65535)


_HOST_CHARACTERS = frozenset(string.ascii_letters + string.digits + "._-")


def _bind_host(value: Any) -> bool:
    # A colon belongs to an IPv6 address only, so a port, a URL scheme or a
    # `unix:` target written into the host is refused here by its key.
    if ":" not in value:
        return value != "" and set(value) <= _HOST_CHARACTERS
    try:
        ipaddress.IPv6Address(value)
    except ValueError:  # noqa: DROP001 -- the refusal is this check's answer
        return False
    return True


# The most seconds a seconds key may hold: past it a thread wait on the value
# raises OverflowError mid-run instead of refusing it here.
_MOST_SECONDS = threading.TIMEOUT_MAX
_MOST_SECONDS_TEXT = "threading.TIMEOUT_MAX (%d on this platform)" % _MOST_SECONDS


def _at_least_one_second(value: Any) -> bool:
    return bool(1 <= value <= _MOST_SECONDS)


# The most bytes a byte cap may hold: the longest a Python bytes object, and
# so a kept stream, can be. scripts/resource_limits.py run_bounded refuses a
# cap past it too; a refusal here names the key before a child starts.
_MOST_BYTES = sys.maxsize
_MOST_BYTES_TEXT = "sys.maxsize (%d on this platform)" % _MOST_BYTES


def _one_to_most_bytes(value: Any) -> bool:
    return bool(1 <= value <= _MOST_BYTES)


def _zero_to_most_seconds(value: Any) -> bool:
    return bool(0 <= value <= _MOST_SECONDS)


def _seconds_by_adapter(value: Any) -> bool:
    # Empty is refused: every adapter that calls out would then be refused at
    # its first call, a pass over zero entries reported as a valid table. A
    # bool is an int to isinstance, and `true` seconds is a typo, not a limit;
    # `0 < s <= most` also refuses NaN.
    return bool(value) and all(
        isinstance(name, str)
        and name.strip()
        and isinstance(seconds, (int, float))
        and not isinstance(seconds, bool)
        and 0 < seconds <= _MOST_SECONDS
        for name, seconds in value.items()
    )


# What models.options may set: which server and which model. Never a
# credential's name, which models.credential_env and the adapter decide.
_MODEL_OPTIONS = frozenset(("base_url", "model"))


def _options_by_adapter(value: Any) -> bool:
    return all(
        _is_nonempty_str(name)
        and isinstance(options, dict)
        and _MODEL_OPTIONS.issuperset(options)
        and all(_is_nonempty_str(option) for option in options.values())
        for name, options in value.items()
    )


def _no_parent_part(value: Any) -> bool:
    # Absolute is allowed (a farm job's local disk); `..` never is, so a
    # relative value cannot climb out of the checkout it resolves against.
    return ".." not in str(value).replace("\\", "/").split("/")


# CONVENTIONS §12's owner token: one word of letters, digits and `._@-`.
OWNER_GRAMMAR = "[A-Za-z0-9._@-]+"
_OWNER_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._@-"
)
# The placeholder that counts as unowned, so it cannot be the owner it stands in for.
_UNOWNED = "TBD"


def is_owner_token(value: Any) -> bool:
    """True when *value*, as text, is one token of CONVENTIONS §12's owner
    grammar OWNER_GRAMMAR; the placeholder `TBD` is a token too."""
    text = str(value)
    return bool(text) and set(text) <= _OWNER_CHARS


def is_unowned(value: Any) -> bool:
    """True when *value* is the `TBD` placeholder, in any letter case."""
    return str(value).upper() == _UNOWNED


# How YAML writes null, as a line parser keeps it: `null` (any letter case
# here, as for `TBD`, because no owner is called nUlL), `~`, or nothing.
_NULL_SPELLINGS = frozenset(("", "~", "NULL"))


def is_null_spelling(value: Any) -> bool:
    """True when *value* is None or a way YAML writes null: empty, `~`, or
    `null` in any letter case. Such a value names no owner."""
    return value is None or str(value).upper() in _NULL_SPELLINGS


def _owner_token(value: Any) -> bool:
    # A nullable row hands its bound None too; null is "no default owner".
    if value is None:
        return True
    return (
        is_owner_token(value) and not is_unowned(value) and not is_null_spelling(value)
    )


# CONVENTIONS §1's visibility vocabulary, least restrictive first. It lives
# here because the served-levels row's bound needs it and this module imports
# nothing of the project; scripts/check_structure.py keeps a copy that
# tests/unit/scripts/test_config_loader.py holds equal to this one.
VISIBILITY_ORDER = ("public", "internal", "confidential", "restricted")


def _visibility_members(value: Any) -> bool:
    # Each once: a repeated level is a typo, never a stronger allow.
    return all(v in VISIBILITY_ORDER for v in value) and len(set(value)) == len(value)


_ASCII_DIGITS = "0123456789"
_ISO_DATE = "%Y-%m-%d"


def is_iso_date(value: Any) -> bool:
    """Whether *value* is a calendar date written exactly YYYY-MM-DD."""
    # strptime takes "2027-1-31"; the round trip holds the value to the one
    # spelling a reader compares, and refuses a day the calendar lacks.
    try:
        parsed = datetime.datetime.strptime(str(value), _ISO_DATE).date()
    except ValueError:  # noqa: DROP001 -- a value that does not parse is not an ISO date; the caller reports it
        return False
    return bool(parsed.isoformat() == value)


def _dotted_release(value: Any) -> bool:
    # The grammar setup-python takes for a release: two or three whole numbers.
    # Not str.isdigit, which also accepts `²` and fullwidth digits.
    parts = str(value).split(".")
    return len(parts) in (2, 3) and all(p and not p.strip(_ASCII_DIGITS) for p in parts)


def _pinned_images(value: Any) -> bool:
    # `-latest` is the suffix GitHub gives every label that moves to a new
    # image without an edit here, so a list naming one pins nothing. Judged
    # stripped, so surrounding whitespace cannot hide the suffix.
    return bool(value) and all(
        v.strip() and not v.strip().endswith("-latest") for v in value
    )


def _patterns(value: Any) -> bool:
    # An empty list would judge no file, which reads as a pass over nothing.
    return bool(value) and all(v.strip() for v in value)


def _scanner_exit_code(value: Any) -> bool:
    # 0 is a clean scan, 1 the scanner's own error and 2 a usage error, so a
    # finding must exit with none of them; 126 and up are the shell's and a
    # signal's.
    return bool(3 <= value <= 125)


_HISTORY_LOG_TOKEN = re.compile(
    r"(?:--(?:all|branches|tags|remotes|first-parent|no-merges)"
    r"|--max-count=[0-9]+|-n[0-9]+"
    r"|--(?:since|until|author|committer)=\S+|[^\s-]\S*)"
)


def _log_options(value: Any) -> bool:
    # Both git and the scanner receive these tokens; arbitrary git options
    # can write files, and whitespace splits a scanner token into arguments.
    return bool(value) and all(_HISTORY_LOG_TOKEN.fullmatch(v) for v in value)


def _extra_names(value: Any) -> bool:
    # A pyproject extra is one word, and a gate that installs no extra judges
    # only the core dependencies, which is a narrower gate than any project has.
    return bool(value) and all(_is_nonempty_str(v) and v.split() == [v] for v in value)


def _extra_map(value: Any) -> bool:
    # transport -> the one pyproject extra that installs its packages.
    return all(
        _is_nonempty_str(k) and _is_nonempty_str(v) and v.split() == [v]
        for k, v in value.items()
    )


def _basenames(value: Any) -> bool:
    return bool(value) and all(
        v.strip() == v and v and "/" not in v and "\\" not in v for v in value
    )


def _user_path(value: Any) -> bool:
    # Absolute or under `~`, so the place does not move with the directory a
    # command runs from; `..` never, so the value says where it lands.
    text = str(value)
    return text.startswith(("/", "~/")) and _no_parent_part(text)


def _one_path_part(value: Any) -> bool:
    # The installer joins the value into `<root>/<name>/<rev>/<name>`, so it
    # must name one directory entry: a separator, an absolute value or a
    # leading `.` (`.`, `..`, a hidden name) would move the program elsewhere.
    # No separator also means not absolute, POSIX or Windows.
    text = str(value)
    return (
        bool(text)
        and text.strip() == text
        and not text.startswith(".")
        and not any(c in text for c in "/\\\0")
    )


_ONE_PATH_PART = (
    _one_path_part,
    "one path part: no `/`, `\\` or NUL, not absolute, no leading `.` or "
    "surrounding whitespace",
)

_HEX = "0123456789abcdef"


# Characters a bare URL never needs and a credential or a second parse rides
# in: `@` anywhere (urllib finds no user part in `https:/u:tok@h`, a WHATWG
# parser does), `?` and `#` even with nothing after them, and `\`, which a
# WHATWG parser reads as `/`.
_URL_REFUSED = "@?#\\"


def _bare_url(value: Any) -> Optional[urllib.parse.SplitResult]:
    """*value* split as a URL, or None when it holds whitespace, a control
    character or a `_URL_REFUSED` character, or urllib cannot split it, or
    its port is not one from 1 to 65535."""
    text = str(value)
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in text):
        return None
    if any(c in _URL_REFUSED for c in text):
        return None
    try:
        parts = urllib.parse.urlsplit(text)
        # .port raises on a port that is not a number from 0 to 65535, and 0
        # names no port a server listens on.
        if parts.port == 0:
            return None
    except ValueError:  # noqa: DROP001 -- None for a value that is not a bare URL, as documented
        return None
    return parts


# The port a browser leaves out of the origin it sends, per scheme.
_ORIGIN_SCHEMES = {"http": 80, "https": 443}


def _is_origin(value: str) -> bool:
    # The one text a browser sends as an Origin header, since the server
    # compares the two exactly: a scheme and a lower-case host, and a port only
    # when it is not the scheme's own. A path, a trailing slash, a capital or
    # a wildcard inside the host would match no request in silence.
    parts = _bare_url(value)
    if parts is None or not parts.hostname or "*" in value:
        return False
    if parts.scheme not in _ORIGIN_SCHEMES or parts.path:
        return False
    return (
        value == value.lower()
        and value.isascii()
        and not value.endswith(":")
        and parts.port != _ORIGIN_SCHEMES[parts.scheme]
    )


def _cors_origins(value: Any) -> bool:
    return value == ["*"] or (
        len(set(value)) == len(value) and all(_is_origin(v) for v in value)
    )


def _release_url(value: Any) -> bool:
    # https, or file for a directory a host already holds; never a user part,
    # query or fragment, so the URL a mirror is given carries no credential and
    # a file name joins it as one more path part.
    parts = _bare_url(value)
    if parts is None:
        return False
    if parts.scheme == "https":
        return bool(parts.hostname)
    return parts.scheme == "file" and not parts.netloc and parts.path.startswith("/")


def _mirror_url(value: Any) -> bool:
    # https with a host, and nothing a credential could ride in, because the
    # Makefile hands the value to npm and pip as one shell word.
    parts = _bare_url(value)
    return parts is not None and parts.scheme == "https" and bool(parts.hostname)


def _null_or_mirror_url(value: Any) -> bool:
    # A bound is judged on null too, and null is the row's "the tool's own".
    return value is None or _mirror_url(value)


_MIRROR_URL = (
    _null_or_mirror_url,
    "an https URL with a host, a valid port if any, and no `@`, `?`, `#`, "
    "backslash, whitespace or control character",
)


def _release_assets(value: Any) -> bool:
    # {platform: {file, sha256}}: at least one, because a table that pins no
    # platform installs nothing on any; a bare .tar.gz name, because the
    # installer joins it to the URL and reads it as one; a full lowercase
    # sha256, the form a vendor's checksums file prints.
    if not value:
        return False
    for key, asset in value.items():
        if not _is_nonempty_str(key) or key != key.lower() or "-" not in key:
            return False
        if not isinstance(asset, dict) or sorted(asset) != ["file", "sha256"]:
            return False
        name, digest = asset["file"], asset["sha256"]
        if not _is_nonempty_str(name) or not name.endswith(".tar.gz"):
            return False
        if "/" in name or "\\" in name or name.startswith("."):
            return False
        if not isinstance(digest, str) or len(digest) != 64 or digest.strip(_HEX):
            return False
    return True


_GLOB_CHARS = "*?["


def _exclusions(value: Any) -> bool:
    # {exact repo-relative path: {rule id: reason}}: a glob or a blank reason
    # would excuse findings nobody named, and a path in any spelling but the
    # scanner's own (POSIX, normalised) could never match one, so it is refused
    # here, where the message names the key.
    for path, rules in value.items():
        if not _is_repo_path(path) or any(c in path for c in _GLOB_CHARS):
            return False
        if "\\" in path or posixpath.normpath(path) != path:
            return False
        if not isinstance(rules, dict) or not rules:
            return False
        for rule, reason in rules.items():
            if not rule.strip() or not _is_nonempty_str(reason):
                return False
    return True


def _suffixes(value: Any) -> bool:
    # A suffix is matched against the end of a file name, so one without its
    # dot (`sh`) would also judge `fresh`, and a `/` would make it a path.
    return bool(value) and all(
        len(v) > 1 and v.startswith(".") and v.split() == [v] and "/" not in v
        for v in value
    )


def _program_names(value: Any) -> bool:
    # Matched against a shebang interpreter's basename, so a path can never
    # match one, and an empty list would make the shebang rule judge nothing.
    return bool(value) and all(
        v and v.split() == [v] and "/" not in v and "\\" not in v for v in value
    )


def _is_reason_map(value: Any) -> bool:
    # At least one entry: an empty policy protects nothing, and a guard over
    # zero items is a vacuous pass, not a pass.
    return _is_any_reason_map(value) and bool(value)


def _document_kind_additions(value: Any) -> bool:
    """Nonempty home and status lists for each project-owned kind."""

    def token(item: Any) -> bool:
        return (
            isinstance(item, str)
            and bool(item)
            and "a" <= item[0] <= "z"
            and all(char in "abcdefghijklmnopqrstuvwxyz0123456789-" for char in item)
            and all(item.split("-"))
        )

    def strings(items: Any) -> bool:
        return (
            isinstance(items, list)
            and bool(items)
            and all(isinstance(item, str) for item in items)
            and len(set(items)) == len(items)
        )

    if not isinstance(value, dict):
        return False
    for name, row in value.items():
        if (
            not token(name)
            or not isinstance(row, dict)
            or set(row) != {"homes", "statuses"}
        ):
            return False
        if not strings(row["statuses"]) or not all(
            token(item) for item in row["statuses"]
        ):
            return False
        if not strings(row["homes"]):
            return False
        for home in row["homes"]:
            if home == ".":
                continue
            if (
                not _is_repo_path(home)
                or "\\" in home
                or any(
                    part in ("", ".", "..") or "*" in part or "?" in part
                    for part in home.split("/")
                )
            ):
                return False
    return True


def _document_kind_homes(value: Any) -> bool:
    """Extra folders by shipped kind, each list held to an added kind's rules."""
    return isinstance(value, dict) and _document_kind_additions(
        {kind: {"homes": homes, "statuses": ["any"]} for kind, homes in value.items()}
    )


def _is_any_reason_map(value: Any) -> bool:
    # Empty allowed: for a map that only lifts protection, empty is the
    # strictest setting, so the at-least-one bound of a deny map would force
    # a carve-out to exist.
    return isinstance(value, dict) and all(_is_nonempty_str(v) for v in value.values())


def _root_config_excuses(value: Any) -> bool:
    return all(
        _is_nonempty_str(scope)
        and isinstance(entry, dict)
        and set(entry) == {"reason", "sites"}
        and _is_nonempty_str(entry["reason"])
        and _is_int(entry["sites"])
        and entry["sites"] > 0
        for scope, entry in value.items()
    )


def _is_nonempty_map(value: Any) -> bool:
    # Only the count is judged here: a consumer that echoes no hostile entry
    # checks each entry's reason itself, since a refused entry is named.
    return bool(value)


def _bare_names(value: Any) -> bool:
    # A bare file name or a glob over one: a `/` would make it a path, and `.`
    # or `..` name a directory, never a file a rule can protect or carve out.
    return all(
        _is_nonempty_str(k) and "/" not in k and k not in (".", "..") for k in value
    )


def _reasoned_names(value: Any) -> bool:
    return _is_reason_map(value) and _bare_names(value)


def _carved_out_names(value: Any) -> bool:
    return _is_any_reason_map(value) and _bare_names(value)


def _relative_posix_keys(value: Any) -> bool:
    # Relative POSIX parts only, each a real name: a leading or trailing `/`,
    # an empty, `.` or `..` part would make two spellings of one entry, or one
    # that climbs out of the root it is judged against.
    return all(
        _is_nonempty_str(k)
        and all(part not in ("", ".", "..") for part in k.split("/"))
        for k in value
    )


def _reasoned_paths(value: Any) -> bool:
    return _is_reason_map(value) and _relative_posix_keys(value)


def _any_reasoned_paths(value: Any) -> bool:
    # Empty allowed: an exclusion list only lifts judgement, so empty is the
    # strictest setting.
    return _is_any_reason_map(value) and _relative_posix_keys(value)


def _counted_env_sites(value: Any) -> bool:
    """Repo paths mapped to a reason and a positive unjudged-site count."""
    return _relative_posix_keys(value) and all(
        isinstance(entry, dict)
        and set(entry) == {"reason", "sites"}
        and _is_nonempty_str(entry["reason"])
        and _is_int(entry["sites"])
        and entry["sites"] > 0
        for entry in value.values()
    )


def _ship_set_paths(value: Any) -> bool:
    # The make recipe splits these paths into argv words; no option, glob,
    # whitespace or node id may turn a module selection into another command.
    return _relative_posix_keys(value) and all(
        re.match(r"^[A-Za-z0-9_./-]+\Z", path)
        and path.rsplit("/", 1)[-1].startswith("test_")
        and path.endswith(".py")
        and not path.startswith("-")
        for path in value
    )


def _relative_dirs(value: Any) -> bool:
    # An empty list would read no test, which reads as a pass over nothing.
    return bool(value) and _relative_posix_keys(value)


def _is_test_id(key: Any) -> bool:
    # `<relative path>.py::<name>`, optionally `::<Class>::<name>`: the
    # function-level pytest node id, so an entry names one test and never a
    # parametrized case of it.
    if not _is_nonempty_str(key) or "::" not in key:
        return False
    path, _sep, names = str(key).partition("::")
    return (
        path.endswith(".py")
        and _relative_posix_keys([path])
        and all(part.isidentifier() for part in names.split("::"))
    )


def _reasoned_tests(value: Any) -> bool:
    # Empty allowed: an excuse only lifts judgement, so empty is the
    # strictest setting.
    return _is_any_reason_map(value) and all(_is_test_id(k) for k in value)


_REASONED_NAMES = (
    _reasoned_names,
    "at least one entry, each a bare file name or a glob over one (no `/`, "
    "not `.` or `..`) mapped to a non-blank reason",
)
_CARVED_OUT_NAMES = (
    _carved_out_names,
    "an object, empty for no carve-out, each key a bare file name or a glob "
    "over one (no `/`, not `.` or `..`) mapped to a non-blank reason",
)
_REASONED_PATHS = (
    _reasoned_paths,
    "at least one entry, each a relative POSIX path (no leading or trailing "
    "`/`, no empty, `.` or `..` part) mapped to a non-blank reason",
)
_REASONED_TESTS = (
    _reasoned_tests,
    "an object, empty for none, each key a test's function-level pytest node "
    "id (`<path>.py::<name>` or `<path>.py::<Class>::<name>`) mapped to a "
    "non-blank reason",
)
_ANY_REASONED_PATHS = (
    _any_reasoned_paths,
    "an object, empty for none, each key a relative POSIX path (no leading or "
    "trailing `/`, no empty, `.` or `..` part) mapped to a non-blank reason",
)

# The severities a dependency audit reports, weakest first: the order is what
# `dependency_audit.fail_at` compares against.
AUDIT_SEVERITIES = ("info", "low", "moderate", "high", "critical")
_ADVISORY_PREFIX = "GHSA"
_ADVISORY_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789"
_ACCEPTED_FIELDS = ("package", "reason", "review_by")


def is_advisory_id(value: Any) -> bool:
    """True for a GitHub advisory id as an audit report spells it:
    `GHSA-xxxx-xxxx-xxxx`, each group four lower-case letters or digits."""
    if not isinstance(value, str):
        return False
    parts = value.split("-")
    return (
        len(parts) == 4
        and parts[0] == _ADVISORY_PREFIX
        and all(len(p) == 4 and not p.strip(_ADVISORY_CHARS) for p in parts[1:])
    )


def _is_severity(value: Any) -> bool:
    return value in AUDIT_SEVERITIES


def _accepted_row(row: Any) -> bool:
    # Exactly the three fields: a misspelt `reviewby` would otherwise leave a
    # row with no date, accepted for ever.
    return (
        isinstance(row, dict)
        and sorted(row) == sorted(_ACCEPTED_FIELDS)
        and _is_nonempty_str(row["package"])
        and row["package"].split() == [row["package"]]
        and _is_nonempty_str(row["reason"])
        and is_iso_date(row["review_by"])
    )


def _accepted_risks(value: Any) -> bool:
    # Empty allowed: an acceptance only lifts a failure, so none is the
    # strictest setting. An app with no advisory under it is a typo'd
    # leftover, refused rather than read as nothing accepted.
    return isinstance(value, dict) and all(
        _one_path_part(app)
        and isinstance(advisories, dict)
        and bool(advisories)
        and all(
            is_advisory_id(advisory) and _accepted_row(row)
            for advisory, row in advisories.items()
        )
        for app, advisories in value.items()
    )


_ACCEPTED_RISKS = (
    _accepted_risks,
    "an object, empty for none, each key a frontend app's directory name (one "
    "path part) mapped to at least one advisory id written GHSA-xxxx-xxxx-xxxx, "
    'each mapped to exactly {"package": <npm package name, no whitespace>, '
    '"reason": <non-blank>, "review_by": <a calendar date written YYYY-MM-DD>}',
)


# The one table of declared keys, sorted by path. A block a typed validator
# owns (child_env, evidence) is one `object` row, and the validator stays the
# typed view over the value resolved here; an open-keyed map is one row, never
# a row per name.
def _commit_types(value: Any) -> bool:
    # Shape only: the vocabulary itself is the config value, so a project
    # can add a type without editing this module.
    return (
        bool(value)
        and len(value) == len(set(value))
        and all(re.fullmatch(r"[a-z][a-z0-9]*", v) is not None for v in value)
    )


def _scope_chars(value: Any) -> bool:
    # The subject grammar spends these on its own syntax, so a scope cannot.
    return len(value) == len(set(value)) and all(
        v.isprintable() and not v.isspace() and v not in "()!:" for v in value
    )


def _showcase_layers(value: Any) -> bool:
    """Whether every layer's displayed fields have their declared shapes. A
    null layer is one the project does not have, and a `_` name is a comment."""
    for name, spec in value.items():
        if name.startswith("_") or spec is None:
            continue
        if not isinstance(spec, dict):
            return False
        for field in ("language", "path", "root", "stack"):
            if field in spec and not _or_null(_is_str)(spec[field]):
                return False
        if "available" in spec and not _or_null(_is_list_of_str)(spec["available"]):
            return False
    return True


def _showcase_transports(value: Any) -> bool:
    """Whether transport names and directories can be projected safely."""
    return ("enabled" not in value or _is_list_of_str(value["enabled"])) and (
        "available" not in value or _is_any_reason_map(value["available"])
    )


def _showcase_models(value: Any) -> bool:
    """Whether model names and directories can be projected safely."""
    return ("default" not in value or _or_null(_is_str)(value["default"])) and (
        "available" not in value or _is_any_reason_map(value["available"])
    )


KEYS = tuple(
    sorted(
        (
            _row(
                ("adr", "template_contract_from"),
                "int",
                5,
                "first K-space ADR number judged by the heading contract; project ADRs start at 0001",
                accepts=(lambda value: value > 0, "a positive integer"),
            ),
            _row(("name",), "str", "", "the project identity shown by the showcase"),
            _row(
                ("layers",),
                "object",
                {},
                "the layers shown by the showcase",
                accepts=(
                    _showcase_layers,
                    "layer objects with string language, path, root and stack, and a string list of available stacks; a layer may be null",
                ),
            ),
            _row(
                ("transports",),
                "object",
                {},
                "the transports shown by the showcase",
                accepts=(
                    _showcase_transports,
                    "an enabled string list and available names mapped to string directories",
                ),
            ),
            _row(
                ("models",),
                "object",
                {},
                "the adapters shown by the showcase",
                accepts=(
                    _showcase_models,
                    "a string or null default and available names mapped to string directories",
                ),
            ),
            _row(
                ("changelog", "headings", "categories"),
                "list_of_str",
                NONE,
                "closed depth-three changelog heading vocabulary",
                accepts=(
                    _heading_categories,
                    "a non-empty list of distinct, non-blank single-line category names",
                ),
            ),
            _row(
                ("changelog", "headings", "unreleased"),
                "nonempty_str",
                NONE,
                "depth-two unreleased changelog heading text",
            ),
            _row(
                ("changelog", "headings", "release_pattern"),
                "nonempty_str",
                NONE,
                "full dated release heading text pattern; one capture names the version",
            ),
            _row(
                ("commit_subject", "types"),
                "list_of_str",
                NONE,
                "closed commit subject type vocabulary",
                accepts=(
                    _commit_types,
                    "a non-empty unique list of lowercase words (a letter, then letters or digits)",
                ),
            ),
            _row(
                ("document_kinds", "extra"),
                "object",
                {},
                "project-owned kinds with allowed folders and lifecycle statuses; shipped kinds cannot be rebound",
                accepts=(
                    _document_kind_additions,
                    "kind names mapped to exactly homes and statuses: nonempty unique lists; "
                    "homes are canonical relative folders or a dot for root files, "
                    "names and statuses are lowercase hyphen-separated words",
                ),
            ),
            _row(
                ("document_kinds", "extra_homes"),
                "object",
                {},
                "folders a project adds to a shipped kind's own; its statuses stay keel's",
                accepts=(
                    _document_kind_homes,
                    "shipped kind names mapped to nonempty unique lists of canonical "
                    "relative folders, or a dot for root files",
                ),
            ),
            _row(
                ("status_transitions", "exempt"),
                "object",
                {},
                "document ids excused from ancestor status refusals; stale entries fail",
                accepts=(
                    _is_any_reason_map,
                    "document ids mapped to non-blank reasons",
                ),
            ),
            _row(
                ("commit_subject", "scope_chars"),
                "nonempty_str",
                NONE,
                "literal characters allowed in a non-empty optional commit scope",
                accepts=(
                    _scope_chars,
                    "unique printable characters other than whitespace and ()!:",
                ),
            ),
            _row(
                ("commit_subject", "adoption_boundary"),
                "nonempty_str_or_null",
                NONE,
                "commits reachable from this boundary are not judged; null judges every commit",
            ),
            _row(
                ("changelog_fragments", "folder"),
                "repo_path_or_null",
                None,
                "unreleased entry root; null disables changelog assembly",
            ),
            _row(
                ("changelog_fragments", "categories"),
                "list_of_str",
                [],
                "ordered changelog category folders; empty when assembly is disabled",
            ),
            _row(
                ("changelog_fragments", "unsectioned"),
                "nonempty_str_or_null",
                None,
                "folder for bullets above the first category; null when assembly is disabled",
            ),
            _row(
                ("reference_fragments",),
                "object",
                NONE,
                "reference fragment discovery root, folder and entry suffixes, and output/head/folder sets",
            ),
            _row(
                ("audit", "max_judged_trees"),
                "int",
                16,
                "the most distinct conflict-resolution trees the project audit judges",
                accepts=(lambda value: value > 0, "a positive integer"),
            ),
            _row(
                ("audit_project", "settings_tables"),
                "list_of_str",
                ["tool.pytest.ini_options"],
                "the pyproject.toml tables whose rendered settings the audit "
                "compares with DEST; missing settings are warnings",
                accepts=(
                    lambda value: (
                        bool(value)
                        and all(
                            v
                            and all(
                                part.strip() == part and part for part in v.split(".")
                            )
                            for v in value
                        )
                    ),
                    "a non-empty list of dotted TOML table names, no blank parts",
                ),
            ),
            _row(
                ("refactor", "journal_path"),
                "repo_path",
                NONE,
                "the ignored, untracked durable undo journal for scripts/apply_refactor.py",
            ),
            _row(
                ("ANTHROPIC_API_KEY",),
                "nonempty_str_or_null",
                None,
                "the claude-code-headless adapter's API key; set it in the "
                "environment, never a committed file",
                secret=True,
                env="ANTHROPIC_API_KEY",
                file=None,
            ),
            _row(
                ("CLAUDE_CONFIG_DIR",),
                "nonempty_str_or_null",
                None,
                "the claude-code-headless adapter's configuration directory; "
                "secret because models.credential_env lists it, so a committed "
                "value is refused; it is a path, so it is not redacted",
                secret=True,
                env="CLAUDE_CONFIG_DIR",
                file=None,
            ),
            _row(
                ("KEEL_MCP_MODEL",),
                "nonempty_str_or_null",
                None,
                "the model the MCP Q&A server asks; null: the registry default",
                env="KEEL_MCP_MODEL",
                file=None,
            ),
            _row(
                ("OPENAI_API_KEY",),
                "nonempty_str_or_null",
                None,
                "the openai-compatible adapter's API key; set it in the "
                "environment, never a committed file",
                secret=True,
                env="OPENAI_API_KEY",
                file=None,
            ),
            _row(
                ("accountability", "default_owner"),
                "nonempty_str_or_null",
                None,
                "the owner a kind: tool or agent document whose frontmatter "
                "owner is TBD inherits in scripts/check_structure.py check_F; "
                "null: no default, so each such document is an error",
                accepts=(
                    _owner_token,
                    "one owner token of letters, digits and `._@-`, never TBD or the "
                    "word null in any case",
                ),
            ),
            _row(
                ("agents", "editable_names"),
                "object",
                NONE,
                "each file name or glob scripts/apply_refactor.py lets an agent "
                "edit inside a protected path, mapped to the reason; empty: no "
                "carve-out",
                accepts=_CARVED_OUT_NAMES,
            ),
            _row(
                ("agents", "max_model_calls"),
                "int",
                0,
                "the approved cap on the model calls one agent --execute run, "
                "or one MCP question, may make; 0 approves none",
                accepts=(_not_negative, "a value >= 0"),
            ),
            _row(
                ("agents", "max_session_model_calls"),
                "int",
                0,
                "the approved cap on the model calls one MCP Q&A server process "
                "may make across all its questions, from start to exit; 0 "
                "approves none, since a total keel chose would be a spend no "
                "owner approved",
                accepts=(_not_negative, "a value >= 0"),
            ),
            _row(
                ("agents", "protected_names"),
                "object",
                NONE,
                "each file name or glob scripts/apply_refactor.py refuses an "
                "agent edit to in any directory, mapped to the reason",
                accepts=_REASONED_NAMES,
            ),
            _row(
                ("agents", "protected_paths"),
                "object",
                NONE,
                "each repo-relative path scripts/apply_refactor.py refuses an "
                "agent edit to, itself and everything under it, mapped to the "
                "reason",
                accepts=_REASONED_PATHS,
            ),
            # 64 MiB: the largest output a tool child writes is a gate run's
            # whole make output (scripts/run_make_target.py --json carries it),
            # far under this; both streams together stay a small share of
            # transports.serve.memory_cap_mb (4096).
            _row(
                ("agents", "tool_max_output_bytes"),
                "int",
                67108864,
                "the bytes an agent's tool child, or the MCP action server's "
                "doer, may write to stdout or to stderr before its session is "
                "ended and the call refused",
                accepts=(
                    _one_to_most_bytes,
                    "a value >= 1 and <= %s" % _MOST_BYTES_TEXT,
                ),
            ),
            # 150 s: a margin for the tool child's start, the gated apply's
            # plan_edits and writes before the gate and its rollback after a
            # red one, including journal, target and recovery fsyncs
            # (scripts/apply_refactor.py, run by an agent's _run), and
            # the gate runner's start and its two tree snapshots. Measured: the
            # start and both snapshots took about 0.3 s on a small tree, and
            # two snapshots of a 200,000-file tree on local disk about 7 s,
            # but both snapshots took up to 65 s at 50,000 listed paths on an
            # NFS home (KEEL-MARGIN-1), past the old 60 s. 150 s covers that
            # even if 65 s was one snapshot: twice it plus 20 s.
            _row(
                ("agents", "tool_gate_margin_seconds"),
                "int",
                150,
                "the seconds agents.tool_timeout_seconds must leave, over "
                "make_targets.gate_timeout_seconds plus twice "
                "make_targets.gate_stop_grace_seconds, for the tool child's "
                "start, the gated apply's plan_edits, writes and rollback, and "
                "the gate runner's start and its two tree snapshots",
                accepts=(
                    _at_least_one_second,
                    "a value >= 1 and <= %s less make_targets.gate_timeout_seconds "
                    "and twice make_targets.gate_stop_grace_seconds of the "
                    "same tree (that sum checked by scripts/resource_limits.py "
                    "tool_limits)" % _MOST_SECONDS_TEXT,
                ),
            ),
            # 15000 s: a tool child that runs a gate must outlast the gate
            # runner's timed-out run, its limit and its grace spent twice
            # (make_targets, 14400 + 2 * 15 s), plus the margin above. Ended
            # sooner, the runner's watcher sends make's session SIGKILL at
            # once: make's SIGTERM grace is cut short, the runner's structured
            # result is lost, and apply_refactor's edit is not rolled back.
            _row(
                ("agents", "tool_timeout_seconds"),
                "int",
                15000,
                "the seconds an agent's tool child, or the MCP action server's "
                "doer, may run before its session is ended and the call "
                "refused; it must be at least make_targets.gate_timeout_seconds "
                "plus twice make_targets.gate_stop_grace_seconds plus "
                "agents.tool_gate_margin_seconds",
                accepts=(
                    _at_least_one_second,
                    "a value >= 1 and <= %s" % _MOST_SECONDS_TEXT,
                ),
            ),
            _row(
                ("canary", "answer_sets"),
                "object",
                {
                    "default": {},
                    "skeleton": {
                        "frontend_stack": "none",
                        "shell": False,
                        "showcase": False,
                        "transports": ["grpc"],
                    },
                },
                "the copier answer sets the canary renders, each name mapped "
                "to its answers over copier.yml's defaults",
            ),
            _row(
                ("canary", "scratch_root"),
                "nonempty_str",
                ".canary",
                "where the canary renders its projects: relative to the "
                "checkout, git-ignored, or an absolute path off the system "
                "temporary directory",
                env="KEEL_CANARY_SCRATCH",
                accepts=(_no_parent_part, "a path with no `..` part"),
            ),
            _row(
                ("canary", "step_timeout_minutes"),
                "int",
                90,
                "the minutes one canary step may run before it is killed and failed",
                accepts=(_at_least_one, "a value >= 1"),
            ),
            _row(
                ("canary", "workers"),
                "int",
                1,
                "how many canary projects render and verify at once",
                accepts=(_at_least_one, "a value >= 1"),
            ),
            _row(
                ("child_env",),
                "object",
                NONE,
                "the child-process allowlist scripts/child_env.py validates",
            ),
            _row(
                ("change_comments", "phrases"),
                "list_of_str",
                NONE,
                "the change phrases a comment, and a shipped document's "
                "thought opener, may not start with",
                accepts=(_patterns, "a non-empty list with no blank pattern"),
            ),
            _row(
                ("packaged_child_env", "path"),
                "str",
                "",
                "the directory, relative to the checkout and inside an "
                "import_layers.search_roots entry, where scripts/child_env_copy.py "
                "writes the copy of the child-environment helper the product's own "
                "code imports; empty: none declared",
            ),
            _row(
                ("child_env", "login_name_schemes"),
                "list_of_str",
                [],
                "URL schemes whose password-less user part is a login name; "
                "empty: every user part counts as a credential",
            ),
            _row(
                ("corpus", "served_visibilities"),
                "list_of_str",
                ["public", "internal"],
                "the visibility levels a reader the project serves may show a "
                "corpus node at: the showcase API, its llms text, the static "
                "export, the wiki navigator, the practice refactor agent and "
                "scripts/query_corpus.py; a node at any other level is absent "
                "from them",
                accepts=(
                    _visibility_members,
                    "members of %s, each once" % ", ".join(VISIBILITY_ORDER),
                ),
            ),
            _row(
                ("ci_pipeline",),
                "object",
                NONE,
                "the pipeline and adapter policy tests/ci_adapters.py validates",
            ),
            _row(
                ("config_reads", "allowed"),
                "object",
                NONE,
                "each file that still reads a config file or a declared "
                "variable directly, mapped to the reason",
            ),
            _row(
                ("pattern_allowlist", "allowed"),
                "object",
                NONE,
                "files permitted to reference re, each with a reason and exact sites count",
                accepts=(
                    _counted_env_sites,
                    "repo paths mapped to {reason: non-blank string, sites: positive integer}",
                ),
            ),
            _row(
                ("config_reads", "generic"),
                "object",
                {},
                "each file that reads the environment through a name or a mapping "
                "no variable name can be read from, mapped to reason and sites",
                accepts=(
                    _counted_env_sites,
                    "repo paths mapped to {reason: non-blank string, sites: positive integer}",
                ),
            ),
            _row(
                ("config_reads", "roots"),
                "list_of_str",
                NONE,
                "the code roots the config-reads gate test walks",
            ),
            _row(
                ("config_reads", "test_helpers_root"),
                "repo_path",
                NONE,
                "the directory whose direct Python helpers the config-reads "
                "gate walks, except conftest.py and test_*.py",
            ),
            _row(
                ("e2e",),
                "object",
                NONE,
                "the end-to-end policy tests/live_server.py validates",
            ),
            _row(
                ("e2e", "apps"),
                "object",
                {},
                "the HTTP apps beyond a transport's own that the end-to-end gate "
                "derives endpoints for, by name",
            ),
            _row(
                ("import_layers",),
                "object",
                NONE,
                "the import policy tests/source_tree.py validates",
            ),
            _row(
                ("import_layers", "search_roots"),
                "list_of_str",
                ["", "src/", "scripts/"],
                "the ordered import search directories used to verify child helpers",
            ),
            _row(
                ("import_layers", "may_end_the_process"),
                "object",
                {},
                "imported modules allowed to end the process, mapped to reasons",
            ),
            _row(
                ("tests", "full_gate_options"),
                "object",
                NONE,
                "the full-gate flag/value allowlist tests/selection_guard.py validates",
            ),
            _row(
                ("make_targets",),
                "object",
                NONE,
                "the make-target policy scripts/check_structure.py validates",
            ),
            _row(
                ("doc_drift", "check_name_guide"),
                "repo_path",
                NONE,
                "the guide whose check-name sentence is held to the citation scan",
            ),
            _row(
                ("doc_drift", "gate_target"),
                "nonempty_str",
                NONE,
                "the make target whose scripts the exit-code table lists",
            ),
            _row(
                ("doc_drift", "forbidden_phrases"),
                "object",
                NONE,
                "the regular expressions, each mapped to its reason, that a "
                "shipped document's prose may not match: the gate "
                "tests/integration/test_doc_drift.py refuses a match",
                accepts=(_is_nonempty_map, "a non-empty map from regex to reason"),
            ),
            _row(
                ("doc_drift", "history_paths"),
                "list_of_str",
                NONE,
                "the path prefixes whose Markdown is history, not a shipped document",
                accepts=(_patterns, "a non-empty list with no blank pattern"),
            ),
            _row(
                ("doc_drift", "limits_guide"),
                "repo_path",
                NONE,
                "the guide that holds the generated exit-code table",
            ),
            _row(
                ("evals", "case_schema"),
                "repo_path",
                NONE,
                "the JSON schema every eval case follows",
            ),
            _row(
                ("evals", "dataset_dir"),
                "repo_path",
                NONE,
                "the directory of eval datasets",
            ),
            _row(
                ("evals", "live", "max_calls"),
                "int",
                NONE,
                "the approved cap on live model calls; 0 approves none",
                accepts=(_not_negative, "a value >= 0"),
            ),
            _row(
                ("evals", "live", "model"),
                "nonempty_str_or_null",
                NONE,
                "the model a live eval calls; null refuses make eval-live",
            ),
            _row(
                ("evals", "live", "model_options"),
                "object",
                NONE,
                "options handed to the live model adapter",
            ),
            _row(
                ("evals", "report_dir"),
                "repo_path",
                NONE,
                "where an eval run writes its report",
            ),
            _row(
                ("evals", "report_schema"),
                "repo_path",
                NONE,
                "the JSON schema an eval report follows",
            ),
            _row(
                ("dependency_audit", "accepted"),
                "object",
                {},
                "each frontend app's accepted dependency advisories, each with "
                "the package, the reason and the day it must be reviewed by; "
                "scripts/audit_dependencies.py fails a row past that day or one "
                "whose advisory the audit no longer reports",
                accepts=_ACCEPTED_RISKS,
            ),
            _row(
                ("dependency_audit", "fail_at"),
                "nonempty_str",
                "high",
                "the weakest severity scripts/audit_dependencies.py fails when "
                "no accepted row covers the finding; a weaker one is listed",
                accepts=(_is_severity, "one of " + ", ".join(AUDIT_SEVERITIES)),
            ),
            _row(
                ("dependency_audit", "max_review_days"),
                "int",
                90,
                "the most days after the run's date an accepted row's review_by "
                "may be; scripts/audit_dependencies.py fails a row set further "
                "out, so an acceptance is renewed, not parked",
                accepts=(_at_least_one, "a value >= 1"),
            ),
            _row(
                ("dependency_audit", "max_shown_chars"),
                "int",
                500,
                "the most characters of npm's diagnostic one "
                "scripts/audit_dependencies.py line shows; a longer one is cut "
                "before it is redacted, and the cut is marked",
                accepts=(_at_least_one, "a value >= 1"),
            ),
            _row(
                ("dependency_audit", "timeout_seconds"),
                "int",
                120,
                "the seconds one app's `npm audit --json` may run before "
                "scripts/audit_dependencies.py ends it",
                accepts=(_at_least_one_second, "1 <= value <= " + _MOST_SECONDS_TEXT),
            ),
            _row(
                ("evals", "spend_basis"),
                "object",
                {"*": "unknown"},
                "the adapter's eval spend basis; no amount is inferred from it",
                accepts=(
                    lambda value: (
                        all(
                            name.strip() and basis in ("billed", "notional", "unknown")
                            for name, basis in value.items()
                        )
                        and ("*" not in value or value["*"] == "unknown")
                    ),
                    "adapter names mapped to billed, notional or unknown; "
                    "the optional * fallback must be unknown",
                ),
            ),
            _row(
                ("evals", "threshold"),
                "number",
                NONE,
                "the pass fraction a suite needs",
                accepts=(_in_unit_interval, "0 < value <= 1"),
            ),
            _row(
                ("expiring_tier", "baseline"),
                "repo_path",
                NONE,
                "the file of a generated project's recorded findings, each of "
                "which warns until expiring_tier.expires; scripts/"
                "record_gate_baseline.py writes it",
            ),
            _row(
                ("defence_record", "no_documents"),
                "nonempty_str_or_null",
                None,
                "the reason this project has no design or spec documents; "
                "null when any exist; test_defence_record_gate judges liveness",
            ),
            _row(
                ("defence_record", "exempt"),
                "object",
                {},
                "documents that predate the defence record rule, mapped to reasons; "
                "test_defence_record_gate refuses stale entries",
                accepts=(
                    _any_reasoned_paths,
                    "repo-relative document paths to nonempty reasons",
                ),
            ),
            _row(
                ("expiring_tier", "expires"),
                "nonempty_str",
                NONE,
                "the day a generated project's recorded findings turn red, no "
                "later than scripts/expiring_tier_data.py CEILING",
                accepts=(is_iso_date, "a calendar date written YYYY-MM-DD"),
            ),
            _row(
                ("install_sources", "browser_download_host"),
                "nonempty_str_or_null",
                None,
                "the host `make fe-browsers` downloads the journey's browser "
                "from, as PLAYWRIGHT_DOWNLOAD_HOST; null: the runner's own",
                accepts=_MIRROR_URL,
            ),
            _row(
                ("install_sources", "npm_registry"),
                "nonempty_str_or_null",
                None,
                "the registry `make fe-install` passes npm as --registry; "
                "null: npm's own configuration",
                accepts=_MIRROR_URL,
            ),
            _row(
                ("install_sources", "python_index"),
                "nonempty_str_or_null",
                None,
                "the package index CI's pip install and check-venv's fix "
                "command pass pip as --index-url; null: pip's own configuration",
                accepts=_MIRROR_URL,
            ),
            _row(
                ("evidence",),
                "object",
                NONE,
                "where make verify writes its evidence record",
            ),
            _row(
                ("evidence", "dir"),
                "repo_path",
                NONE,
                "the git-ignored directory of gate evidence records",
            ),
            _row(
                ("evidence", "run_date"),
                "object_or_null",
                None,
                "the one-date channel of a gate run; null: off, every check "
                "reads the clock",
            ),
            _row(
                ("evidence", "schema"),
                "repo_path",
                NONE,
                "the JSON schema a gate evidence record follows",
            ),
            _row(
                ("tool_spec",),
                "object",
                NONE,
                "the tool spec's own format, whose owner file check_F reads",
            ),
            _row(
                ("tool_spec", "schema"),
                "repo_path",
                NONE,
                "the JSON schema that owns a tool spec's own frontmatter keys "
                "and its tool_effect vocabulary",
            ),
            _row(
                ("format_owners",),
                "object",
                NONE,
                "which owner file holds each format's definition, or why a "
                "format has none yet",
            ),
            _row(
                ("format_owners", "owners"),
                "object",
                NONE,
                "each format with an owner file, mapped to the dotted config "
                "key that holds the file's path",
            ),
            _row(
                ("format_owners", "reasons"),
                "object",
                NONE,
                "each format with no owner file yet, mapped to the reason and "
                "where its definition lives now",
            ),
            _row(
                ("module_header",),
                "object",
                NONE,
                "the module header's own format, whose owner file check_O and "
                "check_V read",
            ),
            _row(
                ("module_header", "schema"),
                "repo_path",
                NONE,
                "the JSON schema that owns a module header's keys and its "
                "effect and rerun words",
            ),
            _row(
                ("make_targets", "pattern_rule_exempt"),
                "object",
                {},
                "pattern rules excused from effect judgement: makefile:target maps to a nonblank reason and positive pinned count; stale counts are refused",
            ),
            _row(
                ("make_targets", "effect_proof_timeout_seconds"),
                "int",
                1800,
                "the seconds the effect proof lets a [local] target run when "
                "effect_proof_timeouts does not name it",
                accepts=(
                    _at_least_one_second,
                    "a value >= 1 and <= %s" % _MOST_SECONDS_TEXT,
                ),
            ),
            _row(
                ("make_targets", "effect_proof_timeouts"),
                "object",
                {},
                "each [local] target's own effect proof bound in seconds; "
                "empty uses effect_proof_timeout_seconds for every target",
                accepts=(
                    _seconds_by_target,
                    "each entry a nonblank target name mapped to integer seconds "
                    "from 1 to %s" % _MOST_SECONDS_TEXT,
                ),
            ),
            # 4 h: a full `make verify` took 3 h 12 min (11 520 s) on the
            # slowest host keel runs on (2026-10); 4 h leaves a quarter more,
            # so a slow run that is progressing is not ended as a hang.
            _row(
                ("make_targets", "gate_timeout_seconds"),
                "int",
                14400,
                "the seconds scripts/run_make_target.py lets make run before it "
                "ends make's session, every process in it whatever its group "
                "(one that left the session with setsid is not signalled); its "
                "--timeout overrides it",
                accepts=(_gate_timeout, "a value from 1 to %d" % _GATE_TIMEOUT_MAX),
            ),
            # 15 s: on SIGTERM a test's handler stops the uvicorn server it
            # started, outside make's session, with SIGTERM and then SIGKILL
            # after e2e.server.stop_timeout_s (10 s); this grace must outlast
            # that, or the runner's SIGKILL ends pytest first and the server is
            # left running (tests/unit/scripts/test_run_make_target.py holds the
            # two apart). SIGTERM's default action ends pytest, copier and make
            # at once, so only a handler that cleans up uses the grace.
            _row(
                ("make_targets", "gate_stop_grace_seconds"),
                "int",
                15,
                "the seconds scripts/run_make_target.py waits after SIGTERM for "
                "make's session to exit before it sends SIGKILL",
                accepts=(_gate_grace, "a value from 1 to %d" % _GATE_GRACE_MAX),
            ),
            _row(
                ("models", "max_reply_bytes"),
                "int",
                8388608,
                "the bytes one model reply may hold, an HTTP body or a model "
                "child's output stream, before the adapter refuses it unread",
                accepts=(
                    _one_to_most_bytes,
                    "a value >= 1 and <= %s" % _MOST_BYTES_TEXT,
                ),
            ),
            _row(
                ("models", "options"),
                "object",
                {},
                "the server and model each adapter is built with when its caller "
                "names none, each adapter name mapped to {base_url, model}; an "
                "adapter or option absent here keeps the adapter's own default",
                accepts=(
                    _options_by_adapter,
                    "each adapter name mapped to an object holding only "
                    "`base_url` and `model`, each a non-blank string",
                ),
            ),
            _row(
                ("models", "timeout_seconds"),
                "object",
                {"claude-code-headless": 600, "openai-compatible": 60},
                "the seconds one call of each model adapter may take, counted "
                "from the call's start, before it is ended and refused, each "
                "adapter name mapped to its limit; an adapter that calls out and "
                "is absent here is refused",
                accepts=(
                    _seconds_by_adapter,
                    "at least one entry, each an adapter name mapped to a number "
                    "of seconds > 0 and <= %s" % _MOST_SECONDS_TEXT,
                ),
            ),
            _row(
                ("practices", "profiles"),
                "object",
                {},
                "which domain practice profiles are on; empty: none",
                accepts=(
                    lambda value: all(
                        name.startswith("_") or type(flag) is bool
                        for name, flag in value.items()
                    ),
                    "profile names mapped to boolean flags",
                ),
            ),
            _row(
                ("runtimes", "max_steps"),
                "int",
                10000,
                "the Plan-step visits per run on both engines; the next visit "
                "raises RuntimeError naming the plan, cap and runtimes.max_steps",
                accepts=(_at_least_one, "a value >= 1"),
            ),
            _row(
                ("secrets", "dotenv_files"),
                "list_of_str",
                [".env", ".env.*"],
                "the basename patterns of the KEY=VALUE files the committed-"
                "secrets gate judges",
                accepts=(_patterns, "a non-empty list with no blank pattern"),
            ),
            _row(
                ("secrets", "json_files"),
                "list_of_str",
                ["*.json"],
                "the basename patterns of the JSON files the committed-secrets "
                "gate judges",
                accepts=(_patterns, "a non-empty list with no blank pattern"),
            ),
            _row(
                ("secrets", "scanner", "exclusions"),
                "object",
                {},
                "the scanner findings excused, each exact repo-relative path "
                "mapped to {rule id: reason}; empty: none is excused",
                accepts=(
                    _exclusions,
                    "an object mapping an exact repo-relative path (no glob, no "
                    "`..`, not absolute) to a non-empty object of rule id to a "
                    "non-empty reason",
                ),
            ),
            _row(
                ("secrets", "scanner", "history_log_opts"),
                "list_of_str",
                ["--all"],
                "the git log options the history scan passes the scanner",
                accepts=(
                    _log_options,
                    "a non-empty list of whitespace-free tokens: --all, --branches, "
                    "--tags, --remotes, --first-parent, --no-merges, "
                    "--max-count=<digits>, -n<digits>, --since=<value>, "
                    "--until=<value>, --author=<value>, --committer=<value>, "
                    "or a ref or ref..ref range not starting with '-' "
                    "(digits are ASCII; values are non-empty)",
                ),
            ),
            _row(
                ("secrets", "scanner", "download_max_bytes"),
                "int",
                104857600,
                "the most bytes `make secrets-install` reads of a release archive "
                "before it refuses it",
                accepts=(_at_least_one, "a whole number, 1 or more"),
            ),
            _row(
                ("secrets", "scanner", "download_timeout_seconds"),
                "int",
                60,
                "how long `make secrets-install` waits on the release server "
                "before it gives up",
                accepts=(_at_least_one, "a whole number, 1 or more"),
            ),
            _row(
                ("secrets", "scanner", "install_root"),
                "nonempty_str",
                NONE,
                "the per-user directory, outside the checkout, `make "
                "secrets-install` installs the scanner under",
                accepts=(_user_path, "an absolute path or one under `~/`, no `..`"),
            ),
            _row(
                ("secrets", "scanner", "leak_exit_code"),
                "int",
                77,
                "the status the scanner is told to exit with when it finds a "
                "candidate secret",
                accepts=(_scanner_exit_code, "a value from 3 to 125"),
            ),
            _row(
                ("secrets", "scanner", "name"),
                "nonempty_str",
                "gitleaks",
                "the secret scanner's program name, the release archive member "
                "the installer takes and the record names; scripts/scan_secrets.py "
                "adapts gitleaks only and refuses any other name",
                accepts=_ONE_PATH_PART,
            ),
            _row(
                ("secrets", "scanner", "record_file"),
                "repo_path",
                ".secret-scan/scanner.json",
                "where `make secrets-install` records the scanner's path, rev and "
                "digest; git must ignore it",
            ),
            _row(
                ("secrets", "scanner", "refused_files"),
                "list_of_str",
                [".gitleaks.toml", ".gitleaksignore"],
                "the basenames of the scanner's own config and ignore files, "
                "which a scan refuses to run beside",
                accepts=(_basenames, "a non-empty list of bare file names"),
            ),
            _row(
                ("secrets", "scanner", "release_assets"),
                "object",
                NONE,
                "the scanner's release archive for each platform, its file name "
                "and sha256",
                accepts=(
                    _release_assets,
                    "a non-empty object mapping a lowercase `<system>-<machine>` "
                    "to {file: a bare .tar.gz name, sha256: 64 lowercase hex}",
                ),
            ),
            _row(
                ("secrets", "scanner", "release_url"),
                "nonempty_str",
                NONE,
                "the one URL an asset's file name is joined to; a mirror repoints it",
                accepts=(
                    _release_url,
                    "an https URL with a host, or a file:/// URL, with no user "
                    "part, query or fragment",
                ),
            ),
            _row(
                ("secrets", "scanner", "rev"),
                "nonempty_str",
                "v8.30.1",
                "the scanner release `make secrets-install` installs and the "
                "record must name",
                accepts=_ONE_PATH_PART,
            ),
            _row(
                ("layers", "frontend", "stack"),
                "str_or_null",
                None,
                "the selected frontend stack, or null when no frontend is declared",
            ),
            _row(
                ("layers", "frontend", "root"),
                "str",
                "src/frontend",
                "the project-relative directory holding frontend stacks",
            ),
            _row(
                ("layers", "frontend", "journey", "browser_executable"),
                "str_or_null",
                None,
                "the journey browser executable override, or null for the runner's cache",
            ),
            _row(
                ("layers", "frontend", "browser_probe", "timeout_seconds"),
                "int",
                10,
                "the seconds preflight waits for the journey browser registry probe",
                accepts=(_at_least_one_second, "1 <= value <= " + _MOST_SECONDS_TEXT),
            ),
            _row(
                ("layers", "frontend", "browser_probe", "stderr_max_chars"),
                "int",
                240,
                "the maximum characters preflight shows from a browser probe stderr line",
                accepts=(_at_least_one, "a value >= 1"),
            ),
            _row(
                ("layers", "backend", "python"),
                "nonempty_str",
                NONE,
                "the Python version specifier the backend supports, whose first "
                "clause's lower bound is the oldest interpreter that must parse "
                "the project's own files",
            ),
            _row(
                ("structure", "excluded_trees"),
                "object",
                {},
                "each checkout-relative git-ignored directory, such as a vendored "
                "checkout or a build output under a code home, that every walk of "
                "the source tree leaves out, mapped to the reason; check_H refuses "
                "an entry git tracks or does not ignore, or whose shape is wrong, "
                "and a refused entry is left out of nothing",
            ),
            _row(
                ("shell", "enabled"),
                "bool",
                default=True,
                meaning="whether scripts/shell_gate.py judges the project's shell scripts; "
                "the copier question `shell` sets it, and false makes every shell "
                "target say so and run no tool",
            ),
            _row(
                ("shell", "excluded_paths"),
                "object",
                {},
                "each repo-relative path, itself and everything under it, that "
                "scripts/shell_gate.py never judges (a vendored script), mapped "
                "to the reason; an entry that covers no file is refused",
                accepts=_ANY_REASONED_PATHS,
            ),
            _row(
                ("shell", "formatter"),
                "nonempty_str",
                "shfmt",
                "the shell formatter scripts/shell_gate.py runs for `make fmt-sh` "
                "and `make fmt-check-sh`, by adapter name; a name it has no "
                "adapter for is refused",
            ),
            _row(
                ("shell", "linter"),
                "nonempty_str",
                "shellcheck",
                "the shell linter scripts/shell_gate.py runs for `make lint-sh`, "
                "by adapter name; a name it has no adapter for is refused",
            ),
            _row(
                ("shell", "no_scripts"),
                "nonempty_str_or_null",
                None,
                "the reason the project has no shell script and no shell test; "
                "null: zero shell files is NOTHING_JUDGED, and a reason left in "
                "place once a shell file exists is refused",
            ),
            _row(
                ("shell", "script_suffixes"),
                "list_of_str",
                [".sh", ".bash"],
                "the file-name suffixes that make a file a shell script",
                accepts=(
                    _suffixes,
                    "a non-empty list of suffixes, each a dot and at least one "
                    "more character, with no whitespace or `/`",
                ),
            ),
            _row(
                ("shell", "shebang_shells"),
                "list_of_str",
                ["sh", "bash"],
                "the interpreter names whose shebang makes a file with no "
                "script suffix a shell script",
                accepts=(
                    _program_names,
                    "a non-empty list of bare program names, with no whitespace "
                    "or path separator",
                ),
            ),
            _row(
                ("shell", "test_runner"),
                "nonempty_str",
                "bats",
                "the shell test runner scripts/shell_gate.py runs for `make "
                "test-sh`, by adapter name; a name it has no adapter for is "
                "refused",
            ),
            _row(
                ("shell", "test_suffixes"),
                "list_of_str",
                [".bats"],
                "the file-name suffixes that make a file a shell test, which "
                "`make test-sh` runs and the lint and format modes do not judge",
                accepts=(
                    _suffixes,
                    "a non-empty list of suffixes, each a dot and at least one "
                    "more character, with no whitespace or `/`",
                ),
            ),
            _row(
                ("test_quality", "assertions", "consumers"),
                "object",
                {
                    "all": "only",
                    "any": "only",
                    "dict": "only",
                    "frozenset": "only",
                    "list": "only",
                    "max": "only",
                    "min": "only",
                    "next": "first",
                    "set": "only",
                    "sorted": "only",
                    "sum": "only",
                    "tuple": "only",
                },
                "bare callees that consume a generator argument in the named "
                "position, unless rebound; empty: no call consumes one",
                accepts=(
                    lambda value: all(
                        isinstance(name, str)
                        and name.isidentifier()
                        and not keyword.iskeyword(name)
                        and position in ("only", "first")
                        for name, position in value.items()
                    ),
                    "bare identifiers mapped to only or first",
                ),
            ),
            _row(
                ("test_quality", "assertions", "exempt"),
                "object",
                {},
                "the tests the assertion-quality gate lets through, each with "
                "the reason it has no result to assert; empty: none",
                accepts=_REASONED_TESTS,
            ),
            _row(
                ("test_quality", "assertions", "helper_depth"),
                "int",
                # Keel's own findings are the same at depths 1, 2, 3 and 6
                # (measured); 3 leaves room for a helper behind a helper.
                3,
                "how many calls below a test the assertion-quality gate "
                "follows to find an assertion in a helper",
                accepts=(_at_least_one, "a value >= 1"),
            ),
            _row(
                ("test_quality", "assertions", "roots"),
                "list_of_str",
                ["tests"],
                "the directories whose test functions the assertion-quality "
                "gate reads, and whose modules may hold a helper that asserts",
                accepts=(
                    _relative_dirs,
                    "a non-empty list of relative POSIX directories",
                ),
            ),
            _row(
                ("test_quality", "realness", "exempt"),
                "object",
                {},
                "the tests the realness gate lets through though they replace "
                "a dependency with a mock, each with the reason; empty: none",
                accepts=_REASONED_TESTS,
            ),
            _row(
                ("test_quality", "realness", "roots"),
                "list_of_str",
                ["tests/e2e"],
                "the directories whose test functions the realness gate reads "
                "and fails when one replaces a dependency with a mock",
                accepts=(
                    _relative_dirs,
                    "a non-empty list of relative POSIX directories",
                ),
            ),
            _row(
                ("tests", "cache_dir"),
                "nonempty_str",
                ".pytest_cache",
                "the checkout-relative, git-ignored pytest cache used only by "
                "make test-changed and left out of every walk; check_H refuses "
                "an escaping path, the checkout itself or a link to it, and a "
                "directory git tracks a file in or does not ignore",
            ),
            _row(
                ("tests", "cache_max_entries"),
                "int",
                # The fullest cache measured holds 51 entries, one per copier.yml
                # `_exclude` entry; 256 leaves room for the list to grow.
                256,
                "the most entries a cache built by tests/bounded_cache.py holds; "
                "past it the least recently used entry is dropped",
                accepts=(_at_least_one, "a value >= 1"),
            ),
            _row(
                ("tests", "child_timeout_seconds"),
                "int",
                NONE,
                "the seconds a test of the shipped harness lets a child process "
                "run before it kills it and fails",
                accepts=(
                    _at_least_one_second,
                    "a value >= 1 and <= %s" % _MOST_SECONDS_TEXT,
                ),
            ),
            _row(
                ("tests", "isolation", "exempt"),
                "object",
                {},
                "per axis, the tests that may reach outside their tier on it, "
                "each with its reason; empty: none may",
            ),
            _row(
                ("tests", "isolation", "stores"),
                "list_of_str",
                [],
                "the live stores a test reaches only through the store_copy "
                "fixture; empty: none is listed",
            ),
            _row(
                ("tests", "isolation", "tiers"),
                "object",
                NONE,
                "what a test of each tier marker may reach on the network, "
                "writes and stores axes",
            ),
            _row(
                ("tests", "root_config", "excused"),
                "object",
                {},
                "per scope tests/root_config_cli.py cannot follow, its reason "
                "and exact call count; empty: every such call is refused",
                accepts=(
                    _root_config_excuses,
                    "scope entries with a non-blank reason and positive integer sites count",
                ),
            ),
            _row(
                ("tests", "ship_set"),
                "list_of_str",
                [],
                "the repository-relative renderer test modules test-ship runs "
                "before full verify; empty means no ship set is declared",
                accepts=(
                    _ship_set_paths,
                    "relative test_*.py module paths without whitespace or globs",
                ),
            ),
            _row(
                ("agents", "doc_style_guide"),
                "repo_path",
                "docs/guides/doc-style.md",
                "the doc reviewer's style guide, confined to this repository",
            ),
            _row(
                ("agent_surface", "schema"),
                "repo_path",
                "config/agent_surface/aad-v1.0.schema.json",
                "the generated AAD descriptor JSON Schema owner file",
            ),
            _row(
                ("traceability",),
                "object",
                NONE,
                "the requirement traceability policy, required by load_policy",
            ),
            _row(
                ("traceability", "id_prefixes"),
                "list_of_object",
                NONE,
                "requirement traceability id prefixes; load_policy judges its contents",
            ),
            _row(
                ("traceability", "specs_root"),
                "repo_path",
                NONE,
                "requirement traceability specs root; load_policy judges its contents",
            ),
            _row(
                ("traceability", "tests_root"),
                "repo_path",
                NONE,
                "requirement traceability tests root; load_policy judges its contents",
            ),
            _row(
                ("traceability", "marker"),
                "nonempty_str",
                NONE,
                "requirement traceability marker; load_policy judges its contents",
            ),
            _row(
                ("traceability", "gaps"),
                "object",
                NONE,
                "requirement traceability gaps; load_policy judges its contents",
            ),
            _row(
                ("traceability", "no_requirements"),
                "nonempty_str_or_null",
                NONE,
                "requirement traceability no requirements; load_policy judges its contents",
            ),
            _row(
                ("traceability", "matrix_path"),
                "repo_path",
                NONE,
                "requirement traceability matrix path; load_policy judges its contents",
            ),
            _row(
                ("traceability", "matrix_schema"),
                "repo_path",
                NONE,
                "requirement traceability matrix schema; load_policy judges its contents",
            ),
            _row(
                ("traceability", "statuses"),
                "list_of_str",
                NONE,
                "the closed list of words a requirement's `- Status:` line may "
                "hold; scripts/traceability.py load_policy judges its contents",
            ),
            _row(
                ("traceability", "ears_patterns"),
                "list_of_object",
                NONE,
                "the EARS sentence patterns, one object per row with pattern, "
                "opener and separator; scripts/traceability.py load_policy "
                "judges each row",
            ),
            _row(
                ("traceability", "ears_modal"),
                "nonempty_str",
                NONE,
                "the word every EARS sentence puts between its system and its "
                "response; scripts/traceability.py load_policy judges it",
            ),
            _row(
                ("tests", "scratch_root"),
                "nonempty_str",
                NONE,
                "where test scratch lives: an absolute path, `~` allowed, "
                "outside the system temporary directory and the checkout",
                env="KEEL_TEST_SCRATCH",
                accepts=(_no_parent_part, "a path with no `..` part"),
            ),
            _row(
                ("tests", "memory_scratch_root"),
                "nonempty_str_or_null",
                None,
                "where test scratch lives when memory can hold it: an absolute "
                "path in a memory-backed directory, `-<uid>` appended; null "
                "leaves tests.scratch_root",
                accepts=(_no_parent_part, "a path with no `..` part"),
            ),
            _row(
                ("tests", "memory_scratch_min_free_mb"),
                "int",
                NONE,
                "the mebibytes (MiB) the memory root's file system must have free "
                "for a session to choose it",
                accepts=(_not_negative, "a value >= 0"),
            ),
            _row(
                ("tests", "durations"),
                "int",
                10,
                "how many slowest test durations `make test` reports; "
                "0 is refused because pytest uses it to report every duration",
                accepts=(_at_least_one, "a value >= 1"),
            ),
            _row(
                ("tests", "workers"),
                "int",
                0,
                "how many pytest-xdist workers `make test` and `make test-ship` start "
                "(`-n auto --dist worksteal`); "
                "0 runs the suite in one process",
                accepts=(_not_negative, "a value >= 0"),
            ),
            _row(
                ("toolchain", "node_major"),
                "int",
                24,
                "the Node.js major version CI installs and `make fe-install` accepts",
                accepts=(_at_least_one, "a value >= 1"),
            ),
            _row(
                ("toolchain", "python"),
                "nonempty_str",
                "3.11",
                "the Python version CI installs, which must satisfy "
                "layers.backend.python and requires-python",
                accepts=(_dotted_release, "a version written MAJOR.MINOR[.PATCH]"),
            ),
            _row(
                ("toolchain", "runner_images"),
                "list_of_str",
                ["ubuntu-24.04"],
                "the runner images a workflow's runs-on may name",
                accepts=(
                    _pinned_images,
                    "a non-empty list of image names, none blank and none a "
                    "moving `-latest` label",
                ),
            ),
            _row(
                ("transports", "available"),
                "object",
                NONE,
                "the transport names mapped to their directories",
            ),
            _row(
                ("transports", "enabled"),
                "list_of_str",
                NONE,
                "the transports this project serves, each a key of "
                "transports.available",
            ),
            _row(
                ("transports", "extras"),
                "object",
                {},
                "an enabled transport mapped to the pyproject.toml extra that "
                "installs its packages; the gate judges that extra and its "
                "tests fail rather than skip without it",
                accepts=(_extra_map, "transport names mapped to one extra name each"),
            ),
            _row(
                ("venv", "extras"),
                "list_of_str",
                ["dev"],
                "the pyproject.toml extras the gate imports, judged installed "
                "by scripts/check_venv.py before `make verify` runs a goal",
                accepts=(_extra_names, "a non-empty list of one-word extra names"),
            ),
            _row(
                ("transports", "grpc", "host"),
                "nonempty_str",
                "127.0.0.1",
                "the address the gRPC transport's server listens on; it serves "
                "without TLS, so the default is loopback",
                accepts=(
                    _bind_host,
                    "a host name, an IPv4 address or an IPv6 address without brackets",
                ),
            ),
            _row(
                ("transports", "grpc", "port"),
                "int",
                50051,
                "the TCP port the gRPC transport's server listens on",
                accepts=(_port, "a value from 1 to 65535"),
            ),
            # 8 MiB, as models.max_reply_bytes: far past a tool call's
            # arguments, and a small share of transports.serve.memory_cap_mb.
            _row(
                ("transports", "mcp", "max_request_bytes"),
                "int",
                8388608,
                "the bytes one request line to an MCP server may hold before it "
                "is refused as a parse error and dropped unread",
                accepts=(
                    _one_to_most_bytes,
                    "a value >= 1 and <= %s" % _MOST_BYTES_TEXT,
                ),
            ),
            _row(
                ("transports", "rest", "port"),
                "int",
                8000,
                "the TCP port make run-api serves and make run-web proxies to by default",
                accepts=(_port, "a value from 1 to 65535"),
            ),
            _row(
                ("transports", "rest", "cors_origins"),
                "list_of_str",
                [],
                "the origins whose pages a browser lets read the REST API's GET "
                "answers; empty: only the API's own origin",
                accepts=(
                    _cors_origins,
                    "distinct origins as a browser sends them, "
                    "`scheme://host[:port]` with http or https, in lower case, "
                    "with no path, no trailing slash and no default port; or "
                    '["*"] alone, every origin',
                ),
            ),
            _row(
                ("transports", "serve", "memory_cap_mb"),
                "int_or_null",
                4096,
                "the mebibytes (MiB) of address space a REST, MCP or gRPC server "
                "process may hold (RLIMIT_AS); null: no cap",
                accepts=(_null_or_at_least_one, "a value >= 1"),
            ),
            _row(
                ("transports", "serve", "shutdown_grace_seconds"),
                "number",
                10,
                "the seconds a REST or gRPC server gives the calls in flight to "
                "finish after a stop signal before it ends them",
                accepts=(
                    _zero_to_most_seconds,
                    "a value >= 0 and <= %s" % _MOST_SECONDS_TEXT,
                ),
            ),
            _row(
                ("transports", "grpc", "workers"),
                "int",
                8,
                "how many threads the gRPC transport's server answers calls on",
                accepts=(_at_least_one, "a value >= 1"),
            ),
        ),
        key=lambda k: k.path,
    )
)

# Where the config declares a variable that carries a value this process may
# read: (path, shape). `name` is one name, `names` a list of names, `values`
# a map whose values are lists of names, `keys` a map whose keys are names,
# and a `*` segment takes every value of the map it stands in. env() and the
# config-reads gate test both derive the declared set from here.
VARIABLE_SOURCES = (
    (("e2e", "mcp_env"), "keys"),
    (("evidence", "run_date", "env"), "name"),
    (("launcher", "farm", "adapters", "*", "inside_env"), "names"),
    (("make_targets", "gate_vars"), "names"),
    (("make_targets", "unattended_vars"), "names"),
    (("models", "credential_env"), "values"),
)


def _dotted(path: Tuple[str, ...]) -> str:
    return ".".join(path)


def _shown_path(path: Tuple[str, ...]) -> Tuple[str, ...]:
    # A segment can be a key the project wrote (an adapter name under `*`).
    return tuple(shown(part, bare=True) for part in path)


def _json_type(value: object) -> str:
    """The JSON name of *value*'s type, for a message that must not show it."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _canonical(value: object) -> str:
    # sort_keys, so a dict default prints the same bytes in every run.
    check_json_depth(value)
    return json.dumps(value, sort_keys=True)


def check_json_depth(value: object) -> None:
    """Refuse more than JSON_MAX_DEPTH nested containers with RecursionError.

    A scalar has depth zero; an empty object or array has depth one. Walk the
    decoded value iteratively so the rule is independent of Python's parser
    and recursion budget. Callers keep their existing nesting refusal."""
    pending: List[Tuple[object, int]] = [(value, 0)]
    while pending:
        item, depth = pending.pop()
        if isinstance(item, (list, dict)):
            depth += 1
            if depth > JSON_MAX_DEPTH:
                raise RecursionError("JSON nesting exceeds keel's limit")
            children = item.values() if isinstance(item, dict) else item
            pending.extend((child, depth) for child in children)


def _refuse_duplicates(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    seen: Dict[str, Any] = {}
    for key, value in pairs:
        if key in seen:
            raise ValueError(
                "the key %s appears twice in one object, so which value counts "
                "is ambiguous; keep one" % shown(key)
            )
        seen[key] = value
    return seen


def _nonfinite_paths(value: object) -> List[Tuple[str, str]]:
    """Each non-finite float's key path, array indexes attached, and JSON name."""
    paths: List[Tuple[str, str]] = []
    pending: List[Tuple[object, str]] = [(value, "$")]
    while pending:
        item, path = pending.pop()
        if isinstance(item, float) and not math.isfinite(item):
            paths.append((path, json.dumps(item)))
        elif isinstance(item, dict):
            for key, child in reversed(list(item.items())):
                child_path = (
                    path + "." + shown(key, bare=True)
                    if key.isidentifier() or _holds_at(key)
                    else "%s[%s]" % (path, shown(key))
                )
                pending.append((child, child_path))
        elif isinstance(item, list):
            pending.extend(
                (child, "%s[%d]" % (path, index))
                for index, child in reversed(list(enumerate(item)))
            )
    return paths


def _conflict_line(text: str) -> Optional[int]:
    """The first merge-conflict hunk's line in *text* by conflict_guard's
    grammar, or None; raises whatever loading the grammar raises."""
    spec = importlib.util.spec_from_file_location("_keel_conflict_grammar", _GRAMMAR)
    if spec is None or spec.loader is None:
        raise ImportError("no loader for %s" % _GRAMMAR)
    grammar = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(grammar)
    line = grammar.conflict_line(text)
    return None if line is None else int(line)


def _unparsed(relpath: str, text: str, exc: ValueError) -> ConfigUnreadable:
    said = shown(relpath, bare=True)
    unchecked: Optional[str] = None
    try:
        line = _conflict_line(text)
    except Exception as why:  # noqa: BLE001 -- any failure keeps the parse error
        line = None
        unchecked = str(why) or type(why).__name__
    if line is not None:
        return ConfigUnreadable(
            relpath,
            [
                "%s holds a merge-conflict hunk at line %d; resolve it, then "
                "finish the update (%s)" % (said, line, _FINISH_DOC)
            ],
            conflict_line=line,
        )
    suffix = (
        "" if unchecked is None else " (conflict markers not checked: %s)" % (unchecked)
    )
    return ConfigUnreadable(
        relpath,
        ["%s cannot be read as JSON (%s)%s" % (said, exc, suffix)],
        unchecked=unchecked,
    )


def refusal_cause(exc: BaseException) -> Optional[ConfigError]:
    """The loader refusal a caller wrapped, or None for another failure.

    Keep absence distinct so an optional manifest retains its caller's path.
    Only explicit causes count: a handled error in the context is not the
    reason the current operation failed.
    """
    seen = set()
    current = exc  # type: Optional[BaseException]
    while current is not None and id(current) not in seen:
        if isinstance(current, ConfigError):
            return current
        seen.add(id(current))
        current = current.__cause__
    return None


def is_conflict(exc: BaseException) -> bool:
    """True when *exc* is a refused config file that holds a merge-conflict
    hunk: the one refusal the user finishes by resolving the update, so an
    entry point ends it as USAGE, and every other refusal as CONFIG."""
    return isinstance(exc, ConfigUnreadable) and exc.conflict_line is not None


def _os_reason(exc: OSError) -> str:
    """*exc*'s reason without the file name str() appends: the line already
    names the file, and a caller may have configured its path."""
    if exc.errno is None or exc.strerror is None:
        return shown(str(exc), bare=True)
    return "[Errno %d] %s" % (exc.errno, exc.strerror)


def read(root: str, relpath: str = CONFIG_FILE) -> Dict[str, Any]:
    """The parsed object in *root*/*relpath*: a new dict on every call, read
    from disk each time. Raises ConfigAbsent when the file does not exist and
    ConfigUnreadable for any other reason it cannot be used. Every line names
    *relpath* as shown with *bare*, since a caller may have configured it."""
    path = os.path.join(root, relpath)
    said = shown(relpath, bare=True)
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    # `from None`: an OSError's message holds the file's path, and the line
    # already carries its reason; chained, a traceback would print the path
    # the line hides.
    except FileNotFoundError:
        raise ConfigAbsent(relpath, ["%s does not exist" % said]) from None
    except ValueError:
        raise ConfigUnreadable(
            relpath, ["%s cannot be read (invalid path)" % said]
        ) from None
    except OSError as exc:
        raise ConfigUnreadable(
            relpath, ["%s cannot be read (%s)" % (said, _os_reason(exc))]
        ) from None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ConfigUnreadable(relpath, ["%s is not UTF-8 (%s)" % (said, exc)]) from exc
    try:
        loaded = json.loads(
            text,
            object_pairs_hook=_refuse_duplicates,
        )
        check_json_depth(loaded)
    except RecursionError:
        raise ConfigUnreadable(relpath, [_DECODE_DEPTH % said]) from None
    except ValueError as exc:
        raise _unparsed(relpath, text, exc) from exc
    # Inspect after decoding to name the path for constants and overflowing
    # exponents alike; either could disable a deadline or size limit.
    nonfinite = _nonfinite_paths(loaded)
    if nonfinite:
        key_path, spelling = nonfinite[0]
        more = len(nonfinite) - 1
        raise ConfigUnreadable(
            relpath,
            [
                "%s cannot be read as JSON (%s reads as %s, a non-finite number%s; "
                "accepted: finite numbers)"
                % (said, key_path, spelling, ", and %d more" % more if more else "")
            ],
        )
    if not isinstance(loaded, dict):
        raise ConfigUnreadable(
            relpath,
            [
                "%s holds a JSON %s at the top level; it must be an object"
                % (said, _json_type(loaded))
            ],
        )
    return loaded


def rows(*paths: Tuple[str, ...]) -> Tuple[Key, ...]:
    """The declared rows for *paths*, in the order given. Raises KeyError for
    a path KEYS does not declare: a reader of an undeclared key is a defect."""
    table = {k.path: k for k in KEYS}
    out = []
    for path in paths:
        if path not in table:
            raise KeyError(
                "%s is not declared in scripts/config_loader.py KEYS"
                % _dotted(tuple(path))
            )
        out.append(table[path])
    return tuple(out)


def _check_table(keys: Iterable[Key]) -> List[Key]:
    """*keys* sorted by path, or ValueError for a table resolve cannot judge."""
    ordered = sorted(keys, key=lambda k: k.path)
    files = set()
    for i, key in enumerate(ordered):
        if key.type not in TYPES:
            raise ValueError(
                "%s has type %r, not one of %s"
                % (_dotted(key.path), key.type, ", ".join(sorted(TYPES)))
            )
        if i and ordered[i - 1].path == key.path:
            raise ValueError("%s is declared twice" % _dotted(key.path))
        if key.file is not None:
            files.add(key.file)
    if len(files) > 1:
        raise ValueError(
            "resolve takes the rows of one file, not %s" % ", ".join(sorted(files))
        )
    return ordered


def _lookup(loaded: Mapping[str, Any], path: Tuple[str, ...]) -> Tuple[object, int]:
    """(value or NONE, depth): NONE with depth -1 when unset, NONE with the
    depth of the first segment whose parent is not an object otherwise."""
    node: Any = loaded
    for depth, part in enumerate(path):
        if not isinstance(node, dict):
            return NONE, depth
        if part not in node:
            return NONE, -1
        node = node[part]
    return node, -1


def _holds_at(value: object) -> bool:
    """True when *value*, or any string inside it at any depth, an object's
    key names included, holds an `@`."""
    # A user part may be a credential under any key name, and parsers disagree
    # on where one starts (urllib sees none in `https:/u:tok@h`, Node and
    # browsers see user u and password tok), so any `@` in a refused string
    # hides it. That also hides a harmless `a@b.com`: a refusal that names the
    # key without its value costs a look at the file, a printed token costs a
    # rotation. A list or object is walked, its keys too, because a member
    # the line names is printed whole; iteratively, so no nesting json.loads
    # accepts can make the check itself fail.
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            if "@" in item:
                return True
        elif isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, dict):
            stack.extend(item)
            stack.extend(item.values())
    return False


_HIDDEN_AT = "<hidden: it holds an @>"
_HIDDEN_DEPTH = "<hidden: nested too deep to show>"
# A regex because the set is closed character ranges, not a grammar: C0, DEL and
# C1 move a terminal's cursor, and U+2028/U+2029 break a line in most viewers.
_DISPLAY_CONTROLS = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")


def shown(value: object, *, bare: bool = False) -> str:
    """The form a message shows configured *value* in: `<hidden: it holds an
    @>` when it holds an `@` anywhere inside (_holds_at), else its canonical
    JSON, or with *bare* a string with controls and line separators escaped
    (a segment of a dotted key path). Every message a project module builds
    from configured text, a value, a list member, an entry or key name, passes that text through
    here, so one rule decides what a refusal may show. Nesting past
    JSON_MAX_DEPTH or RecursionError from canonical JSON returns
    `<hidden: nested too deep to show>` instead."""
    if _holds_at(value):
        return _HIDDEN_AT
    if bare and isinstance(value, str):
        # Keep messages on one line without altering printable path characters.
        return _DISPLAY_CONTROLS.sub(lambda match: repr(match.group(0))[1:-1], value)
    try:
        return _canonical(value)
    except RecursionError:  # noqa: DROP001 -- the marker reports the rendering limit
        return _HIDDEN_DEPTH


def quoted(value: object) -> str:
    """Configured *value* in the place a `%r` would put it: exactly what `%r`
    prints when no `@` sits anywhere inside it, else the hidden form, in
    single quotes for a string. Nesting past JSON_MAX_DEPTH or RecursionError
    from repr uses
    `<hidden: nested too deep to show>`, also quoted for a string."""
    # repr, not a rebuilt form: its escapes keep a refusal on one line and
    # keep a value from sending a terminal escape, and a value of the wrong
    # type reads as that type.
    hidden = _HIDDEN_AT
    if not _holds_at(value):
        try:
            check_json_depth(value)
            return repr(value)
        except RecursionError:  # noqa: DROP001 -- the marker reports the rendering limit
            hidden = _HIDDEN_DEPTH
    if isinstance(value, str):
        return "'%s'" % hidden
    return hidden


def joined(values: Iterable[object]) -> str:
    """Configured *values*, such as paths, each through shown with *bare* and
    joined with `, ` for one line, so only an item holding an `@` is hidden."""
    return ", ".join(shown(v, bare=True) for v in values)


def listed(values: Iterable[object]) -> str:
    """Configured *values* shown as a list, each member through quoted, so
    only a member holding an `@` is hidden and its neighbours show."""
    return "[%s]" % ", ".join(quoted(v) for v in values)


_LIST_TYPES = ("list_of_str", "list_of_str" + _NULLABLE)

# Refusals need a recognizable short value, never a full token or document.
_DIAGNOSTIC_MAX_CHARS = 256


def refusal_value(
    value: object, loaded: Optional[Mapping[str, Any]], *, bare: bool = False
) -> str:
    """Show short configured text only when neither it nor its tokens match the
    loaded credential patterns; hide long text or an unusable redaction policy.
    A caller without the loaded policy passes None and omits the value.
    With *bare*, preserve a safe key-path segment without JSON quotes."""
    if _holds_at(value):
        return _HIDDEN_AT
    text = value if isinstance(value, str) else shown(value)
    hidden = "<hidden: length %d>" % len(text)
    if text == _HIDDEN_DEPTH:
        return _HIDDEN_DEPTH
    if len(text) > _DIAGNOSTIC_MAX_CHARS:
        return hidden
    if loaded is None:
        return hidden
    patterns, _ = _lookup(loaded, ("child_env", "credential_value_patterns"))
    if patterns is not NONE:
        if not isinstance(patterns, dict):
            return hidden
        stack = [value]
        strings = [text]
        while stack:
            item = stack.pop()
            if isinstance(item, str):
                if len(item) > _DIAGNOSTIC_MAX_CHARS:
                    return hidden
                strings.append(item)
            elif isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, dict):
                stack.extend(item)
                stack.extend(item.values())
        candidates = set()
        for string in strings:
            candidates.add(string)
            # Keep padding intact while screening sentence and path boundaries.
            # The 256-character cap also bounds the overlapping assignment suffixes.
            for part in re.split(r"[^\w.~+/\\=-]+", string):
                parts = [part]
                for index, char in enumerate(part):
                    if char != "=":
                        continue
                    # One cut per run of equals signs, on each side of the run.
                    if part[index - 1 : index] != "=":
                        parts.append(part[:index])
                    if part[index + 1 : index + 2] != "=":
                        parts.append(part[index + 1 :])
                for candidate in parts:
                    candidates.add(candidate)
                    candidates.add(candidate.strip("./\\"))
                    for segment in candidate.replace("\\", "/").split("/"):
                        pieces = segment.strip(".").split(".")
                        candidates.update(pieces)
                        # A token may hold dots itself (a JSON Web Token), so
                        # try what each dot leaves before it and after it.
                        for cut in range(len(pieces)):
                            candidates.add(".".join(pieces[cut:]))
                            candidates.add(".".join(pieces[: cut + 1]))
        usable = True
        for pattern in patterns.values():
            if not isinstance(pattern, str):
                usable = False
                continue
            try:
                compiled = compile_pattern(
                    pattern, "child_env.credential_value_patterns", CONFIG_FILE
                )
            except (WrongValue, ValueError):  # noqa: DROP001 -- an invalid pattern cannot judge the value, but other patterns still screen it
                usable = False
                continue
            if any(compiled.search(part) for part in candidates):
                return hidden
        if not usable:
            return hidden
    return shown(value, bare=bare)


def _refused_members(
    key: Key, value: List[Any], loaded: Mapping[str, Any], *, bound: bool
) -> str:
    """The suffix naming what list *value* is refused for: each member the
    row's check refuses on its own, once each in the order written, else
    the members written more than once when the list without them passes,
    else nothing (the list is refused as a whole)."""
    check = TYPES[key.type][0]

    def passes(members: List[Any]) -> bool:
        if not check(members):
            return False
        return not bound or key.accepts is None or bool(key.accepts[0](members))

    # Hidden text would merge distinct members, and deep equality could recurse.
    # Keep one token per member for both first-seen order and repeat accounting.
    counts: Dict[object, int] = {}
    unique: List[Tuple[object, Any]] = []
    for member in value:
        try:
            token: object = _canonical(member)
        except RecursionError:
            token = id(member)
        if token not in counts:
            unique.append((token, member))
        counts[token] = counts.get(token, 0) + 1

    bad = [m for _, m in unique if not passes([m])]
    if bad:
        return "; refused members: %s" % ", ".join(
            refusal_value(m, loaded) for m in bad
        )
    once = [m for _, m in unique]
    if len(once) < len(value) and passes(once):
        repeated = [m for token, m in unique if counts[token] > 1]
        return "; repeated members: %s" % ", ".join(
            refusal_value(m, loaded) for m in repeated
        )
    return ""


def _wrong_line(
    where: str,
    name: str,
    key: Key,
    value: object,
    loaded: Mapping[str, Any],
    *,
    bound: bool,
) -> str:
    """The one line refusing *value*, read from *where* under *name*."""
    check_text = TYPES[key.type][1]
    said = ""
    # These row predicates also constrain string contents; those refusals are
    # about the value even though the constraint lives in the type registry.
    string_bound = isinstance(value, str) and key.type.replace(_NULLABLE, "") in (
        "nonempty_str",
        "repo_path",
    )
    # A null is named by its JSON type alone; showing it too reads "null null".
    # A list or object is named by its type, and what it holds by the suffix.
    # A secret is shown only as hidden, so one with an `@` still says why.
    if value is None or isinstance(value, (dict, list)):
        pass
    elif key.secret and _holds_at(value):
        said = " " + shown(value)
    elif (bound or string_bound) and not key.secret:
        said = " " + refusal_value(value, loaded)
    accepted = check_text
    refused = ""
    if bound and key.accepts is not None:
        accepted = "%s with %s" % (check_text, key.accepts[1])
        if key.type.endswith(_NULLABLE):
            # Null first: "an integer, or null with a value >= 1" reads as a
            # bound on null, which takes none.
            base_text = TYPES[key.type[: -len(_NULLABLE)]][1]
            accepted = "null, or %s with %s" % (base_text, key.accepts[1])
        if isinstance(value, dict) and not key.secret:
            # Each entry is judged alone, so a map with one bad entry among
            # many says which; a bound on the whole map (empty, too few)
            # refuses no single entry and names none.
            names = sorted(k for k in value if not key.accepts[0]({k: value[k]}))
            if names:
                refused = "; refused entries: %s" % ", ".join(
                    refusal_value(k, loaded) for k in names
                )
    if bound and isinstance(value, list) and not key.secret and key.type in _LIST_TYPES:
        refused = _refused_members(key, value, loaded, bound=bound)
    return "%s: %s is %s%s; accepted: %s%s" % (
        where,
        name,
        _json_type(value),
        said,
        accepted,
        refused,
    )


def resolve(
    loaded: Mapping[str, Any],
    keys: Iterable[Key],
    where: str,
    environ: Optional[Mapping[str, str]] = None,
    stream: Optional[IO[str]] = None,
) -> Dict[Tuple[str, ...], Any]:
    """{path: value} for each of *keys*, read from *loaded* (the parsed file
    named *where* in every line) and *environ* (os.environ when None), with
    the lines written to *stream* (stderr when None). Raises WrongValue or
    NotSet after writing every line; ValueError for a table it cannot judge.
    Mutates neither input and hands out copies, never the table's default."""
    ordered = _check_table(keys)
    environ = os.environ if environ is None else environ
    out_stream = sys.stderr if stream is None else stream
    values: Dict[Tuple[str, ...], Any] = {}
    wrong: List[str] = []
    missing: List[Key] = []
    parents: Set[Tuple[str, ...]] = set()
    for key in ordered:
        row_where = where if key.file is not None else _ENVIRONMENT
        # Where the value was read and under what name, so a refused value is
        # blamed on the place that holds it.
        source, name = where, _dotted(key.path)
        value: object = NONE
        if key.env is not None and environ.get(key.env):
            value = environ[key.env]
            source, name = _ENVIRONMENT, key.env
        elif key.file is not None:
            value, depth = _lookup(loaded, key.path)
            if depth >= 0 and (key.file, key.path[:depth]) in _NULLABLE_SUBTREES:
                node, _ = _lookup(loaded, key.path[:depth])
                if node is None:
                    depth = -1
            if depth >= 0:
                parent = key.path[:depth]
                if parent not in parents:
                    parents.add(parent)
                    children = [
                        _dotted(k.path)
                        for k in ordered
                        if k.file is not None and k.path[:depth] == parent
                    ]
                    node, _ = _lookup(loaded, parent)
                    wrong.append(
                        "%s: %s is %s; accepted: an object holding %s"
                        % (
                            where,
                            _dotted(parent),
                            _json_type(node),
                            ", ".join(children),
                        )
                    )
                continue
        if value is not NONE:
            if not TYPES[key.type][0](value):
                wrong.append(_wrong_line(source, name, key, value, loaded, bound=False))
            elif key.accepts is not None and not key.accepts[0](value):
                wrong.append(_wrong_line(source, name, key, value, loaded, bound=True))
            else:
                try:
                    check_json_depth(value)
                    values[key.path] = copy.deepcopy(value)
                except RecursionError:
                    wrong.append(
                        _COPY_DEPTH % (shown(source, bare=True), shown(name, bare=True))
                    )
            continue
        if key.required:
            missing.append(key)
            continue
        check_json_depth(key.default)
        values[key.path] = copy.deepcopy(key.default)
        announced = (row_where, key.path)
        if announced not in _ANNOUNCED:
            _ANNOUNCED.add(announced)
            said = _HIDDEN if key.secret else _canonical(key.default)
            out_stream.write(
                _DEFAULT_LINE % (_dotted(key.path), said, _dotted(key.path), row_where)
            )
    not_set = [
        _NOT_SET_LINE
        % (
            _dotted(k.path),
            _dotted(k.path),
            where if k.file is not None else _ENVIRONMENT,
        )
        for k in missing
    ]
    lines = wrong + not_set
    for line in lines:
        out_stream.write(line + "\n")
    if wrong:
        raise WrongValue(where, lines)
    if missing:
        raise NotSet(where, lines, [k.path for k in missing])
    return values


def _names_at(
    node: object, path: Tuple[str, ...], shape: str, where: str, trail: Tuple[str, ...]
) -> List[str]:
    """The variable names one VARIABLE_SOURCES entry declares in *node*."""
    if not path:
        if shape == "name":
            names: List[object] = [node]
        elif shape == "names":
            names = list(node) if isinstance(node, list) else [node]
            if not isinstance(node, list):
                names = [None]
        elif shape == "keys":
            names = sorted(node) if isinstance(node, dict) else [None]
        else:
            if not isinstance(node, dict) or not all(
                isinstance(v, list) for v in node.values()
            ):
                names = [None]
            else:
                names = [n for v in node.values() for n in v]
        bad = [n for n in names if not _is_nonempty_str(n)]
        if bad:
            raise WrongValue(
                where,
                [
                    "%s: %s is %s; accepted: the variable names it declares"
                    % (where, _dotted(_shown_path(trail)), _json_type(node))
                ],
            )
        return [str(n) for n in names]
    if not isinstance(node, dict):
        return []
    head, rest = path[0], path[1:]
    if head == "*":
        out: List[str] = []
        for name in sorted(node):
            out += _names_at(node[name], rest, shape, where, trail + (name,))
        return out
    if head not in node:
        return []
    return _names_at(node[head], rest, shape, where, trail + (head,))


def changelog_headings(
    data: Mapping[str, Any], stream: Optional[IO[str]] = None
) -> Tuple[List[str], str, Pattern[str]]:
    """Resolve the shipped changelog vocabulary and compile its release grammar.

    The one capture identifies the version for fragment replay refusals.
    Missing keys and malformed grammar raise ConfigError naming the key.
    """
    prefix = ("changelog", "headings")
    categories, unreleased, release = (
        prefix + (name,) for name in ("categories", "unreleased", "release_pattern")
    )
    values = resolve(
        data, rows(categories, unreleased, release), CONFIG_FILE, stream=stream
    )
    pattern = compile_pattern(values[release], ".".join(release), CONFIG_FILE)
    if pattern.groups != 1:
        raise WrongValue(
            CONFIG_FILE,
            [
                "config/project.json: changelog.headings.release_pattern requires exactly one version capture"
            ],
        )
    if (
        "\n" in values[unreleased]
        or "\r" in values[unreleased]
        or not values[unreleased].strip()
    ):
        raise WrongValue(
            CONFIG_FILE,
            [
                "config/project.json: changelog.headings.unreleased requires non-blank single-line text"
            ],
        )
    return values[categories], values[unreleased], pattern


def checkout_name(root: str, relpath: str = "") -> str:
    """Name a checkout and an optional relative file without its host path.
    Keep the folder name so a local operator can identify the checkout."""
    folder = os.path.basename(os.path.abspath(root)) or "<root>"
    return os.path.join(folder, relpath) if relpath else folder


def served_visibilities(root: str, stream: Optional[IO[str]] = None) -> FrozenSet[str]:
    """The levels in *root*'s config/project.json `corpus.served_visibilities`,
    the one allowlist every reader the project serves filters corpus nodes
    by. Raises ConfigError (WrongValue for a level outside VISIBILITY_ORDER),
    so a caller serves nothing rather than guess. Refused values name the
    checkout folder and config/project.json without exposing its host path."""
    path = ("corpus", "served_visibilities")
    values = resolve(
        read(root),
        rows(path),
        checkout_name(root, CONFIG_FILE),
        stream=stream,
    )
    return frozenset(values[path])


def cors_origins(root: str) -> Tuple[str, ...]:
    """The origins in *root*'s config/project.json
    `transports.rest.cors_origins`, for the REST app and for its server entry,
    which refuses a bad list before the app is imported. Raises ConfigError."""
    path = ("transports", "rest", "cors_origins")
    return tuple(resolve(read(root), rows(path), CONFIG_FILE)[path])


def is_served(node: Mapping[str, Any], served: Collection[str]) -> bool:
    """True when corpus *node* states a `visibility` that is one of *served*,
    the levels served_visibilities resolved. The one served-or-not decision
    every corpus reader the project serves makes. A node with no `visibility`
    field, or one that is not a level string, is not served: fail closed,
    never assumed open."""
    level = node.get("visibility")
    return isinstance(level, str) and level in served


def strictest_visibility(stated: Iterable[Optional[str]]) -> Optional[str]:
    """The most restrictive of the *stated* visibilities, None and empty
    skipped, or None when nothing is stated. A value outside VISIBILITY_ORDER
    outranks every member: it cannot be ranked, so it is kept rather than read
    as a looser level, and check_A and check_corpus refuse it wherever it lands."""
    strictest = None
    rank = -1
    for value in stated:
        if not value:
            continue
        here = (
            VISIBILITY_ORDER.index(value)
            if value in VISIBILITY_ORDER
            else len(VISIBILITY_ORDER)
        )
        if here > rank:
            strictest, rank = value, here
    return strictest


def chain_level(stated: Iterable[Optional[str]]) -> str:
    """The level a corpus node takes from *stated*, its own level and its
    README chain's (scripts/corpus_level.py stated_now): the most
    restrictive stated, else `internal`, the level CONVENTIONS §1's template
    frontmatter writes, so an unlabelled node is not published. A child
    stating a looser level than an ancestor still comes out at the
    ancestor's, so confidentiality cannot leak through a child."""
    return strictest_visibility(stated) or "internal"


def is_served_now(
    node: Mapping[str, Any],
    served: Collection[str],
    stated_now: Optional[Iterable[Optional[str]]],
) -> bool:
    """True when corpus *node* may be served by a reader that checks its
    file now: the stricter of the node's corpus level and the level its file
    states now (*stated_now*, scripts/corpus_level.py stated_now, ranked by
    chain_level) is one of *served*. A file reclassified after the corpus was
    built is therefore served at its new level, never its old one. Fail
    closed: is_served must hold, and *stated_now* None (a file whose level
    cannot be read) or a level outside VISIBILITY_ORDER is not served."""
    if not is_served(node, served) or stated_now is None:
        return False
    now = chain_level(stated_now)
    if now not in VISIBILITY_ORDER:
        return False
    return strictest_visibility([node["visibility"], now]) in served


def cut_hidden(node: Mapping[str, Any], shown: Collection[str]) -> Dict[str, Any]:
    """A copy of corpus *node* whose `links`, `children` and `parent` name only
    the node ids in *shown*, the ids of the nodes a reader serves, so a served
    node never carries a hidden node's id. A link that is not an object with a
    `to` in *shown* is dropped, a hidden parent becomes None, and a field the
    node does not have stays absent."""
    out = dict(node)
    if "links" in out:
        out["links"] = [
            ln
            for ln in out["links"] or []
            if isinstance(ln, Mapping) and ln.get("to") in shown
        ]
    if "children" in out:
        out["children"] = [c for c in out["children"] or [] if c in shown]
    if out.get("parent") is not None and out["parent"] not in shown:
        out["parent"] = None
    return out


def declared_variables(
    loaded: Mapping[str, Any], where: str = CONFIG_FILE
) -> Tuple[str, ...]:
    """Every variable *loaded* declares as carrying a value, sorted, from the
    VARIABLE_SOURCES entries present; an absent entry declares none. Raises
    WrongValue for an entry of the wrong shape."""
    names: Set[str] = set()
    for path, shape in VARIABLE_SOURCES:
        names.update(_names_at(loaded, path, shape, where, ()))
    return tuple(sorted(names))


def env(
    name: str,
    environ: Optional[Mapping[str, str]] = None,
    root: Optional[str] = None,
    *,
    keep_empty: bool = False,
) -> Optional[str]:
    """The value of declared variable *name*, or None when it is unset or
    empty. With *keep_empty*, an empty value stays the empty string so the
    caller can refuse it. A name no KEYS row names is looked up in *root*'s
    config (the project this module ships in when None) through
    declared_variables; one declared nowhere raises ConfigError, never
    reading its value."""
    if name not in {k.env for k in KEYS if k.env is not None}:
        base = _REPO if root is None else root
        if name not in declared_variables(read(base), CONFIG_FILE):
            raise ConfigError(
                None,
                [
                    "%s is not a variable a scripts/config_loader.py KEYS row or "
                    "config/project.json declares; declare it before reading it" % name
                ],
            )
    value = (os.environ if environ is None else environ).get(name)
    return value if keep_empty else value or None


register_module(__name__, __file__)
