"""Everything related to fetching or initializing build prerequisites."""

from __future__ import annotations

import contextlib
import functools
import hashlib
import importlib
import importlib.metadata
import inspect
import json
import logging
import re
import sys
import typing
import uuid
from datetime import datetime, timedelta
from os import getcwd
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple

from packaging import version
from reflex_base import constants
from reflex_base.config import Config, get_config
from reflex_base.constants.base import RunningMode
from reflex_base.environment import environment
from reflex_base.registry import RegistrationContext
from reflex_base.utils.decorator import once
from reflex_base.utils.exceptions import EnvironmentVarValueError

from reflex.utils import net, path_ops
from reflex.utils.misc import get_module_path

logger = logging.getLogger(__name__)

_LATEST_VERSION_CHECK_INTERVAL = timedelta(days=1)
_LATEST_VERSION_CHECK_FAILURE_INTERVAL = timedelta(hours=1)
_LATEST_VERSION_CHECK_DATETIME_KEY = "last_version_check_datetime"
_LATEST_VERSION_CHECK_ATTEMPT_DATETIME_KEY = "last_version_check_attempt_datetime"
WEB_TEMPLATE_HASH_KEY = "web_template_hash"

if typing.TYPE_CHECKING:
    from redis import Redis as RedisSync
    from redis.asyncio import Redis, RedisCluster
    from redis.cluster import RedisCluster as RedisClusterSync
    from reflex_base.telemetry_context import CompileTrigger

    from reflex.app import App
    from reflex.utils._redis_retry import FailFastRetry, FailFastRetrySync


class AppInfo(NamedTuple):
    """A tuple containing the app instance and module."""

    app: App
    module: ModuleType


def get_web_dir() -> Path:
    """Get the working directory for the frontend.

    Can be overridden with REFLEX_WEB_WORKDIR.

    Returns:
        The working directory.
    """
    return environment.REFLEX_WEB_WORKDIR.get()


def get_states_dir() -> Path:
    """Get the working directory for the states.

    Can be overridden with REFLEX_STATES_WORKDIR.

    Returns:
        The working directory.
    """
    return environment.REFLEX_STATES_WORKDIR.get()


def get_backend_dir() -> Path:
    """Get the working directory for the backend.

    Returns:
        The working directory.
    """
    return get_web_dir() / constants.Dirs.BACKEND


def check_latest_package_version(package_name: str):
    """Check if the latest version of the package is installed.

    Args:
        package_name: The name of the package.
    """
    if environment.REFLEX_CHECK_LATEST_VERSION.get() is False:
        return
    try:
        if get_or_set_last_reflex_version_check_datetime(package_name):
            return
        logger.debug(f"Checking for the latest version of {package_name}...")
        # Get the latest version from PyPI
        current_version = importlib.metadata.version(package_name)
        url = f"https://pypi.org/pypi/{package_name}/json"
        response = net.get(url, timeout=2)
        latest_version = response.json()["info"]["version"]
        logger.debug(f"Latest version of {package_name}: {latest_version}")
        current_version_parsed = version.parse(current_version)
        latest_version_parsed = version.parse(latest_version)
        path_ops.update_json_file(
            get_web_dir() / constants.Reflex.JSON,
            {_version_check_timestamp_key(package_name): str(datetime.now())},
        )
        if current_version_parsed < latest_version_parsed:
            # Show a warning when the host version is older than PyPI version
            logger.warning(
                f"Your version ({current_version}) of {package_name} is out of date. Upgrade to {latest_version} with 'pip install {package_name} --upgrade'"
            )
    except Exception:
        logger.debug(f"Failed to check for the latest version of {package_name}.")


def _version_check_timestamp_key(package_name: str, *, attempt: bool = False) -> str:
    """Return the per-package reflex.json key for a version-check timestamp.

    Args:
        package_name: The distribution being checked.
        attempt: Whether to return the shorter failure-cooldown key.

    Returns:
        The normalized timestamp key, retaining the legacy key for Reflex.
    """
    normalized_name = re.sub(r"[-_.]+", "_", package_name).lower()
    reflex_name = re.sub(r"[-_.]+", "_", constants.Reflex.MODULE_NAME).lower()
    suffix = "" if normalized_name == reflex_name else f"_{normalized_name}"
    key = (
        _LATEST_VERSION_CHECK_ATTEMPT_DATETIME_KEY
        if attempt
        else _LATEST_VERSION_CHECK_DATETIME_KEY
    )
    return f"{key}{suffix}"


