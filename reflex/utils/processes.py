"""Process operations."""

from __future__ import annotations

import collections
import contextlib
import logging
import os
import signal
import socket
import subprocess
import sys
import threading
from collections.abc import Callable, Generator, Sequence
from concurrent import futures
from contextlib import closing
from pathlib import Path
from typing import Any, Literal, overload

from reflex_base import constants
from reflex_base.config import get_config
from reflex_base.environment import environment
from rich.markup import escape
from rich.progress import Progress

from reflex.utils import console, path_ops, prerequisites
from reflex.utils.registry import get_npm_registry

logger = logging.getLogger(__name__)

MAX_BACKEND_WORKERS = 8


def kill(pid: int):
    """Kill a process.

    Args:
        pid: The process ID.
    """
    os.kill(pid, signal.SIGTERM)


def process_title(label: str) -> str:
    """Build the process title shown by ``ps`` for a Reflex process role.

    Keep the title short, fixed, and path-free so it stays readable under
    ``python -m reflex``, avoids Windows path separators and non-UTF-8
    interpreter paths, never indexes ``sys.argv``, and fits within Linux's
    15-byte ``comm`` field for the standard Reflex roles.

    Args:
        label: The short role name, e.g. ``compiler``.

    Returns:
        The process title, e.g. ``reflex:compiler``.
    """
    return f"reflex:{label}"


def _import_setproctitle() -> Callable[[str], None] | None:
    """Import ``setproctitle`` with ``SPT_NOENV`` defaulted on.

    Setting ``SPT_NOENV=1`` before importing ``setproctitle`` keeps
    ``/proc/PID/environ`` intact on Linux so tools such as ``reflex-bench`` can
    still read environment markers from child processes.

    Returns:
        The ``setproctitle`` callable, or ``None`` if unavailable.
    """
    added_noenv = "SPT_NOENV" not in os.environ
    if added_noenv:
        os.environ["SPT_NOENV"] = "1"
    try:
        from setproctitle import setproctitle
    except ImportError:
        if added_noenv:
            os.environ.pop("SPT_NOENV", None)
        return None
    return setproctitle


def granian_process_name(label: str) -> str | None:
    """Return the Granian ``process_name`` when ``setproctitle`` is available.

    Granian raises ``ConfigurationError`` if ``process_name`` is passed without
    ``setproctitle`` installed, so return ``None`` when unavailable.

    Args:
        label: The short role name, e.g. ``backend``.

    Returns:
        The process title when ``setproctitle`` can be imported, else ``None``.
    """
    return process_title(label) if _import_setproctitle() is not None else None


def set_process_title(label: str) -> None:
    """Replace the current process title so ``ps`` shows its role.

    No-ops when ``setproctitle`` is unavailable or rejects the title.

    Args:
        label: The short role name, e.g. ``compiler``.
    """
    setter = _import_setproctitle()
    if setter is None:
        return
    try:
        setter(process_title(label))
    except Exception as err:
        logger.debug(f"Could not set process title for {label!r}: {err}")


def get_num_workers() -> int:
    """Get the number of backend worker processes.

    Returns:
        The number of backend worker processes.

    Raises:
        SystemExit: If unable to connect to Redis.
    """
    if get_config().transport == "polling":
        return 1

    if (redis_client := prerequisites.get_redis_sync()) is None:
        return 1

    from redis.exceptions import RedisError

    try:
        redis_client.ping()
    except RedisError as re:
        logger.error(f"Unable to connect to Redis: {re}")
        raise SystemExit(1) from None
    return min((os.cpu_count() or 1) * 2 + 1, MAX_BACKEND_WORKERS)


def _can_bind_at_port(
    address_family: socket.AddressFamily | int, address: str, port: int
) -> bool:
    """Check if a given address and port are responsive.

    Args:
        address_family: The address family (e.g., socket.AF_INET or socket.AF_INET6).
        address: The address to check.
        port: The port to check.

    Returns:
        Whether the address and port are responsive.
    """
    try:
        with closing(socket.socket(address_family, socket.SOCK_STREAM)) as sock:
            if sys.platform != "win32":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((address, port))
    except (OverflowError, PermissionError, OSError) as e:
        logger.warning(f"Unable to bind to {address}:{port} due to: {e}.")
        return False
    return True


