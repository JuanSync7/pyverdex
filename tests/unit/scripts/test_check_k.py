"""
title: Unit — check_structure check_K (frozen-config gate)
kind: tests
layer: n/a
summary: check_K flags a class DECLARED frozen-config by the exact marker that is not provably immutable, keyed on the author-written marker (never a *Config name suffix, §18); it resolves aliased dataclass/NamedTuple/attrs-frozen, honours the 3.6-vs-3.8 class-line model, rejects substring/cross-class marker bleed, and is waivable — a general rule, not a name heuristic. A decorator or base class is proof of immutability only when the file's own imports bind its name to a supported origin (`dataclasses.dataclass`, `typing.NamedTuple`, and `frozen`, `s`, `attrs` or `define` from `attr` or `attrs`); a local function named `frozen`, or the same name from another module, is not proof.
"""

import ast
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402

pytestmark = pytest.mark.unit

_MARKER = "practice: frozen-config"


@pytest.mark.parametrize("tokens", [None, False, 0, "HOSTILE", [], ["HOSTILE"]])
def test_nonobject_tokens_refuse_without_echoing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tokens: object
) -> None:
    monkeypatch.setattr(cs, "_load_practices", lambda: {"tokens": tokens})
    with pytest.raises(cs.config_loader.ConfigError) as exc:
        cs.check_K()
    message = str(exc.value)
    assert "config/practices.json" in message and "tokens" in message
    assert "object" in message and "correct" in message
    assert "HOSTILE" not in message
    monkeypatch.setattr(cs, "CHECKS", [("K", cs.check_K)])
    assert cs.main() == cs.exit_codes.ExitCode.CONFIG
    refusal = capsys.readouterr().err
    assert "tokens" in refusal and "repair" in refusal
    assert "HOSTILE" not in refusal and "Traceback" not in refusal


def _viol(src, marker=_MARKER):
    """Class-kw lines flagged for `src` (marked-but-not-provably-immutable)."""
    tree = ast.parse(src)
    return cs._frozen_config_violations(tree, src, marker, cs._practice_ok_lines(src))


def _names(src, marker=_MARKER):
    return [name for _, name in _viol(src, marker)]


# --- MUST-FLAG (a declared-frozen class that is not provably immutable) --------


def test_plain_marked_mutable_class_is_flagged():
    src = "# practice: frozen-config\nclass Settings:\n    host = 'h'\n"
    assert _names(src) == ["Settings"]


def test_attr_s_without_frozen_is_flagged():
    src = (
        "import attr\n# practice: frozen-config\n@attr.s\n"
        "class Settings:\n    host = attr.ib()\n"
    )
    assert _names(src) == ["Settings"]


def test_dataclass_without_frozen_true_is_flagged():
    src = (
        "from dataclasses import dataclass\n# practice: frozen-config\n"
        "@dataclass\nclass Settings:\n    host: str\n"
    )
    assert _names(src) == ["Settings"]


def test_marker_above_a_decorated_class_pins_the_class_line():
    # The reported line is the `class` keyword line (5), not the decorator line —
    # stable across 3.6 (ClassDef.lineno == decorator) and 3.8+ (== class).
    src = (
        "from dataclasses import dataclass\n\n# practice: frozen-config\n"
        "@dataclass\nclass Settings:\n    host: str\n"
    )
    viol = _viol(src)
    assert [n for _, n in viol] == ["Settings"]
    assert [ln for ln, _ in viol] == [5]


def test_trailing_marker_on_decorated_class_line_is_flagged():
    # Marker as a trailing comment on the actual `class` line of a decorated class
    # (would be MISSED on 3.6 by an unnormalized window; the header span includes
    # the class-kw line).
    src = (
        "from dataclasses import dataclass\n@dataclass\n"
        "class Settings:  # practice: frozen-config\n    host: str\n"
    )
    assert _names(src) == ["Settings"]


# --- MUST-PASS (provably immutable, or simply not marked) ---------------------


def test_frozen_dataclass_passes():
    src = (
        "from dataclasses import dataclass\n# practice: frozen-config\n"
        "@dataclass(frozen=True)\nclass Settings:\n    host: str\n"
    )
    assert _viol(src) == []


def test_aliased_frozen_dataclass_passes():
    src = (
        "from dataclasses import dataclass as dc\n# practice: frozen-config\n"
        "@dc(frozen=True)\nclass Settings:\n    host: str\n"
    )
    assert _viol(src) == []


def test_aliased_namedtuple_passes():
    src = (
        "from typing import NamedTuple as NT\n# practice: frozen-config\n"
        "class Settings(NT):\n    host: str\n"
    )
    assert _viol(src) == []


