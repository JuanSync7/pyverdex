"""
title: Unit — the isolation guard judges each reach by the test's tier
kind: tests
layer: n/a
summary: Exercises the isolation guard's policy, event classification, store copies, usage records and scratch selection. Refused reaches name their axis and target. Unsafe scratch settings name their key. Child scratch roots differ by worker and use a fixed name without xdist. Redirecting child environments preserves tempfile at the session root. Repeating a child redirect preserves the environment and existing files. The child environment context restores both set and unset variables on exit and preserves tempfile's cached object and resolved directory after exit.
"""

import dataclasses
import ipaddress
import json
import os
import shutil
import socket
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

import isolation_guard as ig

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import config_loader

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[2]
_FULL = {
    "unit": {"network": "none", "writes": "temp", "stores": "temp"},
    "integration": {"network": "loopback", "writes": "temp", "stores": "temp"},
}


def _rule(network="none", writes="temp", stores="temp"):
    return ig.TierRule("unit", network, writes, stores)


def _inside(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    return str(root.resolve())


def _outside(tmp_path):
    out = tmp_path / "outside"
    out.mkdir(exist_ok=True)
    return out.resolve()


def _sock(family):
    return SimpleNamespace(family=family)


# --- writes ------------------------------------------------------------------


def test_an_open_for_writing_outside_the_roots_is_a_writes_violation(tmp_path):
    roots = (_inside(tmp_path),)
    target = _outside(tmp_path) / "f"
    got = ig.classify("open", (str(target), "w", 0), _rule(), roots)
    assert got is not None
    assert (got.axis, got.event, got.target, got.value) == (
        "writes",
        "open",
        str(target),
        "temp",
    )
    assert ig.classify("open", (roots[0] + "/f", "w", 0), _rule(), roots) is None


@pytest.mark.parametrize("mode", ["w", "a", "x", "r+", "wb", "ab+"])
def test_every_writing_mode_is_judged(tmp_path, mode):
    roots = (_inside(tmp_path),)
    target = str(_outside(tmp_path) / "f")
    assert ig.classify("open", (target, mode, 0), _rule(), roots) is not None


@pytest.mark.parametrize(
    "flags", [os.O_WRONLY, os.O_RDWR, os.O_CREAT, os.O_TRUNC, os.O_APPEND]
)
def test_os_open_is_judged_by_its_flags(tmp_path, flags):
    roots = (_inside(tmp_path),)
    target = str(_outside(tmp_path) / "f")
    assert ig.classify("open", (target, None, flags), _rule(), roots) is not None
    assert ig.classify("open", (target, None, os.O_RDONLY), _rule(), roots) is None


def test_a_read_and_a_file_descriptor_are_not_writes(tmp_path):
    roots = (_inside(tmp_path),)
    target = str(_outside(tmp_path) / "f")
    assert ig.classify("open", (target, "r", 0), _rule(), roots) is None
    assert ig.classify("open", (target, "rb", 0), _rule(), roots) is None
    assert ig.classify("open", (7, "w", os.O_WRONLY), _rule(), roots) is None


def test_the_null_device_and_a_pycache_are_allowed(tmp_path):
    roots = (_inside(tmp_path),)
    cache = _outside(tmp_path) / "__pycache__"
    assert ig.classify("open", (os.devnull, "w", 0), _rule(), roots) is None
    assert ig.classify("open", (str(cache / "m.pyc"), "wb", 0), _rule(), roots) is None
    assert ig.classify("os.mkdir", (str(cache), 0o777, -1), _rule(), roots) is None
    assert (
        ig.classify(
            "os.rename",
            (str(cache / "m.pyc.1"), str(cache / "m.pyc"), -1, -1),
            _rule(),
            roots,
        )
        is None
    )
    # pytest's assertion rewriter names its own pyc, and its temporary twin
    # carries the writer's process id.
    rewritten = str(cache / "test_m.cpython-311-pytest-8.3.2.pyc")
    for name in (rewritten, rewritten + ".4242", str(cache / "m.opt-1.pyc")):
        assert ig.classify("open", (name, None, os.O_WRONLY), _rule(), roots) is None
    assert ig.classify("os.remove", (rewritten + ".4242", -1), _rule(), roots) is None


@pytest.mark.parametrize(
    ("event", "args"),
    [
        ("open", ("{cache}/notes.json", "w", 0)),
        ("open", ("{cache}/m.pyc.tmp", "w", 0)),
        ("open", ("{cache}/m.pyc.", "w", 0)),
        ("os.remove", ("{cache}/notes.json", -1)),
        ("os.rename", ("{cache}/a", "{cache}/b", -1, -1)),
        ("os.truncate", ("{cache}/m.pyc", 0)),
        ("shutil.rmtree", ("{cache}", None)),
        ("os.mkdir", ("{cache}/sub", 0o777, -1)),
    ],
)
def test_a_pycache_allows_only_the_bytecode_the_interpreter_writes(
    tmp_path, event, args
):
    roots = (_inside(tmp_path),)
    cache = str(_outside(tmp_path) / "__pycache__")
    filled = tuple(a.format(cache=cache) if isinstance(a, str) else a for a in args)
    got = ig.classify(event, filled, _rule(), roots)
    assert got is not None and got.axis == "writes", (event, filled)


@pytest.mark.parametrize(
    ("event", "args"),
    [
        ("os.remove", ("{out}/f", -1)),
        ("os.rmdir", ("{out}/d", -1)),
        ("os.mkdir", ("{out}/d", 0o777, -1)),
        ("os.truncate", ("{out}/f", 0)),
        ("shutil.rmtree", ("{out}/d", None)),
        ("os.rename", ("{out}/a", "{in}/b", -1, -1)),
        ("os.rename", ("{in}/a", "{out}/b", -1, -1)),
        ("os.symlink", ("{in}/a", "{out}/l", -1)),
        ("os.link", ("{in}/a", "{out}/h", -1, -1)),
    ],
)
def test_each_tree_changing_event_outside_the_roots_is_a_violation(
    tmp_path, event, args
):
    inside = _inside(tmp_path)
    out = str(_outside(tmp_path))

    def fill(a):
        return a.format(out=out, **{"in": inside}) if isinstance(a, str) else a

    filled = tuple(fill(a) for a in args)
    got = ig.classify(event, filled, _rule(), (inside,))
    assert got is not None and got.axis == "writes" and got.event == event
    assert got.target.startswith(out + os.sep), got
    inside_only = tuple(
        a.format(out=inside, **{"in": inside}) if isinstance(a, str) else a
        for a in args
    )
    assert ig.classify(event, inside_only, _rule(), (inside,)) is None


def test_a_symbolic_link_is_judged_by_its_destination_only(tmp_path):
    inside = _inside(tmp_path)
    out = str(_outside(tmp_path))
    rule = _rule()
    assert (
        ig.classify("os.symlink", (out + "/t", inside + "/l", -1), rule, (inside,))
        is None
    )


@pytest.mark.parametrize("relative", [False, True])
def test_a_hard_link_cannot_bring_an_outside_inode_into_scratch(tmp_path, relative):
    inside = _inside(tmp_path)
    outside = _outside(tmp_path) / "live"
    source = str(outside)
    descriptor = -1
    if relative:
        descriptor = os.open(str(outside.parent), os.O_RDONLY)
        source = outside.name
    try:
        got = ig.classify(
            "os.link", (source, inside + "/alias", descriptor, -1), _rule(), (inside,)
        )
        assert got is not None and got.axis == "writes"
        assert got.target == str(outside)
    finally:
        if descriptor != -1:
            os.close(descriptor)


def test_a_hard_link_source_symlink_cannot_hide_an_outside_inode(tmp_path):
    inside = _inside(tmp_path)
    outside = _outside(tmp_path) / "live"
    source = Path(inside) / "source"
    source.symlink_to(outside)
    got = ig.classify(
        "os.link", (str(source), inside + "/alias", -1, -1), _rule(), (inside,)
    )
    assert got is not None and got.target == str(outside)
    assert (
        ig.classify(
            "os.link", (inside + "/file", inside + "/alias", -1, -1), _rule(), (inside,)
        )
        is None
    )


@pytest.mark.parametrize("second_name", ["live.db", "live.db-wal"])
def test_store_copies_with_colliding_names_keep_independent_siblings(
    tmp_path, second_name
):
    stores = [tmp_path / "left" / "live.db", tmp_path / "right" / second_name]
    for index, store in enumerate(stores):
        store.parent.mkdir()
        store.write_bytes(str(index).encode())
        store.with_name(store.name + "-wal").write_bytes(b"wal" + str(index).encode())
    policy = _policy(tmp_path, stores=[str(store) for store in stores])
    dest = str(tmp_path / "copies")
    copies = [
        ig.copy_store(policy, str(tmp_path), str(store), dest) for store in stores
    ]
    assert copies[0] != copies[1]
    for index, copy in enumerate(copies):
        assert copy.read_bytes() == str(index).encode()
        assert (
            copy.with_name(copy.name + "-wal").read_bytes()
            == b"wal" + str(index).encode()
        )
        assert ig.copy_store(policy, str(tmp_path), str(stores[index]), dest) == copy


def test_removing_a_link_is_judged_by_the_link_not_what_it_points_at(tmp_path):
    inside = _inside(tmp_path)
    out = _outside(tmp_path)
    (out / "t").write_text("x")
    link = Path(inside) / "l"
    link.symlink_to(out / "t")
    assert ig.classify("os.remove", (str(link), -1), _rule(), (inside,)) is None
    # Writing THROUGH the link reaches its target, so an open follows it.
    got = ig.classify("open", (str(link), "w", 0), _rule(), (inside,))
    assert got is not None and got.target == str(out / "t")


def test_a_directory_descriptor_resolves_through_proc(tmp_path):
    inside = _inside(tmp_path)
    out = _outside(tmp_path)
    fd_out = os.open(str(out), os.O_RDONLY)
    fd_in = os.open(inside, os.O_RDONLY)
    try:
        got = ig.classify("os.remove", ("x", fd_out), _rule(), (inside,))
        assert got is not None and got.target == str(out / "x")
        assert ig.classify("os.remove", ("x", fd_in), _rule(), (inside,)) is None
        # No /proc to read the descriptor through: the reach is skipped.
        assert (
            ig.classify(
                "os.remove",
                ("x", fd_out),
                _rule(),
                (inside,),
                fd_dir=str(tmp_path / "no-proc"),
            )
            is None
        )
    finally:
        os.close(fd_out)
        os.close(fd_in)


def test_a_relative_path_resolves_against_the_working_directory(tmp_path, monkeypatch):
    inside = _inside(tmp_path)
    monkeypatch.chdir(inside)
    assert ig.classify("open", ("f", "w", 0), _rule(), (inside,)) is None
    got = ig.classify("open", ("../outside/f", "w", 0), _rule(), (inside,))
    assert got is not None and got.target == str(_outside(tmp_path) / "f")


@pytest.mark.parametrize(
    ("event", "args"),
    [
        ("os.chmod", ("{path}", 0o777, -1)),
        ("os.utime", ("{path}", None, None, -1)),
        ("os.chown", ("{path}", 0, 0, -1)),
        ("os.setxattr", ("{path}", "user.k", b"v", 0)),
        ("os.removexattr", ("{path}", "user.k")),
        ("os.chflags", ("{path}", 0)),
    ],
)
def test_a_metadata_change_outside_the_roots_is_a_writes_violation(
    tmp_path, event, args
):
    inside = _inside(tmp_path)
    out = _outside(tmp_path)

    def fill(path):
        return tuple(a.format(path=path) if isinstance(a, str) else a for a in args)

    got = ig.classify(event, fill(str(out / "f")), _rule(), (inside,))
    assert got is not None and (got.axis, got.event) == ("writes", event)
    assert got.target == str(out / "f")
    assert ig.classify(event, fill(inside + "/f"), _rule(), (inside,)) is None
    # A file descriptor names no path: fchmod and its kin are not placed.
    fd_args = (7,) + fill("x")[1:]
    assert ig.classify(event, fd_args, _rule(), (inside,)) is None
    # The event does not say whether the call follows a link, so a link
    # inside the roots that points outside is judged at both ends.
    (out / "t").write_text("x")
    link = Path(inside) / ("l-" + event)
    link.symlink_to(out / "t")
    got = ig.classify(event, fill(str(link)), _rule(), (inside,))
    assert got is not None and got.target == str(out / "t")
    assert ig.classify(event, fill(str(out / "f")), _rule(writes="any"), ()) is None


def test_a_call_that_stays_on_the_link_is_judged_at_the_link(tmp_path):
    inside = _inside(tmp_path)
    out = _outside(tmp_path)
    (out / "t").write_text("x")
    link = Path(inside) / "l"
    link.symlink_to(out / "t")
    args = (str(link), None, None, -1)
    got = ig.classify("os.utime", args, _rule(), (inside,))
    assert got is not None and got.target == str(out / "t")
    assert ig.classify("os.utime", args, _rule(), (inside,), follows=False) is None
    # Staying on the link does not move a link that is itself outside.
    outer = out / "l"
    outer.symlink_to(out / "t")
    got = ig.classify(
        "os.utime", (str(outer), None, None, -1), _rule(), (inside,), follows=False
    )
    assert got is not None and got.target == str(outer)


@pytest.mark.parametrize(
    "code, local, value, follows",
    [
        (shutil.copystat.__code__, "follow", False, False),
        (shutil.copystat.__code__, "follow", True, True),
        (shutil.copystat.__code__, "other", False, True),
        (shutil._copyxattr.__code__, "follow_symlinks", False, False),
        (shutil._copyxattr.__code__, "follow_symlinks", True, True),
        (shutil.copytree.__code__, "follow", False, True),
    ],
)
def test_only_a_link_aware_caller_saying_so_stays_on_the_link(
    code, local, value, follows
):
    frame = SimpleNamespace(f_code=code, f_locals={local: value})
    assert ig._caller_follows(frame) is follows
    assert ig._caller_follows(None) is True


def test_copying_a_tree_with_an_outbound_link_reaches_nothing(tmp_path):
    # Under the guard this suite runs with: shutil.copystat and its xattr
    # copy stay on a link when symlinks=True, so the checkout is not touched.
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "link").symlink_to(_ROOT)
    (tmp_path / "src" / "f").write_text("x")
    shutil.copytree(str(tmp_path / "src"), str(tmp_path / "dst"), symlinks=True)
    assert os.readlink(str(tmp_path / "dst" / "link")) == str(_ROOT)


