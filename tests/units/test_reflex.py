"""Tests for the reflex CLI command tree."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import pathlib
import select
import signal
import subprocess
import sys
import time
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace
from unittest import mock

import click
import click.testing
import psutil
import pytest
from click.testing import CliRunner
from pytest_mock import MockerFixture
from reflex_base import constants
from reflex_base.config import Config
from reflex_base.environment import environment
from reflex_base.registry import RegistrationContext
from reflex_base.utils import log
from rich.console import Console

from reflex import reflex
from reflex.minify import _get_minify_json_path, clear_config_cache, get_state_full_path
from reflex.state import State
from reflex.testing import DEFAULT_TIMEOUT
from tests.units.minify_helpers import install_config

_CLI_STARTUP_DENIED_MODULES = frozenset({
    "PIL",
    "alembic",
    "fastapi",
    "granian",
    "httpx",
    "httpx2",
    "numpy",
    "pandas",
    "plotly",
    "redis",
    "reflex.app",
    "reflex.compiler",
    "reflex.model",
    "reflex.state",
    "reflex.utils.frontend_skeleton",
    "reflex.utils.prerequisites",
    "reflex_cli.v2.deploy",
    "reflex_cli.v2.deployments",
    "sqlalchemy",
    "sqlmodel",
    "starlette",
    "uvicorn",
})


@pytest.fixture
def cli_runner(monkeypatch: pytest.MonkeyPatch) -> CliRunner:
    """Click runner with ``prerequisites.get_compiled_app`` stubbed out.

    Args:
        monkeypatch: The pytest monkeypatch fixture.

    Returns:
        A ``CliRunner`` ready to invoke ``reflex.reflex.cli`` commands.
    """
    from reflex.utils import prerequisites

    monkeypatch.setattr(prerequisites, "get_compiled_app", lambda *a, **kw: mock.Mock())
    return CliRunner()


def _unwrapped(output: str) -> str:
    """Undo the wrapping log messages get at the terminal width.

    Args:
        output: The captured CLI output.

    Returns:
        Its words, separated by single spaces.
    """
    return " ".join(output.split())


def _run_cli_probe(probe: str) -> dict[str, object]:
    """Run a CLI import probe in a fresh interpreter.

    Args:
        probe: The Python source to execute.

    Returns:
        The JSON object written by the probe.
    """
    completed = subprocess.run(
        [sys.executable, "-c", probe],
        check=True,
        capture_output=True,
        text=True,
        timeout=15,
        env={
            **os.environ,
            "REFLEX_CHECK_LATEST_VERSION": "false",
            "REFLEX_TELEMETRY_ENABLED": "false",
        },
    )
    return json.loads(completed.stdout)


@pytest.mark.parametrize(
    ("argv", "denied_modules"),
    [
        (["--help"], _CLI_STARTUP_DENIED_MODULES),
        (["--version"], _CLI_STARTUP_DENIED_MODULES),
        (["run", "--help"], _CLI_STARTUP_DENIED_MODULES),
        (["component", "--help"], _CLI_STARTUP_DENIED_MODULES),
        (
            ["deploy", "--help"],
            _CLI_STARTUP_DENIED_MODULES - {"reflex_cli.v2.deploy"},
        ),
        (
            ["cloud", "--help"],
            _CLI_STARTUP_DENIED_MODULES - {"reflex_cli.v2.deployments"},
        ),
    ],
    ids=[
        "help",
        "version",
        "run-help",
        "component-help",
        "deploy-help",
        "cloud-help",
    ],
)
def test_cli_startup_does_not_import_runtime_modules(
    argv: list[str], denied_modules: frozenset[str]
):
    """Keep informational CLI paths independent of app and optional runtimes.

    Args:
        argv: The informational command-line arguments to invoke.
        denied_modules: Modules that the command must not import.
    """
    probe = f"""
import json
import sys

from click.testing import CliRunner
from pytest_mock import MockerFixture
from reflex.reflex import cli

result = CliRunner().invoke(cli, {argv!r})
denied = {denied_modules!r}
loaded = sorted(
    module
    for module in denied
    if module in sys.modules
    or any(name.startswith(module + ".") for name in sys.modules)
)
print(json.dumps({{"exit_code": result.exit_code, "loaded": loaded}}))
"""
    outcome = _run_cli_probe(probe)

    assert outcome["exit_code"] == 0
    assert outcome["loaded"] == []


def test_backend_launcher_does_not_import_compiler_or_state() -> None:
    """The backend supervisor must not load the worker's compiler and state."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
from reflex import reflex
from reflex.environment import environment
from reflex.istate.manager import reset_disk_state_manager
from reflex.utils import build, exec, telemetry

unexpected = {"reflex.state", "reflex.compiler.utils", "sqlalchemy"} & sys.modules.keys()
assert not unexpected, unexpected
""",
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


def test_compile_app_worker_flushes_telemetry(mocker):
    """Flush the completed compile span before an isolated worker exits."""
    app_task = mocker.Mock(return_value=True)
    flush = mocker.patch("reflex_base.otel.flush")

    assert reflex._compile_app_worker(app_task, (True,), {"trigger": "initial"})

    app_task.assert_called_once_with(True, trigger="initial")
    flush.assert_called_once_with()


def test_compile_app_worker_flushes_telemetry_on_failure(mocker):
    """Flush telemetry even when the worker's compile task raises."""
    app_task = mocker.Mock(side_effect=RuntimeError("compile failed"))
    flush = mocker.patch("reflex_base.otel.flush")

    with pytest.raises(RuntimeError, match="compile failed"):
        reflex._compile_app_worker(app_task, (), {})

    flush.assert_called_once_with()


def test_compile_app_sets_start_method_before_compile_pool(mocker: MockerFixture):
    """The start method is fixed before the compile pool spawns any process."""
    from unittest import mock

    from reflex.utils import exec as exec_utils
    from reflex.utils import prerequisites

    calls: list[str] = []
    mocker.patch.object(exec_utils, "should_use_granian", return_value=True)
    mocker.patch.object(exec_utils, "should_prerender_routes", return_value=False)
    mocker.patch.object(
        exec_utils,
        "set_dev_start_method",
        side_effect=lambda: calls.append("start_method"),
    )
    mocker.patch.object(prerequisites, "compile_or_validate_app")

    class FakeExecutor:
        def __init__(self, *_args, **_kwargs):
            calls.append("pool")

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def submit(self, *_args, **_kwargs):
            future = mock.Mock()
            future.result.return_value = True
            return future

    mocker.patch("concurrent.futures.ProcessPoolExecutor", FakeExecutor)

    reflex._compile_app()

    assert calls == ["start_method", "pool"]


@pytest.mark.parametrize(
    ("running_mode", "launcher"),
    [
        (constants.RunningMode.BACKEND_ONLY, "run_backend_prod"),
        (constants.RunningMode.FRONTEND_ONLY, "run_frontend_prod"),
    ],
)
def test_run_prod_sends_telemetry_synchronously(
    mocker, running_mode: constants.RunningMode, launcher: str
):
    """The run-prod event is delivered on the calling thread, before the server.

    The server forks its workers from this process, so the event must not be
    queued on the telemetry thread pool. Going through ``_process_event`` keeps
    the one-time alias migration, which a backend-only run has no other event
    to ride on.
    """
    from reflex.utils import build, exec, processes, telemetry

    config = mocker.patch.object(reflex, "get_config").return_value
    mocker.patch.object(reflex, "_compile_app")
    mocker.patch.object(reflex, "_skip_compile")
    mocker.patch.object(build, "setup_frontend_prod")
    mocker.patch.object(processes, "atexit_handler")
    mocker.patch("atexit.register")
    mocker.patch.object(exec, "notify_app_running")
    mocker.patch.object(exec, "notify_frontend")
    queued = mocker.patch.object(telemetry, "send")
    calls = mocker.Mock()
    calls.attach_mock(mocker.patch.object(telemetry, "_process_event"), "send")
    calls.attach_mock(mocker.patch.object(exec, launcher), "serve")

    reflex._run_prod(running_mode, 8000, "127.0.0.1")

    queued.assert_not_called()
    calls.send.assert_called_once_with("run-prod", config.telemetry_enabled)
    assert [name for name, _args, _kwargs in calls.mock_calls] == ["send", "serve"]


@pytest.mark.parametrize(
    ("running_mode", "generated"),
    [
        (constants.RunningMode.BACKEND_ONLY, True),
        (constants.RunningMode.FRONTEND_ONLY, False),
    ],
)
def test_run_exports_secret_key_before_backend_starts(
    mocker, monkeypatch, running_mode: constants.RunningMode, generated: bool
):
    """Generate the secret key in the run process, so backend workers inherit it.

    Args:
        mocker: The pytest-mock fixture.
        monkeypatch: The environment override fixture.
        running_mode: The parts of the app to run.
        generated: Whether the run must export a secret key.
    """
    from reflex.utils import exec

    generated_key = environment.REFLEX_GENERATED_SECRET_KEY.name
    monkeypatch.setenv("REFLEX_SECRET_KEY", "unset")
    monkeypatch.delenv("REFLEX_SECRET_KEY")
    monkeypatch.setenv(generated_key, "unset")
    monkeypatch.delenv(generated_key)
    monkeypatch.setenv("REFLEX_ENV_MODE", "dev")
    mocker.patch.object(reflex, "get_config")
    # Stop before the servers start; the key must already be exported.
    mocker.patch.object(exec, "output_system_info", side_effect=SystemExit)

    with pytest.raises(SystemExit):
        reflex._run(running_mode=running_mode)

    assert (generated_key in os.environ) is generated


@pytest.mark.parametrize(
    ("codespaces", "args", "expected"),
    [
        # A Codespace forwards each port on its own origin behind GitHub
        # sign-in, so the default run serves everything on the frontend port.
        (
            "true",
            [],
            {
                "env": constants.Env.PREVIEW,
                "running_mode": constants.RunningMode.FULLSTACK,
                "frontend_port": None,
                "backend_port": None,
            },
        ),
        (
            "true",
            ["--frontend-port", "3001"],
            {
                "env": constants.Env.PREVIEW,
                "running_mode": constants.RunningMode.FULLSTACK,
                "frontend_port": 3001,
                "backend_port": None,
            },
        ),
        # An explicit --env dev keeps the Vite dev server.
        (
            "true",
            ["--env", "dev"],
            {
                "env": constants.Env.DEV,
                "running_mode": constants.RunningMode.FULLSTACK,
                "frontend_port": None,
                "backend_port": 8001,
            },
        ),
        # A split frontend/backend run is a deliberate setup.
        (
            "true",
            ["--backend-only"],
            {
                "env": constants.Env.DEV,
                "running_mode": constants.RunningMode.BACKEND_ONLY,
                "frontend_port": None,
                "backend_port": 8001,
            },
        ),
        (
            None,
            [],
            {
                "env": constants.Env.DEV,
                "running_mode": constants.RunningMode.FULLSTACK,
                "frontend_port": None,
                "backend_port": 8001,
            },
        ),
    ],
)
def test_run_defaults_to_preview_in_codespaces(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    codespaces: str | None,
    args: list[str],
    expected: dict,
):
    """In GitHub Codespaces, a full-stack run without --env runs in preview mode.

    Args:
        mocker: The pytest-mock fixture.
        monkeypatch: The environment override fixture.
        codespaces: The value of the CODESPACES environment variable, if set.
        args: The arguments passed to ``reflex run``.
        expected: The keyword arguments ``_run`` is called with.
    """
    for name in (
        "CODESPACES",
        environment.REFLEX_BACKEND_ONLY.name,
        environment.REFLEX_FRONTEND_ONLY.name,
        environment.REFLEX_FRONTEND_PORT.name,
        environment.REFLEX_BACKEND_PORT.name,
        environment.REFLEX_COMPILE_CONTEXT.name,
    ):
        monkeypatch.setenv(name, "unset")
        monkeypatch.delenv(name)
    if codespaces is not None:
        monkeypatch.setenv("CODESPACES", codespaces)
    config = mocker.patch.object(reflex, "get_config").return_value
    config.frontend_port = None
    config.backend_port = 8001
    config.backend_host = "0.0.0.0"
    run = mocker.patch.object(reflex, "_run")

    result = click.testing.CliRunner().invoke(reflex.cli, ["run", *args])

    assert result.exit_code == 0, result.output
    run.assert_called_once_with(**expected, backend_host="0.0.0.0")


