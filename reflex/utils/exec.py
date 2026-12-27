"""Everything regarding execution of the built app."""

from __future__ import annotations

import contextlib
import functools
import gc
import hashlib
import importlib.util
import json
import logging
import os
import platform
import re
import socket
import subprocess
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple, TypedDict

import click
from reflex_base import constants
from reflex_base.config import get_config
from reflex_base.constants.base import LogLevel
from reflex_base.environment import environment
from reflex_base.telemetry_context import CompileTrigger
from reflex_base.utils import console, log
from reflex_base.utils.decorator import once
from reflex_base.utils.exceptions import EnvironmentVarValueError
from reflex_base.utils.process_tree import stop_process_tree

from reflex.utils import path_ops
from reflex.utils.misc import get_module_path
from reflex.utils.prerequisites import get_web_dir

logger = logging.getLogger(__name__)

# The frontend dev server process, stopped by `reflex run` when it unwinds.
frontend_process = None
_frontend_process_lock = threading.Lock()
_frontend_shutting_down = False
# Seconds the frontend tree gets to exit on SIGTERM before SIGKILL.
_FRONTEND_STOP_TIMEOUT = 5

DEV_BACKEND_RELOAD_MARKER = ".reflex_dev_backend_started"
_GRANIAN_RESPAWN_ENV = "GRANIAN_RESPAWN_FAILED_WORKERS"


def get_dev_backend_reload_marker() -> Path:
    """Get the marker path for dev backend reload-capable worker starts.

    Returns:
        The path to the reload marker.
    """
    return get_web_dir() / DEV_BACKEND_RELOAD_MARKER


def reset_dev_backend_reload_marker() -> None:
    """Remove the reload marker at the start of a fresh dev backend session."""
    with contextlib.suppress(OSError):
        get_dev_backend_reload_marker().unlink(missing_ok=True)


def get_backend_compile_trigger() -> CompileTrigger:
    """Determine the compile trigger and claim the dev backend reload marker.

    Atomically creates the marker so a failed first compile is still treated
    as the first worker boot: the next worker (after the user fixes the
    error) will see the marker and report ``hot_reload``. If the marker
    cannot be created (e.g. permission error, missing parent dir), falls
    back to ``backend_startup``.

    Returns:
        ``"backend_startup"`` for non-dev startups and the first dev
        reload-capable worker boot, ``"hot_reload"`` for subsequent boots.
    """
    if not environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE.get():
        return "backend_startup"
    try:
        os.close(os.open(get_dev_backend_reload_marker(), os.O_CREAT | os.O_EXCL))
    except FileExistsError:
        return "hot_reload"
    except OSError:
        pass
    return "backend_startup"


def get_package_json_and_hash(package_json_path: Path) -> tuple[PackageJson, str]:
    """Get the content of package.json and its hash.

    Args:
        package_json_path: The path to the package.json file.

    Returns:
        A tuple containing the content of package.json as a dictionary and its SHA-256 hash.
    """
    with package_json_path.open(encoding="utf-8") as file:
        json_data = json.load(file)

    # Calculate the hash
    json_string = json.dumps(json_data, sort_keys=True)
    hash_object = hashlib.sha256(json_string.encode())
    return (json_data, hash_object.hexdigest())


def _read_package_json_and_hash(
    package_json_path: Path,
) -> tuple[PackageJson, str] | None:
    """Get the content of package.json and its hash, if it can be read.

    ``reflex init`` empties ``.web`` and writes package.json afresh, so a running
    frontend can find it missing or partly written.

    Args:
        package_json_path: The path to the package.json file.

    Returns:
        The content and hash as from get_package_json_and_hash, or None when the
        file cannot be read or its dependency sections cannot be compared.
    """
    try:
        content, digest = get_package_json_and_hash(package_json_path)
    except (OSError, ValueError):
        return None

    if not isinstance(content, dict) or not all(
        isinstance(content.get(section, {}), dict)
        for section in ("dependencies", "devDependencies")
    ):
        return None
    return content, digest


class PackageJson(TypedDict):
    """package.json content."""

    dependencies: dict[str, str]
    devDependencies: dict[str, str]


class Change(NamedTuple):
    """A named tuple to represent a change in package dependencies."""

    added: set[str]
    removed: set[str]


def format_change(name: str, change: Change) -> str:
    """Format the change for display.

    Args:
        name: The name of the change (e.g., "dependencies" or "devDependencies").
        change: The Change named tuple containing added and removed packages.

    Returns:
        A formatted string representing the changes.
    """
    if not change.added and not change.removed:
        return ""
    added_str = ", ".join(sorted(change.added))
    removed_str = ", ".join(sorted(change.removed))
    change_str = f"{name}:\n"
    if change.added:
        change_str += f"  Added: {added_str}\n"
    if change.removed:
        change_str += f"  Removed: {removed_str}\n"
    return change_str.strip()


def get_different_packages(
    old_package_json_content: PackageJson,
    new_package_json_content: PackageJson,
) -> tuple[Change, Change]:
    """Get the packages that are different between two package JSON contents.

    Args:
        old_package_json_content: The content of the old package JSON.
        new_package_json_content: The content of the new package JSON.

    Returns:
        A tuple containing two `Change` named tuples:
        - The first `Change` contains the changes in the `dependencies` section.
        - The second `Change` contains the changes in the `devDependencies` section.
    """

    def get_changes(old: dict[str, str], new: dict[str, str]) -> Change:
        """Get the changes between two dictionaries.

        Args:
            old: The old dictionary of packages.
            new: The new dictionary of packages.

        Returns:
            A `Change` named tuple containing the added and removed packages.
        """
        old_keys = set(old.keys())
        new_keys = set(new.keys())
        added = new_keys - old_keys
        removed = old_keys - new_keys
        return Change(added=added, removed=removed)

    dependencies_change = get_changes(
        old_package_json_content.get("dependencies", {}),
        new_package_json_content.get("dependencies", {}),
    )
    dev_dependencies_change = get_changes(
        old_package_json_content.get("devDependencies", {}),
        new_package_json_content.get("devDependencies", {}),
    )

    return dependencies_change, dev_dependencies_change


