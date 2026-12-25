"""
title: Integration — the docs show the lines the config loader writes
kind: tests
layer: n/a
summary: The settings reference and the limits guide quote what scripts/config_loader.py writes to stderr, and this test holds them to it. The lines come from the loader itself, run in a fresh process (its default line prints once per process) over an empty config and an empty environment: a `[using default]` line for each KEYS row with a default, a `[not set]` line for each row without one. config/project.json `doc_drift.settings_reference` must hold, in a row for each defaulted key (the key's own row, or a row under it), the line's `[using default] <key> = <value>` part as a code span, and each code span there that opens `[using default] ` or `[not set] ` must be a line, or a line's part before its reason, the loader writes, so a restated default carries the loader's value. config/project.json `doc_drift.limits_guide` must hold both line shapes as code spans with `<key>`, `<value>` and `<config file>` in place of a real row's text, and each other code span there that opens `[using default] ` or `[not set] ` must be a line, or a line's part before its reason, the loader writes for a real row; at least one of each kind is required. `.env.example` names, once each and with no value, every environment variable a KEYS row reads, and in the template no other, so a name nothing reads (LOG_LEVEL was one) cannot return; a project's own file may name its own variables too. A table with no defaulted row, no required row or no quoted example is a failure, never a pass.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

from child_env import build_child_env  # noqa: E402

pytestmark = pytest.mark.integration

_DEFAULT_OPENER = "[using default] "
_NOT_SET_OPENER = "[not set] "
_SPAN = re.compile(r"`([^`\n]+)`")
# The loader's line is "<fact>  (<reason>)": two spaces part the fact from why.
_REASON_BREAK = "  ("
_KEY, _VALUE, _WHERE = "<key>", "<value>", "<config file>"

# Run in a child so each default line prints: the loader announces a default
# once per process, and this test must not reach into that private record.
_PROBE = r"""
import io, json, sys
sys.path.insert(0, "scripts")
import config_loader as cl
out = {"defaults": [], "not_set": []}
out["variables"] = sorted(key.env for key in cl.KEYS if key.env is not None)
for key in cl.KEYS:
    where = key.file or cl.CONFIG_FILE
    if key.required:
        try:
            cl.resolve({}, [key], where, environ={}, stream=io.StringIO())
        except cl.NotSet as exc:
            out["not_set"].append(
                {"key": ".".join(key.path), "file": key.file, "line": exc.lines[0]}
            )
        continue
    buf = io.StringIO()
    values = cl.resolve({}, [key], where, environ={}, stream=buf)
    out["defaults"].append(
        {
            "key": ".".join(key.path),
            "file": key.file,
            "line": buf.getvalue().rstrip("\n"),
            "value": values[key.path],
        }
    )
json.dump(out, sys.stdout)
"""


@pytest.fixture(scope="module")
def written():
    done = subprocess.run(
        [sys.executable, "-c", _PROBE],
        cwd=str(_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        env=build_child_env(),
    )
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["defaults"], "no KEYS row has a default -- zero items"
    assert out["not_set"], "no KEYS row is required -- zero items"
    return out


@pytest.fixture(scope="module")
def docs():
    manifest = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))
    block = manifest["doc_drift"]
    return {
        name: (block[name], (_ROOT / block[name]).read_text("utf-8"))
        for name in ("settings_reference", "limits_guide")
    }


def _fact(line):
    return line.split(_REASON_BREAK)[0]


def _key_cell(row):
    cells = row.split("|")
    return cells[1].strip().strip("`") if len(cells) > 2 else None


def settings_findings(where, text, defaults):
    """One line per defaulted key no settings row of its own states."""
    rows = [r for r in text.split("\n") if r.startswith("| `")]
    out = []
    for entry in defaults:
        key = entry["key"]
        span = "`%s`" % _fact(entry["line"])
        mine = [
            r
            for r in rows
            if _key_cell(r) == key or (_key_cell(r) or "").startswith(key + ".")
        ]
        if not mine:
            out.append("%s: no row names %s; add one" % (where, key))
        elif not any(span in r for r in mine):
            out.append(
                "%s: no row for %s states its default as %s; add it to the row"
                % (where, key, span)
            )
    return out


def _real_lines(written):
    """Each line the loader writes, and each line's part before its reason."""
    real = set()
    for entry in written["defaults"] + written["not_set"]:
        real.update((entry["line"], _fact(entry["line"])))
    return real


def stray_settings_findings(where, text, written):
    """One line per code span opening `[using default] ` or `[not set] ` that
    is no line, or a line's part before its reason, the loader writes: a row
    that restates a default must restate the value the loader prints."""
    real = _real_lines(written)
    return [
        "%s: `%s` is no line scripts/config_loader.py writes; copy it from "
        "the loader's output" % (where, span)
        for span in _SPAN.findall(text)
        if span.startswith((_DEFAULT_OPENER, _NOT_SET_OPENER)) and span not in real
    ]


