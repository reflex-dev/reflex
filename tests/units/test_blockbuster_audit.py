"""Unit tests for scripts/blockbuster_audit.py (the event-loop blocking audit)."""

import asyncio
import os
import sys
from collections import defaultdict
from pathlib import Path
from types import ModuleType

import pytest

from scripts import blockbuster_audit


@pytest.mark.parametrize("root_db", ["file", "symlink"])
def test_isolate_db_keeps_existing_databases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, root_db: str
):
    """The audit gets a fresh database; reflex.db files in the cwd and root survive.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
        root_db: Whether the root's reflex.db is a file or a symlink to one.
    """
    cwd, root = tmp_path / "cwd", tmp_path / "root"
    cwd.mkdir()
    root.mkdir()
    monkeypatch.chdir(cwd)
    (cwd / "reflex.db").write_text("cwd data")
    target = tmp_path / "target.db"
    target.write_text("target data")
    if root_db == "file":
        (root / "reflex.db").write_text("root data")
    else:
        try:
            (root / "reflex.db").symlink_to(target)
        except OSError:
            pytest.skip("symlinks are not supported here")
    for name in ("REFLEX_DB_URL", "REFLEX_ASYNC_DB_URL"):
        # setenv first so monkeypatch also removes the value the helper sets.
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)

    db_path = blockbuster_audit._isolate_db(root)

    assert (cwd / "reflex.db").read_text() == "cwd data"
    assert target.read_text() == "target data"
    assert (root / "reflex.db").read_text() == (
        "root data" if root_db == "file" else "target data"
    )
    assert db_path is not None
    assert db_path.parent.parent == root
    assert not db_path.exists()
    assert os.environ["REFLEX_DB_URL"] == f"sqlite:///{db_path.as_posix()}"
    assert (
        os.environ["REFLEX_ASYNC_DB_URL"] == f"sqlite+aiosqlite:///{db_path.as_posix()}"
    )


def test_isolate_db_leaves_explicit_urls_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """With both database URLs set, nothing is created, removed or changed.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setenv("REFLEX_DB_URL", "sqlite:///elsewhere.db")
    monkeypatch.setenv("REFLEX_ASYNC_DB_URL", "sqlite+aiosqlite:///elsewhere.db")
    (tmp_path / "reflex.db").write_text("root data")

    db_path = blockbuster_audit._isolate_db(tmp_path)

    assert (tmp_path / "reflex.db").read_text() == "root data"
    assert [path.name for path in tmp_path.iterdir()] == ["reflex.db"]
    assert db_path is None
    assert os.environ["REFLEX_DB_URL"] == "sqlite:///elsewhere.db"
    assert os.environ["REFLEX_ASYNC_DB_URL"] == "sqlite+aiosqlite:///elsewhere.db"


def test_report_matches_repo_frames_by_resolved_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Frames are matched to the repository by resolved path, not string prefix.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
    """
    repo = blockbuster_audit.REPO_ROOT
    # A relative pseudo-file must not resolve into the repo from a cwd inside it.
    monkeypatch.chdir(repo)
    frozen = ("<frozen runpy>", 1, "_run_code")
    findings = {
        "reflex": [
            frozen,
            (str(repo / "tests" / ".." / "reflex" / "state.py"), 10, "f"),
        ],
        # This test file's name contains the script's, and is not the script.
        "test": [(__file__, 20, "test_f")],
        "third": [frozen],
        "driver": [frozen, (blockbuster_audit.__file__, 30, "main")],
    }
    monkeypatch.setattr(blockbuster_audit, "_findings", {})
    monkeypatch.setattr(blockbuster_audit, "_counts", defaultdict(int))
    for name, frames in findings.items():
        key = (name, tuple((fn, func) for fn, _, func in frames))
        blockbuster_audit._findings[key] = frames
        blockbuster_audit._counts[key] = 1

    out = tmp_path / "report.txt"
    assert blockbuster_audit.report(out) == 3
    assert out.read_text() == (
        "\n=== [REFLEX] reflex  x1  innermost: reflex/state.py:10 f\n"
        "    <frozen runpy>:1  _run_code\n"
        "    reflex/state.py:10  f\n"
        "\n=== [TEST] test  x1  innermost: "
        "tests/units/test_blockbuster_audit.py:20 test_f\n"
        "    tests/units/test_blockbuster_audit.py:20  test_f\n"
        "\n=== [3RDPARTY] third  x1  innermost: <frozen runpy>:1 _run_code\n"
        "    <frozen runpy>:1  _run_code"
    )


