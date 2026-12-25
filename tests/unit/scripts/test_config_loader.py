"""
title: Unit — the one config loader (declared keys, the default line, the not-set line, a refused value)
kind: tests
layer: n/a
summary: Exercises declared configuration rows, defaults, required keys, source precedence, type and bound refusals, private diagnostics, JSON depth and numeric limits, shared import identity, visibility decisions and terminal controls. Type refusals omit values and members; bound refusals hide configured credential matches and long values without loading recursively. Secret rows retain their existing redaction.
@covers scripts/config_loader.py
"""

import copy
import importlib
import importlib.util
import io
import json
import re
import sys
import threading
import traceback
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests" / "integration"))

import config_loader  # noqa: E402
import test_gate_scope as gate_scope  # noqa: E402
from config_loader import (  # noqa: E402
    CONFIG_FILE,
    KEYS,
    NONE,
    ConfigAbsent,
    ConfigError,
    ConfigUnreadable,
    Key,
    NotSet,
    WrongValue,
    env,
    resolve,
)

pytestmark = pytest.mark.unit

_WHERE = "config/project.json"
_SENTINEL = "tok-SENTINEL"


def test_import_search_roots_have_one_loader_default(capsys):
    key = ("import_layers", "search_roots")
    expected = ["", "src/", "scripts/"]
    assert resolve({}, config_loader.rows(key), CONFIG_FILE)[key] == expected
    line = capsys.readouterr().err.split("  (", 1)[0]
    assert line.startswith("[using default] import_layers.search_roots")


# A generated project has no template twin to merge.
_MANIFESTS = ["config/project.json"] + (
    ["config/project.json.jinja"] if (_ROOT / "copier.yml").is_file() else []
)


