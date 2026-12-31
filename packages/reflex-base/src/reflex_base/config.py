"""The Reflex config."""

import dataclasses
import importlib
import logging
import math
import os
import sys
import threading
import tomllib
import urllib.parse
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from importlib.machinery import FileFinder, PathFinder
from pathlib import Path, PureWindowsPath
from types import ModuleType
from typing import TYPE_CHECKING, Annotated, Any, ClassVar, Literal

from reflex_base import constants
from reflex_base.constants.base import LiteralColorMode, LogLevel
from reflex_base.environment import EnvironmentVariables as EnvironmentVariables
from reflex_base.environment import EnvVar as EnvVar
from reflex_base.environment import (
    ExistingPath,
    SequenceOptions,
    _InvalidPlugin,
    _load_dotenv_from_files,
    _paths_from_env_files,
    interpret_env_var_value,
)
from reflex_base.environment import env_var as env_var
from reflex_base.environment import environment as environment
from reflex_base.plugins import Plugin
from reflex_base.plugins.sitemap import SitemapPlugin
from reflex_base.registry import RegistrationContext
from reflex_base.utils import console, log
from reflex_base.utils.exceptions import ConfigError, InvalidPluginConfigError
from reflex_base.utils.types import _isinstance

logger = logging.getLogger(__name__)

_REFLEX_TOML_KEY = "reflex"

# The config is built several times in one run; warn about each setting once.
_warned_react_compiler = False
_warned_auto_memoize = False


@dataclasses.dataclass(kw_only=True)
class DBConfig:
    """Database config."""

    engine: str
    username: str | None = ""
    password: str | None = ""
    host: str | None = ""
    port: int | None = None
    database: str

    @classmethod
    def postgresql(
        cls,
        database: str,
        username: str,
        password: str | None = None,
        host: str | None = None,
        port: int | None = 5432,
    ) -> "DBConfig":
        """Create an instance with postgresql engine.

        Args:
            database: Database name.
            username: Database username.
            password: Database password.
            host: Database host.
            port: Database port.

        Returns:
            DBConfig instance.
        """
        return cls(
            engine="postgresql",
            username=username,
            password=password,
            host=host,
            port=port,
            database=database,
        )

    @classmethod
    def postgresql_psycopg(
        cls,
        database: str,
        username: str,
        password: str | None = None,
        host: str | None = None,
        port: int | None = 5432,
    ) -> "DBConfig":
        """Create an instance with postgresql+psycopg engine.

        Args:
            database: Database name.
            username: Database username.
            password: Database password.
            host: Database host.
            port: Database port.

        Returns:
            DBConfig instance.
        """
        return cls(
            engine="postgresql+psycopg",
            username=username,
            password=password,
            host=host,
            port=port,
            database=database,
        )

    @classmethod
    def sqlite(
        cls,
        database: str,
    ) -> "DBConfig":
        """Create an instance with sqlite engine.

        Args:
            database: Database name.

        Returns:
            DBConfig instance.
        """
        return cls(
            engine="sqlite",
            database=database,
        )

    def get_url(self) -> str:
        """Get database URL.

        Returns:
            The database URL.
        """
        host = (
            f"{self.host}:{self.port}" if self.host and self.port else self.host or ""
        )
        username = urllib.parse.quote_plus(self.username) if self.username else ""
        password = urllib.parse.quote_plus(self.password) if self.password else ""

        if username:
            path = f"{username}:{password}@{host}" if password else f"{username}@{host}"
        else:
            path = f"{host}"

        return f"{self.engine}://{path}/{self.database}"


# These vars are not logged because they may contain sensitive information.
_sensitive_env_vars = {"DB_URL", "ASYNC_DB_URL", "REDIS_URL"}


