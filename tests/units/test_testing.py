"""Unit tests for the included testing tools."""

import functools
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import mock

import pytest
import reflex_base.config
from reflex_base.components.memo import MEMOS
from reflex_base.constants import IS_WINDOWS
from reflex_base.environment import environment
from reflex_base.registry import RegistrationContext

import reflex.app
import reflex.constants
import reflex.reflex as reflex_cli
import reflex.testing as reflex_testing
import reflex.utils.prerequisites
from reflex.state import State
from reflex.testing import AppHarness, AppHarnessProd
from reflex.utils.exec import should_prerender_routes


@pytest.fixture(autouse=True)
def fake_gc(monkeypatch) -> SimpleNamespace:
    """Replace the `gc` module of `reflex.testing` with one that records its calls.

    No harness started here may freeze the pytest process's heap: the freeze
    would outlive the test, and a real unfreeze would thaw Python 3.12's startup
    freeze. Each ``freeze()`` freezes one more object.

    Args:
        monkeypatch: pytest monkeypatch fixture

    Returns:
        The fake, with its calls in ``calls`` and its freeze count in ``frozen``.
    """
    fake = SimpleNamespace(frozen=0, calls=[])

    def freeze():
        fake.calls.append("freeze")
        fake.frozen += 1

    def unfreeze():
        fake.calls.append("unfreeze")
        fake.frozen = 0

    fake.get_freeze_count = lambda: fake.frozen
    fake.collect = lambda: fake.calls.append("collect")
    fake.freeze = freeze
    fake.unfreeze = unfreeze
    monkeypatch.setattr(reflex_testing, "gc", fake)
    return fake


def test_testing_module_does_not_import_uvicorn_at_module_load():
    """Importing reflex.testing does not require the AppHarness backend runtime."""
    assert "uvicorn" not in reflex_testing.__dict__


def test_prod_backend_restart_preserves_settings(tmp_path, monkeypatch, mocker):
    """Rebinding a production backend preserves workers and compile suppression.

    Args:
        tmp_path: Temporary directory for the harness.
        monkeypatch: Pytest fixture for temporary environment changes.
        mocker: Fixture for mocking backend startup and worker settings.
    """
    monkeypatch.setenv(environment.REFLEX_SKIP_COMPILE.name, "false")
    assert not environment.REFLEX_SKIP_COMPILE.get()
    harness = AppHarnessProd.create(root=tmp_path)
    harness.app_asgi = mock.AsyncMock()
    uvicorn = mocker.patch("reflex.testing._get_uvicorn").return_value
    thread = mocker.patch("reflex.testing.threading.Thread").return_value
    mocker.patch("reflex.utils.processes.get_num_workers", return_value=3)
    harness._start_backend(port=8123)
    uvicorn.Config.assert_called_once_with(
        app=harness.app_asgi,
        host="127.0.0.1",
        port=8123,
        workers=3,
    )
    assert environment.REFLEX_SKIP_COMPILE.get()
    thread.start.assert_called_once()


@pytest.mark.skip("Slow test that makes network requests.")
def test_app_harness(tmp_path):
    """Ensure that AppHarness can compile and start an app.

    Args:
        tmp_path: pytest tmp_path fixture
    """
    # Skip in Windows CI.
    if IS_WINDOWS:
        return

    def BasicApp():
        import reflex as rx

        class State(rx.State):
            pass

        app = rx.App(_state=State)
        app.add_page(lambda: rx.text("Basic App"), route="/", title="index")
        app._compile()

    with AppHarness.create(
        root=tmp_path,
        app_source=BasicApp,
    ) as harness:
        assert harness.app_instance is not None
        assert harness.backend is not None
        assert harness.frontend_url is not None
        assert harness.frontend_process is not None
        assert harness.frontend_process.poll() is None

    assert harness.frontend_process.poll() is not None


_START_STEPS = [
    "_initialize_app",
    "_start_backend",
    "_start_frontend",
    "_wait_frontend",
]


def _stub_start_steps(monkeypatch, harness: AppHarness, calls: list[str]) -> None:
    """Make each step of `AppHarness.start()` only record its name in `calls`.

    Args:
        monkeypatch: pytest monkeypatch fixture
        harness: The harness to stub.
        calls: The list each step appends its name to.
    """
    for step in _START_STEPS:
        monkeypatch.setattr(harness, step, functools.partial(calls.append, step))