def test_a_metadata_change_through_a_directory_descriptor_is_placed(tmp_path):
    inside = _inside(tmp_path)
    out = _outside(tmp_path)
    fd_out = os.open(str(out), os.O_RDONLY)
    try:
        got = ig.classify("os.chmod", ("x", 0o644, fd_out), _rule(), (inside,))
        assert got is not None and got.target == str(out / "x")
        got = ig.classify("os.utime", ("x", None, None, fd_out), _rule(), (inside,))
        assert got is not None and got.target == str(out / "x")
    finally:
        os.close(fd_out)


def _fenced(tmp_path):
    """(roots, fenced, checkout): a root that holds the checkout."""
    holder = tmp_path / "holder"
    checkout = holder / "checkout"
    checkout.mkdir(parents=True)
    return (str(holder.resolve()),), (str(checkout.resolve()),), checkout.resolve()


def test_the_checkout_stays_outside_a_root_that_holds_it(tmp_path):
    roots, fenced, checkout = _fenced(tmp_path)
    target = str(checkout / "README.md")
    got = ig.classify("open", (target, "w", 0), _rule(), roots, fenced=fenced)
    assert got is not None and (got.axis, got.target) == ("writes", target)
    got = ig.classify("os.chmod", (target, 0o777, -1), _rule(), roots, fenced=fenced)
    assert got is not None and got.axis == "writes"
    got = ig.classify("sqlite3.connect", (target,), _rule(), roots, fenced=fenced)
    assert got is not None and got.axis == "stores"
    unix = (_sock(socket.AF_UNIX), str(checkout / "s"))
    got = ig.classify("socket.connect", unix, _rule(), roots, fenced=fenced)
    assert got is not None and got.axis == "network"
    # The rest of the root is still scratch.
    beside = roots[0] + "/beside.txt"
    assert ig.classify("open", (beside, "w", 0), _rule(), roots, fenced=fenced) is None
    assert ig.classify("open", (target, "w", 0), _rule(), roots) is None


