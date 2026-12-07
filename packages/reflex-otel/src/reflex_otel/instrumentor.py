"""The Reflex instrumentor: turns the framework's built-in trace points on."""

from __future__ import annotations

import inspect
import logging
import os
import re
from collections.abc import Callable, Collection
from typing import TYPE_CHECKING, Any, Literal

from opentelemetry import trace
from opentelemetry.instrumentation.instrumentor import BaseInstrumentor
from reflex_base import otel
from reflex_base.config import get_config
from reflex_base.environment import environment

if TYPE_CHECKING:
    from opentelemetry.metrics import MeterProvider
    from opentelemetry.trace import Span, TracerProvider

logger = logging.getLogger(__name__)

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
# Setting either asks for the SDK to be configured from the environment.
_EXPORTER_ENV_VARS = ("OTEL_TRACES_EXPORTER", "OTEL_METRICS_EXPORTER")
_TOKEN_PARAM = re.compile(r"\btoken=[^&#]*")
_REDACTED_TOKEN = "token=REDACTED"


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


def _configure_sdk_from_environment() -> None:
    """Install SDK providers from the ``OTEL_*`` environment when nobody has yet.

    Runs only when an exporter is requested through ``OTEL_TRACES_EXPORTER``
    or ``OTEL_METRICS_EXPORTER`` and the global tracer provider is still the
    API's proxy, i.e. neither the app nor ``opentelemetry-instrument`` set the
    SDK up. It is what lets an app module enable telemetry with a single,
    repeatable ``instrument()`` call instead of building providers itself.
    """
    if not any(os.environ.get(name) for name in _EXPORTER_ENV_VARS):
        return
    if not isinstance(trace.get_tracer_provider(), trace.ProxyTracerProvider):
        return
    try:
        # The configurator behind opentelemetry-instrument and the distro package.
        from opentelemetry.sdk._configuration import _OTelSDKConfigurator
    except ImportError:
        logger.warning(
            "OTEL_TRACES_EXPORTER / OTEL_METRICS_EXPORTER are set but "
            "opentelemetry-sdk is not installed; nothing is exported."
        )
        return
    try:
        _OTelSDKConfigurator().configure()
    except Exception:
        logger.exception(
            "Configuring the OpenTelemetry SDK from the environment failed:"
        )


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
    """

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
            **kwargs: ``tracer_provider`` and ``meter_provider`` select the
                providers (default: the global ones; when neither is given,
                ``OTEL_TRACES_EXPORTER`` / ``OTEL_METRICS_EXPORTER`` set and no
                SDK installed yet, the SDK is configured from ``OTEL_*``). ``excluded_urls`` is a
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
        from opentelemetry.util.http import parse_excluded_urls

        tracer_provider = kwargs.get("tracer_provider")
        meter_provider = kwargs.get("meter_provider")
        if tracer_provider is None and meter_provider is None:
            _configure_sdk_from_environment()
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
            # opentelemetry-instrumentation-asgi < 0.56b0 stores a str verbatim
            # and then calls .url_disabled() on it, failing every request.
            if isinstance(urls, str):
                urls = parse_excluded_urls(urls)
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

    def _uninstrument(self, **kwargs: Any) -> None:
        """Turn off the Reflex trace points.

        Args:
            **kwargs: Ignored.
        """
        otel.disable()
        _set_workflow_tracing(False)