def test_app_harness_freezes_the_started_app_until_stopped(
    tmp_path, monkeypatch, fake_gc
):
    """Each ``start()`` freezes the heap after its last step, and its ``stop()`` thaws it.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
        fake_gc: The recording stand-in for `gc`.
    """
    harness = AppHarness.create(root=tmp_path)
    _stub_start_steps(monkeypatch, harness, fake_gc.calls)
    started = [*_START_STEPS, "collect", "freeze"]

    harness.start()
    assert fake_gc.calls == started
    assert fake_gc.frozen == 1
    harness.stop()
    harness.start()
    harness.stop()

    assert fake_gc.calls == [*started, "unfreeze", *started, "unfreeze"]
    assert fake_gc.frozen == 0


def test_app_harness_leaves_an_earlier_freeze_alone(tmp_path, monkeypatch, fake_gc):
    """A harness started while something is frozen neither freezes nor thaws.

    ``gc.unfreeze()`` thaws every frozen object, so ``stop()`` could not give
    the earlier freeze back.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
        fake_gc: The recording stand-in for `gc`.
    """
    # Python 3.12's startup freeze.
    fake_gc.frozen = 375
    harness = AppHarness.create(root=tmp_path)
    _stub_start_steps(monkeypatch, harness, fake_gc.calls)

    harness.start()
    harness.stop()

    assert fake_gc.calls == _START_STEPS
    assert fake_gc.frozen == 375


def test_app_harness_stop_without_start_leaves_a_freeze_alone(tmp_path, fake_gc):
    """A harness that never started thaws nothing when stopped.

    Args:
        tmp_path: pytest tmp_path fixture
        fake_gc: The recording stand-in for `gc`.
    """
    fake_gc.frozen = 375

    AppHarness.create(root=tmp_path).stop()

    assert fake_gc.calls == []
    assert fake_gc.frozen == 375


def test_app_harness_second_stop_leaves_a_later_freeze_alone(
    tmp_path, monkeypatch, fake_gc
):
    """Only the first ``stop()`` after a start thaws the harness's freeze.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
        fake_gc: The recording stand-in for `gc`.
    """
    harness = AppHarness.create(root=tmp_path)
    _stub_start_steps(monkeypatch, harness, fake_gc.calls)
    harness.start()
    harness.stop()
    # Something else freezes between the two stops.
    fake_gc.frozen = 3

    harness.stop()

    assert fake_gc.calls == [*_START_STEPS, "collect", "freeze", "unfreeze"]
    assert fake_gc.frozen == 3


@pytest.mark.parametrize("frozen_before", [0, 375])
def test_app_harness_failed_start_neither_freezes_nor_thaws(
    tmp_path, monkeypatch, fake_gc, frozen_before
):
    """A ``start()`` that fails, and so stops itself, leaves the freeze count alone.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
        fake_gc: The recording stand-in for `gc`.
        frozen_before: The freeze count before the start.
    """
    fake_gc.frozen = frozen_before
    harness = AppHarness.create(root=tmp_path)
    _stub_start_steps(monkeypatch, harness, fake_gc.calls)

    def wait_frontend():
        msg = "Frontend did not start"
        raise RuntimeError(msg)

    monkeypatch.setattr(harness, "_wait_frontend", wait_frontend)

    with pytest.raises(RuntimeError) as exc_info:
        harness.start()

    assert exc_info.value.args == ("Frontend did not start",)
    assert fake_gc.calls == _START_STEPS[:-1]
    assert fake_gc.frozen == frozen_before


def test_app_harness_stops_when_interrupted_while_freezing(
    tmp_path, monkeypatch, fake_gc
):
    """An interrupt during the collection before the freeze still stops the harness.

    ``__exit__`` never runs when ``__enter__`` raises, so only ``start()`` can
    stop what it started.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
        fake_gc: The recording stand-in for `gc`.
    """
    harness = AppHarness.create(root=tmp_path)
    _stub_start_steps(monkeypatch, harness, fake_gc.calls)
    # Quitting the browsers is the one step stop() always runs.
    harness._frontends.append(
        mock.Mock(quit=functools.partial(fake_gc.calls.append, "quit"))
    )

    def collect():
        fake_gc.calls.append("collect")
        raise KeyboardInterrupt

    fake_gc.collect = collect

    with pytest.raises(KeyboardInterrupt):
        harness.start()

    assert fake_gc.calls == [*_START_STEPS, "collect", "quit"]
    assert fake_gc.frozen == 0


