"""Unit tests for the included testing tools."""

import functools
import importlib
import os
import subprocess
import sys
import threading
import time
from types import ModuleType, SimpleNamespace
from typing import cast
from unittest import mock

import pytest
import reflex_base.config
from reflex_base.components.memo import MEMOS
from reflex_base.constants import IS_WINDOWS
from reflex_base.environment import environment
from reflex_base.registry import RegistrationContext

import reflex.constants
import reflex.reflex as reflex_cli
import reflex.testing as reflex_testing
import reflex.utils.prerequisites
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

    Returns:
        Namespace with fake_config and get_and_validate_app mock.
    """
    fake_config = SimpleNamespace(loglevel=None, module="test_app.test_app")
    fake_app = mock.Mock(_state_manager=None)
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

    return SimpleNamespace(
        config=fake_config,
        get_and_validate_app=get_and_validate_app,
    )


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


def test_app_harness_initialize_reloads_existing_imported_app(
    tmp_path, harness_mocks, monkeypatch
):
    """Ensure pre-existing imported apps are reloaded after memo registry reset.

    Args:
        tmp_path: pytest tmp_path fixture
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

    harness = AppHarness.create(root=tmp_path / "plain_app")
    harness._initialize_app()

    harness_mocks.get_and_validate_app.assert_called_once_with(reload=True)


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


def test_app_harness_preserves_newly_imported_shared_module_states(
    tmp_path, monkeypatch
):
    """A shared module's top-level states remain registered for the next app.

    App-owned and dynamically-created states must not leak into the base context.

    Args:
        tmp_path: pytest temporary directory
        monkeypatch: pytest monkeypatch fixture
    """
    import reflex as rx
    from reflex.state import _shared_storage_groups, reload_state_module

    base = RegistrationContext()
    monkeypatch.setattr(AppHarness, "_base_registration_context", base)
    app_package = "harnessapp"
    monkeypatch.setitem(sys.modules, app_package, ModuleType(app_package))
    app_module = ModuleType(f"{app_package}.main")
    monkeypatch.setitem(sys.modules, app_module.__name__, app_module)

    active = base.fork()
    token = RegistrationContext.set(active)
    modules_before_app_load = set(sys.modules)
    shared_module_name = "shared_state_package.states"
    shared_module = ModuleType(shared_module_name)
    monkeypatch.setitem(sys.modules, shared_module_name, shared_module)
    shared_module.__dict__["rx"] = rx
    exec(
        "class SharedState(rx.State):\n"
        "    count: int = 0\n"
        "    shared_storage: str = rx.LocalStorage(name='harness-shared', sync=True)\n"
        "    def increment(self):\n"
        "        self.count += 1\n"
        "class ReaderState(rx.State):\n"
        "    @rx.var(deps=[SharedState.count], auto_deps=False)\n"
        "    async def doubled(self) -> int:\n"
        "        shared = await self.get_state(SharedState)\n"
        "        return shared.count * 2\n",
        shared_module.__dict__,
    )
    shared_state = shared_module.__dict__["SharedState"]
    reader_state = shared_module.__dict__["ReaderState"]

    app_states_module = ModuleType(f"{app_package}.states")
    monkeypatch.setitem(sys.modules, app_states_module.__name__, app_states_module)
    app_states_module.__dict__["rx"] = rx
    app_states_module.__dict__["SharedState"] = shared_state
    exec(
        "class AppState(SharedState):\n"
        "    local_count: int = 0\n"
        "    app_storage: str = rx.LocalStorage(name='harness-shared', sync=True)\n"
        "    @rx.var(deps=[SharedState.count], auto_deps=False)\n"
        "    def computed(self) -> int:\n"
        "        return self.count\n",
        app_states_module.__dict__,
    )
    app_state = app_states_module.__dict__["AppState"]
    shared_module.__dict__["AppState"] = app_state
    exec(
        "class AppBoundReaderState(rx.State):\n"
        "    @rx.var(deps=[AppState.local_count], auto_deps=False)\n"
        "    async def local_count(self) -> int:\n"
        "        app_state = await self.get_state(AppState)\n"
        "        return app_state.local_count\n",
        shared_module.__dict__,
    )

    dynamic_state = type(
        "DynamicState",
        (rx.State,),
        {"__module__": shared_module_name},
    )
    harness = AppHarness(
        app_name=app_package,
        app_source=None,
        app_path=tmp_path,
        app_module_path=tmp_path / "harnessapp.py",
        app_module=app_module,
        _registry_token=token,
    )
    harness._modules_before_app_load = modules_before_app_load
    backend = harness.backend = mock.Mock(should_exit=False)

    monkeypatch.setitem(sys.modules, "psutil", mock.Mock())
    try:
        assert shared_state._var_dependencies["count"] == {
            (app_state.get_full_name(), "computed"),
            (reader_state.get_full_name(), "doubled"),
        }
        state_root = shared_state.get_root_state()
        expected_group = (
            (shared_state, "shared_storage", True),
            (app_state, "app_storage", True),
        )
        assert _shared_storage_groups(state_root, active) == (expected_group,)
        previous_schema = state_root._to_frontend_schema()
        harness.stop()

        assert backend.should_exit is True
        with active:
            assert _shared_storage_groups(state_root, active) == ()
            assert state_root._to_frontend_schema() != previous_schema
        assert base.base_states[shared_state.get_full_name()] is shared_state
        assert base.base_states[reader_state.get_full_name()] is reader_state
        assert shared_state._var_dependencies == {
            "count": {(reader_state.get_full_name(), "doubled")}
        }
        assert any(
            registered.handler is shared_state.event_handlers["increment"]
            for registered in base.event_handlers.values()
        )
        assert app_state.get_full_name() not in base.base_states
        assert dynamic_state.get_full_name() not in base.base_states
    finally:
        # The external module remains in the base registry only for this test.
        active_token = RegistrationContext.set(active)
        reload_state_module(shared_module_name)
        reload_state_module(app_states_module.__name__)
        RegistrationContext.reset(active_token)


