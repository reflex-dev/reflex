import sys
from pathlib import Path

import pytest

from reflex.utils.misc import get_module_path


@pytest.fixture
def sys_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Make a temporary directory the only sys.path entry.

    Args:
        tmp_path: The temporary directory.
        monkeypatch: The pytest monkeypatch fixture.

    Returns:
        The temporary directory.
    """
    monkeypatch.setattr(sys, "path", [str(tmp_path)])
    return tmp_path


def test_get_module_path_module_and_package(sys_path: Path):
    """Resolve packages, submodules and missing modules.

    Args:
        sys_path: The only sys.path entry.
    """
    (sys_path / "app").mkdir()
    (sys_path / "app" / "__init__.py").touch()
    (sys_path / "app" / "app.py").touch()

    assert get_module_path("app") == sys_path / "app" / "__init__.py"
    assert get_module_path("app.app") == sys_path / "app" / "app.py"
    assert get_module_path("missing") is None
    assert get_module_path("app.missing") is None


def test_get_module_path_package_shadows_module(sys_path: Path):
    """A regular package wins over a same-named module file.

    Args:
        sys_path: The only sys.path entry.
    """
    (sys_path / "app.py").touch()
    (sys_path / "app").mkdir()
    (sys_path / "app" / "__init__.py").touch()
    (sys_path / "app" / "app.py").touch()

    assert get_module_path("app") == sys_path / "app" / "__init__.py"
    assert get_module_path("app.app") == sys_path / "app" / "app.py"


def test_get_module_path_module_shadows_namespace_dir(sys_path: Path):
    """A module file wins over a same-named directory without __init__.py.

    Args:
        sys_path: The only sys.path entry.
    """
    (sys_path / "app.py").touch()
    (sys_path / "app").mkdir()

    assert get_module_path("app") == sys_path / "app.py"
"""Tests for reflex.utils.misc."""

import threading

import pytest
from reflex_base.event.context import EventContext
from reflex_base.state.token import BaseStateToken

from reflex.istate.manager import StateManager
from reflex.state import BaseState
from reflex.utils.misc import run_in_thread


class ThreadWriteState(BaseState):
    """A state written by a function that runs in a thread."""

    count: int = 0
    thread_name: str = ""


@pytest.mark.asyncio
async def test_run_in_thread_writes_state_under_the_event_lock(
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
):
    """A sync helper run with run_in_thread writes the state its event holds.

    Args:
        token: The client token.
        state_manager: The state manager to exercise.
        attached_mock_event_context: The attached event context.
    """
    ctx = attached_mock_event_context
    async with ctx.modify_state(
        BaseStateToken(ident=token, cls=ThreadWriteState)
    ) as root:
        state = await root.get_state(ThreadWriteState)

        def write() -> int:
            state.count += 1
            state.thread_name = threading.current_thread().name
            return state.count

        assert await run_in_thread(write) == 1
        assert state.count == 1
        # The loop's default executor names its threads asyncio_<n>.
        assert state.thread_name.split("_")[0] == "asyncio"

    async with ctx.modify_state(
        BaseStateToken(ident=token, cls=ThreadWriteState)
    ) as root:
        assert (await root.get_state(ThreadWriteState)).count == 1


@pytest.mark.asyncio
async def test_run_in_thread_rejects_async_function():
    """run_in_thread only runs sync functions."""

    async def coro() -> None:
        pass

    with pytest.raises(ValueError) as err:
        await run_in_thread(coro)
    assert str(err.value) == "func must be a non-async function"
