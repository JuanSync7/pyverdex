"""
title: Integration — no file a commit could carry holds a value under a secret name
kind: tests
layer: n/a
summary: Fails when a file that a commit could carry gives a value to a name that scripts/config_loader.py marks as secret. It is keel's own rule against a committed credential and needs no outside tool.

The files are what git would commit: tracked, staged, and untracked but not ignored.
Both the copy on disk and the staged copy are judged, so a value staged and then blanked
on disk is still seen. With no repository every file is judged, ignored ones included,
which is stricter.

`secrets.json_files` and `secrets.dotenv_files` in config/project.json choose files by
name. In a dotenv file anything but an empty value is red, `${OTHER}` and `changeme`
included. A finding never prints the value. Judging zero names or zero files fails.

It cannot see a value under a name no secret row declares, a file type it does not parse
(YAML, TOML, source code), an encoded value, or one already in history.
docs/guides/deterministic-checks.md says which of those the secret scanner covers. The
cases that plant each fault are in test_committed_secrets_gate_proof.py, which stays in
the template.
"""

import fnmatch
import json
import os
import sys
from pathlib import Path
from typing import NamedTuple, Optional

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
import git_tree  # noqa: E402

import optional_deps  # noqa: E402

pytestmark = pytest.mark.integration

_LOADER = "scripts/config_loader.py"
_DOTENV_ROW = ("secrets", "dotenv_files")
_JSON_ROW = ("secrets", "json_files")
_ALLOWLIST_ROW = ("child_env",)
# The only placeholders: .env.example ships a secret name with an empty
# value, and a JSON config writes "not set" as "" or null. Anything else under
# a secret name is a value, `changeme` and `${OTHER}` included.
_EMPTY_JSON = ("", None)
_EXPORT = "export"
_QUOTES = "\"'"
_FIX_FILE = (
    "never commit a credential: leave it empty here and set it in the "
    "environment or a git-ignored file; if it was real, rotate it first "
    "(docs/guides/limits-and-troubleshooting.md, 'A credential was committed')"
)


class SecretGateError(Exception):
    """The gate cannot judge: its policy is unreadable, or it would judge zero
    secret names or zero files. Never a pass."""


class Finding(NamedTuple):
    """One red: where, which key, and why; never the value."""

    file: str
    line: Optional[int]
    key: str
    rule: str


def format_finding(f):
    where = f.file if f.line is None else "%s:%d" % (f.file, f.line)
    return "%s: %s — %s" % (where, f.key, f.rule)


def secret_names(keys):
    """(names, paths): the variable names of *keys*' secret rows, and
    {file: {path}} of the config paths of those that live in a file."""
    names, paths = set(), {}
    for key in keys:
        if not key.secret:
            continue
        if key.env is not None:
            names.add(key.env)
        if key.file is not None:
            paths.setdefault(key.file, set()).add(tuple(key.path))
    return names, paths


def policy(root, keys=config_loader.KEYS):
    """{dotenv, json, allowlist, credentials}: the patterns, child_env.names and
    every models.credential_env name of *root*'s config/project.json. Raises
    SecretGateError for a config the loader refuses."""
    try:
        manifest = config_loader.read(str(root))
        got = config_loader.resolve(
            manifest,
            [k for k in keys if k.path in (_DOTENV_ROW, _JSON_ROW, _ALLOWLIST_ROW)],
            config_loader.CONFIG_FILE,
            environ={},
        )
    except config_loader.ConfigError as exc:
        raise SecretGateError("; ".join(exc.lines)) from exc
    allowlist = got[_ALLOWLIST_ROW].get("names", [])
    credentials = (manifest.get("models") or {}).get("credential_env", {})
    if not isinstance(credentials, dict) or not all(
        isinstance(v, list) and all(isinstance(n, str) and n for n in v)
        for v in credentials.values()
    ):
        raise SecretGateError(
            "%s: models.credential_env must map each adapter to a list of "
            "variable names" % config_loader.CONFIG_FILE
        )
    if not isinstance(allowlist, list):
        raise SecretGateError(
            "%s: child_env.names must be a list" % config_loader.CONFIG_FILE
        )
    return {
        "dotenv": list(got[_DOTENV_ROW]),
        "json": list(got[_JSON_ROW]),
        "allowlist": sorted(allowlist),
        "credentials": sorted({n for v in credentials.values() for n in v}),
    }


