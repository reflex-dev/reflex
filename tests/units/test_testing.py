"""Unit tests for the included testing tools."""

import contextlib
import os
import signal
import subprocess
import sys
import threading
import time
from types import ModuleType, SimpleNamespace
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
from reflex.testing import (
    FRONTEND_POPEN_ARGS,
    STOP_THREAD_JOIN_TIMEOUT,
    AppHarness,
    AppHarnessProd,
)
from reflex.utils.exec import should_prerender_routes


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


def test_app_harness_stop_continues_when_driver_quit_raises(tmp_path):
    """AppHarness.stop() runs every teardown step even if driver.quit() raises.

    Args:
        tmp_path: pytest tmp_path fixture
    """
    harness = AppHarness.create(root=tmp_path, app_name="stop_error_app")
    driver_error = RuntimeError("browser crashed")
    failing_driver = mock.Mock()
    failing_driver.quit.side_effect = driver_error
    healthy_driver = mock.Mock()
    harness._frontends = [failing_driver, healthy_driver]

    outer_ctx = RegistrationContext.ensure_context()
    inner_ctx = RegistrationContext()
    harness._registry_token = RegistrationContext.set(inner_ctx)

    backend = SimpleNamespace(should_exit=False)
    harness.backend = backend  # pyright: ignore [reportAttributeAccessIssue]
    backend_thread = mock.Mock()
    harness.backend_thread = backend_thread
    frontend_output_thread = mock.Mock()
    harness.frontend_output_thread = frontend_output_thread

    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        stdout=subprocess.PIPE,
        **FRONTEND_POPEN_ARGS,
    )
    harness.frontend_process = proc

    try:
        with pytest.raises(RuntimeError) as exc_info:
            harness.stop()
        assert exc_info.value is driver_error
        failing_driver.quit.assert_called_once_with()
        healthy_driver.quit.assert_called_once_with()
        assert harness._frontends == []
        assert RegistrationContext.get() is outer_ctx
        assert backend.should_exit is True
        assert proc.poll() is not None
        backend_thread.join.assert_called_once_with()
        frontend_output_thread.join.assert_called_once_with(
            timeout=STOP_THREAD_JOIN_TIMEOUT
        )
    finally:
        if RegistrationContext.get() is not outer_ctx and harness._registry_token:
            RegistrationContext.reset(harness._registry_token)
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def test_app_harness_stop_collects_multiple_teardown_errors(tmp_path, monkeypatch):
    """AppHarness.stop() collects multiple teardown failures in an ExceptionGroup.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
    """
    harness = AppHarness.create(root=tmp_path, app_name="stop_multi_error_app")
    harness._registry_token = RegistrationContext.set(RegistrationContext())
    err1 = RuntimeError("driver 1 failed")
    err2 = OSError("driver 2 failed")
    err3 = ValueError("reload failed")

    driver1 = mock.Mock()
    driver1.quit.side_effect = err1
    driver2 = mock.Mock()
    driver2.quit.side_effect = err2
    harness._frontends = [driver1, driver2]

    monkeypatch.setattr(harness, "_reload_state_module", mock.Mock(side_effect=err3))
    backend = SimpleNamespace(should_exit=False)
    harness.backend = backend  # pyright: ignore [reportAttributeAccessIssue]
    backend_thread = mock.Mock()
    harness.backend_thread = backend_thread
    frontend_output_thread = mock.Mock()
    harness.frontend_output_thread = frontend_output_thread

    with pytest.raises(ExceptionGroup) as exc_info:
        harness.stop()

    assert exc_info.value.message == "Errors occurred while stopping AppHarness"
    assert exc_info.value.exceptions == (err1, err2, err3)
    assert harness._frontends == []
    assert backend.should_exit is True
    backend_thread.join.assert_called_once_with()
    frontend_output_thread.join.assert_called_once_with(
        timeout=STOP_THREAD_JOIN_TIMEOUT
    )


def test_app_harness_prod_stop_joins_frontend_thread_when_super_stop_raises(tmp_path):
    """AppHarnessProd.stop() joins frontend_thread even if AppHarness.stop() raises.

    Args:
        tmp_path: pytest tmp_path fixture
    """
    harness = AppHarnessProd.create(root=tmp_path, app_name="stop_prod_error_app")
    driver_error = RuntimeError("browser crashed")
    failing_driver = mock.Mock()
    failing_driver.quit.side_effect = driver_error
    harness._frontends = [failing_driver]

    frontend_server = SimpleNamespace(should_exit=False)
    harness.frontend_server = frontend_server  # pyright: ignore [reportAttributeAccessIssue]
    frontend_thread = mock.Mock()
    harness.frontend_thread = frontend_thread

    with pytest.raises(RuntimeError) as exc_info:
        harness.stop()

    assert exc_info.value is driver_error
    assert frontend_server.should_exit is True
    frontend_thread.join.assert_called_once_with()