def test_recording_wrapper_records_each_loop_call_once(
    monkeypatch: pytest.MonkeyPatch,
):
    """A wrapped call on a running loop is recorded once, without its nested calls.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setattr(blockbuster_audit, "_findings", {})
    monkeypatch.setattr(blockbuster_audit, "_counts", defaultdict(int))

    def wrap(func, name: str, can_block: bool = False):
        return blockbuster_audit._wrap_blocking_recording(
            [], [], func, name, [], lambda: can_block
        )

    inner = wrap(lambda: "read", "inner")
    outer = wrap(inner, "outer")
    allowed = wrap(lambda: "allowed", "allowed", can_block=True)

    async def on_loop() -> list[str]:  # noqa: RUF029
        return [outer(), inner(), allowed()]

    assert outer() == "read"
    assert blockbuster_audit._counts == {}

    assert asyncio.run(on_loop()) == ["read", "read", "allowed"]
    assert {name: n for (name, _), n in blockbuster_audit._counts.items()} == {
        "outer": 1,
        "inner": 1,
    }
    assert [name for name, _ in blockbuster_audit._findings] == ["outer", "inner"]
    assert blockbuster_audit._recording.active is False


def test_recorded_call_sites_stay_distinct(monkeypatch: pytest.MonkeyPatch):
    """Two callers of one blocking function are two findings.

    This file's path contains the script's name, which must not drop its frames
    from what tells call sites apart.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setattr(blockbuster_audit, "_findings", {})
    monkeypatch.setattr(blockbuster_audit, "_counts", defaultdict(int))
    read = blockbuster_audit._wrap_blocking_recording(
        [], [], lambda: "read", "os.stat", [], lambda: False
    )

    def first_site() -> str:
        return read()

    def second_site() -> str:
        return read()

    async def on_loop() -> None:  # noqa: RUF029
        first_site()
        second_site()
        second_site()

    asyncio.run(on_loop())

    assert {
        (name, frames[-1][2]): blockbuster_audit._counts[name, sig]
        for (name, sig), frames in blockbuster_audit._findings.items()
    } == {("os.stat", "first_site"): 1, ("os.stat", "second_site"): 2}


def _fake_blockbuster(monkeypatch: pytest.MonkeyPatch, **attrs: object) -> ModuleType:
    """Install a stand-in for the blockbuster package.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        attrs: The attributes of its ``blockbuster.blockbuster`` module.

    Returns:
        The stand-in ``blockbuster.blockbuster`` module.
    """
    package = ModuleType("blockbuster")
    module = ModuleType("blockbuster.blockbuster")
    for name, value in attrs.items():
        setattr(module, name, value)
    package.blockbuster = module  # pyright: ignore[reportAttributeAccessIssue]
    monkeypatch.setitem(sys.modules, "blockbuster", package)
    monkeypatch.setitem(sys.modules, "blockbuster.blockbuster", module)
    return module


def test_activate_swaps_in_the_recording_wrapper(monkeypatch: pytest.MonkeyPatch):
    """Activating replaces blockbuster's wrapper before its checks are installed.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
    """
    activated = []

    def _wrap_blocking(
        modules,
        excluded_modules,
        func,
        func_name,
        can_block_functions,
        can_block_predicate,
    ):
        return func

    class BlockBuster:
        def activate(self) -> None:
            activated.append(module._wrap_blocking)

    module = _fake_blockbuster(
        monkeypatch, _wrap_blocking=_wrap_blocking, BlockBuster=BlockBuster
    )

    assert isinstance(blockbuster_audit.activate(), BlockBuster)
    assert activated == [blockbuster_audit._wrap_blocking_recording]


@pytest.mark.parametrize("wrapper", [None, lambda func, func_name: func])
def test_activate_rejects_a_blockbuster_it_cannot_patch(
    monkeypatch: pytest.MonkeyPatch, wrapper
):
    """A blockbuster without the expected wrapper fails instead of raising on use.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        wrapper: The ``_wrap_blocking`` the installed blockbuster has, if any.
    """
    activated = []

    class BlockBuster:
        def activate(self) -> None:
            activated.append(self)

    attrs = {} if wrapper is None else {"_wrap_blocking": wrapper}
    _fake_blockbuster(monkeypatch, BlockBuster=BlockBuster, **attrs)

    with pytest.raises(RuntimeError) as err:
        blockbuster_audit.activate()

    assert str(err.value) == (
        "blockbuster._wrap_blocking is missing or takes other arguments than "
        "(modules, excluded_modules, func, func_name, can_block_functions, "
        "can_block_predicate); update scripts/blockbuster_audit.py for this "
        "blockbuster release."
    )
    assert activated == []


def test_report_creates_the_report_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The report's directory is created, as the default one may not exist yet.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setattr(blockbuster_audit, "_findings", {})
    monkeypatch.setattr(blockbuster_audit, "_counts", defaultdict(int))
    out = tmp_path / "new" / "report.txt"

    assert blockbuster_audit.report(out) == 0
    assert out.read_text() == ""