def test_app_harness_unfreezes_when_a_stop_step_raises(tmp_path, monkeypatch, fake_gc):
    """A failing cleanup step does not leave the heap frozen.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
        fake_gc: The recording stand-in for `gc`.
    """
    harness = AppHarness.create(root=tmp_path)
    _stub_start_steps(monkeypatch, harness, fake_gc.calls)
    harness.start()
    # Quitting the browsers is the one step stop() always runs.
    harness._frontends.append(
        mock.Mock(quit=mock.Mock(side_effect=RuntimeError("cleanup failed")))
    )

    with pytest.raises(ExceptionGroup) as exc_info:
        harness.stop()

    assert len(exc_info.value.exceptions) == 1
    assert isinstance(exc_info.value.exceptions[0], RuntimeError)
    assert exc_info.value.exceptions[0].args == ("cleanup failed",)
    assert fake_gc.calls == [*_START_STEPS, "collect", "freeze", "unfreeze"]
    assert fake_gc.frozen == 0


@pytest.fixture
def harness_mocks(monkeypatch):
    """Common mocks for AppHarness initialization tests.

    Args:
        monkeypatch: pytest monkeypatch fixture

    Yields:
        Namespace with fake_config and get_and_validate_app mock.
    """
    fake_config = SimpleNamespace(loglevel=None, module="test_app.test_app")
    fake_app = mock.Mock(
        _state_manager=None, _registration_context=RegistrationContext()
    )
    get_and_validate_app = mock.Mock(
        return_value=reflex.utils.prerequisites.AppInfo(
            app=fake_app,
            module=ModuleType(fake_config.module),
        )
    )

    monkeypatch.setattr(reflex_testing, "get_config", lambda: fake_config)
    monkeypatch.setattr(reflex_testing, "reload_config", lambda: fake_config)
    monkeypatch.setattr(reflex_base.config, "get_config", lambda: fake_config)
    monkeypatch.setattr(reflex_base.config, "reload_config", lambda: fake_config)
    monkeypatch.setattr(
        reflex.utils.prerequisites,
        "get_and_validate_app",
        get_and_validate_app,
    )

    # _initialize_app() sets a context that only stop() resets.
    token = RegistrationContext.set(RegistrationContext.ensure_context())
    yield SimpleNamespace(
        config=fake_config,
        get_and_validate_app=get_and_validate_app,
    )
    RegistrationContext.reset(token)


@pytest.mark.parametrize("previous", [None, "outer"])
@pytest.mark.parametrize("fail_start", [False, True])
def test_app_harness_restores_flag(
    tmp_path, harness_mocks, monkeypatch, previous, fail_start
):
    """A stopped harness must not affect subsequent ASGI launches.

    Args:
        tmp_path: Temporary app directory.
        harness_mocks: Mocked app loader.
        monkeypatch: Environment and startup overrides.
        previous: Flag value before entering the harness.
        fail_start: Whether loading the app fails.
    """
    flag = reflex.constants.APP_HARNESS_FLAG
    if previous is None:
        monkeypatch.delenv(flag, raising=False)
    else:
        monkeypatch.setenv(flag, previous)
    monkeypatch.setattr(reflex_cli, "_init", lambda **kwargs: None)
    harness = AppHarness.create(
        root=tmp_path, app_source="import reflex as rx", app_name="flag_app"
    )
    harness.app_module_path.parent.mkdir(parents=True, exist_ok=True)
    if fail_start:
        harness_mocks.get_and_validate_app.side_effect = RuntimeError("failed to load")
        with pytest.raises(RuntimeError, match=r"^failed to load$"):
            harness.start()
    else:
        harness._initialize_app()
        assert os.environ[flag] == "true"
        harness.stop()
    harness.stop()
    assert os.environ.get(flag) == previous


def test_app_harness_initialize_isolates_memo_registries(
    tmp_path, harness_mocks, monkeypatch
):
    """Each AppHarness initialization yields a fresh registration context.

    The global memo registry is also cleared so entries registered by a prior
    app do not leak into the new harness's registrations.

    Args:
        tmp_path: pytest tmp_path fixture
        harness_mocks: shared AppHarness mock setup
        monkeypatch: pytest monkeypatch fixture
    """
    monkeypatch.setattr(reflex_cli, "_init", lambda **kwargs: None)

    outer = RegistrationContext.ensure_context()
    # Pin a clean base so pollution on the outer context does not seed new harnesses.
    base = RegistrationContext()
    monkeypatch.setattr(AppHarness, "_base_registration_context", base)

    MEMOS["format_value", None] = mock.sentinel.memo

    harness = AppHarness.create(
        root=tmp_path / "memo_app",
        app_source="import reflex as rx\napp = rx.App()",
        app_name="memo_app",
    )
    harness.app_module_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        harness._initialize_app()

        new_ctx = RegistrationContext.get()
        assert new_ctx is not outer
        assert ("format_value", None) not in MEMOS
        harness_mocks.get_and_validate_app.assert_called_once_with(reload=True)
    finally:
        # `_initialize_app` attaches a new context without a matching __exit__.
        # Restore the outer context so other tests do not observe the leaked one.
        if harness._registry_token is not None:
            RegistrationContext.reset(harness._registry_token)