def rule_findings(rules, keys):
    """The reds in the table itself: a secret row with a default, a credential
    variable with no secret row, and a secret variable every child inherits."""
    out = []
    by_env = {}
    for key in keys:
        if key.env is not None:
            by_env.setdefault(key.env, []).append(key)
        if (
            key.secret
            and key.default is not None
            and key.default is not config_loader.NONE
        ):
            out.append(
                Finding(
                    _LOADER,
                    None,
                    ".".join(key.path),
                    "a secret KEYS row has a default; a secret's default is null",
                )
            )
    out.extend(
        Finding(
            config_loader.CONFIG_FILE,
            None,
            "models.credential_env %s" % name,
            "a credential variable needs a secret variable-only row in "
            "%s KEYS, so the gate judges a value under its name" % _LOADER,
        )
        for name in rules["credentials"]
        if not any(k.secret for k in by_env.get(name, []))
    )
    out.extend(
        Finding(
            config_loader.CONFIG_FILE,
            None,
            "child_env.names %s" % name,
            "a secret variable in the base allowlist reaches every "
            "child; name it in models.credential_env instead",
        )
        for name in rules["allowlist"]
        if any(k.secret for k in by_env.get(name, []))
    )
    return out


def candidates(root):
    """(paths, in_repo): what a commit could carry, from git; with no
    repository, every file the structure walk reaches. A repository git cannot
    read raises GitFailedError: unknown is not absent."""
    try:
        return git_tree.candidate_files(str(root)), True
    except git_tree.NoGitError:
        out = []
        for dirpath, _dirs, files in cs.walk(str(root)):
            for name in files:
                rel = os.path.relpath(os.path.join(dirpath, name), str(root))
                out.append(rel.replace(os.sep, "/"))
        return sorted(out), False


def _matches(rel, patterns):
    base = rel.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(base, p) for p in patterns)


def _line_of(text, offset):
    return text.count("\n", 0, offset) + 1


_WS = " \t\n\r"
_SCALARS = json.JSONDecoder()


def _skip(text, i):
    while i < len(text) and text[i] in _WS:
        i += 1
    return i


def json_members(text):
    """[(path, value, offset)] for every object member in *text* at any depth,
    in document order, a key written twice listed twice. *text* must already
    have parsed as JSON; the walk only adds where each member's name starts."""
    out = []

    def value_at(i, path):
        i = _skip(text, i)
        opener = text[i : i + 1]
        if opener not in ("{", "["):
            return _SCALARS.raw_decode(text, i)
        closer = "}" if opener == "{" else "]"
        holder = {} if opener == "{" else []
        i = _skip(text, i + 1)
        if text[i : i + 1] == closer:
            return holder, i + 1
        while True:
            if opener == "{":
                start = i
                name, i = json.decoder.scanstring(text, i + 1)
                i = _skip(text, i) + 1  # past the ':' json.loads already checked
                value, i = value_at(i, path + (name,))
                out.append((path + (name,), value, start))
                holder[name] = value
            else:
                value, i = value_at(i, path + (len(holder),))
                holder.append(value)
            i = _skip(text, i)
            if text[i] == closer:
                return holder, i + 1
            i = _skip(text, i + 1)  # past the ','

    value_at(0, ())
    return out