def notify_frontend(url: str, backend_present: bool):
    """Output a string notifying where the frontend is running.

    Args:
        url: The URL where the frontend is running.
        backend_present: Whether the backend is present.
    """
    console.print(
        f"App running at: [bold green]{url.rstrip('/')}/[/bold green]{' (Frontend-only mode)' if not backend_present else ''}"
    )


def notify_backend(host: str | None = None):
    """Output a string notifying where the backend is running.

    Args:
        host: The backend host. If not provided, falls back to the config value.
    """
    config = get_config()
    effective_host = host if host is not None else config.backend_host
    console.print(
        f"Backend running at: [bold green]http://{effective_host}:{config.backend_port}[/bold green]"
    )


_DEV_CONDITION_FLAG = "--conditions=development"


def _with_development_condition(environ: Mapping[str, str]) -> dict[str, str]:
    """Copy an environment with the `development` export condition enabled.

    react-router's dev CLI requires the condition and relaunches itself to
    enable it. Setting it up front skips that relaunch under node, which reads
    NODE_OPTIONS. Bun applies neither NODE_OPTIONS nor BUN_OPTIONS to the
    process it spawns for a package script, so `_frontend_dev_command` passes
    the condition to bun as a flag instead. The setting does not leak into the
    parent process.

    Args:
        environ: The base environment.

    Returns:
        A copy of the environment with the flag merged into NODE_OPTIONS.
    """
    env = dict(environ)
    existing = env.get("NODE_OPTIONS", "")
    if _DEV_CONDITION_FLAG not in existing.split():
        env["NODE_OPTIONS"] = f"{existing} {_DEV_CONDITION_FLAG}".strip()
    return env


def _frontend_dev_command() -> list[str]:
    """Build the command that starts the frontend dev server.

    Node runs the package.json `dev` script and takes the `development`
    condition from NODE_OPTIONS. Without a supported node, bun is the runtime
    and ignores that variable, leaving react-router's dev CLI to relaunch
    itself with the condition, which fails on Windows. When bun is the
    runtime, bun runs the CLI directly with the condition as a flag, so the
    CLI never relaunches.

    Returns:
        The command to run from the web directory.
    """
    from reflex.utils import js_runtimes

    executor = js_runtimes.get_js_package_executor(raise_on_none=True)[0]
    if js_runtimes.check_node_version() or executor[0] != str(path_ops.get_bun_path()):
        return [*executor, "run", "dev"]
    return [
        executor[0],
        _DEV_CONDITION_FLAG,
        "run",
        "--bun",
        *constants.PackageJson.Commands.DEV.split(),
    ]


# Session signing keys, which only the backend may read.
_BACKEND_SECRET_ENV_VARS = (
    environment.REFLEX_SECRET_KEY.name,
    environment.REFLEX_GENERATED_SECRET_KEY.name,
)


def frontend_env(environ: Mapping[str, str]) -> dict[str, str]:
    """Build the environment for the frontend toolchain processes.

    Rolldown, which vite and react-router run for dependency pre-bundling and
    builds, allocates through mimalloc. Disabling eager arena commit keeps the
    memory it touches during pre-bundling from staying resident for the life of
    the dev server or build. A value already present in ``environ`` wins.

    The backend's session secret keys are left out, so no frontend output can
    depend on them.

    Args:
        environ: The base environment.

    Returns:
        A copy of the environment for the vite/react-router processes.
    """
    env = {"MIMALLOC_ARENA_EAGER_COMMIT": "0", **environ, "NO_COLOR": "1"}
    for name in _BACKEND_SECRET_ENV_VARS:
        env.pop(name, None)
    return env


# run_process_and_launch_url is assumed to be used
# only to launch the frontend
# If this is not the case, might have to change the logic
def run_process_and_launch_url(run_command: list[str], backend_present: bool = True):
    """Run the process and launch the URL.

    Args:
        run_command: The command to run.
        backend_present: Whether the backend is present.
    """
    from reflex.utils import processes

    json_file_path = get_web_dir() / constants.PackageJson.PATH
    last = _read_package_json_and_hash(json_file_path)
    process = None
    first_run = True

    while True:
        if process is None:
            kwargs: dict[str, Any] = {
                "env": _with_development_condition(frontend_env(os.environ))
            }
            if constants.IS_WINDOWS and backend_present:
                kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # pyright: ignore [reportAttributeAccessIssue]
            process = processes.new_process(
                run_command,
                cwd=get_web_dir(),
                shell=constants.IS_WINDOWS,
                **kwargs,
            )
            global frontend_process
            with _frontend_process_lock:
                frontend_process = process
                launched_too_late = _frontend_shutting_down
            if launched_too_late:
                stop_process_tree(process, timeout=_FRONTEND_STOP_TIMEOUT)
        if process.stdout:
            for line in processes.stream_logs(
                "Starting frontend",
                process,
                expected_exit=lambda: _frontend_shutting_down,
            ):
                new = _read_package_json_and_hash(json_file_path)
                if new is not None and (last is None or new[1] != last[1]):
                    if last is not None:
                        dependencies_change, dev_dependencies_change = (
                            get_different_packages(last[0], new[0])
                        )
                        logger.info(
                            f"Detected changes in package.json.\n"
                            f"{format_change('Dependencies', dependencies_change)}"
                            f"{format_change('Dev Dependencies', dev_dependencies_change)}"
                        )
                    last = new

                match = re.search(constants.ReactRouter.FRONTEND_LISTENING_REGEX, line)
                if match:
                    if first_run:
                        url = match.group(1)

                        notify_frontend(url, backend_present)
                        if backend_present:
                            notify_backend()
                        first_run = False
                    else:
                        console.print("Frontend is restarting...")

        if process is not None:
            break  # while True