@dataclasses.dataclass(kw_only=True)
class BaseConfig:
    """Base config for the Reflex app.

    Attributes:
        app_name: The name of the app (should match the name of the app directory).
        app_module_import: The path to the app module.
        loglevel: The log level to use.
        frontend_port: The port to run the frontend on. NOTE: When running in dev mode, the next available port will be used if this is taken.
        frontend_path: The path to run the frontend on. For example, "/app" will run the frontend on http://localhost:3000/app
        backend_port: The port to run the backend on. NOTE: When running in dev mode, the next available port will be used if this is taken.
        backend_path: The path prefix for backend routes. For example, "/api" mounts the event websocket, /ping, /_upload, and /_health under /api, and is automatically included in URLs baked into the frontend. Changing this requires a full `reflex run` restart — routes are registered at startup.
        api_url: The public backend URL. Set it when the backend uses a different hostname or an HTTPS port other than 443.
        deploy_url: The public url the frontend is hosted on, when it differs from the backend origin. Unset by default: in prod mode the backend then serves the frontend from its own origin, and frontend_url falls back to http://localhost:<frontend_port>.
        backend_host: The url the backend will be hosted on.
        trusted_proxy_hops: Number of trusted reverse proxies used to resolve client IPs from X-Forwarded-For, and the host and scheme of event websocket and session requests from X-Forwarded-Host and X-Forwarded-Proto. Defaults to 0, which ignores these headers.
        db_url: The database url used by rx.Model.
        async_db_url: The async database url used by rx.Model.
        redis_url: The redis url.
        telemetry_enabled: Telemetry opt-in.
        bun_path: The bun path.
        frozen_lockfile: Run frontend package manager in lockfile-enforcing mode (only honored by bun).
        static_page_generation_timeout: Timeout to do a production build of a frontend page.
        cors_allowed_origins: Comma-separated origins allowed to connect to the backend API. Defaults to any origin in development and the backend origin plus `deploy_url` (if set) in production. For [browser sessions](https://reflex.dev/docs/api-routes/sessions/#origins,-cookies,-and-embedding), list `EmbedPlugin` host origins explicitly because `"*"` does not grant session access.
        vite_allowed_hosts: Allowed hosts for the Vite dev server. Set to True to allow all hosts, or provide a list of hostnames (e.g. ["myservice.local"]) to allow specific ones. Prevents 403 errors in Docker, Codespaces, reverse proxies, etc.
        react_strict_mode: Whether to use React strict mode.
        react_compiler: Enable experimental React Compiler memoization for generated components in development and production. Defaults to False.
        auto_memoize: Wrap stateful page components in generated memo components. Disable only together with react_compiler, which then memoizes whole pages; without it, every state change re-renders the whole page. Defaults to True.
        frontend_css_minifier: The minifier for the CSS of production builds: "lightningcss", Vite's default, or "esbuild", which Reflex installs when selected. Lightning CSS rounds numbers to six significant digits, so Bootstrap's `8.33333333%` becomes `8.33333%` and can shift a layout by a fraction of a pixel; esbuild keeps them as written. With TailwindV4Plugin, selecting "esbuild" also sets `optimize: false` on `@tailwindcss/postcss` to skip its Lightning CSS pass so precision is preserved before Vite minifies.
        frontend_compression_formats: Pre-compressed frontend asset formats to generate for production builds. Supported values are "gzip", "brotli", and "zstd". Use an empty list to disable build-time pre-compression.
        frontend_packages: Additional frontend packages to install.
        frontend_lazy_bundled_libraries: Load optional dynamic-component libraries when a dynamic component is first evaluated, rather than importing their full namespaces on every page. Defaults to False for compatibility with scripts that read window.__reflex directly.
        state_manager_mode: Indicate which type of state manager to use.
        redis_lock_expiration: Maximum expiration lock time for redis state manager.
        redis_lock_warning_threshold: Maximum lock time before warning for redis state manager.
        redis_token_expiration: Token expiration time for redis state manager.
        session_token_ttl: Browser session lifetime in seconds, defaulting to seven days.
        session_token_refresh_interval: Session age in seconds before refreshing the cookie. None uses half the session TTL.
        session_token_max_age: Seconds after a browser session is first issued when renewal stops and the session ends, defaulting to seven days.
        env_file: Path to file containing key-values pairs to load into the environment; Dotenv format. Multiple files may be separated by os.pathsep. Requires the python-dotenv package.
        state_auto_setters: Whether to automatically create setters for state base vars.
        state_explicit_event_handlers: Whether only methods decorated with `@rx.event` become event handlers. By default every public method of a user-defined state is an event handler.
        default_color_mode: The default color mode for the app: "system" (follow the OS preference), "light", or "dark". Applies to the built-in color mode switcher and `color_mode_cond` without requiring a radix theme.
        show_built_with_reflex: Whether to display the sticky "Built with Reflex" badge on all pages.
        is_reflex_cloud: Whether the app is running in the reflex cloud environment.
        extra_overlay_function: Extra overlay function to run after the app is built. Formatted such that `from path_0.path_1... import path[-1]`, and calling it with no arguments would work. For example, "reflex_components_moment.moment".
        hydrate_fallback: Function returning the component shown while the page is hydrating (React Router's HydrateFallback), used when App.hydrate_fallback is not set. Formatted such that `from path_0.path_1... import path[-1]`, and calling it with no arguments would work. For example, "my_app.components.loading".
        plugins: List of plugins to use in the app.
        disable_plugins: List of plugin types to disable in the app.
        transport: The transport method for client-server communication.
        event_loop_blocking_threshold: Minimum event-loop blocking duration in seconds to report in development. Set to 0 to disable detection.
        browser_call_timeout: Seconds an awaited browser call, such as `await rx.call_script(...)` in a background event handler, waits for the browser's result before raising TimeoutError, or None to wait without a limit. A call's own `timeout=` overrides it.
        browser_call_grace_period: Seconds an awaited browser call survives its tab disconnecting: a reconnect to the same backend worker within it delivers the result, otherwise the call raises BrowserDisconnectedError.
    """

    app_name: str

    app_module_import: str | None = None

    loglevel: constants.LogLevel = constants.LogLevel.DEFAULT

    frontend_port: int | None = None

    frontend_path: str = ""

    backend_port: int | None = None

    backend_path: str = ""

    api_url: str = f"http://localhost:{constants.DefaultPorts.BACKEND_PORT}"

    deploy_url: str | None = None

    backend_host: str = "0.0.0.0"

    trusted_proxy_hops: int = 0

    db_url: str | None = None

    async_db_url: str | None = None

    redis_url: str | None = None

    telemetry_enabled: bool = True

    bun_path: ExistingPath = constants.Bun.DEFAULT_PATH

    frozen_lockfile: bool = True

    static_page_generation_timeout: int = 60

    cors_allowed_origins: Annotated[
        Sequence[str],
        SequenceOptions(delimiter=","),
    ] = dataclasses.field(default=("*",))

    vite_allowed_hosts: bool | list[str] = False

    react_strict_mode: bool = True

    react_compiler: bool = False

    auto_memoize: bool = True

    frontend_css_minifier: Literal["lightningcss", "esbuild"] = "lightningcss"

    frontend_compression_formats: Annotated[
        list[str],
        SequenceOptions(delimiter=",", strip=True),
    ] = dataclasses.field(default_factory=lambda: ["gzip"])

    frontend_packages: list[str] = dataclasses.field(default_factory=list)

    frontend_lazy_bundled_libraries: bool = False

    state_manager_mode: constants.StateManagerMode = constants.StateManagerMode.DISK

    redis_lock_expiration: int = constants.Expiration.LOCK

    redis_lock_warning_threshold: int = constants.Expiration.LOCK_WARNING_THRESHOLD

    redis_token_expiration: int = constants.Expiration.TOKEN

    session_token_ttl: int = 7 * 24 * 60 * 60  # Seven days, in seconds.

    session_token_refresh_interval: int | None = None

    session_token_max_age: int = 7 * 24 * 60 * 60  # Seven days, in seconds.

    # Attributes that were explicitly set by the user.
    _non_default_attributes: set[str] = dataclasses.field(
        default_factory=set, init=False
    )

    env_file: str | None = None

    state_auto_setters: bool = False

    state_explicit_event_handlers: bool = False

    default_color_mode: LiteralColorMode = "system"

    show_built_with_reflex: bool | None = None

    is_reflex_cloud: bool = False

    extra_overlay_function: str | None = None

    hydrate_fallback: str | None = None

    plugins: list[Plugin] = dataclasses.field(default_factory=list)

    disable_plugins: list[type[Plugin]] = dataclasses.field(default_factory=list)

    transport: Literal["websocket", "polling"] = "websocket"

    event_loop_blocking_threshold: float = 0.2

    browser_call_timeout: float | None = 30.0

    browser_call_grace_period: float = 5.0

    # Whether to skip plugin checks.
    _skip_plugins_checks: bool = dataclasses.field(default=False, repr=False)

    _prefixes: ClassVar[list[str]] = ["REFLEX_"]