def test_app_harness_initialize_resets_leaked_prod_env_mode(
    tmp_path, preserve_memo_registries, harness_mocks, monkeypatch
):
    """A leaked prod REFLEX_ENV_MODE must not affect the next dev harness.

    ``AppHarnessProd`` runs ``export()``, which sets ``REFLEX_ENV_MODE=prod``
    process-wide and never restores it. A dev ``AppHarness`` compiling later in
    the same process would then write ``prerender: true`` into its dev
    react-router config, making the dev server serve prerendered page HTML
    whose hydration failures break event delivery.

    Args:
        tmp_path: pytest tmp_path fixture
        preserve_memo_registries: restores global memo registries after the test
        harness_mocks: shared AppHarness mock setup
        monkeypatch: pytest monkeypatch fixture
    """
    monkeypatch.setattr(reflex_cli, "_init", lambda **kwargs: None)
    monkeypatch.setenv("REFLEX_ENV_MODE", reflex.constants.Env.PROD.value)

    harness = AppHarness.create(
        root=tmp_path / "env_mode_app",
        app_source="import reflex as rx\napp = rx.App()",
        app_name="env_mode_app",
    )
    harness.app_module_path.parent.mkdir(parents=True, exist_ok=True)
    harness._initialize_app()

    assert environment.REFLEX_ENV_MODE.get() == reflex.constants.Env.DEV
    assert not should_prerender_routes()


def test_app_harness_initialize_preserves_existing_imported_app(
    tmp_path, preserve_memo_registries, harness_mocks, monkeypatch
):
    """A real (``app_source is None``) app is imported with ``reload=False`` and
    its registrations (incl. memos) are kept, not reset.

    Args:
        tmp_path: pytest tmp_path fixture
        preserve_memo_registries: restores global memo registries after the test
        harness_mocks: shared AppHarness mock setup
        monkeypatch: pytest monkeypatch fixture
    """
    monkeypatch.setattr(
        reflex.utils.prerequisites,
        "initialize_frontend_dependencies",
        lambda: None,
    )
    monkeypatch.setitem(
        sys.modules,
        harness_mocks.config.module,
        ModuleType(harness_mocks.config.module),
    )
    MEMOS["existing_memo", None] = mock.sentinel.memo

    harness = AppHarness.create(root=tmp_path / "plain_app")
    harness._initialize_app()

    harness_mocks.get_and_validate_app.assert_called_once_with(reload=False)
    # The real app's registrations (incl. memos) are preserved, not reset.
    assert ("existing_memo", None) in MEMOS


def test_app_harness_initialize_loads_real_app_config_before_frontend(
    tmp_path, harness_mocks, monkeypatch
):
    """A real app's ``.web`` is initialized from its own config, not a stale one.

    Args:
        tmp_path: pytest tmp_path fixture
        harness_mocks: shared AppHarness mock setup
        monkeypatch: pytest monkeypatch fixture
    """
    calls = []
    monkeypatch.setattr(
        reflex_testing, "reload_config", lambda: calls.append("reload_config")
    )
    monkeypatch.setattr(
        reflex.utils.prerequisites,
        "initialize_frontend_dependencies",
        lambda: calls.append("initialize_frontend_dependencies"),
    )

    AppHarness.create(root=tmp_path / "plain_app")._initialize_app()

    assert calls == ["reload_config", "initialize_frontend_dependencies"]


def _write_app_package(app_root: Path, name: str, modules: dict[str, str]) -> None:
    """Write an app's rxconfig and package below ``app_root``.

    Args:
        app_root: The app's root directory.
        name: The app name, which is also its package.
        modules: The source of each package module, by module name.
    """
    (app_root / name).mkdir(parents=True)
    (app_root / "rxconfig.py").write_text(
        f"import reflex as rx\n\nconfig = rx.Config(app_name={name!r})\n"
    )
    (app_root / name / "__init__.py").write_text("")
    for module, source in modules.items():
        (app_root / name / f"{module}.py").write_text(source)


def _write_real_app(root: Path, name: str) -> Path:
    """Write a real app whose states live in its top module and a submodule.

    Args:
        root: The directory to create the app in.
        name: The app name.

    Returns:
        The app's root directory.
    """
    _write_app_package(
        root / name,
        name,
        {
            "sub": (
                "import reflex as rx\n\n\n"
                "class SubState(rx.State):\n"
                "    value: int = 1\n\n"
                "    @rx.var(cache=False)\n"
                "    def doubled(self) -> int:\n"
                "        return self.value * 2\n"
            ),
            name: (
                "import reflex as rx\n\n"
                f"from {name}.sub import SubState\n\n\n"
                "class TopState(rx.State):\n"
                "    @rx.var\n"
                "    def hydrated(self) -> bool:\n"
                "        return self.is_hydrated\n\n\n"
                "app = rx.App()\n"
                "app.add_page(lambda: rx.text(SubState.doubled, TopState.hydrated), route='/')\n"
            ),
        },
    )
    return root / name