def test_a_root_inside_the_checkout_is_scratch_again(tmp_path):
    roots, fenced, checkout = _fenced(tmp_path)
    basetemp = checkout / "bt"
    basetemp.mkdir()
    roots = roots + (str(basetemp),)
    target = str(basetemp / "f")
    assert ig.classify("open", (target, "w", 0), _rule(), roots, fenced=fenced) is None
    # A root that is the checkout itself is fenced: the fence wins a tie.
    same = (str(checkout),)
    got = ig.classify(
        "open", (str(checkout / "f"), "w", 0), _rule(), same, fenced=fenced
    )
    assert got is not None


def test_load_policy_fences_the_checkout(tmp_path):
    policy = _policy(tmp_path)
    assert policy.fenced == (os.path.realpath(str(tmp_path)),)


def test_writes_any_allows_a_write_anywhere(tmp_path):
    target = str(_outside(tmp_path) / "f")
    got = ig.classify(
        "open", (target, "w", 0), _rule(writes="any"), (_inside(tmp_path),)
    )
    assert got is None


# --- network -----------------------------------------------------------------


@pytest.mark.parametrize(
    "address",
    [
        ("127.0.0.1", 80),
        ("127.5.5.5", 80),
        ("localhost", 80),
        ("::1", 80, 0, 0),
        ("::ffff:127.0.0.1", 80, 0, 0),
    ],
)
def test_loopback_is_allowed_under_loopback_and_refused_under_none(address):
    family = socket.AF_INET6 if len(address) == 4 else socket.AF_INET
    for event in ("socket.connect", "socket.sendto"):
        args = (_sock(family), address)
        assert ig.classify(event, args, _rule(network="loopback"), ()) is None
        got = ig.classify(event, args, _rule(network="none"), ())
        assert got is not None and got.axis == "network" and got.value == "none"
        assert got.target == repr(address)
        assert ig.classify(event, args, _rule(network="any"), ()) is None


def test_sendmsg_is_judged_by_its_address_and_a_connected_one_by_its_connect():
    routable = (_sock(socket.AF_INET), ("192.0.2.1", 9))
    loop = (_sock(socket.AF_INET), ("127.0.0.1", 9))
    got = ig.classify("socket.sendmsg", routable, _rule(network="none"), ())
    assert got is not None and (got.axis, got.event) == ("network", "socket.sendmsg")
    assert got.target == repr(("192.0.2.1", 9))
    assert ig.classify("socket.sendmsg", routable, _rule(network="loopback"), ())
    assert ig.classify("socket.sendmsg", loop, _rule(network="loopback"), ()) is None
    assert ig.classify("socket.sendmsg", loop, _rule(network="none"), ()) is not None
    assert ig.classify("socket.sendmsg", routable, _rule(network="any"), ()) is None
    # No address: the socket is connected, and its connect was judged; or it
    # is one end of a socketpair, whose peer is this process.
    for family in (socket.AF_INET, socket.AF_UNIX):
        connected = (_sock(family), None)
        assert ig.classify("socket.sendmsg", connected, _rule(), ()) is None


def test_binding_a_unix_socket_is_a_write_of_its_path(tmp_path):
    inside = _inside(tmp_path)
    out = str(_outside(tmp_path))
    unix = _sock(socket.AF_UNIX)
    got = ig.classify("socket.bind", (unix, out + "/s"), _rule(), (inside,))
    assert got is not None and (got.axis, got.target) == ("writes", out + "/s")
    assert ig.classify("socket.bind", (unix, inside + "/s"), _rule(), (inside,)) is None
    assert ig.classify("socket.bind", (unix, b"\0name"), _rule(), (inside,)) is None
    assert ig.classify("socket.bind", (unix, "\0name"), _rule(), (inside,)) is None
    assert (
        ig.classify("socket.bind", (unix, out + "/s"), _rule(writes="any"), (inside,))
        is None
    )


def test_a_v4_mapped_loopback_is_loopback_on_an_interpreter_that_says_not(
    monkeypatch,
):
    # Measured: ipaddress calls ::ffff:127.0.0.1 loopback on 3.11.15 and not
    # on 3.6.8; the guard must agree on both, so the older answer is planted.
    monkeypatch.setattr(
        ipaddress.IPv6Address,
        "is_loopback",
        property(lambda self: int(self) == 1),
    )
    address = ("::ffff:127.0.0.1", 80, 0, 0)
    args = (_sock(socket.AF_INET6), address)
    assert ig.classify("socket.connect", args, _rule(network="loopback"), ()) is None
    mapped_out = (_sock(socket.AF_INET6), ("::ffff:192.0.2.1", 9, 0, 0))
    assert ig.classify("socket.connect", mapped_out, _rule(network="loopback"), ())