_PLUGINS_ENABLED_BY_DEFAULT = [
    SitemapPlugin,
]


def _is_seconds(value: object, *, positive: bool) -> bool:
    """Whether a config value is a finite, non-negative number of seconds.

    Args:
        value: The configured value.
        positive: Whether 0 is rejected too.

    Returns:
        False for a bool, a non-number, a negative number, inf and nan.
    """
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and (value > 0 if positive else value >= 0)
        and value < math.inf
    )


def _check_browser_call_timeout(
    timeout: object, name: str, where: str, error: type[Exception]
) -> None:
    """Raise unless a browser call timeout is None or a positive, finite number of seconds.

    A timeout of 0 would fail the call before the browser can answer.

    Args:
        timeout: The timeout.
        name: The name the timeout is set under.
        where: Where it is set, as the error's fix names it after the name.
        error: The exception to raise.

    Raises:
        error: If the timeout is invalid.
    """
    if timeout is not None and not _is_seconds(timeout, positive=True):
        msg = (
            f"{name} is {timeout!r}, but awaited browser calls need a positive, "
            "finite number of seconds to wait for a result. Set "
            f"{name}{where} to a number of seconds such as 30, or to None to "
            "wait without a limit."
        )
        raise error(msg)


def _is_plain_path_segment(segment: str) -> bool:
    """Whether a URL path segment maps to a single directory name on every platform.

    Args:
        segment: One slash-delimited, non-empty segment of a configured path prefix.

    Returns:
        False for empty segments, trailing dots or spaces, and anything Windows
        would treat as a separator, drive, or root.
    """
    if segment.endswith((".", " ")):
        return False
    windows = PureWindowsPath(segment)
    return not windows.anchor and windows.parts == (segment,)