def get_or_set_last_reflex_version_check_datetime(
    package_name: str = constants.Reflex.MODULE_NAME,
) -> str | None:
    """Return a recent version-check timestamp or record a new attempt.

    Successful checks remain fresh for a day. Failed attempts use a shorter
    cooldown so offline commands do not repeatedly wait on the network without
    delaying update notices for a full day.

    Args:
        package_name: The distribution being checked.

    Returns:
        A fresh existing timestamp when the check can be skipped, otherwise None.
    """
    reflex_json_file = get_web_dir() / constants.Reflex.JSON
    if not reflex_json_file.exists():
        return None

    data = json.loads(reflex_json_file.read_text())
    now = datetime.now()
    for key, interval in (
        (
            _version_check_timestamp_key(package_name),
            _LATEST_VERSION_CHECK_INTERVAL,
        ),
        (
            _version_check_timestamp_key(package_name, attempt=True),
            _LATEST_VERSION_CHECK_FAILURE_INTERVAL,
        ),
    ):
        timestamp = data.get(key)
        if not isinstance(timestamp, str):
            continue
        try:
            elapsed = now - datetime.fromisoformat(timestamp)
        except (TypeError, ValueError):
            continue
        else:
            if timedelta(0) <= elapsed < interval:
                return timestamp

    path_ops.update_json_file(
        reflex_json_file,
        {_version_check_timestamp_key(package_name, attempt=True): str(now)},
    )
    return None


def set_last_reflex_run_time():
    """Set the last Reflex run time."""
    path_ops.update_json_file(
        get_web_dir() / constants.Reflex.JSON,
        {"last_reflex_run_datetime": str(datetime.now())},
    )


@once
def windows_check_onedrive_in_path() -> bool:
    """For windows, check if oneDrive is present in the project dir path.

    Returns:
        If oneDrive is in the path of the project directory.
    """
    return "onedrive" in str(Path.cwd()).lower()


def _check_app_name(config: Config):
    """Check if the app name is valid and matches the folder structure.

    Args:
        config: The config object.

    Raises:
        RuntimeError: If the app name is not set, folder doesn't exist, or doesn't match config.
        ModuleNotFoundError: If the app_name is not importable (i.e., not a valid Python package, folder structure being wrong).
    """
    if not config.app_name:
        msg = (
            "Cannot get the app module because `app_name` is not set in rxconfig! "
            "If this error occurs in a reflex test case, ensure that `get_app` is mocked."
        )
        raise RuntimeError(msg)

    from reflex.utils.misc import with_cwd_in_syspath

    with with_cwd_in_syspath():
        module_path = get_module_path(config.module)
        if module_path is None:
            msg = f"Module {config.module} not found. "
            if config.app_module_import is not None:
                msg += f"Ensure app_module_import='{config.app_module_import}' in rxconfig.py matches your folder structure."
            else:
                msg += f"Ensure app_name='{config.app_name}' in rxconfig.py matches your folder structure."
            raise ModuleNotFoundError(msg)
    config._app_name_is_valid = True


def get_app(reload: bool = False) -> ModuleType:
    """Get the app module based on the default config.

    Args:
        reload: Re-import the app module from disk

    Returns:
        The app based on the default config.

    Raises:
        Exception: If an error occurs while getting the app module.
    """
    from reflex.utils import telemetry

    try:
        config = get_config()

        # Avoid hitting disk when the app name has already been validated in this process.
        if not config._app_name_is_valid:
            _check_app_name(config)

        module = config.module
        sys.path.insert(0, getcwd())  # noqa: PTH109
        from reflex.utils import compile_daemon

        if (
            environment.REFLEX_COMPILE_CACHE.get()
            and not environment.REFLEX_SKIP_COMPILE.get()
            and compile_daemon.owns_compilation()
        ):
            from reflex.compiler import page_cache

            page_cache.enable_read_tracking()
            recorder = page_cache.record_app_import()
        else:
            recorder = contextlib.nullcontext()
        with recorder:
            app = (
                __import__(module, fromlist=(constants.CompileVars.APP,))
                if not config.app_module
                else config.app_module
            )
            if reload:
                from reflex.state import reload_state_module

                # Reset rx.State subclasses to avoid conflict when reloading.
                reload_state_module(module=module)

                reg_ctx = RegistrationContext.ensure_context()
                reg_ctx.decorated_pages.clear()
                object.__setattr__(reg_ctx, "_app", None)

                # Reload the app module.
                importlib.reload(app)
    except Exception as ex:
        telemetry.send_error(ex, context="frontend")
        raise
    else:
        return app