def _start_harness(harness: AppHarness) -> AppHarness:
    """Initialize ``harness``'s app without starting any server.

    Args:
        harness: The harness to initialize.

    Returns:
        The initialized harness.
    """
    harness._initialize_app()
    return harness


def _real_app_registrations(package: str) -> tuple:
    """Snapshot what the active context and the root state hold for ``package``.

    Args:
        package: The app package.

    Returns:
        The package's substates of the root state and its root dependency tracking.
    """
    states = {
        state
        for state in RegistrationContext.get().get_substates(State)
        if state.__module__.partition(".")[0] == package
    }
    full_names = {state.get_full_name() for state in states}
    return (
        states,
        {
            var: {dep for dep in deps if dep[0] in full_names}
            for var, deps in State._var_dependencies.items()
            if any(dep[0] in full_names for dep in deps)
        },
        State._potentially_dirty_states & full_names,
        State._always_dirty_substates & {state.get_name() for state in states},
    )


@pytest.fixture
def real_app_harness_env(monkeypatch):
    """Let apps written to disk go through ``AppHarness._initialize_app`` and ``stop``.

    Args:
        monkeypatch: pytest monkeypatch fixture

    Yields:
        Nothing; the app modules the test imported are removed afterwards.
    """
    monkeypatch.setattr(
        reflex.utils.prerequisites, "initialize_frontend_dependencies", lambda: None
    )
    # Other unit tests subclass BaseState directly, which App() rejects outside
    # tests, and leave states behind that a compile of the whole tree rejects.
    monkeypatch.setattr(reflex.app, "is_testing_env", lambda: True)
    monkeypatch.setattr(reflex.app.App, "__call__", lambda self: None)
    monkeypatch.setattr(
        AppHarness,
        "_base_registration_context",
        RegistrationContext.ensure_context().fork(),
    )
    monkeypatch.setattr(AppHarness, "_stripped_app_states", {})
    # stop() rewrites the root state's dependency tracking; keep the original.
    monkeypatch.setattr(
        State,
        "_var_dependencies",
        {var: set(deps) for var, deps in State._var_dependencies.items()},
    )
    for attr in ("_potentially_dirty_states", "_always_dirty_substates"):
        monkeypatch.setattr(State, attr, set(getattr(State, attr)))
    monkeypatch.setattr(sys, "path", list(sys.path))
    yield
    for name in [
        n for n in sys.modules if n.startswith(("real_app_", "generated_app"))
    ]:
        del sys.modules[name]


@pytest.mark.usefixtures("real_app_harness_env")
def test_app_harness_keeps_real_app_states_across_harnesses(tmp_path):
    """A real app's states come back for its next harness; real apps never share a context.

    A real app is imported only once, so ``stop()`` must not lose the states it
    strips, the next harness must still read its config from disk, and a second
    real app must not register into the first one's context.

    Args:
        tmp_path: pytest tmp_path fixture
    """
    roots = [_write_real_app(tmp_path, name) for name in ("real_app_a", "real_app_b")]

    def start(root: Path) -> AppHarness:
        return _start_harness(AppHarness.create(root=root))

    def expected(name: str) -> tuple:
        top, sub = sys.modules[f"{name}.{name}"].TopState, sys.modules[f"{name}.sub"]
        return (
            {top, sub.SubState},
            {"is_hydrated": {(top.get_full_name(), "hydrated")}},
            {top.get_full_name()},
            {sub.SubState.get_name()},
        )

    first = start(roots[0])
    assert _real_app_registrations("real_app_a") == expected("real_app_a")
    first.stop()
    assert _real_app_registrations("real_app_a") == (set(), {}, set(), set())

    (roots[0] / "rxconfig.py").write_text(
        "import reflex as rx\n\n"
        "config = rx.Config(app_name='real_app_a', frontend_path='/next')\n"
    )
    again = start(roots[0])
    assert again.app_instance is first.app_instance
    assert reflex_base.config.get_config().frontend_path == "/next"
    assert _real_app_registrations("real_app_a") == expected("real_app_a")
    again.stop()

    other = start(roots[1])
    assert other.app_instance is not None
    assert first.app_instance is not None
    assert (
        other.app_instance._registration_context
        is not first.app_instance._registration_context
    )
    assert _real_app_registrations("real_app_a") == (set(), {}, set(), set())
    assert _real_app_registrations("real_app_b") == expected("real_app_b")
    other.stop()