def _can_bind_at_any_port(address_family: socket.AddressFamily | int) -> bool:
    """Check if any port is available for binding.

    Args:
        address_family: The address family (e.g., socket.AF_INET or socket.AF_INET6).

    Returns:
        Whether any port is available for binding.
    """
    try:
        with closing(socket.socket(address_family, socket.SOCK_STREAM)) as sock:
            sock.bind(("", 0))  # Bind to any available port
            return True
    except (OverflowError, PermissionError, OSError) as e:
        logger.debug(f"Unable to bind to any port for {address_family}: {e}")
        return False


def is_process_on_port(
    port: int,
    address_families: Sequence[socket.AddressFamily | int] = (
        socket.AF_INET,
        socket.AF_INET6,
    ),
) -> bool:
    """Check if a process is running on the given port.

    Args:
        port: The port.
        address_families: The address families to check (default: IPv4 and IPv6).

    Returns:
        Whether a process is running on the given port.
    """
    return any(not _can_bind_at_port(family, "", port) for family in address_families)


MAXIMUM_PORT = 2**16 - 1


def handle_port(service_name: str, port: int, auto_increment: bool) -> int:
    """Change port if the specified port is in use and is not explicitly specified as a CLI arg or config arg.
    Otherwise tell the user the port is in use and exit the app.

    Args:
        service_name: The frontend or backend.
        port: The provided port.
        auto_increment: Whether to automatically increment the port.

    Returns:
        The port to run the service on.

    Raises:
        SystemExit:when the port is in use.
    """
    logger.debug(f"Checking if {service_name.capitalize()} port: {port} is in use.")

    families = [
        address_family
        for address_family in (socket.AF_INET, socket.AF_INET6)
        if _can_bind_at_any_port(address_family)
    ]

    if not families:
        logger.error(
            f"Unable to bind to any port for {service_name}. "
            "Please check your network configuration."
        )
        raise SystemExit(1)

    logger.debug(
        f"Checking if {service_name.capitalize()} port: {port} is in use for families: {families}."
    )

    if not is_process_on_port(port, families):
        logger.debug(f"{service_name.capitalize()} port: {port} is not in use.")
        return port

    if auto_increment:
        for new_port in range(port + 1, MAXIMUM_PORT + 1):
            if not is_process_on_port(new_port, families):
                logger.info(
                    f"The {service_name} will run on port [bold underline]{new_port}[/bold underline].",
                    extra={"rich": True},
                )
                return new_port
            logger.debug(
                f"{service_name.capitalize()} port: {new_port} is already in use."
            )

        # If we reach here, it means we couldn't find an available port.
        logger.error(f"Unable to find an available port for {service_name}")
    else:
        logger.error(f"{service_name.capitalize()} port: {port} is already in use.")

    raise SystemExit(1)


@overload
def new_process(
    args: str | list[str] | list[str | None] | list[str | Path | None],
    run: Literal[False] = False,
    show_logs: bool = False,
    **kwargs,
) -> subprocess.Popen[str]: ...


@overload
def new_process(
    args: str | list[str] | list[str | None] | list[str | Path | None],
    run: Literal[True],
    show_logs: bool = False,
    **kwargs,
) -> subprocess.CompletedProcess[str]: ...


def new_process(
    args: str | list[str] | list[str | None] | list[str | Path | None],
    run: bool = False,
    show_logs: bool = False,
    **kwargs,
) -> subprocess.CompletedProcess[str] | subprocess.Popen[str]:
    """Wrapper over subprocess.Popen to unify the launch of child processes.

    Args:
        args: A string, or a sequence of program arguments.
        run: Whether to run the process to completion.
        show_logs: Whether to show the logs of the process.
        **kwargs: Kwargs to override default wrap values to pass to subprocess.Popen as arguments.

    Returns:
        Execute a child program in a new process.

    Raises:
        SystemExit: When attempting to run a command with a None value.
    """
    # Check for invalid command first.
    non_empty_args = list(filter(None, args)) if isinstance(args, list) else [args]
    if isinstance(args, list) and len(non_empty_args) != len(args):
        logger.error(f"Invalid command: {args}")
        raise SystemExit(1)

    path_env: str = os.environ.get("PATH", "")

    # Add node_bin_path to the PATH environment variable.
    if not environment.REFLEX_BACKEND_ONLY.get():
        node_bin_path = path_ops.get_node_bin_path()
        if node_bin_path:
            path_env = os.pathsep.join([str(node_bin_path), path_env])

    env: dict[str, str] = {
        **os.environ,
        "PATH": path_env,
        **kwargs.pop("env", {}),
    }

    kwargs = {
        "env": env,
        "stderr": None if show_logs else subprocess.STDOUT,
        "stdout": None if show_logs else subprocess.PIPE,
        "universal_newlines": True,
        "encoding": "UTF-8",
        "errors": "replace",  # Avoid UnicodeDecodeError in unknown command output
        **kwargs,
    }
    logger.debug(f"Running command: {non_empty_args}")

    def subprocess_p_open(args: subprocess._CMD, **kwargs):
        return subprocess.Popen(args, **kwargs)

    fn: Callable[..., subprocess.CompletedProcess[str] | subprocess.Popen[str]] = (
        subprocess.run if run else subprocess_p_open
    )
    return fn(non_empty_args, **kwargs)