@dataclasses.dataclass(kw_only=True, init=False)
class Config(BaseConfig):
    """Configuration class for Reflex applications.

    The config defines runtime settings for your app including server ports, database connections,
    frontend packages, and deployment settings.

    By default, the config is defined in an `rxconfig.py` file in the root of your app:

    ```python
    # rxconfig.py
    import reflex as rx

    config = rx.Config(
        app_name="myapp",
        # Server configuration
        frontend_port=3000,
        backend_port=8000,
        # Database
        db_url="postgresql://user:pass@localhost:5432/mydb",
        # Additional frontend packages
        frontend_packages=["react-icons"],
        # CORS settings for production
        cors_allowed_origins=["https://mydomain.com"],
    )
    ```

    ## Environment Variable Overrides

    Any config value can be overridden by setting an environment variable with the `REFLEX_`
    prefix and the parameter name in uppercase:

    ```bash
    REFLEX_DB_URL="postgresql://user:pass@localhost/db" reflex run
    REFLEX_FRONTEND_PORT=3001 reflex run
    ```

    See the [configuration docs](https://reflex.dev/docs/advanced-onboarding/configuration) for a guided overview of the most commonly tweaked settings.
    """

    # Track whether the app name has already been validated for this Config instance.
    _app_name_is_valid: bool = dataclasses.field(default=False, repr=False)

    def _check_browser_call_settings(self) -> None:
        """Check the timeout and the grace period of awaited browser calls.

        Raises:
            ConfigError: If either is not a valid number of seconds.
        """
        _check_browser_call_timeout(
            self.browser_call_timeout,
            "browser_call_timeout",
            " in rxconfig.py",
            ConfigError,
        )
        if not _is_seconds(self.browser_call_grace_period, positive=False):
            msg = (
                f"browser_call_grace_period is {self.browser_call_grace_period!r}, "
                "but awaited browser calls need a non-negative, finite number of "
                "seconds to wait for a disconnected tab to reconnect. Set "
                "browser_call_grace_period in rxconfig.py to a number of seconds "
                "such as 5, or to 0 to fail the calls as soon as their tab "
                "disconnects."
            )
            raise ConfigError(msg)

    def _post_init(self, **kwargs):
        """Post-initialization method to set up the config.

        This method is called after the config is initialized. It sets up the
        environment variables, updates the config from the environment, and
        replaces default URLs if ports were set.

        Args:
            **kwargs: The kwargs passed to the Pydantic init method.

        Raises:
            ConfigError: If some values in the config are invalid.
        """
        class_fields = self.class_fields()
        for key, value in kwargs.items():
            if key not in class_fields:
                setattr(self, key, value)

        # Clean up this code when we remove plain envvar in 0.8.0
        env_loglevel = os.environ.get("REFLEX_LOGLEVEL")
        if env_loglevel is not None:
            env_loglevel = LogLevel(env_loglevel.lower())
        if env_loglevel or self.loglevel != LogLevel.DEFAULT:
            console.set_log_level(env_loglevel or self.loglevel)
        else:
            # In managed (CLI) mode, make sure backend workers render records;
            # outside the CLI this is a no-op and handlers stay untouched.
            log.ensure_configured()

        # Update the config from environment variables.
        env_kwargs = self.update_from_env()
        for key, env_value in env_kwargs.items():
            setattr(self, key, env_value)

        global _warned_auto_memoize, _warned_react_compiler
        if self.react_compiler and not _warned_react_compiler:
            _warned_react_compiler = True
            logger.warning(
                "react_compiler=True is experimental. React Compiler skips a "
                "component that it cannot compile and reports nothing, so some "
                "pages can stay unoptimized."
            )

        if (
            not self.auto_memoize
            and not self.react_compiler
            and not _warned_auto_memoize
        ):
            _warned_auto_memoize = True
            logger.warning(
                "auto_memoize=False without react_compiler=True disables page "
                "memoization. Every state change can re-render the whole page. "
                "Enable react_compiler=True or restore auto_memoize=True."
            )

        self._normalize_frontend_compression_formats()

        if (
            isinstance(self.trusted_proxy_hops, bool)
            or not isinstance(self.trusted_proxy_hops, int)
            or self.trusted_proxy_hops < 0
        ):
            msg = "trusted_proxy_hops must be a non-negative integer."
            raise ConfigError(msg)

        if not _is_seconds(self.event_loop_blocking_threshold, positive=False):
            msg = "event_loop_blocking_threshold must be a non-negative finite number."
            raise ConfigError(msg)

        self._check_browser_call_settings()

        # Normalize route prefixes to ensure they start with a slash.
        self._normalize_paths()

        # Normalize plugins: auto-instantiate Plugin subclasses, reject bad values.
        self._normalize_plugins()

        # Normalize disable_plugins: convert strings and Plugin subclasses to instances.
        self._normalize_disable_plugins()

        # Append any plugins declared via the REFLEX_EXTRA_PLUGINS env var (honoring
        # disable_plugins, which is normalized above).
        self._add_extra_plugins()

        # Add builtin plugins if not disabled.
        if not self._skip_plugins_checks:
            self._add_builtin_plugins()

        # Warn if state_auto_setters is explicitly set.
        if "state_auto_setters" in kwargs:
            if kwargs["state_auto_setters"]:
                reason = (
                    "auto setters will be removed; use explicit event handlers instead"
                )
            else:
                reason = "state_auto_setters=False is already the default and the option will be removed"
            console.deprecate(
                feature_name="state_auto_setters",
                reason=reason,
                deprecation_version="0.9.0",
                removal_version="1.0",
            )

        #   Update default URLs if ports were set
        kwargs.update(env_kwargs)
        self._non_default_attributes = set(kwargs.keys())
        self._replace_defaults(**kwargs)

        # Publish to the in-progress rxconfig.py import, if any, so States defined
        # after this Config in rxconfig.py resolve their flags from it.
        if (load := _config_load.get()) is not None:
            load.config = self

        if (
            self.state_manager_mode == constants.StateManagerMode.REDIS
            and not self.redis_url
        ):
            msg = f"{self._prefixes[0]}REDIS_URL is required when using the redis state manager."
            raise ConfigError(msg)

        allowed_color_modes = constants.LiteralColorMode.__args__
        if self.default_color_mode not in allowed_color_modes:
            msg = (
                f"default_color_mode must be one of "
                f"{allowed_color_modes}, but got {self.default_color_mode!r}."
            )
            raise ConfigError(msg)

    def _normalize_plugins(self):
        """Normalize ``plugins`` entries to Plugin instances.

        Auto-instantiates Plugin subclasses passed without parentheses (e.g.
        ``plugins=[SitemapPlugin]``) so they behave the same as
        ``plugins=[SitemapPlugin()]``. Any entry that is neither a Plugin
        subclass nor a Plugin instance raises ``ConfigError`` with a message
        that names the offending value, instead of failing later in the
        compiler with a confusing ``TypeError`` about a missing ``self``.

        An ``_InvalidPlugin`` (produced when a ``REFLEX_PLUGINS`` import path
        cannot be resolved) is fatal here: ``plugins`` is an explicit list of
        plugins the app needs, so a bad entry raises ``InvalidPluginConfigError``
        and the app cannot start.

        Raises:
            ConfigError: If an entry is neither a Plugin instance nor subclass.
            InvalidPluginConfigError: If an entry could not be loaded.
        """
        normalized: list[Plugin] = []
        invalid: list[_InvalidPlugin] = []
        for entry in self.plugins:
            if isinstance(entry, _InvalidPlugin):
                invalid.append(entry)
            elif isinstance(entry, Plugin):
                normalized.append(entry)
            elif isinstance(entry, type) and issubclass(entry, Plugin):
                try:
                    normalized.append(entry())
                except TypeError as exc:
                    msg = (
                        f"reflex.Config.plugins entry {entry.__name__!r} could not be "
                        f"instantiated and may require arguments; pass an instance "
                        f"instead, e.g. plugins=[{entry.__name__}(...)]."
                    )
                    raise InvalidPluginConfigError(msg) from exc
            else:
                msg = (
                    f"reflex.Config.plugins must contain Plugin instances, but got "
                    f"{entry!r} of type {type(entry).__name__}. "
                    f"Pass an instance, e.g. plugins=[SitemapPlugin()]."
                )
                raise InvalidPluginConfigError(msg)
        if invalid:
            details = ", ".join(p.describe() for p in invalid)
            msg = (
                f"reflex.Config.plugins contains plugin(s) that could not be loaded "
                f"(check REFLEX_PLUGINS import paths): {details}."
            )
            raise InvalidPluginConfigError(msg)
        self.plugins = normalized

    def _add_extra_plugins(self):
        """Append plugins declared via the ``REFLEX_EXTRA_PLUGINS`` env var.

        Unlike ``REFLEX_PLUGINS``, which *replaces* ``plugins`` entirely, this env
        var appends to the existing list so plugins configured in ``rxconfig.py``
        are preserved. Each entry is a fully qualified import path resolved to a
        Plugin *subclass* (not instantiated by the env machinery). For each class:

        - An invalid import path is warned about and skipped (a bad env entry is
          never fatal, since the app still has its configured plugins).
        - A type listed in ``disable_plugins`` is skipped *without* instantiating
          it, so a disabled plugin never runs its constructor.
        - A type already present in ``plugins`` is skipped, so a plugin is never
          run twice.
        - Otherwise the class is instantiated and appended; a constructor failure
          is warned about and skipped.
        """
        for plugin_class in environment.REFLEX_EXTRA_PLUGINS.get():
            if isinstance(plugin_class, _InvalidPlugin):
                logger.warning(
                    f"Ignoring invalid REFLEX_EXTRA_PLUGINS entry {plugin_class.describe()}."
                )
                continue
            if any(
                issubclass(plugin_class, disabled) for disabled in self.disable_plugins
            ):
                logger.debug(
                    f"Skipping REFLEX_EXTRA_PLUGINS entry {plugin_class.__name__!r} "
                    "because its type is listed in disable_plugins.",
                )
                continue
            if any(isinstance(existing, plugin_class) for existing in self.plugins):
                continue
            try:
                self.plugins.append(plugin_class())
            except Exception as exc:
                logger.warning(
                    f"Ignoring REFLEX_EXTRA_PLUGINS entry {plugin_class.__name__!r} "
                    f"that could not be instantiated: {exc}"
                )

    def _normalize_disable_plugins(self):
        """Normalize disable_plugins list entries to Plugin subclasses.

        Handles backward compatibility by converting strings (fully qualified
        import paths) and Plugin instances to their associated classes. An
        ``_InvalidPlugin`` (from an unresolvable ``REFLEX_DISABLE_PLUGINS`` import
        path) is warned about and dropped rather than crashing config load.
        """
        normalized: list[type[Plugin]] = []
        for entry in self.disable_plugins:
            if isinstance(entry, _InvalidPlugin):
                logger.warning(
                    f"Ignoring invalid disable_plugins entry {entry.describe()}. "
                    "Check the REFLEX_DISABLE_PLUGINS import path(s)."
                )
            elif isinstance(entry, type) and issubclass(entry, Plugin):
                normalized.append(entry)
            elif isinstance(entry, Plugin):
                normalized.append(type(entry))
            elif isinstance(entry, str):
                console.deprecate(
                    feature_name="Passing strings to disable_plugins",
                    reason="pass Plugin classes directly instead, e.g. disable_plugins=[SitemapPlugin]",
                    deprecation_version="0.8.28",
                    removal_version="1.0",
                )
                try:
                    from reflex_base.environment import interpret_plugin_class_env

                    normalized.append(
                        interpret_plugin_class_env(entry, "disable_plugins")
                    )
                except Exception:
                    logger.warning(
                        f"Failed to import plugin from string {entry!r} in disable_plugins. "
                        "Please pass Plugin subclasses directly.",
                    )
            else:
                logger.warning(
                    f"reflex.Config.disable_plugins should contain Plugin subclasses, but got {entry!r}.",
                )
        self.disable_plugins = normalized

    def _normalize_frontend_compression_formats(self):
        """Normalize and validate configured frontend compression formats.

        Raises:
            ConfigError: If an unsupported format name is configured.
        """
        supported = {"brotli", "gzip", "zstd"}
        normalized: list[str] = []
        seen: set[str] = set()
        for format_name in self.frontend_compression_formats:
            name = format_name.strip().lower()
            if not name or name in seen:
                continue
            if name not in supported:
                msg = (
                    f"frontend_compression_formats contains unsupported format "
                    f"{format_name!r}. Expected one of: {', '.join(sorted(supported))}."
                )
                raise ConfigError(msg)
            normalized.append(name)
            seen.add(name)
        self.frontend_compression_formats = normalized

    def _normalize_paths(self):
        """Ensure frontend and backend paths start with a slash if provided.

        Raises:
            ConfigError: If a frontend_path segment is not a plain directory name.
        """
        if self.frontend_path and not self.frontend_path.startswith("/"):
            self.frontend_path = f"/{self.frontend_path}"
        # frontend_path also names the directory below the build output that the
        # built frontend is relocated into and served from, so every segment must
        # be a plain directory name on POSIX and Windows alike.
        if self.frontend_path not in ("", "/"):
            for segment in (
                self.frontend_path.removeprefix("/").removesuffix("/").split("/")
            ):
                if not _is_plain_path_segment(segment):
                    msg = (
                        f"frontend_path {self.frontend_path!r} contains {segment!r}, "
                        "which is not a plain directory name "
                        "(no empty segments, trailing dots or spaces, backslashes, "
                        "or drive letters)."
                    )
                    raise ConfigError(msg)

        if self.backend_path and not self.backend_path.startswith("/"):
            self.backend_path = f"/{self.backend_path}"

    def _add_builtin_plugins(self):
        """Add the builtin plugins to the config."""
        for plugin in _PLUGINS_ENABLED_BY_DEFAULT:
            plugin_name = plugin.__module__ + "." + plugin.__qualname__
            if plugin not in self.disable_plugins:
                if not any(isinstance(p, plugin) for p in self.plugins):
                    logger.warning(
                        f"`{plugin_name}` plugin is enabled by default, but not explicitly added to the config. "
                        "If you want to use it, please add it to the `plugins` list in your config inside of `rxconfig.py`. "
                        f"To disable this plugin, add `{plugin.__name__}` to the `disable_plugins` list.",
                    )
                    self.plugins.append(plugin())
            else:
                if any(isinstance(p, plugin) for p in self.plugins):
                    logger.warning(
                        f"`{plugin_name}` is disabled in the config, but it is still present in the `plugins` list. "
                        "Please remove it from the `plugins` list in your config inside of `rxconfig.py`.",
                    )

    @classmethod
    def class_fields(cls) -> set[str]:
        """Get the fields of the config class.

        Returns:
            The fields of the config class.
        """
        return {field.name for field in dataclasses.fields(cls)}

    if not TYPE_CHECKING:

        def __init__(self, **kwargs):
            """Initialize the config values.

            Args:
                **kwargs: The kwargs to pass to the Pydantic init method.

            # noqa: DAR101 self
            """
            class_fields = self.class_fields()
            super().__init__(**{k: v for k, v in kwargs.items() if k in class_fields})
            self._post_init(**kwargs)

    def json(self) -> str:
        """Get the config as a JSON string.

        Returns:
            The config as a JSON string.
        """
        import json

        from reflex_base.utils.serializers import serialize

        return json.dumps(self, default=serialize)

    @staticmethod
    def _prepend_path(path: str, prefix: str) -> str:
        """Prepend ``prefix`` (normalized to ``/prefix``) to ``path`` when both are non-empty.

        Args:
            path: The path to prepend the prefix to.
            prefix: The configured prefix (e.g. ``frontend_path`` or ``backend_path``).

        Returns:
            The path with the prefix prepended if it begins with a slash, otherwise the original path.
        """
        if prefix and path.startswith("/"):
            return f"/{prefix.strip('/')}{path}"
        return path

    def prepend_frontend_path(self, path: str) -> str:
        """Prepend the frontend path to a given path.

        Args:
            path: The path to prepend the frontend path to.

        Returns:
            The path with the frontend path prepended if it begins with a slash, otherwise the original path.
        """
        return self._prepend_path(path, self.frontend_path)

    def prepend_backend_path(self, path: str) -> str:
        """Prepend the backend path to a given path.

        Args:
            path: The path to prepend the backend path to.

        Returns:
            The path with the backend path prepended if it begins with a slash, otherwise the original path.
        """
        return self._prepend_path(path, self.backend_path)

    @property
    def frontend_url(self) -> str:
        """The public url the frontend is reachable at.

        Returns:
            ``deploy_url`` when set, otherwise ``http://localhost:<frontend_port>``.
        """
        return (
            self.deploy_url
            or f"http://localhost:{self.frontend_port or constants.DefaultPorts.FRONTEND_PORT}"
        )

    @property
    def app_module(self) -> ModuleType | None:
        """The app module if `app_module_import` is set.

        Returns:
            The app module.
        """
        return (
            importlib.import_module(self.app_module_import)
            if self.app_module_import
            else None
        )

    @property
    def module(self) -> str:
        """The module name of the app.

        Returns:
            The module name.
        """
        if self.app_module_import is not None:
            return self.app_module_import
        return self.app_name + "." + self.app_name

    def update_from_env(self) -> dict[str, Any]:
        """Update the config values based on set environment variables.
        If there is a set env_file, it is loaded first.

        Returns:
            The updated config values.
        """
        load = _config_load.get()
        if self.env_file and (load is None or self.env_file != load.loaded_env_file):
            files = _paths_from_env_files(self.env_file)
            if load is not None and load.pyproject_root is not None:
                files = [load.pyproject_root / path for path in files]
            _load_dotenv_from_files(files)

        updated_values = {}
        # Iterate over the fields.
        for field in dataclasses.fields(self):
            # The env var name is the key in uppercase.
            environment_variable = None
            for prefix in self._prefixes:
                if environment_variable := os.environ.get(
                    f"{prefix}{field.name.upper()}"
                ):
                    break

            # If the env var is set, override the config value.
            if environment_variable and environment_variable.strip():
                # Interpret the value.
                value = interpret_env_var_value(
                    environment_variable,
                    field.type,
                    field.name,
                )

                # Set the value.
                updated_values[field.name] = value

                if field.name.upper() in _sensitive_env_vars:
                    environment_variable = "***"

                if value != getattr(self, field.name):
                    logger.debug(
                        f"Overriding config value {field.name} with env var {field.name.upper()}={environment_variable}",
                        extra={"dedupe": True},
                    )
        return updated_values

    def get_event_namespace(self) -> str:
        """Get the path that the backend Websocket server lists on.

        Returns:
            The namespace for websocket.
        """
        event_url = constants.Endpoint.EVENT.get_url()
        return urllib.parse.urlsplit(event_url).path

    def _replace_defaults(self, **kwargs):
        """Replace formatted defaults when the caller provides updates.

        Args:
            **kwargs: The kwargs passed to the config or from the env.
        """
        if "api_url" not in self._non_default_attributes and "backend_port" in kwargs:
            self.api_url = f"http://localhost:{kwargs['backend_port']}"

        if (
            "api_url" not in self._non_default_attributes
            and (replit_dev_domain := os.getenv("REPLIT_DEV_DOMAIN"))
            and (backend_port := kwargs.get("backend_port", self.backend_port))
        ):
            # On Replit.com interactively, keep the backend_port in API_URL.
            self.api_url = f"https://{replit_dev_domain}:{backend_port}"

    def _set_persistent(self, **kwargs):
        """Set values in this config and in the environment so they persist into subprocess.

        Args:
            **kwargs: The kwargs passed to the config.
        """
        for key, value in kwargs.items():
            if value is not None:
                os.environ[self._prefixes[0] + key.upper()] = str(value)
            setattr(self, key, value)
        self._non_default_attributes.update(kwargs)
        self._replace_defaults(**kwargs)


