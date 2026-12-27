"""Reflex CLI to create, run, and deploy apps."""

from __future__ import annotations

import contextlib
import gc
import logging
import os
import select
import signal
import sys
import time
from collections.abc import Callable, Generator
from contextlib import AbstractContextManager, contextmanager, nullcontext, suppress
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path
from types import FrameType
from typing import TYPE_CHECKING, Any, Literal, NoReturn, cast, overload

import click
from reflex_base import constants
from reflex_base.config import get_config, reload_config
from reflex_base.environment import environment
from reflex_base.session import ensure_secret_key
from reflex_base.utils import console, log, supervisor
from reflex_base.utils.process_tree import (
    descendant_pids,
    kill_descendants,
    stop_process_tree,
)

from reflex.utils.cli_options import log_options, loglevel_option

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from click.shell_completion import CompletionItem
    from reflex_base.constants.base import LITERAL_ENV

    from reflex.minify import MinifyConfig, _MemberKind


@click.group
@click.version_option(constants.Reflex.VERSION, message="%(version)s")
def cli():
    """Reflex CLI to create, run, and deploy apps."""
    # The CLI owns log rendering: attach the reflex sinks here and in every
    # worker subprocess (they inherit the marker through the environment).
    log.enable_managed_logging()


def raise_missing_package(name: str) -> NoReturn:
    """Report that the hosting CLI is not installed.

    Args:
        name: The `reflex` subcommand the user ran.

    Raises:
        Exit: Always, after reporting what to install.
    """
    package = constants.ReflexHostingCLI.MODULE_NAME
    logger.error(
        f"`reflex {name}` requires the {package} package, which is not "
        f"installed.\nInstall it with: pip install {package}"
    )
    raise click.exceptions.Exit(1)


def _missing_command(name: str) -> click.Command:
    """Build a stand-in for a cloud command whose package is unusable.

    The stand-in accepts any flags, so the user sees what to install rather than
    a usage error about an option the real command would have understood.

    Args:
        name: The command name to register.

    Returns:
        A command that reports how to install the hosting CLI.
    """
    package = constants.ReflexHostingCLI.MODULE_NAME

    @click.command(
        name=name,
        context_settings={"ignore_unknown_options": True},
        help=f"Requires the {package} package.",
    )
    @click.argument("args", nargs=-1, type=click.UNPROCESSED)
    def placeholder(args: tuple[str, ...]):
        raise_missing_package(name)

    return placeholder


def _as_click_command(command: object) -> click.Command:
    """Convert an optional Typer command tree to a Click command.

    Args:
        command: The command object exported by the hosting CLI.

    Returns:
        A Click-compatible command.
    """
    if find_spec("typer") and find_spec("typer.main"):
        import typer  # pyright: ignore[reportMissingImports]

        if isinstance(command, typer.Typer):
            # typer >=0.27 vendors click, so its commands are structurally but
            # not nominally click commands.
            return cast("click.Command", typer.main.get_command(command))
    return cast("click.Command", command)


class _LazyCommand(click.Command):
    """A lightweight command placeholder that imports its implementation on use."""

    def __getattribute__(self, name: str) -> Any:
        """Resolve public command metadata when it is read directly.

        Returns:
            The requested proxy or resolved-command attribute.
        """
        if name in ("callback", "no_args_is_help", "params"):
            attributes = object.__getattribute__(self, "__dict__")
            if "_import_path" in attributes:
                command = object.__getattribute__(self, "_resolve")()
                return getattr(command, name)
        return super().__getattribute__(name)

    def __init__(
        self,
        name: str,
        import_path: str,
        *,
        help: str,
        optional: bool = False,
        convert_typer: bool = False,
    ) -> None:
        """Initialize a lazy command.

        Args:
            name: The command name exposed by the parent group.
            import_path: The ``module:attribute`` containing the real command.
            help: The short help rendered by the parent without importing it.
            optional: Whether an import failure should produce an install hint.
            convert_typer: Whether to adapt a Typer command tree to Click.
        """
        if optional:
            module_name = import_path.split(":", 1)[0]
            try:
                module_available = find_spec(module_name) is not None
            except (AttributeError, ImportError, ValueError):
                module_available = False
            if not module_available:
                help = f"Requires the {constants.ReflexHostingCLI.MODULE_NAME} package."
        super().__init__(name=name, help=help)
        self._import_path = import_path
        self._optional = optional
        self._convert_typer = convert_typer
        self._resolved_command: click.Command | None = None

    def _resolve(self) -> click.Command:
        """Import and cache the real command implementation.

        Returns:
            The resolved command.
        """
        if self._resolved_command is not None:
            return self._resolved_command

        module_name, attribute = self._import_path.split(":", 1)
        try:
            module = import_module(module_name)
        except ImportError:
            if not self._optional:
                raise
            command = _missing_command(self.name or attribute)
        else:
            try:
                command = getattr(module, attribute)
            except AttributeError:
                if not self._optional:
                    raise
                command = _missing_command(self.name or attribute)

        if self._convert_typer:
            command = _as_click_command(command)
        self._resolved_command = cast("click.Command", command)
        return self._resolved_command

    def main(self, *args, **kwargs):
        """Resolve the command before a direct standalone invocation.

        Returns:
            The result of the resolved command.
        """
        return self._resolve().main(*args, **kwargs)

    def get_help(self, ctx: click.Context) -> str:
        """Return help from the resolved command.

        Returns:
            The resolved command's formatted help.
        """
        return self._resolve().get_help(ctx)

    def format_help(self, ctx: click.Context, formatter: click.HelpFormatter) -> None:
        """Write help from the resolved command to a formatter."""
        self._resolve().format_help(ctx, formatter)

    def get_usage(self, ctx: click.Context) -> str:
        """Return usage from the resolved command.

        Returns:
            The resolved command's formatted usage.
        """
        return self._resolve().get_usage(ctx)

    def format_usage(self, ctx: click.Context, formatter: click.HelpFormatter) -> None:
        """Write usage from the resolved command to a formatter."""
        self._resolve().format_usage(ctx, formatter)

    def get_params(self, ctx: click.Context) -> list[click.Parameter]:
        """Return parameters from the resolved command.

        Returns:
            The resolved command's parameters.
        """
        return self._resolve().get_params(ctx)

    def invoke(self, ctx: click.Context):
        """Invoke the resolved command through Click's public API.

        Returns:
            The resolved command's callback result.
        """
        return self._resolve().invoke(ctx)

    def make_context(
        self,
        info_name: str | None,
        args: list[str],
        parent: click.Context | None = None,
        **extra,
    ) -> click.Context:
        """Resolve the command before Click parses its arguments.

        Returns:
            The context created by the resolved command.
        """
        return self._resolve().make_context(info_name, args, parent=parent, **extra)

    def shell_complete(
        self, ctx: click.Context, incomplete: str
    ) -> list[CompletionItem]:
        """Resolve the command before completing its arguments.

        Returns:
            Completion items from the resolved command.
        """
        return self._resolve().shell_complete(ctx, incomplete)

    def to_info_dict(self, ctx: click.Context) -> dict[str, object]:
        """Resolve the command before exporting its metadata.

        Returns:
            Metadata from the resolved command.
        """
        return self._resolve().to_info_dict(ctx)


