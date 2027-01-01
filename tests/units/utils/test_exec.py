"""Tests for development backend launchers in ``reflex.utils.exec``."""

import builtins
import gc
import importlib
import logging
import multiprocessing
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from http.client import HTTPConnection
from multiprocessing.queues import Queue
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

import pytest
from pytest_mock import MockerFixture
from reflex_base.environment import environment
from reflex_base.utils import serializers
from reflex_base.utils.decorator import once
from reflex_base.utils.exceptions import EnvironmentVarValueError

from reflex.utils import exec as exec_utils
from reflex.utils import prerequisites, processes, telemetry
from reflex.utils.precompressed_staticfiles import PrecompressedStaticFiles

DEV_BACKEND_RELOAD_ENV_NAME = environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE.name


def _run_granian_reload_test_app(app_dir: str, port_queue: Queue) -> None:
    """Run a reloadable Granian app in a child process.

    Args:
        app_dir: Directory containing the test app module.
        port_queue: Queue receiving the supervisor's selected TCP port.
    """
    app_path = Path(app_dir)
    sys.path.insert(0, app_dir)
    exec_utils.get_app_instance_from_file = lambda: "reload_app:app"
    exec_utils.get_reload_paths = lambda: [app_path]
    exec_utils.get_dev_backend_reload_marker = lambda: app_path / ".reload"
    original_socket = socket.socket

    def report_listener(*args, **kwargs):
        """Report the port of the supervisor-owned socket.

        Args:
            *args: Positional arguments forwarded to ``socket.socket``.
            **kwargs: Keyword arguments forwarded to ``socket.socket``.

        Returns:
            The created socket.
        """
        listener = original_socket(*args, **kwargs)
        if kwargs.get("fileno") is not None:
            port_queue.put(listener.getsockname()[1])
        return listener

    # granian 3 imports trio where it is installed, which needs the real class.
    importlib.import_module("granian.server")
    with patch.object(exec_utils.socket, "socket", side_effect=report_listener):
        exec_utils.run_granian_backend("127.0.0.1", 0, exec_utils.LogLevel.ERROR)


def _request_reload_test_app(port: int, timeout: float = 5) -> tuple[int, bytes, float]:
    """Request the reload test app and report its response time.

    Args:
        port: TCP port for the test server.
        timeout: Request timeout in seconds.

    Returns:
        The HTTP response status, the response body (the serving worker's process
        id) and the elapsed request time in seconds.
    """
    started = time.monotonic()
    connection = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request("GET", "/")
        response = connection.getresponse()
        body = response.read()
        return response.status, body, time.monotonic() - started
    finally:
        connection.close()


def _wait_for_exit(pid: int, timeout: float = 20) -> None:
    """Wait until a child process of the test server has exited and been reaped.

    Args:
        pid: The process id.
        timeout: Seconds to keep waiting.
    """
    deadline = time.monotonic() + timeout
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        assert time.monotonic() < deadline, f"process {pid} did not exit"
        time.sleep(0.01)


def _reload_test_app_source(startup_delay: float) -> str:
    """Build the ASGI test app source with an optional worker startup delay.

    Args:
        startup_delay: Seconds to sleep while the worker imports the app.

    Returns:
        Python source for the test app.
    """
    return f"""\
import os
import time

time.sleep({startup_delay})


def app():
    async def asgi(scope, receive, send):
        await send({{"type": "http.response.start", "status": 200, "headers": []}})
        await send({{"type": "http.response.body", "body": str(os.getpid()).encode()}})

    return asgi
"""


@pytest.mark.parametrize("frontend_present", [False, True])
def test_run_backend_manages_nocompile_marker(
    tmp_path: Path,
    mocker: MockerFixture,
    frontend_present: bool,
) -> None:
    """Only full-stack backend runs leave the compile-skip marker."""
    marker = tmp_path / exec_utils.constants.NOCOMPILE_FILE
    if not frontend_present:
        marker.touch()
    mocker.patch.object(exec_utils, "get_web_dir", return_value=tmp_path)
    mocker.patch.object(exec_utils, "should_use_granian", return_value=True)
    mocker.patch.object(exec_utils, "run_granian_backend")
    mocker.patch.object(exec_utils, "notify_backend")

    exec_utils.run_backend("127.0.0.1", 8000, frontend_present=frontend_present)

    assert marker.exists() is frontend_present