def _interrupt_main_thread():
    """Deliver a SIGINT to the main thread to break it out of a blocking call.

    A real signal is required on both platforms: `interrupt_main` only sets the
    pending-signal flag, which the main thread checks once its blocking call
    returns on its own. On POSIX the signal makes the call return with EINTR.
    On Windows the C runtime runs the SIGINT handler in the calling thread,
    which sets the SIGINT event the main thread's blocking waits (sleeps, and
    lock waits from Python 3.14) monitor; it is raised only while Python's own
    handler is installed, since the default one would end the process.
    """
    if sys.platform == "win32":
        if callable(signal.getsignal(signal.SIGINT)):
            signal.raise_signal(signal.SIGINT)
    else:
        main_ident = threading.main_thread().ident
        if main_ident is not None:
            signal.pthread_kill(main_ident, signal.SIGINT)


@contextlib.contextmanager
def run_concurrently_context(
    *fns: Callable[..., Any] | tuple[Callable[..., Any], ...],
    interrupt_on_failure: bool = True,
) -> Generator[list[futures.Future], None, None]:
    """Run functions concurrently in a thread pool.

    If a function fails while the with-body is still executing, the main
    thread is interrupted so the failure propagates promptly instead of being
    swallowed while the body blocks (e.g. a fatal frontend preflight error
    raising SystemExit while the backend serves on the main thread).

    Args:
        *fns: The functions to run.
        interrupt_on_failure: Whether to wake the main thread if a task fails.

    Yields:
        The futures for the functions.
    """
    # If no functions are provided, yield an empty list and return.
    if not fns:
        yield []
        return

    # Convert the functions to tuples.
    fns = tuple(fn if isinstance(fn, tuple) else (fn,) for fn in fns)

    in_body = True
    interrupt_lock = threading.Lock()
    interrupt_sent = False

    def wake_main_thread(task: futures.Future):
        """Interrupt the main thread once when a task fails during the body.

        Args:
            task: The completed future to inspect.
        """
        nonlocal interrupt_sent
        if task.cancelled() or task.exception() is None:
            return
        if threading.current_thread() is threading.main_thread():
            # Invoked inline on an already-failed task; the main thread is not
            # blocked, so the pre-yield failure check below surfaces the error.
            return
        with interrupt_lock:
            if in_body and not interrupt_sent:
                interrupt_sent = True
                _interrupt_main_thread()

    def raise_first_failure(tasks: list[futures.Future]):
        """Re-raise the first exception found among the completed tasks.

        Args:
            tasks: The futures to inspect.
        """
        for task in tasks:
            if (
                task.done()
                and not task.cancelled()
                and (exc := task.exception()) is not None
            ):
                raise exc from None

    # Run the functions concurrently.
    executor = None
    try:
        executor = futures.ThreadPoolExecutor(max_workers=len(fns))
        # Submit the tasks.
        tasks = [executor.submit(fn[0], *fn[1:]) for fn in fns]
        if interrupt_on_failure:
            for task in tasks:
                task.add_done_callback(wake_main_thread)

        try:
            try:
                # Don't enter (and block in) the body if a task has already
                # failed.
                raise_first_failure(tasks)

                # Yield control back to the main thread while tasks are running.
                yield tasks
            finally:
                # Whether the pre-check or the body raised, stop interrupting
                # the main thread: tasks outlive this context (shutdown below
                # does not wait).
                with interrupt_lock:
                    in_body = False

            # Get the results in the order completed to check any exceptions.
            for task in futures.as_completed(tasks):
                # if task throws something, we let it bubble up immediately
                task.result()
        except KeyboardInterrupt:
            # Raised by wake_main_thread for a failed task, or a real Ctrl+C;
            # surface the task's own error when there is one.
            raise_first_failure(tasks)
            raise
    finally:
        # Shutdown the executor
        if executor:
            executor.shutdown(wait=False)