def run_frontend(root: Path, port: str, backend_present: bool = True):
    """Run the frontend.

    Args:
        root: The root path of the project.
        port: The port to run the frontend on.
        backend_present: Whether the backend is present.
    """
    from reflex.utils import js_runtimes

    # validate dependencies before run
    js_runtimes.validate_frontend_dependencies(init=False)

    # Run the frontend in development mode.
    console.rule("[bold green]App Running")
    os.environ["PORT"] = str(get_config().frontend_port if port is None else port)
    run_process_and_launch_url(_frontend_dev_command(), backend_present)


def notify_app_running():
    """Notify that the app is running."""
    console.rule("[bold green]App Running")


def _match_routable_page(router: Callable[[str], str | None], path: str) -> str | None:
    """Match a path against the app routes, excluding paths the frontend renders as 404.

    The compiler registers a synthetic ``404`` page, so a literal ``/404``
    request would otherwise count as routable and lose its 404 status. The
    router also aliases ``/index`` to the index page, which the frontend does
    not route, so only the bare root path counts as the index page.

    Args:
        router: The app route matcher.
        path: The request path.

    Returns:
        The matching route, or None when the path matches no route, only the
        404 page, or the index page through its ``/index`` alias.
    """
    route = router(path)
    if route == constants.Page404.SLUG or (
        route == constants.PageNames.INDEX_ROUTE and path.strip("/")
    ):
        return None
    return route


def get_routes_manifest_router() -> Callable[[str], str | None] | None:
    """Build a route matcher from the routes manifest written at compile time.

    Returns:
        A route matcher, or None when no manifest exists or it is not valid JSON.
    """
    from reflex.route import get_router

    manifest = get_web_dir() / constants.Dirs.ROUTES_MANIFEST
    try:
        routes = json.loads(manifest.read_text())
    except OSError:
        return None
    except ValueError as err:
        logger.warning(
            f"Ignoring invalid routes manifest {manifest} ({err}); dynamic routes "
            "without a prerendered file will be served with status 404."
        )
        return None
    return get_router(routes)


def get_frontend_mount(router: Callable[[str], str | None] | None = None):
    """Get a Starlette Mount for the compiled frontend static files.

    Args:
        router: Optional route matcher (e.g. ``app.router``) used to serve
            routable SPA paths with status 200 instead of 404. When None, a
            matcher is built from the compiled routes manifest if present.

    Returns:
        A Mount serving the compiled frontend static files.
    """
    from starlette.routing import Mount

    from reflex.utils import prerequisites
    from reflex.utils.precompressed_staticfiles import PrecompressedStaticFiles

    config = get_config()

    if router is None:
        router = get_routes_manifest_router()
    if router is not None:
        # The mount strips the frontend path, and the router matches paths
        # relative to it, so mount-relative request paths match as-is.
        router = functools.partial(_match_routable_page, router)

    static_dir = (
        prerequisites.get_web_dir()
        / constants.Dirs.STATIC
        / config.frontend_path.strip("/")
    ).resolve()

    return Mount(
        config.prepend_frontend_path("/"),
        app=PrecompressedStaticFiles(
            directory=static_dir,
            html=True,
            encodings=config.frontend_compression_formats,
            router=router,
        ),
        name="frontend",
    )


def _frontend_prod_app():
    """Create a Starlette app that serves the compiled frontend static files.

    Returns:
        A Starlette ASGI app serving static files.
    """
    from starlette.applications import Starlette

    return Starlette(routes=[get_frontend_mount()])


def run_frontend_prod(
    host: str, port: int, on_shutdown: Callable[[], None] | None = None
):
    """Run the frontend in production mode by serving compiled static files.

    Uses the same granian/uvicorn infrastructure as the backend.

    Args:
        host: The host to serve on.
        port: The port to serve on.
        on_shutdown: Called when granian begins to shut down, before it waits
            for its workers.
    """
    loglevel = get_config().loglevel.subprocess_level()

    if should_use_granian():
        run_granian_backend_prod(
            host,
            port,
            loglevel,
            app_target=f"{__name__}:_frontend_prod_app",
            on_shutdown=on_shutdown,
        )
    else:
        run_uvicorn_backend_prod(
            host, port, loglevel, app_target=f"{__name__}:_frontend_prod_app"
        )


def _uvicorn_can_serve_websockets() -> bool:
    """Whether a websocket protocol library uvicorn can use is installed.

    Returns:
        True if websockets or wsproto is importable.
    """
    return (
        importlib.util.find_spec("websockets") is not None
        or importlib.util.find_spec("wsproto") is not None
    )


@once
def _warn_about_uvicorn_websockets():
    """Warn when the selected uvicorn cannot serve websockets."""
    if not _uvicorn_can_serve_websockets():
        logger.warning(
            "Uvicorn has no websocket protocol library installed, so the default "
            "WebSocket transport will not connect. Install `reflex[uvicorn]` or "
            "use Granian (REFLEX_USE_GRANIAN=1)."
        )


@once
def _warn_user_about_uvicorn():
    logger.warning(
        "Using Uvicorn for backend as it is installed. This behavior will change in 0.8.0 to use Granian by default."
    )