@pytest.mark.parametrize(
    "address",
    [
        ("192.0.2.1", 9),
        ("example.com", 80),
        ("::ffff:192.0.2.1", 9, 0, 0),
        ("2001:db8::1", 9, 0, 0),
    ],
)
def test_any_other_host_is_refused_under_loopback(address):
    family = socket.AF_INET6 if len(address) == 4 else socket.AF_INET
    got = ig.classify(
        "socket.connect", (_sock(family), address), _rule(network="loopback"), ()
    )
    assert got is not None and got.value == "loopback"
    assert got.target == repr(address)


def test_a_unix_socket_is_judged_by_the_roots(tmp_path):
    inside = _inside(tmp_path)
    out = str(_outside(tmp_path))
    unix = _sock(socket.AF_UNIX)
    for network in ("none", "loopback"):
        rule = _rule(network=network)
        assert (
            ig.classify("socket.connect", (unix, inside + "/s"), rule, (inside,))
            is None
        )
        assert (
            ig.classify(
                "socket.connect", (unix, (inside + "/s").encode()), rule, (inside,)
            )
            is None
        )
        got = ig.classify("socket.connect", (unix, out + "/s"), rule, (inside,))
        assert got is not None and got.target == out + "/s"
        abstract = ig.classify("socket.connect", (unix, "\0name"), rule, (inside,))
        assert abstract is not None and abstract.axis == "network"


# --- stores ------------------------------------------------------------------


@pytest.mark.parametrize("name", [":memory:", "", b":memory:"])
def test_an_in_memory_database_is_allowed(name):
    assert ig.classify("sqlite3.connect", (name,), _rule(), ()) is None


@pytest.mark.parametrize("name", ["file::memory:?cache=shared", "file:x?mode=memory"])
def test_a_file_name_is_judged_as_the_literal_file_sqlite_opens_without_uri(
    tmp_path, monkeypatch, name
):
    inside = _inside(tmp_path)
    out = _outside(tmp_path)
    # Without uri=True sqlite opens the name as a file in the working
    # directory, and the event does not carry the flag.
    monkeypatch.chdir(str(out))
    got = ig.classify("sqlite3.connect", (name,), _rule(), (inside,))
    assert got is not None and got.axis == "stores"
    assert got.target == str(out / name)
    monkeypatch.chdir(inside)
    assert ig.classify("sqlite3.connect", (name,), _rule(), (inside,)) is None


def test_a_database_outside_the_roots_is_a_stores_violation(tmp_path, monkeypatch):
    inside = _inside(tmp_path)
    out = _outside(tmp_path)
    # A `file:` name's literal reading lands in the working directory.
    monkeypatch.chdir(inside)
    for name in (str(out / "a.db"), (str(out / "a.db")).encode(), out / "a.db"):
        got = ig.classify("sqlite3.connect", (name,), _rule(), (inside,))
        assert got is not None
        assert (got.axis, got.event, got.target, got.value) == (
            "stores",
            "sqlite3.connect",
            str(out / "a.db"),
            "temp",
        )
    uri = "file:%s?mode=ro" % (out / "a%20b.db")
    got = ig.classify("sqlite3.connect", (uri,), _rule(), (inside,))
    assert got is not None and got.target == str(out / "a b.db")
    assert (
        ig.classify("sqlite3.connect", (inside + "/a.db",), _rule(), (inside,)) is None
    )
    assert (
        ig.classify("sqlite3.connect", ("file:%s/a.db" % inside,), _rule(), (inside,))
        is None
    )
    assert (
        ig.classify(
            "sqlite3.connect", (str(out / "a.db"),), _rule(stores="any"), (inside,)
        )
        is None
    )


def test_a_listed_store_is_refused_in_any_mode_unless_the_copy_reads_it(tmp_path):
    inside = _inside(tmp_path)
    store = str(_outside(tmp_path) / "live.db")
    stores = (store,)
    got = ig.classify("open", (store, "rb", 0), _rule(), (inside,), stores=stores)
    assert got is not None and (got.axis, got.event) == ("stores", "open")
    got = ig.classify(
        "open", (store + "-wal", "r", 0), _rule(), (inside,), stores=stores
    )
    assert got is not None and got.axis == "stores"
    allowed = ig.classify(
        "open", (store, "rb", 0), _rule(), (inside,), stores=stores, readable=(store,)
    )
    assert allowed is None
    # The allowance is for reading: a write to the store is still refused.
    still = ig.classify(
        "open", (store, "wb", 0), _rule(), (inside,), stores=stores, readable=(store,)
    )
    assert still is not None


def test_an_event_the_guard_does_not_judge_is_none(tmp_path):
    assert ig.classify("os.listdir", (str(tmp_path),), _rule(), ()) is None
    assert (
        ig.classify("socket.bind", (_sock(socket.AF_INET), ("0.0.0.0", 0)), _rule(), ())
        is None
    )


# --- the message and the tier ------------------------------------------------


def test_the_message_has_its_fixed_shape():
    v = ig.Violation(
        "open",
        "/srv/x",
        "writes",
        "temp",
        nodeid="tests/unit/t.py::test_a",
        phase="call",
        tier="unit",
    )
    assert v.message() == (
        "tests/unit/t.py::test_a [call] reached outside its tier 'unit': open /srv/x "
        "(writes=temp). Use tmp_path or the store_copy fixture; or exempt it with a "
        'reason in config/project.json tests.isolation.exempt.writes."tests/unit/t.py::test_a"'
    )


def _policy(tmp_path, tiers=None, exempt=None, stores=None):
    _write_config(tmp_path, tiers=tiers, exempt=exempt, stores=stores)
    return ig.load_policy(str(tmp_path))


def _write_config(tmp_path, tiers=None, exempt=None, stores=None, drop=()):
    isolation = {
        "tiers": _FULL if tiers is None else tiers,
        "exempt": {"network": {}, "writes": {}, "stores": {}}
        if exempt is None
        else exempt,
        "stores": [] if stores is None else stores,
    }
    for key in drop:
        del isolation[key]
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({"tests": {"isolation": isolation}}), encoding="utf-8"
    )


def test_the_closest_tier_marker_wins(tmp_path):
    policy = _policy(tmp_path)
    assert ig.rule_for(policy, ["integration", "unit"]).tier == "integration"
    assert ig.rule_for(policy, ["parametrize", "unit", "integration"]).tier == "unit"
    assert ig.rule_for(policy, ["integration"]).network == "loopback"


def test_an_unmarked_test_gets_the_strictest_rule(tmp_path):
    policy = _policy(tmp_path)
    for names in ([], ["slow"], ["smoke"]):
        rule = ig.rule_for(policy, names)
        assert (rule.network, rule.writes, rule.stores) == ("none", "temp", "temp")
    assert (ig.STRICTEST.network, ig.STRICTEST.writes, ig.STRICTEST.stores) == (
        "none",
        "temp",
        "temp",
    )