def get_and_validate_app(
    reload: bool = False, check_if_schema_up_to_date: bool = False
) -> AppInfo:
    """Get the app instance based on the default config and validate it.

    Args:
        reload: Re-import the app module from disk
        check_if_schema_up_to_date: If True, check if the schema is up to date.

    Returns:
        The app instance and the app module.

    Raises:
        RuntimeError: If the app instance is not an instance of rx.App.
    """
    from reflex.app import App

    app_module = get_app(reload=reload)
    app = getattr(app_module, constants.CompileVars.APP)
    if not isinstance(app, App):
        msg = "The app instance in the specified app_module_import in rxconfig must be an instance of rx.App."
        raise RuntimeError(msg)

    if check_if_schema_up_to_date:
        check_schema_up_to_date()

    return AppInfo(app=app, module=app_module)


def get_compiled_app(
    reload: bool = False,
    prerender_routes: bool = False,
    dry_run: bool = False,
    check_if_schema_up_to_date: bool = False,
    use_rich: bool = True,
    trigger: CompileTrigger | None = None,
) -> ModuleType:
    """Get the app module based on the default config after first compiling it.

    Args:
        reload: Re-import the app module from disk
        prerender_routes: Whether to prerender routes.
        dry_run: If True, do not write the compiled app to disk.
        check_if_schema_up_to_date: If True, check if the schema is up to date.
        use_rich: Whether to use rich progress bars.
        trigger: Optional label forwarded to ``App._compile`` for telemetry.

    Returns:
        The compiled app based on the default config.
    """
    app, app_module = get_and_validate_app(reload=reload)
    # The marker only lets the backend worker of a dev run skip its own compile.
    # A run stopped before that worker loaded the app leaves it behind.
    (get_web_dir() / constants.NOCOMPILE_FILE).unlink(missing_ok=True)
    app._compile(
        prerender_routes=prerender_routes,
        dry_run=dry_run,
        use_rich=use_rich,
        trigger=trigger,
    )
    # After the compile, so that models the pages import lazily are compared too.
    if check_if_schema_up_to_date:
        check_schema_up_to_date()
    return app_module


def _can_colorize() -> bool:
    """Check if the output can be colorized.

    Copied from _colorize.can_colorize.

    https://raw.githubusercontent.com/python/cpython/refs/heads/main/Lib/_colorize.py

    Returns:
        If the output can be colorized
    """
    import io
    import os

    def _safe_getenv(k: str, fallback: str | None = None) -> str | None:
        """Exception-safe environment retrieval. See gh-128636.

        Args:
            k: The environment variable key.
            fallback: The fallback value if the environment variable is not set.

        Returns:
            The value of the environment variable or the fallback value.
        """
        try:
            return os.environ.get(k, fallback)
        except Exception:
            return fallback

    file = sys.stdout

    if not sys.flags.ignore_environment:
        if _safe_getenv("PYTHON_COLORS") == "0":
            return False
        if _safe_getenv("PYTHON_COLORS") == "1":
            return True
    if _safe_getenv("NO_COLOR"):
        return False
    if _safe_getenv("FORCE_COLOR"):
        return True
    if _safe_getenv("TERM") == "dumb":
        return False

    if not hasattr(file, "fileno"):
        return False

    if sys.platform == "win32":
        try:
            import nt

            if not nt._supports_virtual_terminal():  # pyright: ignore[reportAttributeAccessIssue]
                return False
        except (ImportError, AttributeError):
            return False

    try:
        return os.isatty(file.fileno())
    except io.UnsupportedOperation:
        return hasattr(file, "isatty") and file.isatty()