def shapes(written):
    """The two line shapes, derived from a real file row of each kind."""
    default = next(e for e in written["defaults"] if e["file"])
    not_set = next(e for e in written["not_set"] if e["file"])
    line = default["line"].replace(default["file"], _WHERE)
    line = line.replace(default["key"], _KEY)
    # The value is the first copy of its JSON text after the key, so the
    # shape follows the loader's wording rather than restating it.
    value = json.dumps(default["value"], sort_keys=True)
    at = line.index(value, line.index(_KEY) + len(_KEY))
    default_shape = line[:at] + _VALUE + line[at + len(value) :]
    not_set_shape = (
        not_set["line"].replace(not_set["file"], _WHERE).replace(not_set["key"], _KEY)
    )
    return default_shape, not_set_shape


def guide_findings(where, text, written):
    """One line per missing shape, stale example, or kind with no example."""
    default_shape, not_set_shape = shapes(written)
    spans = _SPAN.findall(text)
    out = [
        "%s: does not show the line shape `%s`; add it" % (where, shape)
        for shape in (default_shape, not_set_shape)
        if shape not in spans
    ]
    real = _real_lines(written)
    for opener in (_DEFAULT_OPENER, _NOT_SET_OPENER):
        examples = [
            s
            for s in spans
            if s.startswith(opener) and s not in (default_shape, not_set_shape)
        ]
        if not examples:
            out.append(
                "%s: quotes no real `%s...` line -- zero items; add one the "
                "loader writes" % (where, opener)
            )
        out.extend(
            "%s: `%s` is no line scripts/config_loader.py writes; copy it from "
            "the loader's output" % (where, s)
            for s in examples
            if s not in real
        )
    return out


def test_every_declared_default_is_stated_with_its_line(written, docs):
    where, text = docs["settings_reference"]
    findings = settings_findings(where, text, written["defaults"])
    assert not findings, "\n".join(findings)


def test_every_default_line_the_settings_reference_quotes_is_the_loader_s(
    written, docs
):
    where, text = docs["settings_reference"]
    findings = stray_settings_findings(where, text, written)
    assert not findings, "\n".join(findings)


def test_a_restated_default_with_another_value_is_red(written, docs):
    # The right line stays in its row, so only the stray copy can be the finding.
    where, text = docs["settings_reference"]
    first = written["defaults"][0]
    stray = "`%s`" % _fact(first["line"]).replace(" = ", " = 1", 1)
    planted = text + "\n" + stray + "\n"
    findings = stray_settings_findings(where, planted, written)
    before = stray_settings_findings(where, text, written)
    assert len(findings) == len(before) + 1 and stray in findings[-1]


def test_the_limits_guide_shows_the_lines_the_loader_writes(written, docs):
    where, text = docs["limits_guide"]
    findings = guide_findings(where, text, written)
    assert not findings, "\n".join(findings)


def test_a_dropped_default_or_a_stale_example_is_red(written, docs):
    where, text = docs["settings_reference"]
    first = written["defaults"][0]
    planted = text.replace("`%s`" % _fact(first["line"]), "")
    assert any(first["key"] in f for f in settings_findings(where, planted, [first]))
    where, text = docs["limits_guide"]
    stale = text + "\n`%s`\n" % (_fact(first["line"]) + " (stale)")
    assert any("(stale)" in f for f in guide_findings(where, stale, written))


def env_example_findings(text, variables, *, closed):
    """One line per variable the loader reads that *text* does not name, per
    name it gives twice or, for a variable the loader reads, with a value.
    *closed* also refuses a name the loader does not read."""
    lines = [
        line.partition("=")
        for line in text.splitlines()
        if line.strip() and not line.startswith("#")
    ]
    names = [name for name, _, _ in lines]
    out = [
        ".env.example: %s is missing; add `%s=`" % (v, v)
        for v in variables
        if v not in names
    ]
    out += [
        ".env.example: %s holds a value; leave it empty" % name
        for name, _, value in lines
        if value.strip() and (closed or name in variables)
    ]
    out += [
        ".env.example: %s is named %d times" % (name, names.count(name))
        for name in sorted(set(names))
        if names.count(name) > 1
    ]
    if closed:
        out += [
            ".env.example: no scripts/config_loader.py KEYS row reads %s; remove "
            "it, or declare the row" % name
            for name in names
            if name not in variables
        ]
    return out


def test_the_env_example_names_the_variables_the_loader_reads(written):
    assert written["variables"], "no KEYS row reads a variable -- zero items"
    path = _ROOT / ".env.example"
    template = (_ROOT / "copier.yml").is_file()
    if not template and not path.is_file():
        pytest.skip("this project ships no .env.example")
    findings = env_example_findings(
        path.read_text("utf-8"), written["variables"], closed=template
    )
    assert not findings, "\n".join(findings)


def test_each_way_the_env_example_can_drift_is_a_finding():
    text = "# head\nA=\nB=x\nC=\nC=\nOLD=\n"
    assert env_example_findings("# A\nA=\n", ["A"], closed=True) == []
    assert env_example_findings(text, ["A", "B", "C", "D"], closed=True) == [
        ".env.example: D is missing; add `D=`",
        ".env.example: B holds a value; leave it empty",
        ".env.example: C is named 2 times",
        ".env.example: no scripts/config_loader.py KEYS row reads OLD; remove it, "
        "or declare the row",
    ]
    own = "A=\nPORT=8080\n"
    assert env_example_findings(own, ["A"], closed=False) == []