# Project-local modules first imported while loading rxconfig.py, and the
# project root they were recorded under. Evicted before a load from a different
# root so projects don't reuse each other's dependencies. A load from the same
# root keeps them: re-executing them would create a second copy of every class
# they define, distinct from the one the app already imported. Only mutated
# under _load_config_lock.
_config_module_deps: set[str] = set()
_config_module_deps_root: Path | None = None

# The rxconfig module that _get_config last executed. Any other rxconfig in
# sys.modules was imported by project code. Only mutated under _load_config_lock.
_loaded_config_module: ModuleType | None = None


class _ImportRecorder:
    """Meta-path finder that records import attempts made on one thread.

    Never resolves anything. Recording per thread keeps imports other threads
    happen to make during the window out of the rxconfig dep set, which a plain
    sys.modules diff cannot tell apart from rxconfig's own imports.
    """

    def __init__(self) -> None:
        """Initialize the recorder as inactive."""
        self._thread: int | None = None
        self.names: set[str] = set()

    def start(self) -> None:
        """Start recording imports made on the current thread."""
        self.names.clear()
        self._thread = threading.get_ident()

    def stop(self) -> None:
        """Stop recording; names stay readable."""
        self._thread = None

    def find_spec(self, fullname: str, path: Any = None, target: Any = None) -> None:
        """Record the import attempt without resolving it.

        Args:
            fullname: The module being imported.
            path: Unused.
            target: Unused.
        """
        if self._thread is not None and self._thread == threading.get_ident():
            self.names.add(fullname)