def should_use_granian():
    """Whether to use Granian for backend.

    Returns:
        True if Granian should be used.
    """
    if environment.REFLEX_USE_GRANIAN.is_set():
        use_granian = environment.REFLEX_USE_GRANIAN.get()
        if not use_granian:
            # Asking for uvicorn explicitly is the likeliest way to end up
            # without a websocket library, so this check cannot live on the
            # auto-detect branch alone.
            _warn_about_uvicorn_websockets()
        return use_granian
    if (
        importlib.util.find_spec("uvicorn") is None
        or importlib.util.find_spec("gunicorn") is None
        # Granian is always installed and serves the event socket itself.
        or not _uvicorn_can_serve_websockets()
    ):
        return True
    _warn_user_about_uvicorn()
    return False


def get_app_module():
    """Get the app module for the backend.

    Returns:
        The app module for the backend.
    """
    return get_config().module


def _backend_app():
    """Load the config, then import the app and create its ASGI app.

    Backend workers import this factory instead of the app module, so the config
    exists before the app defines its State classes. A prod worker keeps the app
    for its whole life, so it then freezes the heap: full collections skip what
    the build left alive instead of walking it on every pass.

    Returns:
        The backend ASGI app.
    """
    app_module = importlib.import_module(get_app_module())
    asgi_app = getattr(app_module, constants.CompileVars.APP)()
    if is_prod_mode():
        # Collect first, so the build's garbage is freed rather than frozen.
        gc.collect()
        gc.freeze()
    return asgi_app


def get_app_instance():
    """Get the ASGI factory target for the backend workers.

    Returns:
        The ASGI factory target for the backend workers.
    """
    return f"{__name__}:_backend_app"


def get_app_file() -> Path:
    """Get the app file for the backend.

    Returns:
        The app file for the backend.

    Raises:
        ImportError: If the app module is not found.
    """
    current_working_dir = str(Path.cwd())
    if current_working_dir not in sys.path:
        # Add the current working directory to sys.path
        sys.path.insert(0, current_working_dir)
    app_module = get_app_module()
    module_path = get_module_path(app_module)
    if module_path is None:
        msg = f"Module {app_module} not found. Make sure the module is installed."
        raise ImportError(msg)
    return module_path


def get_app_instance_from_file() -> str:
    """Check that the app module exists, then get the backend worker target.

    Returns:
        The ASGI factory target for the backend workers.
    """
    get_app_file()
    return get_app_instance()


def run_backend(
    host: str,
    port: int,
    loglevel: constants.LogLevel = constants.LogLevel.ERROR,
    frontend_present: bool = False,
):
    """Run the backend.

    Args:
        host: The app host
        port: The app port
        loglevel: The log level.
        frontend_present: Whether the frontend is present.
    """
    web_dir = get_web_dir()
    # Only a backend running with a frontend needs to skip its own compile.
    # Backend-only runs must not leave this marker for the next full run.
    if web_dir.exists():
        nocompile = web_dir / constants.NOCOMPILE_FILE
        if frontend_present:
            nocompile.touch()
        else:
            nocompile.unlink(missing_ok=True)

    if not frontend_present:
        notify_backend(host)

    # Run the backend in development mode.
    if should_use_granian():
        # Fix the start method first so a backend-only run, which skips the
        # compile pool, preloads under the same rule as the reload worker.
        set_dev_start_method()
        # Forked workers inherit imported modules from the supervisor. Spawned
        # and forkserver workers do not, so preloading the app there only keeps
        # the full framework graph resident in the long-lived supervisor.
        if not environment.REFLEX_STRICT_HOT_RELOAD.get():
            import multiprocessing

            if multiprocessing.get_start_method() == "fork":
                from reflex_base.utils import serializers

                import reflex.app  # noqa: F401

                serializers._prepare_serializers_for_fork()

        run_granian_backend(host, port, loglevel)
    else:
        run_uvicorn_backend(host, port, loglevel)


def _has_child_file(directory: Path, file_name: str) -> bool:
    """Check if a directory has a child file with the given name.

    Args:
        directory: The directory to check.
        file_name: The name of the file to look for.

    Returns:
        True if the directory has a child file with the given name, False otherwise.
    """
    return any(child_file.name == file_name for child_file in directory.iterdir())


def get_reload_paths() -> Sequence[Path]:
    """Get the reload paths for the backend.

    Returns:
        The reload paths for the backend.

    Raises:
        RuntimeError: If the `__init__.py` file is found in the app root directory.
    """
    override_dirs = tuple(
        map(Path.absolute, environment.REFLEX_HOT_RELOAD_OVERRIDE_PATHS.get())
    )

    if override_dirs:
        logger.debug(f"Reload paths (override): {list(map(str, override_dirs))}")
        return override_dirs

    config = get_config()
    reload_paths = [Path.cwd()]
    app_module = config.module
    module_path = get_module_path(app_module)
    if module_path is not None:
        module_path = module_path.parent

        while module_path.parent.name and _has_child_file(module_path, "__init__.py"):
            if (
                _has_child_file(module_path, "rxconfig.py")
                and module_path == Path.cwd()
            ):
                init_file = module_path / "__init__.py"
                init_file_content = init_file.read_text()
                if init_file_content.strip():
                    msg = "There should not be an `__init__.py` file in your app root directory"
                    raise RuntimeError(msg)
                logger.warning(
                    "Removing `__init__.py` file in the app root directory. "
                    "This file can cause issues with module imports. "
                )
                init_file.unlink()
                break

            # go up a level to find dir without `__init__.py` or with `rxconfig.py`
            module_path = module_path.parent

        reload_paths = [module_path]

    include_dirs = tuple(
        map(Path.absolute, environment.REFLEX_HOT_RELOAD_INCLUDE_PATHS.get())
    )
    # A path that does not exist excludes nothing, and samefile raises on it.
    exclude_dirs = tuple(
        path
        for path in map(
            Path.absolute, environment.REFLEX_HOT_RELOAD_EXCLUDE_PATHS.get()
        )
        if path.exists()
    )

    def is_excluded_by_default(path: Path) -> bool:
        if path.is_dir():
            if path.name.startswith("."):
                # exclude hidden directories
                return True
            if path.name.startswith("__"):
                # ignore things like __pycache__
                return True
        return path.name in (
            ".gitignore",
            "uploaded_files",
            constants.Bun.ROOT_LOCKFILE_DIR,
        )

    reload_paths = (
        tuple(
            path.absolute()
            for dir in reload_paths
            for path in dir.iterdir()
            if not is_excluded_by_default(path)
        )
        + include_dirs
    )

    if exclude_dirs:
        reload_paths = tuple(
            path
            for path in reload_paths
            if all(not path.samefile(exclude) for exclude in exclude_dirs)
        )

    logger.debug(f"Reload paths: {list(map(str, reload_paths))}")

    return reload_paths


