"""The Reflex instrumentor: turns the framework's built-in trace points on."""

from __future__ import annotations

import atexit
import importlib.util
import inspect
import logging
import os
import re
from collections.abc import Callable, Collection
from typing import TYPE_CHECKING, Any, Literal

from opentelemetry import trace
from opentelemetry.instrumentation.instrumentor import BaseInstrumentor
from opentelemetry.version import __version__ as _api_version
from reflex_base import otel
from reflex_base.config import get_config
from reflex_base.environment import environment

from reflex_otel._logs_api import NoOpLoggerProvider, get_logger_provider
from reflex_otel.logs import ReflexLogHandler

if TYPE_CHECKING:
    from opentelemetry.metrics import MeterProvider
    from opentelemetry.trace import Span, TracerProvider

    from reflex_otel._logs_api import LoggerProvider

logger = logging.getLogger(__name__)
# Parent of every Reflex package logger; the log bridge attaches here.
_REFLEX_LOGGER = logging.getLogger("reflex")

# Reflex's own attributes follow the current semantic conventions; the contrib
# ASGI middleware still defaults to the old HTTP names unless opted in, which
# would mix both generations in one trace. The contrib packages read the
# variable once per process, the first time any instrumentor's instrument()
# runs, so it is set as early as this package can: at import of this module,
# which every way of reaching the instrumentor goes through.
os.environ.setdefault("OTEL_SEMCONV_STABILITY_OPT_IN", "http")

# Per-message websocket spans are noise; Reflex emits one span per event instead.
_ASGI_EXCLUDED_SPANS: list[Literal["receive", "send"]] = ["receive", "send"]
# Frontend health polling; override with excluded_urls or the variables below.
_DEFAULT_EXCLUDED_URLS = "/ping"
_EXCLUDED_URLS_ENV_VARS = (
    "OTEL_PYTHON_REFLEX_EXCLUDED_URLS",
    "OTEL_PYTHON_EXCLUDED_URLS",
)
# Set to "true" to record workflow run, parent and event-key identifiers.
_WORKFLOW_IDENTIFIERS_ENV_VAR = "OTEL_PYTHON_REFLEX_WORKFLOW_IDENTIFIERS"
# The websocket connects with ?token=<client token>; the token authorizes access
# to the session's state, so it is stripped from the URL attributes the ASGI
# middleware records (old and current HTTP semantic conventions).
_URL_ATTRIBUTES = ("http.url", "url.full", "url.query")
# Naming an exporter in any of these asks for the SDK to be configured from
# the environment.
_LOGS_EXPORTER_ENV_VAR = "OTEL_LOGS_EXPORTER"
_EXPORTER_ENV_VARS = (
    "OTEL_TRACES_EXPORTER",
    "OTEL_METRICS_EXPORTER",
    _LOGS_EXPORTER_ENV_VAR,
)
# The lowest level the log bridge exports; defaults to INFO.
_LOG_LEVEL_ENV_VAR = "OTEL_PYTHON_REFLEX_LOG_LEVEL"
_TOKEN_PARAM = re.compile(r"\btoken=[^&#]*")
_REDACTED_TOKEN = "token=REDACTED"
# What configuring the SDK from the environment did: no exporter was named, a
# tracer provider was already set, it failed and said why, or it succeeded.
_SdkSetup = Literal["not-requested", "already-set", "failed", "configured"]
# Why OTEL_LOGS_EXPORTER alone set up no logger provider, by what configuring
# the SDK did; None when instrument() was given a provider and did not try. A
# failure was already reported, so it adds nothing.
_UNSET_LOGGER_PROVIDER_REASONS: dict[_SdkSetup | None, str] = {
    None: (
        "only when given no provider: pass logger_provider= as well, or set "
        "the global logger provider."
    ),
    "already-set": (
        "only while no tracer provider is set, and one already is: set the "
        "global logger provider where the tracer provider is set up, or pass "
        "logger_provider=."
    ),
}


def _default_excluded_urls() -> str:
    """URL patterns the ASGI middleware skips unless configured otherwise.

    Returns:
        The frontend health poll, plus the compiled frontend's static assets
        when the backend serves them (``reflex run --env prod`` on one port),
        where every chunk of a page load would otherwise get a span.
    """
    patterns = [_DEFAULT_EXCLUDED_URLS]
    if environment.REFLEX_MOUNT_FRONTEND_COMPILED_APP.get():
        assets = re.escape(get_config().prepend_frontend_path("/assets/"))
        patterns.append(f"^[a-z]+://[^/]+{assets}")
    return ",".join(patterns)