_import_recorder = _ImportRecorder()


def _project_local_modules(names: Iterable[str], project_root: Path) -> set[str]:
    """Filter recorded import names down to modules that live in the project.

    Args:
        names: Module names observed by the import recorder.
        project_root: The root that classifies a module as project-local.

    Returns:
        The names whose module file is under project_root and not installed.
    """
    project_local: set[str] = set()
    for name in names:
        origin = getattr(sys.modules.get(name), "__file__", None)
        if (
            origin
            and (path := Path(origin)).is_relative_to(project_root)
            and "site-packages" not in path.parts
        ):
            project_local.add(name)
    return project_local


@contextmanager
def _record_imports() -> Iterator[_ImportRecorder]:
    """Record imports made on the current thread while rxconfig loads.

    Yields:
        The recorder, readable after the block.
    """
    # Installed in place and never removed. Both ways of taking it back out are
    # unsafe: importlib._find_spec iterates the list object it read from
    # sys.meta_path (it only copies it since 3.14), so an in-place removal can
    # make a concurrent lookup skip a real finder, and rebinding the list drops
    # whatever another thread inserted meanwhile — reflex.components installs a
    # redirect finder on first import, and losing it is permanent.
    if _import_recorder not in sys.meta_path:
        sys.meta_path.insert(0, _import_recorder)
    _import_recorder.start()
    try:
        yield _import_recorder
    finally:
        _import_recorder.stop()