def run_uvicorn_backend(host: str, port: int, loglevel: LogLevel):
    """Run the backend in development mode using Uvicorn.

    Args:
        host: The app host
        port: The app port
        loglevel: The log level.
    """
    import uvicorn

    reset_dev_backend_reload_marker()
    environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE.set(True)

    uvicorn.run(
        app=f"{get_app_instance()}",
        factory=True,
        host=host,
        port=port,
        log_level=loglevel.value,
        reload=True,
        reload_dirs=list(map(str, get_reload_paths())),
        # uvicorn's reload filter defaults to *.py only, so markdown/data edits
        # would never trigger a reload; include the content suffixes too.
        reload_includes=(
            ["*.py", "*.md", "*.mdx"]
            if environment.REFLEX_COMPILE_CACHE.get()
            else ["*.py"]
        ),
        reload_delay=0.1,
        **uvicorn_websocket_options(),
    )


def _uvicorn_ws_max_size() -> int:
    """Websocket message size limit for uvicorn.

    Never below uvicorn's 16 MiB default, so unrelated websocket endpoints
    keep working; raised when the Reflex policy limit needs more.

    Returns:
        The message size limit in bytes.
    """
    return max(environment.REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE.get(), 16 * 1024 * 1024)


def uvicorn_websocket_options() -> dict[str, Any]:
    """The app's websocket policy as uvicorn settings.

    Every uvicorn launch path applies these, including the gunicorn worker
    class, which is how the production server receives options gunicorn itself
    does not forward.

    Returns:
        The uvicorn configuration keyword arguments.
    """
    return {
        "ws_max_size": _uvicorn_ws_max_size(),
        "ws_per_message_deflate": environment.REFLEX_SOCKET_PER_MESSAGE_DEFLATE.get(),
    }


def _uvicorn_websocket_args() -> list[str]:
    """The app's websocket policy as uvicorn command line arguments.

    Returns:
        The command line arguments.
    """
    options = uvicorn_websocket_options()
    return [
        *("--ws-max-size", str(options["ws_max_size"])),
        # A BOOLEAN-valued option, not a flag: uvicorn rejects --no-... forms.
        *(
            "--ws-per-message-deflate",
            str(options["ws_per_message_deflate"]).lower(),
        ),
    ]


HOTRELOAD_IGNORE_EXTENSIONS = (
    "txt",
    "toml",
    "sqlite",
    "yaml",
    "yml",
    "json",
    "sh",
    "bash",
    "log",
    "db",
)

HOTRELOAD_IGNORE_PATTERNS = (
    *[rf"^.*\.{ext}$" for ext in HOTRELOAD_IGNORE_EXTENSIONS],
    r"^[^\.]*$",  # Ignore files without an extension
)


def _granian_log_dictconfig() -> dict[str, Any] | None:
    """Get the Granian logging config override for the active log mode.

    Granian replaces top-level keys of its default config, so both of its
    handlers are redefined.

    Returns:
        A config routing Granian records through the JSON handler in JSON
        mode, otherwise None to keep the Granian defaults.
    """
    if not log.is_json_mode():
        return None
    json_handler = {"()": "reflex_base.utils.log.JsonHandler"}
    return {"handlers": {"console": json_handler, "access": json_handler}}


# The largest websocket frame Granian receives; it drops larger ones, with no
# setting to raise the limit.
_GRANIAN_MAX_FRAME_SIZE = 16 * 1024 * 1024


def _cap_message_size_for_granian():
    """Lower the message size limit to what Granian can receive.

    The limit is advertised to clients, which size what they send by it; a
    message Granian drops is lost with the socket. Lowered in the environment,
    so the workers it spawns read the capped value too.
    """
    configured = environment.REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE.get()
    if configured <= _GRANIAN_MAX_FRAME_SIZE:
        return
    logger.warning(
        f"REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE is {configured} bytes, but Granian "
        f"drops websocket frames over {_GRANIAN_MAX_FRAME_SIZE} bytes; capping "
        "it there. Run uvicorn (`reflex[uvicorn]`, REFLEX_USE_GRANIAN=0) for "
        "larger messages."
    )
    os.environ[environment.REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE.name] = str(
        _GRANIAN_MAX_FRAME_SIZE
    )


