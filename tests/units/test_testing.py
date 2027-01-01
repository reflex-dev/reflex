"""Unit tests for the included testing tools."""

import asyncio
import contextlib
import functools
import os
import socket
import stat
import subprocess
import sys
import threading
import time
import traceback
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import mock

import httpx2
import pytest
import reflex_base.config
from reflex_base.components.memo import MEMOS
from reflex_base.constants import IS_WINDOWS
from reflex_base.environment import environment
from reflex_base.registry import RegistrationContext
from reflex_base.utils.types import ASGIApp
from starlette.applications import Starlette
from websockets.sync.client import connect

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
    """Rebinding a production backend keeps its port and compile suppression.

    Args:
        tmp_path: Temporary directory for the harness.
        monkeypatch: Pytest fixture for temporary environment changes.
        mocker: Fixture for mocking backend startup.
    """
    monkeypatch.setenv(environment.REFLEX_SKIP_COMPILE.name, "false")
    assert not environment.REFLEX_SKIP_COMPILE.get()
    harness = AppHarnessProd.create(root=tmp_path)
    harness.app_asgi = mock.AsyncMock()
    server = mocker.patch("reflex.testing._EmbeddedServer")
    thread = mocker.patch("reflex.testing.threading.Thread").return_value
    harness._start_backend(port=8123)
    server.assert_called_once_with(harness.app_asgi, port=8123)
    assert harness.backend is server.return_value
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


def _asgi_app(on_startup: Callable[[], object] | None = None) -> ASGIApp:
    """A minimal ASGI app with lifespan support that answers every request.

    Args:
        on_startup: called (in a worker thread) during lifespan startup.

    Returns:
        The ASGI app.
    """

    async def app(scope, receive, send):
        if scope["type"] == "lifespan":
            while (await receive())["type"] == "lifespan.startup":
                if on_startup is not None:
                    await asyncio.to_thread(on_startup)
                await send({"type": "lifespan.startup.complete"})
            await send({"type": "lifespan.shutdown.complete"})
            return
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"embedded"})

    return app


@contextlib.contextmanager
def _running(server: reflex_testing._EmbeddedServer) -> Iterator[threading.Thread]:
    """Run the server in a thread, stopping it on exit.

    Args:
        server: the embedded server.

    Yields:
        The thread serving the app.
    """
    thread = threading.Thread(target=server.run)
    thread.start()
    try:
        yield thread
    finally:
        server.should_exit = True
        thread.join(timeout=15)
        assert not thread.is_alive()


def _assert_port_taken(host: str, port: int):
    """Assert that no socket can bind the port, even one asking to share it.

    Args:
        host: the address of the port.
        port: the port number.
    """
    with socket.socket() as thief:
        thief.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if reuse_port := getattr(socket, "SO_REUSEPORT", None):
            thief.setsockopt(socket.SOL_SOCKET, reuse_port, 1)
        with pytest.raises(OSError):
            thief.bind((host, port))
            thief.listen()


def _assert_port_free(host: str, port: int):
    """Assert that the port can be bound again.

    Args:
        host: the address of the port.
        port: the port number.
    """
    with socket.socket() as rebind:
        rebind.bind((host, port))


def _harness_with_backend(
    tmp_path, server: reflex_testing._EmbeddedServer
) -> AppHarness:
    """An AppHarness whose backend is the given server.

    Args:
        tmp_path: the app root.
        server: the backend server.

    Returns:
        The harness.
    """
    harness = AppHarness.create(root=tmp_path, app_name="embedded_app")
    harness.backend = server
    return harness


def test_embedded_server_owns_its_port():
    """The server holds its port from construction on, so no other socket can share it."""
    server = reflex_testing._EmbeddedServer(_asgi_app())
    _assert_port_taken(server.host, server.port)
    with _running(server):
        server.wait_started(timeout=15)
        _assert_port_taken(server.host, server.port)
        assert httpx2.get(f"http://{server.host}:{server.port}/").content == b"embedded"