def compile_or_validate_app(
    compile: bool = False,
    check_if_schema_up_to_date: bool = False,
    prerender_routes: bool = False,
    trigger: CompileTrigger | None = None,
) -> bool:
    """Compile or validate the app module based on the default config.

    Args:
        compile: Whether to compile the app.
        check_if_schema_up_to_date: If True, check if the schema is up to date.
        prerender_routes: Whether to prerender routes.
        trigger: Optional label forwarded to ``App._compile`` for telemetry.

    Returns:
        True if the app was successfully compiled or validated, False otherwise.
    """
    try:
        if compile:
            get_compiled_app(
                check_if_schema_up_to_date=check_if_schema_up_to_date,
                prerender_routes=prerender_routes,
                trigger=trigger,
            )
        else:
            get_and_validate_app(check_if_schema_up_to_date=check_if_schema_up_to_date)
    except Exception as e:
        import traceback

        try:
            colorize = _can_colorize()
            traceback.print_exception(e, colorize=colorize)  # pyright: ignore[reportCallIssue]
        except Exception:
            traceback.print_exception(e)
        return False
    else:
        return True


def _redis_pool_limits() -> tuple[int, float]:
    """Read the redis pool cap and its wait time.

    Returns:
        The max connections and the pool timeout in seconds.

    Raises:
        EnvironmentVarValueError: If the cap or the pool timeout is out of range.
    """
    max_connections = environment.REFLEX_REDIS_MAX_CONNECTIONS.get()
    # The token manager keeps two pub/sub listeners on this separate client;
    # leave at least one connection for ordinary commands.
    if max_connections < 3:
        msg = "REFLEX_REDIS_MAX_CONNECTIONS must be at least 3."
        raise EnvironmentVarValueError(msg)
    lock_seconds = get_config().redis_lock_expiration / 1000
    timeout = environment.REFLEX_REDIS_POOL_TIMEOUT.get().total_seconds()
    if not environment.REFLEX_REDIS_POOL_TIMEOUT.is_set():
        # Fit the default wait under a state lock configured shorter than it.
        timeout = min(timeout, lock_seconds / 2)
    # A state lock defaults to ten seconds. Do not wait longer for a pool
    # connection while holding that lock; reserve time for the state write.
    if not 0 < timeout < lock_seconds:
        msg = (
            "REFLEX_REDIS_POOL_TIMEOUT must be greater than 0 and shorter than "
            "the configured redis_lock_expiration."
        )
        raise EnvironmentVarValueError(msg)
    return max_connections, timeout


def _redis_client_kwargs(
    retry_class: type[FailFastRetry | FailFastRetrySync],
) -> dict[str, Any]:
    """Keyword arguments every redis client Reflex builds is created with.

    Args:
        retry_class: The client's Retry class, FailFastRetry or FailFastRetrySync.

    Returns:
        The retry policy, no socket timeout and the pinned driver version.
    """
    from redis.backoff import EqualJitterBackoff
    from redis.exceptions import ConnectionError, ReadOnlyError, TimeoutError

    # A Sentinel failover or a restarting server refuses connections, answers
    # LOADING (a ConnectionError) or READONLY for a few seconds. Retrying for
    # 3-6 seconds rides that out while staying below the default lock
    # expiration; any other error, authentication errors included, is
    # deterministic and raised at once.
    retry = retry_class(
        EqualJitterBackoff(cap=1.0, base=0.1),
        retries=8,
        supported_errors=(ConnectionError, TimeoutError, ReadOnlyError),
    )
    # A socket timeout makes redis-py send every command through
    # asyncio.wait_for. On Python 3.11 wait_for drops a cancellation that lands
    # as the send completes, so a cancelled task can run on forever (#7026).
    return {"retry": retry, "socket_timeout": None, **_redis_driver_kwargs()}