def run_granian_backend(host: str, port: int, loglevel: LogLevel):
    """Run the backend in development mode using Granian.

    Args:
        host: The app host
        port: The app port
        loglevel: The log level.
    """
    import multiprocessing

    logger.debug("Using Granian for backend")
    _cap_message_size_for_granian()

    set_dev_start_method()

    from granian.constants import Interfaces
    from granian.log import LogLevels
    from granian.net import SocketSpec  # pyright: ignore[reportPrivateImportUsage]
    from granian.server import Server as Granian
    from reflex_base.environment import _load_dotenv_from_env

    class ParentBoundGranian(Granian):  # pyright: ignore[reportGeneralTypeIssues]
        """Granian server that binds the listen socket in the supervisor.

        On Linux each worker otherwise binds only after loading the app, so
        requests during a reload are refused. With the supervisor holding the
        socket they wait in the accept backlog for the new worker.

        The socket is released again whenever no worker is left to serve it --
        a worker that died on its own (an app module that raises on import), or
        the supervisor shutting down -- so that clients are refused right away
        instead of waiting in the accept backlog. The next worker spawn
        re-creates it.
        """

        def __init__(self, *args, **kwargs):
            """Create the supervisor.

            Args:
                args: Positional arguments for the Granian server.
                kwargs: Keyword arguments for the Granian server.
            """
            super().__init__(*args, **kwargs)
            self._socket_lock = threading.RLock()
            self._spawn_count = 0

        def _init_shared_socket(self):
            """Bind the listening socket in the supervisor process."""
            self._ssp = SocketSpec(self.bind_addr, self.bind_port, self.backlog)
            self._shd = self._ssp.build()
            self._sfd = self._shd.get_fd()
            self._ssp = None
            sock = socket.socket(fileno=self._sfd)
            sock.set_inheritable(True)
            self._sso = sock
            # Resolve port 0 so a re-created socket keeps the same port.
            self.bind_port = sock.getsockname()[1]

        def _shared_socket_is_open(self) -> bool:
            """Report whether the supervisor still holds the listening socket.

            Returns:
                Whether the listening socket is open.
            """
            return self._sso is not None and self._sso.fileno() >= 0

        def _close_shared_socket(self):
            """Release the listening socket, so the port refuses connections."""
            with self._socket_lock:
                if not self._shared_socket_is_open():
                    return
                # The socket object and granian's SocketHolder wrap the same
                # handle, which must be closed exactly once: by dropping the
                # holder on Windows, and by the socket object elsewhere, where
                # the holder never closes it. The released object stays in
                # place for granian to detach on shutdown.
                if constants.IS_WINDOWS:
                    self._sso.detach()
                else:
                    self._sso.close()
                self._shd = self._sfd = None

        def _release_socket_unless_served(self, wrk: Any, spawn_count: int):
            """Release the socket when an exited worker leaves nobody serving.

            Workers stopped by the supervisor keep the socket bound: their
            replacement is already on its way and requests should queue for it.

            Args:
                wrk: The worker that exited.
                spawn_count: The spawn counter when that worker was created.
            """
            if wrk.interrupt_by_parent:
                return
            with self._socket_lock:
                if spawn_count == self._spawn_count and not any(
                    worker.is_alive() for worker in self.wrks
                ):
                    self._close_shared_socket()

        def _spawn_worker(self, idx: int, target: Any, callback_loader: Any):
            """Spawn a worker, re-creating the socket if it has been released.

            Args:
                idx: The index of the worker.
                target: The worker entrypoint.
                callback_loader: The loader for the ASGI app.

            Returns:
                The spawned worker.
            """
            with self._socket_lock:
                if not self._shared_socket_is_open():
                    self._init_shared_socket()
                self._spawn_count += 1
                spawn_count = self._spawn_count
                wrk = super()._spawn_worker(
                    idx=idx, target=target, callback_loader=callback_loader
                )
            granian_watcher = wrk._watcher

            def watcher():
                wrk.inner.join()
                self._release_socket_unless_served(wrk, spawn_count)
                # A worker process exits 0 from its own SIGINT/SIGTERM handler,
                # possibly before the supervisor, blocked in the reloader, has
                # handled the same signal: give it a moment to catch up before
                # reporting the exit as unexpected. Thread workers have no exit
                # code and keep granian's handling.
                exitcode = getattr(wrk.inner, "exitcode", None)
                if exitcode != 0 or not self.main_loop_interrupt.wait(1):
                    granian_watcher()

            wrk._watcher = watcher
            return wrk

        def shutdown(self, exit_code: int = 0):
            """Release the listening socket, then shut the supervisor down.

            Granian only detaches the socket object, which leaves the port
            bound for as long as the supervisor process lives.

            Args:
                exit_code: The exit code to terminate with.
            """
            self._close_shared_socket()
            super().shutdown(exit_code)

    # The app itself is not imported here: the reload worker must load it
    # fresh on every restart. Only the framework pages are shared.
    # The supervisor forks again on every reload; the run-dev event was sent
    # before this point and nothing in it sends telemetry afterwards.
    if multiprocessing.get_start_method() == "fork" and not _freeze_for_fork():
        logger.debug("A telemetry send is still running; spawning the worker.")
        multiprocessing.set_start_method("spawn", force=True)

    reset_dev_backend_reload_marker()
    environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE.set(True)

    granian_app = ParentBoundGranian(
        target=get_app_instance_from_file(),
        factory=True,
        address=host,
        port=port,
        interface=Interfaces.ASGI,
        log_level=LogLevels(loglevel.value),
        log_dictconfig=_granian_log_dictconfig(),
        reload=True,
        reload_paths=get_reload_paths(),
        reload_ignore_worker_failure=True,
        reload_ignore_patterns=HOTRELOAD_IGNORE_PATTERNS,
        reload_tick=100,
        workers_kill_timeout=2,
    )

    granian_app.on_reload(_load_dotenv_from_env)

    granian_app.serve()