def _accepted_nodelay(client: socket.socket) -> int:
    """Read TCP_NODELAY of the in-process server end of a connection.

    Args:
        client: the client end of the connection.

    Returns:
        The TCP_NODELAY value of the accepted socket.
    """
    peer = client.getsockname()
    for fd in Path("/dev/fd").iterdir():
        try:
            # fromfd leaks its copy of an fd that is not a socket.
            if not stat.S_ISSOCK(os.fstat(int(fd.name)).st_mode):
                continue
            sock = socket.fromfd(int(fd.name), socket.AF_INET, socket.SOCK_STREAM)
        except OSError:  # closed since the listing
            continue
        # Not every socket is connected.
        with sock, contextlib.suppress(OSError):
            if sock.getpeername() == peer:
                return sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)
    pytest.fail("The server end of the connection was not found.")


@pytest.mark.skipif(IS_WINDOWS, reason="Finds the accepted socket through /dev/fd.")
def test_embedded_server_connections_use_tcp_nodelay():
    """Accepted connections send small websocket frames without waiting for an ACK."""
    server = reflex_testing._EmbeddedServer(_asgi_app())
    with _running(server):
        server.wait_started(timeout=15)
        with socket.create_connection(server.getsockname()) as client:
            client.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
            assert client.recv(1024).startswith(b"HTTP/1.1 200")
            assert _accepted_nodelay(client)


@pytest.mark.skipif(IS_WINDOWS, reason="Finds the accepted socket through /dev/fd.")
def test_finding_the_accepted_socket_leaves_other_fds_alone():
    """Scanning the fds opens no lasting copy of one.

    A copy of a pipe's write end keeps its reader from seeing EOF: the
    multiprocessing resource tracker then never exits, and interpreter exit
    waits for it.
    """
    read_end, write_end = os.pipe()
    os.set_blocking(read_end, False)
    with (
        socket.create_server(("127.0.0.1", 0)) as listener,
        socket.create_connection(listener.getsockname()) as client,
    ):
        accepted, _ = listener.accept()
        with accepted:
            _accepted_nodelay(client)
    os.close(write_end)
    try:
        assert os.read(read_end, 1) == b""
    finally:
        os.close(read_end)


def test_poll_for_servers_waits_for_the_backend_itself(tmp_path):
    """Readiness follows the app's startup, not a connectable port.

    Args:
        tmp_path: pytest tmp_path fixture
    """
    startup = threading.Event()
    server = reflex_testing._EmbeddedServer(_asgi_app(on_startup=startup.wait))
    harness = _harness_with_backend(tmp_path, server)
    # Another listener on the port must not pass for the backend.
    foreign = socket.socket()
    with contextlib.suppress(OSError):
        foreign.bind((server.host, server.port))
        foreign.listen()
    with foreign, _running(server):
        try:
            with pytest.raises(TimeoutError):
                harness._poll_for_servers(timeout=0.5)
        finally:
            startup.set()
        assert harness._poll_for_servers(timeout=15).getsockname() == (
            server.host,
            server.port,
        )
        assert httpx2.get(f"http://{server.host}:{server.port}/").content == b"embedded"


def test_embedded_server_refuses_a_taken_requested_port():
    """A requested port that is in use fails loudly instead of moving."""
    with socket.socket() as blocker:
        blocker.bind(("127.0.0.1", 0))
        blocker.listen()
        port = blocker.getsockname()[1]
        with pytest.raises(OSError):
            reflex_testing._EmbeddedServer(_asgi_app(), port=port)
    server = reflex_testing._EmbeddedServer(_asgi_app(), port=port)
    assert server.getsockname() == ("127.0.0.1", port)
    server.should_exit = True
    server.run()