def test_attrs_frozen_bare_and_call_forms_pass():
    bare = (
        "import attrs\n# practice: frozen-config\n@attrs.frozen\n"
        "class Settings:\n    host: str\n"
    )
    call = (
        "import attrs\n# practice: frozen-config\n@attrs.frozen()\n"
        "class Settings:\n    host: str\n"
    )
    assert _viol(bare) == [] and _viol(call) == []


def test_attr_s_with_frozen_true_passes():
    src = (
        "import attr\n# practice: frozen-config\n@attr.s(frozen=True)\n"
        "class Settings:\n    host = attr.ib()\n"
    )
    assert _viol(src) == []


def test_name_suffix_without_marker_is_not_flagged():
    # §18: the gate keys on the marker, never on a *Config name.
    src = "class DatabaseConfig:\n    host = 'h'\n"
    assert _viol(src) == []


def test_substring_mention_is_not_a_marker():
    src = (
        "# NOTE: this class is intentionally NOT practice: frozen-config\n"
        "class Settings:\n    host = 'h'\n"
    )
    assert _viol(src) == []


def test_indented_marker_does_not_bleed_onto_the_next_class():
    # Marker indented inside Alpha's body must not mark the following Beta.
    # Neither is flagged: the marker is misplaced (not on a class header), so it
    # declares nothing — and critically it does NOT false-flag the mutable Beta.
    src = (
        "class Alpha:\n    x = 1\n    # practice: frozen-config\n"
        "class Beta:\n    y = 2\n"
    )
    assert _viol(src) == []


def test_waiver_on_decorated_class_line_is_honoured():
    # `# practice-ok` on the visual class line of a decorated class must waive
    # (pins the 3.6 waiver-placement bug: pragma line != ClassDef.lineno).
    src = (
        "from dataclasses import dataclass\n# practice: frozen-config\n"
        "@dataclass\nclass Settings:  # practice-ok: legacy mutable\n"
        "    host: str\n"
    )
    assert _viol(src) == []


def test_registry_marker_override_retires_the_old_literal():
    # Data-driven: with a different declared marker, the old literal marks nothing.
    src = "# practice: frozen-config\nclass Settings:\n    host = 'h'\n"
    assert _viol(src, marker="practice: immutable-config") == []


def test_no_marker_anywhere_is_silent():
    src = (
        "from dataclasses import dataclass\n@dataclass\n"
        "class Settings:\n    host: str\n"
    )
    assert _viol(src) == []


# --- MULTILINE DECORATORS (Black/ruff wrap long @dataclass(...) calls) --------


def test_multiline_decorator_class_line_waiver_is_honoured():
    # The waiver on the class line must be seen even though the decorator call
    # spans several lines (regression: _class_kw_line must find the real `class`).
    src = (
        "from dataclasses import dataclass\n# practice: frozen-config\n"
        "@dataclass(\n    init=True,\n    repr=True,\n)\n"
        "class LegacySettings:  # practice-ok: mutated by a plugin loader\n"
        "    host = 'localhost'\n"
    )
    assert _viol(src) == []


def test_multiline_decorator_class_line_marker_is_flagged():
    # A marker trailing the class line of a MULTILINE-decorated mutable class must
    # still be attributed to the class (regression: it was silently missed).
    src = (
        "import attr\n@attr.s(\n    slots=True,\n)\n"
        "class Settings:  # practice: frozen-config\n    host = attr.ib()\n"
    )
    viol = _viol(src)
    assert [n for _, n in viol] == ["Settings"]
    assert [ln for ln, _ in viol] == [5]  # the real `class` line, not the decorator


def test_multiline_decorator_frozen_class_still_passes():
    src = (
        "from dataclasses import dataclass\n# practice: frozen-config\n"
        "@dataclass(\n    frozen=True,\n)\nclass Settings:\n    host: str\n"
    )
    assert _viol(src) == []


# --- a name is proof only when its import says where it comes from ------------