@pytest.mark.parametrize("name", _MANIFESTS)
def test_project_setting_edit_merges_beside_template_comment(tmp_path, name):
    import subprocess

    from child_env import build_child_env

    base = (_ROOT / name).read_text("utf-8")
    lines = base.splitlines(keepends=True)
    start = next(i for i, line in enumerate(lines) if '"structure": {' in line)
    comment = lines[start + 1]
    setting = next(line for line in lines[start + 2 :] if '"extra_toplevel":' in line)
    texts = [
        base.replace(setting, setting.split(":", 1)[0] + ': ["project_extra"],\n'),
        base,
        base.replace(comment, comment.replace("Top-level", "Project top-level")),
    ]
    paths = [tmp_path / part for part in ("ours", "base", "theirs")]
    for path, text in zip(paths, texts, strict=True):
        path.write_text(text, encoding="utf-8")
    result = subprocess.run(
        ["git", "merge-file", "-p", *map(str, paths)],
        env=build_child_env(),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, "adjacent project and template edits conflict"
    assert "project_extra" in result.stdout and "Project top-level" in result.stdout


@pytest.mark.parametrize(
    "option",
    [
        "--output=/outside-project",
        "--output",
        "--pretty=raw",
        "--format=%s",
        "--patch",
        "--full-history",
        "--all=refs/heads/main",
        "--branches=main",
        "--max-count=-1",
        "--max-count=1x",
        "--max-count=２",
        "-n",
        "-n-1",
        "--since=",
        "--until=",
        "--author=",
        "--committer=",
        "--since=last week",
        "--all\n--output=/outside-project",
        "--",
        "-main..HEAD",
        "",
    ],
)
def test_history_log_options_refuse_tokens_outside_the_closed_grammar(option):
    path = ("secrets", "scanner", "history_log_opts")
    with pytest.raises(WrongValue, match="history_log_opts"):
        resolve(
            {"secrets": {"scanner": {"history_log_opts": [option]}}},
            config_loader.rows(path),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )


@pytest.mark.parametrize(
    "option",
    [
        "--all",
        "--branches",
        "--tags",
        "--remotes",
        "--first-parent",
        "--no-merges",
        "--max-count=0",
        "--max-count=123",
        "-n0",
        "-n123",
        "--since=2026-01-01",
        "--until=yesterday",
        "--author=nobody-wrote-this",
        "--committer=alice",
        "HEAD",
        "HEAD~3",
        "refs/heads/topic-with-hyphens",
        "v1.0..HEAD",
    ],
)
def test_history_log_options_keep_supported_filters_and_revisions(option):
    path = ("secrets", "scanner", "history_log_opts")
    got = resolve(
        {"secrets": {"scanner": {"history_log_opts": ["--all", option]}}},
        config_loader.rows(path),
        _WHERE,
        environ={},
        stream=io.StringIO(),
    )
    assert got[path] == ["--all", option]


def test_compile_pattern_accepts_keels_character_bound() -> None:
    pattern = "x" * 65536
    compiled = config_loader.compile_pattern(pattern, "patterns.example", _WHERE)
    assert compiled.pattern == pattern
    assert compiled.fullmatch(pattern) is not None


@pytest.mark.parametrize(
    "pattern, fault",
    [
        ("PRIVATE[", "syntax"),
        ("(" * 600 + "PRIVATE" + ")" * 600, "nested too deep"),
        ("PRIVATE{4294967296}", "repetition or size"),
        ("PRIVATE{" + "9" * 5000 + "}", "repetition"),
        ("PRIVATE" + "x" * (65537 - len("PRIVATE")), "keel's 65536 character"),
    ],
    ids=["syntax", "recursion", "overflow", "repeat-count", "size"],
)
def test_compile_pattern_refuses_with_key_repair_and_no_pattern(
    pattern: str, fault: str
) -> None:
    key = "patterns.example"
    with pytest.raises(WrongValue) as caught:
        config_loader.compile_pattern(pattern, key, _WHERE)
    assert caught.value.path == _WHERE
    message = str(caught.value)
    assert _WHERE in message and key in message and fault in message
    assert (
        "correct " + key in message and "valid, smaller regular expression" in message
    )
    printed = "".join(traceback.format_exception(caught.value))
    assert "PRIVATE" not in printed and pattern not in printed


@pytest.mark.parametrize("flags", [re.LOCALE, re.ASCII | re.UNICODE])
def test_compile_pattern_does_not_blame_config_for_invalid_caller_flags(
    flags: int,
) -> None:
    with pytest.raises(ValueError):
        config_loader.compile_pattern("valid", "patterns.example", _WHERE, flags)


def test_compile_pattern_does_not_hide_an_unexpected_value_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken_compile(pattern: str, flags: int) -> re.Pattern[str]:
        raise ValueError("unexpected compiler defect")

    with pytest.raises(ValueError) as caught, monkeypatch.context() as patch:
        patch.setattr(config_loader.re, "compile", broken_compile)
        config_loader.compile_pattern("valid", "patterns.example", _WHERE)
    assert str(caught.value) == "unexpected compiler defect"


def _key(
    path,
    type_,
    default=NONE,
    *,
    secret=False,
    env_name=None,
    file=CONFIG_FILE,
    accepts=None,
):
    return Key(
        tuple(path), type_, default, secret, "a row under test", env_name, file, accepts
    )


@pytest.mark.parametrize(
    "value,type_", [("SYNTH-123456", "int"), (["SYNTH-123456", 1], "list_of_str")]
)
def test_type_refusal_never_needs_the_value(value, type_):
    stream = io.StringIO()
    with pytest.raises(WrongValue) as caught:
        resolve({"x": value}, (_key(("x",), type_),), _WHERE, environ={}, stream=stream)
    assert "SYNTH" not in str(caught.value) + stream.getvalue()
    assert "x is " in stream.getvalue() and "accepted:" in stream.getvalue()


@pytest.mark.parametrize(
    "value",
    [
        "SYNTH-123456",
        "note SYNTH-123456",
        "note\tSYNTH-123456",
        "note\nSYNTH-123456",
        "token:SYNTH-123456,",
        "(SYNTH-123456)",
        '"SYNTH-123456"',
        "key=" + "SYNTH-123456",
        "x" * 257,
    ],
)
def test_bound_refusal_hides_configured_credentials_and_long_values(value):
    loaded = {
        "x": value,
        "child_env": {"credential_value_patterns": {"test-token": "^SYNTH-[0-9]+$"}},
    }
    with pytest.raises(WrongValue) as caught:
        resolve(
            loaded,
            (_key(("x",), "str", accepts=(lambda v: v == "ok", "ok")),),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )
    assert value not in str(caught.value)
    assert "x" in str(caught.value) and str(len(value)) in str(caught.value)


@pytest.mark.parametrize("shape", ["member", "repeated", "entry", "environment"])
def test_bound_refusal_uses_configured_patterns_for_every_value_source(
    shape, monkeypatch
):
    token = "SYNTH-" + "123456"
    loaded = {
        "child_env": {"credential_value_patterns": {"test-token": "^SYNTH-[0-9]+$"}}
    }
    environ = {}
    if shape == "entry":
        value = {token: 0}
        row = _key(
            ("x",), "object", accepts=(lambda v: all(v.values()), "positive entries")
        )
    elif shape == "environment":
        value = "ok"
        environ = {"X": token}
        row = _key(("x",), "str", env_name="X", accepts=(lambda v: v == "ok", "ok"))
    else:
        value = [token, token] if shape == "repeated" else [token]
        accepts = _UNIQUE if shape == "repeated" else (lambda v: v == ["ok"], "ok")
        row = _key(("x",), "list_of_str", accepts=accepts)
    loaded["x"] = value

    def must_not_load(*args, **kwargs):
        raise AssertionError("diagnostic recursively loaded config")

    monkeypatch.setattr(config_loader, "read", must_not_load)
    stream = io.StringIO()
    with pytest.raises(WrongValue) as caught:
        resolve(loaded, (row,), _WHERE, environ=environ, stream=stream)
    assert token not in str(caught.value) + stream.getvalue()
    assert "length 12" in str(caught.value)


@pytest.mark.parametrize("pattern", ["[", "x" * 65537, None, "(?a)(?u)x"])
def test_bound_refusal_hides_values_when_redaction_policy_is_unusable(pattern):
    loaded = {
        "x": "private-value",
        "child_env": {"credential_value_patterns": {"test": pattern}},
    }
    with pytest.raises(WrongValue) as caught:
        resolve(
            loaded,
            (_key(("x",), "str", accepts=(lambda v: False, "ok")),),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )
    assert "private-value" not in str(caught.value)
    assert "length 13" in str(caught.value)


@pytest.mark.parametrize(
    "wrapper",
    [
        "token:%s,",
        "(%s)",
        '"%s"',
        "key=%s",
        "^%s$",
        "&%s#",
        "%%%s",
        "the token is %s.",
        "%s.",
        "...%s",
        "%s.json",
        "%s/",
        "/x/%s",
        "key/%s",
        "a\\%s",
        "https://mirror.invalid/%s/file",
        ".../%s.json/..",
        "key=%s.json",
        "key=/x/%s.json",
        "%s..json",
        "a\\%s.json",
        "%s/leaf.json",
        "%s\\leaf.json",
        "config.%s",
        "%s.tar.gz",
        "v1.%s.json",
        "%s.json.bak",
        "/x/%s.tar.gz",
        "%s=tail",
    ],
)
@pytest.mark.parametrize("token", ["aB3" * 12, "aB3" * 12 + "=="])
def test_refusal_hides_punctuation_wrapped_opaque_tokens(wrapper, token):
    loaded = config_loader.read(str(Path(__file__).resolve().parents[3]))
    value = wrapper % token
    assert config_loader.refusal_value(value, loaded) == "<hidden: length %d>" % len(
        value
    )


@pytest.mark.parametrize("wrapper", ["%s.tar.gz", "v1.%s", "/x/%s.a.b", "k=%s"])
def test_refusal_hides_a_token_that_holds_dots(wrapper):
    loaded = {
        "child_env": {"credential_value_patterns": {"test": r"^SYNTH\.[0-9]+\.[A-Z]+$"}}
    }
    said = config_loader.refusal_value(wrapper % "SYNTH.123456.ABC", loaded)
    assert "123456" not in said


@pytest.mark.parametrize(
    "value",
    [
        "/opt/toolchain-release-2026/bin",
        "https://mirror.invalid/packages/latest?mode=full",
        "An ordinary sentence (with punctuation), key=value.",
        "package.module_name",
        "1234567890123456789012345678901234567890",
        "version=123.456",
        "a/b/c.module",
    ],
)
def test_refusal_keeps_ordinary_paths_urls_and_prose(value):
    loaded = config_loader.read(str(Path(__file__).resolve().parents[3]))
    assert config_loader.refusal_value(value, loaded) == config_loader.shown(value)


@pytest.fixture(autouse=True)
def _fresh_announcements():
    """Each case starts as a fresh process would: no default announced yet.
    Cleared, never reloaded, so every import name keeps one module object."""
    config_loader._ANNOUNCED.clear()
    yield
    config_loader._ANNOUNCED.clear()


def test_an_unset_key_with_a_default_takes_it_and_prints_one_line():
    buf = io.StringIO()
    got = resolve(
        {}, (_key(("a", "b"), "list_of_str", []),), _WHERE, environ={}, stream=buf
    )
    assert got == {("a", "b"): []}
    assert buf.getvalue() == (
        "[using default] a.b = []  (not set; to change it, set a.b in config/project.json)\n"
    )


def test_a_set_key_takes_its_value_and_prints_nothing():
    buf = io.StringIO()
    got = resolve(
        {"a": {"b": ["x"]}},
        (_key(("a", "b"), "list_of_str", []),),
        _WHERE,
        environ={},
        stream=buf,
    )
    assert got == {("a", "b"): ["x"]}
    assert buf.getvalue() == ""


def test_a_default_line_prints_once_per_key_per_process_under_either_import_name():
    scripts_loader = importlib.import_module("scripts.config_loader")
    assert sys.modules["config_loader"] is sys.modules["scripts.config_loader"]
    assert scripts_loader is config_loader
    from scripts import config_loader as from_package

    assert from_package is config_loader
    row = _key(("a",), "object", {"z": 1, "y": [2]})
    buf = io.StringIO()
    config_loader.resolve({}, (row,), _WHERE, environ={}, stream=buf)
    scripts_loader.resolve({}, (row,), _WHERE, environ={}, stream=buf)
    assert buf.getvalue() == (
        '[using default] a = {"y": [2], "z": 1}  (not set; to change it, set a in config/project.json)\n'
    )
    # Another file is another place to set it, so it is announced again.
    scripts_loader.resolve(
        {},
        (row._replace(file="config/practices.json"),),
        "config/practices.json",
        environ={},
        stream=buf,
    )
    assert buf.getvalue().count("[using default]") == 2
    assert buf.getvalue().endswith("set a in config/practices.json)\n")


_IMPORT_NAMES = ("config_loader", "scripts", "scripts.config_loader")


def _load_by_path():
    """The loader loaded as scripts/child_env.py `_config_loader` loads it:
    by path, under the bare name."""
    spec = importlib.util.spec_from_file_location(
        "config_loader", str(_ROOT / "scripts" / "config_loader.py")
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["config_loader"] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "first",
    [
        lambda: importlib.import_module("config_loader"),
        lambda: (
            importlib.import_module("scripts"),
            importlib.import_module("config_loader"),
        )[1],
        _load_by_path,
    ],
    ids=["bare name first", "package imported, then bare name", "loaded by path"],
)
def test_a_dotted_import_after_a_bare_one_reaches_the_same_module(monkeypatch, first):
    """`import scripts.config_loader` then `scripts.config_loader` is the
    module the bare name loaded, in whatever order the names arrive. Run on
    a fresh import state, restored afterwards, so the suite keeps one module."""
    monkeypatch.syspath_prepend(str(_ROOT))
    saved = {n: sys.modules.pop(n) for n in _IMPORT_NAMES if n in sys.modules}
    try:
        bare = first()
        importlib.import_module("scripts.config_loader")
        package = importlib.import_module("scripts")
        assert getattr(package, "config_loader", None) is bare
        assert sys.modules["scripts.config_loader"] is bare
    finally:
        for name in _IMPORT_NAMES:
            sys.modules.pop(name, None)
        sys.modules.update(saved)


def test_a_secret_default_prints_hidden_and_never_its_value():
    buf = io.StringIO()
    got = resolve(
        {},
        (_key(("api", "token"), "nonempty_str", _SENTINEL, secret=True),),
        _WHERE,
        environ={},
        stream=buf,
    )
    assert got == {("api", "token"): _SENTINEL}
    assert buf.getvalue() == (
        "[using default] api.token = <hidden>  (not set; to change it, set api.token in config/project.json)\n"
    )
    assert "SENTINEL" not in buf.getvalue()


_WRONG = (
    ("nonempty_str", 5, "integer", "a non-empty string"),
    ("int", True, "boolean", "an integer"),
    ("repo_path", "/abs/path", "string", "repo-relative"),
    ("repo_path", "a/../b", "string", "repo-relative"),
    ("list_of_str", None, "null", "a list of strings"),
    ("list_of_str", ["a", 1], "array", "a list of strings"),
    ("list_of_object", {}, "object", "a list of objects"),
    ("list_of_object", [{}, "a"], "array", "a list of objects"),
    ("number", "1", "string", "a number"),
    ("bool", 0, "integer", "true or false"),
    ("object", [], "array", "an object"),
)


@pytest.mark.parametrize("type_,value,type_name,accepted", _WRONG)
def test_a_wrong_value_fails_in_one_line_naming_key_file_type_and_accepted(
    type_, value, type_name, accepted
):
    buf = io.StringIO()
    with pytest.raises(WrongValue) as exc:
        resolve(
            {"k": {"x": value}},
            (_key(("k", "x"), type_, NONE),),
            _WHERE,
            environ={},
            stream=buf,
        )
    assert len(exc.value.lines) == 1, exc.value.lines
    (line,) = exc.value.lines
    assert line.startswith("config/project.json: k.x is %s" % type_name), line
    assert "accepted: " in line and accepted in line, line
    assert buf.getvalue() == line + "\n"
    assert exc.value.path == _WHERE


def test_a_value_out_of_its_bound_is_refused_naming_the_bound():
    bound = (lambda v: 0 < v <= 1, "0 < value <= 1")
    with pytest.raises(WrongValue) as exc:
        resolve(
            {"t": 1.5},
            (_key(("t",), "number", NONE, accepts=bound),),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )
    (line,) = exc.value.lines
    assert (
        line
        == "config/project.json: t is number 1.5; accepted: a number with 0 < value <= 1"
    ), line
    got = resolve(
        {"t": 1},
        (_key(("t",), "number", NONE, accepts=bound),),
        _WHERE,
        environ={},
        stream=io.StringIO(),
    )
    assert got == {("t",): 1}


def test_a_nullable_bounded_row_says_null_needs_no_bound():
    """The bound is on the value, not on null: "an integer, or null with a
    value >= 1" reads as a null that must be at least 1."""
    bound = (lambda v: v is None or v >= 1, "a value >= 1")
    with pytest.raises(WrongValue) as exc:
        resolve(
            {"m": 0},
            (_key(("m",), "int_or_null", NONE, accepts=bound),),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )
    (line,) = exc.value.lines
    assert line.endswith("; accepted: null, or an integer with a value >= 1"), line


def test_a_secret_set_but_wrong_never_shows_its_value():
    buf = io.StringIO()
    rows = (
        _key(("api", "token"), "int", NONE, secret=True),
        _key(("api", "name"), "int", NONE, secret=True),
    )
    with pytest.raises(WrongValue) as exc:
        resolve(
            {"api": {"token": _SENTINEL, "name": 1.5}},
            rows,
            _WHERE,
            environ={},
            stream=buf,
        )
    assert len(exc.value.lines) == 2
    for text in (str(exc.value), buf.getvalue(), "\n".join(exc.value.lines)):
        assert "SENTINEL" not in text and "1.5" not in text, text
    assert "api.token is string; accepted: an integer" in buf.getvalue()


@pytest.mark.parametrize(
    "value",
    [
        "https://user:" + _SENTINEL + "@mirror.invalid/simple",
        "https://" + _SENTINEL + "@mirror.invalid/simple",
        "//user:" + _SENTINEL + "@mirror.invalid/simple",
        "user:" + _SENTINEL + "@mirror.invalid:8080",
        # One slash, three slashes, a backslash: urllib finds no authority in
        # these, but a WHATWG parser (Node's, a browser's) reads user and
        # password from each.
        "https:/u:" + _SENTINEL + "@mirror.invalid/",
        "https:///u:" + _SENTINEL + "@mirror.invalid/",
        "https:/\\u:" + _SENTINEL + "@mirror.invalid",
        "https://u:" + _SENTINEL + "@[::1/",
        "ftp://mirror.invalid/" + _SENTINEL + "@b",
    ],
    ids=[
        "user-and-password",
        "token-as-user",
        "scheme-relative",
        "scheme-less",
        "one-slash",
        "three-slashes",
        "backslash",
        "unsplittable",
        "at-in-a-path",
    ],
)
def test_a_refused_value_holding_a_user_part_is_never_shown(value):
    """A URL key is no secret row, so its refused value is shown; a user part
    in it may be a credential, so the line says it holds one and hides it."""
    buf = io.StringIO()
    rows = (
        _key(
            ("mirror", "url"),
            "nonempty_str",
            NONE,
            accepts=(lambda v: "@" not in v, "no user part"),
        ),
    )
    with pytest.raises(WrongValue) as exc:
        resolve({"mirror": {"url": value}}, rows, _WHERE, environ={}, stream=buf)
    for text in (str(exc.value), buf.getvalue(), "\n".join(exc.value.lines)):
        assert text.count(_SENTINEL) == 0 and "mirror.invalid" not in text, text
    assert "mirror.url is string <hidden: it holds an @>" in buf.getvalue()


def test_a_refused_value_with_no_at_sign_is_still_shown():
    """The differential: a percent-encoded `%40` is no `@`, so the value shows."""
    buf = io.StringIO()
    rows = (
        _key(
            ("mirror", "url"), "str", NONE, accepts=(lambda v: False, "a supported URL")
        ),
    )
    with pytest.raises(WrongValue):
        resolve(
            {"mirror": {"url": "ftp://mirror.invalid/a%40b"}},
            rows,
            _WHERE,
            environ={},
            stream=buf,
        )
    assert '"ftp://mirror.invalid/a%40b"' in buf.getvalue(), buf.getvalue()


@pytest.mark.parametrize(
    "value",
    ["https://[::1", "https://u:" + _SENTINEL + "@[::1/", "https://h:99999/"],
    ids=["unclosed-bracket", "unclosed-bracket-with-user", "port-out-of-range"],
)
def test_a_release_url_urllib_cannot_split_is_refused_not_raised(value):
    """urlsplit and its port raise ValueError on these; the bound refuses them,
    so the caller reports exit 14 instead of a traceback."""
    buf = io.StringIO()
    path = ("secrets", "scanner", "release_url")
    with pytest.raises(WrongValue) as exc:
        resolve(
            {"secrets": {"scanner": {"release_url": value}}},
            config_loader.rows(path),
            _WHERE,
            environ={},
            stream=buf,
        )
    assert "secrets.scanner.release_url" in buf.getvalue(), buf.getvalue()
    assert (str(exc.value) + buf.getvalue()).count(_SENTINEL) == 0


def test_a_parent_that_is_not_an_object_is_one_wrong_line():
    rows = (_key(("e", "dir"), "repo_path"), _key(("e", "schema"), "repo_path"))
    with pytest.raises(WrongValue) as exc:
        resolve({"e": 5}, rows, _WHERE, environ={}, stream=io.StringIO())
    assert exc.value.lines == [
        "config/project.json: e is integer; accepted: an object holding e.dir, e.schema"
    ]


def test_every_missing_required_key_is_listed_sorted_before_it_raises():
    rows = (_key(("z", "a"), "str"), _key(("b",), "int"), _key(("m", "q"), "object"))
    buf = io.StringIO()
    with pytest.raises(NotSet) as exc:
        resolve({}, rows, _WHERE, environ={}, stream=buf)
    assert exc.value.keys == [("b",), ("m", "q"), ("z", "a")]
    assert buf.getvalue() == (
        "[not set] b  (required, no default; set b in config/project.json)\n"
        "[not set] m.q  (required, no default; set m.q in config/project.json)\n"
        "[not set] z.a  (required, no default; set z.a in config/project.json)\n"
    )
    assert exc.value.lines == buf.getvalue().splitlines()


def test_a_wrong_and_a_missing_key_write_every_line_and_raise_wrong_value():
    rows = (_key(("b",), "int"), _key(("a",), "str"))
    buf = io.StringIO()
    with pytest.raises(WrongValue) as exc:
        resolve({"a": 1}, rows, _WHERE, environ={}, stream=buf)
    assert buf.getvalue().splitlines() == [
        "config/project.json: a is integer; accepted: a string",
        "[not set] b  (required, no default; set b in config/project.json)",
    ]
    assert exc.value.lines == buf.getvalue().splitlines()
    assert isinstance(exc.value, ConfigError)


def test_a_nullable_rows_bound_is_the_strings_and_null_stands_apart():
    """The bound judges the string, never null, so the line says null first
    and puts the bound on the string alone."""
    bound = (lambda v: v is None or v == "ok", "the word ok")
    with pytest.raises(WrongValue) as exc:
        resolve(
            {"t": "bad"},
            (_key(("t",), "nonempty_str_or_null", None, accepts=bound),),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )
    (line,) = exc.value.lines
    assert line.endswith("; accepted: null, or a non-empty string with the word ok"), (
        line
    )


def test_a_wrong_type_on_a_nullable_bounded_row_names_the_type_alone():
    bound = (lambda v: v is None or v == "ok", "the word ok")
    with pytest.raises(WrongValue) as exc:
        resolve(
            {"t": 3},
            (_key(("t",), "nonempty_str_or_null", None, accepts=bound),),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )
    (line,) = exc.value.lines
    assert line.endswith("; accepted: a non-empty string, or null"), line


@pytest.mark.parametrize("value", [None, "", "~", "null", "Null", "NULL", "nUlL"])
def test_a_null_spelling_is_every_way_yaml_writes_null(value):
    """YAML reads `null`, `Null`, `NULL`, `~` and an empty value as null; any
    letter case of `null` counts, as `TBD` does, so none can be an owner."""
    assert config_loader.is_null_spelling(value)


@pytest.mark.parametrize("value", ["ops", "nullable", "TBD", "~ops", "none", 0])
def test_a_word_that_only_looks_like_null_is_not_a_null_spelling(value):
    assert not config_loader.is_null_spelling(value)


def test_null_is_set_and_refused_unless_the_type_admits_it():
    with pytest.raises(WrongValue):
        resolve(
            {"a": None},
            (_key(("a",), "object", {}),),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )
    buf = io.StringIO()
    got = resolve(
        {"a": None},
        (_key(("a",), "object_or_null", {}),),
        _WHERE,
        environ={},
        stream=buf,
    )
    assert got == {("a",): None} and buf.getvalue() == ""


def test_resolve_is_pure_and_idempotent():
    loaded = {"a": {"b": ["x"]}, "c": 2}
    environ = {"V": "from-env"}
    rows = (
        _key(("a", "b"), "list_of_str", []),
        _key(("d",), "object", {"k": [1]}),
        _key(("e",), "nonempty_str", "file", env_name="V"),
    )
    runs = []
    for _ in range(2):
        config_loader._ANNOUNCED.clear()
        given, env_copy = copy.deepcopy(loaded), dict(environ)
        buf = io.StringIO()
        got = resolve(given, rows, _WHERE, environ=env_copy, stream=buf)
        assert given == loaded and env_copy == environ
        runs.append((got, buf.getvalue()))
    assert runs[0] == runs[1]
    got = runs[0][0]
    got[("d",)]["k"].append(2)
    got[("a", "b")].append("y")
    assert rows[1].default == {"k": [1]}, "resolve handed out the table's own default"
    assert loaded["a"]["b"] == ["x"]


def test_the_environment_wins_only_for_a_row_that_names_a_variable():
    row = _key(("m",), "nonempty_str", NONE, env_name="X")
    quiet = io.StringIO()
    assert resolve({"m": "f"}, (row,), _WHERE, environ={"X": "e"}, stream=quiet) == {
        ("m",): "e"
    }
    # An empty value is not set, as evals/_run.py reads a credential.
    assert resolve({"m": "f"}, (row,), _WHERE, environ={"X": ""}, stream=quiet) == {
        ("m",): "f"
    }
    plain = _key(("m",), "nonempty_str", NONE)
    assert resolve(
        {"m": "f"}, (plain,), _WHERE, environ={"m": "e", "X": "e"}, stream=quiet
    ) == {("m",): "f"}
    assert quiet.getvalue() == ""


def test_a_variable_only_row_names_the_environment_as_where_to_set_it():
    row = _key(
        ("ONLY_VAR",), "nonempty_str_or_null", None, env_name="ONLY_VAR", file=None
    )
    buf = io.StringIO()
    assert resolve({"ONLY_VAR": "ignored"}, (row,), _WHERE, environ={}, stream=buf) == {
        ("ONLY_VAR",): None
    }
    assert buf.getvalue() == (
        "[using default] ONLY_VAR = null  (not set; to change it, set ONLY_VAR in the environment)\n"
    )
    assert resolve({}, (row,), _WHERE, environ={"ONLY_VAR": "v"}, stream=buf) == {
        ("ONLY_VAR",): "v"
    }


def test_a_wrong_value_names_the_place_it_was_read_from():
    """A value read from a variable is blamed on the environment and the
    variable, never on the file, whether or not the row also lives in it."""
    only = _key(
        ("ONLY_VAR",), "nonempty_str_or_null", None, env_name="ONLY_VAR", file=None
    )
    both = _key(("m",), "nonempty_str", NONE, env_name="X")
    cases = (
        (only, {}, {"ONLY_VAR": "   "}, 'the environment: ONLY_VAR is string "   "'),
        (both, {"m": "f"}, {"X": "   "}, 'the environment: X is string "   "'),
        (both, {"m": "   "}, {}, 'config/project.json: m is string "   "'),
    )
    for row, loaded, environ, expected in cases:
        buf = io.StringIO()
        with pytest.raises(WrongValue) as raised:
            resolve(loaded, (row,), _WHERE, environ=environ, stream=buf)
        assert raised.value.lines == [buf.getvalue().rstrip("\n")]
        assert raised.value.lines[0].startswith(expected + "; accepted: "), (
            raised.value.lines
        )


def test_env_reads_a_declared_variable_and_refuses_an_undeclared_one():
    declared = sorted({k.env for k in KEYS if k.env})
    assert declared, "no KEYS row names a variable -- zero items"
    name = declared[0]
    assert env(name, environ={name: "v"}) == "v"
    assert env(name, environ={name: ""}) is None
    assert env(name, environ={}) is None
    manifest = json.loads((_ROOT / CONFIG_FILE).read_text(encoding="utf-8"))
    credential = sorted(manifest["models"]["credential_env"].values())[0][0]
    assert env(credential, environ={credential: "s"}, root=str(_ROOT)) == "s"
    with pytest.raises(ConfigError) as exc:
        env(
            "KEEL_UNDECLARED_FOR_TEST",
            environ={"KEEL_UNDECLARED_FOR_TEST": "undeclared-value-sentinel"},
            root=str(_ROOT),
        )
    assert "KEEL_UNDECLARED_FOR_TEST" in str(exc.value)
    assert "undeclared-value-sentinel" not in str(exc.value)


@pytest.mark.parametrize("keep_empty", [False, True])
@pytest.mark.parametrize("value", [None, "", "v"])
@pytest.mark.parametrize("declaration", ["row", "config"])
def test_env_preserves_empty_only_when_requested(
    tmp_path, keep_empty, value, declaration
):
    name = sorted(k.env for k in KEYS if k.env)[0]
    if declaration == "config":
        name = "A_RUN_DATE"
        (tmp_path / "config").mkdir()
        (tmp_path / CONFIG_FILE).write_text(
            json.dumps({"evidence": {"run_date": {"env": name}}}), encoding="utf-8"
        )
    environ = {} if value is None else {name: value}
    assert env(name, environ=environ, root=str(tmp_path)) == (value or None)
    assert env(name, environ=environ, root=str(tmp_path), keep_empty=keep_empty) == (
        value if keep_empty else value or None
    )


def test_the_declared_variables_are_derived_from_the_config():
    manifest = json.loads((_ROOT / CONFIG_FILE).read_text(encoding="utf-8"))
    got = config_loader.declared_variables(manifest)
    expected = {manifest["evidence"]["run_date"]["env"]}
    expected |= {
        n for names in manifest["models"]["credential_env"].values() for n in names
    }
    expected |= set(manifest["e2e"]["mcp_env"])
    expected |= set(manifest["make_targets"]["unattended_vars"]) | set(
        manifest["make_targets"]["gate_vars"]
    )
    expected |= {
        n
        for a in manifest["launcher"]["farm"]["adapters"].values()
        for n in a.get("inside_env", [])
    }
    assert expected, "no variable derived -- zero items"
    assert got == tuple(sorted(expected))
    assert config_loader.declared_variables({}) == ()
    with pytest.raises(WrongValue):
        config_loader.declared_variables({"make_targets": {"gate_vars": "PY"}})


def test_rows_returns_the_declared_rows_and_refuses_an_undeclared_path():
    first = KEYS[0]
    assert config_loader.rows(first.path) == (first,)
    with pytest.raises(KeyError):
        config_loader.rows(("no", "such", "key"))


def test_resolve_refuses_a_table_it_cannot_judge():
    with pytest.raises(ValueError):
        resolve(
            {},
            (_key(("a",), "str"), _key(("a",), "str")),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )
    with pytest.raises(ValueError):
        resolve(
            {},
            (_key(("a",), "no_such_type"),),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )
    with pytest.raises(ValueError):
        resolve(
            {},
            (_key(("a",), "str"), _key(("b",), "str", file="config/practices.json")),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )


def _get(mapping, path):
    for part in path:
        if not isinstance(mapping, dict) or part not in mapping:
            return NONE
        mapping = mapping[part]
    return mapping


def test_the_key_table_is_well_formed():
    assert len(KEYS) > 0, "no declared key -- zero items"
    paths = [k.path for k in KEYS]
    assert len(set(paths)) == len(paths), "a key is declared twice"
    assert list(KEYS) == sorted(KEYS, key=lambda k: k.path), (
        "KEYS is not sorted by path"
    )
    manifest = json.loads((_ROOT / CONFIG_FILE).read_text(encoding="utf-8"))
    credential_names = {
        n for names in manifest["models"]["credential_env"].values() for n in names
    }
    for k in KEYS:
        assert (
            isinstance(k.path, tuple)
            and k.path
            and all(isinstance(p, str) and p for p in k.path)
        ), k
        assert k.type in config_loader.TYPES, k
        assert k.meaning.strip(), k
        assert k.required is (k.default is NONE), k
        if k.default is not NONE:
            assert config_loader.TYPES[k.type][0](k.default), k
        if k.env is not None:
            assert k.env not in credential_names or k.secret, k
            assert k.type in config_loader.ENV_TYPES, k
        if k.file is None:
            assert k.env is not None, "%s has no file and no variable to read" % (
                k.path,
            )
        else:
            assert k.file in config_loader.PROJECT_READS, k
        if k.file == CONFIG_FILE and k.required:
            assert _get(manifest, k.path) is not NONE, (
                "%s is required and keel's config lacks it" % (k.path,)
            )


# Audited against config/project.json.jinja and copier.yml: this object can
# disappear for an answer, so none of its descendants can be mandatory.
_COPIER_OPTIONAL_SUBTREES = (("layers", "frontend"),)


def test_the_loader_tolerates_exactly_the_audited_optional_subtrees():
    """A subtree the loader tolerates as null but this audit omits would have
    its rows unchecked by the two tests below, and an audited subtree the
    loader does not tolerate would refuse a generated project."""
    audited = frozenset((CONFIG_FILE, subtree) for subtree in _COPIER_OPTIONAL_SUBTREES)
    assert audited == config_loader._NULLABLE_SUBTREES


@pytest.mark.parametrize("subtree", _COPIER_OPTIONAL_SUBTREES)
def test_copier_optional_subtrees_have_no_required_rows(subtree):
    rows = [
        k for k in KEYS if k.file == CONFIG_FILE and k.path[: len(subtree)] == subtree
    ]
    assert rows, "no rows under the optional subtree"
    assert not [k.path for k in rows if k.required]


@pytest.mark.parametrize("subtree", _COPIER_OPTIONAL_SUBTREES)
@pytest.mark.parametrize("state", ["absent", "null", "empty"])
def test_every_row_under_an_optional_subtree_resolves_its_default(subtree, state):
    manifest = config_loader.read(str(_ROOT))
    parent = manifest
    for part in subtree[:-1]:
        parent = parent[part]
    if state == "absent":
        parent.pop(subtree[-1], None)
    else:
        parent[subtree[-1]] = None if state == "null" else {}
    before = copy.deepcopy(manifest)
    rows = tuple(
        k for k in KEYS if k.file == CONFIG_FILE and k.path[: len(subtree)] == subtree
    )
    buf = io.StringIO()
    got = resolve(manifest, rows, CONFIG_FILE, environ={}, stream=buf)
    assert got == {k.path: k.default for k in rows}
    assert manifest == before
    assert buf.getvalue().count("[using default]") == len(rows)
    assert "[not set]" not in buf.getvalue()


@pytest.mark.parametrize("value", [None, 5, [], "disabled"])
def test_an_undeclared_nullable_parent_is_still_refused(value):
    with pytest.raises(WrongValue, match="accepted: an object"):
        resolve(
            {"e": value},
            (_key(("e", "child"), "int", 10),),
            CONFIG_FILE,
            environ={},
            stream=io.StringIO(),
        )


@pytest.mark.parametrize("value", [5, [], "disabled"])
def test_an_optional_subtree_still_refuses_a_non_object_value(value):
    with pytest.raises(WrongValue, match="layers.frontend is"):
        resolve(
            {"layers": {"frontend": value}},
            config_loader.rows(
                ("layers", "frontend", "browser_probe", "timeout_seconds")
            ),
            CONFIG_FILE,
            environ={},
            stream=io.StringIO(),
        )


def test_keels_credential_rows_are_secret_variable_only_rows():
    """Every name config/project.json models.credential_env lists is a
    credential, so each has a variable-only row marked secret with no default;
    resolving one that is set never shows its value."""
    manifest = json.loads((_ROOT / CONFIG_FILE).read_text(encoding="utf-8"))
    names = sorted(
        {n for group in manifest["models"]["credential_env"].values() for n in group}
    )
    assert names, "models.credential_env names no variable -- zero items"
    by_env = {k.env: k for k in KEYS if k.env is not None}
    for name in names:
        row = by_env.get(name)
        assert row is not None, "%s has no KEYS row" % name
        assert row.path == (name,) and row.file is None, row
        assert row.secret is True and row.default is None, row
    buf = io.StringIO()
    got = resolve({}, [by_env[names[0]]], _WHERE, environ={}, stream=buf)
    assert got == {(names[0],): None}
    assert buf.getvalue() == (
        "[using default] %s = <hidden>  (not set; to change it, set %s in "
        "the environment)\n" % (names[0], names[0])
    )
    buf = io.StringIO()
    got = resolve(
        {}, [by_env[names[0]]], _WHERE, environ={names[0]: _SENTINEL}, stream=buf
    )
    assert got == {(names[0],): _SENTINEL} and buf.getvalue() == ""


def test_keels_own_config_resolves_every_file_row_silently():
    rows = tuple(k for k in KEYS if k.file == CONFIG_FILE)
    assert rows, "no row reads config/project.json -- zero items"
    manifest = json.loads((_ROOT / CONFIG_FILE).read_text(encoding="utf-8"))
    buf = io.StringIO()
    got = resolve(manifest, rows, CONFIG_FILE, environ={}, stream=buf)
    # Keel supplies every value; a generated project without a frontend uses
    # exactly the declared defaults for that omitted (or null) object.
    expected = ""
    if manifest["layers"].get("frontend") is None:
        for row in rows:
            if row.path[:2] == ("layers", "frontend"):
                name = ".".join(row.path)
                expected += (
                    f"[using default] {name} = {json.dumps(row.default)}  "
                    f"(not set; to change it, set {name} in {CONFIG_FILE})\n"
                )
    assert buf.getvalue() == expected
    assert set(got) == {k.path for k in rows}


def test_the_loader_parses_on_the_oldest_hook_interpreter_and_imports_only_the_stdlib():
    path = _ROOT / "scripts" / "config_loader.py"
    assert gate_scope._too_new_syntax(path) == []
    assert gate_scope._old_python_safe(path)


_AGENT_ROWS = (
    ("agents", "editable_names"),
    ("agents", "protected_names"),
    ("agents", "protected_paths"),
)


def _agents_block():
    manifest = json.loads((_ROOT / CONFIG_FILE).read_text(encoding="utf-8"))
    return manifest["agents"]


@pytest.mark.parametrize(
    "path, value",
    [
        (("agents", "protected_paths"), {}),
        (("agents", "protected_paths"), {"scripts": " "}),
        (("agents", "protected_paths"), {"src/../scripts": "a reason"}),
        (("agents", "protected_paths"), {"/scripts": "a reason"}),
        (("agents", "protected_paths"), {"scripts/": "a reason"}),
        (("agents", "protected_paths"), {"scripts": 1}),
        (("agents", "protected_paths"), ["scripts"]),
        (("agents", "protected_names"), {}),
        (("agents", "protected_names"), {"sub/Makefile": "a reason"}),
        (("agents", "protected_names"), {"..": "a reason"}),
        (("agents", "protected_names"), {"Makefile": ""}),
        (("agents", "editable_names"), {"docs/README.md": "a reason"}),
        (("agents", "editable_names"), {"README.md": " "}),
        (("agents", "editable_names"), {".": "a reason"}),
    ],
)
def test_the_agents_policy_rows_refuse_an_empty_or_unreasoned_map(path, value):
    block = _agents_block()
    block[path[1]] = value
    rows = config_loader.rows(*_AGENT_ROWS)
    with pytest.raises(WrongValue) as exc:
        resolve({"agents": block}, rows, _WHERE, environ={}, stream=io.StringIO())
    (line,) = exc.value.lines
    assert line.startswith("%s: %s is " % (_WHERE, ".".join(path))), line


def test_an_empty_carve_out_is_the_strict_setting_and_resolves():
    """editable_names only lifts protection, so an empty map is the setting
    with no carve-out, never a vacuous policy; and a glob over a name is a
    name, so `*.test.*` is accepted where `sub/x` is not."""
    block = _agents_block()
    block["editable_names"] = {}
    block["protected_names"] = dict(block["protected_names"], **{"*.test.*": "r"})
    rows = config_loader.rows(*_AGENT_ROWS)
    got = resolve({"agents": block}, rows, _WHERE, environ={}, stream=io.StringIO())
    assert got[("agents", "editable_names")] == {}
    assert got[("agents", "protected_names")]["*.test.*"] == "r"


def test_the_agents_policy_rows_are_required_and_the_templates_block_resolves():
    rows = config_loader.rows(*_AGENT_ROWS)
    assert all(k.required and k.file == CONFIG_FILE for k in rows), rows
    with pytest.raises(NotSet) as exc:
        resolve({}, rows, _WHERE, environ={}, stream=io.StringIO())
    assert exc.value.keys == list(_AGENT_ROWS)
    block = _agents_block()
    buf = io.StringIO()
    got = resolve({"agents": block}, rows, _WHERE, environ={}, stream=buf)
    assert buf.getvalue() == ""
    assert got[("agents", "protected_paths")] == block["protected_paths"]
    assert all(got[p] for p in _AGENT_ROWS), "an empty policy map -- zero items"


# Past threading.TIMEOUT_MAX a thread wait on the value raises OverflowError,
# so each seconds key stops there.
_SECONDS_KEYS = (
    ("models", "timeout_seconds"),
    ("tests", "child_timeout_seconds"),
    ("transports", "serve", "shutdown_grace_seconds"),
)


def _nested(path, value):
    block = value
    for part in reversed(path):
        block = {part: block}
    return block


@pytest.mark.parametrize(
    "path, value",
    [
        (("models", "timeout_seconds"), {"a": threading.TIMEOUT_MAX * 2}),
        (("models", "timeout_seconds"), {}),
        (("tests", "child_timeout_seconds"), int(threading.TIMEOUT_MAX) + 1),
        (("transports", "serve", "shutdown_grace_seconds"), threading.TIMEOUT_MAX * 2),
    ],
)
def test_a_seconds_limit_no_thread_wait_takes_is_refused_by_its_key(path, value):
    assert path in _SECONDS_KEYS
    with pytest.raises(WrongValue) as exc:
        resolve(
            _nested(path, value),
            config_loader.rows(path),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )
    (line,) = exc.value.lines
    assert line.startswith("%s: %s is " % (_WHERE, ".".join(path))), line
    assert "TIMEOUT_MAX" in line, line


@pytest.mark.parametrize(
    "path, value",
    [
        (("models", "timeout_seconds"), {"a": threading.TIMEOUT_MAX}),
        (("tests", "child_timeout_seconds"), int(threading.TIMEOUT_MAX)),
        (("transports", "serve", "shutdown_grace_seconds"), threading.TIMEOUT_MAX),
    ],
)
def test_a_seconds_limit_at_timeout_max_is_kept(path, value):
    got = resolve(
        _nested(path, value),
        config_loader.rows(path),
        _WHERE,
        environ={},
        stream=io.StringIO(),
    )
    assert got == {path: value}


@pytest.mark.parametrize(
    "entry",
    [
        "old reason",
        {"reason": "", "sites": 1},
        {"reason": "   ", "sites": 1},
        {"reason": "a reason"},
        {"reason": "a reason", "sites": 0},
        {"reason": "a reason", "sites": -1},
        {"reason": "a reason", "sites": True},
        {"reason": "a reason", "sites": "1"},
        {"reason": "a reason", "sites": 1, "extra": 1},
    ],
)
def test_root_config_excuses_require_a_reason_and_positive_site_count(entry):
    path = ("tests", "root_config", "excused")
    with pytest.raises(WrongValue, match=r"tests\.root_config\.excused"):
        resolve(
            _nested(path, {"scripts/cli.py:plan": entry}),
            config_loader.rows(path),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )


@pytest.mark.parametrize(
    "value", [{}, {"scripts/cli.py:plan": {"reason": "why", "sites": 2}}]
)
def test_root_config_excuses_accept_counted_entries_and_the_empty_map(value):
    path = ("tests", "root_config", "excused")
    got = resolve(
        _nested(path, value),
        config_loader.rows(path),
        _WHERE,
        environ={},
        stream=io.StringIO(),
    )
    assert got[path] == value


def test_a_refused_map_names_each_entry_it_refuses():
    path = ("models", "timeout_seconds")
    with pytest.raises(WrongValue) as exc:
        resolve(
            _nested(path, {"good": 5, "zero": 0, "huge": 1e10 * 1e10}),
            config_loader.rows(path),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )
    (line,) = exc.value.lines
    assert line.endswith('; refused entries: "huge", "zero"'), line


_SERVED = ("corpus", "served_visibilities")


def _root_with(tmp_path, block):
    """A project root whose config/project.json holds *block* and nothing else."""
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(json.dumps(block), "utf-8")
    return str(tmp_path)


def test_the_served_levels_default_to_public_and_internal_and_say_so(tmp_path):
    stream = io.StringIO()
    got = config_loader.served_visibilities(_root_with(tmp_path, {}), stream=stream)
    assert got == frozenset({"public", "internal"})
    assert stream.getvalue().startswith(
        '[using default] corpus.served_visibilities = ["public", "internal"]'
    ), stream.getvalue()


def test_the_served_levels_are_the_configured_list(tmp_path):
    root = _root_with(tmp_path, {"corpus": {"served_visibilities": ["public"]}})
    assert config_loader.served_visibilities(root, stream=io.StringIO()) == frozenset(
        {"public"}
    )


@pytest.mark.parametrize(
    "value",
    [["public", "secret"], ["unreadable-readme"], ["public", "public"], "public"],
)
def test_a_served_level_outside_the_vocabulary_is_refused(tmp_path, value):
    """The corpus's unreadable-readme marker is outside the vocabulary on
    purpose, so no configuration can ask for the nodes it marks; a repeated
    member is a typo, and a bare string is not a list."""
    root = _root_with(tmp_path, {"corpus": {"served_visibilities": value}})
    with pytest.raises(WrongValue) as exc:
        config_loader.served_visibilities(root, stream=io.StringIO())
    assert "corpus.served_visibilities" in str(exc.value)


@pytest.mark.parametrize(
    "value, ending",
    [
        (["public", "secret"], '; refused members: "secret"'),
        (["unreadable-readme"], '; refused members: "unreadable-readme"'),
        (["secret", "public", "hush", "secret"], '; refused members: "secret", "hush"'),
        (["public", None], "; accepted: a list of strings"),
        (["public", "internal", "public"], '; repeated members: "public"'),
        (None, "; accepted: a list of strings"),
    ],
    ids=["unknown", "marker", "each-once", "null-member", "repeated", "null"],
)
def test_a_refused_served_level_names_the_member_it_refuses(tmp_path, value, ending):
    """The line names each member the list is refused for, once each in
    the order written, rather than only `is array`, and a null is named
    once, by its type."""
    root = _root_with(tmp_path, {"corpus": {"served_visibilities": value}})
    with pytest.raises(WrongValue) as exc:
        config_loader.served_visibilities(root, stream=io.StringIO())
    (line,) = exc.value.lines
    assert line.endswith(ending), line
    if value is None:
        assert line.count("null") == 1, line


def test_a_list_refused_as_a_whole_names_no_member():
    """A bound on the whole list (here: not empty) refuses no single member,
    so the line names none."""
    bound = (lambda v: bool(v), "at least one member")
    with pytest.raises(WrongValue) as exc:
        resolve(
            {"k": {"x": []}},
            (_key(("k", "x"), "list_of_str", NONE, accepts=bound),),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )
    (line,) = exc.value.lines
    assert line.endswith("; accepted: a list of strings with at least one member"), line


_AT_MEMBER = "https://u:" + _SENTINEL + "@mirror.invalid"


@pytest.mark.parametrize(
    "value, bound, ending",
    [
        (
            ["public", _AT_MEMBER],
            lambda v: all(m == "public" for m in v),
            "; refused members: <hidden: it holds an @>",
        ),
        (
            [_AT_MEMBER, _AT_MEMBER],
            lambda v: len(v) == len(set(v)),
            "; repeated members: <hidden: it holds an @>",
        ),
    ],
    ids=["refused", "repeated"],
)
def test_a_named_member_holding_an_at_is_never_shown(value, bound, ending):
    """A member the line names is a refused string like any other, so one
    holding an `@` is hidden as a refused value is."""
    rows = (_key(("k", "x"), "list_of_str", NONE, accepts=(bound, "a bound")),)
    buf = io.StringIO()
    with pytest.raises(WrongValue) as exc:
        resolve({"k": {"x": value}}, rows, _WHERE, environ={}, stream=buf)
    for text in (str(exc.value), buf.getvalue(), "\n".join(exc.value.lines)):
        assert _SENTINEL not in text and "mirror.invalid" not in text, text
    (line,) = exc.value.lines
    assert line.endswith(ending), line


def test_a_named_map_entry_holding_an_at_is_never_shown():
    """An entry name the line names is written by the project too, so one
    holding an `@` is hidden as a refused value is."""
    path = ("models", "timeout_seconds")
    with pytest.raises(WrongValue) as exc:
        resolve(
            _nested(path, {"good": 5, _AT_MEMBER: 0}),
            config_loader.rows(path),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )
    (line,) = exc.value.lines
    assert _SENTINEL not in line and "mirror.invalid" not in line, line
    assert line.endswith("; refused entries: <hidden: it holds an @>"), line


_VIS = ("corpus", "served_visibilities")
_HID = "<hidden: it holds an @>"


def _deep(value, depth):
    for _ in range(depth):
        value = [value]
    return value


@pytest.fixture
def rendering_depth():
    # Direct callers can supply values built in code without going through read.
    return lambda: config_loader.JSON_MAX_DEPTH + 1


def test_shown_hides_a_value_too_deep_for_canonical_json(rendering_depth):
    value = _deep("leaf", rendering_depth())
    assert config_loader.shown(value) == "<hidden: nested too deep to show>"


def test_shown_rendering_failure_never_echoes_the_exception(monkeypatch):
    def recursive_canonical(value):
        raise RecursionError(_SENTINEL)

    monkeypatch.setattr(config_loader, "_canonical", recursive_canonical)
    assert config_loader.shown("leaf") == "<hidden: nested too deep to show>"
    assert config_loader.shown("leaf", bare=True) == "leaf"


def test_quoted_hides_a_value_too_deep_for_repr(rendering_depth):
    value = _deep("leaf", rendering_depth())
    assert config_loader.quoted(value) == "<hidden: nested too deep to show>"


class _RecursiveReprString(str):
    __slots__ = ()

    def __repr__(self):
        raise RecursionError(_SENTINEL)


def test_quoted_wraps_a_string_rendering_fallback_in_single_quotes():
    assert config_loader.quoted(_RecursiveReprString("leaf")) == (
        "'<hidden: nested too deep to show>'"
    )


@pytest.mark.parametrize("renderer", ["shown", "quoted"])
@pytest.mark.parametrize("shape", ["string", "deep-value", "deep-key"])
def test_at_redaction_precedes_either_rendering_fallback(
    monkeypatch, rendering_depth, renderer, shape
):
    def must_not_render(value):
        raise AssertionError("redaction must precede rendering")

    monkeypatch.setattr(config_loader, "_canonical", must_not_render)
    text = _RecursiveReprString(_SENTINEL + "@host")
    depth = rendering_depth()
    value = {
        "string": text,
        "deep-value": _deep(text, depth),
        "deep-key": _deep({text: "leaf"}, depth),
    }[shape]
    expected = "'%s'" % _HID if renderer == "quoted" and shape == "string" else _HID
    assert getattr(config_loader, renderer)(value) == expected


def test_type_refusal_omits_deep_members(rendering_depth):
    depth = rendering_depth()
    first = _deep("leaf", depth)
    second = _deep("leaf", depth)
    buf = io.StringIO()
    with pytest.raises(WrongValue) as caught:
        resolve(
            {"members": [first, second, first, [], [], second]},
            (_key(("members",), "list_of_str"),),
            _WHERE,
            environ={},
            stream=buf,
        )
    assert caught.value.lines == [
        "config/project.json: members is array; accepted: a list of strings"
    ]
    assert buf.getvalue() == caught.value.lines[0] + "\n"


def test_type_refusal_omits_shallow_members():
    with pytest.raises(WrongValue) as caught:
        resolve(
            {"members": [{"z": 1, "a": []}, {"a": [], "z": 1}, [], []]},
            (_key(("members",), "list_of_str"),),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )
    assert caught.value.lines == [
        "config/project.json: members is array; accepted: a list of strings"
    ]


def test_repeated_deep_members_use_identity_for_counts(monkeypatch, rendering_depth):
    # A permissive row reaches repetition accounting with unrenderable members;
    # the ordinary list-of-strings row would refuse each member first.
    monkeypatch.setitem(
        config_loader.TYPES, "list_of_str", (lambda v: isinstance(v, list), "a list")
    )
    bound = (lambda v: len(v) == len({id(m) for m in v}), "each identity once")
    depth = rendering_depth()
    first = _deep("leaf", depth)
    second = _deep("leaf", depth)
    third = _deep("leaf", depth)
    with pytest.raises(WrongValue) as caught:
        resolve(
            {"members": [first, second, first, third, second]},
            (_key(("members",), "list_of_str", accepts=bound),),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )
    assert caught.value.lines == [
        "config/project.json: members is array; accepted: a list with "
        "each identity once; repeated members: <hidden: nested too deep to show>, "
        "<hidden: nested too deep to show>"
    ]


@pytest.mark.parametrize("where", [CONFIG_FILE, config_loader.PRACTICES_FILE])
def test_a_configured_copy_refuses_recursion_naming_source_and_key(
    rendering_depth, where
):
    value = {"leaf": _deep(_SENTINEL, rendering_depth())}
    buf = io.StringIO()
    with pytest.raises(WrongValue) as caught:
        resolve(
            {"nested": value},
            (_key(("nested",), "object", file=where),),
            where,
            environ={},
            stream=buf,
        )
    assert caught.value.path == where
    assert len(caught.value.lines) == 1
    line = caught.value.lines[0]
    assert line.startswith(where + ": nested ")
    assert "nested too deep to copy" in line
    assert _SENTINEL not in line and "maximum recursion" not in line
    assert buf.getvalue() == line + "\n"


def test_a_deep_default_still_raises_at_its_copy(rendering_depth):
    row = _key(("nested",), "object", {"leaf": _deep("leaf", rendering_depth())})
    buf = io.StringIO()
    with pytest.raises(RecursionError):
        resolve({}, (row,), _WHERE, environ={}, stream=buf)
    assert buf.getvalue() == ""


class _RecursiveCopyObject(dict):
    __slots__ = ()

    def __deepcopy__(self, memo):
        raise RecursionError(_SENTINEL + "@host")


def test_copy_refusal_omits_exception_text_and_still_names_other_faults():
    buf = io.StringIO()
    with pytest.raises(WrongValue) as caught:
        resolve(
            {"nested": _RecursiveCopyObject()},
            (_key(("nested",), "object"), _key(("missing",), "str")),
            _WHERE,
            environ={},
            stream=buf,
        )
    assert len(caught.value.lines) == 2
    assert caught.value.lines[0].startswith(_WHERE + ": nested ")
    assert caught.value.lines[1].startswith("[not set] missing ")
    assert _SENTINEL not in str(caught.value) + buf.getvalue()
    assert caught.value.__context__ is None


def _said(call):
    """Every channel a loader message reaches when *call* raises ConfigError:
    the exception, its lines and the stream it was handed."""
    buf = io.StringIO()
    with pytest.raises(ConfigError) as exc:
        call(buf)
    return "\n".join([str(exc.value), "\n".join(exc.value.lines), buf.getvalue()])


def _refused(path, value, rows=None, environ=None):
    rows = config_loader.rows(path) if rows is None else rows
    return lambda tmp_path: _said(
        lambda buf: resolve(
            _nested(path, value), rows, _WHERE, environ=environ or {}, stream=buf
        )
    )


def _parsed(text):
    def run(tmp_path):
        (tmp_path / "config").mkdir()
        (tmp_path / CONFIG_FILE).write_text(text, "utf-8")
        return _said(lambda buf: config_loader.read(str(tmp_path)))

    return run


def _declared(adapter):
    block = {"launcher": {"farm": {"adapters": {adapter: {"inside_env": 5}}}}}
    return lambda tmp_path: _said(lambda buf: config_loader.declared_variables(block))


_UNIQUE = (lambda v: len(v) == len(set(v)), "each member once")
# Far past any walk that stops early, and still fast: the walk is linear.
_WIDE = 10000
_DUPLICATE = '{"%s": 1, "%s": 2}' % (_AT_MEMBER, _AT_MEMBER)
_SHOWN_AT_CASES = (
    (
        "wrong value, a string, from the file",
        _refused(("k", "x"), _AT_MEMBER, (_key(("k", "x"), "int"),)),
        "config/project.json: k.x is string;",
    ),
    (
        "wrong value, a string, from a variable",
        _refused(
            ("k", "x"),
            1,
            (_key(("k", "x"), "int", env_name="KEEL_T"),),
            {"KEEL_T": _AT_MEMBER},
        ),
        "the environment: KEEL_T is string;",
    ),
    (
        "refused member, a string",
        _refused(_VIS, ["public", _AT_MEMBER]),
        "; refused members: %s\n" % _HID,
    ),
    (
        "refused member, a list holding one",
        _refused(_VIS, ["public", [_AT_MEMBER]]),
        "; accepted: a list of strings\n",
    ),
    (
        "refused member, a list inside a list",
        _refused(_VIS, ["public", [["x", [_AT_MEMBER]]]]),
        "; accepted: a list of strings\n",
    ),
    (
        "refused member, nested fifty deep",
        _refused(_VIS, ["public", _deep(_AT_MEMBER, 50)]),
        "; accepted: a list of strings\n",
    ),
    (
        "refused member, an object value holding one",
        _refused(_VIS, ["public", {"u": [1, {"v": _AT_MEMBER}]}]),
        "; accepted: a list of strings\n",
    ),
    (
        "refused member, an object key holding one",
        _refused(_VIS, ["public", {"a": {_AT_MEMBER: 1}}]),
        "; accepted: a list of strings\n",
    ),
    (
        "refused member, an object holding one in a later key",
        _refused(_VIS, ["public", {"a": 1, "b": 2, _AT_MEMBER: 3}]),
        "; accepted: a list of strings\n",
    ),
    (
        "refused member, an object holding one in a middle value",
        _refused(_VIS, ["public", {"a": 1, "b": _AT_MEMBER, "c": 3}]),
        "; accepted: a list of strings\n",
    ),
    (
        "refused member, a list wider than any cut-off, one first",
        _refused(_VIS, ["public", [_AT_MEMBER] + ["x"] * _WIDE]),
        "; accepted: a list of strings\n",
    ),
    (
        "refused member, a list wider than any cut-off, one last",
        _refused(_VIS, ["public", ["x"] * _WIDE + [_AT_MEMBER]]),
        "; accepted: a list of strings\n",
    ),
    (
        "refused members, harmless ones beside it still show",
        _refused(_VIS, ["public", 7, {"u": _AT_MEMBER}, [], {}, [["x"]]]),
        "corpus.served_visibilities is array; accepted: a list of strings\n",
    ),
    (
        "repeated members, a harmless one beside it still shows",
        _refused(
            ("k", "x"),
            ["a", _AT_MEMBER, "a", _AT_MEMBER],
            (_key(("k", "x"), "list_of_str", accepts=_UNIQUE),),
        ),
        '; repeated members: "a", %s\n' % _HID,
    ),
    (
        "refused entries, a harmless one beside it still shows",
        _refused(("models", "timeout_seconds"), {"good": 5, _AT_MEMBER: 0, "bad": 0}),
        '; refused entries: "bad", %s\n' % _HID,
    ),
    (
        "a key written twice",
        _parsed(_DUPLICATE),
        "the key %s appears twice" % _HID,
    ),
    (
        "a key written twice, nested",
        _parsed('{"a": {"b": [%s]}}' % _DUPLICATE),
        "the key %s appears twice" % _HID,
    ),
    (
        "a harmless key written twice still shows",
        _parsed('{"a": {"plain": 1, "plain": 2}}'),
        'the key "plain" appears twice',
    ),
    (
        "a declared variable's adapter name",
        _declared(_AT_MEMBER),
        "launcher.farm.adapters.%s.inside_env is integer" % _HID,
    ),
    (
        "a harmless adapter name still shows",
        _declared("slurm"),
        "launcher.farm.adapters.slurm.inside_env is integer",
    ),
)


@pytest.mark.parametrize(
    "run, shown",
    [c[1:] for c in _SHOWN_AT_CASES],
    ids=[c[0] for c in _SHOWN_AT_CASES],
)
def test_no_loader_message_shows_project_text_holding_an_at(tmp_path, run, shown):
    """Text the project wrote may be a credential wherever an `@` sits in it:
    a member, a nested value, an object key, a key written twice, an adapter
    name. Each place a loader message shows such text hides the whole of it,
    at any depth, and still shows its harmless neighbours."""
    text = run(tmp_path)
    assert _SENTINEL not in text and "mirror.invalid" not in text, text
    assert shown in text, text


@pytest.mark.parametrize(
    "value, want",
    [
        (_AT_MEMBER, _HID),
        ("a@b", _HID),
        ([_AT_MEMBER], _HID),
        ({"k": _AT_MEMBER}, _HID),
        ({_AT_MEMBER: 1}, _HID),
        ({"a": 1, "b": {"c": [2, {"d": _AT_MEMBER}]}}, _HID),
        (["x"] * _WIDE + [_AT_MEMBER], _HID),
        ("FOO", '"FOO"'),
        ("a%40b", '"a%40b"'),
        (7, "7"),
        (None, "null"),
        ([], "[]"),
        ({}, "{}"),
        ({"b": 1, "a": [""]}, '{"a": [""], "b": 1}'),
    ],
)
def test_shown_hides_configured_text_holding_an_at_else_gives_canonical_json(
    value, want
):
    """`shown` is the one form a caller's message gives configured text: hidden
    when an `@` sits anywhere in it, a key name included, else canonical JSON,
    the same text for the same value every time."""
    assert config_loader.shown(value) == want
    assert config_loader.shown(copy.deepcopy(value)) == want


@pytest.mark.parametrize(
    "value, want",
    [
        ("models", "models"),
        (_AT_MEMBER, _HID),
        (7, "7"),
        (["a"], '["a"]'),
    ],
)
def test_shown_bare_gives_a_key_path_segment_as_written(value, want):
    """With *bare*, a string that holds no `@` is shown as written, so a dotted
    key path reads `models.credential_env.a`; one holding an `@` is still
    hidden, and a non-string is still canonical JSON."""
    assert config_loader.shown(value, bare=True) == want


@pytest.mark.parametrize(
    "value, want",
    [
        ("a", "'a'"),
        (_AT_MEMBER, "'%s'" % _HID),
        (7, "7"),
        (None, "None"),
        (True, "True"),
        (["a", _AT_MEMBER], _HID),
        ({_AT_MEMBER: 1}, _HID),
    ],
)
def test_quoted_puts_configured_text_where_a_repr_would(value, want):
    assert config_loader.quoted(value) == want


# Every character kind a refusal must not print raw, and the two repr picks
# its quotes by: the reported newline and ESC are two rows of this table.
_ESCAPED = {
    "newline": ("a\nb", "'a\\nb'"),
    "carriage return": ("a\rb", "'a\\rb'"),
    "tab": ("a\tb", "'a\\tb'"),
    "esc": ("x\x1b[31mRED", "'x\\x1b[31mRED'"),
    "nul": ("a\x00b", "'a\\x00b'"),
    "del": ("a\x7fb", "'a\\x7fb'"),
    "c1 next line": ("a\x85b", "'a\\x85b'"),
    "line separator": ("a\u2028b", "'a\\u2028b'"),
    "backslash": ("a\\b", "'a\\\\b'"),
    "single quote": ("it's", '"it\'s"'),
    "both quotes": ("'\"", "'\\'\"'"),
    "plain": ("plain", "'plain'"),
}


@pytest.mark.parametrize("text, want", list(_ESCAPED.values()), ids=list(_ESCAPED))
def test_quoted_and_listed_print_what_a_repr_printed(text, want):
    """A helper standing where `%r` stood prints exactly what `%r` printed:
    a control character escaped, so a refusal stays one line and a value
    cannot send a terminal escape; as a value, a list member and a key name."""
    assert want == repr(text)
    assert config_loader.quoted(text) == want
    assert config_loader.listed([text, 1]) == "[%s, 1]" % want
    assert config_loader.quoted({text: [text]}) == "{%s: [%s]}" % (want, want)


@pytest.mark.parametrize(
    "value",
    [0, -1.5, False, None, [], {}, [None, True], {"k": [1, "a\nb"]}],
    ids=["int", "float", "bool", "null", "empty list", "empty dict", "list", "dict"],
)
def test_quoted_and_listed_print_a_value_of_any_type_as_a_repr_did(value):
    """A value of the wrong type reads as itself, as `%r` printed it, never
    as its JSON spelling."""
    assert config_loader.quoted(value) == repr(value)
    assert config_loader.listed([value]) == repr([value])


@pytest.mark.parametrize("text", [v[0] for v in _ESCAPED.values()], ids=list(_ESCAPED))
def test_quoted_still_hides_a_control_character_value_holding_an_at(text):
    assert config_loader.quoted(text + "@h") == "'%s'" % _HID
    assert config_loader.quoted([text + "@h"]) == _HID
    assert config_loader.listed([text, text + "@h"]) == "[%r, '%s']" % (text, _HID)


def test_listed_hides_only_the_member_holding_the_at():
    assert config_loader.listed([]) == "[]"
    assert config_loader.listed(
        ["a", _AT_MEMBER, 3, [_AT_MEMBER]]
    ) == "['a', '%s', 3, %s]" % (
        _HID,
        _HID,
    )


def test_joined_hides_only_the_item_holding_the_at():
    assert config_loader.joined([]) == ""
    assert config_loader.joined(["a/b", _AT_MEMBER + "/c", 3]) == "a/b, %s, 3" % _HID


# Built, not spelled: this file ships to generated projects, and a literal
# marker here reads as an unresolved merge to test_copier_update's scan.
_CONFLICT = "{\n%s ours\n}\n%s\n}\n%s theirs\n" % ("<" * 7, "=" * 7, ">" * 7)


@pytest.mark.parametrize(
    "content, error",
    [
        (None, ConfigAbsent),
        ("dir", ConfigUnreadable),
        (b"\xff", ConfigUnreadable),
        ("{", ConfigUnreadable),
        ('{"a": 1, "a": 2}', ConfigUnreadable),
        ("[]", ConfigUnreadable),
        (_CONFLICT, ConfigUnreadable),
        (
            '{"nested":'
            + "[" * config_loader.JSON_MAX_DEPTH
            + "0"
            + "]" * config_loader.JSON_MAX_DEPTH
            + "}",
            ConfigUnreadable,
        ),
    ],
    ids=[
        "absent",
        "unreadable",
        "not-utf8",
        "not-json",
        "twice",
        "array",
        "conflict",
        "decoder-recursion",
    ],
)
def test_read_hides_a_path_holding_an_at_in_every_line_and_cause(
    tmp_path, content, error
):
    """A path a caller configured (expiring_tier's baseline) is project text:
    every way read refuses it hides it when it holds an `@`, in its lines and
    in the traceback a caller that lets the error escape prints, a chained
    OSError's file name included, while the reason still shows."""
    rel = _SENTINEL + "@h.invalid/c.json"
    (tmp_path / rel).parent.mkdir()
    if content == "dir":
        (tmp_path / rel).mkdir()
    elif isinstance(content, bytes):
        (tmp_path / rel).write_bytes(content)
    elif content is not None:
        (tmp_path / rel).write_text(content, encoding="utf-8")
    with pytest.raises(error) as refused:
        config_loader.read(str(tmp_path), rel)
    err = refused.value
    assert err.lines and all(_HID in line for line in err.lines), err.lines
    assert all(line.split(_HID, 1)[1].strip() for line in err.lines), err.lines
    printed = "".join(traceback.format_exception(type(err), err, err.__traceback__))
    assert _SENTINEL not in printed, printed


def test_read_names_a_path_holding_no_at_as_written(tmp_path):
    (tmp_path / "c.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ConfigUnreadable) as refused:
        config_loader.read(str(tmp_path), "c.json")
    assert refused.value.lines == [
        "c.json holds a JSON array at the top level; it must be an object"
    ]


def test_the_visibility_vocabulary_matches_the_gates_copy():
    sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
    import check_corpus
    import check_structure

    assert config_loader.VISIBILITY_ORDER == (
        "public",
        "internal",
        "confidential",
        "restricted",
    )
    # Two copies until check_structure re-exports the loader's: a VIS-1 fix
    # round owns scripts/check_structure.py while this one lands.
    assert check_structure.VISIBILITY_ORDER == config_loader.VISIBILITY_ORDER
    assert frozenset(config_loader.VISIBILITY_ORDER) == check_corpus.VISIBILITIES


def test_the_served_levels_row_ships_its_default():
    (row,) = config_loader.rows(_SERVED)
    assert row.default == ["public", "internal"] and row.file == CONFIG_FILE


_LEVELS = frozenset({"public", "internal"})


@pytest.mark.parametrize(
    "node, served",
    [
        ({"visibility": "public"}, True),
        ({"visibility": "internal"}, True),
        ({"visibility": "confidential"}, False),
        ({"visibility": "restricted"}, False),
        ({"visibility": "unreadable-readme"}, False),
        ({}, False),
        ({"visibility": None}, False),
        ({"visibility": ["public"]}, False),
    ],
    ids=[
        "public",
        "internal",
        "confidential",
        "restricted",
        "unreadable",
        "no-field",
        "null",
        "a-list",
    ],
)
def test_a_node_is_served_only_at_a_stated_level_in_the_allowlist(node, served):
    """A node with no `visibility` field, or one that is not a level string,
    is not served: fail closed, never assumed internal."""
    assert config_loader.is_served(node, _LEVELS) is served


@pytest.mark.parametrize(
    "corpus, now, served",
    [
        ("public", ["public"], True),
        ("public", [None], True),
        ("public", ["public", "internal"], True),
        ("internal", ["public"], True),
        ("public", ["confidential"], False),
        ("public", ["public", "restricted"], False),
        ("confidential", ["public"], False),
        ("public", ["unreadable-readme"], False),
        ("public", ["publik"], False),
        ("public", None, False),
    ],
    ids=[
        "both-public",
        "none-stated-is-internal",
        "chain-internal",
        "corpus-stricter-served",
        "file-now-confidential",
        "readme-now-restricted",
        "corpus-confidential",
        "readme-now-unreadable",
        "unknown-level",
        "unreadable-file",
    ],
)
def test_a_body_read_from_disk_is_served_only_on_the_strictest_of_both(
    corpus, now, served
):
    """is_served_now ranks the corpus's level with the level the file states
    on disk now; a file whose level cannot be read (None) or that states one
    outside the vocabulary is not served."""
    node = {"visibility": corpus}
    assert config_loader.is_served_now(node, _LEVELS, now) is served


def test_a_chain_takes_its_strictest_level_and_internal_when_none_is_stated():
    assert config_loader.chain_level([None, None]) == "internal"
    assert config_loader.chain_level(["public", None, "confidential"]) == (
        "confidential"
    )
    assert config_loader.strictest_visibility([None]) is None
    assert config_loader.chain_level(["public", "bogus"]) == "bogus"


def test_the_cut_drops_every_hidden_id_from_links_children_and_parent():
    node = {
        "node_id": "a",
        "visibility": "public",
        "parent": "secret",
        "children": ["b", "secret#1"],
        "links": [{"to": "b", "kind": "mention"}, {"to": "secret"}, "secret"],
    }
    got = config_loader.cut_hidden(node, {"a", "b"})
    assert got == {
        "node_id": "a",
        "visibility": "public",
        "parent": None,
        "children": ["b"],
        "links": [{"to": "b", "kind": "mention"}],
    }
    # A copy: the corpus the caller holds is never edited behind its back.
    assert node["parent"] == "secret" and len(node["links"]) == 3


def test_the_cut_keeps_a_served_parent_and_leaves_an_absent_field_absent():
    node = {"node_id": "a#1", "parent": "a"}
    assert config_loader.cut_hidden(node, {"a", "a#1"}) == node


_HUNK = "%s ours\n{}\n%s\n{}\n%s theirs\n" % ("<" * 7, "=" * 7, ">" * 7)


@pytest.mark.parametrize(
    "body, conflicted",
    [
        (_HUNK.encode(), True),
        (b'{"a": 1, "a": 2}', False),
        (b'{"a": {"b": 1, "b": 2}}', False),
        (b"", False),
        (b"null", False),
        (b"[]", False),
        (b"\xef\xbb\xbf{}", False),
        (b'{"a": NaN}', False),
        (b'{"a": "\xff"}', False),
        (b"{}", None),
    ],
    ids=[
        "hunk",
        "key-twice",
        "nested-key-twice",
        "empty",
        "null",
        "array",
        "bom",
        "nan",
        "not-utf8",
        "readable",
    ],
)
def test_is_conflict_is_true_only_for_a_refusal_naming_a_hunk(
    tmp_path, body, conflicted
):
    """One predicate decides which refusal is the user's merge to finish (exit 2)."""
    (tmp_path / CONFIG_FILE).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / CONFIG_FILE).write_bytes(body)
    if conflicted is None:
        config_loader.read(str(tmp_path))
        return
    with pytest.raises(ConfigUnreadable) as caught:
        config_loader.read(str(tmp_path))
    assert len(caught.value.lines) == 1
    assert CONFIG_FILE in caught.value.lines[0]
    assert config_loader.is_conflict(caught.value) is conflicted


def test_is_conflict_is_false_for_an_error_that_is_not_a_refused_config():
    assert config_loader.is_conflict(ConfigAbsent("x", ["x does not exist"])) is False
    assert config_loader.is_conflict(ValueError("x")) is False


def test_a_wrapped_refusal_keeps_its_identity_and_absence():
    for refusal in (
        ConfigAbsent("x", ["absent"]),
        config_loader.ConfigUnreadable("x", ["bad"]),
    ):
        middle = ValueError("date or child environment refused")
        middle.__cause__ = refusal
        outer = RuntimeError("job refused")
        outer.__cause__ = middle
        assert config_loader.refusal_cause(outer) is refusal
    assert config_loader.refusal_cause(ValueError("not config")) is None
    outer.__cause__ = outer
    assert config_loader.refusal_cause(outer) is None


def test_full_gate_option_table_has_a_required_keys_row():
    row = config_loader.rows(("tests", "full_gate_options"))[0]
    assert row.type == "object"
    assert row.default is config_loader.NONE


def test_refactor_journal_path_is_required_repo_path():
    (row,) = config_loader.rows(("refactor", "journal_path"))
    assert row.type == "repo_path" and row.default is config_loader.NONE
    with pytest.raises(config_loader.ConfigError):
        config_loader.resolve({}, (row,), config_loader.CONFIG_FILE)
    value = config_loader.resolve(
        {"refactor": {"journal_path": ".undo/journal.json"}},
        (row,),
        config_loader.CONFIG_FILE,
    )
    assert value[("refactor", "journal_path")] == ".undo/journal.json"


@pytest.mark.parametrize("codepoint", [*range(32), *range(127, 160), 0x2028, 0x2029])
@pytest.mark.parametrize("renderer", ["bare", "joined", "shown", "quoted", "listed"])
def test_message_renderers_escape_every_terminal_control(codepoint, renderer):
    control = chr(codepoint)
    text = "left" + control + "right"
    if renderer == "bare":
        printed = config_loader.shown(text, bare=True)
    elif renderer == "joined":
        printed = config_loader.joined(["neighbour", text])
        assert printed.startswith("neighbour, ")
    elif renderer == "listed":
        printed = config_loader.listed([text])
    else:
        printed = getattr(config_loader, renderer)(text)
    assert control not in printed
    assert "left" in printed and "right" in printed
    assert "\\" in printed


def test_bare_and_joined_keep_printable_unicode_and_punctuation():
    text = "café/東京 'quoted' \\path"
    assert config_loader.shown(text, bare=True) == text
    assert config_loader.joined([text, "next"]) == text + ", next"


@pytest.mark.parametrize(
    "entry",
    [
        "legacy reason",
        {"reason": "why"},
        {"reason": "why", "sites": True},
        {"reason": "why", "sites": -1},
        {"reason": "why", "sites": 0},
        {"reason": "", "sites": 1},
        {"reason": "why", "sites": 1, "extra": 2},
    ],
)
def test_generic_environment_exceptions_require_reason_and_positive_site_count(entry):
    with pytest.raises(WrongValue, match=r"config_reads.generic"):
        resolve(
            {"config_reads": {"generic": {"src/a.py": entry}}},
            config_loader.rows(("config_reads", "generic")),
            _WHERE,
            environ={},
            stream=io.StringIO(),
        )


def test_generic_environment_exception_accepts_counted_sites():
    value = {"src/a.py": {"reason": "builds env", "sites": 2}}
    assert resolve(
        {"config_reads": {"generic": value}},
        config_loader.rows(("config_reads", "generic")),
        _WHERE,
        environ={},
        stream=io.StringIO(),
    ) == {("config_reads", "generic"): value}


@pytest.mark.parametrize("shape", ["list", "object", "mixed"])
@pytest.mark.parametrize("extra", [0, 1])
def test_read_nesting_boundary(tmp_path, shape, extra):
    depth = config_loader.JSON_MAX_DEPTH + extra
    text = "0"
    for level in range(depth - 1):
        if shape == "object" or (shape == "mixed" and level % 2):
            text = '{"branch":' + text + "}"
        else:
            text = "[" + text + "]"
    text = '{"nested":' + text + "}"
    (tmp_path / "c.json").write_text(text, encoding="utf-8")
    if extra:
        with pytest.raises(ConfigUnreadable) as caught:
            config_loader.read(str(tmp_path), "c.json")
        assert caught.value.lines == ["c.json cannot be read as JSON (nested too deep)"]
    else:
        assert config_loader.read(str(tmp_path), "c.json") == json.loads(text)


@pytest.mark.parametrize("renderer", ["shown", "quoted"])
def test_rendering_accepts_the_nesting_boundary(renderer):
    value = _deep("leaf", config_loader.JSON_MAX_DEPTH)
    expected = json.dumps(value, sort_keys=True) if renderer == "shown" else repr(value)
    assert getattr(config_loader, renderer)(value) == expected


def test_copy_accepts_the_nesting_boundary():
    value = {"leaf": _deep("leaf", config_loader.JSON_MAX_DEPTH - 1)}
    result = resolve(
        {"nested": value},
        (_key(("nested",), "object"),),
        _WHERE,
        environ={},
        stream=io.StringIO(),
    )
    assert result[("nested",)] == value
    assert result[("nested",)] is not value


def test_bare_diagnostics_hide_every_part_of_split_credentials():
    boundaries = [
        "\n",
        "\r",
        "\r\n",
        "\v",
        "\f",
        "\x1c",
        "\x1d",
        "\x1e",
        "\x85",
        "\u2028",
        "\u2029",
    ]
    examples = [
        "https://u:p@s\nQQ\nx@host",
        "a@b\nhttps://u:p\nQQ",
        "u:QQ\nss@host",
        "https:/u:QQ\nQQ@h",
    ]
    for boundary in boundaries:
        for example in examples:
            shown = config_loader.shown(example.replace("\n", boundary), bare=True)
            assert "QQ" not in shown
            assert shown == "<hidden: it holds an @>"


@pytest.mark.parametrize(
    "relpath", [CONFIG_FILE, config_loader.PRACTICES_FILE, "other/numeric.json"]
)
@pytest.mark.parametrize(
    "number", ["1e309", "1e999", "-1e999", "NaN", "Infinity", "-Infinity"]
)
@pytest.mark.parametrize(
    "body, key_path",
    [
        ('{"limit": %s}', "limit"),
        ('{"limits": {"adapter": %s}}', "limits.adapter"),
        ('{"limits": [0, {"seconds": %s}]}', "limits[1].seconds"),
        ('{"unknown": [true, [%s]]}', "unknown[1][0]"),
        ('{"": [%s]}', '$[""][0]'),
        ('{"a.b": {"brackets[]": %s}}', '$["a.b"]["brackets[]"]'),
    ],
)
def test_read_refuses_nonfinite_numbers_at_every_key_path(
    tmp_path: Path, relpath: str, number: str, body: str, key_path: str
) -> None:
    path = tmp_path / relpath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body % number, encoding="utf-8")
    with pytest.raises(ConfigUnreadable) as caught:
        config_loader.read(str(tmp_path), relpath)
    (line,) = caught.value.lines
    assert relpath in line and key_path in line
    assert "finite" in line


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
def test_resolve_refuses_nonfinite_numbers_without_a_row_bound(value: float) -> None:
    row = Key(
        ("limit",),
        "number",
        NONE,
        secret=False,
        meaning="limit",
        env=None,
        file=CONFIG_FILE,
        accepts=None,
    )
    with pytest.raises(WrongValue, match="limit"):
        resolve({"limit": value}, (row,), _WHERE, environ={}, stream=io.StringIO())