@pytest.mark.usefixtures("real_app_harness_env", "preserve_memo_registries")
def test_generated_app_harness_gives_back_the_memo_registry(tmp_path, monkeypatch):
    """A generated app's harness restores the memo registry it cleared when it stops.

    A real app is imported only once, so a memo it renders into a page at import
    time is registered only then. A generated app run in between must neither
    drop that memo nor leave its own behind for the real app's next compile.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
    """
    memo_source = (
        "import reflex as rx\n\n\n"
        "@rx.memo\n"
        "def {name}(label: rx.Var[str]) -> rx.Component:\n"
        "    return rx.text(label)\n\n\n"
        "app = rx.App()\n"
    )
    real_root = tmp_path / "real_app_memo"
    _write_app_package(
        real_root,
        "real_app_memo",
        {
            "real_app_memo": memo_source.format(name="card")
            + "app.add_page(card(label='Hello'), route='/')\n"
        },
    )
    monkeypatch.setattr(
        reflex_cli,
        "_init",
        lambda name, template: _write_app_package(Path.cwd(), name, {}),
    )

    real = _start_harness(AppHarness.create(root=real_root))
    real.stop()
    registry = dict(MEMOS)

    generated = _start_harness(
        AppHarness.create(
            root=tmp_path / "generated_app",
            app_source=memo_source.format(name="badge"),
            app_name="generated_app",
        )
    )
    # The registry holds a copy of each definition that records its owning page.
    assert MEMOS.keys() == {("Badge", "generated_app.generated_app")}
    assert (
        MEMOS["Badge", "generated_app.generated_app"].fn
        is sys.modules["generated_app.generated_app"].badge._definition.fn
    )
    generated.stop()

    assert registry == MEMOS
    real = _start_harness(AppHarness.create(root=real_root))
    assert registry == MEMOS
    assert (
        MEMOS["Card", "real_app_memo.real_app_memo"].fn
        is sys.modules["real_app_memo.real_app_memo"].card._definition.fn
    )
    real.stop()


def test_app_harness_frontend_env_has_development_condition(
    tmp_path, monkeypatch: pytest.MonkeyPatch, harness_mocks
) -> None:
    """The frontend dev server env enables the `development` export condition."""
    harness = AppHarness(
        app_name="testapp",
        app_source=None,
        app_path=tmp_path,
        app_module_path=tmp_path / "testapp.py",
    )
    monkeypatch.setattr(
        reflex_testing, "_frontend_dev_command", lambda: ["bun", "run", "dev"]
    )
    fake_socket = mock.Mock(getsockname=lambda: ("127.0.0.1", 8000))
    monkeypatch.setattr(
        AppHarness, "_poll_for_servers", lambda self, timeout: fake_socket
    )
    monkeypatch.setattr(
        reflex_testing.reflex.utils.build, "setup_frontend", lambda path: None
    )
    captured: dict = {}

    def fake_new_process(args, **kwargs):
        captured.update(kwargs, args=args)
        return mock.Mock()

    monkeypatch.setattr(
        reflex_testing.reflex.utils.processes, "new_process", fake_new_process
    )
    harness._start_frontend()
    assert captured["args"] == ["bun", "run", "dev"]
    assert "--conditions=development" in captured["env"]["NODE_OPTIONS"]
    assert harness_mocks.config.api_url == "http://localhost:8000"


def _wait_for_exit(backend: mock.Mock) -> threading.Thread:
    """Start a stand-in backend thread that runs until the backend is told to exit.

    Args:
        backend: The stand-in uvicorn server.

    Returns:
        The started thread.
    """

    def run():
        while not backend.should_exit:
            time.sleep(0.01)

    backend.should_exit = False
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


def _frontend_process() -> subprocess.Popen:
    """Start a stand-in frontend process, in its own session like the real one.

    Returns:
        The running process.
    """
    return subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        stdout=subprocess.PIPE,
        **reflex_testing.FRONTEND_POPEN_ARGS,
    )


def test_app_harness_stop_twice_is_a_noop(tmp_path):
    """A second ``stop()`` finds nothing left to stop instead of raising.

    A test that stops the harness itself still leaves the ``with`` block, which
    stops it again.

    Args:
        tmp_path: pytest tmp_path fixture
    """
    outer = RegistrationContext.ensure_context()
    harness = AppHarness.create(root=tmp_path, app_name="stoptwiceapp")
    harness._registry_token = RegistrationContext.set(RegistrationContext())
    backend = harness.backend = mock.Mock()
    harness.backend_thread = _wait_for_exit(backend)
    frontend_process = harness.frontend_process = _frontend_process()

    harness.stop()
    harness.stop()

    assert RegistrationContext.get() is outer
    assert frontend_process.returncode is not None
    assert not harness.backend_thread.is_alive()
    # Code reading the harness after the `with` block still finds what it ran.
    assert harness.backend is backend
    assert harness.frontend_process is frontend_process