def run_concurrently(*fns: Callable | tuple) -> None:
    """Run functions concurrently in a thread pool.

    Args:
        *fns: The functions to run.
    """
    with run_concurrently_context(*fns):
        pass


def accepted_return_codes() -> set[int]:
    """Return exit codes for a normal or signal-interrupted child shutdown.

    Returns:
        The exit codes that should not be treated as a process failure.
    """
    if constants.IS_WINDOWS:
        # Windows has no POSIX signal exit codes. os.kill(pid, SIGTERM) calls
        # TerminateProcess with the signal number, so SIGTERM surfaces as a
        # bare 15, and Node reports Ctrl-C as 130 by convention. -15 and 143
        # are ordinary application exit codes here and must stay failures.
        # https://github.com/reflex-dev/reflex/issues/2335
        return {0, -2, 15, 130}
    # On POSIX each signal shows up two ways: negative when Popen saw it
    # directly, 128+N when a shell wrapper such as react router reported
    # it (130 for SIGINT, 143 for SIGTERM).
    interrupt_signals = (int(signal.SIGINT), int(signal.SIGTERM))
    return {
        0,
        *(-sig for sig in interrupt_signals),
        *(128 + sig for sig in interrupt_signals),
    }


def stream_logs(
    message: str,
    process: subprocess.Popen,
    progress: Progress | None = None,
    suppress_errors: bool = False,
    analytics_enabled: bool = False,
    prior_logs: tuple[tuple[str, ...], ...] = (),
    expected_exit: Callable[[], bool] | None = None,
):
    """Stream the logs for a process.

    Args:
        message: The message to display.
        process: The process.
        progress: The ongoing progress bar if one is being used.
        suppress_errors: If True, do not exit if errors are encountered (for fallback).
        analytics_enabled: Whether analytics are enabled for this command.
        prior_logs: The logs of the prior processes that have been run.
        expected_exit: Reports whether the process was asked to stop, in which
            case its exit code is not a failure whatever its value.

    Yields:
        The lines of the process output.

    Raises:
        SystemExit: If the process failed.
        ValueError: If the process stdout pipe is closed, but the process remains running.
    """
    from reflex.utils import telemetry

    # Store the tail of the logs.
    logs = collections.deque(maxlen=512)
    with process:
        logger.debug(message, extra={"progress": progress})
        if process.stdout is None:
            return
        try:
            # Resolved once: record allocation per output line is wasted
            # work when debug logging is off.
            debug_enabled = logger.isEnabledFor(logging.DEBUG)
            debug_extra = {"end": "", "progress": progress}
            for line in process.stdout:
                if debug_enabled:
                    logger.debug(line, extra=debug_extra)
                logs.append(line)
                yield line
        except ValueError:
            # The stream we were reading has been closed,
            if process.poll() is None:
                # But if the process is still running that is weird.
                raise
            # If the process exited, break out of the loop for post processing.

    if (
        process.returncode not in accepted_return_codes()
        and not suppress_errors
        and not (expected_exit is not None and expected_exit())
    ):
        logger.error(f"{message} failed with exit code {process.returncode}")
        if "".join(logs).count("CERT_HAS_EXPIRED") > 0:
            bunfig = prerequisites.get_web_dir() / constants.Bun.CONFIG_PATH
            npm_registry_line = next(
                (
                    line
                    for line in bunfig.read_text().splitlines()
                    if line.startswith("registry")
                ),
                None,
            )
            if not npm_registry_line or "=" not in npm_registry_line:
                npm_registry = get_npm_registry()
            else:
                npm_registry = npm_registry_line.split("=")[1].strip()
            logger.error(
                f"Failed to fetch securely from [bold]{escape(npm_registry)}[/bold]. Please check your network connection. "
                "You can try running the command again or changing the registry by setting the "
                "NPM_CONFIG_REGISTRY environment variable. If TLS is the issue, and you know what "
                "you are doing, you can disable it by setting the SSL_NO_VERIFY environment variable.",
                extra={"rich": True},
            )
            raise SystemExit(1)
        for set_of_logs in (*prior_logs, tuple(logs)):
            for line in set_of_logs:
                logger.error(line, extra={"end": ""})
            logger.error("\n\n")
        if analytics_enabled:
            telemetry.send("error", context=message)
        logger.error(
            "Run with [bold]--loglevel debug [/bold] for the full log.",
            extra={"rich": True},
        )
        raise SystemExit(1)