def _exporter_requested(name: str) -> bool:
    """Check whether an ``OTEL_*_EXPORTER`` variable names an exporter.

    Args:
        name: The variable.

    Returns:
        False when it is unset, empty or ``none``, as the SDK reads it.
    """
    return os.environ.get(name, "").strip().lower() not in ("", "none")


def _sdk_import_failure(err: ImportError) -> str:
    """Say why the SDK's configurator did not import, and what to do about it.

    Only an SDK whose code is absent is called not installed. An SDK older than
    the API is the usual reason one is present but does not load: it pins the
    API exactly, so upgrading this package alone can upgrade the API past it.

    Args:
        err: The error importing the configurator.

    Returns:
        The reason, with the advice that fits it.
    """
    if importlib.util.find_spec("opentelemetry.sdk") is None:
        return "opentelemetry-sdk is not installed; nothing is exported."
    try:
        # A module of its own, which loads where the rest of the SDK does not,
        # whatever distribution provided it.
        from opentelemetry.sdk.version import __version__ as sdk_version
    except ImportError:
        sdk_version = None
    if sdk_version is not None and sdk_version != _api_version:
        return (
            f"opentelemetry-sdk {sdk_version} does not load with "
            f"opentelemetry-api {_api_version} ({err}); nothing is exported. "
            "Install the opentelemetry-sdk release matching the API together "
            "with its exporters, e.g. pip install -U opentelemetry-sdk "
            "opentelemetry-exporter-otlp."
        )
    sdk = (
        "opentelemetry-sdk"
        if sdk_version is None
        else f"opentelemetry-sdk {sdk_version}"
    )
    return (
        f"{sdk} is present but does not load ({err}); nothing is exported. "
        f"Reinstall it at the version of opentelemetry-api, e.g. pip install "
        f"--force-reinstall opentelemetry-sdk=={_api_version}."
    )


def _configure_sdk_from_environment() -> _SdkSetup:
    """Install SDK providers from the ``OTEL_*`` environment when nobody has yet.

    Runs only when an exporter is requested through ``OTEL_TRACES_EXPORTER``,
    ``OTEL_METRICS_EXPORTER`` or ``OTEL_LOGS_EXPORTER`` and the global tracer
    provider is still the API's proxy, i.e. neither the app nor
    ``opentelemetry-instrument`` set the SDK up. It is what lets an app module
    enable telemetry with a single, repeatable ``instrument()`` call instead of
    building providers itself. A failure is logged here, including an SDK that
    does not import.

    Returns:
        What it did. A configuration that failed partway can leave some
        providers installed, so only this tells a failure from a tracer
        provider the app set.
    """
    if not any(_exporter_requested(name) for name in _EXPORTER_ENV_VARS):
        return "not-requested"
    if not isinstance(trace.get_tracer_provider(), trace.ProxyTracerProvider):
        return "already-set"
    try:
        # The configurator behind opentelemetry-instrument and the distro package.
        from opentelemetry.sdk._configuration import _OTelSDKConfigurator
    except ImportError as err:
        logger.warning(
            "OTEL_TRACES_EXPORTER / OTEL_METRICS_EXPORTER / OTEL_LOGS_EXPORTER "
            "are set but %s",
            _sdk_import_failure(err),
        )
        return "failed"
    try:
        _OTelSDKConfigurator().configure()
    except Exception:
        logger.exception(
            "Configuring the OpenTelemetry SDK from the environment failed:"
        )
        return "failed"
    return "configured"


def _workflow_identifiers(kwargs: dict[str, Any]) -> bool | None:
    """Read whether reflex-workflow spans should record run, parent and event keys.

    Args:
        kwargs: The arguments ``instrument()`` was called with.

    Returns:
        The ``workflow_identifiers`` argument if given, else whether
        OTEL_PYTHON_REFLEX_WORKFLOW_IDENTIFIERS is ``true`` when it is set, else
        None, which leaves whatever reflex-workflow was set to.
    """
    identifiers = kwargs.get("workflow_identifiers")
    if identifiers is None and (
        env := os.environ.get(_WORKFLOW_IDENTIFIERS_ENV_VAR, "").strip().lower()
    ):
        identifiers = env == "true"
    return identifiers