def _init(
    name: str,
    template: str | None = None,
    ai: bool = False,
    agents: bool = False,
):
    """Initialize a new Reflex app in the given directory."""
    from reflex.utils import exec, frontend_skeleton, prerequisites, templates

    # Show system info
    exec.output_system_info()

    if ai:
        from reflex.utils.redir import reflex_build_redirect

        reflex_build_redirect()
        return

    # For an existing app, validate the configured app name rather than the
    # name of the directory that happens to contain it.
    if not name and constants.Config.FILE.exists():
        name = get_config().app_name

    # Validate the app name.
    app_name = prerequisites.validate_app_name(name)
    if not constants.Config.FILE.exists() and os.path.lexists(app_name):
        # The app's code goes there and init rewrites its imports, so stop
        # before anything is written.
        logger.error(
            f"Cannot initialize {app_name}: {app_name} already exists in this "
            "directory. Move it aside, or pass --name to choose another app name."
        )
        raise SystemExit(1)

    console.rule(f"[bold]Initializing {app_name}")

    # Check prerequisites.
    prerequisites.initialize_reflex_user_directory()
    prerequisites.ensure_reflex_installation_id()

    # Set up the web project.
    prerequisites.initialize_frontend_dependencies()
    prerequisites.check_latest_package_version(constants.Reflex.MODULE_NAME)

    # Initialize the app.
    template = templates.initialize_app(app_name, template)

    # Initialize the .gitignore.
    frontend_skeleton.initialize_gitignore()

    # Write or refresh the AGENTS.md for AI coding agents.
    if agents:
        frontend_skeleton.initialize_agents_md()

    template_msg = f" using the {template} template" if template else ""
    if Path(constants.PyprojectToml.FILE).exists():
        needs_user_manual_update = False
        next_steps = " Run `uv run reflex run` to start the app."
    else:
        needs_user_manual_update = frontend_skeleton.initialize_requirements_txt()
        next_steps = " Install dependencies from `requirements.txt` with `uv pip install -r requirements.txt` (or your preferred installer) before running `uv run reflex run`."
    manual_update = (
        f" Make sure to add `{constants.RequirementsTxt.DEFAULTS_STUB + constants.Reflex.VERSION}` to your requirements.txt file."
        if needs_user_manual_update
        else ""
    )

    # Finish initializing the app.
    logger.log(
        log.SUCCESS,
        f"Initialized {app_name}{template_msg}.{manual_update}{next_steps}",
    )


@cli.command()
@log_options
@click.option(
    "--name",
    metavar="APP_NAME",
    help="The name of the app to initialize.",
)
@click.option(
    "--template",
    help="The template to initialize the app with.",
)
@click.option(
    "--ai",
    is_flag=True,
    help="Use AI to create the initial template. Cannot be used with existing app or `--template` option.",
)
@click.option(
    "--agents/--no-agents",
    default=True,
    help="Write an AGENTS.md to guide AI coding agents working in the app (enabled by default).",
)
def init(
    name: str,
    template: str | None,
    ai: bool,
    agents: bool,
):
    """Initialize a new Reflex app in the current directory."""
    _init(name, template, ai, agents)


def _compile_app(*, avoid_dirty_check: bool = True):
    from reflex.utils import exec, prerequisites

    app_task = prerequisites.compile_or_validate_app
    args = (True,)
    kwargs = {
        "check_if_schema_up_to_date": True,
        "prerender_routes": exec.should_prerender_routes(),
        "trigger": "initial",
    }

    # Granian fails if the app is already imported.
    if exec.should_use_granian() and avoid_dirty_check:
        import concurrent.futures

        exec.set_dev_start_method()
        with concurrent.futures.ProcessPoolExecutor(max_workers=1) as executor:
            compile_future = executor.submit(
                _compile_app_worker, app_task, args, kwargs
            )
            return_result = compile_future.result()
    else:
        return_result = app_task(*args, **kwargs)

    if not return_result:
        raise SystemExit(1)