def test_app_harness_stop_finishes_teardown_when_a_browser_fails_to_quit(tmp_path):
    """A browser that fails to quit does not stop the rest of the teardown.

    The other browsers, the registration context, the backend and the frontend
    are still stopped, and the quit errors are raised once cleanup is done.

    Args:
        tmp_path: pytest tmp_path fixture
    """
    outer = RegistrationContext.ensure_context()
    harness = AppHarness.create(root=tmp_path, app_name="browserquitfailsapp")
    harness._registry_token = RegistrationContext.set(RegistrationContext())
    backend = harness.backend = mock.Mock()
    harness.backend_thread = _wait_for_exit(backend)
    frontend_process = harness.frontend_process = _frontend_process()
    quit_error = RuntimeError("browser crashed")
    crashed = mock.Mock()
    crashed.quit.side_effect = quit_error
    healthy = mock.Mock()
    harness._frontends.extend([crashed, healthy])

    with pytest.raises(ExceptionGroup) as exc_info:
        harness.stop()

    assert exc_info.value.message == "Quitting the browsers of the harness failed"
    assert exc_info.value.exceptions == (quit_error,)
    healthy.quit.assert_called_once_with()
    assert harness._frontends == []
    assert RegistrationContext.get() is outer
    assert backend.should_exit
    assert frontend_process.returncode is not None
    assert not harness.backend_thread.is_alive()


def test_app_harness_prod_stop_joins_the_frontend_when_a_browser_fails_to_quit(
    tmp_path,
):
    """The production frontend server is joined even when a browser fails to quit.

    Args:
        tmp_path: pytest tmp_path fixture
    """
    harness = AppHarnessProd.create(root=tmp_path, app_name="prodquitfailsapp")
    frontend_server = harness.frontend_server = mock.Mock()
    harness.frontend_thread = _wait_for_exit(frontend_server)
    quit_error = RuntimeError("browser crashed")
    crashed = mock.Mock()
    crashed.quit.side_effect = quit_error
    harness._frontends.append(crashed)

    with pytest.raises(ExceptionGroup) as exc_info:
        harness.stop()

    assert exc_info.value.exceptions == (quit_error,)
    assert frontend_server.should_exit
    assert not harness.frontend_thread.is_alive()


def test_app_harness_failed_start_stops_what_it_started(tmp_path, monkeypatch):
    """A ``start()`` that fails part way stops what it already started.

    ``__enter__`` is ``start()``, so a failure there never reaches ``__exit__``;
    without this the backend thread and the registration context would leak.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
    """
    outer = RegistrationContext.ensure_context()
    harness = AppHarness.create(root=tmp_path, app_name="failedstartapp")
    backend = mock.Mock()

    def initialize_app():
        harness._registry_token = RegistrationContext.set(RegistrationContext())

    def start_backend():
        harness.backend = backend
        harness.backend_thread = _wait_for_exit(backend)

    def wait_frontend():
        msg = "Frontend did not start"
        raise RuntimeError(msg)

    def start_frontend():
        harness.frontend_process = _frontend_process()

    monkeypatch.setattr(harness, "_initialize_app", initialize_app)
    monkeypatch.setattr(harness, "_start_backend", start_backend)
    monkeypatch.setattr(harness, "_start_frontend", start_frontend)
    monkeypatch.setattr(harness, "_wait_frontend", wait_frontend)

    with pytest.raises(RuntimeError) as exc_info, harness:
        pytest.fail("A harness that failed to start must not run the block.")

    assert str(exc_info.value) == "Frontend did not start"
    assert harness.frontend_process is not None
    assert harness.frontend_process.returncode is not None
    assert backend.should_exit
    assert harness.backend_thread is not None
    assert not harness.backend_thread.is_alive()
    assert RegistrationContext.get() is outer