def get_redis() -> Redis | RedisCluster | None:
    """Get the asynchronous redis client.

    The client uses a blocking pool of REFLEX_REDIS_MAX_CONNECTIONS connections,
    so callers wait for a free connection instead of opening more. redis-py's
    own default pool raises once it holds 100 connections (redis-py 8). A
    cluster client cannot wait for one, so its pools are unbounded.

    Returns:
        The asynchronous redis client, a cluster client for a redis+cluster:// URL.

    Raises:
        EnvironmentVarValueError: If REFLEX_REDIS_MAX_CONNECTIONS is set for a cluster.
    """
    try:
        from redis.asyncio import BlockingConnectionPool, Redis

        from reflex.utils._redis_retry import FailFastRetry
    except ImportError:
        logger.debug("Redis package not installed.")
        return None
    if (redis_url := parse_redis_url()) is None:
        return None
    kwargs = _redis_client_kwargs(FailFastRetry)
    if redis_url.startswith(_redis_sentinel_schemes()):
        from reflex.utils.redis_client import create_sentinel_client

        return create_sentinel_client(redis_url, kwargs, _redis_pool_limits())
    if redis_url.startswith(_redis_cluster_schemes()):
        if environment.REFLEX_REDIS_MAX_CONNECTIONS.is_set():
            msg = (
                "REFLEX_REDIS_MAX_CONNECTIONS is not supported with a redis+cluster:// "
                "URL: the cluster client fails commands beyond its cap instead of "
                "waiting for a free connection."
            )
            raise EnvironmentVarValueError(msg)
        from reflex.utils.redis_cluster import create_cluster_client

        return create_cluster_client(redis_url, kwargs)
    max_connections, timeout = _redis_pool_limits()
    pool = BlockingConnectionPool.from_url(
        redis_url, max_connections=max_connections, timeout=timeout, **kwargs
    )
    return Redis.from_pool(pool)


def _redis_driver_kwargs() -> dict[str, Any]:
    """Pin redis-py's own version so it is not resolved per connection.

    redis-py 7.2 to 8.1 look their version up through ``importlib.metadata``
    every time a connection object is created, which scans ``sys.path`` and
    reads package metadata on the event loop. Passing the version up front
    skips that lookup. Earlier releases resolve it once at import and later
    ones cache it.

    Returns:
        Keyword arguments for the redis client constructor.
    """
    import redis

    try:
        # Imported dynamically: the module only exists in redis-py >= 7.2.
        driver_info = importlib.import_module("redis.driver_info")
    except ImportError:
        # Releases without it resolve their version once, at import.
        return {}
    return {"driver_info": driver_info.DriverInfo(lib_version=redis.__version__)}


def get_redis_sync() -> RedisSync | RedisClusterSync | None:
    """Get the synchronous redis client.

    Returns:
        The synchronous redis client, a cluster client for a redis+cluster:// URL.
    """
    try:
        from redis import Redis as RedisSync

        from reflex.utils._redis_retry import FailFastRetrySync
    except ImportError:
        logger.debug("Redis package not installed.")
        return None
    if (redis_url := parse_redis_url()) is None:
        return None
    if redis_url.startswith(_redis_sentinel_schemes()):
        from reflex.utils.redis_client import create_sentinel_client_sync

        return create_sentinel_client_sync(
            redis_url, _redis_client_kwargs(FailFastRetrySync)
        )
    if redis_url.startswith(_redis_cluster_schemes()):
        from reflex.utils.redis_cluster import create_cluster_client_sync

        return create_cluster_client_sync(
            redis_url, _redis_client_kwargs(FailFastRetrySync)
        )
    return RedisSync.from_url(redis_url, **_redis_client_kwargs(FailFastRetrySync))


def _redis_sentinel_schemes() -> tuple[str, ...]:
    """The URL prefixes of a master monitored by Redis Sentinel.

    Returns:
        The prefixes.
    """
    from reflex.utils.redis_client import SENTINEL_SCHEMES

    return tuple(f"{scheme}://" for scheme in SENTINEL_SCHEMES)


def _redis_cluster_schemes() -> tuple[str, ...]:
    """The URL prefixes of a Redis Cluster.

    Returns:
        The prefixes.
    """
    from reflex.utils.redis_cluster import CLUSTER_SCHEMES

    return tuple(f"{scheme}://" for scheme in CLUSTER_SCHEMES)


def parse_redis_url() -> str | None:
    """Parse the REFLEX_REDIS_URL in config if applicable.

    Returns:
        If url is non-empty, return the URL as it is.

    Raises:
        ValueError: If the REFLEX_REDIS_URL is not a supported scheme.
    """
    config = get_config()
    if not config.redis_url:
        return None
    if not config.redis_url.startswith((
        "redis://",
        "rediss://",
        "unix://",
        *_redis_sentinel_schemes(),
        *_redis_cluster_schemes(),
    )):
        msg = (
            "REFLEX_REDIS_URL must start with 'redis://', 'rediss://', 'unix://', "
            "'redis+sentinel://', 'rediss+sentinel://', 'redis+cluster://' or "
            "'rediss+cluster://'."
        )
        raise ValueError(msg)
    return config.redis_url