@pytest.mark.parametrize("fails", [False, True])
@pytest.mark.parametrize(
    ("command", "target"),
    [
        ("compile", "reflex.utils.prerequisites.get_compiled_app"),
        ("export", "reflex.utils.export.export"),
    ],
)
def test_one_shot_commands_freeze_the_heap_before_exit(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    target: str,
    fails: bool,
):
    """Commands that exit right after compiling spare the exit collections the app."""
    # export sets these; set and delete them so pytest restores their absence
    for name in (
        environment.REFLEX_COMPILE_CONTEXT.name,
        environment.REFLEX_SSR.name,
    ):
        monkeypatch.setenv(name, "unset")
        monkeypatch.delenv(name)
    mocker.patch("reflex.utils.prerequisites.needs_reinit", return_value=False)
    mocker.patch("reflex.utils.prerequisites.assert_in_reflex_dir")
    compiled = mocker.patch(target, side_effect=RuntimeError if fails else None)
    freeze = mocker.patch("reflex.reflex.gc.freeze")
    freeze.side_effect = lambda: compiled.assert_called_once()

    result = click.testing.CliRunner().invoke(reflex.cli, [command])

    assert result.exit_code == (1 if fails else 0), result.output
    assert type(result.exception) is (RuntimeError if fails else type(None))
    freeze.assert_called_once_with()


def test_cloud_commands_registered():
    """The hosting CLI commands import, resolve, and dispatch only on demand."""
    probe = """
import json
import sys

import click
from click.testing import CliRunner
from pytest_mock import MockerFixture
from reflex import reflex
from reflex.environment import environment

deploy_command = reflex.cli.commands["deploy"]
cloud_command = reflex.cli.commands["cloud"]
imported_before = {
    "deploy": "reflex_cli.v2.deploy" in sys.modules,
    "cloud": "reflex_cli.v2.deployments" in sys.modules,
}
unresolved_before = {
    "deploy": deploy_command._resolved_command is None,
    "cloud": cloud_command._resolved_command is None,
}

runner = CliRunner()
deploy_result = runner.invoke(reflex.cli, ["deploy", "--help"])
cloud_result = runner.invoke(reflex.cli, ["cloud", "--help"])

from reflex_cli.v2.deploy import deploy

print(json.dumps({
    "cloud_is_click": isinstance(cloud_command._resolved_command, click.Command),
    "cloud_help_matches": cloud_command.get_short_help_str()
    == cloud_command._resolved_command.get_short_help_str(),
    "cloud_result": cloud_result.exit_code,
    "deploy_help_matches": deploy_command.help == deploy.help,
    "deploy_is_real": deploy_command._resolved_command is deploy,
    "deploy_result": deploy_result.exit_code,
    "imported_before": imported_before,
    "lazy_commands": [
        isinstance(deploy_command, reflex._LazyCommand),
        isinstance(cloud_command, reflex._LazyCommand),
    ],
    "unresolved_before": unresolved_before,
}))
"""
    outcome = _run_cli_probe(probe)

    assert outcome == {
        "cloud_help_matches": True,
        "cloud_is_click": True,
        "cloud_result": 0,
        "deploy_help_matches": True,
        "deploy_is_real": True,
        "deploy_result": 0,
        "imported_before": {"cloud": False, "deploy": False},
        "lazy_commands": [True, True],
        "unresolved_before": {"cloud": True, "deploy": True},
    }


_COMPONENT_TEMPLATE_URL = "https://github.com/reflex-dev/component-template"


def test_component_command_is_hidden():
    """The removed component CLI keeps a shim that stays out of the listing."""
    assert reflex.cli.commands["component"].hidden

    result = click.testing.CliRunner().invoke(reflex.cli, ["--help"])

    assert result.exit_code == 0
    listed = [line.split()[0] for line in result.output.splitlines() if line.strip()]
    assert "component" not in listed


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["init"],
        ["build"],
        ["install", "reflex-example"],
        ["share", "--no-interactive"],
        ["--library-name", "reflex-example"],
    ],
)
def test_component_command_points_to_template(
    caplog: pytest.LogCaptureFixture, args: list[str]
):
    """Every removed component subcommand reports where the workflow moved.

    Args:
        caplog: The pytest log capture fixture.
        args: The arguments a user of the old workflow passes.
    """
    result = click.testing.CliRunner().invoke(reflex.cli.commands["component"], args)

    assert result.exit_code == 1
    assert _COMPONENT_TEMPLATE_URL in caplog.text
    assert "No such option" not in result.output
    assert "No such command" not in result.output


@pytest.mark.parametrize("args", [["--help"], ["init", "--help"]])
def test_component_help_points_to_template(
    monkeypatch: pytest.MonkeyPatch, args: list[str]
):
    """Asking the removed component CLI for help prints the pointer.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        args: The help invocation after ``reflex component``.
    """
    from reflex_base.utils import log

    # Registered so teardown restores the variable the CLI callback sets.
    monkeypatch.setenv(log._MANAGED_ENV_VAR, "true")
    try:
        result = click.testing.CliRunner().invoke(reflex.cli, ["component", *args])
    finally:
        log._reset()

    assert result.exit_code == 0, result.output
    assert _COMPONENT_TEMPLATE_URL in result.output


def test_component_command_dispatches_from_cli():
    """``reflex component init`` reaches the shim instead of a usage error."""
    completed = subprocess.run(
        [sys.executable, "-m", "reflex", "component", "init"],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        env={
            **os.environ,
            "REFLEX_CHECK_LATEST_VERSION": "false",
            "REFLEX_TELEMETRY_ENABLED": "false",
        },
    )

    assert completed.returncode == 1, completed.stderr
    assert _COMPONENT_TEMPLATE_URL in completed.stderr
    assert "No such command" not in completed.stderr


def test_lazy_command_delegates_click_introspection(monkeypatch: pytest.MonkeyPatch):
    """Click integrations inspecting a registered command see its real metadata."""

    @click.group()
    def implementation():
        pass

    @implementation.command()
    def build():
        pass

    monkeypatch.setattr(
        reflex,
        "import_module",
        lambda name: type("Commands", (), {"implementation": implementation}),
    )
    command = reflex._LazyCommand(
        "implementation",
        "commands:implementation",
        help="Test command.",
    )
    context = click.Context(command, info_name="implementation")

    help_text = command.get_help(context)
    params = command.get_params(context)

    assert "Commands:" in help_text
    assert "build" in help_text
    assert command._resolved_command is not None
    assert params == command._resolved_command.get_params(context)


def test_lazy_command_delegates_direct_invoke(monkeypatch: pytest.MonkeyPatch):
    """Calling Click's public invoke method executes the resolved callback."""
    called = False

    @click.command()
    def implementation():
        nonlocal called
        called = True

    monkeypatch.setattr(
        reflex,
        "import_module",
        lambda name: type("Commands", (), {"implementation": implementation}),
    )
    command = reflex._LazyCommand(
        "implementation",
        "commands:implementation",
        help="Test command.",
    )

    command.invoke(click.Context(command))

    assert called
    assert command._resolved_command is implementation


def test_lazy_command_delegates_direct_metadata(monkeypatch: pytest.MonkeyPatch):
    """Direct reads of Click's command metadata resolve to the implementation."""

    @click.group()
    @click.option("--value")
    def implementation(value: str | None):
        pass

    monkeypatch.setattr(
        reflex,
        "import_module",
        lambda name: type("Commands", (), {"implementation": implementation}),
    )
    command = reflex._LazyCommand(
        "implementation",
        "commands:implementation",
        help="Test command.",
    )

    assert command.no_args_is_help is implementation.no_args_is_help
    assert command.params == implementation.params
    assert command.callback is implementation.callback
    assert command._resolved_command is implementation