def judge_json(rel, text, names, paths):
    """The reds in one JSON file's text: a member keyed by a secret name, or at
    a secret row's path, whose value is not "" or null; a text that does not
    parse is red too, since it cannot be judged."""
    try:
        json.loads(text)
    except ValueError as exc:
        line = getattr(exc, "lineno", None)
        return [
            Finding(
                rel,
                line,
                "(the file)",
                "does not parse as JSON, so it cannot be judged",
            )
        ]
    out = []
    for path, value, offset in json_members(text):
        if value in _EMPTY_JSON:
            continue
        name = path[-1]
        if name in names:
            rule = "a value under the secret variable name %s" % name
        elif path in paths:
            rule = "a value at a secret KEYS row's path"
        else:
            continue
        out.append(
            Finding(
                rel,
                _line_of(text, offset),
                ".".join(str(p) for p in path),
                "%s; %s" % (rule, _FIX_FILE),
            )
        )
    return out


# U+FEFF, the byte order mark a Windows editor starts a file with, is
# whitespace to the dotenv loaders (JavaScript's \s holds it) and not to
# str.strip or str.split, so it is turned into a space before either runs.
_ZWNBSP = "\ufeff"


def dotenv_assignments(text):
    """[(line, name, value)] for each `KEY=VALUE` line of a dotenv text, with
    `export ` dropped, whitespace around `=` and around the value stripped, and
    one pair of matching outer quotes removed. A line ends at LF, CRLF or a
    bare CR, as the loaders split it, and U+FEFF counts as whitespace. Blank
    lines, `#` comments and a line with no `=` assign nothing."""
    out = []
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for number, raw in enumerate(lines, 1):
        line = raw.replace(_ZWNBSP, " ").strip()
        if not line or line.startswith("#"):
            continue
        head, sep, value = line.partition("=")
        if not sep:
            continue
        words = head.split()
        if len(words) == 2 and words[0] == _EXPORT:
            words = words[1:]
        if len(words) != 1:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in _QUOTES:
            value = value[1:-1]
        out.append((number, words[0], value))
    return out


def judge_dotenv(rel, text, names):
    """The reds in one dotenv file's text: a secret name assigned anything but
    the empty value."""
    return [
        Finding(
            rel,
            number,
            name,
            "a value for the secret variable %s; %s" % (name, _FIX_FILE),
        )
        for number, name, value in dotenv_assignments(text)
        if name in names and value != ""
    ]


def _copies(root, rel, in_repo):
    """The texts a commit could carry for *rel*: the work-tree file (never one
    reached through a symlink, whose commit carries only the link) and, in a
    repository, the index copy when it differs (none for a symlink, whose blob
    is its target's path). A leading byte order mark is dropped, as the
    loaders that accept one drop it. Raises SecretGateError for bytes that are
    not UTF-8, which cannot be judged."""
    full = os.path.join(str(root), rel)
    blobs = []
    if not os.path.islink(full) and os.path.isfile(full):
        with open(full, "rb") as fh:
            blobs.append(fh.read())
    if in_repo:
        staged = git_tree.staged_blob(str(root), rel)
        if staged is not None and staged not in blobs:
            blobs.append(staged)
    try:
        return [blob.decode("utf-8-sig") for blob in blobs]
    except UnicodeDecodeError as exc:
        raise SecretGateError(
            "%s is not UTF-8 (%s), so it cannot be judged" % (rel, exc.reason)
        ) from exc


def judge(root, keys=config_loader.KEYS):
    """(findings, judged): every red under *root*, sorted and without repeats,
    and {names, json, dotenv} of what was judged. Raises SecretGateError for
    zero secret names or zero judged files."""
    names, paths = secret_names(keys)
    if not names and not paths:
        raise SecretGateError(
            "%s KEYS has no secret row -- zero secret names to judge" % _LOADER
        )
    rules = policy(root, keys)
    files, in_repo = candidates(root)
    found = set(rule_findings(rules, keys))
    judged = {"names": sorted(names), "json": [], "dotenv": []}
    for rel in files:
        if _matches(rel, rules["json"]):
            judged["json"].append(rel)
            for text in _copies(root, rel, in_repo):
                found.update(judge_json(rel, text, names, paths.get(rel, set())))
        elif _matches(rel, rules["dotenv"]):
            judged["dotenv"].append(rel)
            for text in _copies(root, rel, in_repo):
                found.update(judge_dotenv(rel, text, names))
    if not judged["json"] and not judged["dotenv"]:
        raise SecretGateError(
            "%s: no file a commit could carry matches secrets.json_files or "
            "secrets.dotenv_files -- zero files judged" % root
        )
    return sorted(found, key=lambda f: (f.file, f.line or 0, f.key, f.rule)), judged