def run_backend_prod(
    host: str,
    port: int,
    loglevel: constants.LogLevel = constants.LogLevel.ERROR,
    mount_frontend_compiled_app: bool = False,
    on_shutdown: Callable[[], None] | None = None,
):
    """Run the backend.

    Args:
        host: The app host
        port: The app port
        loglevel: The log level.
        mount_frontend_compiled_app: Whether to mount the compiled frontend app with the backend.
        on_shutdown: Called when granian, which runs in this process, begins
            to shut down, before it waits for its workers. Not forwarded to
            gunicorn or uvicorn: that server runs as a subprocess, so the
            parent's signal handlers stay installed.
    """
    environment.REFLEX_MOUNT_FRONTEND_COMPILED_APP.set(mount_frontend_compiled_app)

    if should_use_granian():
        run_granian_backend_prod(host, port, loglevel, on_shutdown=on_shutdown)
    else:
        run_uvicorn_backend_prod(host, port, loglevel)


def _get_backend_workers():
    from reflex.utils import processes

    return processes.get_num_workers()


def run_uvicorn_backend_prod(
    host: str, port: int, loglevel: LogLevel, app_target: str | None = None
):
    """Run the backend in production mode using Uvicorn.

    Args:
        host: The app host
        port: The app port
        loglevel: The log level.
        app_target: The ASGI app target to run. Defaults to the reflex app instance.

    Raises:
        SystemExit: If the server process exits with a non-zero failure code.
    """
    import os
    import shlex

    from reflex.utils import processes

    app_module = app_target or get_app_instance()

    if constants.IS_WINDOWS:
        command = [
            sys.executable,
            "-m",
            "uvicorn",
            *("--host", host),
            *("--port", str(port)),
            *("--workers", str(_get_backend_workers())),
            *_uvicorn_websocket_args(),
            "--factory",
            app_module,
        ]
    else:
        # Parse GUNICORN_CMD_ARGS for user overrides
        env_args = []
        if gunicorn_cmd_args := os.environ.get("GUNICORN_CMD_ARGS", ""):
            env_args = shlex.split(gunicorn_cmd_args)

        # Our default args, then env args (env args win on conflicts)
        command = [
            sys.executable,
            "-m",
            "gunicorn",
            "--preload",
            *(
                "--worker-class",
                "reflex.utils.uvicorn_worker.ReflexUvicornWorker",
            ),
            *("--threads", str(_get_backend_workers())),
            *("--bind", f"{host}:{port}"),
            *env_args,
            f"{app_module}()",
        ]

    command += [
        *("--log-level", loglevel.value),
    ]

    process = processes.new_process(
        command,
        show_logs=True,
        env={
            environment.REFLEX_SKIP_COMPILE.name: "true"
        },  # skip compile for prod backend
    )
    with process:
        while True:
            try:
                returncode = process.wait()
                break
            except (KeyboardInterrupt, SystemExit):
                # Forward SIGTERM so gunicorn stops its workers gracefully and
                # keep waiting; on Windows, console Ctrl-C already reached the
                # subprocess, and Popen.terminate() would hard-kill it.
                if not constants.IS_WINDOWS and process.poll() is None:
                    process.terminate()
    if returncode not in processes.accepted_return_codes():
        raise SystemExit(returncode if returncode > 0 else 128 - returncode)


def _backend_start_method() -> str | None:
    """Resolve the multiprocessing start method for backend workers.

    Returns:
        The start method to force, or None to keep the interpreter default.
    """
    if (method := environment.REFLEX_BACKEND_START_METHOD.get()) is not None:
        return method
    import multiprocessing

    # Python defaults to fork (<3.14) or forkserver (3.14+) on Linux and to
    # spawn elsewhere; only where fork is already the platform norm do we rely
    # on it so workers can share the supervisor's pages.
    if multiprocessing.get_start_method() in ("fork", "forkserver"):
        return "fork"
    return None


def set_dev_start_method() -> None:
    """Fix the multiprocessing start method for the development backend.

    An explicit ``REFLEX_BACKEND_START_METHOD`` wins; otherwise strict hot
    reload spawns workers and the platform rule of ``_backend_start_method``
    applies. Call this before the first child process starts, or a forkserver
    started for the compile pool stays alive for the whole session.
    """
    import multiprocessing

    if (
        environment.REFLEX_STRICT_HOT_RELOAD.get()
        and environment.REFLEX_BACKEND_START_METHOD.get() is None
    ):
        start_method = "spawn"
    else:
        start_method = _backend_start_method()
    if start_method is not None:
        multiprocessing.set_start_method(start_method, force=True)


def _freeze_for_fork() -> bool:
    """Stop the telemetry thread and freeze the heap before forking workers.

    Forking while the telemetry thread may hold a lock can deadlock the child.
    Without the freeze, worker GC passes write to the inherited objects'
    headers, which copies the shared pages private again.

    Returns:
        Whether forking is safe; False when a telemetry thread is still alive.
    """
    from reflex.utils import telemetry

    if not telemetry._shutdown_executor():
        return False
    gc.collect()
    gc.freeze()
    return True


def _preload_for_fork(app_target: str | None) -> bool:
    """Import the app in the supervisor so forked workers share its pages.

    Args:
        app_target: The ASGI app target; None means the reflex app, which is
            imported here. Any other target lives in an already-loaded module.

    Returns:
        Whether forking is safe; False when a telemetry thread is still alive.
    """
    from reflex_base.utils import serializers

    from reflex.utils import prerequisites

    if app_target is None:
        prerequisites.get_app()
    serializers._prepare_serializers_for_fork()
    # Nothing in the supervisor sends telemetry after this point, so no thread
    # exists at any later fork either (e.g. a worker respawn).
    return _freeze_for_fork()