# Protect sys.path from concurrent modification during config loading.
_load_config_lock = threading.RLock()


@dataclasses.dataclass
class _ConfigLoad:
    """An in-progress project config load."""

    config: Config | None = None
    pyproject_root: Path | None = None
    loaded_env_file: str | None = None


# Set for the duration of _get_config() so States defined inside rxconfig.py see
# the Config being loaded (or env/default before it exists), never a stale one.
_config_load: ContextVar[_ConfigLoad | None] = ContextVar("_config_load", default=None)


def _get_state_flag(name: str) -> bool:
    """Resolve a boolean State-class creation flag without loading rxconfig.

    Uses the Config of the in-progress rxconfig.py import, else the Config cached
    on the active RegistrationContext, else the REFLEX_<NAME> env var, then
    False. Backend workers load the config before they import the app, so their
    States find it cached. Never loads rxconfig, since an rxconfig.py may import
    the very module defining the State.

    Args:
        name: The config field name.

    Returns:
        The resolved flag value.
    """
    load = _config_load.get()
    config = (
        load.config
        if load is not None
        else RegistrationContext.ensure_context()._config
    )
    if config is not None:
        return getattr(config, name)
    env_val = os.environ.get(Config._prefixes[0] + name.upper())
    if env_val and env_val.strip():
        return interpret_env_var_value(env_val, bool, name)
    return False


def get_state_auto_setters() -> bool:
    """Return whether state auto-setters are enabled, without importing rxconfig.

    Returns:
        Whether state auto-setters are enabled.
    """
    return _get_state_flag("state_auto_setters")


def get_state_explicit_event_handlers() -> bool:
    """Return whether only `@rx.event` methods become event handlers, without importing rxconfig.

    Returns:
        Whether explicit event handlers are required.
    """
    return _get_state_flag("state_explicit_event_handlers")


def _imported_config(project_root: Path) -> Config | None:
    """Get the config of an rxconfig module that project code already imported.

    Executing rxconfig.py again would create a second copy of every class it
    defines, distinct from the one the app module holds.

    Args:
        project_root: The resolved root the imported module must live under.

    Returns:
        The imported module's config, or None when project code has not
        imported rxconfig from project_root.
    """
    module = sys.modules.get(constants.Config.MODULE)
    if module is None or module is _loaded_config_module:
        return None
    origin = getattr(module, "__file__", None)
    # Resolve the origin too: a module imported through a symlink to the
    # project carries the link path, which the resolved root never matches.
    if not origin or not Path(origin).resolve().is_relative_to(project_root):
        return None
    # Read directly: a module still mid-import has no config yet, and loading
    # rxconfig.py again from inside its own import would never finish.
    return module.config


def _pyproject_settings(project_root: Path) -> dict[str, Any] | None:
    """Read the project's [tool.reflex] table, if present.

    Args:
        project_root: Directory containing the project.

    Returns:
        The Reflex table, or None for a project without one.

    Raises:
        ConfigError: If the TOML or the Reflex table is malformed.
    """
    path = project_root / constants.PyprojectToml.FILE
    try:
        with path.open("rb") as file:
            tool = tomllib.load(file).get("tool", {})
    except FileNotFoundError:
        return None
    except tomllib.TOMLDecodeError as err:
        msg = f"Invalid {path}: {err}"
        raise ConfigError(msg) from err
    if not isinstance(tool, dict) or _REFLEX_TOML_KEY not in tool:
        return None
    if not isinstance(settings := tool[_REFLEX_TOML_KEY], dict):
        msg = "[tool.reflex] must be a table in pyproject.toml."
        raise ConfigError(msg)
    return settings


def has_app_config() -> bool:
    """Check whether the current directory contains a Reflex project config.

    Returns:
        Whether this directory supplies a Python config or a [tool.reflex] table.
    """
    return (
        constants.Config.FILE.is_file()
        or (Path(constants.Config.MODULE) / "__init__.py").is_file()
        or _pyproject_settings(Path.cwd()) is not None
    )


def _uses_pyproject_config(project_root: Path) -> bool:
    """Check whether the project loads its configuration from TOML.

    Args:
        project_root: Directory containing the project.

    Returns:
        Whether the TOML table exists and no Python config takes precedence.
    """
    return (
        PathFinder.find_spec(constants.Config.MODULE, [str(project_root)]) is None
        and _pyproject_settings(project_root) is not None
    )