def _declared_markers(pytestconfig):
    """The marker names the project's pytest ini declares, read by pytest."""
    return {
        line.split(":", 1)[0].split("(", 1)[0].strip()
        for line in pytestconfig.getini("markers")
    }


def test_this_projects_policy_loads_a_rule_per_configured_tier(pytestconfig):
    policy = ig.load_policy(str(_ROOT))
    key = ("tests", "isolation", "tiers")
    rows = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(key),
        config_loader.CONFIG_FILE,
    )[key]
    assert rows, "no tier row in config/project.json -- zero items"
    assert {
        tier: (rule.network, rule.writes, rule.stores)
        for tier, rule in policy.tiers.items()
    } == {
        tier: (row["network"], row["writes"], row["stores"])
        for tier, row in rows.items()
    }
    # A tier no marker declares could never pick a rule.
    declared = _declared_markers(pytestconfig)
    assert set(policy.tiers) <= declared, sorted(set(policy.tiers) - declared)
    assert policy.roots, "no root a test may write under -- zero items"


def test_load_policy_resolves_stores_against_the_project(tmp_path):
    policy = _policy(tmp_path, stores=["data/live.db", "/abs/x.db"])
    assert policy.stores == (
        os.path.realpath(str(tmp_path / "data" / "live.db")),
        "/abs/x.db",
    )


@pytest.mark.parametrize(
    ("tiers", "key"),
    [
        (
            {"unit": {"network": "nowhere", "writes": "temp", "stores": "temp"}},
            "tests.isolation.tiers.unit.network",
        ),
        (
            {"unit": {"network": "none", "writes": "temp"}},
            "tests.isolation.tiers.unit.stores",
        ),
        (
            {
                "unit": {
                    "network": "none",
                    "writes": "temp",
                    "stores": "temp",
                    "disk": "x",
                }
            },
            "tests.isolation.tiers.unit.disk",
        ),
        ({"unit": "strict"}, "tests.isolation.tiers.unit"),
    ],
)
def test_load_policy_refuses_an_unknown_tier_value_naming_the_key(tmp_path, tiers, key):
    _write_config(tmp_path, tiers=tiers)
    with pytest.raises(ig.ConfigError) as caught:
        ig.load_policy(str(tmp_path))
    assert key in str(caught.value)


@pytest.mark.parametrize("reason", ["", "   "])
def test_load_policy_refuses_a_blank_reason(tmp_path, reason):
    nodeid = "tests/unit/t.py::test_a"
    _write_config(tmp_path, exempt={"writes": {nodeid: reason}})
    with pytest.raises(ig.ConfigError) as caught:
        ig.load_policy(str(tmp_path))
    assert 'tests.isolation.exempt.writes."%s"' % nodeid in str(caught.value)


def test_load_policy_refuses_an_unknown_axis_and_a_missing_table(tmp_path):
    _write_config(tmp_path, exempt={"disk": {}})
    with pytest.raises(ig.ConfigError) as caught:
        ig.load_policy(str(tmp_path))
    assert "tests.isolation.exempt.disk" in str(caught.value)
    _write_config(tmp_path, drop=("tiers",))
    with pytest.raises(ig.ConfigError) as caught:
        ig.load_policy(str(tmp_path))
    assert "tests.isolation.tiers" in str(caught.value)


def test_an_exempt_axis_left_out_exempts_nothing(tmp_path):
    policy = _policy(tmp_path, exempt={"writes": {"t::a": "a reason"}})
    assert policy.exempt == {
        "network": {},
        "writes": {"t::a": "a reason"},
        "stores": {},
    }


def test_install_is_idempotent():
    # conftest installed the guard when this session started.
    assert ig.install(ig.load_policy(str(_ROOT))) is False


# --- parallel workers --------------------------------------------------------


@pytest.fixture
def fresh_usage(monkeypatch, tmp_path):
    """The guard's record of what ran and what an exemption covered, empty for
    this test and the session's own put back after it, under a policy that
    exempts `t::a` on writes and `t::b` on network."""
    exempt = {"writes": {"t::a": "a reason"}, "network": {"t::b": "a"}}
    # The session's own policy with these exemptions: a policy loaded from
    # tmp_path would fence tmp_path as the checkout and refuse its removal.
    policy = dataclasses.replace(
        ig._STATE["policy"], exempt=_policy(tmp_path, exempt=exempt).exempt
    )
    monkeypatch.setitem(ig._STATE, "seen", set())
    monkeypatch.setitem(ig._STATE, "used", set())
    monkeypatch.setitem(ig._STATE, "policy", policy)


def test_usage_is_what_the_unused_exemption_check_reads(fresh_usage):
    # Set as begin and the hook set them: calling begin here would end the
    # session's own judgement of this test.
    ig._STATE["seen"].update(("t::a", "t::c"))
    ig._STATE["used"].add(("network", "t::b"))
    record = ig.usage()
    assert sorted(record) == ["seen", "used"]
    # This test's own call phase began too, so it is seen beside the two.
    assert [row for row in record["seen"] if row[0].startswith("t::")] == [
        ["t::a"],
        ["t::c"],
    ]
    assert record["used"] == [["network", "t::b"]]
    assert json.loads(json.dumps(record)) == record


def test_merged_records_are_judged_as_one_process(fresh_usage):
    # Worker one ran t::a and reached nothing; worker two ran t::b and used
    # its exemption. Neither alone sees both.
    ig.merge_usage({"seen": [["t::a"]], "used": []})
    ig.merge_usage({"seen": [["t::b"]], "used": [["network", "t::b"]]})
    assert ig.unused_exemptions() == [ig.unused_line("writes", "t::a")]
    ig.merge_usage({"seen": [], "used": [["writes", "t::a"]]})
    assert ig.unused_exemptions() == []


def test_a_merge_twice_changes_nothing(fresh_usage):
    record = {"seen": [["t::a"]], "used": [["writes", "t::a"]]}
    ig.merge_usage(record)
    once = ig.usage()
    ig.merge_usage(record)
    assert ig.usage() == once


@pytest.mark.parametrize(
    "record, part",
    [
        (None, "seen and used"),
        ({"seen": []}, "seen and used"),
        ({"seen": [], "used": [], "more": []}, "seen and used"),
        ({"seen": "t::a", "used": []}, "seen"),
        ({"seen": [["t::a", "x"]], "used": []}, "seen"),
        ({"seen": [], "used": [["t::a"]]}, "used"),
        ({"seen": [], "used": [["writes", 3]]}, "used"),
    ],
)
def test_a_record_of_another_shape_is_refused_whole(fresh_usage, record, part):
    ig.merge_usage({"seen": [["t::b"]], "used": []})
    before = ig.usage()
    with pytest.raises(ValueError) as caught:
        ig.merge_usage(record)
    assert part in str(caught.value)
    assert ig.usage() == before