def test_failed_backend_startup_logs_and_fails_fast(tmp_path, capsys):
    """A failing lifespan startup is logged and fails readiness without the timeout.

    Args:
        tmp_path: pytest tmp_path fixture
        capsys: pytest capsys fixture
    """
    boom = RuntimeError("lifespan boom")

    @contextlib.asynccontextmanager
    async def lifespan(app):
        raise boom
        yield

    server = reflex_testing._EmbeddedServer(Starlette(lifespan=lifespan))
    harness = _harness_with_backend(tmp_path, server)
    with _running(server):
        started = time.monotonic()
        with pytest.raises(RuntimeError) as exc_info:
            harness._poll_for_servers(timeout=10)
        assert time.monotonic() - started < 5
    assert str(exc_info.value) == (
        f"Server on port {server.port} stopped without serving; see the log above."
    )
    # Starlette reports the traceback from its lifespan frame down, which granian
    # logs before its own record of the failure with the full traceback.
    starlette_tb = boom.__traceback__
    while starlette_tb is not None and (
        starlette_tb.tb_frame.f_code.co_qualname != "Router.lifespan"
    ):
        starlette_tb = starlette_tb.tb_next
    records = capsys.readouterr().out.split("[ERROR] ")
    # granian 3 also logs the error that ends its worker.
    assert [r for r in records if not r.startswith("Exception in worker-1\n")] == [
        "",
        f"{''.join(traceback.format_exception(type(boom), boom, starlette_tb))}\n",
        f"ASGI lifespan startup failed\n{''.join(traceback.format_exception(boom))}",
        "Unexpected exit from worker-1\n",
    ]
    # The socket is released although no worker ever served it.
    _assert_port_free(server.host, server.port)


def test_embedded_server_stop_releases_port():
    """Stopping a serving server runs its shutdown hook and frees the port."""
    shutdown = mock.AsyncMock()
    server = reflex_testing._EmbeddedServer(_asgi_app())
    server.shutdown = shutdown
    with _running(server):
        server.wait_started(timeout=15)
    shutdown.assert_awaited_once()
    _assert_port_free(server.host, server.port)


def test_embedded_server_stop_fails_the_late_close_of_a_websocket():
    """A handler closing its websocket after the server stopped does not hold the stop up."""
    accepted = threading.Event()
    late_closes: list[str] = []

    async def app(scope, receive, send):
        if scope["type"] == "lifespan":
            await _asgi_app()(scope, receive, send)
            return
        await send({"type": "websocket.accept"})
        accepted.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            try:
                await send({"type": "websocket.close"})
            except OSError as err:
                late_closes.append(str(err))

    server = reflex_testing._EmbeddedServer(app)
    with _running(server) as thread:
        server.wait_started(timeout=15)
        with connect(f"ws://{server.host}:{server.port}/"):
            assert accepted.wait(timeout=15)
            server.should_exit = True
            thread.join(timeout=15)
    assert late_closes == [f"Server on port {server.port} has stopped."]


def test_embedded_server_stopped_before_run_never_serves():
    """A server stopped before it runs returns at once and releases its port."""
    shutdown = mock.AsyncMock()
    server = reflex_testing._EmbeddedServer(_asgi_app())
    server.shutdown = shutdown
    server.should_exit = True
    server.run()
    shutdown.assert_awaited_once()
    with pytest.raises(RuntimeError) as exc_info:
        server.wait_started(timeout=0)
    assert str(exc_info.value) == (
        f"Server on port {server.port} stopped without serving; see the log above."
    )
    _assert_port_free(server.host, server.port)


def test_embedded_server_started_is_deprecated(monkeypatch):
    """The uvicorn-style `started` flag still works, with a deprecation warning.

    Args:
        monkeypatch: pytest monkeypatch fixture
    """
    deprecate = mock.Mock()
    monkeypatch.setattr(reflex_testing.console, "deprecate", deprecate)
    server = reflex_testing._EmbeddedServer(_asgi_app())
    assert server.started is False
    with _running(server):
        server.wait_started(timeout=15)
        assert server.started is True
    assert deprecate.call_args.kwargs["feature_name"] == "AppHarness.backend.started"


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
        backend: The stand-in embedded server.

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