def show_logs(message: str, process: subprocess.Popen):
    """Show the logs for a process.

    Args:
        message: The message to display.
        process: The process.
    """
    for _ in stream_logs(message, process):
        pass


def show_status(
    message: str,
    process: subprocess.Popen,
    suppress_errors: bool = False,
    analytics_enabled: bool = False,
    prior_logs: tuple[tuple[str, ...], ...] = (),
) -> list[str]:
    """Show the status of a process.

    Args:
        message: The initial message to display.
        process: The process.
        suppress_errors: If True, do not exit if errors are encountered (for fallback).
        analytics_enabled: Whether analytics are enabled for this command.
        prior_logs: The logs of the prior processes that have been run.

    Returns:
        The lines of the process output.
    """
    lines = []

    with console.status(message) as status:
        for line in stream_logs(
            message,
            process,
            suppress_errors=suppress_errors,
            analytics_enabled=analytics_enabled,
            prior_logs=prior_logs,
        ):
            status.update(f"{message} {line}")
            lines.append(line)
        return lines


def show_progress(message: str, process: subprocess.Popen, checkpoints: list[str]):
    """Show a progress bar for a process.

    Args:
        message: The message to display.
        process: The process.
        checkpoints: The checkpoints to advance the progress bar.
    """
    # Iterate over the process output.
    with console.progress() as progress:
        task = progress.add_task(f"{message}: ", total=len(checkpoints))
        for line in stream_logs(message, process, progress=progress):
            # Check for special strings and update the progress bar.
            while checkpoints:
                special_string = checkpoints[0]
                if special_string in line:
                    progress.update(task, advance=1)
                    checkpoints.pop(0)
                    continue
                break


def atexit_handler():
    """Display a custom message with the current time when exiting an app."""
    logger.info("Reflex app stopped.")


def get_command_with_loglevel(command: list[str]) -> list[str]:
    """Add the right loglevel flag to the designated command.
     npm uses --loglevel <level>, Bun doesn't use the --loglevel flag and
     runs in debug mode by default.

    Args:
        command:The command to add loglevel flag.

    Returns:
        The updated command list
    """
    npm_path = path_ops.get_npm_path()
    npm_path = str(npm_path) if npm_path else None

    if command[0] == npm_path:
        return [*command, "--loglevel", "silly"]
    return command


def run_process_with_fallbacks(
    args: list[str],
    *,
    show_status_message: str,
    fallbacks: str | Sequence[str] | Sequence[Sequence[str]] | None = None,
    analytics_enabled: bool = False,
    prior_logs: tuple[tuple[str, ...], ...] = (),
    **kwargs,
):
    """Run subprocess and retry using fallback command if initial command fails.

    Args:
        args: A string, or a sequence of program arguments.
        show_status_message: The status message to be displayed in the console.
        fallbacks: The fallback command to run if the initial command fails.
        analytics_enabled: Whether analytics are enabled for this command.
        prior_logs: The logs of the prior processes that have been run.
        **kwargs: Kwargs to pass to new_process function.
    """
    process = new_process(get_command_with_loglevel(args), **kwargs)
    if not fallbacks:
        # No fallback given, or this _is_ the fallback command.
        show_status(
            show_status_message,
            process,
            analytics_enabled=analytics_enabled,
            prior_logs=prior_logs,
        )
    else:
        # Suppress errors for initial command, because we will try to fallback
        logs = show_status(show_status_message, process, suppress_errors=True)

        current_fallback = fallbacks[0] if not isinstance(fallbacks, str) else fallbacks
        next_fallbacks = fallbacks[1:] if not isinstance(fallbacks, str) else None

        if process.returncode != 0:
            # retry with fallback command.
            fallback_with_args = (
                [current_fallback, *args[1:]]
                if isinstance(current_fallback, str)
                else [*current_fallback, *args[1:]]
            )
            logger.warning(
                f"There was an error running command: {args}. Falling back to: {fallback_with_args}."
            )
            run_process_with_fallbacks(
                fallback_with_args,
                show_status_message=show_status_message,
                fallbacks=next_fallbacks,
                analytics_enabled=analytics_enabled,
                prior_logs=(*prior_logs, tuple(logs)),
                **kwargs,
            )


def execute_command_and_return_output(command: str) -> str | None:
    """Execute a command and return the output.

    Args:
        command: The command to run.

    Returns:
        The output of the command.
    """
    try:
        return subprocess.check_output(command, shell=True).decode().strip()
    except subprocess.SubprocessError as err:
        logger.error(
            f"The command `{command}` failed with error: {err}. This will return None."
        )
        return None