def test_read_names_the_first_nonfinite_number_and_counts_the_rest(
    tmp_path: Path,
) -> None:
    path = tmp_path / CONFIG_FILE
    path.parent.mkdir()
    path.write_text('{"a": [-1e999, NaN, 1, Infinity]}', encoding="utf-8")
    with pytest.raises(ConfigUnreadable) as caught:
        config_loader.read(str(tmp_path))
    (line,) = caught.value.lines
    assert "$.a[0] reads as -Infinity, a non-finite number, and 2 more;" in line


def test_read_keeps_finite_extremes_large_integers_and_numeric_strings(
    tmp_path: Path,
) -> None:
    values = {"numbers": [1e308, -1e308, 0.0, 10**400], "text": ["inf", "1e999"]}
    path = tmp_path / CONFIG_FILE
    path.parent.mkdir()
    path.write_text(json.dumps(values), encoding="utf-8")
    assert config_loader.read(str(tmp_path)) == values
    row = Key(
        ("limit",),
        "number",
        NONE,
        secret=False,
        meaning="limit",
        env=None,
        file=CONFIG_FILE,
        accepts=None,
    )
    assert resolve(
        {"limit": 10**400}, (row,), _WHERE, environ={}, stream=io.StringIO()
    ) == {("limit",): 10**400}