# The long-lived redis client shared by health checks, closed on app shutdown.
_health_redis: Redis | RedisCluster | None = None

# Successful health checks so far, which tells one redis outage from the next.
_health_redis_successes = 0


def _get_health_redis() -> Redis | RedisCluster | None:
    """Get the long-lived redis client used by health checks.

    Each health probe pings this one client so it reuses an established
    connection instead of opening and closing a new TCP connection per probe.

    Returns:
        The asynchronous redis client, or None if redis is not configured.
    """
    global _health_redis
    if _health_redis is None and (client := get_redis()) is not None:
        from redis.asyncio.retry import Retry
        from redis.backoff import NoBackoff

        client.set_retry(Retry(NoBackoff(), 0))
        _health_redis = client
    return _health_redis


async def close_health_redis() -> None:
    """Close the cached health-check redis client, if one was created."""
    global _health_redis
    if _health_redis is not None:
        from reflex.utils.redis_cluster import close_client

        await close_client(_health_redis)
        _health_redis = None


async def get_redis_status() -> dict[str, bool | None]:
    """Checks the status of the Redis connection.

    Pings Redis over the cached health-check client. For a cluster, every
    primary must answer and see all slots served instead.

    Returns:
        The status of the Redis connection.
    """
    global _health_redis_successes
    # Read before the ping: another check can succeed before this one fails.
    previous_successes = _health_redis_successes
    try:
        status = True
        redis_client = _get_health_redis()
        if redis_client is None:
            status = None
        else:
            from redis.asyncio import RedisCluster

            if isinstance(redis_client, RedisCluster):
                from reflex.utils.redis_cluster import check_cluster

                await check_cluster(redis_client)
            else:
                ping_command = redis_client.ping()
                if inspect.isawaitable(ping_command):
                    await ping_command
            _health_redis_successes += 1
    except Exception as exc:
        status = False
        # Trackers group by message text, so the error is exc_info, not part of it.
        # The dedupe key carries it instead, or the first error would hide all others.
        logger.exception(
            "Redis health check failed (repeats are not logged until it recovers)",
            extra={
                "dedupe_key": (
                    "redis_health",
                    previous_successes,
                    type(exc),
                    str(exc),
                )
            },
        )

    return {"redis": status}


def validate_app_name(app_name: str | None = None) -> str:
    """Validate the app name.

    The default app name is the name of the current directory.

    Args:
        app_name: the name passed by user during reflex init

    Returns:
        The app name after validation.

    Raises:
        SystemExit: if the app directory name is reflex or if the name is not standard for a python package name.
    """
    app_name = app_name or Path.cwd().name.replace("-", "_")
    # Make sure the app is not named "reflex".
    if app_name.lower() == constants.Reflex.MODULE_NAME:
        logger.error(
            f"The app directory cannot be named [bold]{constants.Reflex.MODULE_NAME}[/bold].",
            extra={"rich": True},
        )
        raise SystemExit(1)

    # Make sure the app name is standard for a python package name.
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9_]*$", app_name):
        logger.error(
            "The app directory name must start with a letter and can contain letters, numbers, and underscores."
        )
        raise SystemExit(1)

    return app_name


def get_project_hash(raise_on_fail: bool = False) -> int | None:
    """Get the project hash from the reflex.json file if the file exists.

    Args:
        raise_on_fail: Whether to raise an error if the file does not exist.

    Returns:
        project_hash: The app hash.
    """
    json_file = get_web_dir() / constants.Reflex.JSON
    if not json_file.exists() and not raise_on_fail:
        return None
    data = json.loads(json_file.read_text())
    return data.get("project_hash")


_DISTINCT_ID_SEMANTICS_VERSION = "0.9.5"


def _installation_id_semantics_file() -> Path:
    """Return the path of the telemetry distinct_id semantics marker file.

    Returns:
        The marker path, next to the installation id in the Reflex dir.
    """
    return environment.REFLEX_DIR.get() / "installation_id_semantics"