def _workers_config(tmp_path, **tests):
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({"tests": tests}), encoding="utf-8"
    )
    return str(tmp_path)


@pytest.mark.parametrize("count", [0, 1, 4])
def test_the_worker_count_is_the_configured_one(tmp_path, count):
    assert ig.worker_count(_workers_config(tmp_path, workers=count)) == count


def test_no_configured_worker_count_is_one_process(tmp_path, capsys):
    assert ig.worker_count(_workers_config(tmp_path)) == 0
    assert "[using default] tests.workers = 0" in capsys.readouterr().err


@pytest.mark.parametrize("value", [-1, "4", 2.5, None])
def test_a_worker_count_the_loader_refuses_names_the_key(tmp_path, value):
    with pytest.raises(ig.ConfigError) as caught:
        ig.worker_count(_workers_config(tmp_path, workers=value))
    assert "tests.workers" in str(caught.value)


# --- the store copy ----------------------------------------------------------


def _store(tmp_path):
    live = _outside(tmp_path) / "live.db"
    live.write_bytes(b"main")
    (live.parent / "live.db-wal").write_bytes(b"wal")
    return live


def test_a_listed_store_is_copied_with_its_siblings(tmp_path):
    live = _store(tmp_path)
    policy = _policy(tmp_path, stores=[str(live)])
    dest = tmp_path / "t" / "stores"
    got = ig.copy_store(policy, str(tmp_path), str(live), str(dest))
    assert got == dest / "store-0" / "live.db"
    assert got.read_bytes() == b"main"
    assert got.with_name("live.db-wal").read_bytes() == b"wal"
    assert not got.with_name("live.db-shm").exists()
    assert sorted(p.name for p in got.parent.iterdir()) == ["live.db", "live.db-wal"]


def test_a_second_store_copy_changes_nothing(tmp_path):
    live = _store(tmp_path)
    policy = _policy(tmp_path, stores=[str(live)])
    dest = tmp_path / "t" / "stores"
    copy = ig.copy_store(policy, str(tmp_path), str(live), str(dest))
    first = {p.name: p.read_bytes() for p in copy.parent.iterdir()}
    ig.copy_store(policy, str(tmp_path), str(live), str(dest))
    assert {p.name: p.read_bytes() for p in copy.parent.iterdir()} == first


def test_an_unlisted_or_absent_store_is_refused_naming_the_key(tmp_path):
    live = _store(tmp_path)
    policy = _policy(tmp_path, stores=[str(live.with_name("gone.db"))])
    for name in (str(live), str(live.with_name("gone.db"))):
        with pytest.raises(ig.StoreError) as caught:
            ig.copy_store(policy, str(tmp_path), name, str(tmp_path / "d"))
        assert "tests.isolation.stores" in str(caught.value)


# --- the scratch root --------------------------------------------------------

_SCRATCH_VAR = "KEEL_TEST_SCRATCH"


def _scratch_config(tmp_path, value):
    checkout = tmp_path / "checkout"
    (checkout / "config").mkdir(parents=True)
    (checkout / "config" / "project.json").write_text(
        json.dumps({"tests": {"scratch_root": value}}), encoding="utf-8"
    )
    return str(checkout)


def _systemp(tmp_path):
    systemp = tmp_path / "systemp"
    systemp.mkdir(exist_ok=True)
    return str(systemp.resolve())


def test_the_scratch_root_is_the_configured_path_with_home_expanded(tmp_path):
    systemp = _systemp(tmp_path)
    absolute = str((tmp_path / "scratch").resolve())
    checkout = _scratch_config(tmp_path, absolute)
    assert ig.scratch_root(checkout, {}, systemp) == absolute
    tilde = "~/keel-unit-scratch-that-is-never-made"
    (Path(checkout) / "config" / "project.json").write_text(
        json.dumps({"tests": {"scratch_root": tilde}}), encoding="utf-8"
    )
    assert ig.scratch_root(checkout, {}, systemp) == os.path.realpath(
        os.path.expanduser(tilde)
    )
    assert not os.path.exists(os.path.expanduser(tilde))


def test_an_empty_variable_leaves_the_configured_root(tmp_path):
    configured = str((tmp_path / "configured").resolve())
    checkout = _scratch_config(tmp_path, configured)
    got = ig.scratch_root(checkout, {_SCRATCH_VAR: ""}, _systemp(tmp_path))
    assert got == configured
    with pytest.raises(ig.ConfigError) as caught:
        ig.scratch_root(checkout, {_SCRATCH_VAR: ""}, os.path.dirname(configured))
    assert _SCRATCH_VAR not in str(caught.value), str(caught.value)


def test_a_root_that_holds_the_checkout_is_accepted(tmp_path):
    checkout = _scratch_config(tmp_path, str(tmp_path.resolve()))
    assert ig.scratch_root(checkout, {}, _systemp(tmp_path)) == str(tmp_path.resolve())


def test_the_variable_wins_over_the_configured_root(tmp_path):
    checkout = _scratch_config(tmp_path, str(tmp_path / "configured"))
    chosen = str((tmp_path / "chosen").resolve())
    got = ig.scratch_root(checkout, {_SCRATCH_VAR: chosen}, _systemp(tmp_path))
    assert got == chosen


@pytest.mark.parametrize(
    "where", ["relative", "parent-part", "system-temp", "checkout"]
)
@pytest.mark.parametrize("source", ["config", "variable"])
def test_a_scratch_root_that_is_unsafe_is_refused_naming_the_key(
    tmp_path, where, source
):
    systemp = _systemp(tmp_path)
    base = tmp_path / source
    checkout = str(base / "checkout")
    value = {
        "relative": "scratch",
        "parent-part": str(tmp_path / "a" / ".." / "b"),
        "system-temp": os.path.join(systemp, "x"),
        "checkout": os.path.join(checkout, "scratch"),
    }[where]
    if source == "config":
        _scratch_config(base, value)
        environ = {}
    else:
        _scratch_config(base, str(tmp_path / "configured"))
        environ = {_SCRATCH_VAR: value}
    with pytest.raises(ig.ConfigError) as caught:
        ig.scratch_root(checkout, environ, systemp)
    assert "tests.scratch_root" in str(caught.value), str(caught.value)
    if source == "variable":
        assert _SCRATCH_VAR in str(caught.value), str(caught.value)
    assert sorted(os.listdir(systemp)) == []