def _compile_app_worker(
    app_task: Callable[..., bool],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> bool:
    """Compile an app in a worker and flush telemetry before the worker exits.

    Args:
        app_task: The app compilation callable.
        args: Positional arguments for ``app_task``.
        kwargs: Keyword arguments for ``app_task``.

    Returns:
        Whether the app compiled successfully.
    """
    from reflex_base import otel

    try:
        return app_task(*args, **kwargs)
    finally:
        otel.flush()


# Seconds after a stop request in which a repeat is the same request delivered
# twice; a later repeat forces the exit.
_REPEAT_IGNORE_SECONDS = 1

# Windows never delivers SIGTERM, but Ctrl-C arrives as SIGINT there too.
_SHUTDOWN_SIGNALS = (signal.SIGINT, signal.SIGTERM)


def _write_stderr_now(message: bytes) -> None:
    """Write to stderr unless that would block.

    A forced exit must not wait on a pipe nobody reads. On Windows ``select``
    takes only sockets, so the write is attempted directly there.

    Args:
        message: The bytes to write.
    """
    with suppress(OSError):
        if sys.platform == "win32" or select.select([], [2], [], 0)[1]:
            os.write(2, message)


@contextmanager
def _shutdown_signals() -> Generator[Callable[[], None], None, None]:
    """Turn the first SIGINT or SIGTERM into a clean unwind; force on a later one.

    The first signal raises in the main thread so the run body unwinds into
    its cleanup. A repeat within ``_REPEAT_IGNORE_SECONDS``, such as the
    second delivery a terminal Ctrl-C produces next to the one the output
    supervisor forwards, is ignored so it cannot interrupt that cleanup. A
    later repeat means the cleanup is stuck: every descendant is killed and
    the process exits at once (on Windows only the exit: a console Ctrl-C
    already reached every process on the console). The backend server
    installs its own handlers while it serves and does not restore these, so
    the cleanup puts them back.

    Yields:
        A function the run body calls when its cleanup begins, so a signal
        arriving only then counts as a repeat.
    """
    stopping_at: float | None = None
    # Everything below this process when the cleanup began. A forced exit
    # kills these as well: a server whose wrapper exited during the cleanup
    # is no longer found below this process.
    tree: list[int] = []

    def begin_cleanup() -> None:
        nonlocal stopping_at
        if stopping_at is None:
            stopping_at = time.monotonic()
            tree.extend(descendant_pids(os.getpid()))
        # The backend server installs its own handlers and does not restore them.
        for sig in _SHUTDOWN_SIGNALS:
            signal.signal(sig, stop)

    def stop(signum: int, frame: FrameType | None) -> None:
        if stopping_at is None:
            begin_cleanup()
            if signum == signal.SIGINT:
                raise KeyboardInterrupt
            raise SystemExit(0)
        if time.monotonic() - stopping_at < _REPEAT_IGNORE_SECONDS:
            return
        # A normal exit would wait for the thread a stuck cleanup blocks, for
        # example one reading a pipe that a process outside the tree holds open.
        kill_descendants(os.getpid(), tree)
        _write_stderr_now(b"Forced exit: the cleanup did not finish.\n")
        os._exit(128 + signum)

    previous = {sig: signal.signal(sig, stop) for sig in _SHUTDOWN_SIGNALS}
    try:
        yield begin_cleanup
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def _run_dev(
    running_mode: constants.RunningMode,
    frontend_port: int | None,
    backend_port: int | None,
    backend_host: str,
):
    """Run the app in development mode."""
    import atexit

    from reflex.utils import build, exec, processes, telemetry

    config = get_config()

    if frontend_port:
        config._set_persistent(frontend_port=frontend_port)
    if backend_port:
        config._set_persistent(backend_port=backend_port)

    if running_mode.has_frontend():
        _compile_app()

    # Post a telemetry event.
    telemetry.send("run-dev")

    # Display custom message when there is a keyboard interrupt.
    atexit.register(processes.atexit_handler)

    # Run the frontend and backend together.
    commands = []

    # Run the frontend on a separate thread.
    if running_mode.has_frontend():
        build.setup_frontend(Path.cwd())
        commands.append((
            exec.run_frontend,
            Path.cwd(),
            frontend_port,
            running_mode.has_backend(),
        ))

    # The compile daemon owns .web regeneration; backend reload workers only
    # evaluate pages to register state. They recognise it through its on-disk
    # marker (see ``compile_daemon.owns_compilation``): environment set here is
    # not inherited by workers a forkserver started earlier.
    compile_daemon_scope: AbstractContextManager[None] = nullcontext()
    if running_mode.has_frontend() and environment.REFLEX_COMPILE_CACHE.get():
        from reflex.utils import compile_daemon

        compile_daemon_scope = compile_daemon.running(
            exec.should_prerender_routes(), initial_compiled=True
        )

    with exec._frontend_process_lock:
        exec._frontend_shutting_down = False
        exec.frontend_process = None

    frontend_only = running_mode.has_frontend() and not running_mode.has_backend()

    def stop_frontend() -> None:
        with exec._frontend_process_lock:
            exec._frontend_shutting_down = True
            process, exec.frontend_process = exec.frontend_process, None
        if process is not None:
            # The package manager in front of the dev server does not always
            # pass a signal on, so the whole tree below it is stopped.
            stop_process_tree(process, timeout=exec._FRONTEND_STOP_TIMEOUT)

    try:
        with (
            _shutdown_signals() as begin_cleanup,
            compile_daemon_scope,
            processes.run_concurrently_context(
                *commands, interrupt_on_failure=not frontend_only
            ) as tasks,
        ):
            try:
                if frontend_only and tasks:
                    tasks[0].result()
                elif running_mode.has_backend() and backend_port:
                    exec.run_backend(
                        backend_host,
                        int(backend_port),
                        config.loglevel.subprocess_level(),
                        running_mode.has_frontend(),
                    )
            finally:
                begin_cleanup()
                stop_frontend()
    finally:
        stop_frontend()


def _run_preview(running_mode: constants.RunningMode, port: int, host: str):
    """Run the app in preview mode.

    Like dev mode, but instead of running the Vite dev server it serves a freshly
    built (un-minified) frontend bundle mounted into the backend on a single port.
    The backend still hot reloads, and each reload re-runs the frontend build
    against the newly compiled output, so a manual browser refresh shows changes.
    """
    import atexit

    from reflex.utils import build, exec, path_ops, prerequisites, processes, telemetry

    config = get_config()

    with (
        path_ops.file_lock(prerequisites.get_web_dir())
        if running_mode.has_frontend()
        else nullcontext()
    ):
        config._set_persistent(frontend_port=port, backend_port=port)

        # Mount the compiled frontend into the dev backend so no Vite server is needed.
        environment.REFLEX_MOUNT_FRONTEND_COMPILED_APP.set(
            running_mode.has_frontend() and running_mode.has_backend()
        )

        if running_mode.has_frontend():
            # Compile the app and produce the initial frontend build.
            _compile_app()
            build.setup_frontend_prod(Path.cwd())

    # Post a telemetry event.
    telemetry.send("run-preview")

    # Display custom message when there is a keyboard interrupt.
    atexit.register(processes.atexit_handler)

    exec.notify_app_running()
    path = config.prepend_frontend_path("/") if running_mode.has_frontend() else "/"
    exec.notify_frontend(
        f"http://{host}:{port}{path}",
        backend_present=running_mode.has_backend(),
    )

    if running_mode.has_backend():
        exec.run_backend(
            host, port, config.loglevel.subprocess_level(), running_mode.has_frontend()
        )
    else:
        with _shutdown_signals() as begin_cleanup:
            exec.run_frontend_prod(host, port, on_shutdown=begin_cleanup)


def _run_prod(running_mode: constants.RunningMode, port: int, host: str):
    import atexit

    from reflex.utils import build, exec, path_ops, prerequisites, processes, telemetry

    config = get_config()

    with (
        path_ops.file_lock(prerequisites.get_web_dir())
        if running_mode.has_frontend()
        else nullcontext()
    ):
        config._set_persistent(frontend_port=port, backend_port=port)

        if running_mode.has_frontend():
            # Get the app module.
            _compile_app(avoid_dirty_check=False)
            build.setup_frontend_prod(Path.cwd())

    _skip_compile()

    # Post a telemetry event. Sent synchronously: on Linux the backend forks its
    # workers from this process, which must hold no telemetry thread by then.
    telemetry._process_event("run-prod", config.telemetry_enabled)

    # Display custom message when there is a keyboard interrupt.
    atexit.register(processes.atexit_handler)

    exec.notify_app_running()
    path = config.prepend_frontend_path("/") if running_mode.has_frontend() else "/"
    exec.notify_frontend(
        f"http://{host}:{port}{path}",
        backend_present=running_mode.has_backend(),
    )
    # Granian runs in this process and overwrites the signal handlers, so it
    # restores them via on_shutdown; gunicorn/uvicorn runs as a subprocess
    # under _shutdown_signals() directly.
    with _shutdown_signals() as begin_cleanup:
        if running_mode.has_backend():
            exec.run_backend_prod(
                host,
                port,
                config.loglevel.subprocess_level(),
                running_mode.has_frontend(),
                on_shutdown=begin_cleanup,
            )
        else:
            exec.run_frontend_prod(host, port, on_shutdown=begin_cleanup)


def _run(
    *,
    env: constants.Env = constants.Env.DEV,
    running_mode: constants.RunningMode = constants.RunningMode.FULLSTACK,
    frontend_port: int | None = None,
    backend_port: int | None = None,
    backend_host: str | None = None,
):
    """Run the app in the given directory."""
    from reflex.istate.manager import reset_disk_state_manager
    from reflex.utils import exec, prerequisites, processes

    if frontend_port and not running_mode.has_frontend():
        logger.error("Cannot specify --frontend-port when not running frontend.")
        raise SystemExit(1)
    if backend_port and not running_mode.has_backend():
        logger.error("Cannot specify --backend-port when not running backend.")
        raise SystemExit(1)
    if (
        env in (constants.Env.PROD, constants.Env.PREVIEW)
        and frontend_port
        and backend_port
        and frontend_port != backend_port
    ):
        logger.error(
            f"In {env.value} mode, frontend and backend must run on the same port."
        )
        raise SystemExit(1)

    config = get_config()

    backend_host = backend_host or config.backend_host

    # Set env mode in the environment
    environment.REFLEX_ENV_MODE.set(env)

    if running_mode.has_backend():
        # Backend workers and reloads inherit the environment, so they share one key.
        try:
            ensure_secret_key()
        except ValueError as err:
            logger.error(
                f"{err}. Generate one with:\n"
                'python -c "import secrets; print(secrets.token_hex(32))"'
            )
            raise SystemExit(1) from err

    # The initial compile can start the forkserver. Later reload workers
    # inherit its environment, including whether to rebuild the frontend.
    environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE.set(
        running_mode == constants.RunningMode.FULLSTACK and env != constants.Env.PROD
    )

    # Preview serves a real (but readable) frontend bundle: disable JS/CSS
    # minification by default for readable output and to speed up rebuilds.
    # Sourcemaps are left off (the default) since un-minified output is already
    # debuggable, and autoprefixer is skipped (vendor prefixes are unnecessary for
    # local dev). All remain overridable via the corresponding env vars.
    if env == constants.Env.PREVIEW:
        if not environment.VITE_MINIFY.is_set():
            environment.VITE_MINIFY.set(False)
        if not environment.REFLEX_NO_AUTOPREFIXER.is_set():
            environment.REFLEX_NO_AUTOPREFIXER.set(True)

    # Show system info
    exec.output_system_info()

    if running_mode == constants.RunningMode.BACKEND_ONLY:
        _skip_compile()

    prerequisites.assert_in_reflex_dir()

    # Check that the app is initialized.
    if running_mode.has_frontend() and prerequisites.needs_reinit():
        _init(name=config.app_name)

    # Delete the states folder if it exists.
    reset_disk_state_manager()

    # Apply the new ports and host to the config.
    if frontend_port != config.frontend_port:
        config._set_persistent(frontend_port=frontend_port)
    if backend_port != config.backend_port:
        config._set_persistent(backend_port=backend_port)
    if backend_host != config.backend_host:
        config._set_persistent(backend_host=backend_host)

    console.rule("[bold]Starting Reflex App")

    prerequisites.check_latest_package_version(constants.Reflex.MODULE_NAME)

    if env == constants.Env.DEV:
        # Find the next available open port if applicable.
        if running_mode.has_frontend():
            auto_increment_frontend = not bool(frontend_port or config.frontend_port)
            frontend_port = processes.handle_port(
                "frontend",
                (
                    frontend_port
                    or config.frontend_port
                    or constants.DefaultPorts.FRONTEND_PORT
                ),
                auto_increment=auto_increment_frontend,
            )

        if running_mode.has_backend():
            auto_increment_backend = not bool(backend_port or config.backend_port)

            backend_port = processes.handle_port(
                "backend",
                (
                    backend_port
                    or config.backend_port
                    or constants.DefaultPorts.BACKEND_PORT
                ),
                auto_increment=auto_increment_backend,
            )

        _run_dev(running_mode, frontend_port, backend_port, backend_host)
    else:
        if running_mode == constants.RunningMode.BACKEND_ONLY:
            requested_port = backend_port or config.backend_port
            fallback_port = constants.DefaultPorts.BACKEND_PORT
        elif running_mode == constants.RunningMode.FRONTEND_ONLY:
            requested_port = frontend_port or config.frontend_port
            fallback_port = constants.DefaultPorts.FRONTEND_PORT
        else:
            requested_port = (
                frontend_port
                or backend_port
                or config.frontend_port
                or config.backend_port
            )
            fallback_port = constants.DefaultPorts.FRONTEND_PORT

        port = processes.handle_port(
            service_name=running_mode.name.lower(),
            port=requested_port or fallback_port,
            auto_increment=requested_port is None,
        )

        if env == constants.Env.PREVIEW:
            _run_preview(running_mode, port, backend_host)
        else:
            _run_prod(running_mode, port, backend_host)


@cli.command()
@log_options
@click.option(
    "--env",
    type=click.Choice([e.value for e in constants.Env], case_sensitive=False),
    default=None,
    help=(
        "The environment to run the app in. 'preview' hot reloads like 'dev' but "
        "serves a freshly built, un-minified frontend bundle instead of the Vite dev server. "
        "Defaults to 'dev', or 'preview' in GitHub Codespaces."
    ),
)
@click.option(
    "--frontend-only",
    is_flag=True,
    show_default=False,
    help="Execute only frontend.",
    envvar=environment.REFLEX_FRONTEND_ONLY.name,
)
@click.option(
    "--backend-only",
    is_flag=True,
    show_default=False,
    help="Execute only backend.",
    envvar=environment.REFLEX_BACKEND_ONLY.name,
)
@click.option(
    "--frontend-port",
    type=int,
    help="Specify a different frontend port.",
    envvar=environment.REFLEX_FRONTEND_PORT.name,
)
@click.option(
    "--backend-port",
    type=int,
    help="Specify a different backend port.",
    envvar=environment.REFLEX_BACKEND_PORT.name,
)
@click.option(
    "--backend-host",
    help="Specify the backend host.",
)
@click.option(
    "--single-port",
    is_flag=True,
    help="Run both frontend and backend on the same port.",
    default=False,
)
def run(
    env: LITERAL_ENV | None,
    frontend_only: bool,
    backend_only: bool,
    frontend_port: int | None,
    backend_port: int | None,
    backend_host: str | None,
    single_port: bool,
):
    """Run the app in the current directory."""
    from reflex.utils import prerequisites

    if log.is_json_mode() and not supervisor.is_output_supervised():
        # Run the command again below a process that turns every line it and
        # its workers print into a JSON record.
        raise SystemExit(
            supervisor.supervise_output([sys.executable, "-m", "reflex", *sys.argv[1:]])
        )

    if frontend_only and backend_only:
        logger.error("Cannot use both --frontend-only and --backend-only options.")
        raise SystemExit(1)

    if single_port:
        if env != constants.Env.PROD:
            logger.error("--single-port can only be used with --env=PROD.")
            raise SystemExit(1)
        if frontend_only or backend_only:
            logger.error(
                "Cannot use --single-port with --frontend-only or --backend-only."
            )
            raise SystemExit(1)
        if frontend_port and backend_port and frontend_port != backend_port:
            logger.error(
                "Cannot specify different ports for frontend and backend when using --single-port."
            )
            raise SystemExit(1)

    config = get_config()

    backend_host = backend_host or config.backend_host

    environment.REFLEX_COMPILE_CONTEXT.set(constants.CompileContext.RUN)
    environment.REFLEX_BACKEND_ONLY.set(backend_only)
    environment.REFLEX_FRONTEND_ONLY.set(frontend_only)

    running_mode = prerequisites.check_running_mode(frontend_only, backend_only)

    # Only the side that runs takes its port from the config, so `_run` can
    # still reject a port flag given for the side that does not run.
    if running_mode.has_frontend():
        frontend_port = frontend_port or config.frontend_port
    if running_mode.has_backend():
        backend_port = backend_port or config.backend_port

    if env is None:
        env = constants.Env.DEV.value
        if (
            running_mode == constants.RunningMode.FULLSTACK
            and os.environ.get("CODESPACES") == "true"
        ):
            # Codespaces forwards each port on its own origin behind GitHub
            # sign-in, which the browser cannot pass for the backend's port on
            # a cross-origin request, so serve the app on one port.
            logger.info(
                "Running in preview mode on one port: in GitHub Codespaces "
                "the page cannot reach a separately forwarded backend port."
            )
            env = constants.Env.PREVIEW.value
            backend_port = None

    _run(
        env=constants.Env(env),
        running_mode=running_mode,
        frontend_port=frontend_port,
        backend_port=backend_port,
        backend_host=backend_host,
    )


def _skip_exit_collections() -> None:
    """Keep the interpreter's collections at exit off the compiled app.

    The compiled pages stay alive until the process ends, and the full
    collections the interpreter runs while it shuts down walk all of them again,
    which for an app with many pages takes as long as the compile. Only for
    commands that exit right after, whether they succeeded or not: a long-lived
    process must not keep garbage frozen.
    """
    gc.freeze()


@cli.command()
@log_options
@click.option(
    "--dry",
    is_flag=True,
    default=False,
    help="Run the command without making any changes.",
)
@click.option(
    "--rich/--no-rich",
    default=True,
    is_flag=True,
    help="Whether to use rich progress bars.",
)
def compile(dry: bool, rich: bool):
    """Compile the app in the current directory."""
    import time

    from reflex.utils import prerequisites

    # Check the app.
    if prerequisites.needs_reinit():
        _init(name=get_config().app_name)
    reload_config()
    starting_time = time.monotonic()
    try:
        prerequisites.get_compiled_app(
            dry_run=dry, use_rich=rich, trigger="cli_compile"
        )
    finally:
        _skip_exit_collections()
    elapsed_time = time.monotonic() - starting_time
    logger.log(log.SUCCESS, f"App compiled successfully in {elapsed_time:.3f} seconds.")


@cli.command()
@log_options
@click.option(
    "--zip/--no-zip",
    default=True,
    is_flag=True,
    help="Whether to zip the backend and frontend exports.",
)
@click.option(
    "--frontend-only",
    is_flag=True,
    show_default=False,
    envvar=environment.REFLEX_FRONTEND_ONLY.name,
    help="Export only frontend.",
)
@click.option(
    "--backend-only",
    is_flag=True,
    show_default=False,
    envvar=environment.REFLEX_BACKEND_ONLY.name,
    help="Export only backend.",
)
@click.option(
    "--zip-dest-dir",
    default=str(Path.cwd()),
    help="The directory to export the zip files to.",
    show_default=False,
)
@click.option(
    "--upload-db-file",
    is_flag=True,
    help="Whether to exclude sqlite db files when exporting backend.",
    hidden=True,
)
@click.option(
    "--env",
    type=click.Choice(
        [constants.Env.DEV.value, constants.Env.PROD.value], case_sensitive=False
    ),
    default=constants.Env.PROD.value,
    help="The environment to export the app in.",
)
@click.option(
    "--exclude-from-backend",
    "backend_excluded_dirs",
    multiple=True,
    type=click.Path(exists=True, path_type=Path, resolve_path=True),
    help="Files or directories to exclude from the backend zip. Can be used multiple times.",
)
@click.option(
    "--server-side-rendering/--no-server-side-rendering",
    "--ssr/--no-ssr",
    "ssr",
    default=True,
    is_flag=True,
    help="Whether to enable server side rendering for the frontend.",
)
def export(
    zip: bool,
    frontend_only: bool,
    backend_only: bool,
    zip_dest_dir: str,
    upload_db_file: bool,
    env: Literal["dev", "prod"],
    backend_excluded_dirs: tuple[Path, ...] = (),
    ssr: bool = True,
):
    """Export the app to a zip file."""
    from reflex.utils import export as export_utils
    from reflex.utils import prerequisites
    from reflex.utils.exec import arbitrate_ssr

    ssr = arbitrate_ssr(ssr)

    environment.REFLEX_COMPILE_CONTEXT.set(constants.CompileContext.EXPORT)

    running_mode = prerequisites.check_running_mode(frontend_only, backend_only)

    config = get_config()

    prerequisites.assert_in_reflex_dir()

    if running_mode.has_frontend() and prerequisites.needs_reinit():
        _init(name=config.app_name)

    try:
        export_utils.export(
            zipping=zip,
            frontend=running_mode.has_frontend(),
            backend=running_mode.has_backend(),
            zip_dest_dir=zip_dest_dir,
            upload_db_file=upload_db_file,
            env=constants.Env.DEV if env == constants.Env.DEV else constants.Env.PROD,
            loglevel=config.loglevel.subprocess_level(),
            backend_excluded_dirs=backend_excluded_dirs,
            prerender_routes=ssr,
        )
    finally:
        _skip_exit_collections()


@cli.command()
@log_options
def login():
    """Authenticate with experimental Reflex hosting service."""
    try:
        from reflex_cli.v2 import cli as hosting_cli
        from reflex_cli.v2.deployments import check_version
    except ImportError:
        raise_missing_package("login")

    check_version()

    if (validated_info := hosting_cli.login()) and (
        user_uuid := validated_info.get("user_id")
    ):
        _skip_compile()  # Allow running outside of an app dir
        from reflex.utils import telemetry

        set_props = {}
        if user_email := validated_info.get("email"):
            set_props["email"] = user_email
        if user_tier := validated_info.get("tier"):
            set_props["tier"] = user_tier
        telemetry.send(
            "login",
            properties={
                "$set": set_props,
                "user_uuid": user_uuid,
            },
        )


@cli.command()
@log_options
def logout():
    """Log out of access to Reflex hosting service."""
    try:
        from reflex_cli.v2.cli import logout
        from reflex_cli.v2.deployments import check_version
    except ImportError:
        raise_missing_package("logout")

    check_version()

    logout(get_config().loglevel)


_DB_PACKAGES = ("sqlalchemy", "alembic")


@click.group
def db_cli():
    """Subcommands for managing the database schema."""
    try:
        db_available = all(find_spec(name) is not None for name in _DB_PACKAGES)
    except (AttributeError, ImportError, ValueError):
        db_available = False
    if not db_available:
        logger.error(
            "Database is not available. Please install the required packages: "
            "`pip install reflex[db]`."
        )
        raise click.exceptions.Exit(1)


@click.group
def script_cli():
    """Subcommands for running helper scripts."""


def _skip_compile():
    """Skip the compile step."""
    environment.REFLEX_SKIP_COMPILE.set(True)


@contextmanager
def _alembic_errors() -> Generator[None, None, None]:
    """Report a failed alembic command as a CLI error.

    Yields:
        None, while the alembic commands run.

    Raises:
        Exit: With status 1 when alembic, or env.py as it runs, raises.
    """
    from alembic.util.exc import CommandError

    from reflex.utils import migrations

    try:
        yield
    except CommandError as error:
        logger.error(migrations.describe_error(error), extra={"rich": True})
        raise click.exceptions.Exit(1) from None
    except Exception as error:
        migrations.report_failure(error)
        raise click.exceptions.Exit(1) from None


@db_cli.command(name="init")
def db_init():
    """Create the migration environment and apply the initial revision."""
    from reflex.utils import migrations

    config = get_config()

    # Check the database url.
    if config.db_url is None:
        logger.error("db_url is not configured, cannot initialize.")
        return

    # Check the alembic config.
    if environment.ALEMBIC_CONFIG.get().exists():
        with _alembic_errors():
            backup = migrations.update_legacy_env()
            env_py = migrations.script_directory() / "env.py"
        if backup is not None:
            logger.info(
                f"{migrations.UPDATED_ENV_MESSAGE.format(backup=backup)} "
                "Existing revisions are kept."
            )
            return
        if not env_py.exists():
            # Written afresh, so that an env.py edited by hand can be replaced
            # with the current template by moving it aside.
            migrations.install_env()
            logger.info(
                f"Created {env_py} from the template. Existing revisions are kept."
            )
            return
        logger.error(
            "Database is already initialized. Use "
            "[bold]reflex db makemigrations[/bold] to create schema change "
            "scripts and [bold]reflex db migrate[/bold] to apply migrations "
            "to a new or existing database.",
            extra={"rich": True},
        )
        return

    # Evaluate every page without rendering or writing anything, so that models
    # they or plugin route hooks import lazily are in the first revision too.
    migrations.evaluate_pages()

    # alembic init, then a first autogenerated revision applied to the database.
    with _alembic_errors():
        migrations.init()
        logger.info(
            f"Created {environment.ALEMBIC_CONFIG.get()} and the migration "
            "environment in alembic/ (env.py, script.py.mako, versions/)."
        )
        migrations.run("revision", "--autogenerate", "--message", "Initial revision")
        migrations.run("upgrade", "head")


@db_cli.command()
def migrate():
    """Apply migration scripts to the database (alembic upgrade head)."""
    from reflex.utils import migrations, prerequisites

    if not prerequisites.check_db_initialized():
        raise click.exceptions.Exit(1)
    with _alembic_errors():
        migrations.run("upgrade", "head")
    # After the upgrade, since a page may query the database when evaluated, and
    # before the schema check, so that it compares models that pages or plugin
    # route hooks import lazily.
    migrations.evaluate_pages()
    prerequisites.check_schema_up_to_date()


@db_cli.command()
def status():
    """Show the migration history and the revision the database is at."""
    from reflex.utils import migrations, prerequisites

    if not prerequisites.check_db_initialized():
        raise click.exceptions.Exit(1)
    with _alembic_errors():
        migrations.run("history", "--indicate-current")


@db_cli.command()
@click.option(
    "--message",
    help="Human readable identifier for the generated revision.",
)
def makemigrations(message: str | None):
    """Generate a migration script from model changes (alembic revision --autogenerate)."""
    from reflex.utils import migrations, prerequisites

    # So that models pages or plugin route hooks import lazily are compared too.
    migrations.evaluate_pages()
    if not prerequisites.check_db_initialized():
        raise click.exceptions.Exit(1)
    with _alembic_errors():
        if not migrations.autogenerate(message):
            logger.info("No model changes detected; no revision was written.")


@cli.command()
@log_options
@click.argument("new_name")
def rename(new_name: str):
    """Rename the app in the current directory."""
    from reflex.utils import prerequisites
    from reflex.utils.rename import rename_app

    prerequisites.validate_app_name(new_name)
    # Reload so we read rxconfig.py from the current directory, not a cached one.
    reload_config()
    rename_app(new_name, get_config().loglevel)


# Minify command group
@cli.group(help="Manage state, event and var name minification.")
@click.pass_context
def minify(ctx: click.Context):
    """Manage state, event and var name minification.

    Args:
        ctx: The click context, used to scope the forced default names.
    """
    from reflex.minify import force_default_names

    # These commands read minify.json rather than apply it; with the configured
    # names live, a duplicate id aborts the app import before they can report
    # it. Must happen here, before a subcommand body imports the app.
    ctx.with_resource(force_default_names())


def _load_app_for_minify() -> None:
    """Compile the user's app so dynamic states (e.g. ``ComponentState``) register."""
    from reflex.utils import prerequisites

    prerequisites.get_compiled_app(dry_run=True)


def _count_members(config: MinifyConfig, kind: _MemberKind) -> int:
    """Sum the members of one kind across every state in a minify config.

    Args:
        config: The minify configuration.
        kind: The kind of member to count.

    Returns:
        Total member count.
    """
    return sum(len(ids) for ids in config[kind.key].values())


@overload
def _open_minify_session(
    *, require_exists: Literal[True] = True, for_json: bool = False
) -> MinifyConfig: ...
@overload
def _open_minify_session(
    *, require_exists: Literal[False], for_json: bool = False
) -> MinifyConfig | None: ...


def _open_minify_session(
    *, require_exists: bool = True, for_json: bool = False
) -> MinifyConfig | None:
    """Run the standard minify-CLI prelude.

    Compiles the user's app (so dynamic states register) and loads
    ``minify.json``. Exits the CLI with an error when the file is required
    but missing, or when it exists but is malformed.

    Args:
        require_exists: When ``True`` (default), missing ``minify.json`` is
            a fatal error. When ``False``, returns ``None`` instead.
        for_json: Whether the command writes a machine-readable document, in
            which case stdout is claimed before the app logs anything.

    Returns:
        The parsed config, or ``None`` if ``require_exists`` is ``False`` and
        the file is absent.
    """
    from reflex.minify import _get_minify_json_path, _load_minify_config_uncached

    if for_json:
        log.reserve_stdout()
        # A real CLI process exits, but an in-process invocation (tests, an
        # embedder) would leave every later log write pointed at stderr.
        if (ctx := click.get_current_context(silent=True)) is not None:
            ctx.call_on_close(lambda: log.reserve_stdout(False))

    path = _get_minify_json_path()
    exists = path.exists()
    if require_exists and not exists:
        logger.error(f"{path} does not exist. Use 'reflex minify init' to create it.")
        raise SystemExit(1)

    # Loading the app runs arbitrary module-level code, which may write to
    # stdout directly; reserving only covers Reflex's own logging, so send
    # everything the import prints to stderr rather than into the document.
    with (
        contextlib.redirect_stdout(sys.stderr) if for_json else contextlib.nullcontext()
    ):
        _load_app_for_minify()

    if not exists:
        return None

    try:
        config = _load_minify_config_uncached(for_repair=True)
    except ValueError as e:
        logger.error(str(e))
        raise SystemExit(1) from e
    if config is None:
        logger.error(f"Failed to load {path}.")
        raise SystemExit(1)
    return config


@minify.command(name="init")
@loglevel_option
def minify_init():
    """Initialize minify.json with IDs for all states, events and vars."""
    from reflex.minify import (
        _EVENTS,
        _VARS,
        _get_minify_json_path,
        generate_minify_config,
        save_minify_config,
    )

    path = _get_minify_json_path()
    if path.exists():
        logger.error(
            f"{path} already exists. Use 'reflex minify sync' to update "
            "or delete the file to reinitialize."
        )
        raise SystemExit(1)

    _load_app_for_minify()
    config = generate_minify_config()
    save_minify_config(config)

    logger.info(
        f"Created {path} with {len(config['states'])} states, "
        f"{_count_members(config, _EVENTS)} events "
        f"and {_count_members(config, _VARS)} vars."
    )


@minify.command(name="sync")
@loglevel_option
@click.option(
    "--reassign-deleted",
    is_flag=True,
    help="Reassign IDs that are no longer in use (potentially breaking for existing clients).",
)
@click.option(
    "--prune",
    is_flag=True,
    help=(
        "Remove entries for states/events that no longer exist in code, "
        "freeing their IDs (potentially breaking for existing clients)."
    ),
)
def minify_sync(reassign_deleted: bool, prune: bool):
    """Synchronize minify.json with the current codebase.

    Adds new states, events and vars, optionally removes orphaned entries.
    """
    from reflex.minify import (
        _MEMBER_KINDS,
        _get_minify_json_path,
        save_minify_config,
        sync_minify_config,
    )

    existing_config = _open_minify_session()
    new_config = sync_minify_config(
        existing_config, reassign_deleted=reassign_deleted, prune=prune
    )
    save_minify_config(new_config)

    logger.info(f"Updated {_get_minify_json_path()}:")
    logger.info(
        f"  States: {len(existing_config['states'])} -> {len(new_config['states'])}"
    )
    for kind in _MEMBER_KINDS:
        logger.info(
            f"  {kind.key.capitalize()}: {_count_members(existing_config, kind)} "
            f"-> {_count_members(new_config, kind)}"
        )


@minify.command(name="validate")
@loglevel_option
def minify_validate():
    """Validate minify.json against the current codebase.

    Checks for duplicate IDs, missing entries, and orphaned entries.
    """
    from reflex.minify import _get_minify_json_path, validate_minify_config

    config = _open_minify_session()
    errors, warnings, missing = validate_minify_config(config)

    if errors:
        logger.error("Errors found:")
        for error in errors:
            logger.error(f"  - {error}")

    if warnings:
        logger.warning("Warnings:")
        for warning in warnings:
            logger.warning(f"  - {warning}")

    if missing:
        logger.warning("Missing entries (in code but not in config):")
        for entry in missing:
            logger.warning(f"  - {entry}")

    if errors or missing:
        raise SystemExit(1)
    logger.info(f"{_get_minify_json_path()} is valid and up-to-date.")


@minify.command(name="list")
@loglevel_option
@click.option(
    "--json",
    "output_json",
    is_flag=True,
    help="Output as JSON.",
)
def minify_list(output_json: bool):
    """Print the state tree with IDs and minified names."""
    from typing import TypedDict

    from reflex.minify import _EVENTS, _VARS, get_state_full_path
    from reflex.state import BaseState, State

    class EventHandlerData(TypedDict):
        """Type for event handler data in state tree."""

        name: str
        event_id: str | None  # The minified name (e.g., "a", "ba") or None

    class StateVarData(TypedDict):
        """Type for var data in state tree."""

        name: str
        var_id: str | None  # The minified name (e.g., "a", "ba") or None

    class StateTreeData(TypedDict):
        """Type for state tree data."""

        name: str
        full_path: str
        state_id: str | None  # The minified name (e.g., "a", "ba") or None
        event_handlers: list[EventHandlerData]
        vars: list[StateVarData]
        substates: list[StateTreeData]

    # CLI inspection shows config contents regardless of env var settings.
    config = _open_minify_session(require_exists=False, for_json=output_json)
    states_map = config["states"] if config else {}

    def member_ids(
        kind: _MemberKind, state_cls: type[BaseState], state_path: str
    ) -> list[tuple[str, str | None]]:
        """List a state's members of one kind with their ids.

        Args:
            kind: The kind of member.
            state_cls: The state.
            state_path: The state's config path.

        Returns:
            ``(name, id)`` pairs sorted by name.
        """
        ids = config[kind.key].get(state_path, {}) if config else {}
        return [(name, ids.get(name)) for name in sorted(kind.names(state_cls))]

    def build_state_tree(state_cls: type[BaseState]) -> StateTreeData:
        """Recursively build state tree data.

        Args:
            state_cls: The state class to build the tree for.

        Returns:
            A dictionary containing the state tree data.
        """
        state_path = get_state_full_path(state_cls)
        state_entry = states_map.get(state_path)

        return {
            "name": state_cls.__name__,
            "full_path": state_path,
            "state_id": state_entry["id"] if state_entry is not None else None,
            "event_handlers": [
                {"name": name, "event_id": event_id}
                for name, event_id in member_ids(_EVENTS, state_cls, state_path)
            ],
            "vars": [
                {"name": name, "var_id": var_id}
                for name, var_id in member_ids(_VARS, state_cls, state_path)
            ],
            "substates": [
                build_state_tree(substate)
                for substate in sorted(
                    state_cls.get_substates(), key=lambda s: s.__name__
                )
            ],
        }

    def labeled(name: str, member_id: str | None) -> str:
        """Show a name with the id it is minified to, if any.

        Args:
            name: The Python name.
            member_id: The minified id, or ``None``.

        Returns:
            The label to print.
        """
        return name if member_id is None else f'{name} -> "{member_id}"'

    def print_state_tree(
        state_data: StateTreeData, prefix: str = "", is_last: bool = True
    ):
        """Print a state and its children as a tree.

        Args:
            state_data: The state data dictionary.
            prefix: The prefix for indentation.
            is_last: Whether this is the last item in the current level.
        """
        connector = "`-- " if is_last else "|-- "
        click.echo(
            f"{prefix}{connector}{labeled(state_data['name'], state_data['state_id'])}"
        )

        # Calculate new prefix for children
        child_prefix = prefix + ("    " if is_last else "|   ")
        groups = [
            (title, group)
            for title, group in (
                (
                    "Event Handlers",
                    [(h["name"], h["event_id"]) for h in state_data["event_handlers"]],
                ),
                ("Vars", [(v["name"], v["var_id"]) for v in state_data["vars"]]),
            )
            if group
        ]
        substates = state_data["substates"]
        for group_index, (title, group) in enumerate(groups):
            has_more = bool(substates) or group_index < len(groups) - 1
            click.echo(f"{child_prefix}{'|' if has_more else '`'}-- {title}:")
            member_prefix = child_prefix + ("|   " if has_more else "    ")
            for i, (name, member_id) in enumerate(group):
                m_connector = "`-- " if i == len(group) - 1 else "|-- "
                click.echo(f"{member_prefix}{m_connector}{labeled(name, member_id)}")

        # Print substates recursively
        for i, substate in enumerate(substates):
            print_state_tree(substate, child_prefix, i == len(substates) - 1)

    tree_data = build_state_tree(State)

    if output_json:
        import json

        click.echo(json.dumps(tree_data, indent=2))
    else:
        if config is not None:
            click.echo("State Tree (minify.json loaded)")
        else:
            click.echo("State Tree (no minify.json)")
        print_state_tree(tree_data)


@minify.command(name="lookup")
@loglevel_option
@click.option(
    "--json",
    "output_json",
    is_flag=True,
    help="Output detailed info as JSON.",
)
@click.argument("minified_path")
def minify_lookup(output_json: bool, minified_path: str):
    """Lookup a state, event handler or var by its minified path (e.g., 'a.bU').

    Walks the state tree from the root to resolve each segment. The final
    segment may also be an event handler or var id of the state resolved so
    far, so an event name copied from the frontend resolves to its handler,
    and a delta key appended to its state's name to its var. States, events
    and vars minify independently, so every segment also matches its
    unminified name. The root state's own name is optional and may be given either way,
    so 'a.bU', 'a.a.bU' and 'reflex___state____state.a.bU' all resolve the
    same way; given alone it resolves to the root state itself.
    """
    from reflex_base.constants.state import FIELD_MARKER
    from reflex_base.registry import RegistrationContext

    from reflex.minify import (
        _EVENTS,
        _MEMBER_KINDS,
        _VARS,
        collect_all_states,
        get_state_full_path,
    )
    from reflex.state import State

    # How a member of each kind shows: its name's JSON key, how to read it, and
    # the flag that minifies it.
    presentation = {
        _EVENTS: ("handler", "an event handler", "REFLEX_MINIFY_EVENTS"),
        _VARS: ("var", "a var", "REFLEX_MINIFY_VARS"),
    }
    config = _open_minify_session(for_json=output_json)

    # Build lookup: full_path -> minified_id (None if no entry).
    path_to_id: dict[str, str | None] = {}
    for s in collect_all_states(State):
        path = get_state_full_path(s)
        entry = config["states"].get(path)
        path_to_id[path] = entry["id"] if entry is not None else None

    parts = minified_path.split(".")
    # Accept a path copied verbatim from the frontend, which leads with the
    # root state's own name; the lookup below walks from the root's children.
    # Both spellings are accepted so the result never depends on whether the
    # shell running the CLI has REFLEX_MINIFY_STATES set.
    root_names = {
        RegistrationContext.default_state_name(State),
        path_to_id[get_state_full_path(State)],
    }
    # A lone root segment is a lookup of the root state itself, not a prefix
    # with nothing behind it; states and events minify independently, so it
    # may name a root event handler as well.
    leads_with_root = parts[0] in root_names
    root_only = leads_with_root and len(parts) == 1
    if leads_with_root and not root_only:
        parts = parts[1:]

    result_parts: list[dict[str, str | None]] = []
    current = State
    last_index = len(parts) - 1

    for index, part in enumerate(parts):
        # Find the child of the previous match whose minified id or default
        # name is ``part``.
        found = (
            State
            if root_only
            else next(
                (
                    c
                    for c in current.get_substates()
                    if part
                    in (
                        path_to_id.get(get_state_full_path(c)),
                        RegistrationContext.default_state_name(c),
                    )
                ),
                None,
            )
        )
        # An event name copied from the frontend ends in a handler id (or the
        # handler's own name) of the state resolved so far, not a substate id;
        # likewise a var key copied from a delta, appended to its state's name.
        current_path = get_state_full_path(current)
        owner = f"{current._get_source_module()}.{current.__name__}"
        members: list[tuple[_MemberKind, str, str | None]] = []
        if index == last_index:
            for kind in _MEMBER_KINDS:
                names = kind.names(current)
                ids = config[kind.key].get(current_path, {})
                # Only live members: ``sync`` keeps a deleted one's id reserved,
                # and a config ``validate`` rejects can give several the same id.
                holders = sorted(
                    name for name, member_id in ids.items() if member_id == part
                )
                matches = [name for name in holders if name in names]
                if len(matches) > 1 and not output_json:
                    logger.warning(
                        f"{', '.join(matches)} of {owner} share the id '{part}', so "
                        "all but one are unreachable. Run 'reflex minify sync' to "
                        "reassign them."
                    )
                deleted = [name for name in holders if name not in matches]
                if deleted and not output_json:
                    logger.warning(
                        f"'{part}' is also the id minify.json keeps reserved for "
                        f"deleted {', '.join(deleted)} of {owner}, which an older "
                        "frontend may still send."
                    )
                # With this kind's minification off the wire carries names, so
                # the segment may also name a member other than the id's holders.
                named = next(
                    (
                        name
                        for name in (part, part.removesuffix(FIELD_MARKER))
                        if name in names
                    ),
                    None,
                )
                if named is not None and named not in matches:
                    if matches and not output_json:
                        logger.warning(
                            f"Segment '{part}' is the id of {', '.join(matches)} of "
                            f"{owner} with {presentation[kind][2]} on, but names "
                            f"{named} with it off; showing both."
                        )
                    matches.append(named)
                members.extend((kind, name, ids.get(name)) for name in matches)
        if found is None and not members:
            wanted = "state, event handler or var" if index == last_index else "state"
            logger.error(
                f"No {wanted} found for minified segment '{part}' in path '{minified_path}'"
            )
            raise SystemExit(1)

        if found is not None:
            result_parts.append({
                "kind": "state",
                "minified": part,
                # ``part`` may be the unminified name, so report the id from
                # the config; ``None`` when the state has no entry.
                "state_id": path_to_id.get(get_state_full_path(found)),
                "module": found._get_source_module(),
                "class": found.__name__,
                "full_path": get_state_full_path(found),
            })
        # JSON readers see the ambiguity as several entries for one segment;
        # several members of one kind were warned about above.
        readings = (["a state"] if found is not None else []) + [
            *dict.fromkeys(presentation[kind][1] for kind, _, _ in members)
        ]
        if len(readings) > 1 and not output_json:
            logger.warning(
                f"Segment '{part}' is the id of {' and of '.join(readings)} of "
                f"{owner}; showing each."
            )
        for kind, member, member_id in members:
            name_key = presentation[kind][0]
            result_parts.append({
                "kind": kind.label,
                "minified": part,
                f"{kind.label}_id": member_id,
                "module": current._get_source_module(),
                "class": current.__name__,
                name_key: member,
                "full_path": f"{current_path}.{member}",
            })
        if found is not None:
            current = found

    if output_json:
        import json

        click.echo(json.dumps(result_parts, indent=2))
    else:
        # Simple output: module.ClassName, plus .handler or .var for a member.
        for info in result_parts:
            line = f"{info['module']}.{info['class']}"
            if info["kind"] == "event":
                line += f".{info['handler']}"
            elif info["kind"] == "var":
                line += f".{info['var']}"
            click.echo(line)


_COMPONENT_REMOVED = (
    "`reflex component` was removed in Reflex 0.10. Wrap React components "
    "directly in your app (https://reflex.dev/docs/wrapping-react/overview/) "
    "and start reusable component packages from the component template: "
    "https://github.com/reflex-dev/component-template"
)


@cli.command(
    name="component",
    hidden=True,
    help=_COMPONENT_REMOVED,
    context_settings={"ignore_unknown_options": True},
)
@click.argument("args", nargs=-1, type=click.UNPROCESSED)
def component(args: tuple[str, ...]):
    """Point users of the removed component CLI at its replacement.

    Accepts any subcommand and flags so `reflex component init`, `build`,
    `share`, and `install` all land here instead of a "No such command" error.

    Args:
        args: The removed subcommand and its flags, ignored.

    Raises:
        Exit: Always, after reporting where the component workflow moved.
    """
    logger.error(_COMPONENT_REMOVED)
    raise click.exceptions.Exit(1)


cli.add_command(
    _LazyCommand(
        "deploy",
        "reflex_cli.v2.deploy:deploy",
        help="Deploy the app to the Reflex hosting service.",
        optional=True,
    )
)
cli.add_command(
    _LazyCommand(
        "cloud",
        "reflex_cli.v2.deployments:hosting_cli",
        help="The Hosting CLI.",
        optional=True,
        convert_typer=True,
    )
)

cli.add_command(db_cli, name="db")
cli.add_command(script_cli, name="script")

if __name__ == "__main__":
    cli()