def has_uuid_distinct_id_semantics() -> bool:
    """Return whether this installation uses UUID telemetry distinct_id semantics.

    The marker is written for brand-new installs (by
    ``ensure_reflex_installation_id``) and after a legacy install attempts to
    alias its numeric distinct_id to the UUID form, so its absence identifies an
    as-yet-unmigrated legacy installation.

    Returns:
        True if the per-installation semantics marker file exists.
    """
    return _installation_id_semantics_file().exists()


def mark_uuid_distinct_id_semantics():
    """Record that this installation uses UUID telemetry distinct_id semantics.

    The marker lives next to the installation id in the Reflex dir, so it is
    per-machine (like the id itself) rather than per-app. Failures are ignored:
    the marker is best-effort and a missing one only triggers a later retry.
    """
    with contextlib.suppress(Exception):
        marker = _installation_id_semantics_file()
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(_DISTINCT_ID_SEMANTICS_VERSION)


def check_running_mode(frontend: bool, backend: bool) -> RunningMode:
    """Check if the app is running in frontend or backend mode.

    Args:
        frontend: Whether to run the frontend of the app.
        backend: Whether to run the backend of the app.

    Returns:
        The running modes.
    """
    if not frontend and not backend:
        return RunningMode.FULLSTACK
    if frontend and not backend:
        return RunningMode.FRONTEND_ONLY
    if not frontend and backend:
        return RunningMode.BACKEND_ONLY
    return RunningMode.FULLSTACK


def assert_in_reflex_dir():
    """Assert that the current working directory is the reflex directory.

    Raises:
        SystemExit: If the current working directory is not the reflex directory.
    """
    if not constants.Config.FILE.exists():
        logger.error(
            f"[cyan]{constants.Config.FILE}[/cyan] not found. Move to the root folder of your project, or run [bold]{constants.Reflex.MODULE_NAME} init[/bold] to start a new project.",
            extra={"rich": True},
        )
        raise SystemExit(1)


def needs_reinit() -> bool:
    """Check if an app needs to be reinitialized.

    Returns:
        Whether the app needs to be reinitialized.
    """
    # Make sure the .reflex directory exists.
    if not environment.REFLEX_DIR.get().exists():
        return True

    # Make sure the .web directory exists in frontend mode.
    if not get_web_dir().exists():
        return True

    if not _is_web_dir_up_to_date():
        return True

    if constants.IS_WINDOWS:
        logger.warning(
            """Windows Subsystem for Linux (WSL) is recommended for improving initial install times."""
        )

        if windows_check_onedrive_in_path():
            logger.warning(
                "Creating project directories in OneDrive may lead to performance issues. For optimal performance, It is recommended to avoid using OneDrive for your reflex app."
            )
    # No need to reinitialize if the app is already initialized.
    return False


def _is_web_dir_up_to_date() -> bool:
    """Check whether the web directory was built by this Reflex version and web template.

    Returns:
        Whether reflex.json in the web directory records the current version and template hash.
    """
    json_file = get_web_dir() / constants.Reflex.JSON
    if not json_file.exists():
        return False
    reflex_json = json.loads(json_file.read_text())
    return (
        reflex_json.get("version") == constants.Reflex.VERSION
        and reflex_json.get(WEB_TEMPLATE_HASH_KEY) == get_web_template_hash()
    )


@functools.cache
def get_web_template_hash() -> str:
    """Hash the paths and contents of the frontend template copied into the web directory.

    The version alone misses template changes that keep it, e.g. in an editable
    install or a fork, which would leave the web directory with stale files.

    Returns:
        The hex digest of the template tree, computed once per process.
    """
    template_dir = constants.Templates.Dirs.WEB_TEMPLATE
    digest = hashlib.sha256()
    for path in sorted(template_dir.rglob("*")):
        if not path.is_file():
            continue
        content = path.read_bytes()
        digest.update(
            f"{path.relative_to(template_dir).as_posix()}\0{len(content)}\0".encode()
        )
        digest.update(content)
    return digest.hexdigest()