def test_an_absent_scratch_root_is_refused_naming_the_key(tmp_path):
    checkout = tmp_path / "checkout"
    (checkout / "config").mkdir(parents=True)
    (checkout / "config" / "project.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ig.ConfigError) as caught:
        ig.scratch_root(str(checkout), {}, _systemp(tmp_path))
    assert "tests.scratch_root" in str(caught.value)


_MEMORY_KEY = "memory_scratch_root"
_FLOOR_KEY = "memory_scratch_min_free_mb"


def _memory_config(tmp_path, memory, floor=0, disk=None):
    """A checkout whose config names a disk root and *memory* as the memory
    root, with *floor* MiB as the free-space floor."""
    checkout = tmp_path / "checkout"
    (checkout / "config").mkdir(parents=True, exist_ok=True)
    disk = str((tmp_path / "disk").resolve()) if disk is None else disk
    tests = {"scratch_root": disk, _MEMORY_KEY: memory, _FLOOR_KEY: floor}
    (checkout / "config" / "project.json").write_text(
        json.dumps({"tests": tests}), encoding="utf-8"
    )
    return str(checkout), disk


def _shm(tmp_path):
    """A stand-in for a memory-backed directory: one that exists, closed to
    other writers whatever umask the suite runs under."""
    shm = tmp_path / "shm"
    shm.mkdir(exist_ok=True)
    shm.chmod(0o755)
    return shm.resolve()


def test_the_memory_root_is_chosen_private_to_the_user(tmp_path):
    memory = str(_shm(tmp_path) / "proj-tests")
    checkout, _ = _memory_config(tmp_path, memory)
    got = ig.choose_scratch(checkout, {}, _systemp(tmp_path))
    mine = "%s-%d" % (memory, os.getuid())
    assert got == ig.Scratch(mine, "memory", ""), got
    # Shared memory is world-writable, so only the user may enter theirs.
    assert os.stat(mine).st_mode & 0o777 == 0o700
    # A second call finds the directory it made and changes nothing.
    assert ig.choose_scratch(checkout, {}, _systemp(tmp_path)) == got
    assert os.stat(mine).st_mode & 0o777 == 0o700


def test_the_variable_wins_over_the_memory_root(tmp_path):
    memory = str(_shm(tmp_path) / "proj-tests")
    checkout, _ = _memory_config(tmp_path, memory)
    chosen = str((tmp_path / "chosen").resolve())
    got = ig.choose_scratch(checkout, {_SCRATCH_VAR: chosen}, _systemp(tmp_path))
    assert got == ig.Scratch(chosen, "variable", ""), got
    assert not os.path.exists("%s-%d" % (memory, os.getuid()))


def test_a_null_memory_root_leaves_the_disk_root(tmp_path):
    checkout, disk = _memory_config(tmp_path, None)
    got = ig.choose_scratch(checkout, {}, _systemp(tmp_path))
    assert got.path == disk and got.medium == "disk", got
    assert "tests.memory_scratch_root is null" in got.note, got


def test_an_absent_memory_root_leaves_the_disk_root(tmp_path):
    checkout = tmp_path / "checkout"
    (checkout / "config").mkdir(parents=True)
    disk = str((tmp_path / "disk").resolve())
    (checkout / "config" / "project.json").write_text(
        json.dumps({"tests": {"scratch_root": disk}}), encoding="utf-8"
    )
    got = ig.choose_scratch(str(checkout), {}, _systemp(tmp_path))
    assert got.path == disk and got.medium == "disk", got


def test_a_memory_root_whose_parent_is_missing_falls_back_naming_it(tmp_path):
    parent = tmp_path / "no-shm-on-this-host"
    checkout, disk = _memory_config(tmp_path, str(parent / "proj-tests"))
    got = ig.choose_scratch(checkout, {}, _systemp(tmp_path))
    assert got.path == disk and got.medium == "disk", got
    assert str(parent) in got.note and "does not exist" in got.note, got
    assert not parent.exists()


def test_a_memory_root_below_the_free_space_floor_falls_back_naming_both(tmp_path):
    memory = str(_shm(tmp_path) / "proj-tests")
    # More than any host holds, so the floor is never met.
    floor = 10**12
    checkout, disk = _memory_config(tmp_path, memory, floor)
    got = ig.choose_scratch(checkout, {}, _systemp(tmp_path))
    assert got.path == disk and got.medium == "disk", got
    assert "MiB free" in got.note and str(floor) in got.note, got
    assert _FLOOR_KEY in got.note, got
    mine = "%s-%d" % (memory, os.getuid())
    assert not os.path.exists(mine)
    # Nothing prunes the memory root while sessions fall back, so the note
    # names what earlier sessions left there; an absent root has nothing.
    assert mine not in got.note, got
    os.mkdir(mine)
    got = ig.choose_scratch(checkout, {}, _systemp(tmp_path))
    assert got.path == disk and "%s holds" % mine in got.note, got
    assert os.path.isdir(mine)


@pytest.mark.parametrize("planted", ["open-mode", "symlink", "file"])
def test_a_memory_root_someone_else_could_enter_falls_back_naming_why(
    tmp_path, planted
):
    shm = _shm(tmp_path)
    memory = str(shm / "proj-tests")
    mine = "%s-%d" % (memory, os.getuid())
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    if planted == "open-mode":
        os.mkdir(mine)
        os.chmod(mine, 0o755)
    elif planted == "symlink":
        os.symlink(str(elsewhere), mine)
    else:
        open(mine, "w").close()
    checkout, disk = _memory_config(tmp_path, memory)
    got = ig.choose_scratch(checkout, {}, _systemp(tmp_path))
    assert got.path == disk and got.medium == "disk", got
    assert mine in got.note, got
    assert sorted(os.listdir(str(elsewhere))) == []


@pytest.mark.parametrize(
    "where", ["relative", "parent-part", "system-temp", "checkout"]
)
def test_an_unsafe_memory_root_is_refused_naming_the_key(tmp_path, where):
    systemp = _systemp(tmp_path)
    checkout = str(tmp_path / "checkout")
    value = {
        "relative": "proj-tests",
        "parent-part": str(tmp_path / "a" / ".." / "b"),
        "system-temp": os.path.join(systemp, "proj-tests"),
        "checkout": os.path.join(checkout, "proj-tests"),
    }[where]
    _memory_config(tmp_path, value)
    with pytest.raises(ig.ConfigError) as caught:
        ig.choose_scratch(checkout, {}, systemp)
    assert "tests.memory_scratch_root" in str(caught.value), str(caught.value)
    assert sorted(os.listdir(systemp)) == []


def test_a_link_planted_at_the_configured_name_is_never_followed(tmp_path):
    systemp = _systemp(tmp_path)
    shm = _shm(tmp_path)
    memory = str(shm / "proj-tests")
    # Another user's link at the base name points where a root is refused;
    # following it would stop every user's session.
    os.symlink(systemp, memory)
    checkout, _ = _memory_config(tmp_path, memory)
    got = ig.choose_scratch(checkout, {}, systemp)
    assert got == ig.Scratch("%s-%d" % (memory, os.getuid()), "memory", ""), got


def test_a_trailing_slash_names_the_same_memory_root(tmp_path):
    memory = str(_shm(tmp_path) / "proj-tests")
    checkout, _ = _memory_config(tmp_path, memory + "/")
    got = ig.choose_scratch(checkout, {}, _systemp(tmp_path))
    assert got == ig.Scratch("%s-%d" % (memory, os.getuid()), "memory", ""), got


def test_a_memory_root_another_user_owns_falls_back(tmp_path, monkeypatch):
    memory = str(_shm(tmp_path) / "proj-tests")
    other = os.getuid() + 1
    # Made by this user with the private mode, so only the owner differs.
    mine = "%s-%d" % (memory, other)
    os.mkdir(mine, 0o700)
    monkeypatch.setattr(os, "getuid", lambda: other)
    checkout, disk = _memory_config(tmp_path, memory)
    got = ig.choose_scratch(checkout, {}, _systemp(tmp_path))
    assert got.path == disk and got.medium == "disk", got
    assert mine in got.note, got


@pytest.mark.parametrize("planted", ["private-file", "owner-cannot-write"])
def test_a_memory_root_this_user_cannot_use_falls_back(tmp_path, planted):
    memory = str(_shm(tmp_path) / "proj-tests")
    mine = "%s-%d" % (memory, os.getuid())
    if planted == "private-file":
        # The directory's own mode, so only the type tells it apart.
        os.close(os.open(mine, os.O_CREAT | os.O_WRONLY, 0o600))
        os.chmod(mine, 0o700)
    else:
        os.mkdir(mine, 0o500)
    try:
        checkout, disk = _memory_config(tmp_path, memory)
        got = ig.choose_scratch(checkout, {}, _systemp(tmp_path))
        assert got.path == disk and got.medium == "disk", got
        assert mine in got.note, got
    finally:
        os.chmod(mine, 0o700)


def test_a_umask_that_narrows_mkdir_still_gives_mode_0700(tmp_path):
    memory = str(_shm(tmp_path) / "proj-tests")
    checkout, _ = _memory_config(tmp_path, memory)
    # Owner write masked: mkdir alone would make the directory read-only.
    before = os.umask(0o277)
    try:
        got = ig.choose_scratch(checkout, {}, _systemp(tmp_path))
    finally:
        os.umask(before)
    assert got.medium == "memory", got
    assert os.stat(got.path).st_mode & 0o777 == 0o700


def test_a_parent_anyone_may_rename_in_falls_back(tmp_path):
    shm = _shm(tmp_path)
    # Writable by others without the sticky bit: anyone may rename the
    # checked directory away and put their own in its place.
    os.chmod(str(shm), 0o777)
    try:
        checkout, disk = _memory_config(tmp_path, str(shm / "proj-tests"))
        got = ig.choose_scratch(checkout, {}, _systemp(tmp_path))
        assert got.path == disk and got.medium == "disk", got
        assert "sticky" in got.note, got
        os.chmod(str(shm), 0o1777)
        got = ig.choose_scratch(checkout, {}, _systemp(tmp_path))
        assert got.medium == "memory", got
    finally:
        os.chmod(str(shm), 0o700)


def test_a_negative_free_space_floor_is_refused_naming_the_key(tmp_path):
    checkout, _ = _memory_config(tmp_path, str(_shm(tmp_path) / "p"), -1)
    with pytest.raises(ig.ConfigError) as caught:
        ig.choose_scratch(checkout, {}, _systemp(tmp_path))
    assert _FLOOR_KEY in str(caught.value), str(caught.value)


def test_pointing_temp_at_the_root_twice_changes_nothing_more(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", tempfile.tempdir)
    root = str((tmp_path / "scratch").resolve())
    environ = {"GIT_CEILING_DIRECTORIES": "/an/outer/ceiling"}
    ig.point_temp_at(root, environ)
    first = dict(environ)
    assert os.path.isdir(root)
    assert tempfile.tempdir == root
    assert first["TMPDIR"] == root
    assert first[_SCRATCH_VAR] == root
    assert first["GIT_CEILING_DIRECTORIES"] == os.pathsep.join(
        ["/an/outer/ceiling", root]
    )
    ig.point_temp_at(root, environ)
    assert environ == first
    assert sorted(os.listdir(str(tmp_path))) == ["scratch"]


def test_child_scratch_roots_are_distinct_per_worker(tmp_path):
    roots = [
        ig.child_scratch_root(str(tmp_path), {"PYTEST_XDIST_WORKER": worker})
        for worker in ("gw0", "gw1", "gw12")
    ]
    assert len(set(roots)) == 3
    assert [Path(root).name for root in roots] == [
        "children-gw0",
        "children-gw1",
        "children-gw12",
    ]
    assert all(Path(root).parent == tmp_path for root in roots)
    assert list(tmp_path.iterdir()) == []


def test_a_process_without_a_worker_has_a_fixed_child_root(tmp_path):
    root = ig.child_scratch_root(str(tmp_path), {})
    assert root == str(tmp_path / "children-main")
    assert root != ig.child_scratch_root(str(tmp_path), {"PYTEST_XDIST_WORKER": "gw0"})


@pytest.mark.parametrize("worker", [None, "gw0", "gw3"])
def test_pointing_children_at_the_root_twice_leaves_tempfile_untouched(
    tmp_path, monkeypatch, worker
):
    session = str(tmp_path / "session")
    monkeypatch.setattr(tempfile, "tempdir", session)
    environ = {"GIT_CEILING_DIRECTORIES": "/kept", "UNRELATED": "kept"}
    if worker is not None:
        environ["PYTEST_XDIST_WORKER"] = worker
    before = dict(environ)
    child = ig.child_scratch_root(session, environ)
    ig.point_children_at(session, environ)
    assert Path(child).is_dir()
    assert tempfile.gettempdir() == session
    assert environ == {**before, "TMPDIR": child, _SCRATCH_VAR: child}
    first = dict(environ)
    (Path(child) / "kept.txt").write_text("evidence", encoding="utf-8")
    ig.point_children_at(session, environ)
    assert environ == first
    assert tempfile.gettempdir() == session
    assert sorted(Path(session).iterdir()) == [Path(child)]
    assert (Path(child) / "kept.txt").read_text(encoding="utf-8") == "evidence"


@pytest.mark.parametrize("prior_tmpdir", ["/prior/tmpdir", None])
@pytest.mark.parametrize("prior_scratch", ["/prior/scratch", None])
def test_children_environment_restores_prior_values(
    tmp_path, monkeypatch, prior_tmpdir, prior_scratch
):
    prior = {"TMPDIR": prior_tmpdir, _SCRATCH_VAR: prior_scratch}
    for name, value in prior.items():
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    session = str(tmp_path)
    child = ig.child_scratch_root(session, os.environ)
    before_tempdir = tempfile.gettempdir()

    with ig.children_environment(session):
        assert os.environ["TMPDIR"] == child
        assert os.environ[_SCRATCH_VAR] == child
        assert Path(child).is_dir()
        assert tempfile.gettempdir() == before_tempdir

    for name, value in prior.items():
        assert os.environ.get(name) == value


def test_children_environment_leaves_tempfile_unchanged_after_exit(tmp_path):
    before_tempdir = tempfile.gettempdir()
    before_cached = tempfile.tempdir

    with ig.children_environment(str(tmp_path)):
        assert Path(os.environ["TMPDIR"]).is_dir()

    # Identity, not equality: a block that assigns an equal string has still
    # set tempfile.tempdir, and only the same object proves it was left alone.
    assert tempfile.tempdir is before_cached
    assert tempfile.gettempdir() == before_tempdir