def _set_workflow_tracing(
    enabled: bool,
    tracer_provider: TracerProvider | None = None,
    meter_provider: MeterProvider | None = None,
    identifiers: bool | None = None,
) -> None:
    """Turn the reflex-workflow trace points on or off when that package is installed.

    Args:
        enabled: Whether to turn them on.
        tracer_provider: The provider to trace through when turning them on.
        meter_provider: The provider to record metrics through when turning
            them on.
        identifiers: Whether attempt spans record run, parent and event keys;
            None leaves whatever reflex-workflow was set to.
    """
    try:
        from reflex_workflow import otel as workflow_otel
    except ImportError:
        return
    if not enabled:
        workflow_otel.disable()
        return
    full: dict[str, Any] = {
        "tracer_provider": tracer_provider,
        "meter_provider": meter_provider,
    }
    if identifiers is not None:
        full["identifiers"] = identifiers
    # Older reflex-workflow releases take fewer arguments: identifiers came
    # after metrics. Only the binding is tried, so a TypeError raised inside
    # enable() is not mistaken for an older signature.
    candidates = [full, {k: v for k, v in full.items() if k != "identifiers"}]
    signature = inspect.signature(workflow_otel.enable)
    arguments: dict[str, Any] = {"tracer_provider": tracer_provider}
    for candidate in candidates:
        try:
            signature.bind(**candidate)
        except TypeError:
            continue
        arguments = candidate
        break
    if identifiers and "identifiers" not in arguments:
        logger.warning(
            "workflow_identifiers needs a newer reflex-workflow; "
            "workflow spans carry no identifiers."
        )
    workflow_otel.enable(**arguments)


def _bridge_log_level(level: int | str | None) -> int:
    """Resolve the lowest level the log bridge exports.

    Args:
        level: The ``log_level`` passed to ``instrument()``, if any: a stdlib
            level number or name.

    Returns:
        The level, from the argument, else ``OTEL_PYTHON_REFLEX_LOG_LEVEL``;
        ``INFO`` when neither is set or the value is not a level. ``NOTSET``
        becomes 1: on a logger it means "inherit", not "everything".
    """
    if level is None:
        level = os.environ.get(_LOG_LEVEL_ENV_VAR, "").strip() or None
        if level is None:
            return logging.INFO
    if isinstance(level, int):
        return max(level, 1)
    if level.isdigit():
        return max(int(level), 1)
    resolved = logging.getLevelNamesMapping().get(level.upper())
    if resolved is None:
        logger.warning(
            "Unknown log level %r for the Reflex log bridge; it exports INFO.",
            level,
        )
        return logging.INFO
    return max(resolved, 1)


def _logger_provider_unset() -> bool:
    """Check whether the global logger provider is still the API's placeholder.

    Until one is set, the API hands out a proxy (or, when told to, a no-op)
    that exports nothing. The proxy's class is private to the API, and moved
    module in opentelemetry-api 1.46, so it is recognized by name rather than
    imported; any other provider, the SDK's or a custom one, counts as set.

    Returns:
        Whether no logger provider has been set.
    """
    provider = get_logger_provider()
    return (
        isinstance(provider, NoOpLoggerProvider)
        or type(provider).__name__ == "ProxyLoggerProvider"
    )