# --- keel's own tree ---------------------------------------------------------


def test_no_file_a_commit_could_carry_holds_a_value_for_a_secret_name():
    found, judged = judge(_ROOT)
    assert judged["names"], "no secret variable name -- zero items"
    assert judged["json"], "no JSON file judged -- zero items"
    assert judged["dotenv"], "no dotenv file judged (.env.example) -- zero items"
    assert found == [], "\n".join(format_finding(f) for f in found)


def test_the_procedure_a_finding_cites_is_a_heading_of_that_guide():
    """A red names where to read what to do; that heading must be there."""
    cited = _FIX_FILE.rpartition("(")[2].rstrip(")")
    guide, _sep, quoted = cited.partition(", ")
    title = quoted.strip("'")
    headings = [
        line.lstrip("#").strip()
        for line in (_ROOT / guide).read_text(encoding="utf-8").splitlines()
        if line.startswith("## ")
    ]
    assert title in headings, "%s has no `## %s` heading" % (guide, title)


def test_every_adapter_credential_variable_has_a_keys_row():
    rules = policy(_ROOT)
    assert rules["credentials"], "models.credential_env names nothing -- zero items"
    assert rule_findings(rules, config_loader.KEYS) == []
    by_env = {k.env: k for k in config_loader.KEYS if k.env is not None}
    assert all(by_env[n].secret for n in rules["credentials"]), rules
    # Twin: drop one credential's row and that name alone is red.
    victim = rules["credentials"][0]
    fewer = [k for k in config_loader.KEYS if k.env != victim]
    reds = rule_findings(rules, fewer)
    assert [f.key for f in reds] == ["models.credential_env %s" % victim], reds
    # Twin: a secret variable in the base allowlist is red, naming it.
    wider = dict(rules, allowlist=sorted(rules["allowlist"] + [victim]))
    reds = rule_findings(wider, config_loader.KEYS)
    assert [f.key for f in reds] == ["child_env.names %s" % victim], reds


def scanner_hooks():
    """(repository, hook) for every .pre-commit-config.yaml hook whose entry
    runs scripts/scan_secrets.py."""
    yaml = optional_deps.importorskip("yaml", extra="template")
    loaded = yaml.safe_load((_ROOT / ".pre-commit-config.yaml").read_text())
    return [
        (repo["repo"], hook)
        for repo in loaded["repos"]
        for hook in repo["hooks"]
        if "scripts/scan_secrets.py" in hook.get("entry", "")
    ]


def test_the_commit_hook_runs_the_recorded_scanner_and_builds_nothing():
    """The one hook that names the scanner is a local, system-language hook
    over scripts/scan_secrets.py, so committing needs no Go toolchain and no
    fetch: it runs only what `make secrets-install` recorded."""
    ((repo, hook),) = scanner_hooks()
    assert repo == "local", repo
    assert hook["language"] == "system", hook
    assert hook["pass_filenames"] is False, hook
    assert hook.get("stages") in (None, ["pre-commit"]), hook


def test_no_pre_commit_repository_builds_the_scanner():
    yaml = optional_deps.importorskip("yaml", extra="template")
    key = ("secrets", "scanner", "name")
    name = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(key),
        config_loader.CONFIG_FILE,
    )[key]
    loaded = yaml.safe_load((_ROOT / ".pre-commit-config.yaml").read_text())
    builds = [
        r["repo"]
        for r in loaded["repos"]
        if (r["repo"] != "local" and name in r["repo"])
        or any(h["id"] == name for h in r["hooks"])
    ]
    assert builds == [], builds