def test_app_harness_stop_bounds_frontend_output_thread_join(tmp_path, monkeypatch):
    """AppHarness.stop() does not hang if frontend_output_thread stays blocked.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
    """
    monkeypatch.setattr(reflex_testing, "STOP_THREAD_JOIN_TIMEOUT", 0.05)
    harness = AppHarness.create(root=tmp_path, app_name="stop_bounded_join_app")
    driver_error = RuntimeError("browser crashed")
    failing_driver = mock.Mock()
    failing_driver.quit.side_effect = driver_error
    harness._frontends = [failing_driver]

    release_reader = threading.Event()
    output_thread = threading.Thread(target=release_reader.wait, daemon=True)
    output_thread.start()
    harness.frontend_output_thread = output_thread

    try:
        with pytest.raises(RuntimeError) as exc_info:
            harness.stop()
        assert exc_info.value is driver_error
    finally:
        release_reader.set()
        output_thread.join(timeout=1)


@pytest.mark.skipif(IS_WINDOWS, reason="POSIX process groups only")
def test_app_harness_stop_unblocks_output_thread_when_launcher_exited(tmp_path):
    """AppHarness.stop() kills orphaned children holding stdout when launcher exited.

    The orphaned child ignores SIGTERM, so stop() has to escalate to SIGKILL.

    Args:
        tmp_path: pytest tmp_path fixture
    """
    harness = AppHarness.create(root=tmp_path, app_name="stop_orphan_child_app")
    child_code = (
        "import signal, time; "
        "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
        "print('ready', flush=True); "
        "time.sleep(60)"
    )
    spawn_child = (
        "import subprocess, sys; "
        f"subprocess.Popen([sys.executable, '-c', {child_code!r}])"
    )
    launcher = subprocess.Popen(
        [sys.executable, "-c", spawn_child],
        stdout=subprocess.PIPE,
        **FRONTEND_POPEN_ARGS,
    )
    launcher.wait(timeout=5)
    assert launcher.stdout is not None
    assert launcher.stdout.readline() == b"ready\n"

    def drain_stdout() -> None:
        """Read the launcher's stdout until EOF."""
        assert launcher.stdout is not None
        while launcher.stdout.readline():
            pass

    output_thread = threading.Thread(target=drain_stdout, daemon=True)
    output_thread.start()
    harness.frontend_process = launcher
    harness.frontend_output_thread = output_thread

    try:
        harness.stop()
        assert not output_thread.is_alive()
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(launcher.pid, signal.SIGKILL)
        output_thread.join(timeout=1)
        launcher.stdout.close()


@pytest.mark.skipif(IS_WINDOWS, reason="POSIX process groups only")
def test_app_harness_stop_does_not_wait_for_stdout_eof_when_launcher_exited(
    tmp_path, monkeypatch
):
    """AppHarness.stop() returns when a detached descendant still holds stdout.

    Args:
        tmp_path: pytest tmp_path fixture
        monkeypatch: pytest monkeypatch fixture
    """
    monkeypatch.setattr(reflex_testing, "STOP_THREAD_JOIN_TIMEOUT", 0.05)
    harness = AppHarness.create(root=tmp_path, app_name="stop_detached_child_app")
    spawn_detached_child = (
        "import subprocess, sys; "
        "child = subprocess.Popen("
        "[sys.executable, '-c', 'import time; time.sleep(60)'], "
        "start_new_session=True); "
        "print(child.pid, flush=True)"
    )
    launcher = subprocess.Popen(
        [sys.executable, "-c", spawn_detached_child],
        stdout=subprocess.PIPE,
        **FRONTEND_POPEN_ARGS,
    )
    launcher.wait(timeout=5)
    assert launcher.stdout is not None
    detached_pid = int(launcher.stdout.readline())

    output_thread = threading.Thread(target=launcher.stdout.read, daemon=True)
    output_thread.start()
    harness.frontend_process = launcher
    harness.frontend_output_thread = output_thread

    stop_errors: list[BaseException] = []

    def run_stop() -> None:
        """Run harness.stop() and save any exception it raises."""
        try:
            harness.stop()
        except BaseException as exc:
            stop_errors.append(exc)

    stop_thread = threading.Thread(target=run_stop, daemon=True)
    try:
        stop_thread.start()
        stop_thread.join(timeout=10)
        assert not stop_thread.is_alive()
        assert stop_errors == []
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.kill(detached_pid, signal.SIGKILL)
        output_thread.join(timeout=1)
        stop_thread.join(timeout=1)
        launcher.stdout.close()