def _attach_log_bridge(
    logger_provider: LoggerProvider | None,
    level: int | str | None,
    sdk_setup: _SdkSetup | None,
) -> ReflexLogHandler | None:
    """Send the ``reflex`` logger's records to the logs pipeline, when there is one.

    The handler emits only while the ``reflex`` logger does not propagate,
    i.e. under the reflex CLI, where a handler on the root logger never sees
    its records. It is attached whether or not the CLI has cut propagation
    yet: ``opentelemetry-instrument reflex run`` instruments before it does.
    Once the CLI has, the ``reflex`` logger is lowered to the bridge's level
    if that is below it, as the CLI does whenever it configures logging.

    Without a ``logger_provider`` the handler emits through the global one,
    which forwards to a provider set later. One still unset at this point gets
    a warning when ``OTEL_LOGS_EXPORTER`` alone was relied on to set it up:
    ``instrument()`` skips configuring the SDK from ``OTEL_*`` when given
    another provider, or when a tracer provider is already set. When it tried
    and failed, it has already said why.

    Args:
        logger_provider: The provider passed to ``instrument()``, if any.
        level: The ``log_level`` passed to ``instrument()``, if any.
        sdk_setup: What configuring the SDK from ``OTEL_*`` did, or None when
            ``instrument()`` was given a provider and did not try.

    Returns:
        The attached handler, or None when no logs pipeline is configured,
        including ``OTEL_LOGS_EXPORTER`` without ``opentelemetry-sdk`` to
        export through.
    """
    if logger_provider is None and (
        not _exporter_requested(_LOGS_EXPORTER_ENV_VAR)
        or importlib.util.find_spec("opentelemetry.sdk") is None
    ):
        return None
    if (
        logger_provider is None
        and (reason := _UNSET_LOGGER_PROVIDER_REASONS.get(sdk_setup)) is not None
        and _logger_provider_unset()
    ):
        logger.warning(
            "OTEL_LOGS_EXPORTER is set but no OpenTelemetry logger provider "
            "is; Reflex log records are not exported until one is. "
            "instrument() configures the SDK from OTEL_* %s",
            reason,
        )
    handler = ReflexLogHandler(
        _REFLEX_LOGGER, logger_provider, _bridge_log_level(level)
    )
    _REFLEX_LOGGER.addHandler(handler)
    if handler.emitting and handler.level < _REFLEX_LOGGER.getEffectiveLevel():
        _REFLEX_LOGGER.setLevel(handler.level)
    return handler


def _redact_token(span: Span, scope: Any) -> None:
    """Strip the client token from a server span's URL attributes.

    Args:
        span: The span the ASGI middleware opened for the request.
        scope: The ASGI scope (unused).
    """
    attributes = getattr(span, "attributes", None)
    if not attributes:
        return
    for key in _URL_ATTRIBUTES:
        value = attributes.get(key)
        if isinstance(value, str) and "token=" in value:
            span.set_attribute(key, _TOKEN_PARAM.sub(_REDACTED_TOKEN, value))


def _server_request_hook(
    user_hook: Callable[[Span, Any], None] | None,
) -> Callable[[Span, Any], None]:
    """Chain the token redaction in front of the user's server request hook.

    Args:
        user_hook: The hook passed to ``instrument()``, if any.

    Returns:
        The hook to install on the ASGI middleware.
    """
    if user_hook is None:
        return _redact_token

    def hook(span: Span, scope: Any) -> None:
        _redact_token(span, scope)
        user_hook(span, scope)

    return hook