def test_app_harness_restarts_multi_module_app_without_reimporting_states(
    tmp_path, harness_mocks, monkeypatch
):
    """Restarting an app restores cached state submodules without re-importing them.

    Args:
        tmp_path: Temporary directory for generated app files.
        harness_mocks: Mocked app initialization dependencies.
        monkeypatch: Pytest fixture for registration and import isolation.
    """
    import reflex as rx
    from reflex.state import all_base_state_classes, reload_state_module

    app_package = "restartable_harness_app"
    harness_mocks.config.module = f"{app_package}.main"
    base = RegistrationContext()
    monkeypatch.setattr(AppHarness, "_base_registration_context", base)
    monkeypatch.setattr(AppHarness, "_cached_app_state_modules", {})
    monkeypatch.setattr(reflex_cli, "_init", lambda **kwargs: None)

    package_module = ModuleType(app_package)
    package_module.__path__ = []
    package_module.__dict__["rx"] = rx
    app_module = ModuleType(f"{app_package}.main")
    app_module.__dict__["rx"] = rx
    state_module = ModuleType(f"{app_package}.states")
    state_module.__dict__["rx"] = rx
    monkeypatch.setitem(sys.modules, app_package, package_module)
    monkeypatch.setitem(sys.modules, app_module.__name__, app_module)
    monkeypatch.setitem(sys.modules, state_module.__name__, state_module)

    app_info = reflex.utils.prerequisites.AppInfo(
        app=mock.Mock(_state_manager=None), module=app_module
    )
    factory_states = []

    def load_or_check_app(*args, **kwargs):
        if not hasattr(package_module, "AppState"):
            exec(
                "class AppState(rx.State):\n"
                "    count: int = 0\n"
                "    @rx.var(cache=False)\n"
                "    def computed(self) -> int:\n"
                "        return self.count\n",
                package_module.__dict__,
            )
            state_module.__dict__["AppState"] = package_module.AppState
            exec(
                "class MainState(rx.State):\n    count: int = 0\n",
                app_module.__dict__,
            )
            exec(
                "class CachedMixin(rx.State, mixin=True):\n"
                "    pass\n"
                "class ChildState(AppState, CachedMixin):\n"
                "    @rx.event\n"
                "    def increment(self):\n"
                "        self.count += 1\n",
                state_module.__dict__,
            )
            state_module.__dict__["MainState"] = app_module.MainState
            exec(
                "class DataState(rx.State):\n"
                "    count: int = 0\n"
                "    @rx.var(cache=True)\n"
                "    async def main_count(self) -> int:\n"
                "        main = await self.get_state(MainState)\n"
                "        return main.count\n",
                state_module.__dict__,
            )
        else:
            app_module.__dict__.update(
                rx=rx,
                AppState=package_module.AppState,
                ChildState=state_module.ChildState,
            )
            previous_main_state = app_module.MainState
            reload_state_module(app_module.__name__)
            exec(
                "class MainState(rx.State):\n"
                "    count: int = 0\n"
                "    @rx.var(cache=True)\n"
                "    async def child_count(self) -> int:\n"
                "        child = await self.get_state(ChildState)\n"
                "        return child.count\n",
                app_module.__dict__,
            )
            assert app_module.MainState is not previous_main_state
            factory_namespace = {
                "__name__": "reflex.istate.dynamic",
                "rx": rx,
                "DataState": state_module.DataState,
            }
            exec(
                "class FactoryState(rx.State):\n"
                "    @rx.var(cache=True)\n"
                "    async def data_count(self) -> int:\n"
                "        data = await self.get_state(DataState)\n"
                "        return data.count\n",
                factory_namespace,
            )
            factory_states.append(factory_namespace["FactoryState"])
        return app_info

    harness_mocks.get_and_validate_app.side_effect = load_or_check_app
    outer_context = RegistrationContext.ensure_context()
    first = AppHarness.create(
        root=tmp_path / "restartable_app",
        app_name=app_package,
        app_source="import reflex as rx\napp = rx.App()",
    )
    first.app_module_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        first._initialize_app()
        app_state = package_module.AppState
        child_state = state_module.ChildState
        context = RegistrationContext.get()
        assert context.base_states[app_state.get_full_name()] is app_state
        assert context.base_states[child_state.get_full_name()] is child_state
    finally:
        if RegistrationContext.get() is not outer_context:
            first.stop()

    restarted = AppHarness.create(
        root=tmp_path / "restartable_app",
        app_name=app_package,
        app_source="import reflex as rx\napp = rx.App()",
    )
    restarted.app_module_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        restarted._initialize_app()
        app_state = package_module.AppState
        child_state = state_module.ChildState
        context = RegistrationContext.get()
        assert context.base_states[app_state.get_full_name()] is app_state
        assert context.base_states[child_state.get_full_name()] is child_state
        assert "child_count" in app_module.MainState.computed_vars
        assert (
            state_module.DataState.get_full_name(),
            "main_count",
        ) in app_module.MainState._var_dependencies["count"]
        assert (
            factory_states[0].get_full_name(),
            "data_count",
        ) in state_module.DataState._var_dependencies["count"]
        assert state_module.CachedMixin.get_full_name() not in context.base_states
        assert any(
            handler.handler is child_state.event_handlers["increment"]
            for handler in context.event_handlers.values()
        )
        assert all_base_state_classes[app_state.get_full_name()] is None
        assert app_state.get_name() in rx.State._always_dirty_substates
    finally:
        if RegistrationContext.get() is not outer_context:
            reload_state_module("reflex.istate.dynamic")
            restarted.stop()
        assert RegistrationContext.get() is outer_context
    assert factory_states[0].get_full_name() not in all_base_state_classes