def test_app_harness_failed_start_keeps_its_error_when_cleanup_fails(
    tmp_path, monkeypatch
):
    """The startup failure is what a failed ``start()`` raises, even if cleanup fails.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
    """
    harness = AppHarness.create(root=tmp_path, app_name="cleanupfailsapp")

    def start_backend():
        msg = "uvicorn is not installed"
        raise ImportError(msg)

    def stop():
        msg = "psutil is not installed"
        raise ImportError(msg)

    monkeypatch.setattr(harness, "_initialize_app", lambda: None)
    monkeypatch.setattr(harness, "_start_backend", start_backend)
    monkeypatch.setattr(harness, "stop", stop)

    with pytest.raises(ImportError) as exc_info:
        harness.start()

    assert str(exc_info.value) == "uvicorn is not installed"
    assert exc_info.value.__notes__ == [
        (
            "Stopping the harness after it failed to start also failed: "
            "ImportError('psutil is not installed')"
        )
    ]


def test_app_harness_failed_start_leaves_the_callers_states(tmp_path, monkeypatch):
    """A start that fails before the harness has its own app forgets no states.

    Forgetting them would drop the states of an app the caller already
    imported, in the caller's own registration context.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
    """
    harness = AppHarness.create(root=tmp_path, app_name="earlyfailapp")
    reload_state_module = mock.Mock()

    def initialize_app():
        msg = "frontend dependencies failed to install"
        raise RuntimeError(msg)

    monkeypatch.setattr(harness, "_initialize_app", initialize_app)
    monkeypatch.setattr(harness, "_reload_state_module", reload_state_module)

    with pytest.raises(RuntimeError) as exc_info:
        harness.start()

    assert str(exc_info.value) == "frontend dependencies failed to install"
    reload_state_module.assert_not_called()


def test_app_harness_restart_waits_for_the_new_frontend(tmp_path, monkeypatch):
    """A restarted harness waits for its new frontend instead of keeping the old URL.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
    """
    harness = AppHarness.create(root=tmp_path, app_name="restartapp")
    harness.frontend_url = "http://127.0.0.1:3000/"
    seen_at_wait: list[str | None] = []

    def wait_frontend():
        seen_at_wait.append(harness.frontend_url)
        harness.frontend_url = "http://127.0.0.1:3001/"

    for step in ("_initialize_app", "_start_backend", "_start_frontend"):
        monkeypatch.setattr(harness, step, lambda: None)
    monkeypatch.setattr(harness, "_wait_frontend", wait_frontend)

    harness.start()

    assert seen_at_wait == [None]
    assert harness.frontend_url == "http://127.0.0.1:3001/"


def test_app_harness_reload_forgets_states_of_every_app_module(tmp_path, monkeypatch):
    """Reloading drops the states of every module of the app's package.

    A state defined outside the app module, with an always dirty var (as
    ``rx.dynamic`` adds), must not reach the deltas of the next harness app.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
    """
    import reflex as rx

    monkeypatch.setitem(sys.modules, "harnessapp", ModuleType("harnessapp"))
    monkeypatch.setitem(
        sys.modules, "harnessapp.states", ModuleType("harnessapp.states")
    )
    widget_state = type(
        "HarnessWidgetState",
        (rx.State,),
        {"__module__": "harnessapp.states"},
    )
    widget_state._evaluate(lambda state: rx.text("widget"))
    name = widget_state.get_name()
    assert name in rx.State._always_dirty_substates

    AppHarness.create(root=tmp_path, app_name="harnessapp")._reload_state_module()

    assert name not in rx.State._always_dirty_substates
    assert widget_state not in rx.State.get_substates()


def _harness_state(module: str) -> type:
    """Define a state class whose ``__module__`` is the given module.

    Args:
        module: The module name.

    Returns:
        The state class.
    """
    import reflex as rx

    return type("HarnessPackageState", (rx.State,), {"__module__": module})


def test_app_harness_reload_forgets_states_of_the_package_module(tmp_path, monkeypatch):
    """Reloading drops the states of the app package's own ``__init__``.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
    """
    import reflex as rx

    monkeypatch.setitem(sys.modules, "harnesspkg", ModuleType("harnesspkg"))
    state = _harness_state("harnesspkg")

    AppHarness.create(root=tmp_path, app_name="harnesspkg")._reload_state_module()

    assert state not in rx.State.get_substates()


def test_app_harness_reload_forgets_states_of_a_custom_app_module_package(
    tmp_path, monkeypatch
):
    """Reloading follows the package of the imported app module, not the app name.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
    """
    import reflex as rx

    monkeypatch.setitem(sys.modules, "customapp", ModuleType("customapp"))
    monkeypatch.setitem(sys.modules, "customapp.main", ModuleType("customapp.main"))
    monkeypatch.setitem(sys.modules, "customapp.states", ModuleType("customapp.states"))
    state = _harness_state("customapp.states")
    harness = AppHarness.create(root=tmp_path, app_name="harnessapp")
    harness.app_module = sys.modules["customapp.main"]

    harness._reload_state_module()

    assert state not in rx.State.get_substates()