def run_granian_backend_prod(
    host: str,
    port: int,
    loglevel: LogLevel,
    app_target: str | None = None,
    on_shutdown: Callable[[], None] | None = None,
):
    """Run the backend in production mode using Granian.

    Args:
        host: The app host
        port: The app port
        loglevel: The log level.
        app_target: The ASGI app target to run. Defaults to the reflex app instance.
        on_shutdown: Called when the server begins to shut down, before it
            waits for its workers.

    Raises:
        EnvironmentVarValueError: If GRANIAN_RESPAWN_FAILED_WORKERS is not a boolean.
    """
    import multiprocessing

    from granian.constants import Interfaces
    from granian.log import LogLevels
    from granian.server import Server

    logger.debug("Using Granian for backend")
    _cap_message_size_for_granian()

    if (start_method := _backend_start_method()) is not None:
        # Set before the preload so the app's import-time multiprocessing
        # objects use the requested context.
        multiprocessing.set_start_method(start_method, force=True)
        if start_method == "fork" and not _preload_for_fork(app_target):
            logger.debug("A telemetry send is still running; spawning workers.")
            multiprocessing.set_start_method("spawn", force=True)

    try:
        # Parse it as Granian's own CLI does, so every value Granian accepts works.
        respawn_failed_workers = click.BOOL.convert(
            os.getenv(_GRANIAN_RESPAWN_ENV, "true"), None, None
        )
    except click.BadParameter as err:
        msg = f"{_GRANIAN_RESPAWN_ENV}: {err.message}"
        raise EnvironmentVarValueError(msg) from None

    class Granian(Server):  # pyright: ignore[reportGeneralTypeIssues]
        """Granian server that reports the start of its shutdown."""

        def shutdown(self, exit_code: int = 0):
            """Report the shutdown, then stop the workers.

            Granian waits here for every worker to finish its lifespan
            cleanup, with its own signal handlers still installed.

            Args:
                exit_code: The exit code to terminate with.
            """
            # A signal sent to the process group stops the workers directly.
            # Granian counts a worker that exits before it terminates it as a
            # crash, which the time on_shutdown takes would otherwise allow.
            for wrk in self.wrks:
                wrk.interrupt_by_parent = True
            if on_shutdown is not None:
                on_shutdown()
            super().shutdown(exit_code)

    granian_app = Granian(
        target=app_target or get_app_instance_from_file(),
        factory=True,
        address=host,
        port=port,
        interface=Interfaces.ASGI,
        log_level=LogLevels(os.getenv("GRANIAN_LOG_LEVEL", loglevel.value)),
        log_dictconfig=_granian_log_dictconfig(),
        workers=int(os.getenv("GRANIAN_WORKERS", str(_get_backend_workers()))),
        # Granian otherwise stops the server when any one worker dies. It still
        # exits when a respawned worker dies again within a few seconds.
        respawn_failed_workers=respawn_failed_workers,
    )

    granian_app.serve()


def output_system_info():
    """Show system information if the loglevel is in DEBUG."""
    if not console.is_debug():
        return

    from reflex.utils import js_runtimes

    config = get_config()
    try:
        config_file = sys.modules[config.__module__].__file__
    except Exception:
        config_file = None

    console.rule("System Info")
    logger.debug(f"Config file: {config_file!r}")
    logger.debug(f"Config: {config}")

    dependencies = [
        f"[Reflex {constants.Reflex.VERSION} with Python {platform.python_version()} (PATH: {sys.executable})]",
        f"[Node {js_runtimes.get_node_version()} (Minimum: {constants.Node.MIN_VERSION}) (PATH:{path_ops.get_node_path()})]",
    ]

    system = platform.system()

    dependencies.append(
        f"[Bun {js_runtimes.get_bun_version()} (Minimum: {constants.Bun.MIN_VERSION}) (PATH: {path_ops.get_bun_path()})]"
    )

    if system == "Linux":
        os_version = platform.freedesktop_os_release().get("PRETTY_NAME", "Unknown")
    else:
        os_version = platform.version()

    dependencies.append(f"[OS {platform.system()} {os_version}]")

    for dep in dependencies:
        logger.debug(f"{dep}")

    logger.debug(
        f"Using package installer at: {js_runtimes.get_nodejs_compatible_package_managers(raise_on_none=False)}"
    )
    logger.debug(
        f"Using package executer at: {js_runtimes.get_js_package_executor(raise_on_none=False)}"
    )
    if system != "Windows":
        logger.debug(f"Unzip path: {path_ops.which('unzip')}")


def is_testing_env() -> bool:
    """Whether the app is running in a testing environment.

    Returns:
        True if the app is running in under pytest.
    """
    return constants.PYTEST_CURRENT_TEST in os.environ


def is_in_app_harness() -> bool:
    """Whether the app is running in the app harness.

    Returns:
        True if the app is running in the app harness.
    """
    return constants.APP_HARNESS_FLAG in os.environ


def is_prod_mode() -> bool:
    """Check if the app is running in production mode.

    Returns:
        True if the app is running in production mode or False if running in dev mode.
    """
    current_mode = environment.REFLEX_ENV_MODE.get()
    return current_mode == constants.Env.PROD


def should_prerender_routes() -> bool:
    """Check if the app should prerender routes.

    Returns:
        True if the app should prerender routes.
    """
    if not environment.REFLEX_SSR.is_set():
        return is_prod_mode()
    return environment.REFLEX_SSR.get()


def arbitrate_ssr(ssr: bool) -> bool:
    """Reconcile an --ssr flag value with the REFLEX_SSR environment variable.

    The environment variable wins when already set; otherwise the flag value
    is stored in the environment so worker subprocesses inherit it.

    Args:
        ssr: The flag value from the command line.

    Returns:
        The effective SSR setting.
    """
    if not environment.REFLEX_SSR.is_set():
        environment.REFLEX_SSR.set(ssr)
        return ssr
    return environment.REFLEX_SSR.get()


def get_compile_context() -> constants.CompileContext:
    """Check if the app is compiled for deploy.

    Returns:
        Whether the app is being compiled for deploy.
    """
    return environment.REFLEX_COMPILE_CONTEXT.get()