def test_read_hides_a_private_key_that_holds_an_overflow(tmp_path: Path) -> None:
    path = tmp_path / CONFIG_FILE
    path.parent.mkdir()
    private = "private-probe" + "@"
    path.write_text(
        '{"limits": {"%s": 1e999, "safe": [-1e999]}}' % private, encoding="utf-8"
    )
    with pytest.raises(ConfigUnreadable) as caught:
        config_loader.read(str(tmp_path))
    (line,) = caught.value.lines
    assert "private-probe" not in str(caught.value)
    assert "limits.<hidden: it holds an @> reads as Infinity" in line
    assert "and 1 more" in line


def test_repo_path_refuses_nul_but_keeps_other_controls(tmp_path):
    assert not config_loader.is_repo_path("config/a\x00b.json")
    for char in ("\n", "\r", "\t", "\x1b", "\x7f"):
        name = "a" + char + "b.json"
        assert config_loader.is_repo_path(name)
        (tmp_path / name).write_text("{}", encoding="utf-8")
        assert config_loader.read(str(tmp_path), name) == {}


def test_read_wraps_a_direct_nul_path(tmp_path):
    with pytest.raises(ConfigUnreadable, match="cannot be read"):
        config_loader.read(str(tmp_path), "config/a\x00b.json")