def test_app_harness_reloads_cached_descendants_when_parent_module_reloads(
    tmp_path, monkeypatch
):
    """Cached descendant states must inherit from the reloaded app states.

    Args:
        tmp_path: Temporary directory for app modules.
        monkeypatch: Pytest fixture for import-path and registration isolation.
    """
    from reflex.state import reload_state_module

    app_package = f"parent_reload_{tmp_path.name.replace('-', '_')}"
    package_dir = tmp_path / app_package
    package_dir.mkdir()
    (package_dir / "__init__.py").write_text("")
    (package_dir / "main.py").write_text(
        "import reflex as rx\n"
        "class ParentState(rx.State):\n"
        "    count: int = 0\n"
        "from .states import ChildState, SiblingState\n"
        "from .grandchild import GrandchildState\n"
    )
    (package_dir / "states.py").write_text(
        "import reflex as rx\n"
        "from .main import ParentState\n"
        "class ChildState(ParentState):\n"
        "    @rx.var(cache=False)\n"
        "    def child_value(self) -> int:\n"
        "        return self.count + 1\n"
        "class SiblingState(ParentState):\n"
        "    sibling_count: int = 0\n"
    )
    (package_dir / "grandchild.py").write_text(
        "import reflex as rx\n"
        "from .main import ChildState\n"
        "class GrandchildState(ChildState):\n"
        "    @rx.var(cache=True)\n"
        "    def grandchild_value(self) -> int:\n"
        "        return self.count + 2\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    base = RegistrationContext()
    monkeypatch.setattr(AppHarness, "_base_registration_context", base)
    monkeypatch.setattr(AppHarness, "_cached_app_state_modules", {})
    active = base.fork()
    active_token = RegistrationContext.set(active)
    restart_token = None
    module_names = (
        f"{app_package}.grandchild",
        f"{app_package}.states",
        f"{app_package}.main",
        app_package,
    )
    try:
        main_module = importlib.import_module(f"{app_package}.main")
        states_module = importlib.import_module(f"{app_package}.states")
        grandchild_module = importlib.import_module(f"{app_package}.grandchild")
        harness = AppHarness.create(root=tmp_path, app_name=app_package)
        harness.app_module = main_module
        harness._cache_app_state_modules(app_package)
        harness._reload_state_module()

        RegistrationContext.reset(active_token)
        active_token = None
        restart_token = RegistrationContext.set(base.fork())
        harness._restore_cached_app_module_states(
            app_package, initialize_var_dependencies=False
        )
        reload_state_module(main_module.__name__)
        main_module = importlib.reload(main_module)
        harness.app_module = main_module
        harness.app_instance = cast(
            reflex.App, SimpleNamespace(_state=grandchild_module.GrandchildState)
        )
        harness._restore_cached_app_module_states(app_package)

        child_state = states_module.ChildState
        grandchild_state = grandchild_module.GrandchildState
        parent_state = main_module.ParentState
        context = RegistrationContext.get()
        assert child_state.get_parent_state() is parent_state
        assert grandchild_state.get_parent_state() is child_state
        assert main_module.ChildState is child_state
        assert main_module.GrandchildState is grandchild_state
        assert main_module.SiblingState is states_module.SiblingState
        assert harness.app_instance is not None
        assert harness.app_instance._state is grandchild_state
        assert context.base_states[child_state.get_full_name()] is child_state
        assert context.base_states[grandchild_state.get_full_name()] is grandchild_state
        assert child_state.get_name() in parent_state._always_dirty_substates
        assert (
            grandchild_state.get_full_name(),
            "grandchild_value",
        ) in parent_state._var_dependencies["count"]
    finally:
        for module_name in module_names:
            reload_state_module(module=module_name)
            sys.modules.pop(module_name, None)
        if restart_token is not None:
            RegistrationContext.reset(restart_token)
        elif active_token is not None:
            RegistrationContext.reset(active_token)


def test_app_harness_restarts_when_main_defines_a_cached_states_descendant(
    tmp_path, monkeypatch
):
    """Reload an app once when its state inheritance returns to the main module.

    Args:
        tmp_path: Temporary directory for app modules.
        monkeypatch: Pytest fixture for isolating imports and harness state.
    """
    import reflex as rx

    app_package = "harness_main_descendant"
    app_module = f"{app_package}.{app_package}"
    child_module = f"{app_package}.child"
    package_dir = tmp_path / app_package
    package_dir.mkdir()
    (tmp_path / "rxconfig.py").write_text(
        f"import reflex as rx\nconfig = rx.Config(app_name={app_package!r})\n",
        encoding="utf-8",
    )
    (package_dir / "__init__.py").write_text("", encoding="utf-8")
    (package_dir / f"{app_package}.py").write_text(
        "import reflex as rx\n"
        "class Parent(rx.State):\n"
        "    count: int = 0\n"
        "from .child import Child\n"
        "class Grandchild(Child):\n"
        "    @rx.var(cache=True)\n"
        "    def value(self) -> int:\n"
        "        return self.count + 1\n"
        "app = rx.App()\n",
        encoding="utf-8",
    )
    (package_dir / "child.py").write_text(
        f"from .{app_package} import Parent\nclass Child(Parent):\n    pass\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(AppHarness, "_cached_app_state_modules", {})
    monkeypatch.setattr(
        AppHarness, "_base_registration_context", RegistrationContext.ensure_context()
    )
    monkeypatch.setattr(
        reflex.utils.prerequisites, "initialize_frontend_dependencies", lambda: None
    )
    monkeypatch.setattr("reflex.app.is_testing_env", lambda: True)
    monkeypatch.setattr(rx.App, "__call__", lambda self: None)

    first = AppHarness.create(root=tmp_path, app_name=app_package)
    restarted = AppHarness.create(root=tmp_path, app_name=app_package)
    try:
        try:
            first._initialize_app()
            old_module = first.app_module
            assert old_module is not None
        finally:
            if first._registry_token is not None:
                first.stop()
        try:
            restarted._initialize_app()
            main = restarted.app_module
            assert main is not None
            assert main is not old_module
            assert restarted.app_instance is main.app
            assert main.Child is sys.modules[child_module].Child
            assert main.Child.get_parent_state() is main.Parent
            assert main.Grandchild.get_parent_state() is main.Child
            assert (
                main.Grandchild.get_full_name(),
                "value",
            ) in main.Parent._var_dependencies["count"]
        finally:
            if restarted._registry_token is not None:
                restarted.stop()
    finally:
        for name in (app_module, child_module, app_package):
            sys.modules.pop(name, None)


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