@pytest.mark.parametrize(
    "src",
    [
        # a local function named frozen
        "def frozen(cls):\n    return cls\n# practice: frozen-config\n"
        "@frozen\nclass Settings:\n    host = 'h'\n",
        # frozen imported from a module that is not attrs
        "from mylib import frozen\n# practice: frozen-config\n"
        "@frozen\nclass Settings:\n    host = 'h'\n",
        "import mylib\n# practice: frozen-config\n@mylib.frozen\n"
        "class Settings:\n    host = 'h'\n",
        # a local define and s, with frozen=True
        "def define(**kw):\n    return lambda cls: cls\n# practice: frozen-config\n"
        "@define(frozen=True)\nclass Settings:\n    host = 'h'\n",
        "from mylib import s\n# practice: frozen-config\n@s(frozen=True)\n"
        "class Settings:\n    host = 'h'\n",
        # dataclass with no import, or from elsewhere
        "# practice: frozen-config\n@dataclass(frozen=True)\n"
        "class Settings:\n    host: str\n",
        "from mylib import dataclass\n# practice: frozen-config\n"
        "@dataclass(frozen=True)\nclass Settings:\n    host: str\n",
        "import mylib\n# practice: frozen-config\n@mylib.dataclass(frozen=True)\n"
        "class Settings:\n    host: str\n",
        "# practice: frozen-config\n@thing.dataclass(frozen=True)\n"
        "class Settings:\n    host: str\n",
        # NamedTuple with no import, or from elsewhere
        "# practice: frozen-config\nclass Settings(NamedTuple):\n    host: str\n",
        "import mylib\n# practice: frozen-config\nclass Settings(mylib.NamedTuple):\n"
        "    host: str\n",
        "from mylib import NamedTuple\n# practice: frozen-config\n"
        "class Settings(NamedTuple):\n    host: str\n",
        # an attrs name that is not a module: attrs is a from-import of something else
        "from mylib import x as attrs\n# practice: frozen-config\n@attrs.frozen\n"
        "class Settings:\n    host = 'h'\n",
    ],
    ids=[
        "local-frozen",
        "frozen-from-mylib",
        "mylib.frozen",
        "local-define",
        "s-from-mylib",
        "dataclass-no-import",
        "dataclass-from-mylib",
        "mylib.dataclass",
        "unbound.dataclass",
        "namedtuple-no-import",
        "mylib.NamedTuple",
        "namedtuple-from-mylib",
        "attrs-is-not-the-module",
    ],
)
def test_a_name_that_does_not_resolve_to_a_supported_origin_is_not_proof(src):
    assert _names(src) == ["Settings"]


@pytest.mark.parametrize(
    "src",
    [
        "from attr import frozen\n# practice: frozen-config\n@frozen\n"
        "class Settings:\n    host = 'h'\n",
        "from attrs import frozen as fz\n# practice: frozen-config\n@fz\n"
        "class Settings:\n    host = 'h'\n",
        "import attrs as a\n# practice: frozen-config\n@a.frozen\n"
        "class Settings:\n    host = 'h'\n",
        "import attr\n# practice: frozen-config\n@attr.frozen()\n"
        "class Settings:\n    host = 'h'\n",
        "from attrs import define\n# practice: frozen-config\n@define(frozen=True)\n"
        "class Settings:\n    host = 'h'\n",
        "from attr import s\n# practice: frozen-config\n@s(frozen=True)\n"
        "class Settings:\n    host = 'h'\n",
        "import dataclasses\n# practice: frozen-config\n"
        "@dataclasses.dataclass(frozen=True)\nclass Settings:\n    host: str\n",
        "import dataclasses as dc\n# practice: frozen-config\n"
        "@dc.dataclass(frozen=True)\nclass Settings:\n    host: str\n",
        "import typing\n# practice: frozen-config\n"
        "class Settings(typing.NamedTuple):\n    host: str\n",
        "import typing as t\n# practice: frozen-config\n"
        "class Settings(t.NamedTuple):\n    host: str\n",
    ],
    ids=[
        "from-attr",
        "aliased",
        "module-alias",
        "attr-call",
        "define-frozen",
        "s-frozen",
        "dataclasses.dataclass",
        "aliased-module-dataclass",
        "typing.NamedTuple",
        "aliased-module-namedtuple",
    ],
)
def test_a_name_that_resolves_to_a_supported_origin_is_proof(src):
    assert _viol(src) == []


@pytest.mark.parametrize(
    "rebinding",
    [
        "def seal(cls): return cls\n",
        "async def seal(cls): return cls\n",
        "class seal: pass\n",
        "seal = identity\n",
        "seal: object\n",
        "seal += other\n",
        "seal, other = pair\n",
        "for seal in values: pass\n",
        "async def f():\n    async for seal in values: pass\n",
        "with context() as seal: pass\n",
        "try: pass\nexcept Exception as seal: pass\n",
        "if (seal := other): pass\n",
        "def f():\n    global seal\n",
        "def f(seal): pass\n",
        "def f():\n    seal = other\n",
        "from attrs import frozen as seal\n",
        "import attrs as seal\n",
        "del seal\n",
        "match value:\n    case {'key': seal}: pass\n",
    ],
)
@pytest.mark.parametrize("after", [False, True], ids=["before-class", "after-class"])
def test_an_imported_frozen_name_bound_twice_is_not_proof(rebinding, after):
    declaration = "# practice: frozen-config\n@seal\nclass Settings: pass\n"
    src = "from attrs import frozen as seal\n"
    src += declaration + rebinding if after else rebinding + declaration
    assert _names(src) == ["Settings"]


def test_module_alias_rebinding_is_not_proof():
    src = (
        "import attrs as a\na = other\n# practice: frozen-config\n"
        "@a.frozen\nclass Settings: pass\n"
    )
    assert _names(src) == ["Settings"]