def ensure_reflex_installation_id() -> int | None:
    """Ensures that a reflex distinct id has been generated and stored in the reflex directory.

    Returns:
        Distinct id.
    """
    try:
        logger.debug("Ensuring reflex installation id.")
        initialize_reflex_user_directory()
        installation_id_file = environment.REFLEX_DIR.get() / "installation_id"

        installation_id = None
        if installation_id_file.exists():
            with contextlib.suppress(Exception):
                installation_id = int(installation_id_file.read_text())
                # If anything goes wrong at all... just regenerate.
                # Like what? Examples:
                #     - file not exists
                #     - file not readable
                #     - content not parseable as an int

        if installation_id is None:
            # Generate a uuid4 and persist its 128-bit integer form. Storing the
            # int keeps the file readable by older Reflex versions; telemetry
            # re-encodes it as the canonical UUID string before sending.
            installation_id = uuid.uuid4().int
            installation_id_file.write_text(str(installation_id))
            # A freshly generated id is UUID-native, so record the new semantics
            # up front; there is no legacy numeric id for telemetry to alias.
            mark_uuid_distinct_id_semantics()
    except Exception as e:
        logger.debug(f"Failed to ensure reflex installation id: {e}")
        return None
    else:
        # If we get here, installation_id is definitely set
        return installation_id


def initialize_reflex_user_directory():
    """Initialize the reflex user directory."""
    logger.debug(f"Creating {environment.REFLEX_DIR.get()}")
    # Create the reflex directory.
    path_ops.mkdir(environment.REFLEX_DIR.get())


def initialize_frontend_dependencies():
    """Initialize all the frontend dependencies."""
    from reflex.utils.frontend_skeleton import initialize_web_directory
    from reflex.utils.js_runtimes import install_bun, validate_frontend_dependencies

    # validate dependencies before install
    logger.debug("Validating frontend dependencies.")
    validate_frontend_dependencies()
    # Install the frontend dependencies.
    logger.debug("Installing or validating bun.")
    install_bun()
    # Set up the web directory.
    initialize_web_directory()


def check_db_used() -> bool:
    """Check if the database is used.

    Returns:
        True if the database is used.
    """
    return bool(get_config().db_url)


def check_redis_used() -> bool:
    """Check if Redis is used.

    Returns:
        True if Redis is used.
    """
    return bool(get_config().redis_url)


def check_db_initialized() -> bool:
    """Check if the database migrations are initialized.

    Returns:
        True if the database is configured and the migration environment exists.
    """
    if get_config().db_url is None:
        logger.error(
            "db_url is not configured in rxconfig.py, so there is no database to "
            "migrate.",
            extra={"dedupe": True},
        )
        return False
    if not environment.ALEMBIC_CONFIG.get().exists():
        logger.error(
            "Database is not initialized. Run [bold]reflex db init[/bold] first.",
            extra={"dedupe": True, "rich": True},
        )
        return False
    from reflex.utils import migrations

    backup = migrations.update_legacy_env()
    if backup is not None:
        logger.info(migrations.UPDATED_ENV_MESSAGE.format(backup=backup))
    return True


def check_schema_up_to_date():
    """Warn when the models and the database schema differ (alembic check)."""
    if get_config().db_url is None or not environment.ALEMBIC_CONFIG.get().exists():
        return
    from alembic.util.exc import AutogenerateDiffsDetected, CommandError

    from reflex.utils import migrations

    if migrations.check_env() == "legacy":
        logger.error(migrations.LEGACY_ENV_HINT, extra={"dedupe": True, "rich": True})
        return
    try:
        migrations.run("--quiet", "check")
    except AutogenerateDiffsDetected:
        logger.error(
            "Detected database schema changes. Run [bold]reflex db makemigrations[/bold] "
            "to generate migration scripts.",
            extra={"rich": True},
        )
    except CommandError as command_error:
        logger.error(migrations.describe_error(command_error), extra={"rich": True})
    except Exception as error:
        # Reported, not raised: the app starts without the check, as it did when
        # earlier releases never ran env.py.
        migrations.report_failure(error)


@once
def get_user_tier():
    """Get the current user's tier.

    Returns:
        The current user's tier.
    """
    from reflex_cli.v2.utils import hosting

    authenticated_token = hosting.authenticated_token()
    return (
        authenticated_token[1].get("tier", "").lower()
        if authenticated_token[0]
        else "anonymous"
    )