def test_run_backend_skips_app_preload_for_spawn(
    tmp_path: Path, mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spawned Granian workers cannot reuse modules imported by the supervisor."""
    mocker.patch.object(exec_utils, "get_web_dir", return_value=tmp_path)
    mocker.patch.object(exec_utils, "should_use_granian", return_value=True)
    run_granian = mocker.patch.object(exec_utils, "run_granian_backend")
    mocker.patch.object(exec_utils, "notify_backend")
    mocker.patch.object(multiprocessing, "get_start_method", return_value="spawn")
    mocker.patch.object(multiprocessing, "set_start_method")
    monkeypatch.delenv(environment.REFLEX_BACKEND_START_METHOD.name, raising=False)
    monkeypatch.setenv(environment.REFLEX_STRICT_HOT_RELOAD.name, "False")

    real_import = builtins.__import__

    def import_without_app_preload(name, *args, **kwargs):
        if name == "reflex.app":
            msg = "reflex.app was preloaded in a spawn-based supervisor"
            raise AssertionError(msg)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_without_app_preload)
    prepare_fork = mocker.patch.object(serializers, "_prepare_serializers_for_fork")

    exec_utils.run_backend("127.0.0.1", 8000)

    run_granian.assert_called_once()
    prepare_fork.assert_not_called()


def test_run_backend_preloads_app_for_fork(
    tmp_path: Path, mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Forked Granian workers reuse the supervisor's imported app modules."""
    mocker.patch.object(exec_utils, "get_web_dir", return_value=tmp_path)
    mocker.patch.object(exec_utils, "should_use_granian", return_value=True)
    mocker.patch.object(exec_utils, "run_granian_backend")
    mocker.patch.object(exec_utils, "notify_backend")
    mocker.patch.object(multiprocessing, "get_start_method", return_value="fork")
    mocker.patch.object(multiprocessing, "set_start_method")
    monkeypatch.delenv(environment.REFLEX_BACKEND_START_METHOD.name, raising=False)
    monkeypatch.setenv(environment.REFLEX_STRICT_HOT_RELOAD.name, "False")

    imported: list[str] = []
    real_import = builtins.__import__

    def track_app_preload(name, *args, **kwargs):
        if name == "reflex.app":
            imported.append(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", track_app_preload)
    prepare_fork = mocker.patch.object(serializers, "_prepare_serializers_for_fork")

    exec_utils.run_backend("127.0.0.1", 8000)

    assert imported == ["reflex.app"]
    prepare_fork.assert_called_once_with()


def test_run_uvicorn_backend_sets_reload_env_var_and_clears_marker(
    tmp_path: Path, mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """``run_uvicorn_backend`` initializes reload worker process context."""
    marker = tmp_path / exec_utils.DEV_BACKEND_RELOAD_MARKER
    marker.touch()
    monkeypatch.delenv(DEV_BACKEND_RELOAD_ENV_NAME, raising=False)
    mocker.patch.object(
        exec_utils, "get_dev_backend_reload_marker", return_value=marker
    )
    mocker.patch.object(exec_utils, "get_app_instance", return_value="app:app")
    mocker.patch.object(exec_utils, "get_reload_paths", return_value=[])

    seen: dict[str, str | None] = {}

    def fake_run(*_args, **_kwargs):
        seen["value"] = os.environ.get(DEV_BACKEND_RELOAD_ENV_NAME)
        assert not marker.exists()

    uvicorn = pytest.importorskip("uvicorn")
    mocker.patch.object(uvicorn, "run", side_effect=fake_run)

    exec_utils.run_uvicorn_backend(
        host="0.0.0.0", port=8000, loglevel=exec_utils.LogLevel.INFO
    )

    assert seen["value"] == "True"


def test_run_granian_backend_sets_reload_env_var_and_clears_marker(
    tmp_path: Path, mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """``run_granian_backend`` initializes reload worker process context."""
    marker = tmp_path / exec_utils.DEV_BACKEND_RELOAD_MARKER
    marker.touch()
    monkeypatch.delenv(DEV_BACKEND_RELOAD_ENV_NAME, raising=False)
    mocker.patch.object(
        exec_utils, "get_dev_backend_reload_marker", return_value=marker
    )
    mocker.patch.object(
        exec_utils, "get_app_instance_from_file", return_value="app:app"
    )
    mocker.patch.object(exec_utils, "get_reload_paths", return_value=[])

    seen: dict[str, str | None] = {}

    granian_server = pytest.importorskip("granian.server")

    class FakeGranian:
        def __init__(self, *_args, **_kwargs):
            seen["value"] = os.environ.get(DEV_BACKEND_RELOAD_ENV_NAME)
            assert not marker.exists()

        def on_reload(self, _callback):
            pass

        def serve(self):
            pass

    mocker.patch.object(granian_server, "Server", FakeGranian)

    exec_utils.run_granian_backend(
        host="0.0.0.0", port=8000, loglevel=exec_utils.LogLevel.INFO
    )

    assert seen["value"] == "True"


@pytest.mark.parametrize(
    ("strict", "default_method", "expected"),
    [
        (True, "forkserver", "start:spawn"),
        (False, "forkserver", "start:fork"),
        (False, "fork", "start:fork"),
        (False, "spawn", None),
    ],
)
def test_set_dev_start_method(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    strict: bool,
    default_method: str,
    expected: str | None,
):
    """Strict hot reload spawns; otherwise the platform rule decides."""
    monkeypatch.setenv(environment.REFLEX_STRICT_HOT_RELOAD.name, str(strict))
    monkeypatch.delenv(environment.REFLEX_BACKEND_START_METHOD.name, raising=False)
    calls: list[str] = []
    mocker.patch.object(
        multiprocessing, "get_start_method", return_value=default_method
    )
    mocker.patch.object(
        multiprocessing,
        "set_start_method",
        side_effect=lambda method, force=False: calls.append(f"start:{method}"),
    )

    exec_utils.set_dev_start_method()

    assert calls == ([expected] if expected else [])


def test_set_dev_start_method_explicit_method_beats_strict_hot_reload(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """REFLEX_BACKEND_START_METHOD wins even when strict hot reload is on."""
    monkeypatch.setenv(environment.REFLEX_STRICT_HOT_RELOAD.name, "True")
    monkeypatch.setenv(environment.REFLEX_BACKEND_START_METHOD.name, "forkserver")
    set_start_method = mocker.patch.object(multiprocessing, "set_start_method")

    exec_utils.set_dev_start_method()

    set_start_method.assert_called_once_with("forkserver", force=True)


def _fake_granian_dev(
    mocker: MockerFixture,
    calls: list[str],
    start_method: str,
    telemetry_stopped: bool = True,
):
    """Patch granian and the dev launcher's collaborators, recording call order."""
    granian_server = pytest.importorskip("granian.server")

    class FakeGranian:
        def __init__(self, *_args, **_kwargs):
            pass

        def on_reload(self, _callback):
            pass

        def serve(self):
            calls.append("serve")

    mocker.patch.object(granian_server, "Server", FakeGranian)
    mocker.patch.object(
        exec_utils, "get_app_instance_from_file", return_value="app:app"
    )
    mocker.patch.object(exec_utils, "get_reload_paths", return_value=[])
    mocker.patch.object(exec_utils, "reset_dev_backend_reload_marker")
    mocker.patch.object(
        multiprocessing,
        "set_start_method",
        side_effect=lambda method, force=False: calls.append(f"start:{method}"),
    )
    mocker.patch.object(multiprocessing, "get_start_method", return_value=start_method)
    mocker.patch.object(
        prerequisites, "get_app", side_effect=lambda: calls.append("preload")
    )
    mocker.patch.object(
        telemetry,
        "_shutdown_executor",
        side_effect=lambda: calls.append("drain") or telemetry_stopped,
    )
    mocker.patch.object(gc, "freeze", side_effect=lambda: calls.append("freeze"))


@pytest.mark.parametrize(
    ("start_method", "expected"),
    [
        ("fork", ["start:fork", "drain", "freeze", "serve"]),
        ("spawn", ["start:spawn", "serve"]),
    ],
)
def test_run_granian_backend_freezes_only_for_fork(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    start_method: str,
    expected: list[str],
):
    """Forked reload workers share a frozen heap; the app is never preloaded.

    The telemetry thread (e.g. from the run-dev event) is drained and stopped
    first, so the supervisor has no telemetry thread when it forks the worker.
    """
    monkeypatch.setenv(environment.REFLEX_BACKEND_START_METHOD.name, start_method)
    monkeypatch.setenv(environment.REFLEX_STRICT_HOT_RELOAD.name, "False")
    calls: list[str] = []
    _fake_granian_dev(mocker, calls, start_method)

    exec_utils.run_granian_backend(
        host="0.0.0.0", port=8000, loglevel=exec_utils.LogLevel.INFO
    )

    assert calls == expected


def test_run_granian_backend_spawns_when_telemetry_is_stuck(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """A telemetry thread that outlives the drain makes the dev fork unsafe."""
    monkeypatch.setenv(environment.REFLEX_BACKEND_START_METHOD.name, "fork")
    monkeypatch.setenv(environment.REFLEX_STRICT_HOT_RELOAD.name, "False")
    calls: list[str] = []
    _fake_granian_dev(mocker, calls, "fork", telemetry_stopped=False)

    exec_utils.run_granian_backend(
        host="0.0.0.0", port=8000, loglevel=exec_utils.LogLevel.INFO
    )

    assert calls == ["start:fork", "drain", "start:spawn", "serve"]


def test_run_granian_backend_binds_listen_socket_in_supervisor(
    tmp_path: Path, mocker: MockerFixture
):
    """The dev server holds the listen socket so requests queue across worker restarts."""
    mocker.patch.object(
        exec_utils,
        "get_dev_backend_reload_marker",
        return_value=tmp_path / exec_utils.DEV_BACKEND_RELOAD_MARKER,
    )
    mocker.patch.object(
        exec_utils, "get_app_instance_from_file", return_value="app:app"
    )
    mocker.patch.object(exec_utils, "get_reload_paths", return_value=[])
    granian_server = pytest.importorskip("granian.server")
    servers: list[object] = []

    class FakeGranian:
        def __init__(self, *_args, **_kwargs):
            self.bind_addr = "127.0.0.1"
            self.bind_port = 0
            self.backlog = 16
            servers.append(self)

        def on_reload(self, _callback):
            pass

        def serve(self):
            pass

    mocker.patch.object(granian_server, "Server", FakeGranian)

    exec_utils.run_granian_backend(
        host="127.0.0.1", port=0, loglevel=exec_utils.LogLevel.INFO
    )

    (server,) = servers
    server._init_shared_socket()  # pyright: ignore[reportAttributeAccessIssue]
    listener: socket.socket = server._sso  # pyright: ignore[reportAttributeAccessIssue]
    try:
        assert listener.get_inheritable()
        # Once a worker calls listen the supervisor's descriptor keeps the
        # socket listening, so connections queue while no worker accepts.
        listener.listen()
        with socket.create_connection(listener.getsockname(), timeout=1):
            pass
    finally:
        server._close_shared_socket()  # pyright: ignore[reportAttributeAccessIssue]


@pytest.mark.skipif(sys.platform != "linux", reason="Granian uses this path on Linux")
def test_run_granian_backend_holds_requests_across_reload(tmp_path: Path):
    """Requests queue until a slow replacement worker finishes loading."""
    app_file = tmp_path / "reload_app.py"
    app_file.write_text(_reload_test_app_source(0))
    context = multiprocessing.get_context("spawn")
    port_queue: Queue = context.Queue()
    process = context.Process(
        target=_run_granian_reload_test_app,
        args=(str(tmp_path), port_queue),
    )
    process.start()
    try:
        port = port_queue.get(timeout=20)
        assert _wait_for_ok_response(port), "Granian did not start"
        old_worker = int(_request_reload_test_app(port)[1])

        app_file.write_text(_reload_test_app_source(1.0))
        # The old worker resets a connection it accepts as it stops, so request
        # only once the reload has stopped it, while the new one still loads.
        _wait_for_exit(old_worker)
        status, body, elapsed = _request_reload_test_app(port)

        assert status == 200
        assert int(body) != old_worker
        assert elapsed > 0.5
    finally:
        process.terminate()
        process.join(timeout=10)
        if process.is_alive():
            process.kill()
            process.join()
        port_queue.close()


def test_frontend_env_defaults_mimalloc_and_no_color():
    """The toolchain env disables eager arena commit unless the user set it."""
    env = exec_utils.frontend_env({"PATH": "/bin"})
    assert env == {
        "PATH": "/bin",
        "MIMALLOC_ARENA_EAGER_COMMIT": "0",
        "NO_COLOR": "1",
    }
    assert (
        exec_utils.frontend_env({"MIMALLOC_ARENA_EAGER_COMMIT": "1"})[
            "MIMALLOC_ARENA_EAGER_COMMIT"
        ]
        == "1"
    )


def test_frontend_env_omits_backend_secret_keys():
    """Session signing keys stay in the backend, out of the toolchain's reach."""
    assert exec_utils.frontend_env({
        "PATH": "/bin",
        "REFLEX_SECRET_KEY": "a" * 64,
        "__REFLEX_GENERATED_SECRET_KEY": "b" * 64,
    }) == {
        "PATH": "/bin",
        "MIMALLOC_ARENA_EAGER_COMMIT": "0",
        "NO_COLOR": "1",
    }


def test_with_development_condition_sets_node_options():
    """NODE_OPTIONS gains the development condition flag."""
    env = exec_utils._with_development_condition({})
    assert env["NODE_OPTIONS"] == "--conditions=development"
    # Bun ignores BUN_OPTIONS for the process it spawns for a package script,
    # so setting it would do nothing.
    assert "BUN_OPTIONS" not in env


def test_with_development_condition_preserves_existing_options():
    """Existing runtime options are kept, the flag is appended once, and the
    base environment is not mutated.
    """
    environ = {"NODE_OPTIONS": "--max-old-space-size=4096"}
    env = exec_utils._with_development_condition(environ)
    assert env["NODE_OPTIONS"] == "--max-old-space-size=4096 --conditions=development"
    # Already-present flag is not duplicated.
    assert (
        exec_utils._with_development_condition({
            "NODE_OPTIONS": "--conditions=development"
        })["NODE_OPTIONS"]
        == "--conditions=development"
    )
    # The dev condition must not leak into the parent environment.
    assert environ["NODE_OPTIONS"] == "--max-old-space-size=4096"


@pytest.mark.parametrize(
    ("executor", "node_is_valid", "bun_path", "expected"),
    [
        # Bun is the runtime: no node, so the CLI runs under bun directly.
        (
            ["/opt/bun"],
            False,
            Path("/opt/bun"),
            [
                "/opt/bun",
                "--conditions=development",
                "run",
                "--bun",
                "react-router",
                "dev",
                "--host",
            ],
        ),
        # Bun is the runtime: node is outdated, so the executor forces bun.
        (
            ["/opt/bun", "--bun"],
            False,
            Path("/opt/bun"),
            [
                "/opt/bun",
                "--conditions=development",
                "run",
                "--bun",
                "react-router",
                "dev",
                "--host",
            ],
        ),
        # Node runs the script and reads the condition from NODE_OPTIONS.
        (["/opt/bun"], True, Path("/opt/bun"), ["/opt/bun", "run", "dev"]),
        (["/usr/bin/npm"], True, Path("/opt/bun"), ["/usr/bin/npm", "run", "dev"]),
        # npm is the executor, so bun is not the runtime whatever node is.
        (["/usr/bin/npm"], False, Path("/opt/bun"), ["/usr/bin/npm", "run", "dev"]),
        (["/usr/bin/npm"], False, None, ["/usr/bin/npm", "run", "dev"]),
    ],
)
def test_frontend_dev_command(
    monkeypatch: pytest.MonkeyPatch,
    executor: list[str],
    node_is_valid: bool,
    bun_path: Path | None,
    expected: list[str],
):
    """The dev server runs the react-router CLI under bun only when bun is the runtime.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        executor: The preferred package executor command.
        node_is_valid: Whether a supported Node.js is installed.
        bun_path: The resolved bun binary, if any.
        expected: The expected dev server command.
    """
    from reflex.utils import js_runtimes

    monkeypatch.setattr(
        js_runtimes, "get_js_package_executor", lambda raise_on_none: [executor]
    )
    monkeypatch.setattr(js_runtimes, "check_node_version", lambda: node_is_valid)
    monkeypatch.setattr(exec_utils.path_ops, "get_bun_path", lambda: bun_path)
    executor[0] = str(Path(executor[0]))
    expected[0] = str(Path(expected[0]))
    assert exec_utils._frontend_dev_command() == expected


def test_arbitrate_ssr_stores_flag_when_env_unset(monkeypatch: pytest.MonkeyPatch):
    """The flag value is stored in the environment when REFLEX_SSR is unset."""
    monkeypatch.setenv(environment.REFLEX_SSR.name, "")

    assert exec_utils.arbitrate_ssr(False) is False
    assert environment.REFLEX_SSR.get() is False


def test_arbitrate_ssr_env_var_wins(monkeypatch: pytest.MonkeyPatch):
    """An already-set REFLEX_SSR env var overrides the flag value."""
    monkeypatch.setenv(environment.REFLEX_SSR.name, "False")

    assert exec_utils.arbitrate_ssr(True) is False


@pytest.mark.parametrize("deflate", [True, False])
def test_run_uvicorn_backend_passes_the_socket_policy(
    tmp_path: Path,
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    deflate: bool,
):
    """The dev server gets the app's websocket size and compression settings."""
    monkeypatch.setenv("REFLEX_SOCKET_PER_MESSAGE_DEFLATE", str(deflate).lower())
    mocker.patch.object(
        exec_utils,
        "get_dev_backend_reload_marker",
        return_value=tmp_path / exec_utils.DEV_BACKEND_RELOAD_MARKER,
    )
    mocker.patch.object(exec_utils, "get_app_instance", return_value="app:app")
    mocker.patch.object(exec_utils, "get_reload_paths", return_value=[])
    uvicorn = pytest.importorskip("uvicorn")
    run = mocker.patch.object(uvicorn, "run")

    exec_utils.run_uvicorn_backend(
        host="0.0.0.0", port=8000, loglevel=exec_utils.LogLevel.INFO
    )

    kwargs = run.call_args.kwargs
    assert kwargs["ws_per_message_deflate"] is deflate
    assert kwargs["ws_max_size"] == exec_utils._uvicorn_ws_max_size()


@pytest.mark.parametrize("deflate", [True, False])
def test_uvicorn_websocket_args_match_the_options(
    monkeypatch: pytest.MonkeyPatch, deflate: bool
):
    """Uvicorn's own CLI accepts the args, and reads the same policy from them.

    The Windows production backend passes these on a command line, where a
    misspelled option is not a wrong setting but a server that refuses to
    start, so they are checked against uvicorn's parser rather than a
    hand-written expectation.
    """
    pytest.importorskip("uvicorn")
    from uvicorn.main import main as uvicorn_cli

    monkeypatch.setenv("REFLEX_SOCKET_PER_MESSAGE_DEFLATE", str(deflate).lower())
    options = exec_utils.uvicorn_websocket_options()

    context = uvicorn_cli.make_context(
        "uvicorn", [*exec_utils._uvicorn_websocket_args(), "app:app"]
    )

    assert context.params["ws_per_message_deflate"] is deflate
    assert "--no-ws-per-message-deflate" not in exec_utils._uvicorn_websocket_args()
    assert context.params["ws_max_size"] == options["ws_max_size"]


def test_uvicorn_worker_carries_the_socket_policy(monkeypatch: pytest.MonkeyPatch):
    """The gunicorn worker class applies the settings gunicorn cannot pass on."""
    pytest.importorskip("gunicorn")
    pytest.importorskip("uvicorn")
    monkeypatch.setenv("REFLEX_SOCKET_PER_MESSAGE_DEFLATE", "false")
    name = "reflex.utils.uvicorn_worker"
    # The class body reads the environment at import time, so import it fresh
    # -- then put the cache back, or a later importer would be handed a module
    # whose settings were baked from this test's environment.
    cached = sys.modules.pop(name, None)
    try:
        worker = importlib.import_module(name)
    finally:
        if cached is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = cached

    assert (
        worker.ReflexUvicornWorker.CONFIG_KWARGS.items()
        >= exec_utils.uvicorn_websocket_options().items()
    )
    assert worker.ReflexUvicornWorker.CONFIG_KWARGS["ws_per_message_deflate"] is False


@pytest.fixture
def fresh_uvicorn_warnings(mocker: MockerFixture) -> None:
    """Give each test its own `once` caches for the uvicorn warnings.

    They are cached for the life of the process, so a warning another test
    already triggered would otherwise silently not be emitted again.
    """
    for name in ("_warn_about_uvicorn_websockets", "_warn_user_about_uvicorn"):
        warned = getattr(exec_utils, name)
        # Re-wrapping would paper over a dropped `once`, so require it first:
        # a single run asks `should_use_granian()` several times.
        assert hasattr(warned, "__wrapped__"), f"{name} must stay `once`-cached"
        mocker.patch.object(exec_utils, name, once(warned.__wrapped__))


def test_auto_detected_uvicorn_is_announced_once(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    caplog,
    fresh_uvicorn_warnings: None,
):
    """A single run asks repeatedly; the notice belongs in the log once."""
    monkeypatch.delenv("REFLEX_USE_GRANIAN", raising=False)
    mocker.patch.object(
        exec_utils.importlib.util, "find_spec", side_effect=lambda name: object()
    )

    with caplog.at_level(logging.WARNING):
        assert exec_utils.should_use_granian() is False
        assert exec_utils.should_use_granian() is False

    assert caplog.text.count("This behavior will change in 0.8.0") == 1


@pytest.mark.parametrize("use_granian", ["0", "1"])
def test_forcing_uvicorn_warns_about_a_missing_websocket_library(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    caplog,
    fresh_uvicorn_warnings: None,
    use_granian: str,
):
    """Choosing uvicorn explicitly still reports that it cannot serve websockets.

    That choice is the likeliest way to end up without a websocket library, so
    the diagnostic cannot live only on the branch that auto-detects uvicorn.
    """
    monkeypatch.setenv("REFLEX_USE_GRANIAN", use_granian)
    mocker.patch.object(
        exec_utils.importlib.util,
        "find_spec",
        side_effect=lambda name: (
            None if name in ("websockets", "wsproto") else object()
        ),
    )

    with caplog.at_level(logging.WARNING):
        assert exec_utils.should_use_granian() is (use_granian == "1")

    assert caplog.record_tuples == (
        [
            (
                "reflex.utils.exec",
                logging.WARNING,
                (
                    "Uvicorn has no websocket protocol library installed, so the "
                    "default WebSocket transport will not connect. Install "
                    "`reflex[uvicorn]` or use Granian (REFLEX_USE_GRANIAN=1)."
                ),
            )
        ]
        if use_granian == "0"
        else []
    )


def test_auto_detection_skips_uvicorn_without_a_websocket_library(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    fresh_uvicorn_warnings: None,
):
    """Uvicorn and gunicorn alone cannot serve the event socket; granian can.

    python-socketio no longer pulls in wsproto, so an install with uvicorn and
    gunicorn but neither websocket library would start an app that never
    connects, although the required granian would work.
    """
    monkeypatch.delenv("REFLEX_USE_GRANIAN", raising=False)
    mocker.patch.object(
        exec_utils.importlib.util,
        "find_spec",
        side_effect=lambda name: (
            None if name in ("websockets", "wsproto") else object()
        ),
    )

    assert exec_utils.should_use_granian() is True


@pytest.mark.parametrize(
    ("configured", "effective"),
    [(None, 1000 * 1000), ("50000000", 16 * 1024 * 1024), ("1000", 1000)],
)
def test_granian_caps_the_message_size_at_what_it_can_receive(
    monkeypatch: pytest.MonkeyPatch,
    caplog,
    configured: str | None,
    effective: int,
):
    """Granian drops frames over 16 MiB, so a larger limit is never advertised.

    Clients size what they send by the limit the handshake advertises; above
    what the server receives, an oversized message is lost with the socket.
    """
    name = "REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE"
    if configured is None:
        monkeypatch.delenv(name, raising=False)
    else:
        monkeypatch.setenv(name, configured)

    with caplog.at_level(logging.WARNING):
        exec_utils._cap_message_size_for_granian()

    assert environment.REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE.get() == effective
    assert caplog.record_tuples == (
        [
            (
                "reflex.utils.exec",
                logging.WARNING,
                (
                    f"REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE is {configured} bytes, but "
                    f"Granian drops websocket frames over {effective} bytes; "
                    "capping it there. Run uvicorn (`reflex[uvicorn]`, "
                    "REFLEX_USE_GRANIAN=0) for larger messages."
                ),
            )
        ]
        if configured == "50000000"
        else []
    )


@pytest.mark.parametrize("cache_enabled", [False, True])
def test_uvicorn_markdown_reload_requires_compile_cache(
    cache_enabled, tmp_path, monkeypatch, mocker
):
    """The default backend reloader keeps its Python-only behavior."""
    uvicorn = pytest.importorskip("uvicorn")
    monkeypatch.setenv("REFLEX_COMPILE_CACHE", str(cache_enabled))
    mocker.patch.object(
        exec_utils, "get_dev_backend_reload_marker", return_value=tmp_path / "marker"
    )
    mocker.patch.object(exec_utils, "get_app_instance", return_value="app:app")
    mocker.patch.object(exec_utils, "get_reload_paths", return_value=[])
    run = mocker.patch.object(uvicorn, "run")
    exec_utils.run_uvicorn_backend("localhost", 8000, exec_utils.LogLevel.INFO)
    assert run.call_args.kwargs["reload_includes"] == (
        ["*.py", "*.md", "*.mdx"] if cache_enabled else ["*.py"]
    )


def _fake_granian_prod(
    mocker: MockerFixture, calls: list[str], telemetry_stopped: bool = True
):
    """Patch granian and the prod launcher's collaborators, recording call order."""
    granian_server = pytest.importorskip("granian.server")

    class FakeGranian:
        def __init__(self, *_args, **_kwargs):
            pass

        def startup(self, *_args):
            calls.append("workers")

        def serve(self):
            calls.append("serve")
            self.startup(None, None)

    mocker.patch.object(granian_server, "Server", FakeGranian)
    mocker.patch.object(
        exec_utils, "get_app_instance_from_file", return_value="app:app"
    )
    mocker.patch.object(exec_utils, "_get_backend_workers", return_value=1)
    mocker.patch.object(
        multiprocessing,
        "set_start_method",
        side_effect=lambda method, force=False: calls.append(f"start:{method}"),
    )
    mocker.patch.object(
        prerequisites, "get_app", side_effect=lambda: calls.append("preload")
    )
    mocker.patch.object(
        serializers,
        "_prepare_serializers_for_fork",
        side_effect=lambda: calls.append("serializers"),
    )
    mocker.patch.object(
        telemetry,
        "_shutdown_executor",
        side_effect=lambda: calls.append("drain") or telemetry_stopped,
    )
    mocker.patch.object(gc, "freeze", side_effect=lambda: calls.append("freeze"))


def test_run_granian_backend_prod_preloads_app_before_forking(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """With fork, the app is imported, telemetry drained and the heap frozen first."""
    monkeypatch.setenv(environment.REFLEX_BACKEND_START_METHOD.name, "fork")
    calls: list[str] = []
    _fake_granian_prod(mocker, calls)

    exec_utils.run_granian_backend_prod(
        host="0.0.0.0", port=8000, loglevel=exec_utils.LogLevel.INFO
    )

    assert calls == [
        "start:fork",
        "preload",
        "serializers",
        "drain",
        "freeze",
        "serve",
        "workers",
    ]


def test_run_granian_backend_prod_spawns_when_telemetry_is_stuck(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """A telemetry thread that outlives the drain makes forking unsafe.

    The app is still imported under the requested start method, so anything it
    creates at import time uses the same context as before the fallback.
    """
    monkeypatch.setenv(environment.REFLEX_BACKEND_START_METHOD.name, "fork")
    calls: list[str] = []
    _fake_granian_prod(mocker, calls, telemetry_stopped=False)

    exec_utils.run_granian_backend_prod(
        host="0.0.0.0", port=8000, loglevel=exec_utils.LogLevel.INFO
    )

    assert calls == [
        "start:fork",
        "preload",
        "serializers",
        "drain",
        "start:spawn",
        "serve",
        "workers",
    ]


def test_run_granian_backend_prod_spawn_skips_preload(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """Spawned workers re-import the app, so the supervisor does not load it."""
    monkeypatch.setenv(environment.REFLEX_BACKEND_START_METHOD.name, "spawn")
    calls: list[str] = []
    _fake_granian_prod(mocker, calls)

    exec_utils.run_granian_backend_prod(
        host="0.0.0.0", port=8000, loglevel=exec_utils.LogLevel.INFO
    )

    assert calls == ["start:spawn", "serve", "workers"]


def test_run_granian_backend_prod_custom_target_only_freezes(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """A non-reflex target lives in an already-imported module."""
    monkeypatch.setenv(environment.REFLEX_BACKEND_START_METHOD.name, "fork")
    calls: list[str] = []
    _fake_granian_prod(mocker, calls)

    exec_utils.run_granian_backend_prod(
        host="0.0.0.0",
        port=8000,
        loglevel=exec_utils.LogLevel.INFO,
        app_target="reflex.utils.exec:_frontend_prod_app",
    )

    assert calls == ["start:fork", "serializers", "drain", "freeze", "serve", "workers"]


@pytest.mark.parametrize(
    ("default_method", "expected"),
    [("fork", "fork"), ("forkserver", "fork"), ("spawn", None)],
)
def test_backend_start_method_follows_platform_default(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    default_method: str,
    expected: str | None,
):
    """Fork is forced only where the interpreter already defaults to forking."""
    monkeypatch.delenv(environment.REFLEX_BACKEND_START_METHOD.name, raising=False)
    mocker.patch.object(
        multiprocessing, "get_start_method", return_value=default_method
    )

    assert exec_utils._backend_start_method() == expected


def test_get_routes_manifest_router_missing_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """Return None without warning when no routes manifest has been written."""
    monkeypatch.setenv(environment.REFLEX_WEB_WORKDIR.name, str(tmp_path))
    with caplog.at_level(logging.WARNING, logger=exec_utils.logger.name):
        assert exec_utils.get_routes_manifest_router() is None
    assert not caplog.records


def test_get_routes_manifest_router_invalid_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """Warn and return None when the routes manifest is not valid JSON."""
    monkeypatch.setenv(environment.REFLEX_WEB_WORKDIR.name, str(tmp_path))
    manifest = tmp_path / "routes.json"
    manifest.write_text("not valid json{")
    with caplog.at_level(logging.WARNING, logger=exec_utils.logger.name):
        assert exec_utils.get_routes_manifest_router() is None
    assert f"Ignoring invalid routes manifest {manifest}" in caplog.text


def test_get_routes_manifest_router_matches_dynamic_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Build a matcher from the manifest that resolves dynamic routes."""
    monkeypatch.setenv(environment.REFLEX_WEB_WORKDIR.name, str(tmp_path))
    (tmp_path / "routes.json").write_text(
        '["index", "articles/[id]", "posts/[[...splat]]", "404"]'
    )

    router = exec_utils.get_routes_manifest_router()

    assert router is not None
    assert router("/") == "index"
    assert router("/articles/7") == "articles/[id]"
    assert router("/posts/a/b") == "posts/[[...splat]]"
    assert router("/definitely-not-a-page") is None


def test_get_frontend_mount_builds_router_from_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The frontend mount picks up the routes manifest when no router is given."""
    monkeypatch.setenv(environment.REFLEX_WEB_WORKDIR.name, str(tmp_path))
    (tmp_path / "build" / "client").mkdir(parents=True)
    (tmp_path / "routes.json").write_text('["index", "articles/[id]"]')

    mount = exec_utils.get_frontend_mount()

    static_files = mount.app
    assert isinstance(static_files, PrecompressedStaticFiles)
    router = static_files._router
    assert router is not None
    assert router("/articles/7") == "articles/[id]"
    assert router("/missing") is None


def test_get_frontend_mount_router_respects_frontend_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The mount-relative path is matched with the frontend path restored."""
    from reflex_base.config import get_config

    monkeypatch.setenv(environment.REFLEX_WEB_WORKDIR.name, str(tmp_path))
    monkeypatch.setattr(get_config(), "frontend_path", "/sub")
    (tmp_path / "build" / "client" / "sub").mkdir(parents=True)
    (tmp_path / "routes.json").write_text('["index", "articles/[id]"]')

    mount = exec_utils.get_frontend_mount()

    static_files = mount.app
    assert isinstance(static_files, PrecompressedStaticFiles)
    router = static_files._router
    assert router is not None
    assert router("/articles/7") == "articles/[id]"
    assert router("/") == "index"
    assert router("/missing") is None


def test_get_frontend_mount_router_excludes_synthetic_404_route(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A literal /404 request stays a 404 despite the compiled 404 page route."""
    monkeypatch.setenv(environment.REFLEX_WEB_WORKDIR.name, str(tmp_path))
    (tmp_path / "build" / "client").mkdir(parents=True)
    (tmp_path / "routes.json").write_text('["index", "articles/[id]", "404"]')

    mount = exec_utils.get_frontend_mount()

    static_files = mount.app
    assert isinstance(static_files, PrecompressedStaticFiles)
    router = static_files._router
    assert router is not None
    assert router("/404") is None
    assert router("/404/") is None
    assert router("/articles/7") == "articles/[id]"


def test_get_frontend_mount_explicit_router_excludes_synthetic_404_route(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """An explicitly passed app router is also filtered for the 404 page route."""
    from reflex.route import get_router

    monkeypatch.setenv(environment.REFLEX_WEB_WORKDIR.name, str(tmp_path))
    (tmp_path / "build" / "client").mkdir(parents=True)

    mount = exec_utils.get_frontend_mount(
        router=get_router(["index", "articles/[id]", "404"])
    )

    static_files = mount.app
    assert isinstance(static_files, PrecompressedStaticFiles)
    router = static_files._router
    assert router is not None
    assert router("/404") is None
    assert router("/articles/7") == "articles/[id]"


@pytest.mark.parametrize("path", ["/index", "/index/", "index"])
def test_get_frontend_mount_router_excludes_index_alias(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
):
    """``/index`` keeps its 404 status since the frontend renders it as the 404 page."""
    monkeypatch.setenv(environment.REFLEX_WEB_WORKDIR.name, str(tmp_path))
    (tmp_path / "build" / "client").mkdir(parents=True)
    (tmp_path / "routes.json").write_text('["index", "articles/[id]"]')

    mount = exec_utils.get_frontend_mount()

    static_files = mount.app
    assert isinstance(static_files, PrecompressedStaticFiles)
    router = static_files._router
    assert router is not None
    assert router(path) is None
    assert router("/") == "index"


@pytest.mark.parametrize("json_mode", [False, True])
def test_run_granian_backend_json_logs_in_json_mode(
    tmp_path: Path,
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    json_mode: bool,
):
    """Granian lifecycle logs are emitted as JSON records in JSON mode."""
    monkeypatch.setenv(environment.REFLEX_LOG_JSON.name, str(json_mode))
    mocker.patch.object(
        exec_utils,
        "get_dev_backend_reload_marker",
        return_value=tmp_path / exec_utils.DEV_BACKEND_RELOAD_MARKER,
    )
    mocker.patch.object(
        exec_utils, "get_app_instance_from_file", return_value="app:app"
    )
    mocker.patch.object(exec_utils, "get_reload_paths", return_value=[])
    granian_server = pytest.importorskip("granian.server")
    options: dict[str, object] = {}

    class FakeGranian:
        def __init__(self, *_args, **kwargs):
            options.update(kwargs)

        def on_reload(self, _callback):
            pass

        def serve(self):
            pass

    mocker.patch.object(granian_server, "Server", FakeGranian)

    exec_utils.run_granian_backend(
        host="127.0.0.1", port=8000, loglevel=exec_utils.LogLevel.DEBUG
    )

    assert options["log_dictconfig"] == (
        {
            "handlers": {
                "console": {"()": "reflex_base.utils.log.JsonHandler"},
                "access": {"()": "reflex_base.utils.log.JsonHandler"},
            }
        }
        if json_mode
        else None
    )


def _granian_prod_options(mocker: MockerFixture) -> dict[str, object]:
    """Run the production Granian launcher on a stand-in server.

    Args:
        mocker: The mocker fixture.

    Returns:
        The keyword arguments the launcher built the server with.
    """
    mocker.patch.object(
        exec_utils, "get_app_instance_from_file", return_value="app:app"
    )
    mocker.patch.object(exec_utils, "_get_backend_workers", return_value=1)
    mocker.patch.object(exec_utils, "_backend_start_method", return_value=None)
    granian_server = pytest.importorskip("granian.server")
    options: dict[str, object] = {}

    class FakeGranian:
        def __init__(self, *_args, **kwargs):
            options.update(kwargs)

        def serve(self):
            pass

    mocker.patch.object(granian_server, "Server", FakeGranian)

    exec_utils.run_granian_backend_prod(
        host="127.0.0.1", port=8000, loglevel=exec_utils.LogLevel.DEBUG
    )
    return options


@pytest.mark.parametrize("json_mode", [False, True])
def test_run_granian_backend_prod_json_logs_in_json_mode(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    json_mode: bool,
):
    """The production Granian path follows the same JSON stdout contract."""
    monkeypatch.setenv(environment.REFLEX_LOG_JSON.name, str(json_mode))

    options = _granian_prod_options(mocker)

    assert options["log_dictconfig"] == (
        {
            "handlers": {
                "console": {"()": "reflex_base.utils.log.JsonHandler"},
                "access": {"()": "reflex_base.utils.log.JsonHandler"},
            }
        }
        if json_mode
        else None
    )


@pytest.mark.parametrize(
    ("env_value", "expected"),
    [(None, True), ("true", True), ("on", True), ("false", False), ("off", False)],
)
def test_run_granian_backend_prod_respawns_failed_workers(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    env_value: str | None,
    expected: bool,
):
    """A worker that dies is replaced unless GRANIAN_RESPAWN_FAILED_WORKERS is off.

    Granian otherwise stops every worker, and the server, when one of them dies.
    """
    if env_value is None:
        monkeypatch.delenv("GRANIAN_RESPAWN_FAILED_WORKERS", raising=False)
    else:
        monkeypatch.setenv("GRANIAN_RESPAWN_FAILED_WORKERS", env_value)

    options = _granian_prod_options(mocker)

    assert options["respawn_failed_workers"] is expected


def test_run_granian_backend_prod_reports_shutdown_before_stopping_workers(
    mocker: MockerFixture,
):
    """``on_shutdown`` runs when the server begins to stop, ahead of the workers."""
    mocker.patch.object(
        exec_utils, "get_app_instance_from_file", return_value="app:app"
    )
    mocker.patch.object(exec_utils, "_get_backend_workers", return_value=1)
    mocker.patch.object(exec_utils, "_backend_start_method", return_value=None)
    granian_server = pytest.importorskip("granian.server")
    calls: list[tuple[str, int]] = []

    class FakeGranian:
        """Granian server that shuts down as soon as it serves."""

        def __init__(self, *_args, **_kwargs):
            """Accept and ignore granian's options.

            Args:
                _args: The positional options, unused.
                _kwargs: The keyword options, unused.
            """
            self.wrks = []

        def serve(self):
            """Shut down right away, with a distinct exit code."""
            self.shutdown(3)

        def shutdown(self, exit_code: int = 0):
            """Record that the workers are stopped.

            Args:
                exit_code: The exit code to terminate with.
            """
            calls.append(("stop workers", exit_code))

    mocker.patch.object(granian_server, "Server", FakeGranian)

    exec_utils.run_granian_backend_prod(
        host="127.0.0.1",
        port=8000,
        loglevel=exec_utils.LogLevel.DEBUG,
        on_shutdown=lambda: calls.append(("on_shutdown", 0)),
    )

    assert calls == [("on_shutdown", 0), ("stop workers", 3)]


def test_run_granian_backend_prod_worker_exit_during_on_shutdown_is_expected(
    mocker: MockerFixture, caplog: pytest.LogCaptureFixture
):
    """A worker that stops on its own while ``on_shutdown`` runs is no crash.

    A signal sent to the process group, as a terminal Ctrl-C is, reaches the
    workers as well as the supervisor. A worker can then finish before granian
    has marked it as stopped by its parent, which granian reports as an
    unexpected exit and turns into exit code 1.
    """
    mocker.patch.object(
        exec_utils, "get_app_instance_from_file", return_value="app:app"
    )
    mocker.patch.object(exec_utils, "_get_backend_workers", return_value=1)
    mocker.patch.object(exec_utils, "_backend_start_method", return_value=None)
    granian_server = pytest.importorskip("granian.server")
    from granian.server.common import AbstractServer, AbstractWorker

    signalled = threading.Event()
    servers: list[Any] = []

    class SignalledWorker(AbstractWorker):
        """Worker that runs until it is signalled, under granian's own watcher."""

        def _spawn(self, target: Any, args: Any):
            """Run the worker as a thread that waits for the signal.

            Args:
                target: The worker entrypoint, unused.
                args: The entrypoint arguments, unused.
            """
            self.inner = threading.Thread(target=signalled.wait)

        def _id(self) -> int | None:
            """Identify the worker.

            Returns:
                The id of the worker thread.
            """
            return self.inner.native_id

        def _watch(self):
            """Start granian's watcher, keeping the thread so it can be joined."""
            self.watcher = threading.Thread(target=self._watcher)
            self.watcher.start()

        def terminate(self):
            """Stop the worker the way granian's own workers do."""
            self.interrupt_by_parent = True
            signalled.set()

    class OneWorkerGranian(AbstractServer):
        """Granian's supervisor logic, shutting down as soon as its worker runs."""

        def serve(self):
            """Start one worker, then shut down as after a stop signal."""
            servers.append(self)
            wrk = SignalledWorker(self, 0, None, None)
            wrk.start()
            self.wrks.append(wrk)
            self.shutdown()

    mocker.patch.object(granian_server, "Server", OneWorkerGranian)

    def worker_exits_first():
        """Let the worker act on the group signal before granian stops it."""
        (wrk,) = servers[0].wrks
        signalled.set()
        wrk.watcher.join()

    with caplog.at_level(logging.INFO, logger="_granian"):
        exec_utils.run_granian_backend_prod(
            host="127.0.0.1",
            port=8000,
            loglevel=exec_utils.LogLevel.DEBUG,
            on_shutdown=worker_exits_first,
        )

    assert signalled.is_set()
    assert servers[0].interrupt_children == []
    assert [
        record.getMessage()
        for record in caplog.records
        if record.name == "_granian" and record.levelno >= logging.WARNING
    ] == []


@pytest.mark.parametrize("use_granian", [True, False])
def test_run_backend_prod_passes_on_shutdown_to_granian_only(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch, use_granian: bool
):
    """Only granian shuts down in this process, so only it gets ``on_shutdown``."""
    monkeypatch.delenv(
        environment.REFLEX_MOUNT_FRONTEND_COMPILED_APP.name, raising=False
    )
    mocker.patch.object(exec_utils, "should_use_granian", return_value=use_granian)
    granian = mocker.patch.object(exec_utils, "run_granian_backend_prod")
    uvicorn = mocker.patch.object(exec_utils, "run_uvicorn_backend_prod")

    def on_shutdown():
        """Stand in for the run's shutdown callback; only its identity is checked."""

    exec_utils.run_backend_prod(
        "127.0.0.1", 8000, exec_utils.LogLevel.DEBUG, on_shutdown=on_shutdown
    )

    if use_granian:
        assert granian.mock_calls == [
            mocker.call(
                "127.0.0.1", 8000, exec_utils.LogLevel.DEBUG, on_shutdown=on_shutdown
            )
        ]
        assert uvicorn.mock_calls == []
    else:
        assert granian.mock_calls == []
        assert uvicorn.mock_calls == [
            mocker.call("127.0.0.1", 8000, exec_utils.LogLevel.DEBUG)
        ]


def test_run_granian_backend_prod_rejects_invalid_respawn_setting(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """A GRANIAN_RESPAWN_FAILED_WORKERS value that is not a boolean is an error."""
    monkeypatch.setenv("GRANIAN_RESPAWN_FAILED_WORKERS", "sometimes")

    with pytest.raises(
        EnvironmentVarValueError, match=r"GRANIAN_RESPAWN_FAILED_WORKERS: .sometimes."
    ):
        _granian_prod_options(mocker)


def _free_port() -> int:
    """Pick a TCP port that is currently unused.

    Returns:
        A free port on the loopback interface.
    """
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _port_is_bindable(port: int) -> bool:
    """Report whether a port is free to bind, i.e. nothing is listening on it.

    Args:
        port: The TCP port to check.

    Returns:
        Whether the port could be bound.
    """
    probe = socket.socket()
    try:
        probe.bind(("127.0.0.1", port))
    except OSError:
        return False
    else:
        return True
    finally:
        probe.close()


def _dev_granian_supervisor(mocker: MockerFixture, tmp_path: Path, port: int):
    """Build the dev Granian supervisor on top of a stand-in granian server.

    Args:
        mocker: The mocker fixture.
        tmp_path: Directory holding the reload marker.
        port: The TCP port the supervisor binds.

    Returns:
        The supervisor instance created by ``run_granian_backend``.
    """
    mocker.patch.object(
        exec_utils,
        "get_dev_backend_reload_marker",
        return_value=tmp_path / exec_utils.DEV_BACKEND_RELOAD_MARKER,
    )
    mocker.patch.object(
        exec_utils, "get_app_instance_from_file", return_value="app:app"
    )
    mocker.patch.object(exec_utils, "get_reload_paths", return_value=[])
    granian_server = pytest.importorskip("granian.server")
    servers: list[Any] = []

    class FakeInner:
        exitcode = None

        def join(self):
            """Return at once: the fake worker is never running."""

    class FakeWorker:
        def __init__(self):
            self.interrupt_by_parent = False
            self.alive = True
            self.inner = FakeInner()
            self.granian_watched = False

        def _watcher(self):
            """Stand in for granian's watcher body, which logs an unexpected exit."""
            self.granian_watched = True

        def is_alive(self):
            return self.alive

    class FakeGranian:
        def __init__(self, *_args, **kwargs):
            self.bind_addr = kwargs["address"]
            self.bind_port = kwargs["port"]
            self.backlog = 16
            self.wrks = []
            self.shutdowns = []
            self.main_loop_interrupt = threading.Event()
            self._ssp = self._shd = self._sfd = None
            self._sso: Any = None
            servers.append(self)

        def _spawn_worker(self, idx, target, callback_loader):
            return FakeWorker()

        def on_reload(self, _callback):
            pass

        def serve(self):
            pass

        def shutdown(self, exit_code=0):
            # Granian detaches the socket object while unlinking the pid file.
            self._sso.detach()
            self.shutdowns.append(exit_code)

    mocker.patch.object(granian_server, "Server", FakeGranian)
    exec_utils.run_granian_backend(
        host="127.0.0.1", port=port, loglevel=exec_utils.LogLevel.ERROR
    )
    (server,) = servers
    return server


def _spawn_supervisor_worker(server) -> Any:
    """Spawn a worker on the supervisor and register it like granian does.

    Args:
        server: The supervisor under test.

    Returns:
        The spawned worker.
    """
    worker = server._spawn_worker(idx=0, target=None, callback_loader=None)
    server.wrks.append(worker)
    return worker


def test_run_granian_backend_releases_socket_when_worker_dies(
    tmp_path: Path, mocker: MockerFixture
):
    """A worker that dies on its own leaves the port refusing connections."""
    port = _free_port()
    server = _dev_granian_supervisor(mocker, tmp_path, port)
    try:
        server._init_shared_socket()
        assert not _port_is_bindable(port)

        worker = _spawn_supervisor_worker(server)
        worker.alive = False
        worker._watcher()

        assert _port_is_bindable(port)
    finally:
        server._close_shared_socket()


def test_run_granian_backend_keeps_socket_across_worker_restart(
    tmp_path: Path, mocker: MockerFixture
):
    """A worker stopped by the supervisor keeps the port bound for its successor."""
    port = _free_port()
    server = _dev_granian_supervisor(mocker, tmp_path, port)
    try:
        server._init_shared_socket()
        worker = _spawn_supervisor_worker(server)
        worker.interrupt_by_parent = True
        worker.alive = False
        worker._watcher()

        assert not _port_is_bindable(port)
    finally:
        server._close_shared_socket()


def test_run_granian_backend_reports_only_unclean_worker_exits(
    tmp_path: Path, mocker: MockerFixture
):
    """Only a worker exiting 0 while the supervisor is signalled skips granian's report."""
    port = _free_port()
    server = _dev_granian_supervisor(mocker, tmp_path, port)
    try:
        server._init_shared_socket()
        stopped = _spawn_supervisor_worker(server)
        stopped.inner.exitcode = 0
        stopped.alive = False
        server.main_loop_interrupt.set()
        stopped._watcher()
        assert not stopped.granian_watched
        assert _port_is_bindable(port)

        mocker.patch.object(server.main_loop_interrupt, "wait", return_value=False)
        exited = _spawn_supervisor_worker(server)
        exited.inner.exitcode = 0
        exited._watcher()
        assert exited.granian_watched

        crashed = _spawn_supervisor_worker(server)
        crashed.inner.exitcode = -1
        crashed._watcher()
        assert crashed.granian_watched
    finally:
        server._close_shared_socket()


def test_run_granian_backend_rebinds_socket_for_the_next_worker(
    tmp_path: Path, mocker: MockerFixture
):
    """The socket released by a dead worker is re-created for the next one."""
    port = _free_port()
    server = _dev_granian_supervisor(mocker, tmp_path, port)
    try:
        server._init_shared_socket()
        worker = _spawn_supervisor_worker(server)
        worker.alive = False
        worker._watcher()
        assert _port_is_bindable(port)

        _spawn_supervisor_worker(server)

        assert not _port_is_bindable(port)
        assert server._sso.get_inheritable()
    finally:
        server._close_shared_socket()


def test_run_granian_backend_releases_socket_on_shutdown(
    tmp_path: Path, mocker: MockerFixture
):
    """Shutting the supervisor down frees the port it holds."""
    port = _free_port()
    server = _dev_granian_supervisor(mocker, tmp_path, port)
    try:
        server._init_shared_socket()
        server.shutdown()

        assert _port_is_bindable(port)
        assert server.shutdowns == [0]
    finally:
        server._close_shared_socket()


def test_run_granian_backend_closes_released_socket_once(
    tmp_path: Path, mocker: MockerFixture
):
    """Releasing the socket closes its handle through exactly one owner.

    The socket object and granian's SocketHolder wrap the same handle, and only
    the Windows holder closes it when dropped. Closing it through both lets the
    second close hit whichever socket has reused the handle by then.
    """
    port = _free_port()
    server = _dev_granian_supervisor(mocker, tmp_path, port)
    server._init_shared_socket()
    # Outliving the release shows which of the two owners closes the handle.
    holder = server._shd
    try:
        server._close_shared_socket()

        assert server._shd is None
        assert not server._shared_socket_is_open()
        if exec_utils.constants.IS_WINDOWS:
            assert not _port_is_bindable(port)
        else:
            assert _port_is_bindable(port)
        # Takes over the handle if the socket object freed it.
        later = socket.socket()
    finally:
        del holder
    with later:
        # Raises if dropping the holder closed the reused handle again.
        later.bind(("127.0.0.1", 0))
    assert _port_is_bindable(port)


def _wait_for_refused_connection(port: int, timeout: float = 20) -> bool:
    """Poll a port until it refuses a connection.

    Args:
        port: TCP port for the test server.
        timeout: Seconds to keep polling.

    Returns:
        Whether the port refused a connection within the timeout.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                pass
        except ConnectionRefusedError:
            return True
        except OSError:
            pass
        time.sleep(0.1)
    return False


def _wait_for_ok_response(port: int, timeout: float = 20) -> bool:
    """Poll a port until the test app answers it.

    Args:
        port: TCP port for the test server.
        timeout: Seconds to keep polling.

    Returns:
        Whether the app answered with a 200 within the timeout.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if _request_reload_test_app(port)[0] == 200:
                return True
        except OSError:
            pass
        time.sleep(0.1)
    return False


@pytest.mark.skipif(sys.platform != "linux", reason="Granian uses this path on Linux")
def test_run_granian_backend_refuses_requests_while_the_app_is_broken(tmp_path: Path):
    """A module that raises on import makes requests fail fast, then recover."""
    app_file = tmp_path / "reload_app.py"
    app_file.write_text(_reload_test_app_source(0))
    context = multiprocessing.get_context("spawn")
    port_queue: Queue = context.Queue()
    process = context.Process(
        target=_run_granian_reload_test_app,
        args=(str(tmp_path), port_queue),
    )
    process.start()
    try:
        port = port_queue.get(timeout=20)
        assert _wait_for_ok_response(port), "Granian did not start"

        app_file.write_text('raise RuntimeError("broken test app")\n')
        assert _wait_for_refused_connection(port), (
            "the backend port kept accepting connections with no worker to serve them"
        )

        app_file.write_text(_reload_test_app_source(0))
        assert _wait_for_ok_response(port), "the backend did not recover"
    finally:
        process.terminate()
        process.join(timeout=10)
        if process.is_alive():
            process.kill()
            process.join()
        port_queue.close()


def test_backend_worker_target_loads_config_before_app(
    tmp_path: Path, mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """A fresh backend worker builds the config before it imports the app.

    Regression for #7483: a spawned worker imported the app module first, so its
    State classes got no auto-setters even with ``state_auto_setters=True``.
    """
    (tmp_path / "rxconfig.py").write_text(
        "import reflex as rx\n\n"
        "config = rx.Config(app_name='worker_app', state_auto_setters=True)\n"
    )
    app_dir = tmp_path / "worker_app"
    app_dir.mkdir()
    (app_dir / "__init__.py").touch()
    (app_dir / "worker_app.py").write_text(
        "import reflex as rx\n\n\n"
        "class WorkerState(rx.State):\n"
        "    extra: str = ''\n\n\n"
        "def app():\n"
        "    return 'set_extra' in WorkerState.event_handlers\n"
    )
    mocker.patch.object(
        exec_utils, "get_app_module", return_value="worker_app.worker_app"
    )
    monkeypatch.delenv("REFLEX_STATE_AUTO_SETTERS", raising=False)

    # Resolve the target in a fresh interpreter, as granian and uvicorn do.
    load_target = (
        "import importlib, sys\n"
        "module, attr = sys.argv[1].split(':')\n"
        "print(getattr(importlib.import_module(module), attr)())"
    )
    result = subprocess.run(
        [sys.executable, "-c", load_target, exec_utils.get_app_instance()],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )

    assert result.stdout.splitlines()[-1] == "True"


@pytest.mark.parametrize(
    ("env_mode", "expected"),
    [
        (exec_utils.constants.Env.PROD, "frozen=True garbage_freed=True"),
        (exec_utils.constants.Env.DEV, "frozen=False garbage_freed=False"),
    ],
)
def test_backend_worker_freezes_the_built_app_in_prod(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    env_mode: exec_utils.constants.Env,
    expected: str,
):
    """A prod worker freezes what building the app leaves alive, after collecting.

    The app lives as long as the worker, so full collections need not walk it.
    Dev workers are replaced on every reload, so they skip both.
    """
    (tmp_path / "rxconfig.py").write_text(
        "import reflex as rx\n\nconfig = rx.Config(app_name='frozen_app')\n"
    )
    app_dir = tmp_path / "frozen_app"
    app_dir.mkdir()
    (app_dir / "__init__.py").touch()
    (app_dir / "frozen_app.py").write_text(
        "import weakref\n\n\n"
        "class Node:\n"
        "    pass\n\n\n"
        "built = []\n\n\n"
        "def app():\n"
        "    cycle = Node()\n"
        "    cycle.self = cycle\n"
        "    built.append(weakref.ref(cycle))\n"
        "    return Node()\n"
    )
    monkeypatch.setenv(environment.REFLEX_ENV_MODE.name, env_mode.value)

    # Without automatic collections, only the factory can free the build's garbage.
    load_target = (
        "import gc, importlib, sys\n"
        "gc.disable()\n"
        "module, attr = sys.argv[1].split(':')\n"
        "asgi = getattr(importlib.import_module(module), attr)()\n"
        "built = importlib.import_module('frozen_app.frozen_app').built\n"
        "frozen = not any(obj is asgi for obj in gc.get_objects())\n"
        "print(f'frozen={frozen} garbage_freed={built[0]() is None}')"
    )
    result = subprocess.run(
        [sys.executable, "-c", load_target, exec_utils.get_app_instance()],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )

    assert result.stdout.splitlines()[-1] == expected


def test_get_reload_paths_ignores_missing_exclude_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mocker: MockerFixture,
    clean_config_modules: None,
):
    """An exclude path that does not exist excludes nothing.

    Args:
        tmp_path: Temporary app root.
        monkeypatch: Pytest monkeypatch fixture.
        mocker: Pytest mocker fixture.
        clean_config_modules: Cleanup for the rxconfig module the load leaves behind.
    """
    (tmp_path / "data").mkdir()
    (tmp_path / "pkg").mkdir()
    (tmp_path / "rxconfig.py").write_text(
        "import reflex as rx\n\nconfig = rx.Config(app_name='reload_app')\n"
    )
    monkeypatch.chdir(tmp_path)
    mocker.patch.object(exec_utils, "get_module_path", return_value=None)
    monkeypatch.delenv(environment.REFLEX_HOT_RELOAD_OVERRIDE_PATHS.name, raising=False)
    monkeypatch.delenv(environment.REFLEX_HOT_RELOAD_INCLUDE_PATHS.name, raising=False)
    monkeypatch.setenv(
        environment.REFLEX_HOT_RELOAD_EXCLUDE_PATHS.name,
        os.pathsep.join(["data", "missing"]),
    )
    cwd = Path.cwd()

    assert sorted(exec_utils.get_reload_paths()) == [cwd / "pkg", cwd / "rxconfig.py"]


@pytest.mark.usefixtures("windows_text_io")
def test_get_package_json_and_hash_reads_utf8(tmp_path: Path):
    """package.json is read as UTF-8 whatever the locale encoding.

    Args:
        tmp_path: Temporary directory.
    """
    package_json_path = tmp_path / "package.json"
    package_json_path.write_bytes(
        '{"description": "\u0101", "dependencies": {}}'.encode()
    )
    content, _ = exec_utils.get_package_json_and_hash(package_json_path)
    assert content == {"description": "\u0101", "dependencies": {}}


@pytest.mark.parametrize(
    "initial_content",
    [
        None,
        "null",
        "[]",
        '{"dependencies": null}',
        '{"devDependencies": []}',
        '{"dependencies": {"react": "19"}}',
    ],
)
def test_run_process_and_launch_url_survives_package_json_rewrite(
    initial_content: str | None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """The frontend keeps running while ``reflex init`` rebuilds ``.web``.

    ``reflex init`` empties ``.web`` and writes package.json afresh, so the
    running frontend can find it missing or partly written between two lines
    of output. Only the finished file is compared against the last one.

    Args:
        initial_content: Initial package.json contents, or None for a missing file.
        tmp_path: Temporary directory standing in for ``.web``.
        monkeypatch: Pytest monkeypatch fixture.
        caplog: Pytest log capture fixture.
    """
    package_json_path = tmp_path / "package.json"
    if initial_content is not None:
        package_json_path.write_text(initial_content)

    def stream_logs(*args, **kwargs):
        package_json_path.write_text('{"dependencies": {"react": "19"}}')
        yield "first readable version"
        package_json_path.unlink()
        yield "missing"
        package_json_path.write_text('{"dependencies": {"rea')
        yield "partly written"
        package_json_path.write_text('{"dependencies": {"react": "19", "vite": "7"}}')
        yield "rewritten"

    monkeypatch.setattr(exec_utils, "get_web_dir", lambda: tmp_path)
    monkeypatch.setattr(exec_utils, "frontend_process", None)
    monkeypatch.setattr(
        processes, "new_process", lambda *args, **kwargs: Mock(stdout=True)
    )
    monkeypatch.setattr(processes, "stream_logs", stream_logs)
    caplog.set_level(logging.INFO, logger=exec_utils.logger.name)

    exec_utils.run_process_and_launch_url(["vite"], backend_present=False)

    assert [record.getMessage() for record in caplog.records] == [
        "Detected changes in package.json.\nDependencies:\n  Added: vite"
    ]


@pytest.mark.parametrize(
    ("returncode", "expected_exit"),
    [
        (1, 1),
        (3, 3),
        (-9, 137),
    ],
)
def test_run_uvicorn_backend_prod_exits_nonzero_on_failure(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    returncode: int,
    expected_exit: int,
):
    """Non-zero server failures raise SystemExit instead of returning 0."""
    mocker.patch.object(exec_utils, "get_app_instance", return_value="app:app")
    mocker.patch.object(exec_utils, "_get_backend_workers", return_value=1)
    monkeypatch.delenv("GUNICORN_CMD_ARGS", raising=False)

    fake_process = Mock()
    fake_process.__enter__ = Mock(return_value=fake_process)
    fake_process.__exit__ = Mock(return_value=False)
    fake_process.wait.return_value = returncode
    mocker.patch.object(processes, "new_process", return_value=fake_process)

    with pytest.raises(SystemExit) as exc_info:
        exec_utils.run_uvicorn_backend_prod("127.0.0.1", 8000, exec_utils.LogLevel.INFO)

    assert exc_info.value.code == expected_exit


@pytest.mark.parametrize(
    "returncode",
    [0, -int(signal.SIGINT), -int(signal.SIGTERM), 130, 143],
)
def test_run_uvicorn_backend_prod_accepts_clean_and_signal_exit_codes(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    returncode: int,
):
    """Clean and POSIX interrupt exit codes do not raise SystemExit."""
    if exec_utils.constants.IS_WINDOWS and returncode in (-int(signal.SIGTERM), 143):
        pytest.skip("POSIX signal exit codes differ on Windows")
    mocker.patch.object(exec_utils, "get_app_instance", return_value="app:app")
    mocker.patch.object(exec_utils, "_get_backend_workers", return_value=1)
    monkeypatch.delenv("GUNICORN_CMD_ARGS", raising=False)

    fake_process = Mock()
    fake_process.__enter__ = Mock(return_value=fake_process)
    fake_process.__exit__ = Mock(return_value=False)
    fake_process.wait.return_value = returncode
    mocker.patch.object(processes, "new_process", return_value=fake_process)

    exec_utils.run_uvicorn_backend_prod("127.0.0.1", 8000, exec_utils.LogLevel.INFO)


@pytest.mark.parametrize("exc", [KeyboardInterrupt, SystemExit])
def test_run_uvicorn_backend_prod_terminates_and_waits_on_interrupt(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    exc: type[BaseException],
):
    """Interrupting the parent terminates a running POSIX server and waits for exit."""
    mocker.patch.object(exec_utils, "get_app_instance", return_value="app:app")
    mocker.patch.object(exec_utils, "_get_backend_workers", return_value=1)
    monkeypatch.delenv("GUNICORN_CMD_ARGS", raising=False)

    fake_process = Mock()
    fake_process.__enter__ = Mock(return_value=fake_process)
    fake_process.__exit__ = Mock(return_value=False)
    fake_process.poll.return_value = None
    fake_process.wait.side_effect = [exc(), 0]
    mocker.patch.object(processes, "new_process", return_value=fake_process)

    exec_utils.run_uvicorn_backend_prod("127.0.0.1", 8000, exec_utils.LogLevel.INFO)

    if exec_utils.constants.IS_WINDOWS:
        fake_process.terminate.assert_not_called()
    else:
        fake_process.terminate.assert_called_once_with()
    assert fake_process.wait.call_count == 2