def test_lazy_hosting_command_reports_missing_package(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """An unavailable lazy hosting command keeps the install guidance."""

    def missing_import(name: str):
        raise ImportError(name)

    monkeypatch.setattr(reflex, "import_module", missing_import)
    command = reflex._LazyCommand(
        "deploy",
        "reflex_cli.v2.deploy:deploy",
        help="Deploy the app to the Reflex hosting service.",
        optional=True,
    )

    result = click.testing.CliRunner().invoke(
        command, ["--app-name", "demo", "--no-interactive"]
    )

    assert result.exit_code == 1
    assert "pip install reflex-hosting-cli" in caplog.text
    assert "No such option" not in result.output


def test_lazy_hosting_command_keeps_missing_package_help(
    monkeypatch: pytest.MonkeyPatch,
):
    """An unavailable hosting package retains its top-level help description."""
    monkeypatch.setattr(reflex, "find_spec", lambda name: None, raising=False)

    command = reflex._LazyCommand(
        "deploy",
        "reflex_cli.v2.deploy:deploy",
        help="Deploy the app to the Reflex hosting service.",
        optional=True,
    )

    assert command.help == "Requires the reflex-hosting-cli package."


def test_lazy_hosting_command_reports_incompatible_package(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """An outdated hosting module missing the command keeps the install guidance."""
    monkeypatch.setattr(reflex, "import_module", lambda name: object())
    command = reflex._LazyCommand(
        "deploy",
        "reflex_cli.v2.deploy:deploy",
        help="Deploy the app to the Reflex hosting service.",
        optional=True,
    )

    result = click.testing.CliRunner().invoke(command, ["--app-name", "demo"])

    assert result.exit_code == 1
    assert "pip install reflex-hosting-cli" in caplog.text
    assert not isinstance(result.exception, AttributeError)


def test_missing_command_reports_the_package(caplog: pytest.LogCaptureFixture):
    """Without the hosting CLI, the command says which package to install."""
    result = click.testing.CliRunner().invoke(reflex._missing_command("deploy"))

    assert result.exit_code == 1
    assert "is not installed" in caplog.text
    assert "pip install reflex-hosting-cli" in caplog.text


def test_missing_command_tolerates_flags(caplog: pytest.LogCaptureFixture):
    """The stand-in reports the missing package instead of a usage error.

    The real command's flags must not produce "No such option", which would hide
    the actual cause from the user.
    """
    result = click.testing.CliRunner().invoke(
        reflex._missing_command("deploy"), ["--app-name", "demo", "--no-interactive"]
    )

    assert result.exit_code == 1
    assert "pip install reflex-hosting-cli" in caplog.text
    assert "No such option" not in result.output


def test_dev_daemon_does_not_disable_backend_fallback(monkeypatch, mocker):
    """The daemon owns compilation only while its process remains alive."""
    import contextlib

    from reflex_base import constants
    from reflex_base.environment import environment

    from reflex.utils import build, compile_daemon, processes, telemetry

    monkeypatch.setenv("REFLEX_COMPILE_CACHE", "1")
    monkeypatch.delenv("REFLEX_SKIP_COMPILE", raising=False)
    compiled = mocker.patch.object(reflex, "_compile_app")
    mocker.patch.object(build, "setup_frontend")
    mocker.patch.object(telemetry, "send")
    mocker.patch("atexit.register")
    concurrent = mocker.patch.object(
        processes, "run_concurrently_context", return_value=contextlib.nullcontext()
    )
    daemon = mocker.patch.object(
        compile_daemon, "running", return_value=contextlib.nullcontext()
    )
    reflex._run_dev(constants.RunningMode.FRONTEND_ONLY, None, None, "localhost")
    compiled.assert_called_once()
    assert not environment.REFLEX_SKIP_COMPILE.get()
    # The run scope owns the daemon process; no concurrent task supervises it.
    daemon.assert_called_once_with(mocker.ANY, initial_compiled=True)
    assert all(
        getattr(command[0], "__module__", None) != compile_daemon.__name__
        for command in concurrent.call_args.args
    )


def test_init_records_version_check_after_frontend_setup(
    tmp_path, monkeypatch: pytest.MonkeyPatch
):
    """A new project's version-check timestamp survives web initialization."""
    events: list[str] = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("reflex.utils.exec.output_system_info", lambda: None)
    monkeypatch.setattr(
        "reflex.utils.prerequisites.validate_app_name", lambda name: name
    )
    monkeypatch.setattr(
        "reflex.utils.prerequisites.initialize_reflex_user_directory", lambda: None
    )
    monkeypatch.setattr(
        "reflex.utils.prerequisites.ensure_reflex_installation_id", lambda: None
    )
    monkeypatch.setattr(
        "reflex.utils.prerequisites.initialize_frontend_dependencies",
        lambda: events.append("frontend"),
    )
    monkeypatch.setattr(
        "reflex.utils.prerequisites.check_latest_package_version",
        lambda package: events.append("version"),
    )
    monkeypatch.setattr(
        "reflex.utils.templates.initialize_app", lambda app_name, template: "blank"
    )
    monkeypatch.setattr(
        "reflex.utils.frontend_skeleton.initialize_gitignore", lambda: None
    )
    monkeypatch.setattr(
        "reflex.utils.frontend_skeleton.initialize_requirements_txt", lambda: False
    )

    reflex._init("demo")

    assert events == ["frontend", "version"]


def test_minify_sync_and_validate_name_the_configured_file(
    temp_minify_json: Path,
    cli_runner: CliRunner,
    monkeypatch: pytest.MonkeyPatch,
    mocker: MockerFixture,
) -> None:
    """With ``REFLEX_MINIFY_CONFIG`` set, the commands name the file they use.

    Args:
        temp_minify_json: Temporary ``minify.json`` location.
        cli_runner: The click CLI runner.
        monkeypatch: The pytest monkeypatch fixture.
        mocker: The pytest-mock fixture.
    """
    from reflex.reflex import cli

    target = temp_minify_json / "deploy" / "names.json"
    target.parent.mkdir()
    monkeypatch.setenv(environment.REFLEX_MINIFY_CONFIG.name, str(target))
    install_config(include_state_root=True)
    info = mocker.spy(reflex.logger, "info")

    synced = cli_runner.invoke(cli, ["minify", "sync"])
    assert synced.exit_code == 0, synced.output
    validated = cli_runner.invoke(cli, ["minify", "validate"])
    assert validated.exit_code == 0, validated.output

    messages = [call.args[0] for call in info.call_args_list]
    assert f"Updated {target}:" in messages
    assert f"{target} is valid and up-to-date." in messages


def test_lookup_resolves_minified_path(temp_minify_json, cli_runner):
    """Test that lookup resolves a minified path to full state info."""
    from reflex.reflex import cli

    class AppState(State):
        pass

    class ChildState(AppState):
        pass

    install_config(
        states={
            get_state_full_path(AppState): "b",
            get_state_full_path(ChildState): "c",
        },
        include_state_root=True,
    )

    result = cli_runner.invoke(cli, ["minify", "lookup", "b.c"])

    assert result.exit_code == 0, result.output
    # A locally defined state takes a suffix when its name is already taken.
    assert result.output == (
        f"{__name__}.{AppState.__name__}\n{__name__}.{ChildState.__name__}\n"
    )


def test_lookup_accepts_full_wire_path(temp_minify_json, cli_runner):
    """A path copied verbatim from the frontend keeps the root state prefix."""
    from reflex.reflex import cli

    class WirePathState(State):
        pass

    install_config(
        states={get_state_full_path(WirePathState): "b"},
        include_state_root=True,
    )

    result = cli_runner.invoke(
        cli, ["minify", "lookup", "--json", f"{State.get_name()}.b"]
    )

    assert result.exit_code == 0, result.output
    output_data = json.loads(result.output)
    assert [info["class"] for info in output_data] == ["WirePathState"]


def test_lookup_accepts_both_root_prefix_spellings(temp_minify_json, cli_runner):
    """The root prefix resolves whether given minified or in full.

    Args:
        temp_minify_json: The temporary config fixture.
        cli_runner: The click CLI runner.
    """
    from reflex.reflex import cli

    class RootIdState(State):
        pass

    # "a" is the root's config id; the only real segment is RootIdState's "b".
    install_config(
        states={get_state_full_path(RootIdState): "b"},
        include_state_root=True,
    )

    for prefix in ("a", RegistrationContext.default_state_name(State)):
        result = cli_runner.invoke(cli, ["minify", "lookup", "--json", f"{prefix}.b"])
        assert result.exit_code == 0, f"{prefix}: {result.output}"
        assert [info["class"] for info in json.loads(result.output)] == [
            RootIdState.__name__
        ], f"{prefix}: {result.output}"


def test_lookup_fails_without_minify_json(
    temp_minify_json, cli_runner, monkeypatch: pytest.MonkeyPatch
):
    """Test that lookup fails gracefully when minify.json is missing."""
    from reflex.reflex import cli

    clear_config_cache()
    # Wide enough that the path, whose length varies, is not wrapped. A COLUMNS
    # set for the invocation would not do: a console created while COLUMNS was
    # set keeps that width.
    monkeypatch.setattr(
        log, "_console_stderr", Console(stderr=True, highlight=False, width=1000)
    )
    result = cli_runner.invoke(cli, ["minify", "lookup", "a.b"])

    assert result.exit_code == 1
    assert result.output == (
        f"{_get_minify_json_path()} does not exist. Use 'reflex minify init' to "
        "create it.\n"
    )


def test_lookup_reads_the_configured_minify_json(
    temp_minify_json: Path, cli_runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``REFLEX_MINIFY_CONFIG`` points the minify commands at another file."""
    from reflex.reflex import cli

    class ConfiguredPathState(State):
        pass

    install_config(
        states={get_state_full_path(ConfiguredPathState): "b"},
        include_state_root=True,
    )
    target = temp_minify_json / "deploy" / "names.json"
    target.parent.mkdir()
    (temp_minify_json / "minify.json").rename(target)
    monkeypatch.setenv(environment.REFLEX_MINIFY_CONFIG.name, str(target))
    clear_config_cache()

    result = cli_runner.invoke(cli, ["minify", "lookup", "--json", "b"])

    assert result.exit_code == 0, result.output
    assert [info["class"] for info in json.loads(result.output)] == [
        ConfiguredPathState.__name__
    ]


def test_lookup_fails_for_malformed_config(
    temp_minify_json: Path, cli_runner: CliRunner
) -> None:
    """Test that a malformed minify.json exits cleanly, not with a traceback."""
    from reflex.reflex import cli

    (temp_minify_json / "minify.json").write_text("{not json", encoding="utf-8")
    clear_config_cache()

    result = cli_runner.invoke(cli, ["minify", "lookup", "a.b"])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert _unwrapped(result.output) == (
        "Invalid JSON in minify.json: Expecting property name enclosed in double "
        "quotes: line 1 column 2 (char 1)"
    )


def test_lookup_fails_for_invalid_path(temp_minify_json, cli_runner):
    """Test that lookup fails for non-existent minified path."""
    from reflex.reflex import cli

    class InvalidPathState(State):
        pass

    install_config(
        states={get_state_full_path(InvalidPathState): "b"},
        include_state_root=True,
    )
    result = cli_runner.invoke(cli, ["minify", "lookup", "b.xyz"])

    assert result.exit_code == 1
    assert _unwrapped(result.output) == (
        "No state, event handler or var found for minified segment 'xyz' in path "
        "'b.xyz'"
    )


def test_lookup_resolves_event_handler(temp_minify_json, cli_runner):
    """The final segment of a copied event name is a handler id, not a state id."""
    from reflex.reflex import cli

    class HandlerLookupState(State):
        def increment(self):
            pass

    state_path = get_state_full_path(HandlerLookupState)
    install_config(
        states={state_path: "b"},
        events={state_path: {"increment": "cX"}},
        include_state_root=True,
    )

    result = cli_runner.invoke(
        cli, ["minify", "lookup", "--json", f"{State.get_name()}.b.cX"]
    )

    assert result.exit_code == 0, result.output
    output_data = json.loads(result.output)
    assert [entry["kind"] for entry in output_data] == ["state", "event"]
    assert {entry["module"] for entry in output_data} == {__name__}
    assert output_data[1]["class"] == "HandlerLookupState"
    assert output_data[1]["handler"] == "increment"
    assert output_data[1]["event_id"] == "cX"
    assert output_data[1]["full_path"] == f"{state_path}.increment"


def test_lookup_event_handler_text_output(temp_minify_json, cli_runner):
    """Text output names the handler after its owning state class."""
    from reflex.reflex import cli

    class HandlerTextState(State):
        def increment(self):
            pass

    state_path = get_state_full_path(HandlerTextState)
    install_config(
        states={state_path: "b"},
        events={state_path: {"increment": "a"}},
        include_state_root=True,
    )

    result = cli_runner.invoke(cli, ["minify", "lookup", "b.a"])

    assert result.exit_code == 0, result.output
    assert result.output == (
        f"{__name__}.HandlerTextState\n{__name__}.HandlerTextState.increment\n"
    )


def test_lookup_reports_ambiguous_final_segment(temp_minify_json, cli_runner):
    """A final segment that is both a substate id and a handler id yields both."""
    from reflex.reflex import cli

    class AmbiguousParentState(State):
        def increment(self):
            pass

    class AmbiguousChildState(AmbiguousParentState):
        pass

    parent_path = get_state_full_path(AmbiguousParentState)
    install_config(
        states={
            parent_path: "b",
            get_state_full_path(AmbiguousChildState): "a",
        },
        events={parent_path: {"increment": "a"}},
        include_state_root=True,
    )

    result = cli_runner.invoke(cli, ["minify", "lookup", "--json", "b.a"])

    assert result.exit_code == 0, result.output
    output_data = json.loads(result.output)
    assert [(entry["kind"], entry["class"]) for entry in output_data] == [
        ("state", "AmbiguousParentState"),
        ("state", "AmbiguousChildState"),
        ("event", "AmbiguousParentState"),
    ]

    text_result = cli_runner.invoke(cli, ["minify", "lookup", "b.a"])

    assert text_result.exit_code == 0, text_result.output
    assert _unwrapped(text_result.output) == (
        "Warning: Segment 'a' is the id of a state and of an event handler of "
        f"{__name__}.AmbiguousParentState; showing each. "
        f"{__name__}.AmbiguousParentState {__name__}.AmbiguousChildState "
        f"{__name__}.AmbiguousParentState.increment"
    )


@pytest.mark.parametrize("minified", [True, False])
def test_lookup_bare_root_segment(temp_minify_json, cli_runner, minified):
    """A lone root segment is the root state, not a prefix with nothing behind it.

    Args:
        temp_minify_json: The temporary config fixture.
        cli_runner: The click CLI runner.
        minified: Whether to look the root state up by its minified id.
    """
    from reflex.reflex import cli

    install_config(include_state_root=True)

    segment = "a" if minified else RegistrationContext.default_state_name(State)
    result = cli_runner.invoke(cli, ["minify", "lookup", "--json", segment])

    assert result.exit_code == 0, result.output
    assert [(entry["kind"], entry["class"]) for entry in json.loads(result.output)] == [
        ("state", "State")
    ]


def test_lookup_bare_root_segment_also_matches_root_handler(
    temp_minify_json, cli_runner
):
    """The root state id and a root handler id collide; both are reported."""
    from reflex.reflex import cli

    install_config(
        events={get_state_full_path(State): {"hydrate": "a"}},
        include_state_root=True,
    )

    result = cli_runner.invoke(cli, ["minify", "lookup", "--json", "a"])

    assert result.exit_code == 0, result.output
    assert [
        (entry["kind"], entry.get("handler")) for entry in json.loads(result.output)
    ] == [("state", None), ("event", "hydrate")]


def test_lookup_accepts_unminified_segments(temp_minify_json, cli_runner):
    """States and events minify independently, so either half may be unminified."""
    from reflex.reflex import cli

    class MixedModeState(State):
        def increment(self):
            pass

    state_path = get_state_full_path(MixedModeState)
    install_config(
        states={state_path: "b"},
        events={state_path: {"increment": "c"}},
        include_state_root=True,
    )
    default_name = RegistrationContext.default_state_name(MixedModeState)

    # Only events minified: the state keeps its default name on the wire.
    result = cli_runner.invoke(
        cli, ["minify", "lookup", "--json", f"{State.get_name()}.{default_name}.c"]
    )
    assert result.exit_code == 0, result.output
    assert [(e["kind"], e["class"]) for e in json.loads(result.output)] == [
        ("state", "MixedModeState"),
        ("event", "MixedModeState"),
    ]

    # Only states minified: the handler keeps its Python name.
    result = cli_runner.invoke(cli, ["minify", "lookup", "--json", "b.increment"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)[1]["handler"] == "increment"


def test_lookup_reports_configured_ids_for_unminified_segments(
    temp_minify_json, cli_runner
):
    """``state_id``/``event_id`` are the configured ids, not the segment typed."""
    from reflex.reflex import cli

    class ConfiguredIdState(State):
        def increment(self):
            pass

    class UnconfiguredIdState(ConfiguredIdState):
        def decrement(self):
            pass

    state_path = get_state_full_path(ConfiguredIdState)
    install_config(
        states={state_path: "b"},
        events={state_path: {"increment": "c"}},
        include_state_root=True,
    )
    default_name = RegistrationContext.default_state_name(ConfiguredIdState)

    result = cli_runner.invoke(
        cli, ["minify", "lookup", "--json", f"{default_name}.increment"]
    )

    assert result.exit_code == 0, result.output
    output_data = json.loads(result.output)
    assert [(e["kind"], e["minified"]) for e in output_data] == [
        ("state", default_name),
        ("event", "increment"),
    ]
    assert output_data[0]["state_id"] == "b"
    assert output_data[1]["event_id"] == "c"

    # A state and handler with no configured id report ``None``, not the name.
    child_name = RegistrationContext.default_state_name(UnconfiguredIdState)
    result = cli_runner.invoke(
        cli, ["minify", "lookup", "--json", f"b.{child_name}.decrement"]
    )

    assert result.exit_code == 0, result.output
    output_data = json.loads(result.output)
    assert output_data[1]["state_id"] is None
    assert output_data[2]["event_id"] is None


def test_lookup_handler_id_only_matches_final_segment(temp_minify_json, cli_runner):
    """A handler id in the middle of a path is an error, not a state."""
    from reflex.reflex import cli

    class MiddleHandlerState(State):
        def increment(self):
            pass

    state_path = get_state_full_path(MiddleHandlerState)
    install_config(
        states={state_path: "b"},
        events={state_path: {"increment": "c"}},
        include_state_root=True,
    )

    result = cli_runner.invoke(cli, ["minify", "lookup", "b.c.d"])

    assert result.exit_code == 1
    assert _unwrapped(result.output) == (
        "No state found for minified segment 'c' in path 'b.c.d'"
    )


def test_lookup_with_json_output(temp_minify_json, cli_runner):
    """Test that lookup with --json flag outputs valid JSON."""
    from reflex.reflex import cli

    class JsonTestState(State):
        pass

    install_config(
        states={get_state_full_path(JsonTestState): "b"},
        include_state_root=True,
    )

    result = cli_runner.invoke(cli, ["minify", "lookup", "--json", "b"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == [
        {
            "kind": "state",
            "minified": "b",
            "state_id": "b",
            "module": __name__,
            "class": "JsonTestState",
            "full_path": get_state_full_path(JsonTestState),
        }
    ]


@pytest.mark.parametrize("command", ["list", "lookup"])
def test_stdout_is_reserved_before_the_app_loads(
    command, temp_minify_json, monkeypatch, cli_runner
):
    """Reserving after the app loaded would be too late to help.

    Loading the app dry-runs a compile, which logs warnings and
    deprecations; those go to stdout unless it is claimed first.

    Args:
        command: The ``reflex minify`` subcommand under test.
        temp_minify_json: Temporary ``minify.json`` location.
        monkeypatch: The pytest monkeypatch fixture.
        cli_runner: Click runner with the app loader stubbed.
    """
    from reflex_base.utils import log

    from reflex.reflex import cli
    from reflex.utils import prerequisites

    monkeypatch.setattr(log, "_stdout_reserved", False)

    class JsonOutputState(State):
        pass

    install_config(
        states={get_state_full_path(JsonOutputState): "b"},
        include_state_root=True,
    )
    args = ["minify", command, "--json"]
    if command == "lookup":
        args.append("b")

    reserved_when_loading: list[bool] = []

    def _noisy_load(*a, **kw):
        reserved_when_loading.append(log.is_stdout_reserved())
        # Loading an app runs arbitrary module-level code; reserving only
        # covers Reflex's own logging, not a raw write like this one.
        print("noise from the app import")
        return mock.Mock()

    monkeypatch.setattr(prerequisites, "get_compiled_app", _noisy_load)

    result = cli_runner.invoke(cli, args)

    assert reserved_when_loading == [True]
    assert "noise from the app import" not in result.stdout
    json.loads(result.stdout)


@pytest.mark.parametrize("command", ["list", "lookup"])
def test_json_output_does_not_leak_the_stdout_reservation(
    command, temp_minify_json, cli_runner
):
    """The reservation is scoped to the command, not the process.

    A real CLI process exits, but in-process callers would otherwise leave
    every later log write pointed at stderr.

    Args:
        command: The ``reflex minify`` subcommand under test.
        temp_minify_json: Temporary ``minify.json`` location.
        cli_runner: Click runner with the app loader stubbed.
    """
    from reflex_base.utils import log

    from reflex.reflex import cli

    class ReservationState(State):
        pass

    install_config(
        states={get_state_full_path(ReservationState): "b"},
        include_state_root=True,
    )
    args = ["minify", command, "--json"]
    if command == "lookup":
        args.append("b")

    assert cli_runner.invoke(cli, args).exit_code == 0
    assert log.is_stdout_reserved() is False


def test_lookup_resolves_var_key(temp_minify_json, cli_runner):
    """A delta key appended to its state's name resolves to the var.

    The key may be copied minified, unminified with its field marker, or be
    the var's own name.
    """
    from reflex.reflex import cli

    class VarLookupState(State):
        count: int = 0

    state_path = get_state_full_path(VarLookupState)
    install_config(
        states={state_path: "b"},
        vars={state_path: {"count": "cN"}},
        include_state_root=True,
    )

    for segment in ("cN", "count_rx_state_", "count"):
        result = cli_runner.invoke(cli, ["minify", "lookup", "--json", f"b.{segment}"])
        assert result.exit_code == 0, result.output
        output_data = json.loads(result.output)
        assert [entry["kind"] for entry in output_data] == ["state", "var"]
        assert output_data[1]["class"] == "VarLookupState"
        assert output_data[1]["var"] == "count"
        assert output_data[1]["var_id"] == "cN"
        assert output_data[1]["full_path"] == f"{state_path}.count"

    text = cli_runner.invoke(cli, ["minify", "lookup", "b.cN"])
    assert text.exit_code == 0, text.output
    assert text.output == (
        f"{__name__}.VarLookupState\n{__name__}.VarLookupState.count\n"
    )


def test_list_reports_var_ids(temp_minify_json, cli_runner):
    """The state tree shows each var with the id it is minified to."""
    from reflex.reflex import cli

    class VarListState(State):
        count: int = 0
        label: str = ""

    state_path = get_state_full_path(VarListState)
    install_config(
        states={state_path: "b"},
        vars={state_path: {"count": "c"}},
        include_state_root=True,
    )

    result = cli_runner.invoke(cli, ["minify", "list", "--json"])
    assert result.exit_code == 0, result.output
    tree = json.loads(result.output)
    node = next(s for s in tree["substates"] if s["full_path"] == state_path)
    assert node["vars"] == [
        {"name": "count", "var_id": "c"},
        {"name": "label", "var_id": None},
    ]

    text = cli_runner.invoke(cli, ["minify", "list"])
    assert text.exit_code == 0, text.output
    # The states of other test modules share the tree, so compare this state's
    # rows past the two columns its siblings decide.
    rows = [line[8:] for line in text.output.splitlines()]
    start = rows.index('VarListState -> "b"')
    assert rows[start : start + 6] == [
        'VarListState -> "b"',
        "|-- Event Handlers:",
        "|   `-- setvar",
        "`-- Vars:",
        '    |-- count -> "c"',
        "    `-- label",
    ]


def test_minify_help_shows_no_docstring_sections(cli_runner):
    """The group's help is its summary, not its Google-style docstring."""
    from reflex.reflex import cli

    result = cli_runner.invoke(cli, ["minify", "--help"])

    assert result.exit_code == 0, result.output
    assert result.output == dedent("""\
        Usage: cli minify [OPTIONS] COMMAND [ARGS]...

          Manage state, event and var name minification.

        Options:
          --help  Show this message and exit.

        Commands:
          init      Initialize minify.json with IDs for all states, events and vars.
          list      Print the state tree with IDs and minified names.
          lookup    Lookup a state, event handler or var by its minified path...
          sync      Synchronize minify.json with the current codebase.
          validate  Validate minify.json against the current codebase.
        """)


def test_minify_sync_repairs_ambiguous_state_ids(temp_minify_json, cli_runner):
    """``validate`` flags an id the loader now rejects; ``sync`` reassigns it."""
    from reflex.minify import (
        _load_minify_config_uncached,
        generate_minify_config,
        save_minify_config,
    )
    from reflex.reflex import cli

    class RepairedState(State):
        pass

    path = get_state_full_path(RepairedState)
    # Every other state has an entry, so validate reports nothing else.
    config = generate_minify_config()
    config["states"][path]["id"] = "_"
    save_minify_config(config)
    clear_config_cache()

    validated = cli_runner.invoke(cli, ["minify", "validate"])
    assert validated.exit_code == 1
    assert _unwrapped(validated.output) == (
        f"Errors found: - state '{path}' has id '_'; a state id may not start or "
        "end with '_' or contain '__', which would make two state paths read the "
        "same once dots become '__'. Run 'reflex minify sync' to reassign it."
    )

    synced = cli_runner.invoke(cli, ["minify", "sync"])
    assert synced.exit_code == 0, synced.output
    config = _load_minify_config_uncached()
    assert config is not None
    assert config["states"][path]["id"] != "_"


def test_lookup_shows_every_handler_sharing_an_id(temp_minify_json, cli_runner):
    """An id two handlers share resolves to both, with a warning, not the first."""
    from reflex.reflex import cli

    class SharedIdState(State):
        def first(self):
            pass

        def second(self):
            pass

    state_path = get_state_full_path(SharedIdState)
    install_config(
        states={state_path: "b"},
        events={state_path: {"first": "x", "second": "x"}},
        include_state_root=True,
    )

    result = cli_runner.invoke(cli, ["minify", "lookup", "--json", "b.x"])
    assert result.exit_code == 0, result.output
    handlers = [e["handler"] for e in json.loads(result.output) if e["kind"] == "event"]
    assert handlers == ["first", "second"]

    text = cli_runner.invoke(cli, ["minify", "lookup", "b.x"])
    assert text.exit_code == 0, text.output
    assert _unwrapped(text.output) == (
        f"Warning: first, second of {__name__}.SharedIdState share the id 'x', so "
        "all but one are unreachable. Run 'reflex minify sync' to reassign them. "
        f"{__name__}.SharedIdState {__name__}.SharedIdState.first "
        f"{__name__}.SharedIdState.second"
    )


def test_lookup_ignores_deleted_handlers_holding_an_id(temp_minify_json, cli_runner):
    """``sync`` keeps a deleted handler's id reserved; lookup must not report it."""
    from reflex.reflex import cli

    class DeletedIdState(State):
        def live(self):
            pass

    state_path = get_state_full_path(DeletedIdState)
    install_config(
        states={state_path: "b"},
        events={state_path: {"live": "x", "gone": "x", "also_gone": "y"}},
        include_state_root=True,
    )

    result = cli_runner.invoke(cli, ["minify", "lookup", "--json", "b.x"])
    assert result.exit_code == 0, result.output
    handlers = [e["handler"] for e in json.loads(result.output) if e["kind"] == "event"]
    assert handlers == ["live"]

    assert cli_runner.invoke(cli, ["minify", "lookup", "b.y"]).exit_code == 1


def test_lookup_warns_about_an_id_reserved_for_a_deleted_handler(
    temp_minify_json, cli_runner
):
    """A segment matching a live handler by name notes the deleted id holder."""
    from reflex.reflex import cli

    class ReservedIdState(State):
        def a(self):
            pass

    state_path = get_state_full_path(ReservedIdState)
    install_config(
        states={state_path: "b"},
        events={state_path: {"old": "a", "a": "c"}},
        include_state_root=True,
    )

    result = cli_runner.invoke(cli, ["minify", "lookup", "b.a"])
    assert result.exit_code == 0, result.output
    assert _unwrapped(result.output) == (
        "Warning: 'a' is also the id minify.json keeps reserved for deleted old "
        f"of {__name__}.ReservedIdState, which an older frontend may still send. "
        f"{__name__}.ReservedIdState {__name__}.ReservedIdState.a"
    )


def test_lookup_shows_both_readings_of_a_name_another_handler_holds_as_id(
    temp_minify_json, cli_runner
):
    """A segment naming one member and holding another's id resolves to both."""
    from reflex.reflex import cli

    class NameIdState(State):
        count: int = 0
        total: int = 0

        def foo(self):
            pass

        def bar(self):
            pass

        def own(self):
            pass

    state_path = get_state_full_path(NameIdState)
    install_config(
        states={state_path: "b"},
        events={state_path: {"foo": "a", "bar": "foo", "own": "own"}},
        vars={state_path: {"count": "a", "total": "count"}},
        include_state_root=True,
    )

    result = cli_runner.invoke(cli, ["minify", "lookup", "--json", "b.foo"])
    assert result.exit_code == 0, result.output
    assert [
        (e["handler"], e["event_id"])
        for e in json.loads(result.output)
        if e["kind"] == "event"
    ] == [("bar", "foo"), ("foo", "a")]

    text = cli_runner.invoke(cli, ["minify", "lookup", "b.foo"])
    assert text.exit_code == 0, text.output
    assert _unwrapped(text.output) == (
        f"Warning: Segment 'foo' is the id of bar of {__name__}.NameIdState with "
        "REFLEX_MINIFY_EVENTS on, but names foo with it off; showing both. "
        f"{__name__}.NameIdState {__name__}.NameIdState.bar "
        f"{__name__}.NameIdState.foo"
    )

    result = cli_runner.invoke(cli, ["minify", "lookup", "--json", "b.count"])
    assert result.exit_code == 0, result.output
    assert [
        (e["var"], e["var_id"]) for e in json.loads(result.output) if e["kind"] == "var"
    ] == [("total", "count"), ("count", "a")]

    text = cli_runner.invoke(cli, ["minify", "lookup", "b.count"])
    assert text.exit_code == 0, text.output
    assert _unwrapped(text.output) == (
        f"Warning: Segment 'count' is the id of total of {__name__}.NameIdState "
        "with REFLEX_MINIFY_VARS on, but names count with it off; showing both. "
        f"{__name__}.NameIdState {__name__}.NameIdState.total "
        f"{__name__}.NameIdState.count"
    )

    # A handler holding its own name as id is a single reading.
    result = cli_runner.invoke(cli, ["minify", "lookup", "--json", "b.own"])
    assert result.exit_code == 0, result.output
    assert [e.get("handler") for e in json.loads(result.output)] == [None, "own"]


@pytest.fixture
def init_in_reflex_dir(tmp_path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Run `_init` from a directory named `reflex` with the setup steps stubbed.

    Args:
        tmp_path: Pytest temporary directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        The app names passed to `initialize_app`.
    """
    initialized: list[str] = []
    app_dir = tmp_path / "reflex"
    app_dir.mkdir()
    monkeypatch.chdir(app_dir)
    for target in (
        "reflex.utils.exec.output_system_info",
        "reflex.utils.prerequisites.initialize_reflex_user_directory",
        "reflex.utils.prerequisites.ensure_reflex_installation_id",
        "reflex.utils.prerequisites.initialize_frontend_dependencies",
        "reflex.utils.frontend_skeleton.initialize_gitignore",
        "reflex.utils.frontend_skeleton.initialize_agents_md",
    ):
        monkeypatch.setattr(target, lambda: None)
    monkeypatch.setattr(
        "reflex.utils.prerequisites.check_latest_package_version", lambda package: None
    )
    monkeypatch.setattr(
        "reflex.utils.templates.initialize_app",
        lambda app_name, template: initialized.append(app_name),
    )
    monkeypatch.setattr(
        "reflex.utils.frontend_skeleton.initialize_requirements_txt", lambda: False
    )
    return initialized


def test_init_existing_app_in_reflex_dir(
    init_in_reflex_dir: list[str], monkeypatch: pytest.MonkeyPatch
):
    """Reinitializing an existing app validates its app_name, not its directory."""
    constants.Config.FILE.write_text("")
    pathlib.Path("fooapp").mkdir()
    monkeypatch.setattr(
        reflex, "get_config", lambda: SimpleNamespace(app_name="fooapp")
    )

    result = click.testing.CliRunner().invoke(reflex.init, [])

    assert result.exit_code == 0
    assert init_in_reflex_dir == ["fooapp"]


def test_init_new_app_in_reflex_dir(init_in_reflex_dir: list[str]):
    """A new app still cannot be created in a directory named reflex."""
    result = click.testing.CliRunner().invoke(reflex.init, [])

    assert result.exit_code == 1
    assert init_in_reflex_dir == []


@pytest.mark.parametrize("existing", ["directory", "broken symlink"])
def test_init_refuses_an_existing_app_path(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    existing: str,
):
    """A path named after a new app stops init before it writes anything."""
    monkeypatch.chdir(tmp_path)
    if existing == "directory":
        (tmp_path / "shop").mkdir()
        (tmp_path / "shop" / "models.py").write_text("x = 1")
    else:
        try:
            (tmp_path / "shop").symlink_to(tmp_path / "missing")
        except OSError:
            pytest.skip("symlinks are not available")
    monkeypatch.setattr("reflex.utils.exec.output_system_info", lambda: None)
    setup: list[str] = []
    for target in (
        "reflex.utils.prerequisites.initialize_reflex_user_directory",
        "reflex.utils.prerequisites.ensure_reflex_installation_id",
        "reflex.utils.prerequisites.initialize_frontend_dependencies",
    ):
        monkeypatch.setattr(target, lambda target=target: setup.append(target))

    result = click.testing.CliRunner().invoke(reflex.init, ["--name", "shop"])

    assert result.exit_code == 1
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == [
        (
            "Cannot initialize shop: shop already exists in this directory. Move it "
            "aside, or pass --name to choose another app name."
        )
    ]
    assert setup == []
    assert [p.name for p in tmp_path.iterdir()] == ["shop"]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_frontend_preflight_failure_cleans_process(tmp_path):
    ready = tmp_path / "frontend.pid"
    driver = tmp_path / "driver.py"
    driver.write_text(
        """import subprocess, sys, types
from reflex.utils import build, exec as exec_mod, telemetry

def frontend(*args):
    p = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(60)"])
    exec_mod.frontend_process = p
    with open(PIDS, "w") as handshake:
        handshake.write(str(p.pid))
    sys.stderr.write("x" * 131072)
    raise SystemExit(3)

exec_mod.run_frontend = frontend
exec_mod.run_backend = lambda *args: None
telemetry.send = lambda *args, **kwargs: None
build.setup_frontend = lambda *args, **kwargs: None
import reflex.reflex as rx
rx._compile_app = lambda: None
rx.get_config = lambda: types.SimpleNamespace(
    _set_persistent=lambda **kwargs: None,
    loglevel=types.SimpleNamespace(subprocess_level=lambda: None),
)
from reflex_base import constants
rx._run_dev(constants.RunningMode.FULLSTACK, 3000, 8000, "127.0.0.1")
""".replace("PIDS", repr(str(ready)))
    )
    launcher = subprocess.Popen(
        [sys.executable, str(driver)],
        cwd=tmp_path,
        start_new_session=True,
        stderr=subprocess.PIPE,
    )
    child = None
    try:
        _, stderr = launcher.communicate(timeout=DEFAULT_TIMEOUT)
        assert ready.exists(), (
            "frontend did not start: " + stderr.decode(errors="replace")[-1000:]
        )
        child = int(ready.read_text())
        assert launcher.returncode == 3, stderr.decode(errors="replace")[-1000:]
        with contextlib.suppress(psutil.NoSuchProcess):
            assert psutil.Process(child).status() in (
                psutil.STATUS_ZOMBIE,
                psutil.STATUS_DEAD,
            )
    finally:
        if launcher.poll() is None:
            os.killpg(launcher.pid, signal.SIGKILL)
            launcher.communicate(timeout=DEFAULT_TIMEOUT)
        if child is not None:
            with contextlib.suppress(ProcessLookupError):
                os.kill(child, signal.SIGKILL)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_late_frontend_start_stops_after_backend_returns(tmp_path):
    """A frontend started after backend teardown must exit without hanging."""
    pids = tmp_path / "frontend.pid"
    driver = tmp_path / "driver.py"
    driver.write_text(
        """import subprocess, sys, time, types
from pathlib import Path
from reflex.utils import build, exec as exec_mod, processes, telemetry

original_new_process = processes.new_process
def record_process(*args, **kwargs):
    deadline = time.monotonic() + 5
    while not exec_mod._frontend_shutting_down and time.monotonic() < deadline:
        time.sleep(0.01)
    assert exec_mod._frontend_shutting_down
    p = original_new_process(*args, **kwargs)
    with open(PIDS, "w") as handshake:
        handshake.write(str(p.pid))
    return p
processes.new_process = record_process
exec_mod.get_web_dir = lambda: Path.cwd()
exec_mod.get_package_json_and_hash = lambda *args: ({}, "unchanged")
exec_mod.frontend_env = lambda *args: {}
exec_mod.path_ops.get_node_bin_path = lambda: None

def frontend(*args):
    exec_mod.run_process_and_launch_url(
        [sys.executable, "-c", "import time;time.sleep(60)"], True
    )

def backend(*args):
    return None

exec_mod.run_frontend = frontend
exec_mod.run_backend = backend
telemetry.send = lambda *args, **kwargs: None
build.setup_frontend = lambda *args, **kwargs: None
import reflex.reflex as rx
rx._compile_app = lambda: None
rx.get_config = lambda: types.SimpleNamespace(
    _set_persistent=lambda **kwargs: None,
    loglevel=types.SimpleNamespace(subprocess_level=lambda: None),
)
from reflex_base import constants
rx._run_dev(constants.RunningMode.FULLSTACK, 3000, 8000, "127.0.0.1")
""".replace("PIDS", repr(str(pids)))
    )
    launcher = subprocess.Popen(
        [sys.executable, str(driver)],
        cwd=tmp_path,
        start_new_session=True,
        stderr=subprocess.PIPE,
    )
    child = None
    try:
        try:
            launcher.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pytest.fail("late frontend trapped the run after backend returned")
        assert launcher.returncode == 0
        assert pids.exists(), "late frontend never launched"
        child = int(pids.read_text().strip())
        with contextlib.suppress(psutil.NoSuchProcess):
            assert psutil.Process(child).status() in (
                psutil.STATUS_ZOMBIE,
                psutil.STATUS_DEAD,
            )
    finally:
        if launcher.poll() is None:
            os.killpg(launcher.pid, signal.SIGKILL)
            launcher.wait(timeout=DEFAULT_TIMEOUT)
        if child is not None:
            with contextlib.suppress(ProcessLookupError):
                os.kill(child, signal.SIGKILL)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_fullstack_backend_exit_stops_frontend(tmp_path):
    """Frontend must not trap the run after a normal backend return."""
    pids = tmp_path / "frontend.pid"
    driver = tmp_path / "driver.py"
    driver.write_text(
        """import subprocess, sys, time, types
from pathlib import Path
from reflex.utils import build, exec as exec_mod, processes, telemetry

exec_mod.get_web_dir = lambda: Path.cwd()
exec_mod.get_package_json_and_hash = lambda *args: ({}, "unchanged")
exec_mod.frontend_env = lambda *args: {}
exec_mod.path_ops.get_node_bin_path = lambda: None
original_new_process = processes.new_process
def record_process(*args, **kwargs):
    p = original_new_process(*args, **kwargs)
    with open(PIDS, "w") as handshake:
        handshake.write(str(p.pid))
    return p
processes.new_process = record_process
exec_mod.run_frontend = lambda *args: exec_mod.run_process_and_launch_url(
    [sys.executable, "-c", "import time;time.sleep(60)"], True
)
def backend(*args):
    from pathlib import Path
    deadline = time.monotonic() + 5
    while not Path(PIDS).exists() and time.monotonic() < deadline:
        time.sleep(0.01)
exec_mod.run_backend = backend
telemetry.send = lambda *args, **kwargs: None
build.setup_frontend = lambda *args, **kwargs: None
import reflex.reflex as rx
rx._compile_app = lambda: None
rx.get_config = lambda: types.SimpleNamespace(
    _set_persistent=lambda **kwargs: None,
    loglevel=types.SimpleNamespace(subprocess_level=lambda: None),
)
from reflex_base import constants
rx._run_dev(constants.RunningMode.FULLSTACK, 3000, 8000, "127.0.0.1")
""".replace("PIDS", repr(str(pids)))
    )
    launcher = subprocess.Popen(
        [sys.executable, str(driver)],
        cwd=tmp_path,
        start_new_session=True,
        stderr=subprocess.PIPE,
    )
    child = None
    try:
        # The launcher may finish before the parent gets scheduled to observe it.
        _, stderr = launcher.communicate(timeout=DEFAULT_TIMEOUT)
        assert pids.exists(), (
            "frontend did not start: " + stderr.decode(errors="replace")[-1000:]
        )
        child = int(pids.read_text().strip())
        assert launcher.returncode == 0, stderr.decode(errors="replace")[-1000:]
        with contextlib.suppress(psutil.NoSuchProcess):
            assert psutil.Process(child).status() in (
                psutil.STATUS_ZOMBIE,
                psutil.STATUS_DEAD,
            )
    finally:
        if launcher.poll() is None:
            os.killpg(launcher.pid, signal.SIGKILL)
            launcher.communicate(timeout=DEFAULT_TIMEOUT)
        if child is not None:
            with contextlib.suppress(ProcessLookupError):
                os.kill(child, signal.SIGKILL)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX process groups")
@pytest.mark.parametrize("mode", ["frontend", "fullstack"])
def test_sigkill_run_group_stops_frontend(tmp_path, mode):
    """A hard kill of the CLI job group must not leave frontend workers alive."""
    pids = tmp_path / "children"
    driver = tmp_path / "driver.py"
    driver.write_text(
        """import subprocess, sys, time, types
from pathlib import Path
from reflex.utils import build, exec as exec_mod, processes, telemetry

code = "import subprocess,sys,time\\n" + \
    "p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])\\n" + \
    "print(p.pid,flush=True);time.sleep(60)\\n"
exec_mod.get_web_dir=lambda:Path.cwd()
exec_mod.get_package_json_and_hash=lambda *args:({}, "unchanged")
exec_mod.frontend_env=lambda *args:{}
exec_mod.path_ops.get_node_bin_path=lambda:None
original_new_process=processes.new_process
def record_process(*args,**kwargs):
    p=original_new_process(*args,**kwargs)
    with open(PIDS,"w") as handshake:
        handshake.write(str(p.pid))
    return p
processes.new_process=record_process
exec_mod.run_frontend=lambda *args:exec_mod.run_process_and_launch_url(
    [sys.executable,"-c",code],True
)
exec_mod.run_backend=lambda *args: time.sleep(60)
telemetry.send=lambda *a,**k:None
build.setup_frontend=lambda *a,**k:None
import reflex.reflex as rx
rx._compile_app=lambda:None
rx.get_config=lambda:types.SimpleNamespace(_set_persistent=lambda **k:None,
    loglevel=types.SimpleNamespace(subprocess_level=lambda:None))
from reflex_base import constants
rx._run_dev(MODE,3000,PORT,"127.0.0.1")
"""
        .replace("PIDS", repr(str(pids)))
        .replace(
            "MODE",
            "constants.RunningMode.FRONTEND_ONLY"
            if mode == "frontend"
            else "constants.RunningMode.FULLSTACK",
        )
        .replace("PORT", "None" if mode == "frontend" else "8000")
    )
    launcher = subprocess.Popen(
        [sys.executable, str(driver)],
        cwd=tmp_path,
        start_new_session=True,
        stderr=subprocess.PIPE,
        text=True,
    )
    child = grandchild = None
    try:
        deadline = time.monotonic() + DEFAULT_TIMEOUT
        while time.monotonic() < deadline:
            if launcher.poll() is not None:
                pytest.fail(f"launcher exited early: {launcher.returncode}")
            if pids.exists():
                parts = pids.read_text().split()
                if len(parts) == 1:
                    child = int(parts[0])
                    children = psutil.Process(child).children()
                    if children:
                        grandchild = children[0].pid
                        break
            time.sleep(0.01)
        assert child is not None
        assert grandchild is not None
        assert os.getpgid(child) == launcher.pid
        os.killpg(launcher.pid, signal.SIGKILL)
        launcher.wait(timeout=DEFAULT_TIMEOUT)
        for pid in (child, grandchild):
            deadline = time.monotonic() + DEFAULT_TIMEOUT
            while time.monotonic() < deadline:
                try:
                    if psutil.Process(pid).status() in (
                        psutil.STATUS_ZOMBIE,
                        psutil.STATUS_DEAD,
                    ):
                        break
                except psutil.NoSuchProcess:
                    break
                time.sleep(0.05)
            else:
                pytest.fail(f"frontend descendant {pid} survived SIGKILL")
    finally:
        if launcher.poll() is None:
            os.killpg(launcher.pid, signal.SIGKILL)
            launcher.wait(timeout=DEFAULT_TIMEOUT)
        if child is not None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(child, signal.SIGKILL)
        for pid in (child, grandchild):
            if pid is not None:
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGKILL)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.parametrize("mode", ["frontend", "fullstack"])
@pytest.mark.parametrize("sig", ["SIGTERM", "SIGINT"])
@pytest.mark.parametrize("forwards", [True, False], ids=["forwarding", "orphaning"])
def test_no_tty_run_stops_frontend(tmp_path, mode, sig, forwards):
    """Headless runs stop the frontend on SIGTERM or SIGINT.

    The frontend stand-in either passes SIGTERM on to its own child, as bun
    does, or exits without it, as ``npm run`` does; the child must stop either way.
    """
    pids = tmp_path / "children"
    driver = tmp_path / "driver.py"
    driver.write_text(
        """import signal, subprocess, sys, time, types
from reflex.utils import build, exec as exec_mod, telemetry

def frontend(*args):
    code = "import signal,subprocess,sys,time\\n" + \
        "p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])\\n" + \
        ("signal.signal(signal.SIGTERM, lambda *a: (p.terminate(), sys.exit(0)))\\n" if FORWARDS else "") + \
        "print(p.pid,flush=True);time.sleep(60)\\n"
    p = subprocess.Popen([sys.executable,"-c",code],stdout=subprocess.PIPE,text=True)
    grandchild = int(p.stdout.readline())
    exec_mod.frontend_process = p
    with open(PIDS,"w") as handshake:
        handshake.write(f"{p.pid} {grandchild}")
    p.wait()

def backend(*args):
    def stop(sig,frame): raise SystemExit(0)
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    while True: time.sleep(1)

exec_mod.run_frontend=frontend
exec_mod.run_backend=backend
telemetry.send=lambda *a,**k:None
build.setup_frontend=lambda *a,**k:None
import reflex.reflex as rx
rx._compile_app=lambda:None
rx.get_config=lambda:types.SimpleNamespace(_set_persistent=lambda **k:None,
    loglevel=types.SimpleNamespace(subprocess_level=lambda:None))
from reflex_base import constants
rx._run_dev(MODE,3000,PORT,"127.0.0.1")
"""
        .replace("PIDS", repr(str(pids)))
        .replace("FORWARDS", repr(forwards))
        .replace(
            "MODE",
            "constants.RunningMode.FRONTEND_ONLY"
            if mode == "frontend"
            else "constants.RunningMode.FULLSTACK",
        )
        .replace("PORT", "None" if mode == "frontend" else "8000")
    )
    launcher = subprocess.Popen(
        [sys.executable, str(driver)],
        cwd=tmp_path,
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    child = grandchild = None
    try:
        deadline = time.monotonic() + DEFAULT_TIMEOUT
        while time.monotonic() < deadline:
            if launcher.poll() is not None:
                pytest.fail(f"launcher exited early: {launcher.returncode}")
            if pids.exists():
                parts = pids.read_text().split()
                if len(parts) == 2:
                    child, grandchild = map(int, parts)
                    break
            time.sleep(0.01)
        assert child is not None, "frontend did not start"
        assert grandchild is not None, "frontend grandchild did not start"
        started = time.monotonic()
        os.kill(launcher.pid, getattr(signal, sig))
        try:
            returncode = launcher.wait(timeout=DEFAULT_TIMEOUT)
        except subprocess.TimeoutExpired:
            pytest.fail("no-TTY launcher hung after signal")
        # Stopping the tree takes one SIGTERM round, well below the kill timeout.
        assert time.monotonic() - started < 4
        if sig == "SIGINT":
            assert returncode in (0, -signal.SIGINT)
        else:
            assert returncode == 0
        for pid in (child, grandchild):
            deadline = time.monotonic() + DEFAULT_TIMEOUT
            while time.monotonic() < deadline:
                try:
                    if psutil.Process(pid).status() in (
                        psutil.STATUS_ZOMBIE,
                        psutil.STATUS_DEAD,
                    ):
                        break
                except psutil.NoSuchProcess:
                    break
                time.sleep(0.05)
            else:
                pytest.fail(f"frontend descendant {pid} survived signal")
    finally:
        if launcher.poll() is None:
            os.killpg(launcher.pid, signal.SIGKILL)
            launcher.wait(timeout=DEFAULT_TIMEOUT)
        if child is not None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(child, signal.SIGKILL)
        for pid in (child, grandchild):
            if pid is not None:
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGKILL)


_STUCK_CLEANUP_SCRIPT = """
import os, signal, subprocess, sys, threading, time

from reflex import reflex

with reflex._shutdown_signals() as begin_cleanup:
    try:
        served = threading.Event()
        if os.environ.get("SERVER_HANDLERS"):
            # Like granian: its own handlers while serving, never restored.
            for sig in (signal.SIGINT, signal.SIGTERM):
                signal.signal(sig, lambda *_: served.set())
        print("ready", flush=True)
        while not served.is_set():
            time.sleep(0.05)
    finally:
        begin_cleanup()
        # A cleanup that never ends, like a frontend pipe held open forever.
        helper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        print(helper.pid, flush=True)
        while True:
            time.sleep(1)
"""


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM])
@pytest.mark.parametrize("server_handlers", [False, True], ids=["own", "server"])
def test_shutdown_signals_force_exit_on_a_later_repeat(tmp_path, sig, server_handlers):
    """A repeat right after the first signal is ignored; a later one forces the exit.

    A backend server that installed its own handlers and never restored them,
    as granian does, cannot swallow the later repeat.
    """
    script = tmp_path / "stuck.py"
    script.write_text(_STUCK_CLEANUP_SCRIPT)
    proc = subprocess.Popen(
        [sys.executable, str(script)],
        stdout=subprocess.PIPE,
        bufsize=0,
        env={**os.environ, "SERVER_HANDLERS": "1" if server_handlers else ""},
    )
    helper = None
    try:
        assert _read_line(proc) == "ready\n"
        proc.send_signal(sig)
        helper = int(_read_line(proc))
        # The same Ctrl-C delivered twice under --json: not a request to force.
        proc.send_signal(sig)
        time.sleep(0.3)
        assert proc.poll() is None
        time.sleep(reflex._REPEAT_IGNORE_SECONDS)
        proc.send_signal(sig)
        assert proc.wait(timeout=DEFAULT_TIMEOUT) == 128 + sig
        _assert_gone(helper, "the forced exit left the cleanup's child running")
    finally:
        proc.kill()
        proc.wait()
        if helper is not None:
            with contextlib.suppress(ProcessLookupError):
                os.kill(helper, signal.SIGKILL)


# ``_run_prod`` around a backend that behaves like granian: its own handlers
# while it serves, never restored, then a shutdown that waits on a worker.
_STUCK_PROD_SHUTDOWN_SCRIPT = """
import signal, subprocess, sys, threading, time
from unittest import mock

from reflex_base import constants

from reflex import reflex
from reflex.utils import exec, telemetry


def run_backend_prod(host, port, loglevel, mount_frontend, on_shutdown=None):
    served = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: served.set())
    print("ready", flush=True)
    while not served.is_set():
        time.sleep(0.05)
    if on_shutdown is not None:
        on_shutdown()
    # A worker whose lifespan cleanup never ends.
    worker = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    print(worker.pid, flush=True)
    worker.wait()


with (
    mock.patch.object(reflex, "get_config"),
    mock.patch.object(reflex, "_skip_compile"),
    mock.patch.object(telemetry, "_process_event"),
    mock.patch.object(exec, "notify_app_running"),
    mock.patch.object(exec, "notify_frontend"),
    mock.patch.object(exec, "run_backend_prod", run_backend_prod),
):
    reflex._run_prod(constants.RunningMode.BACKEND_ONLY, 8000, "127.0.0.1")
"""


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM])
def test_run_prod_force_exits_on_a_later_repeat(tmp_path, sig):
    """A later repeat forces the exit while the prod backend's shutdown is stuck.

    The backend serves under its own handlers, so the first signal is its
    graceful stop; from the start of that shutdown a repeat right after is
    ignored and a later one kills the workers and exits.
    """
    script = tmp_path / "stuck_prod.py"
    script.write_text(_STUCK_PROD_SHUTDOWN_SCRIPT)
    proc = subprocess.Popen(
        [sys.executable, str(script)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
        env={**os.environ, environment.REFLEX_USE_GRANIAN.name: "true"},
    )
    worker = None
    try:
        assert _read_line(proc) == "ready\n"
        proc.send_signal(sig)
        worker = int(_read_line(proc))
        proc.send_signal(sig)
        time.sleep(0.3)
        assert proc.poll() is None
        time.sleep(reflex._REPEAT_IGNORE_SECONDS)
        proc.send_signal(sig)
        assert proc.wait(timeout=DEFAULT_TIMEOUT) == 128 + sig
        assert proc.stderr is not None
        assert proc.stderr.read() == b"Forced exit: the cleanup did not finish.\n"
        _assert_gone(worker, "the forced exit left the stuck worker running")
    finally:
        proc.kill()
        proc.wait()
        if worker is not None:
            with contextlib.suppress(ProcessLookupError):
                os.kill(worker, signal.SIGKILL)


_STUCK_PROD_SUBPROCESS_SCRIPT = """
import os, signal, subprocess, sys, time
from unittest import mock

from reflex_base import constants

from reflex import reflex
from reflex.utils import exec, processes, telemetry

CHILD_CODE = '''
import os, signal, subprocess, sys, time
stopped = False
def handle_term(*_):
    global stopped
    stopped = True
signal.signal(signal.SIGTERM, handle_term)
worker = subprocess.Popen(
    [sys.executable, "-c", "import time; time.sleep(60)"],
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
)
print(f"ready:{os.getpid()}:{worker.pid}", flush=True)
if os.environ.get("STUCK_CLEANUP"):
    while True:
        time.sleep(1)
while not stopped:
    time.sleep(0.05)
worker.terminate()
worker.wait()
'''


def fake_new_process(args, **kwargs):
    return subprocess.Popen(
        [sys.executable, "-c", CHILD_CODE],
        env={**os.environ, **(kwargs.get("env") or {})},
    )


with (
    mock.patch.object(reflex, "get_config"),
    mock.patch.object(reflex, "_skip_compile"),
    mock.patch.object(telemetry, "_process_event"),
    mock.patch.object(exec, "notify_app_running"),
    mock.patch.object(exec, "notify_frontend"),
    mock.patch.object(exec, "get_app_instance", return_value="app:app"),
    mock.patch.object(exec, "_get_backend_workers", return_value=1),
    mock.patch.object(processes, "new_process", fake_new_process),
):
    reflex._run_prod(constants.RunningMode.BACKEND_ONLY, 8000, "127.0.0.1")
"""


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM])
def test_run_prod_subprocess_force_exits_on_a_later_repeat(tmp_path, sig):
    """Gunicorn/uvicorn subprocess backend forwards shutdown and forces on repeat."""
    script = tmp_path / "stuck_subproc_prod.py"
    script.write_text(_STUCK_PROD_SUBPROCESS_SCRIPT)
    proc = subprocess.Popen(
        [sys.executable, str(script)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
        env={
            **os.environ,
            environment.REFLEX_USE_GRANIAN.name: "false",
            "STUCK_CLEANUP": "1",
        },
    )
    pids: list[int] = []
    try:
        line = _read_line(proc)
        assert line.startswith("ready:"), line
        _, master_pid, worker_pid = line.strip().split(":")
        pids = [int(master_pid), int(worker_pid)]

        proc.send_signal(sig)
        # First signal must wait for the master rather than exiting at once; a
        # repeat inside the ignore window is dropped.
        time.sleep(0.2)
        assert proc.poll() is None
        proc.send_signal(sig)
        time.sleep(0.3)
        assert proc.poll() is None

        time.sleep(reflex._REPEAT_IGNORE_SECONDS)
        proc.send_signal(sig)
        assert proc.wait(timeout=DEFAULT_TIMEOUT) == 128 + sig
        assert proc.stderr is not None
        assert proc.stderr.read() == b"Forced exit: the cleanup did not finish.\n"
        for pid in pids:
            _assert_gone(pid, f"the forced exit left subprocess {pid} running")
    finally:
        proc.kill()
        proc.wait()
        for pid in pids:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM])
def test_run_prod_subprocess_exits_zero_on_clean_shutdown(tmp_path, sig):
    """A single SIGINT or SIGTERM stops the subprocess backend cleanly and exits 0."""
    script = tmp_path / "clean_subproc_prod.py"
    script.write_text(_STUCK_PROD_SUBPROCESS_SCRIPT)
    env = {**os.environ, environment.REFLEX_USE_GRANIAN.name: "false"}
    env.pop("STUCK_CLEANUP", None)
    proc = subprocess.Popen(
        [sys.executable, str(script)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
        env=env,
    )
    pids: list[int] = []
    try:
        line = _read_line(proc)
        assert line.startswith("ready:"), line
        _, master_pid, worker_pid = line.strip().split(":")
        pids = [int(master_pid), int(worker_pid)]

        proc.send_signal(sig)
        assert proc.wait(timeout=DEFAULT_TIMEOUT) == 0
        for pid in pids:
            _assert_gone(pid, f"clean shutdown left subprocess {pid} running")
    finally:
        proc.kill()
        proc.wait()
        for pid in pids:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)


@pytest.mark.parametrize(
    ("runner_name", "running_mode", "launcher"),
    [
        ("_run_prod", constants.RunningMode.BACKEND_ONLY, "backend_prod"),
        ("_run_prod", constants.RunningMode.FRONTEND_ONLY, "frontend"),
        ("_run_preview", constants.RunningMode.FRONTEND_ONLY, "frontend"),
    ],
)
def test_run_prod_takes_signals(
    mocker: MockerFixture,
    patched_production_startup,
    runner_name: str,
    running_mode: constants.RunningMode,
    launcher: str,
):
    """Production and frontend-only preview runs install ``_shutdown_signals``."""
    before = signal.getsignal(signal.SIGINT)
    seen = []

    def serve(*_args, on_shutdown):
        """Record the active signal state while the server runs.

        Args:
            _args: The server positional arguments, unused.
            on_shutdown: The shutdown callback the run passed.
        """
        seen.append((
            signal.getsignal(signal.SIGINT) is before,
            on_shutdown is None,
        ))

    patched_production_startup[launcher].side_effect = serve

    getattr(reflex, runner_name)(running_mode, 8000, "127.0.0.1")

    assert seen == [(False, False)]
    assert signal.getsignal(signal.SIGINT) is before


def _read_line(proc: subprocess.Popen) -> str:
    """Read one line from a child's unbuffered stdout, failing instead of hanging.

    Args:
        proc: The child, started with ``stdout=PIPE`` and ``bufsize=0`` so no
            later line is read ahead into a buffer ``select`` cannot see.

    Returns:
        The decoded line, newline included.
    """
    assert proc.stdout is not None
    if not select.select([proc.stdout], [], [], DEFAULT_TIMEOUT)[0]:
        pytest.fail("the child printed nothing in time")
    return proc.stdout.readline().decode()


def _assert_gone(pid: int, message: str) -> None:
    """Wait for a process to exit; an exited process nobody reaped counts.

    Args:
        pid: The process ID.
        message: The failure message when it keeps running.
    """
    deadline = time.monotonic() + DEFAULT_TIMEOUT
    while time.monotonic() < deadline:
        try:
            if psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
                return
        except psutil.NoSuchProcess:
            return
        time.sleep(0.05)
    pytest.fail(message)


@pytest.mark.skipif(sys.platform != "linux", reason="fills a pipe by whole pages")
def test_shutdown_signals_force_exit_with_a_full_stderr(tmp_path):
    """A stderr nobody reads cannot hold up the forced exit."""
    script = tmp_path / "stuck.py"
    script.write_text(_STUCK_CLEANUP_SCRIPT)
    read_end, write_end = os.pipe()
    proc = subprocess.Popen(
        [sys.executable, str(script)],
        stdout=subprocess.PIPE,
        stderr=write_end,
        bufsize=0,
    )
    helper = None
    try:
        assert _read_line(proc) == "ready\n"
        proc.send_signal(signal.SIGTERM)
        helper = int(_read_line(proc))
        # Fill the pipe; its write end stays open here, so nothing drains it.
        while select.select([], [write_end], [], 0)[1]:
            os.write(write_end, b"\0" * select.PIPE_BUF)
        time.sleep(reflex._REPEAT_IGNORE_SECONDS + 0.1)
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=DEFAULT_TIMEOUT) == 128 + signal.SIGTERM
        _assert_gone(helper, "the forced exit left the cleanup's child running")
    finally:
        proc.kill()
        proc.wait()
        os.close(read_end)
        os.close(write_end)
        if helper is not None:
            with contextlib.suppress(ProcessLookupError):
                os.kill(helper, signal.SIGKILL)


# A dev server that ignores SIGTERM behind a wrapper that exits on it, like a
# package manager in front of the server.
_SERVER_BEHIND_WRAPPER_SCRIPT = """
import subprocess, sys, time

server = subprocess.Popen(
    [
        sys.executable,
        "-c",
        "import signal, time\\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\\n"
        "print('ready', flush=True)\\n"
        "time.sleep(60)",
    ],
    stdout=subprocess.PIPE,
    text=True,
)
# Only report the server once it ignores SIGTERM.
server.stdout.readline()
print(server.pid, flush=True)
time.sleep(60)
"""

_ORPHANING_CLEANUP_SCRIPT = """
import subprocess, sys, time

from reflex import reflex
from reflex_base.utils.process_tree import stop_process_tree

wrapper = subprocess.Popen(
    [sys.executable, sys.argv[1]], stdout=subprocess.PIPE, text=True
)
print(wrapper.stdout.readline(), end="", flush=True)
with reflex._shutdown_signals() as begin_cleanup:
    try:
        print("ready", flush=True)
        while True:
            time.sleep(1)
    finally:
        begin_cleanup()
        print(wrapper.pid, flush=True)
        # The wrapper exits at once; the server holds the stop until the deadline.
        stop_process_tree(wrapper, timeout=60)
"""


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_shutdown_signals_force_exit_kills_an_orphaned_descendant(tmp_path):
    """The forced exit kills a server whose wrapper exited during the cleanup."""
    wrapper_script = tmp_path / "wrapper.py"
    wrapper_script.write_text(_SERVER_BEHIND_WRAPPER_SCRIPT)
    script = tmp_path / "stuck.py"
    script.write_text(_ORPHANING_CLEANUP_SCRIPT)
    proc = subprocess.Popen(
        [sys.executable, str(script), str(wrapper_script)],
        stdout=subprocess.PIPE,
        bufsize=0,
    )
    server = None
    try:
        server = int(_read_line(proc))
        assert _read_line(proc) == "ready\n"
        proc.send_signal(signal.SIGTERM)
        # The cleanup has begun once the wrapper is reported, so the repeat
        # window is measured from here rather than from the signal, which a
        # busy runner may deliver late.
        wrapper = int(_read_line(proc))
        _assert_gone(wrapper, "the cleanup did not stop the wrapper")
        # Now the server is no longer found below the run.
        time.sleep(reflex._REPEAT_IGNORE_SECONDS + 0.2)
        assert proc.poll() is None
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=DEFAULT_TIMEOUT) == 128 + signal.SIGTERM
        _assert_gone(server, "the forced exit left the orphaned server running")
    finally:
        proc.kill()
        proc.wait()
        if server is not None:
            with contextlib.suppress(ProcessLookupError):
                os.kill(server, signal.SIGKILL)


@pytest.mark.parametrize(
    ("argv", "supervised", "expected"),
    [(["--json"], False, True), (["--json"], True, False), ([], False, False)],
)
def test_run_supervises_output_only_in_json_mode(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    argv: list[str],
    supervised: bool,
    expected: bool,
):
    """``reflex run --json`` runs itself again below an output supervisor.

    Args:
        mocker: The pytest-mock fixture.
        monkeypatch: The pytest monkeypatch fixture.
        argv: Extra ``reflex run`` arguments.
        supervised: Whether the process already runs under the supervisor.
        expected: Whether the supervisor is expected to start.
    """
    from reflex_base.environment import environment
    from reflex_base.utils import log, supervisor

    # Registered so teardown restores the variables the CLI callbacks set.
    monkeypatch.setenv(log._MANAGED_ENV_VAR, "true")
    monkeypatch.setenv(environment.REFLEX_LOG_JSON.name, "false")
    monkeypatch.setenv(supervisor._SUPERVISED_ENV_VAR, "1234" if supervised else "")
    monkeypatch.setattr(sys, "argv", ["reflex", "run", *argv])
    supervise = mocker.patch.object(supervisor, "supervise_output", return_value=7)
    run = mocker.patch.object(reflex, "_run")
    mocker.patch("reflex.utils.prerequisites.check_running_mode")

    try:
        result = click.testing.CliRunner().invoke(reflex.cli, ["run", *argv])
    finally:
        log._reset()

    if expected:
        assert result.exit_code == 7
        supervise.assert_called_once_with([
            sys.executable,
            "-m",
            "reflex",
            "run",
            *argv,
        ])
        run.assert_not_called()
    else:
        assert result.exit_code == 0, result.output
        supervise.assert_not_called()
        run.assert_called_once()


@pytest.fixture
def run_cli_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unset the variables ``reflex run`` reads or sets, and restore them after.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
    """
    for var in (
        environment.REFLEX_COMPILE_CONTEXT,
        environment.REFLEX_FRONTEND_ONLY,
        environment.REFLEX_BACKEND_ONLY,
        environment.REFLEX_FRONTEND_PORT,
        environment.REFLEX_BACKEND_PORT,
        environment.REFLEX_LOG_JSON,
    ):
        monkeypatch.delenv(var.name, raising=False)


@pytest.mark.usefixtures("run_cli_env")
@pytest.mark.parametrize(
    ("argv", "frontend_port", "backend_port"),
    [
        ([], 3653, 8653),
        (["--frontend-only"], 3653, None),
        (["--backend-only"], None, 8653),
        (["--frontend-only", "--frontend-port", "3001"], 3001, None),
        (["--backend-only", "--backend-port", "8001"], None, 8001),
    ],
)
def test_run_uses_config_ports_only_for_the_running_side(
    mocker: MockerFixture,
    argv: list[str],
    frontend_port: int | None,
    backend_port: int | None,
):
    """A port set in rxconfig.py does not reach ``_run`` for a side that does not run.

    Args:
        mocker: The pytest-mock fixture.
        argv: Extra ``reflex run`` arguments.
        frontend_port: The frontend port expected to reach ``_run``.
        backend_port: The backend port expected to reach ``_run``.
    """
    config = mocker.patch.object(reflex, "get_config").return_value
    config.frontend_port = 3653
    config.backend_port = 8653
    run = mocker.patch.object(reflex, "_run")

    result = click.testing.CliRunner().invoke(reflex.cli, ["run", *argv])

    assert result.exit_code == 0, result.output
    assert run.call_args.kwargs["frontend_port"] == frontend_port
    assert run.call_args.kwargs["backend_port"] == backend_port


@pytest.mark.usefixtures("run_cli_env")
@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (
            ["--frontend-only", "--backend-port", "8001"],
            "Cannot specify --backend-port when not running backend.",
        ),
        (
            ["--backend-only", "--frontend-port", "3001"],
            "Cannot specify --frontend-port when not running frontend.",
        ),
    ],
)
def test_run_rejects_a_port_flag_for_the_side_that_does_not_run(
    mocker: MockerFixture,
    argv: list[str],
    message: str,
):
    """An explicit port flag for the side that does not run is still an error.

    Args:
        mocker: The pytest-mock fixture.
        argv: Extra ``reflex run`` arguments.
        message: The expected error message.
    """
    config = mocker.patch.object(reflex, "get_config").return_value
    config.frontend_port = 3653
    config.backend_port = 8653

    result = click.testing.CliRunner().invoke(reflex.cli, ["run", *argv])

    assert result.exit_code == 1
    assert result.output == f"{message}\n"


@pytest.mark.usefixtures("run_cli_env")
@pytest.mark.parametrize(
    ("argv", "secret_key"),
    [
        ([], "short-key-31-bytes-xxxxxxxxxxxx"),
        (["--env", "prod"], "short-key-31-bytes-xxxxxxxxxxxx"),
        (["--backend-only"], f"{'a' * 64},short"),
    ],
)
def test_run_reports_a_short_secret_key_without_a_traceback(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    argv: list[str],
    secret_key: str,
):
    """A REFLEX_SECRET_KEY entry under 32 bytes is a one-line error and exit 1.

    Args:
        mocker: The pytest-mock fixture.
        monkeypatch: The pytest monkeypatch fixture.
        argv: Extra ``reflex run`` arguments.
        secret_key: The configured key ring.
    """
    config = mocker.patch.object(reflex, "get_config").return_value
    config.frontend_port = 3653
    config.backend_port = 3653
    monkeypatch.setenv(environment.REFLEX_SECRET_KEY.name, secret_key)
    monkeypatch.delenv(environment.REFLEX_ENV_MODE.name, raising=False)
    output_system_info = mocker.patch("reflex.utils.exec.output_system_info")

    result = click.testing.CliRunner().invoke(reflex.cli, ["run", *argv])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.output == (
        "REFLEX_SECRET_KEY keys must each be at least 32 bytes. Generate one with:\n"
        'python -c "import secrets; print(secrets.token_hex(32))"\n'
    )
    output_system_info.assert_not_called()


@pytest.mark.parametrize(
    "args", [["init"], ["migrate"], ["makemigrations"], ["status"]]
)
def test_db_commands_without_db_extra_point_to_install(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, args: list[str]
):
    """Without the db extra, db commands print the install hint instead of a traceback."""
    monkeypatch.setattr(reflex, "find_spec", lambda name: None)

    result = click.testing.CliRunner().invoke(reflex.db_cli, args)

    assert result.exit_code == 1
    assert "pip install reflex[db]" in caplog.text
    assert not isinstance(result.exception, ImportError)


@pytest.mark.parametrize("missing", reflex._DB_PACKAGES)
def test_db_commands_with_partial_db_install_point_to_install(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, missing: str
):
    """A partial install missing any one db package still gets the install hint."""
    real_find_spec = reflex.find_spec
    monkeypatch.setattr(
        reflex,
        "find_spec",
        lambda name: None if name == missing else real_find_spec(name),
    )

    result = click.testing.CliRunner().invoke(reflex.db_cli, ["init"])

    assert result.exit_code == 1
    assert "pip install reflex[db]" in caplog.text
    assert not isinstance(result.exception, ImportError)


def test_db_commands_run_without_sqlmodel(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """Db commands run with sqlalchemy and alembic installed but not sqlmodel."""
    from reflex.utils import prerequisites

    monkeypatch.setattr(
        reflex, "find_spec", lambda name: None if name == "sqlmodel" else object()
    )
    monkeypatch.setattr(prerequisites, "get_compiled_app", lambda dry_run: None)
    monkeypatch.setattr(prerequisites, "check_db_initialized", lambda: False)

    result = click.testing.CliRunner().invoke(reflex.db_cli, ["migrate"])

    assert result.exit_code == 1, result.output
    assert "pip install reflex[db]" not in caplog.text


def test_cli_enables_managed_logging():
    """Invoking the CLI in-process switches this process to managed logging."""
    result = click.testing.CliRunner().invoke(reflex.cli, ["db", "--help"])

    assert result.exit_code == 0, result.output
    assert os.environ.get(log._MANAGED_ENV_VAR) == "true"
    assert logging.getLogger("reflex").propagate is False


def test_managed_logging_does_not_leak_into_the_next_test():
    """A test after an in-process CLI invocation starts without managed logging.

    Runs right after test_cli_enables_managed_logging, in file order.
    """
    reflex_logger = logging.getLogger("reflex")

    assert os.environ.get(log._MANAGED_ENV_VAR) is None
    assert reflex_logger.handlers == []
    assert reflex_logger.propagate is True


@pytest.fixture
def patched_production_startup(mocker: MockerFixture) -> dict:
    """Patch process startup while retaining the production command sequence.

    Returns:
        Mocked startup operations and the frontend lock context.
    """
    config = mocker.patch("reflex.reflex.get_config", return_value=mocker.Mock())
    mocker.patch("reflex.reflex._skip_compile")
    mocker.patch("atexit.register")
    mocker.patch("reflex.utils.telemetry.send")
    mocker.patch("reflex.utils.exec.notify_app_running")
    notify_frontend = mocker.patch("reflex.utils.exec.notify_frontend")
    mount_frontend = mocker.patch(
        "reflex.reflex.environment.REFLEX_MOUNT_FRONTEND_COMPILED_APP"
    ).set
    return {
        "config": config.return_value,
        "mount_frontend": mount_frontend,
        "notify_frontend": notify_frontend,
        "lock": mocker.patch("reflex.utils.path_ops.file_lock"),
        "compile": mocker.patch("reflex.reflex._compile_app"),
        "setup": mocker.patch("reflex.utils.build.setup_frontend_prod"),
        "backend_prod": mocker.patch("reflex.utils.exec.run_backend_prod"),
        "backend_preview": mocker.patch("reflex.utils.exec.run_backend"),
        "frontend": mocker.patch("reflex.utils.exec.run_frontend_prod"),
    }


@pytest.mark.parametrize("runner_name", ["_run_prod", "_run_preview"])
@pytest.mark.parametrize(
    "running_mode",
    [constants.RunningMode.FULLSTACK, constants.RunningMode.FRONTEND_ONLY],
)
def test_production_startup_locks_compile_and_build_before_serving(
    patched_production_startup, runner_name: str, running_mode: constants.RunningMode
):
    """Only compile and build hold the lock; serving starts after release."""
    context = patched_production_startup["lock"].return_value

    def require_lock(*args, **kwargs):
        """Compilation and setup share the same unreleased lock."""
        context.__enter__.assert_called_once()
        context.__exit__.assert_not_called()

    def require_release(*args, **kwargs):
        """Serving must not retain the frontend lock for the server lifetime."""
        context.__exit__.assert_called_once_with(None, None, None)

    patched_production_startup["compile"].side_effect = require_lock
    patched_production_startup["setup"].side_effect = require_lock
    patched_production_startup["config"]._set_persistent.side_effect = require_lock
    patched_production_startup["mount_frontend"].side_effect = require_lock
    for server in ("backend_prod", "backend_preview", "frontend"):
        patched_production_startup[server].side_effect = require_release

    getattr(reflex, runner_name)(running_mode, 8000, "127.0.0.1")

    patched_production_startup["lock"].assert_called_once()
    patched_production_startup["setup"].assert_called_once()
    patched_production_startup["config"]._set_persistent.assert_called_once_with(
        frontend_port=8000, backend_port=8000
    )
    server = (
        "frontend"
        if running_mode == constants.RunningMode.FRONTEND_ONLY
        else "backend_prod"
        if runner_name == "_run_prod"
        else "backend_preview"
    )
    patched_production_startup[server].assert_called_once()


@pytest.mark.parametrize("runner_name", ["_run_prod", "_run_preview"])
@pytest.mark.parametrize(
    ("running_mode", "frontend_path", "url"),
    [
        (constants.RunningMode.FULLSTACK, "", "http://127.0.0.1:8000/"),
        (constants.RunningMode.FULLSTACK, "/docs", "http://127.0.0.1:8000/docs/"),
        (constants.RunningMode.FRONTEND_ONLY, "/docs", "http://127.0.0.1:8000/docs/"),
        (constants.RunningMode.BACKEND_ONLY, "/docs", "http://127.0.0.1:8000/"),
    ],
)
def test_production_startup_announces_app_url(
    patched_production_startup,
    runner_name: str,
    running_mode: constants.RunningMode,
    frontend_path: str,
    url: str,
):
    """Only include the frontend path when serving the frontend."""
    patched_production_startup["config"].prepend_frontend_path = Config(
        app_name="app", frontend_path=frontend_path
    ).prepend_frontend_path

    getattr(reflex, runner_name)(running_mode, 8000, "127.0.0.1")

    patched_production_startup["notify_frontend"].assert_called_once_with(
        url, backend_present=running_mode.has_backend()
    )


@pytest.mark.parametrize("runner_name", ["_run_prod", "_run_preview"])
@pytest.mark.parametrize("failing_target", ["compile", "setup"])
def test_production_startup_releases_lock_after_failed_build(
    patched_production_startup, runner_name: str, failing_target: str
):
    """A startup failure releases the lock and does not start a server."""
    error = RuntimeError("build failed")
    patched_production_startup[failing_target].side_effect = error
    with pytest.raises(RuntimeError, match="build failed"):
        getattr(reflex, runner_name)(constants.RunningMode.FULLSTACK, 8000, "127.0.0.1")

    context = patched_production_startup["lock"].return_value
    context.__enter__.assert_called_once()
    context.__exit__.assert_called_once()
    assert context.__exit__.call_args.args[:2] == (RuntimeError, error)
    for server in ("backend_prod", "backend_preview", "frontend"):
        patched_production_startup[server].assert_not_called()


@pytest.mark.parametrize("runner_name", ["_run_prod", "_run_preview"])
def test_backend_only_startup_does_not_lock_frontend(
    patched_production_startup, runner_name: str
):
    """Backend-only startup does not access the frontend working directory."""
    getattr(reflex, runner_name)(constants.RunningMode.BACKEND_ONLY, 8000, "127.0.0.1")

    patched_production_startup["lock"].assert_not_called()
    patched_production_startup["compile"].assert_not_called()
    patched_production_startup["setup"].assert_not_called()
    patched_production_startup["config"]._set_persistent.assert_called_once_with(
        frontend_port=8000, backend_port=8000
    )
    if runner_name == "_run_preview":
        patched_production_startup["mount_frontend"].assert_called_once_with(False)


@pytest.mark.parametrize(
    ("env", "mode", "reload_active"),
    [
        (constants.Env.DEV, constants.RunningMode.FULLSTACK, True),
        (constants.Env.PREVIEW, constants.RunningMode.FULLSTACK, True),
        (constants.Env.PROD, constants.RunningMode.FULLSTACK, False),
        (constants.Env.DEV, constants.RunningMode.BACKEND_ONLY, False),
        (constants.Env.DEV, constants.RunningMode.FRONTEND_ONLY, False),
    ],
)
def test_run_exports_reload_flag_before_initial_compile(
    env, mode, reload_active, monkeypatch, mocker
):
    """The forkserver inherits its environment before the backend starts."""
    from reflex.utils import exec

    monkeypatch.setenv("REFLEX_BACKEND_START_METHOD", "forkserver")
    monkeypatch.setenv("REFLEX_COMPILE_CACHE", "0")
    flag = environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE
    monkeypatch.setenv(flag.name, str(not reload_active))
    monkeypatch.setenv("REFLEX_ENV_MODE", "dev")
    monkeypatch.setenv(environment.REFLEX_GENERATED_SECRET_KEY.name, "")
    mocker.patch.object(reflex, "get_config")
    mocker.patch.object(exec, "output_system_info", side_effect=SystemExit)
    with pytest.raises(SystemExit):
        reflex._run(env=env, running_mode=mode)
    assert flag.get() is reload_active