def _config_from_pyproject(project_root: Path, load: _ConfigLoad) -> Config:
    """Build a config from TOML, applying the selected profile before env overrides.

    Args:
        project_root: Directory containing the project.
        load: State shared with the Config constructor.

    Returns:
        The configured app, or the default config if no Reflex table exists.

    Raises:
        ConfigError: If the requested profile or settings are invalid.
    """
    settings = _pyproject_settings(project_root)
    if settings is None:
        return Config(app_name="", _skip_plugins_checks=True)
    profiles = settings.pop("profiles", {})
    if not isinstance(profiles, dict):
        msg = "[tool.reflex.profiles] must be a table in pyproject.toml."
        raise ConfigError(msg)
    load.pyproject_root = project_root
    if isinstance(env_file := settings.get("env_file"), str) and env_file:
        _load_dotenv_from_files([
            project_root / path for path in _paths_from_env_files(env_file)
        ])
        load.loaded_env_file = env_file
    if profile := environment.REFLEX_PROFILE.get():
        if profile not in profiles:
            msg = f"No Reflex profile {profile!r} in pyproject.toml."
            raise ConfigError(msg)
        if not isinstance(overrides := profiles[profile], dict):
            msg = f"Reflex profile {profile!r} must be a table in pyproject.toml."
            raise ConfigError(msg)
        settings.update(overrides)
    app_name = settings.get("app_name")
    if not isinstance(app_name, str) or not app_name:
        msg = "[tool.reflex] requires a nonempty app_name in pyproject.toml."
        raise ConfigError(msg)
    fields = {
        f.name: f for f in dataclasses.fields(Config) if not f.name.startswith("_")
    }
    for name, value in settings.items():
        if name not in fields:
            msg = f"Unknown Reflex setting {name!r} in pyproject.toml."
            raise ConfigError(msg)
        if name in ("plugins", "disable_plugins"):
            if not isinstance(value, list) or not all(
                isinstance(v, str) for v in value
            ):
                msg = f"[tool.reflex].{name} must be an array of plugin import paths."
                raise ConfigError(msg)
            settings[name] = [
                interpret_env_var_value(path, type[Plugin], name) for path in value
            ]
        elif name in ("loglevel", "state_manager_mode", "bun_path"):
            if not isinstance(value, str):
                msg = f"[tool.reflex].{name} must be a string."
                raise ConfigError(msg)
            settings[name] = interpret_env_var_value(value, fields[name].type, name)
        elif name == "cors_allowed_origins":
            if not isinstance(value, list) or not all(
                isinstance(origin, str) for origin in value
            ):
                msg = "[tool.reflex].cors_allowed_origins must be an array of strings."
                raise ConfigError(msg)
        elif not _isinstance(value, fields[name].type, nested=1):
            msg = (
                f"Invalid value type for [tool.reflex].{name}: {type(value).__name__}."
            )
            raise ConfigError(msg)
    return Config(**settings)


def _get_config(project_root: Path | None = None) -> Config:
    """Load the project config from rxconfig or the [tool.reflex] table.

    The project root is prepended to sys.path for the duration of the import so
    rxconfig.py and its project-local imports resolve ahead of installed
    packages. Prepending (not replacing sys.path) keeps concurrent imports in
    other threads working.

    Args:
        project_root: Directory to load the config from. Defaults to the
            current working directory, resolved once up front so an rxconfig.py
            that changes the cwd cannot move the root that the sys.path entry
            and the dependency classification below are based on.

    Returns:
        The app config.
    """
    global _config_module_deps_root, _loaded_config_module

    project_root = (project_root or Path.cwd()).resolve()
    with _load_config_lock:
        # A fresh str object, so the exact inserted entry can be removed by
        # identity: rxconfig.py may itself add or remove equal cwd entries,
        # which removal by value could confuse with caller-owned ones.
        cwd = str(project_root)
        sys.path.insert(0, cwd)
        load = _ConfigLoad()
        load_token = _config_load.set(load)
        try:
            # Never cache rxconfig itself — each load goes to disk so different
            # RegistrationContexts hold independent Config instances.
            sys.modules.pop(constants.Config.MODULE, None)
            # A newly created rxconfig.py takes precedence over a TOML config
            # even when the directory's mtime has not advanced since the last load.
            if isinstance(finder := sys.path_importer_cache.get(cwd), FileFinder):
                finder.invalidate_caches()
            if _config_module_deps_root != project_root:
                # Evict the previous project's dependencies so this project's
                # rxconfig.py imports its own, not same-named modules another
                # project directory left behind. Same-root loads skip this so
                # the modules the app imported stay the ones rxconfig.py sees.
                for dep in _config_module_deps:
                    sys.modules.pop(dep, None)
                _config_module_deps.clear()
                _config_module_deps_root = project_root
            # Only the requested project may supply rxconfig; searching all of
            # sys.path can pick up an unrelated editable app during reflex init.
            # PathFinder also supports a project-local rxconfig package.
            with _record_imports() as recorder:
                try:
                    if PathFinder.find_spec(constants.Config.MODULE, [cwd]) is None:
                        return _config_from_pyproject(project_root, load)
                    rxconfig = importlib.import_module(constants.Config.MODULE)
                    _loaded_config_module = rxconfig
                finally:
                    # Record even on failure so a later load from another root
                    # evicts what this one imported. Nothing is evicted here:
                    # Python already drops a module whose execution failed, and
                    # one that imported completely may be held by another
                    # thread, so it is kept like on any same-root reload.
                    _config_module_deps.update(
                        _project_local_modules(recorder.names, project_root)
                    )
            return rxconfig.config
        finally:
            _config_load.reset(load_token)
            for i, entry in enumerate(sys.path):
                if entry is cwd:
                    del sys.path[i]
                    break


if TYPE_CHECKING:
    from typing_extensions import deprecated

    @deprecated("Use _get_config() to load a config, or get_config() to read it")
    def _load_config() -> Config: ...

else:

    def _load_config() -> Config:
        """Load the config for the current working directory (deprecated).

        Returns:
            The app config.
        """
        console.deprecate(
            feature_name="_load_config()",
            reason="Use _get_config() to load a config from disk, or get_config() to read the config cached on the current RegistrationContext",
            deprecation_version="0.9.9.post1",
            removal_version="1.0",
        )
        return _get_config()


def get_config(reload: bool = False) -> Config:
    """Get the app config from the current RegistrationContext.

    The project config is loaded once per RegistrationContext and
    cached on the context thereafter. If no context is currently attached,
    one is created and attached automatically.

    Args:
        reload: Deprecated; force a fresh load of the config. Use
            reload_config() instead.

    Returns:
        The app config.
    """
    if reload:
        console.deprecate(
            feature_name="get_config(reload=True)",
            reason="Use reload_config() to force a fresh load of the config",
            deprecation_version="0.9.9",
            removal_version="1.0",
        )
        with _load_config_lock:
            return reload_config()
    ctx = RegistrationContext.ensure_context()
    if ctx._config is None:
        # Serialize check/load/set so threads sharing a context load once.
        with _load_config_lock:
            if ctx._config is None:
                ctx._set_config(_imported_config(Path.cwd().resolve()) or _get_config())
    return ctx.config


def reload_config() -> Config:
    """Force a fresh load of the config into the current RegistrationContext.

    Reloads the project config from disk and replaces any cached config on the current
    context. If the load fails, the context keeps its previous config.

    Returns:
        The freshly loaded app config.
    """
    ctx = RegistrationContext.ensure_context()
    config = _get_config()
    ctx._set_config(config)
    return config