class ReflexInstrumentor(BaseInstrumentor):
    """Enable the trace points and metrics built into the Reflex runtime.

    Usage::

        ReflexInstrumentor().instrument(tracer_provider=provider)

    or let ``opentelemetry-instrument`` load it through the
    ``opentelemetry_instrumentor`` entry point.

    Besides the per-event spans and metrics, the app's ASGI callable is
    wrapped in the OpenTelemetry ASGI middleware, so HTTP requests (uploads,
    custom API routes) and the websocket connection get server spans and
    HTTP metrics as well.

    When a logs pipeline is configured (``logger_provider=`` or
    ``OTEL_LOGS_EXPORTER``), the records of the ``reflex`` logger and every
    package logger under it are sent to it too while that logger does not
    propagate to the root logger, as under the reflex CLI. The bridge is
    detached at interpreter exit, ahead of the SDK's own shutdown, so a record
    logged while the process stops is not handed to a shut-down processor.
    """

    _log_handler: ReflexLogHandler | None = None

    def instrument(self, **kwargs: Any) -> None:
        """Turn the Reflex trace points on, once per process.

        A second call is a silent no-op, so the call needs no guard even when
        the app module is imported more than once (test harnesses do that).

        Args:
            **kwargs: See :meth:`_instrument`.
        """
        if self.is_instrumented_by_opentelemetry:
            return
        super().instrument(**kwargs)

    def instrumentation_dependencies(self) -> Collection[str]:
        """Return the requirements the base class checks before instrumenting.

        Empty on purpose: reflex-base is a hard dependency of this package, so
        the resolver already enforces its floor at install time. A runtime
        re-check would only reject the workspace's own development builds.

        Returns:
            No requirements.
        """
        return ()

    def _instrument(self, **kwargs: Any) -> None:
        """Turn on the Reflex trace points.

        Args:
            **kwargs: ``tracer_provider``, ``meter_provider`` and
                ``logger_provider`` select the providers (default: the global
                ones; when none is given, ``OTEL_TRACES_EXPORTER`` /
                ``OTEL_METRICS_EXPORTER`` / ``OTEL_LOGS_EXPORTER`` names an
                exporter and no SDK is installed yet, the SDK is configured
                from ``OTEL_*``). The ``reflex`` logger is bridged to the logs
                pipeline when ``logger_provider`` is given or
                ``OTEL_LOGS_EXPORTER`` names an exporter; ``log_level`` (a
                stdlib level number or name; default:
                ``OTEL_PYTHON_REFLEX_LOG_LEVEL``, else ``INFO``) is the lowest
                level it exports, whatever the CLI log level. ``excluded_urls`` is a
                comma-separated list of URL patterns the ASGI middleware skips
                (default: ``OTEL_PYTHON_REFLEX_EXCLUDED_URLS``, else
                ``OTEL_PYTHON_EXCLUDED_URLS``, else ``/ping`` plus the compiled
                frontend's ``/assets/`` when the backend serves it; pass ``""``
                to exclude nothing).
                ``server_request_hook``, ``client_request_hook`` and
                ``client_response_hook`` are forwarded to the ASGI middleware.
                ``workflow_identifiers`` records each reflex-workflow attempt's
                run, parent and event keys on its span (default:
                ``OTEL_PYTHON_REFLEX_WORKFLOW_IDENTIFIERS`` is ``true``; with
                neither set, the setting reflex-workflow already has is kept).
        """
        if os.environ.get("OTEL_SDK_DISABLED", "").strip().lower() == "true":
            # The SDK is a no-op; skip the per-event trace points as well.
            logger.info("OTEL_SDK_DISABLED is set; Reflex trace points stay off.")
            return
        # Imported here so `from reflex_otel import OtelPlugin` in rxconfig.py
        # stays cheap for CLI processes that never instrument.
        from opentelemetry.instrumentation.asgi import OpenTelemetryMiddleware

        tracer_provider = kwargs.get("tracer_provider")
        meter_provider = kwargs.get("meter_provider")
        logger_provider = kwargs.get("logger_provider")
        sdk_setup = (
            _configure_sdk_from_environment()
            if tracer_provider is None
            and meter_provider is None
            and logger_provider is None
            else None
        )
        excluded_urls = kwargs.get("excluded_urls")
        if excluded_urls is None:
            # A variable set to "" means "exclude nothing", like an empty kwarg.
            for name in _EXCLUDED_URLS_ENV_VARS:
                if (value := os.environ.get(name)) is not None:
                    excluded_urls = value
                    break

        def asgi_middleware(app: otel.ASGIApp) -> otel.ASGIApp:
            # Defaults resolve when the app builds its ASGI callable: only then
            # is it known whether the compiled frontend is mounted into it.
            urls = _default_excluded_urls() if excluded_urls is None else excluded_urls
            return OpenTelemetryMiddleware(
                app,
                excluded_urls=urls,
                server_request_hook=_server_request_hook(
                    kwargs.get("server_request_hook")
                ),
                client_request_hook=kwargs.get("client_request_hook"),
                client_response_hook=kwargs.get("client_response_hook"),
                tracer_provider=tracer_provider,
                meter_provider=meter_provider,
                exclude_spans=_ASGI_EXCLUDED_SPANS,
            )

        otel.enable(
            tracer_provider=tracer_provider,
            meter_provider=meter_provider,
            asgi_middleware_factory=asgi_middleware,
        )
        _set_workflow_tracing(
            True, tracer_provider, meter_provider, _workflow_identifiers(kwargs)
        )
        self._log_handler = _attach_log_bridge(
            logger_provider, kwargs.get("log_level"), sdk_setup
        )
        if self._log_handler is not None:
            # Registered after the SDK's providers, so it runs before their
            # shutdown: atexit runs last-registered first.
            atexit.register(self._detach_log_bridge)

    def _uninstrument(self, **kwargs: Any) -> None:
        """Turn off the Reflex trace points.

        Args:
            **kwargs: Ignored.
        """
        otel.disable()
        _set_workflow_tracing(False)
        atexit.unregister(self._detach_log_bridge)
        self._detach_log_bridge()

    def _detach_log_bridge(self) -> None:
        """Remove the log bridge from the ``reflex`` logger, if it is attached."""
        if self._log_handler is not None:
            _REFLEX_LOGGER.removeHandler(self._log_handler)
            self._log_handler = None
