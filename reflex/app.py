"""The main Reflex app."""

from __future__ import annotations

import asyncio
import contextlib
import copy
import dataclasses
import functools
import gc
import importlib
import inspect
import ipaddress
import json
import logging
import operator
import os
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import uuid
from collections import deque
from collections.abc import (
    AsyncIterator,
    Callable,
    Collection,
    Coroutine,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
from contextvars import Token
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, ForwardRef, overload

from reflex_base import constants, otel
from reflex_base.client_state import _collect_declarations
from reflex_base.components.component import Component, ComponentStyle
from reflex_base.config import Config, get_config
from reflex_base.context.base import BaseContext
from reflex_base.environment import auto_reload_cooldown, environment
from reflex_base.event import (
    _EVENT_FIELDS,
    Event,
    EventSpec,
    EventType,
    IndividualEventType,
    _check_not_undecorated_state_method,
    event_sequence,
    noop,
)
from reflex_base.event.context import EventContext, _authorize_server_access
from reflex_base.event.processor import BaseStateEventProcessor, EventProcessor
from reflex_base.event.processor.base_state_processor import (
    _process_middleware,
    process_event,
)
from reflex_base.event.processor.browser_calls import (
    RID_KEY,
    ClientToken,
    PageId,
    RequestId,
)
from reflex_base.event.processor.future import EventFuture
from reflex_base.registry import RegistrationContext
from reflex_base.session import (
    SHARED_TOKEN_PREFIX,
    SessionToken,
    SessionTokenManager,
    authorize,
)
from reflex_base.state.delta import _resolve_delta
from reflex_base.state.token import BaseStateToken
from reflex_base.telemetry_context import CompileTrigger, TelemetryContext
from reflex_base.utils import memo_paths
from reflex_base.utils.compat import MISSING_TYPE
from reflex_base.utils.imports import ImportVar
from reflex_base.utils.types import (
    ASGIApp,
    Message,
    Receive,
    Scope,
    Send,
    is_non_string_sequence,
)
from reflex_base.vars.base import Field, seeded_unique_variable_names
from reflex_base.vars.dep_tracking import is_dependency
from reflex_components_core.base.error_boundary import ErrorBoundary
from reflex_components_core.base.fragment import Fragment
from reflex_components_core.core.banner import (
    backend_disabled,
    connection_pulser,
    connection_toaster,
)
from reflex_components_core.core.breakpoints import set_breakpoints
from reflex_components_core.core.sticky import sticky
from reflex_components_core.plugin import UploadPlugin
from reflex_components_sonner.toast import toast
from socketio import ASGIApp as EngineIOApp
from socketio import AsyncNamespace, AsyncServer
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.middleware import cors
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from typing_extensions import Unpack, evaluate_forward_ref

from reflex._upload import UploadFile as UploadFile
from reflex.app_mixins import AppMixin, LifespanMixin, MiddlewareMixin
from reflex.app_mixins.lifespan import _transformer_lifespans
from reflex.compiler import compiler
from reflex.compiler.compiler import readable_name_from_component
from reflex.compiler.utils import installable_libraries
from reflex.istate.data import RouterData, SessionData
from reflex.istate.manager import StateManager, StateModificationContext
from reflex.istate.manager.memory import StateManagerMemory
from reflex.route import (
    extract_route_params,
    get_route_args,
    replace_brackets_with_keywords,
    verify_route_validity,
)
from reflex.session_middleware import (
    _DEFAULT_PORTS,
    SessionMiddleware,
    _clip,
    _origin_matches_request,
    _request_hosts,
    _trusted_forwarded_value,
    session_authorization_error,
    session_endpoint,
    ssr_server_origins,
    trusted_session_origins,
)
from reflex.state import BaseState, State, StateUpdate, all_base_state_classes
from reflex.utils import (
    exceptions,
    format,
    js_runtimes,
    prerequisites,
    telemetry_accounting,
)
from reflex.utils.exec import (
    get_backend_compile_trigger,
    get_compile_context,
    is_in_app_harness,
    is_prod_mode,
    is_testing_env,
    should_prerender_routes,
)
from reflex.utils.misc import is_page_meta_set, run_in_thread
from reflex.utils.token_manager import RedisTokenManager, TokenManager

logger = logging.getLogger(__name__)

if sys.version_info < (3, 13):
    from typing_extensions import deprecated
else:
    from warnings import deprecated

if sys.version_info >= (3, 14):
    from annotationlib import Format

if TYPE_CHECKING:
    from engineio import AsyncServer as AsyncEngineIOServer
    from reflex_base.plugins import Plugin
    from reflex_base.plugins.base import AddPageProtocol
    from reflex_base.vars import Var

    # Define custom types.
    ComponentCallable = Callable[[], Component | tuple[Component, ...] | str | Var]
else:
    ComponentCallable = Callable[[], Component | tuple[Component, ...] | str]

Reducer = Callable[[Event], Coroutine[Any, Any, StateUpdate]]


def default_frontend_exception_handler(exception: Exception) -> None:
    """Default frontend exception handler function.

    Args:
        exception: The exception.

    """
    logger.error(f"[Reflex Frontend Exception]\n {exception}\n")


def default_backend_exception_handler(exception: Exception) -> EventSpec:
    """Default backend exception handler function.

    Args:
        exception: The exception.

    Returns:
        EventSpec: The window alert event.

    """
    from reflex_components_sonner.toast import toast

    error = traceback.format_exception(
        type(exception), exception, exception.__traceback__
    )

    logger.error(f"[Reflex Backend Exception]\n {''.join(error)}\n")

    error_message = (
        ["Contact the website administrator."]
        if is_prod_mode()
        else [f"{type(exception).__name__}: {exception}", "See logs for details."]
    )

    return toast(
        "An error occurred.",
        level="error",
        fallback_to_alert=True,
        description="\n".join(error_message),
        position="top-center",
        id="backend_error",
        style={"width": "500px", "white-space": "pre-wrap"},
    )


def _resolve_import_path(import_path: str) -> Any:
    """Resolve a dotted import path to the object it refers to.

    The path is split on the final dot: everything before it is imported as a
    module, and the final segment is read as an attribute of that module
    (``from path_0.path_1... import path[-1]``).

    Args:
        import_path: The dotted import path (e.g. "my_app.components.loading").

    Returns:
        The object referenced by the import path.

    Raises:
        ValueError: If the path has no dot separating the module from the attribute.
    """
    module, _, attribute_name = import_path.rpartition(".")
    if not module:
        msg = (
            f"Invalid import path {import_path!r}: expected a dotted "
            "'module.attribute' path (e.g. 'my_app.components.loading')."
        )
        raise ValueError(msg)
    return getattr(importlib.import_module(module), attribute_name)


def _component_from_import_path(
    import_path: str, feature_name: str
) -> Component | None:
    """Resolve a dotted import path and render its callable into a component.

    The final segment of the path must be a no-arg callable returning a component.

    Args:
        import_path: The dotted import path to the component callable.
        feature_name: The config name to reference in the error message on failure.

    Returns:
        The resolved component, or None if it could not be loaded.
    """
    try:
        component = Fragment.create(_resolve_import_path(import_path)())
        component._get_all_imports()
    except Exception as e:
        from reflex.compiler.utils import save_error

        log_path = save_error(e)

        logger.error(
            f"Error loading {feature_name} {import_path}. Error saved to {log_path}"
        )
        return None

    return component


def extra_overlay_function() -> Component | None:
    """Extra overlay function to add to the overlay component.

    Returns:
        The extra overlay function.
    """
    extra_config = get_config().extra_overlay_function
    if extra_config:
        return _component_from_import_path(extra_config, "extra_overlay_function")
    return None


def default_overlay_component() -> Component:
    """Default overlay component included in the app wraps.

    Returns:
        The default overlay component, which is a connection banner/toaster set.
    """
    from reflex_base.components.memo import memo

    def default_overlay_components() -> Component:
        return Fragment.create(
            connection_pulser(),
            connection_toaster(),
            *(
                [backend_disabled()]
                if get_compile_context() == constants.CompileContext.DEPLOY
                else []
            ),
        )

    return Fragment.create(memo(default_overlay_components)())


def default_error_boundary(*children: Component, **props) -> Component:
    """Default error_boundary attribute for App.

    Args:
        *children: The children to render in the error boundary.
        **props: The props to pass to the error boundary.

    Returns:
        The default error_boundary, which is an ErrorBoundary.

    """
    return ErrorBoundary.create(
        *children,
        **props,
    )


def _reject_page_meta_fields(*values: Any) -> None:
    """Reject page metadata or on_load events given as a field with no frontend var.

    Args:
        *values: The page metadata values or on_load events.

    Raises:
        BackendVarFormatError: If a value is a field with no frontend var.
    """
    for value in values:
        if isinstance(value, Field):
            raise value._no_frontend_var_error()


@dataclasses.dataclass(
    frozen=True,
)
class UnevaluatedPage:
    """An uncompiled page."""

    component: Component | ComponentCallable
    route: str
    title: Var | str | None = None
    description: Var | str | None = None
    image: str = ""
    on_load: EventType[()] | None = None
    meta: Sequence[Mapping[str, Any] | Component] = ()
    context: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    _source_module: str | None = None

    def merged_with(self, other: UnevaluatedPage) -> UnevaluatedPage:
        """Merge the other page into this one.

        Args:
            other: The other page to merge with.

        Returns:
            The merged page.
        """
        return dataclasses.replace(
            self,
            title=self.title if self.title is not None else other.title,
            description=self.description
            if self.description is not None
            else other.description,
            on_load=self.on_load if self.on_load is not None else other.on_load,
            context=self.context if self.context is not None else other.context,
            _source_module=self._source_module
            if self._source_module is not None
            else other._source_module,
        )


@dataclasses.dataclass(frozen=True)
class _PreparedPage:
    """A validated page descriptor awaiting registration."""

    page: UnevaluatedPage
    route_args: dict[str, str]


def _route_arg_label(arg_type: str) -> str:
    """Return the human-readable label for a dynamic route argument type.

    Args:
        arg_type: The ``RouteArgType`` value.

    Returns:
        ``"list"`` for catch-all arguments, otherwise ``"single"``.
    """
    return "list" if arg_type == constants.RouteArgType.LIST else "single"


class _RootMiddleware:
    """The outermost ASGI layer: attach Reflex contexts and serve the lifespan.

    Many ASGI servers start each request with a fresh contextvars scope, so this
    middleware re-applies the RegistrationContext and EventContext that are
    needed for Reflex state and event processing. It answers the server's
    lifespan events itself, entering the given lifespan context in between.
    """

    def __init__(
        self,
        app: ASGIApp,
        reflex_app: App,
        lifespan: Callable[[Scope], contextlib.AbstractAsyncContextManager[Any]],
    ):
        """Wrap an ASGI app so that it runs with the Reflex contexts set.

        Args:
            app: The next ASGI app in the middleware stack.
            reflex_app: The Reflex app owning the contexts to attach.
            lifespan: Returns the context to enter for the server's lifespan scope.
        """
        self.app = app
        self.reflex_app = reflex_app
        self.lifespan = lifespan

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        self.reflex_app._set_contexts_internal()
        if scope["type"] == "lifespan":
            await self._serve_lifespan(scope, receive, send)
        else:
            await self.app(scope, receive, send)

    async def _serve_lifespan(self, scope: Scope, receive: Receive, send: Send):
        """Answer the server's lifespan events around the lifespan context.

        Args:
            scope: The lifespan scope.
            receive: Receives the server's lifespan events.
            send: Reports the outcome of startup and shutdown to the server.

        Raises:
            BaseException: Whatever made startup or shutdown fail, once reported.
        """
        started = False
        await receive()
        try:
            async with self.lifespan(scope):
                await send({"type": "lifespan.startup.complete"})
                started = True
                await receive()
        except BaseException:
            await send({
                "type": "lifespan.shutdown.failed"
                if started
                else "lifespan.startup.failed",
                "message": traceback.format_exc(),
            })
            raise
        await send({"type": "lifespan.shutdown.complete"})


class _DrainOversizedBodyMiddleware:
    """Drain an oversized polling POST, answer 400, and close its session.

    engine.io rejects a POST over ``max_http_buffer_size`` without reading its
    body, which strands the browser mid-send, and holds the 400 until a poll
    takes the session's CLOSE packet. This middleware reads the body first,
    answers itself, and closes the session without waiting for a poll.
    """

    def __init__(self, app: ASGIApp, eio: AsyncEngineIOServer) -> None:
        """Wrap the socket app.

        Args:
            app: The socket ASGI app.
            eio: The engine.io server whose buffer limit and sessions apply.
        """
        self.app = app
        self.eio = eio

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Drain and reject an oversized POST; pass other requests through.

        Args:
            scope: The ASGI connection scope.
            receive: The ASGI receive callable.
            send: The ASGI send callable.
        """
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or int(Headers(scope=scope).get("content-length", 0))
            <= self.eio.max_http_buffer_size
        ):
            await self.app(scope, receive, send)
            return
        while (await receive()).get("more_body"):
            pass
        await send({
            "type": "http.response.start",
            "status": 400,
            "headers": [(b"content-type", b"text/plain")],
        })
        await send({"type": "http.response.body", "body": b'"Bad Request"'})
        sid = urllib.parse.parse_qs(scope["query_string"].decode("latin-1")).get(
            "sid", [""]
        )[0]
        if socket := self.eio.sockets.get(sid):
            await socket.close(wait=False)


def _is_location_specifier(specifier: str) -> bool:
    """Check whether a dependency specifier points at a location.

    A location specifier names where a package comes from (a local path, a
    protocol like ``file:``/``github:``/``git+ssh:``, or a git ref) instead of
    naming a version. Its slashes belong to the location, so it must be kept
    whole rather than split into a version and a package subpath.

    Args:
        specifier: The part of an import name following ``package@``.

    Returns:
        Whether the specifier is a location rather than a version or dist-tag.
    """
    return (
        ":" in specifier or "#" in specifier or specifier.startswith((".", "/", "~/"))
    )


def _cors_origins_explicit(config: Config) -> bool:
    """Whether ``cors_allowed_origins`` was set in rxconfig.py or the environment.

    Args:
        config: The app config.

    Returns:
        Whether the configured origins are used exactly as given.
    """
    return "cors_allowed_origins" in config._non_default_attributes


def _cors_allowed_origins() -> list[str] | None:
    """Resolve the origins the backend accepts cross-origin requests from.

    An explicitly configured ``cors_allowed_origins`` is used as is. The
    ``["*"]`` default stays open in dev mode, but in prod mode it narrows to
    the origin of ``deploy_url``, and to those of an SSR server running next to
    the backend, so only the configured frontend can reach the backend. Without
    either the backend serves the frontend itself, so CORS is left unconfigured
    and only same-origin requests pass.

    Returns:
        The allowed origins, where ``["*"]`` means any origin, or None to
        leave CORS unconfigured.
    """
    config = get_config()
    if _cors_origins_explicit(config) or not is_prod_mode():
        return list(config.cors_allowed_origins)
    ssr_origins = ssr_server_origins(config)
    if not config.deploy_url:
        return ssr_origins or None
    # Match the browser's Origin serialization: lowercase host, no default port.
    parts = urllib.parse.urlsplit(config.deploy_url)
    host = parts.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    port = parts.port
    if port is None or port == _DEFAULT_PORTS.get(parts.scheme):
        return [f"{parts.scheme}://{host}", *ssr_origins]
    return [f"{parts.scheme}://{host}:{port}", *ssr_origins]


def _get_typed_signature(call: Callable) -> inspect.Signature:
    """Get the signature of a callable with its string annotations resolved.

    String annotations (``from __future__ import annotations`` or quoted forward
    references) are evaluated in the module that defines the callable, following
    ``__wrapped__`` and callable instances.

    Args:
        call: The callable to inspect.

    Returns:
        The signature with every resolvable annotation evaluated.
    """
    try:
        signature = inspect.signature(call, eval_str=True)
    except NameError:
        # Names imported only under TYPE_CHECKING cannot be evaluated at runtime.
        if sys.version_info >= (3, 14):
            signature = inspect.signature(call, annotation_format=Format.FORWARDREF)
        else:
            signature = inspect.signature(call)
    globalns = getattr(inspect.unwrap(call), "__globals__", {})
    return signature.replace(
        parameters=[
            param.replace(annotation=_get_typed_annotation(param.annotation, globalns))
            for param in signature.parameters.values()
        ],
        return_annotation=_get_typed_annotation(signature.return_annotation, globalns),
    )


def _get_typed_annotation(annotation: Any, globalns: dict[str, Any]) -> Any:
    """Evaluate a string annotation that is left after ``eval_str``.

    A quoted forward reference under ``from __future__ import annotations`` is a
    string again after one evaluation, so it is evaluated as a ``ForwardRef``.

    Args:
        annotation: The annotation to evaluate.
        globalns: The module namespace of the callable.

    Returns:
        The evaluated annotation, or the annotation unchanged when it is not a
        string or names something that is not defined at runtime.
    """
    if isinstance(annotation, str):
        try:
            return evaluate_forward_ref(ForwardRef(annotation), globals=globalns)
        except NameError:
            return annotation
    return annotation


def _is_port(text: str) -> bool:
    """Return whether text is a port number.

    Args:
        text: The text after the ``:`` of an address.

    Returns:
        Whether the text is ASCII digits for a number from 0 to 65535.
    """
    return len(text) <= 5 and text.isascii() and text.isdigit() and int(text) < 65536


def _forwarded_client_ip(entry: str) -> str | None:
    """Normalize an ``X-Forwarded-For`` entry to an IP address.

    Args:
        entry: The entry, an IP address with an optional port and IPv6 brackets.

    Returns:
        The normalized address, or None when the entry is not an IP address.
    """
    if entry.startswith("["):
        entry, closed, rest = entry[1:].partition("]")
        port_ok = not rest or (rest.startswith(":") and _is_port(rest[1:]))
        if not closed or not port_ok:
            return None
    elif entry.count(":") == 1:
        entry, _, port = entry.partition(":")
        if not _is_port(port):
            return None
    if "%" in entry:
        # A zone index only means something on the proxy's own host, and
        # ``ipaddress`` keeps it without validating it.
        return None
    try:
        ip = ipaddress.ip_address(entry)
    except ValueError:
        return None
    # A dual-stack proxy writes an IPv4 client as ``::ffff:a.b.c.d``.
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return str(ip)


class _SocketOriginCheck:
    """Decide which browser origins may open the event websocket.

    Engine.IO calls it as ``cors_allowed_origins`` with each request's
    ``Origin`` and environ. ``X-Forwarded-Host`` and ``X-Forwarded-Proto`` are
    read only through ``trusted_proxy_hops`` trusted proxies, as for the client
    IP. The first rejection logs a warning that names the setting which would
    let the origin in.
    """

    __slots__ = ("_origins", "_same_origin", "_trusted_proxy_hops", "_warned")

    def __init__(
        self, origins: Iterable[str], same_origin: bool, trusted_proxy_hops: int
    ):
        """Initialize the check.

        Args:
            origins: The origins accepted as is.
            same_origin: Whether to also accept the request's own origin.
            trusted_proxy_hops: The number of trusted reverse proxies.
        """
        self._origins = frozenset(origins)
        self._same_origin = same_origin
        self._trusted_proxy_hops = trusted_proxy_hops
        self._warned = False

    def __call__(self, origin: str | None, environ: Mapping[str, Any]) -> bool:
        """Check one request's origin.

        Args:
            origin: The request's ``Origin`` header, if any.
            environ: The WSGI-style environ engine.io built for the request.

        Returns:
            Whether the origin may connect.
        """
        if not origin:
            return False
        if origin in self._origins:
            return True
        if not self._same_origin:
            self._warn(
                origin,
                f"it is not in cors_allowed_origins {sorted(self._origins)}; if it "
                "is your frontend's origin, add it to cors_allowed_origins "
                "(REFLEX_CORS_ALLOWED_ORIGINS)",
            )
            return False
        hops = self._trusted_proxy_hops
        host = environ.get("HTTP_HOST")
        forwarded_host = environ.get("HTTP_X_FORWARDED_HOST")
        hosts, forwarded_proto = _request_hosts(
            host, forwarded_host, environ.get("HTTP_X_FORWARDED_PROTO"), hops
        )
        if _origin_matches_request(origin, hosts, forwarded_proto):
            return True
        if self._warned:
            return False
        # Any client can send this handshake, so the advice never makes the
        # rejected origin a setting's value.
        deploy_url = (
            "if it is your frontend's origin, set REFLEX_DEPLOY_URL on the backend "
            "to the frontend's public URL"
        )
        if (
            not hops
            and forwarded_host
            and _origin_matches_request(origin, (forwarded_host,), None)
        ):
            fix = (
                "the untrusted X-Forwarded-Host names that origin, so if only your "
                "reverse proxies can reach the backend, set trusted_proxy_hops "
                f"(REFLEX_TRUSTED_PROXY_HOPS) to their number; otherwise, {deploy_url}"
            )
        elif _origin_matches_request(origin, hosts, None):
            fix = (
                "the page was loaded over http but the trusted X-Forwarded-Proto "
                f"says {forwarded_proto}, so fix the reverse proxy's X-Forwarded-Proto "
                "or serve the page over https"
            )
        else:
            fix = (
                f"{deploy_url} or add it to cors_allowed_origins; a reverse proxy "
                "must forward the original Host header"
            )
        self._warn(
            origin,
            "in prod mode the backend accepts only its own origin (request Host "
            f"{_clip(host)}, X-Forwarded-Host {_clip(forwarded_host)} "
            + (
                f"trusted, X-Forwarded-Proto {_clip(forwarded_proto)} trusted"
                if hops
                else "ignored as trusted_proxy_hops is 0"
            )
            + ")"
            + (f" and {sorted(self._origins)}" if self._origins else "")
            + f"; {fix}",
        )
        return False

    def _warn(self, origin: str, reason: str):
        """Log the first rejection of this worker.

        Args:
            origin: The rejected origin.
            reason: Why it was rejected and how to allow it.
        """
        if self._warned:
            return
        self._warned = True
        logger.warning(
            f"Rejected an event websocket from origin {_clip(origin)}: {reason}. "
            "This warning is logged once per worker."
        )


def _socket_cors_allowed_origins() -> list[str] | _SocketOriginCheck:
    """Resolve the Socket.IO ``cors_allowed_origins`` for the event websocket.

    Unless ``cors_allowed_origins`` is set explicitly, the backend's own
    origin is accepted on top of the resolved origins, so setting
    ``deploy_url`` never locks out a frontend served by the backend itself.

    Returns:
        The resolved origins when they allow any origin or are an explicit
        empty list (which engine.io treats as no origin check), otherwise a
        check.
    """
    origins = _cors_allowed_origins()
    if origins is not None and (not origins or "*" in origins):
        return origins
    config = get_config()
    return _SocketOriginCheck(
        origins or (),
        same_origin=not _cors_origins_explicit(config),
        trusted_proxy_hops=config.trusted_proxy_hops,
    )


# Above any count a compile reaches, so no automatic full collection starts.
_DEFERRED_FULL_COLLECTION_THRESHOLD = 1 << 30
# CPython 3.14.0 to 3.14.4 collect the old generation incrementally: they ignore
# threshold2 and pace the old generation's increments by threshold1.
_INCREMENTAL_GC = (3, 14) <= sys.version_info[:3] < (3, 14, 5)
# The thresholds are process-wide and compiles can overlap in threads, so only
# the first block to enter defers and only the last to leave restores.
_deferral_lock = threading.Lock()
_deferral_depth = 0
_thresholds_before_deferral = gc.get_threshold()


@contextlib.contextmanager
def _defer_full_collections() -> Iterator[None]:
    """Hold back the cyclic GC's automatic full collections for the block.

    A compile keeps every page's component tree alive until it returns, so each
    full collection during it walks a heap that only grows. Young collections
    still free the short-lived cycles, and the first full collection after the
    block walks the compiled app once.

    Yields:
        None.
    """
    global _deferral_depth, _thresholds_before_deferral

    with _deferral_lock:
        if not _deferral_depth:
            _thresholds_before_deferral = gc.get_threshold()
            threshold0, threshold1, threshold2 = _thresholds_before_deferral
            if _INCREMENTAL_GC:
                gc.set_threshold(
                    threshold0, _DEFERRED_FULL_COLLECTION_THRESHOLD, threshold2
                )
            else:
                gc.set_threshold(
                    threshold0, threshold1, _DEFERRED_FULL_COLLECTION_THRESHOLD
                )
        _deferral_depth += 1
    try:
        yield
    finally:
        with _deferral_lock:
            _deferral_depth -= 1
            if not _deferral_depth:
                gc.set_threshold(*_thresholds_before_deferral)


@dataclasses.dataclass()
class App(MiddlewareMixin, LifespanMixin):
    """The main Reflex app that encapsulates the backend and frontend.

    Every Reflex app needs an app defined in its main module.

    ```python
    # app.py
    import reflex as rx

    # Define state and pages
    ...

    app = rx.App(
        # Set global level style.
        style={...},
        # Deprecated legacy shortcut for the Radix Themes plugin.
        theme=rx.theme(accent_color="blue"),
    )
    ```

    Attributes:
        theme: Deprecated legacy shortcut for configuring the app-level Radix [theme](https://reflex.dev/docs/styling/theming/).
        style: The [global style](https://reflex.dev/docs/styling/overview/#global-styles) for the app.
        stylesheets: A list of URLs to [stylesheets](https://reflex.dev/docs/styling/custom-stylesheets/) to include in the app.
        reset_style: Whether to include CSS reset for margin and padding. Defaults to True.
        app_wraps: App wraps to be applied to the whole app. Expected to be a dictionary of (order, name) to a function that takes whether the state is enabled and optionally returns a component.
        extra_app_wraps: Extra app wraps to be applied to the whole app.
        head_components: Components to add to the head of every page.
        sio: The Socket.IO AsyncServer instance.
        html_lang: The language to add to the html root tag of every page.
        html_custom_attrs: Attributes to add to the html root tag of every page.
        scroll_restoration: Whether React Router restores the scroll position of pages revisited through the history and resets it on navigation. Turn it off for a site whose links all load a new document, where the browser restores scroll positions itself.
        enable_state: Whether to enable [state](https://reflex.dev/docs/state/overview/) for the app. If False, the app will not use state.
        admin_dash: Removed. rx.AdminDash raises with a link to the migration guide.
        frontend_exception_handler: Frontend [error handler](https://reflex.dev/docs/utility-methods/exception-handlers/) function.
        backend_exception_handler: Backend [error handler](https://reflex.dev/docs/utility-methods/exception-handlers/) function.
        toaster: Put the [toast](https://reflex.dev/docs/library/overlay/toast/) provider in the app wrap.
        api_transformer: One or more transforms applied to the backend ASGI app before it runs — mount a FastAPI/Starlette app or wrap it in ASGI middleware. See the [API Transformer docs](https://reflex.dev/docs/api-routes/overview/) for examples.
    """

    theme: Component | None = dataclasses.field(default=None)

    style: ComponentStyle = dataclasses.field(default_factory=dict)

    stylesheets: list[str] = dataclasses.field(default_factory=list)

    reset_style: bool = dataclasses.field(default=True)

    app_wraps: dict[tuple[int, str], Callable[[bool], Component | None]] = (
        dataclasses.field(
            default_factory=lambda: {
                (55, "ErrorBoundary"): (
                    lambda stateful: default_error_boundary(
                        **({"on_error": noop()} if not stateful else {})
                    )
                ),
                (5, "Overlay"): (
                    lambda stateful: default_overlay_component() if stateful else None
                ),
                (4, "ExtraOverlay"): lambda stateful: extra_overlay_function(),
            }
        )
    )

    extra_app_wraps: dict[tuple[int, str], Callable[[bool], Component | None]] = (
        dataclasses.field(default_factory=dict)
    )

    head_components: list[Component] = dataclasses.field(default_factory=list)

    sio: AsyncServer | None = None

    html_lang: str | None = None

    html_custom_attrs: dict[str, str] | None = None

    scroll_restoration: bool = dataclasses.field(default=True, kw_only=True)

    # A map from a route to an unevaluated page.
    _unevaluated_pages: dict[str, UnevaluatedPage] = dataclasses.field(
        default_factory=dict
    )

    # Whether the plugins' ``register_route`` hooks have run for this app.
    _plugin_routes_registered: bool = False

    # A map from a page route to the component to render. Users should use `add_page`.
    _pages: dict[str, Component] = dataclasses.field(default_factory=dict)

    _cached_component_counts: dict[str, int] | None = dataclasses.field(default=None)

    # A mapping of pages which created states as they were being evaluated.
    _stateful_pages: dict[str, None] = dataclasses.field(default_factory=dict)

    # Routes whose page function has already been evaluated in this process.
    # Evaluating a page has global side effects (e.g. ComponentState.create
    # registers dynamic state classes), so a route must not be evaluated twice
    # in one process. A forked prod worker inherits this set from the parent
    # that already compiled and skips re-evaluation.
    _evaluated_pages: set[str] = dataclasses.field(default_factory=set)

    # The ASGI app __call__ built. Building it runs the plugins' post_compile
    # hooks and mounts onto the api and a Starlette api_transformer, none of
    # which can be repeated, so an app instance builds it once.
    _asgi_app: ASGIApp | None = None

    # How many lifecycle plugins have completed post_compile. A hook that raises
    # leaves the count, so the next call resumes at it rather than repeating
    # the hooks before it.
    _post_compiled_plugins: int = 0

    # The backend API object.
    _api: Starlette | None = None

    _session_token_manager: SessionTokenManager = dataclasses.field(
        init=False, repr=False
    )

    # The state class to use for the app.
    _state: type[BaseState] | None = None

    enable_state: bool = True

    # Class to manage many client states.
    _state_manager: StateManager | None = None

    # Mapping from a route to event handlers to trigger when the page loads.
    _load_events: dict[str, list[IndividualEventType[()]]] = dataclasses.field(
        default_factory=dict
    )

    # Removed integration; rx.AdminDash raises with a link to the migration guide.
    admin_dash: None = None

    # The async server name space.
    _event_namespace: EventNamespace | None = None

    # The processor queue for handling events.
    _event_processor: EventProcessor | None = None

    # Store the RegistrationContext to apply inside the ASGI callable task.
    _registration_context: RegistrationContext = dataclasses.field(
        default_factory=RegistrationContext.ensure_context
    )

    frontend_exception_handler: Callable[[Exception], None] = (
        default_frontend_exception_handler
    )

    backend_exception_handler: Callable[
        [Exception], EventSpec | list[EventSpec] | None
    ] = default_backend_exception_handler

    toaster: Component | None = dataclasses.field(default_factory=toast.provider)

    hydrate_fallback: Component | ComponentCallable | None = None

    api_transformer: (
        Sequence[Callable[[ASGIApp], ASGIApp] | Starlette]
        | Callable[[ASGIApp], ASGIApp]
        | Starlette
        | None
    ) = None

    @property
    def event_namespace(self) -> EventNamespace | None:
        """The event namespace.

        Returns:
            The event namespace.
        """
        return self._event_namespace

    @property
    def event_processor(self) -> EventProcessor:
        """The event processor.

        Raises:
            RuntimeError: If the event processor is not initialized.
        """
        if self._event_processor is None:
            msg = "Event processor is not initialized."
            raise RuntimeError(msg)
        return self._event_processor

    def __post_init__(self):
        """Initialize the app.

        Raises:
            ValueError: If the event namespace is not provided in the config.
                        Also, if there are multiple client subclasses of rx.BaseState(Subclasses of rx.BaseState should consist
                        of the DefaultState and the client app state).
        """
        # Special case to allow test cases have multiple subclasses of rx.BaseState.
        if not is_testing_env() and BaseState.__subclasses__() != [State]:
            # Only rx.State is allowed as Base State subclass.
            msg = "rx.BaseState cannot be subclassed directly. Use rx.State instead"
            raise ValueError(msg)

        self._registration_context._set_app(self)

        get_config()

        if "breakpoints" in self.style:
            set_breakpoints(self.style.pop("breakpoints"))

        # Set up the API.
        self._api = Starlette()
        self._add_default_endpoints()

        for clz in App.__mro__:
            if clz == App:
                continue
            if issubclass(clz, AppMixin):
                clz._init_mixin(self)

        if self.enable_state:
            self._enable_state()

        if sys.platform == "win32" and not is_prod_mode():
            # Hack to fix Windows hot reload issue.
            from reflex.utils.compat import windows_hot_reload_lifespan_hack

            self.register_lifespan_task(windows_hot_reload_lifespan_hack)

    def _enable_state(self) -> None:
        """Enable state for the app."""
        if not self._state:
            self._state = State
        self._setup_state()

    def _setup_state(self) -> None:
        """Set up the state for the app.

        Raises:
            RuntimeError: If the socket server is invalid.
        """
        if not self._state:
            return

        config = get_config()

        # Set up the state manager.
        self._state_manager = StateManager.create()

        # Read the auto-reload cooldown now so a deprecated name warns at startup
        # rather than on the first frontend error that consults it.
        auto_reload_cooldown()

        # Set up the Socket.IO AsyncServer.
        if not self.sio:
            self.sio = AsyncServer(
                async_mode="asgi",
                cors_allowed_origins=(
                    _socket_cors_allowed_origins()
                    if config.transport == "websocket"
                    else []
                ),
                cors_credentials=config.transport == "websocket",
                max_http_buffer_size=environment.REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE.get(),
                ping_interval=environment.REFLEX_SOCKET_INTERVAL.get().total_seconds(),
                ping_timeout=environment.REFLEX_SOCKET_TIMEOUT.get().total_seconds(),
                json=SimpleNamespace(
                    dumps=staticmethod(_sio_dumps),
                    loads=staticmethod(_sio_loads),
                ),
                allow_upgrades=False,
                transports=[config.transport],
                # Handlers here only parse and enqueue (or emit a pong), so run
                # them inline on the socket's receive loop instead of paying a
                # task creation and a loop hop per incoming message.
                async_handlers=False,
            )
        elif getattr(self.sio, "async_mode", "") != "asgi":
            msg = f"Custom `sio` must use `async_mode='asgi'`, not '{self.sio.async_mode}'."
            raise RuntimeError(msg)

        # Create the socket app. Note event endpoint constant replaces the default 'socket.io' path.
        socket_app = EngineIOApp(self.sio, socketio_path="")
        # Drain oversized polling POST bodies before engine.io rejects them, so
        # the 400 response does not strand a half-sent request on the client.
        drained_socket_app = _DrainOversizedBodyMiddleware(socket_app, self.sio.eio)
        namespace = config.get_event_namespace()

        # Create the event namespace and attach the main app. Not related to any paths.
        self._event_namespace = EventNamespace(namespace, self)

        # Register the event namespace with the socket.
        self.sio.register_namespace(self.event_namespace)
        # Mount the socket app with the API.
        if self._api:

            class HeaderMiddleware:
                def __init__(self, app: ASGIApp):
                    self.app = app

                async def __call__(self, scope: Scope, receive: Receive, send: Send):
                    original_send = send

                    async def modified_send(message: Message):
                        if message["type"] == "websocket.accept":
                            if scope.get("subprotocols"):
                                # The following *does* say "subprotocol" instead of "subprotocols", intentionally.
                                message["subprotocol"] = scope["subprotocols"][0]

                            headers = dict(message.get("headers", []))
                            header_key = b"sec-websocket-protocol"
                            if subprotocol := headers.get(header_key):
                                message["headers"] = [
                                    *message.get("headers", []),
                                    (header_key, subprotocol),
                                ]

                        return await original_send(message)

                    return await self.app(scope, receive, modified_send)

            socket_app_with_headers = HeaderMiddleware(drained_socket_app)
            self._api.mount(
                config.prepend_backend_path(str(constants.Endpoint.EVENT)),
                socket_app_with_headers,
            )

        # Check the exception handlers
        self._validate_exception_handlers()

        # Ensure the event processor starts and stops with the server.
        self.register_lifespan_task(self._setup_event_processor)

    def _set_contexts_internal(self) -> dict[type[BaseContext], Token]:
        """Set Reflex contexts if not already present, returning reset tokens.

        Returns:
            A dict mapping context class to the contextvars Token for each
            context that was set. Empty if all contexts were already present.
        """
        tokens: dict[type[BaseContext], Token] = {}

        if self._registration_context is not None:
            try:
                RegistrationContext.get()
            except LookupError:
                tokens[RegistrationContext] = RegistrationContext.set(
                    self._registration_context
                )

        if (
            self._event_processor is not None
            and self._event_processor._root_context is not None
        ):
            try:
                EventContext.get()
            except LookupError:
                tokens[EventContext] = EventContext.set(
                    self._event_processor._root_context
                )

        return tokens

    def set_contexts(self) -> contextlib.AbstractContextManager:
        """Set Reflex contexts needed for state and event processing.

        Pushes RegistrationContext and EventContext into the current
        contextvars scope, but only if they are not already set. The
        EventContext pushed here has no session: pass one to reach the state
        of a client.

        Can be used as a context manager::

            with app.set_contexts():
                async with app.modify_state(
                    token, session_token=SessionToken.SYSTEM
                ) as state:
                    ...

        Returns:
            A context manager that resets any contexts that were set on exit.
        """
        tokens = self._set_contexts_internal()
        if not tokens:
            return contextlib.nullcontext()
        stack = contextlib.ExitStack()
        for ctx_cls, tok in tokens.items():
            stack.callback(ctx_cls.reset, tok)
        return stack

    @contextlib.asynccontextmanager
    async def _setup_event_processor(self) -> AsyncIterator[None]:
        """Configure event processing with a fresh worker socket identity.

        Yields:
            None while the event processor is active.
        """
        # The app may have been imported before the server forked its workers.
        state_manager = self.state_manager
        state_manager._reset_instance_id()
        event_namespace = self.event_namespace
        if event_namespace is not None:
            event_namespace._token_manager._reset_instance_id()
        # Create the event processor.
        self._event_processor = BaseStateEventProcessor(
            middleware=self,
            backend_exception_handler=self.backend_exception_handler,
            event_loop_blocking_threshold=get_config().event_loop_blocking_threshold,
            browser_call_grace_period=get_config().browser_call_grace_period,
        )
        async with self._event_processor.configure(
            state_manager=state_manager,
            event_namespace=event_namespace,
        ):
            yield

    def __repr__(self) -> str:
        """Get the string representation of the app.

        Returns:
            The string representation of the app.
        """
        return f"<App state={self._state.__name__ if self._state else None}>"

    def __call__(self) -> ASGIApp:
        """Compile the app and build its ASGI app, once per app instance.

        A later call returns the ASGI app the first one built, without
        compiling again or running plugin hooks.

        The frontend is compiled only when the framework asks for it, as the
        ``reflex run`` dev backend does. Any other start, such as an ASGI server
        running the app directly, only evaluates the pages the backend needs.

        Returns:
            The backend ASGI app.
        """
        if self._asgi_app is None:
            self._asgi_app = self._build_asgi_app()
        return self._asgi_app

    def _build_asgi_app(self) -> ASGIApp:
        """Compile the app, run plugin post_compile hooks and wrap the backend api.

        Returns:
            The backend ASGI app.

        Raises:
            ValueError: If the app has not been initialized.
        """
        from reflex_base.vars.base import GLOBAL_CACHE

        from reflex.assets import remove_stale_external_asset_symlinks

        # Clean up stale symlinks in assets/external/ before compiling, so that
        # rx.asset(shared=True) symlink re-creation doesn't trigger further reloads.
        remove_stale_external_asset_symlinks()

        trigger = get_backend_compile_trigger()
        self._compile(
            prerender_routes=should_prerender_routes(),
            trigger=trigger,
            serving=True,
            # Reflex workers use the normal compile decision, including an
            # explicit skip after a build. A bare ASGI server has no such build.
            backend_only=not (
                environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE.get()
                or environment.REFLEX_SKIP_COMPILE.get()
                or is_in_app_harness()
            ),
        )

        # In preview mode the frontend is served as a mounted static bundle rather
        # than by the Vite dev server, so each hot reload must re-run the frontend
        # build against the freshly compiled output.
        if (
            trigger == "hot_reload"
            and environment.REFLEX_ENV_MODE.get() == constants.Env.PREVIEW
            and environment.REFLEX_MOUNT_FRONTEND_COMPILED_APP.get()
        ):
            from reflex.utils import build

            # The previous output is deleted before building, so a failed build
            # must fail hard rather than pretend to serve a frontend.
            build.build()

        for plugin in self._lifecycle_plugins()[self._post_compiled_plugins :]:
            plugin.post_compile(app=self)
            self._post_compiled_plugins += 1

        # We will not be making more vars, so we can clear the global cache to free up memory.
        GLOBAL_CACHE.clear()

        if not self._api:
            msg = "The app has not been initialized."
            raise ValueError(msg)

        api = asgi_app = self._api

        if environment.REFLEX_MOUNT_FRONTEND_COMPILED_APP.get():
            from reflex.utils.exec import get_frontend_mount

            asgi_app.routes.append(get_frontend_mount(router=self.router))

        # Lifespan events go to the outermost app, which may forward them, and to
        # each app a Starlette transformer mounts, as Starlette does not forward them.
        # Each app is paired with the innermost Starlette transformer it wraps, whose
        # lifespan only runs if that app forwards the events.
        lifespan_apps: list[tuple[ASGIApp, Starlette | None]] = []
        if self.api_transformer is not None:
            api_transformers: Sequence[Starlette | Callable[[ASGIApp], ASGIApp]] = (
                [self.api_transformer]
                if not isinstance(self.api_transformer, Sequence)
                else self.api_transformer
            )

            wrapped_transformer: Starlette | None = None
            for api_transformer in api_transformers:
                if isinstance(api_transformer, Starlette):
                    if any(
                        self._is_lifespan_task_registered(lifespan)
                        for lifespan in _transformer_lifespans(api_transformer)
                    ):
                        logger.warning(
                            f"The lifespan of api_transformer {api_transformer!r} is "
                            "also registered with register_lifespan_task, so it runs "
                            "twice: Reflex now runs a transformer's own lifespan. "
                            "Remove the register_lifespan_task call."
                        )
                    if asgi_app is not api:
                        lifespan_apps.append((asgi_app, wrapped_transformer))
                    # Mount the api to the starlette app.
                    api_transformer.add_exception_handler(
                        exceptions.SessionAuthorizationError,
                        session_authorization_error,
                    )
                    api_transformer.mount("", asgi_app)
                    asgi_app = api_transformer
                    wrapped_transformer = api_transformer
                else:
                    # Transform the asgi app.
                    asgi_app = api_transformer(asgi_app)

            if asgi_app is not api:
                lifespan_apps.append((asgi_app, wrapped_transformer))

        cors_options = App._cors_options()
        asgi_app = SessionMiddleware(
            asgi_app,
            manager=self._session_token_manager,
            trusted_proxy_hops=get_config().trusted_proxy_hops,
        )
        top_asgi_app = _RootMiddleware(
            # Covers the routes a callable transformer adds and the 500 responses
            # that the outermost Starlette app's error handler sends.
            (
                cors.CORSMiddleware(asgi_app, **cors_options)
                if cors_options is not None
                else asgi_app
            ),
            reflex_app=self,
            lifespan=functools.partial(self._run_lifespan, api, lifespan_apps),
        )
        if otel.asgi_middleware is not None:
            return otel.asgi_middleware(top_asgi_app)
        return top_asgi_app

    def _add_default_endpoints(self):
        """Add the framework's HTTP endpoints."""
        # To test the server.
        if not self._api:
            return

        config = get_config()
        self._session_token_manager = SessionTokenManager(
            config.app_name,
            ttl=config.session_token_ttl,
            refresh_interval=config.session_token_refresh_interval,
            max_age=config.session_token_max_age,
        )
        self._api.add_exception_handler(
            exceptions.SessionAuthorizationError, session_authorization_error
        )
        self._api.add_route(
            config.prepend_backend_path("/_reflex/session"),
            self._issue_session,
            methods=["POST"],
        )
        self._api.add_route(
            config.prepend_backend_path(str(constants.Endpoint.PING)),
            ping,
            methods=["GET"],
        )
        self._api.add_route(
            config.prepend_backend_path(str(constants.Endpoint.HEALTH)),
            health,
            methods=["GET"],
        )
        if config.runtime_ssr:
            self._api.add_route(
                config.prepend_backend_path(str(constants.Endpoint.SSR_DATA)),
                ssr_data(self),
                methods=["POST"],
            )

    async def _issue_session(self, request: Request) -> Response:
        """Issue a browser session using the current public URLs.

        Args:
            request: The incoming session request.

        Returns:
            Session metadata and the HttpOnly cookie.
        """
        config = get_config()
        return await session_endpoint(
            request,
            manager=self._session_token_manager,
            allowed_origins=trusted_session_origins(config),
            trusted_proxy_hops=config.trusted_proxy_hops,
        )

    @staticmethod
    def _lifecycle_plugins() -> list[Plugin]:
        """The plugins the app's lifecycle hooks run, in order.

        Returns:
            An implicit ``UploadPlugin`` when the config lists none in
            ``plugins``, first so the upload route precedes any route a
            configured plugin adds, then the configured plugins.
        """
        plugins = list(get_config().plugins)
        if (upload_plugin := UploadPlugin.create_implicit()) is not None:
            plugins.insert(0, upload_plugin)
        return plugins

    @staticmethod
    def _cors_options() -> dict[str, Any] | None:
        """Get the options of the CORS middleware.

        Returns:
            The keyword arguments for ``CORSMiddleware``, or None when CORS is
            left unconfigured so only same-origin requests are served.
        """
        allow_origins = _cors_allowed_origins()
        if allow_origins is None:
            return None
        return {
            "allow_credentials": True,
            "allow_methods": ["*"],
            "allow_headers": ["*"],
            "allow_origins": allow_origins,
        }

    @property
    def state_manager(self) -> StateManager:
        """The state manager.

        Returns:
            The initialized state manager.

        Raises:
            ValueError: if the state has not been initialized.
        """
        if self._state_manager is None:
            msg = "The state manager has not been initialized."
            raise ValueError(msg)
        return self._state_manager

    @staticmethod
    def _generate_component(component: Component | ComponentCallable) -> Component:
        """Generate a component from a callable.

        Args:
            component: The component function to call or Component to return as-is.

        Returns:
            The generated component.
        """
        from reflex.compiler.compiler import into_component

        return into_component(component)

    @staticmethod
    def _page_route_key(
        component: Component | ComponentCallable | None, route: str | None
    ) -> str | None:
        """Derive the normalized route used to register a page.

        Args:
            component: The page component or component callable.
            route: The explicit route, if any.

        Returns:
            The normalized route, or ``None`` when no route can be derived.
        """
        if route is not None:
            return format.format_route(route)
        if isinstance(component, Callable):
            return format.format_route(format.to_kebab_case(component.__name__))
        return None

    def add_page(
        self,
        component: Component | ComponentCallable | None = None,
        route: str | None = None,
        title: str | Var | None = None,
        description: str | Var | None = None,
        image: str = constants.DefaultPage.IMAGE,
        on_load: EventType[()] | None = None,
        meta: Sequence[Mapping[str, Any] | Component] = constants.DefaultPage.META_LIST,
        context: dict[str, Any] | None = None,
    ):
        """Add a page to the app.

        If the component is a callable, by default the route is the name of the
        function. Otherwise, a route must be provided.

        Args:
            component: The component to display at the page.
            route: The route to display the component at.
            title: The title of the page.
            description: The description of the page.
            image: The URL of the page's og:image preview, none if empty.
            on_load: The event handler(s) that will be called each time the page load.
            meta: The metadata of the page.
            context: Values passed to page for custom page-specific logic.

        Raises:
            BackendVarFormatError: When title, description, image or on_load is a field with no frontend var.
            PageValueError: When the component is not set for a non-404 page.
            RouteValueError: When the specified route name already exists.
            ValueError: When the route syntax is invalid.
        """
        self._register_prepared_page(
            self._prepare_page(
                component,
                route,
                title,
                description,
                image,
                on_load,
                meta,
                context,
            )
        )

    def _prepare_page(
        self,
        component: Component | ComponentCallable | None = None,
        route: str | None = None,
        title: str | Var | None = None,
        description: str | Var | None = None,
        image: str = constants.DefaultPage.IMAGE,
        on_load: EventType[()] | None = None,
        meta: Sequence[Mapping[str, Any] | Component] = constants.DefaultPage.META_LIST,
        context: dict[str, Any] | None = None,
    ) -> _PreparedPage:
        """Validate and normalize a page without mutating app route state.

        App subclasses that extend ``add_page`` arguments should perform their
        pure argument normalization here so staged plugin contributions and
        direct page registration share the same preparation path.

        Args:
            component: The component to display at the page.
            route: The route to display the component at.
            title: The title of the page.
            description: The description of the page.
            image: The URL of the page's og:image preview, none if empty.
            on_load: The event handler(s) called each time the page loads.
            meta: The metadata of the page.
            context: Values passed to page for custom page-specific logic.

        Returns:
            The validated page descriptor and its dynamic route arguments.

        Raises:
            BackendVarFormatError: When title, description, image or on_load is a field with no frontend var.
            PageValueError: When the component is not set for a non-404 page.
            RouteValueError: When a route cannot be derived.
            ValueError: When the route syntax is invalid.
        """
        _reject_page_meta_fields(title, description, image)
        _reject_page_meta_fields(
            *(on_load if is_non_string_sequence(on_load) else [on_load])
        )
        route = self._page_route_key(component, route)
        if route is None:
            msg = "Route must be set if component is not a callable."
            raise exceptions.RouteValueError(msg)

        default_404 = route == constants.Page404.SLUG and component is None
        if route == constants.Page404.SLUG:
            if component is None:
                from reflex_components_core.el.elements import span

                component = span("404: Page not found")
            if not is_page_meta_set(title):
                title = constants.Page404.TITLE
            if not is_page_meta_set(description):
                description = constants.Page404.DESCRIPTION
        else:
            if component is None:
                msg = "Component must be set for a non-404 page."
                raise exceptions.PageValueError(msg)

        # Check if the route given is valid
        verify_route_validity(route)

        for load_event in event_sequence(on_load):
            _check_not_undecorated_state_method(load_event, "on_load")

        if default_404:
            # The framework's page, so no user module to mirror.
            source_module = None
        elif isinstance(component, Callable):
            source_module = memo_paths.capture_source_module(component)
        else:
            # The user passed a pre-built Component instance — fall back to
            # walking the call stack from add_page's caller.
            source_module = memo_paths.resolve_user_module_from_frame(skip=1)

        unevaluated_page = UnevaluatedPage(
            component=component,
            route=route,
            title=title,
            description=description,
            image=image,
            on_load=on_load,
            meta=meta,
            context=context or {},
            _source_module=source_module,
        )

        return _PreparedPage(
            page=unevaluated_page,
            route_args=get_route_args(route),
        )

    def _register_prepared_page(self, prepared: _PreparedPage) -> None:
        """Resolve conflicts and commit one directly added page.

        Args:
            prepared: The validated page descriptor to register.

        Raises:
            RouteValueError: When another component already owns the route.
        """
        page = prepared.page
        if page.route in self._unevaluated_pages:
            existing_page = self._unevaluated_pages[page.route]
            if existing_page.component is page.component:
                prepared = dataclasses.replace(
                    prepared,
                    page=page.merged_with(existing_page),
                )
                logger.warning(
                    f"Page {page.route} is being redefined with the same component."
                )
            else:
                route_name = (
                    f"`{page.route}` or `/`"
                    if page.route == constants.PageNames.INDEX_ROUTE
                    else f"`{page.route}`"
                )
                msg = (
                    f"Tried to add page {readable_name_from_component(page.component)} with route {route_name} but "
                    f"page {readable_name_from_component(existing_page.component)} with the same route already exists. "
                    "Make sure you do not have two pages with the same route."
                )
                raise exceptions.RouteValueError(msg)
        self._commit_page(prepared)

    def _commit_page(
        self, prepared: _PreparedPage, *, setup_dynamic_args: bool = True
    ) -> None:
        """Commit a prepared page to the app.

        This is the fixed, non-fallible final write. Staged plugin batches
        invoke this framework implementation directly so an override cannot
        make the batch partially commit — subclasses must customize page
        registration in ``_prepare_page``, not here.

        Args:
            prepared: The validated page descriptor to register.
            setup_dynamic_args: Whether to install its dynamic route variables.
                A staged plugin batch installs all variables once before
                committing its descriptors.
        """
        page = prepared.page
        if setup_dynamic_args:
            # This state assignment is only required for tests using the
            # deprecated state kwarg for App.
            state = self._state or State
            state.setup_dynamic_args(prepared.route_args)

        self._load_events[page.route] = (
            (
                list(page.on_load)
                if is_non_string_sequence(page.on_load)
                else [page.on_load]
            )
            if page.on_load is not None
            else []
        )

        self._unevaluated_pages[page.route] = page
        self.__dict__.pop("router", None)

    def _register_plugin_pages(self, plugins: Sequence[Plugin]) -> None:
        """Collect and commit plugin page contributions, once per app instance.

        Hooks receive a staged ``add_page`` capability. No live app route
        state is mutated until every hook succeeds, so a hook exception cannot
        leave partial routes or dynamic route variables behind.

        Args:
            plugins: The active plugins, in configuration order.
        """
        if self._plugin_routes_registered:
            return

        # Snapshot preserving definition order for deterministic error messages.
        app_routes = dict.fromkeys(self._unevaluated_pages)
        contributions: list[_PreparedPage] = []
        route_owners: dict[str, str] = {}

        def has_app_page(route: str) -> bool:
            """Return whether the app defines a normalized route.

            Args:
                route: The route to check.

            Returns:
                Whether the route belongs to the app rather than a plugin.
            """
            route = format.format_route(route)
            return (
                route in app_routes
                or self._find_route_conflict(app_routes, route, match_only=True)
                is not None
            )

        def make_add_page(plugin_name: str) -> AddPageProtocol:
            """Create a staged page registrar bound to one plugin.

            Args:
                plugin_name: Name identifying the contributing plugin.

            Returns:
                A registrar recording contributions under ``plugin_name``.
            """

            def add_page(
                component: Component | ComponentCallable | None = None,
                route: str | None = None,
                **page_args: Any,
            ) -> None:
                """Stage a page contribution owned by the active plugin.

                Args:
                    component: The component or component callable to register.
                    route: The explicit page route, if any.
                    page_args: Additional keyword page-preparation arguments.

                Raises:
                    RouteValueError: If a route cannot be derived or is
                        already owned.
                """
                prepared = self._prepare_page(component, route, **page_args)
                route_key = prepared.page.route

                if route_key in app_routes:
                    msg = (
                        f"Plugin {plugin_name} tried to register route "
                        f"`{route_key}`, but that route is already defined by "
                        "the app; use has_app_page(route) to keep the "
                        "app-defined page."
                    )
                    raise exceptions.RouteValueError(msg)

                if (owner := route_owners.get(route_key)) is not None:
                    msg = (
                        f"Plugin {plugin_name} tried to register route "
                        f"`{route_key}`, but that route is already defined by "
                        f"plugin {owner}; a route can only be registered by "
                        "one plugin."
                    )
                    raise exceptions.RouteValueError(msg)

                existing_routes = app_routes.keys() | route_owners.keys()
                if conflict := self._find_route_conflict(existing_routes, route_key):
                    existing_route, reason = conflict
                    existing_owner = (
                        "the app"
                        if existing_route in app_routes
                        else f"plugin {route_owners[existing_route]}"
                    )
                    msg = (
                        f"Plugin {plugin_name} tried to register route "
                        f"`{route_key}`, but it conflicts with route "
                        f"`{existing_route}` defined by {existing_owner}; "
                        f"{reason}."
                    )
                    raise exceptions.RouteValueError(msg)

                route_owners[route_key] = plugin_name
                contributions.append(prepared)

            return add_page

        class_names = [type(plugin).__name__ for plugin in plugins]
        duplicated = {name for name in class_names if class_names.count(name) > 1}
        for index, (plugin, class_name) in enumerate(
            zip(plugins, class_names, strict=True)
        ):
            plugin_name = (
                f"{class_name} (plugins[{index}])"
                if class_name in duplicated
                else class_name
            )
            plugin.register_route(
                app_type=type(self),
                add_page=make_add_page(plugin_name),
                has_app_page=has_app_page,
            )

        # This state assignment is only required for tests using the
        # deprecated state kwarg for App.
        state = self._state or State
        staged_args: dict[str, str] = {}
        # First recorded source of each dynamic argument wins: stale variables
        # from an earlier app in this process, then app routes, then staged
        # contributions in commit order.
        arg_sources: dict[str, tuple[str, str]] = {
            name: (arg_type, "an earlier app in this process (restart to clear it)")
            for name, arg_type in state._dynamic_route_arg_types().items()
        }
        for route in app_routes:
            for name, arg_type in get_route_args(route).items():
                arg_sources.setdefault(
                    name, (arg_type, f"route `{route}` defined by the app")
                )
        for prepared in contributions:
            route = prepared.page.route
            owner = route_owners[route]
            for name, arg_type in prepared.route_args.items():
                existing_type, source = arg_sources.setdefault(
                    name, (arg_type, f"route `{route}` defined by plugin {owner}")
                )
                if existing_type != arg_type:
                    msg = (
                        f"Plugin {owner} tried to register route `{route}` with "
                        f"dynamic argument `{name}` of type "
                        f"`{_route_arg_label(arg_type)}`, but {source} already "
                        f"uses it as type `{_route_arg_label(existing_type)}`. "
                        "Dynamic argument types must be consistent across routes."
                    )
                    raise exceptions.RouteValueError(msg)
                staged_args.setdefault(name, arg_type)
        if staged_args:
            state.setup_dynamic_args(staged_args)

        # Commit through the framework implementation: concrete App extensions
        # normalize extra arguments in ``_prepare_page``; the final writes are
        # intentionally fixed and non-fallible so the batch cannot partially
        # commit.
        for prepared in contributions:
            App._commit_page(self, prepared, setup_dynamic_args=False)

        self._plugin_routes_registered = True

    def _compile_page(self, route: str, save_page: bool = True) -> Component | None:
        """Compile a page.

        Args:
            route: The route of the page to compile.
            save_page: If True, the compiled page is saved to self._pages.

        Returns:
            The evaluated page, or None if it was evaluated earlier in this process.
        """
        # Evaluating a page has global side effects (dynamic state creation), so
        # skip routes already evaluated in this process to avoid duplicating them.
        # Only skip when there is nothing left to do: the caller does not want the
        # page saved, or it is already saved. Otherwise fall through to build and
        # store the component so ``save_page=True`` still populates ``_pages``.
        if route in self._evaluated_pages and (not save_page or route in self._pages):
            return None

        n_states_before = len(all_base_state_classes)
        # The same names the compiling process drew for this page (a
        # ``ClientStateVar`` created inside the page function is used by both).
        with seeded_unique_variable_names(route):
            component = compiler.compile_unevaluated_page(
                route,
                self._unevaluated_pages[route],
                self.style,
                self.theme,
            )

        # Indicate that evaluating this page creates one or more state classes.
        if len(all_base_state_classes) > n_states_before:
            self._stateful_pages[route] = None

        self._evaluated_pages.add(route)

        # Add the page.
        if save_page:
            self._pages[route] = component
        return component

    @property
    def _page_routes(self) -> list[str]:
        """All registered page routes in registration order.

        Returns:
            The deduplicated list of page routes.
        """
        return list(dict.fromkeys([*self._unevaluated_pages, *self._pages]))

    @functools.cached_property
    def router(self) -> Callable[[str], str | None]:
        """The route computer function.

        Returns:
            The route computer function.
        """
        from reflex.route import get_router

        return get_router(self._page_routes)

    def get_load_events(self, path: str) -> list[IndividualEventType[()]]:
        """Get the load events for a route.

        Args:
            path: The route to get the load events for.

        Returns:
            The load events for the route.
        """
        four_oh_four_load_events = self._load_events.get("404", [])
        # The path is the browser URL path, which includes frontend_path, while the
        # router matches paths relative to it. A URL outside frontend_path is not a page.
        frontend_path = get_config().frontend_path.rstrip("/")
        if frontend_path:
            if path != frontend_path and not path.startswith(frontend_path + "/"):
                return four_oh_four_load_events
            path = path.removeprefix(frontend_path)
        route = self.router(path)
        if not route:
            # If the path is not a valid route, return the 404 page load events.
            return four_oh_four_load_events
        return self._load_events.get(
            route,
            four_oh_four_load_events,
        )

    def _check_routes_conflict(self) -> None:
        """Check app routes once before evaluating pages.

        Raises:
            RouteValueError: Two routes collide or disagree on a dynamic name.
        """
        # Only routes sharing the literal prefix before the first argument
        # (or internal segment marker) can conflict. Static routes group by
        # their entire path, so unrelated pages never need pairwise checks.
        groups: dict[str, list[str]] = {}
        for route in self._unevaluated_pages:
            prefix = route.partition("[")[0].partition("__")[0].lower()
            candidates = groups.setdefault(prefix, [])
            if conflict := self._find_route_conflict(candidates, route):
                existing, reason = conflict
                msg = f"Route `{route}` conflicts with route `{existing}`; {reason}."
                raise exceptions.RouteValueError(msg)
            candidates.append(route)

    @staticmethod
    def _find_route_conflict(
        existing_routes: Collection[str], new_route: str, *, match_only: bool = False
    ) -> tuple[str, str] | None:
        """Find a duplicate path or incompatible dynamic segment names.

        Args:
            existing_routes: Routes already occupying the router tree.
            new_route: The route being added.
            match_only: For plugin probes, require a full path match, not just
                a conflicting dynamic segment in a shared prefix.

        Returns:
            The conflicting route and reason, or ``None``.
        """
        # Only the exact index route serves the root.
        if not existing_routes or new_route == constants.PageNames.INDEX_ROUTE:
            return None

        segments = (
            constants.RouteRegex.SINGLE_SEGMENT,
            constants.RouteRegex.DOUBLE_SEGMENT,
            constants.RouteRegex.DOUBLE_CATCHALL_SEGMENT,
        )
        new_parts = replace_brackets_with_keywords(new_route).split("/")
        for route in existing_routes:
            if route == constants.PageNames.INDEX_ROUTE:
                continue
            parts = replace_brackets_with_keywords(route).split("/")
            for rw, nrw, r, nr in zip(
                parts, new_parts, route.split("/"), new_route.split("/"), strict=False
            ):
                if r == nr or (match_only and rw == nrw):
                    continue
                if rw in segments or nrw in segments:
                    if not match_only and rw in segments and nrw in segments:
                        reason = f"dynamic segment names must match (`{r}` != `{nr}`)"
                        return route, reason
                    # A static sibling of a dynamic segment starts its own subtree.
                    break
                if rw.lower() != nrw.lower():
                    break
            else:
                if len(parts) == len(new_parts):
                    return route, "routes are matched case-insensitively"
        return None

    def _get_frontend_packages(
        self,
        imports: Mapping[str, Collection[ImportVar]] | set[str],
    ) -> None:
        """Gets the frontend packages to be installed and filters out the unnecessary ones.

        Args:
            imports: Live import metadata or the cached set of installable libraries.
        """
        libraries = (
            imports if isinstance(imports, set) else installable_libraries(imports)
        )
        dependencies = constants.PackageJson.DEPENDENCIES
        dev_dependencies = constants.PackageJson.DEV_DEPENDENCIES
        page_imports = {
            package_name
            for import_name in libraries
            if (package_name := self._get_frontend_package_name(import_name))
            and package_name not in dependencies
            and package_name not in dev_dependencies
        }
        pinned = {i.rpartition("@")[0] for i in page_imports if "@" in i}
        page_imports = {i for i in page_imports if i not in pinned}

        config = get_config()
        filtered_frontend_packages = []
        for package in config.frontend_packages:
            if package in page_imports:
                logger.warning(
                    f"React packages and their dependencies are inferred from Component.library and Component.lib_dependencies, remove `{package}` from `frontend_packages`"
                )
                continue
            filtered_frontend_packages.append(package)
        page_imports.update(filtered_frontend_packages)
        if config.runtime_ssr:
            page_imports.update(
                f"{name}@{version}"
                for name, version in constants.PackageJson.SSR_DEPENDENCIES.items()
            )
        js_runtimes.install_frontend_packages(page_imports, config)

    @staticmethod
    def _get_frontend_package_name(import_name: str) -> str | None:
        """Resolve the npm package name to install for a library import path.

        Args:
            import_name: The import path key used in component imports.

        Returns:
            The package name that should be installed, including pinned version when
            available, or None when the import does not represent an installable npm package.
        """
        if import_name == "" or any(
            import_name.startswith(prefix) for prefix in ("/", "$/", ".")
        ):
            return None
        if import_name.startswith(("https://", "http://")):
            return import_name

        library_name = format.format_library_name(import_name)
        if library_name.startswith("@"):
            scope, slash, package_and_path = library_name.partition("/")
            package_name = (
                f"{scope}/{package_and_path.split('/', maxsplit=1)[0]}"
                if slash and package_and_path
                else library_name
            )
        else:
            package_name = library_name.split("/", maxsplit=1)[0]

        if import_name.startswith(f"{library_name}@"):
            specifier = import_name[len(library_name) + 1 :]
            version, slash, _ = specifier.partition("/")
            if slash and not _is_location_specifier(specifier):
                return f"{package_name}@{version}"
            return f"{package_name}@{specifier}"

        if package_name == library_name:
            return import_name
        return package_name

    def _app_root(self, app_wrappers: dict[tuple[int, str], Component]) -> Component:
        for component in tuple(app_wrappers.values()):
            app_wrappers.update(component._get_all_app_wrap_components())
        order = sorted(app_wrappers, key=operator.itemgetter(0), reverse=True)
        root = copy.deepcopy(app_wrappers[order[0]])

        def reducer(parent: Component, key: tuple[int, str]) -> Component:
            child = copy.deepcopy(app_wrappers[key])
            parent.children.append(child)
            return child

        functools.reduce(
            lambda parent, key: reducer(parent, key),
            order[1:],
            root,
        )
        return root

    def _resolve_hydrate_fallback(self) -> Component | None:
        """Resolve the component shown while the page is hydrating.

        The App-level ``hydrate_fallback`` takes precedence; otherwise the
        ``hydrate_fallback`` config (settable via ``REFLEX_HYDRATE_FALLBACK``)
        is resolved from its dotted import path.

        Error handling differs between the two by design: an App-level callable
        that raises propagates (fail fast, like ``add_page``), since it was
        passed explicitly in code; the config/env path degrades gracefully (logs
        and returns None) as it is ambient deployment configuration.

        Returns:
            The resolved hydrate fallback component, or None if none is configured.
        """
        from reflex.compiler.compiler import into_component

        if self.hydrate_fallback is not None:
            return into_component(self.hydrate_fallback)
        hydrate_fallback_config = get_config().hydrate_fallback
        if hydrate_fallback_config:
            return _component_from_import_path(
                hydrate_fallback_config, "hydrate_fallback"
            )
        return None

    def _should_compile(self) -> bool:
        """Check explicit compile settings before deciding daemon ownership.

        Returns:
            Whether this invocation may compile the frontend.
        """
        # Check the environment variable.
        if environment.REFLEX_SKIP_COMPILE.get():
            return False

        # The nocompile marker is the backend's: its first worker consumes it
        # and stands down. The compile daemon and its children never read it.
        if not environment.REFLEX_COMPILE_DAEMON.get():
            nocompile = prerequisites.get_web_dir() / constants.NOCOMPILE_FILE
            if nocompile.exists():
                nocompile.unlink(missing_ok=True)
                return False

        return True

    def _setup_sticky_badge(self):
        """Add the sticky badge to the app."""
        from reflex_base.components.memo import memo

        @memo
        def memoized_badge() -> Component:
            sticky_badge = sticky()
            sticky_badge._add_style_recursive({})
            return sticky_badge

        # The badge memo renders no children, and `_app_root` nests every
        # lower-priority wrap inside the previous one, so keep the badge inside
        # a Fragment: wraps below it (e.g. the `rx.data_editor` portal at
        # priority -1) then stay siblings of the badge and reach the DOM.
        self.app_wraps[0, "StickyBadge"] = lambda _: Fragment.create(memoized_badge())

    def _apply_decorated_pages(self):
        """Add @rx.page decorated pages to the app."""
        for render, kwargs in self._registration_context.decorated_pages:
            self.add_page(render, **kwargs)

    def _validate_var_dependencies(self, state: type[BaseState] | None = None) -> None:
        """Validate the dependencies of the vars in the app.

        Args:
            state: The state to validate the dependencies for.

        Raises:
            VarDependencyError: When a computed var has an invalid dependency.
        """
        if not self._state:
            return

        if not state:
            state = self._state

        for var in state.computed_vars.values():
            if not var._cache:
                continue
            deps = var._deps(objclass=state)
            for state_name, dep_set in deps.items():
                state_cls = (
                    state.get_root_state().get_class_substate(state_name)
                    if state_name != state.get_full_name()
                    else state
                )
                for dep in dep_set:
                    if not is_dependency(state_cls, dep):
                        msg = f"ComputedVar {var._name} on state {state.__name__} has an invalid dependency {state_name}.{dep}"
                        raise exceptions.VarDependencyError(msg)

        for substate in state.get_substates():
            self._validate_var_dependencies(substate)

    def _compile(
        self,
        prerender_routes: bool = False,
        dry_run: bool = False,
        use_rich: bool = True,
        trigger: CompileTrigger | None = None,
        compile_initial_state: bool = True,
        serving: bool = False,
        backend_only: bool = False,
    ):
        """Compile the app and output it to the pages folder.

        Args:
            prerender_routes: Whether to prerender the routes.
            dry_run: Whether to compile the app without saving it.
            use_rich: Whether to use rich progress bars.
            trigger: Label identifying what initiated this compile. Recorded
                on the ``compile`` telemetry event.
            compile_initial_state: Whether a skipped compile still serializes
                the initial state.
            serving: Whether this process serves the app after compiling.
            backend_only: Whether to skip the frontend compile and evaluate
                only the pages the backend needs.

        Raises:
            ReflexRuntimeError: When any page uses state, but no rx.State subclass is defined.
            FileNotFoundError: When a plugin requires a file that does not exist.
        """
        from reflex_base.utils.deterministic_hash import clear_hash_caches

        # One record of client state declarations spans the whole compile. Full
        # collections come back only once everything else has exited.
        with (
            _defer_full_collections(),
            otel.compile_span(trigger, dry_run),
            _collect_declarations(),
        ):
            ctx = TelemetryContext.start(trigger=trigger)
            try:
                if ctx is None:
                    compiler.compile_app(
                        self,
                        prerender_routes=prerender_routes,
                        dry_run=dry_run,
                        use_rich=use_rich,
                        compile_initial_state=compile_initial_state,
                        serving=serving,
                        backend_only=backend_only,
                    )
                    return

                with ctx:
                    did_real_compile = False
                    try:
                        did_real_compile = compiler.compile_app(
                            self,
                            prerender_routes=prerender_routes,
                            dry_run=dry_run,
                            use_rich=use_rich,
                            compile_initial_state=compile_initial_state,
                            serving=serving,
                            backend_only=backend_only,
                        )
                    except Exception as exc:
                        ctx.set_exception(exc)
                        did_real_compile = True
                        raise
                    finally:
                        if did_real_compile:
                            telemetry_accounting.record_compile(self, ctx)
            finally:
                # Auto-memoization named every wrapper it will ever name during the
                # compile, so its encoding caches are dead weight from here. This is
                # the single funnel every compile goes through -- the CLI and export
                # paths reach it via ``get_compiled_app`` and never touch
                # ``App.__call__`` -- and the ``finally`` keeps a failed compile
                # from leaving them behind.
                clear_hash_caches()

    def _write_stateful_pages_marker(self):
        """Write list of routes that create dynamic states for the backend to use later.

        Multiple backend workers may write the marker at the same time, so the
        content is written to a temporary file and swapped into place with
        ``Path.replace`` to ensure readers only ever see a complete marker.
        """
        stateful_pages_marker = (
            prerequisites.get_backend_dir() / constants.Dirs.STATEFUL_PAGES
        )
        content = json.dumps(list(self._stateful_pages))
        # Skip an identical rewrite so file watchers see no spurious change.
        if (
            stateful_pages_marker.exists()
            and stateful_pages_marker.read_text(encoding="utf-8") == content
        ):
            return
        stateful_pages_marker.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(
            dir=stateful_pages_marker.parent,
            prefix=f"{stateful_pages_marker.name}.",
            suffix=".tmp",
        )
        os.close(fd)
        tmp_marker = Path(tmp_path)
        try:
            tmp_marker.write_text(content, encoding="utf-8")
            tmp_marker.chmod(0o644)
            for attempt in range(100):
                try:
                    tmp_marker.replace(stateful_pages_marker)
                    break
                except PermissionError:
                    if not constants.IS_WINDOWS or attempt == 99:
                        raise
                    # Windows readers temporarily prevent replacing their open file.
                    # Wait 10 milliseconds before retrying.
                    time.sleep(0.01)
        except BaseException:
            tmp_marker.unlink(missing_ok=True)
            raise

    @overload
    @deprecated("pass token as rx.BaseStateToken instead of str")
    def modify_state(
        self,
        token: str,
        background: bool = False,
        previous_dirty_vars: dict[str, set[str]] | None = None,
        *,
        session_token: SessionToken | MISSING_TYPE | None = dataclasses.MISSING,
    ) -> contextlib.AbstractAsyncContextManager[BaseState]: ...

    @overload
    def modify_state(
        self,
        token: BaseStateToken,
        background: bool = False,
        previous_dirty_vars: dict[str, set[str]] | None = None,
        *,
        session_token: SessionToken | MISSING_TYPE | None = dataclasses.MISSING,
    ) -> contextlib.AbstractAsyncContextManager[BaseState]: ...

    @contextlib.asynccontextmanager
    async def modify_state(
        self,
        token: BaseStateToken | str,
        background: bool = False,
        previous_dirty_vars: dict[str, set[str]] | None = None,
        *,
        session_token: SessionToken | MISSING_TYPE | None = dataclasses.MISSING,
        **context: Unpack[StateModificationContext],
    ) -> AsyncIterator[BaseState]:
        """Modify the state out of band.

        Args:
            token: The token to modify the state for. Use
                ``rx.BaseStateToken(ident=client_token, cls=StateClass)``.
                Deprecated string tokens must include the state path in the
                format ``<client_token>_<state_full_name>``; a bare client token
                is not supported.
            background: Whether the modification is happening in a background task.
            previous_dirty_vars: Vars that are considered dirty from a previous operation.
            session_token: The session authorizing access. Omitted, the session
                of the current request or event applies. Code outside any request
                or event, such as a plain thread or an executor, has no session,
                except the lifespan tasks, which run as ``SessionToken.SYSTEM``.

        Yields:
            The state to modify.

        Raises:
            RuntimeError: If the app has not been initialized yet.
            ValueError: If a legacy string token has no state path or its state
                class cannot be found.
        """
        if self.event_namespace is None:
            msg = "App has not been initialized yet."
            raise RuntimeError(msg)

        if isinstance(token, str):
            token = BaseStateToken.from_legacy_token(token, root_state=self._state)

        # Ensure Reflex contexts are available (e.g. when called from an API route).
        with self.set_contexts(), contextlib.ExitStack() as rebind:
            # Rebind the EventContext to the token being modified so consumers
            # running inside (delta resolution, computed vars) observe this token
            # rather than the event context the caller inherited -- e.g. the
            # shared-state fan-out runs in a task that copied the triggering
            # event's context for a different client. No-op without an EventContext.
            try:
                forked_context = EventContext.get().fork(
                    token=token.ident, session_token=session_token
                )
            except LookupError:
                # Without an event processor there is no context to fork, so
                # check the session here, as a fork would.
                _authorize_server_access(
                    None if session_token is dataclasses.MISSING else session_token,
                    token.ident,
                )
                state_manager = self.state_manager
                modify_state = state_manager.modify_state_with_links
            else:
                reset_token = EventContext.set(forked_context)
                rebind.callback(EventContext.reset, reset_token)
                state_manager = forked_context.state_manager
                modify_state = forked_context.modify_state
            # Get exclusive access to the state.
            async with modify_state(
                token, previous_dirty_vars=previous_dirty_vars, **context
            ) as state:
                # No other event handler can modify the state while in this context.
                yield state
                delta = await state._get_resolved_delta()
                state._clean()
                # A server-side render modifies states of its own manager, which
                # are not the ones the clients of those tokens show.
                if delta and state_manager is self._state_manager:
                    # When the frontend vars are modified emit the delta to the frontend.
                    await self.event_namespace.emit_update(
                        update=StateUpdate(delta=delta),
                        token=token.ident,
                        suppress_warnings=True,
                    )

    def _validate_exception_handlers(self):
        """Validate the custom event exception handlers for front- and backend.

        Raises:
            ValueError: If the custom exception handlers are invalid.

        """
        frontend_arg_spec = {
            "exception": Exception,
        }

        backend_arg_spec = {
            "exception": Exception,
        }

        for handler_domain, handler_fn, handler_spec in zip(
            ["frontend", "backend"],
            [self.frontend_exception_handler, self.backend_exception_handler],
            [
                frontend_arg_spec,
                backend_arg_spec,
            ],
            strict=True,
        ):
            if hasattr(handler_fn, "__name__"):
                fn_name_ = handler_fn.__name__
            else:
                fn_name_ = type(handler_fn).__name__

            if isinstance(handler_fn, functools.partial):
                msg = f"Provided custom {handler_domain} exception handler `{fn_name_}` is a partial function. Please provide a named function instead."
                raise ValueError(msg)

            if not callable(handler_fn):
                msg = f"Provided custom {handler_domain} exception handler `{fn_name_}` is not a function."
                raise ValueError(msg)

            # Allow named functions only as lambda functions cannot be introspected
            if fn_name_ == "<lambda>":
                msg = f"Provided custom {handler_domain} exception handler `{fn_name_}` is a lambda function. Please use a named function instead."
                raise ValueError(msg)

            # Check if the function has the necessary annotations and types in the right order
            sig = _get_typed_signature(handler_fn)
            arg_annotations = {
                k: param.annotation
                for k, param in sig.parameters.items()
                if param.annotation is not inspect.Parameter.empty
                and k not in ["args", "kwargs"]
            }

            for required_arg_index, required_arg in enumerate(handler_spec):
                if required_arg not in arg_annotations:
                    msg = f"Provided custom {handler_domain} exception handler `{fn_name_}` does not take the required argument `{required_arg}`"
                    raise ValueError(msg)
                if list(arg_annotations.keys())[required_arg_index] != required_arg:
                    msg = (
                        f"Provided custom {handler_domain} exception handler `{fn_name_}` has the wrong argument order."
                        f"Expected `{required_arg}` as the {required_arg_index + 1} argument but got `{list(arg_annotations.keys())[required_arg_index]}`"
                    )
                    raise ValueError(msg)

                # An annotation that names something undefined at runtime stays unresolved.
                annotation = arg_annotations[required_arg]
                if not isinstance(annotation, type) or not issubclass(
                    annotation, Exception
                ):
                    msg = (
                        f"Provided custom {handler_domain} exception handler `{fn_name_}` has the wrong type for {required_arg} argument."
                        f"Expected to be `Exception` but got `{annotation}`"
                    )
                    raise ValueError(msg)

            # Check if the return type is valid for backend exception handler
            if handler_domain == "backend":
                return_type = sig.return_annotation

                valid = bool(
                    return_type == EventSpec
                    or return_type == EventSpec | None
                    or return_type == list[EventSpec]
                    or return_type == inspect.Signature.empty
                    or return_type is None
                )

                if not valid:
                    msg = (
                        f"Provided custom {handler_domain} exception handler `{fn_name_}` has the wrong return type."
                        f"Expected `EventSpec | list[EventSpec] | None` but got `{return_type}`"
                    )
                    raise ValueError(msg)


def ping(_request: Request) -> Response:
    """Test API endpoint.

    Args:
        _request: The Starlette request object.

    Returns:
        The response.
    """
    return JSONResponse("pong")


async def health(_request: Request) -> JSONResponse:
    """Health check endpoint to assess the status of the database and Redis services.

    Args:
        _request: The Starlette request object.

    Returns:
        JSONResponse: A JSON object with the health status:
            - "status" (bool): Overall health, True if all checks pass.
            - "db" (bool or str): Database status - True, False, or "NA".
            - "redis" (bool or str): Redis status - True, False, or "NA".
    """
    health_status = {"status": True}
    status_code = 200

    tasks = []

    if prerequisites.check_db_used():
        from reflex.model import get_db_status

        tasks.append(run_in_thread(get_db_status))
    if prerequisites.check_redis_used():
        tasks.append(prerequisites.get_redis_status())

    results = await asyncio.gather(*tasks)

    for result in results:
        health_status |= result

    if "redis" in health_status and health_status["redis"] is None:
        health_status["redis"] = False

    if not all(health_status.values()):
        health_status["status"] = False
        status_code = 503

    return JSONResponse(content=health_status, status_code=status_code)


def _ssr_render_context(
    app: App,
    session: SessionToken,
    router_data: dict[str, Any],
    events: deque[Event],
) -> EventContext:
    """Build the event context an SSR render runs in.

    It is cut off from the app's clients: its state manager starts out empty,
    its session authorizes only the render's own token, and nothing in it sends
    to a browser or queues on the app's event processor.

    Args:
        app: The app, whose middleware the events pass through.
        session: The session of the render, owning the client token in router_data.
        router_data: The router data of the rendered page.
        events: The events to run, to which the ones that handlers chain are added.

    Returns:
        The event context.
    """
    client_token = router_data[constants.RouteVar.CLIENT_TOKEN]

    async def enqueue(token: str, *chained: Event) -> list[EventFuture]:  # noqa: RUF029
        """Add chained events to the ones the render runs.

        An event for another client is dropped, and so is one that a task
        outliving the render enqueues.

        Args:
            token: The client token the events are for.
            chained: The chained events.

        Returns:
            A cancelled future per event, as for any dropped event: a handler
            holding the state lock cannot wait for the events it chains.
        """
        if token == client_token:
            events.extend(chained)
        futures = [EventFuture(txid=EventContext.get().txid) for _ in chained]
        for future in futures:
            future.cancel()
        return futures

    return EventContext(
        token=client_token,
        session_token=session,
        # Expired from the start, a state is purged as soon as it is unlocked.
        state_manager=StateManagerMemory(token_expiration=0),
        enqueue_impl=enqueue,
        middleware=app,
        router_data=router_data,
    )


async def _run_ssr_on_load_event(
    ctx: EventContext, state: BaseState, event: Event
) -> None:
    """Run a single on_load event on the state of an SSR render.

    The event runs like in the event processor. Background tasks are left to the
    browser's live session, as are the frontend events that handlers chain,
    which the context drops.

    Args:
        ctx: The event context of the render, holding the lock on the state.
        state: The root state of the render.
        event: The on_load event (``event.name`` is the dotted handler).
    """
    *substate_path, name = event.name.split(".")
    substate = state.get_substate(substate_path)
    handler = substate.event_handlers[name]
    if handler.is_background or await _process_middleware(ctx, state, event):
        return
    try:
        await process_event(handler, event.payload, substate, root_state=state)
    finally:
        # Tasks the handler started may still be changing the state.
        await ctx._finish_inline_tasks()


async def _run_ssr_on_load(
    ctx: EventContext, state: BaseState, events: deque[Event], path: str
) -> None:
    """Run the page's on_load events and the backend events they chain.

    A handler that fails is logged, and the remaining ones still run.

    Args:
        ctx: The event context of the render, holding the lock on the state.
        state: The root state of the render.
        events: The on_load events, to which the context adds the chained ones.
        path: The URL path (for error logging).

    Raises:
        CancelledError: If the request was cancelled.
    """
    while events:
        try:
            await _run_ssr_on_load_event(ctx, state, events.popleft())
        except (Exception, asyncio.CancelledError) as error:
            # Awaiting an event the context dropped cancels the handler alone.
            if (
                isinstance(error, asyncio.CancelledError)
                and (task := asyncio.current_task()) is not None
                and task.cancelling()
            ):
                raise
            logger.warning(
                f"SSR on_load handler failed for {path}: {traceback.format_exc()}"
            )


# The headers a render keeps: ones a browser sets itself, which any caller could
# send on its own requests anyway. The body is the caller's to write, so a header
# a reverse proxy vouches for, such as an identity header, could be forged in it.
_SSR_HEADERS = frozenset({"accept-language", "host", "origin", "referer", "user-agent"})


def ssr_data(app: App):
    """SSR data loader endpoint.

    Creates an ephemeral state, sets route params, runs on_load handlers,
    and returns the serialized state for server-side rendering. The render
    runs for an anonymous request: it keeps only the headers in
    ``_SSR_HEADERS`` and leaves the client IP unknown, since the request
    comes from the render server or whoever posts to the endpoint.

    Args:
        app: The app to get SSR data for.

    Returns:
        The SSR data handler function.
    """

    async def ssr_data_handler(request: Request) -> Response:
        """Handle an SSR data request.

        Args:
            request: The Starlette request object.

        Returns:
            Response with the serialized state as JSON.
        """
        body = await request.json()

        # The browser path and query string, including frontend_path.
        path, _, search = body.get("path", "/").partition("?")
        headers = {
            name: value
            for name, value in body.get("headers", {}).items()
            if name in _SSR_HEADERS
        }

        if not app._state:
            return Response(
                content='{"state": null}',
                media_type="application/json",
            )

        # The router and router data take the path relative to frontend_path,
        # as the client sends it; the loader only runs below that basename.
        page_path = path.removeprefix(get_config().frontend_path.rstrip("/")) or "/"

        # Resolve the route pattern from the concrete path.
        resolved_route = app.router(page_path) or "404"

        # Extract route params from the path by matching against the route pattern.
        # e.g. route="blog/[slug]", path="/blog/hello-world" => {"slug": "hello-world"}
        params = extract_route_params(page_path, resolved_route)

        # A new session owning only its own client token, as a new tab gets,
        # which no client and no other render shares.
        sessions = app._session_token_manager
        session = sessions.create()
        token = sessions.create_client_token(session)

        # Build router_data dict (same structure as process() uses).
        router_data = {
            constants.RouteVar.PATH: "/" + resolved_route.removeprefix("/"),
            constants.RouteVar.ORIGIN: f"{page_path}?{search}" if search else page_path,
            # Route params win over query values, as in the client's router data.
            constants.RouteVar.QUERY: {
                **dict(urllib.parse.parse_qsl(search, keep_blank_values=True)),
                **params,
            },
            constants.RouteVar.CLIENT_TOKEN: token,
            constants.RouteVar.SESSION_ID: "__ssr__",
            constants.RouteVar.HEADERS: {
                "origin": headers.get(
                    "origin", headers.get("host", "http://localhost")
                ),
                **headers,
            },
            constants.RouteVar.CLIENT_IP: "0.0.0.0",
        }
        router_data[constants.RouteVar.QUERY] = format.format_query_params(router_data)

        events = deque(Event.from_event_type(app.get_load_events(path)))
        ctx = _ssr_render_context(app, session, router_data, events)

        # Shared, so the tasks an on_load handler starts and awaits can enter the
        # state. Root State rather than app._state, which may be a subclass.
        async with ctx.modify_state(
            BaseStateToken(ident=token, cls=State), shared=True
        ) as state:
            # Set router data on the state — this triggers DynamicRouteVar recomputation.
            state.router_data = router_data
            state.router = RouterData.from_router_data(router_data)

            await _run_ssr_on_load(ctx, state, events, path)

            # Serialize the full state tree for the frontend, async vars awaited.
            full_state = await _resolve_delta(state.dict())

            # Use Reflex's json serializer to handle custom types (RouterData, etc.)
            json_str = format.json_dumps({"state": full_state})

        return Response(
            content=json_str,
            media_type="application/json",
            headers={
                "Cache-Control": "no-cache",
            },
        )

    return ssr_data_handler


def _utf8_size(data: str) -> int:
    """Size of a serialized message in UTF-8 bytes.

    ASCII payloads (the common case) are sized without encoding a copy.

    Args:
        data: The serialized message.

    Returns:
        The number of bytes the message occupies on the wire.
    """
    return len(data) if data.isascii() else len(data.encode())


def _sio_dumps(obj: Any, **kwargs: Any) -> str:
    """Serialize an outgoing Socket.IO packet, recording its size when telemetry is on.

    Args:
        obj: The packet payload.
        **kwargs: Options forwarded to the JSON encoder.

    Returns:
        The JSON string.
    """
    data = format.json_dumps(obj, **kwargs)
    if otel.enabled:
        otel.record_message_size(_utf8_size(data), "transmit")
    return data


def _sio_loads(data: str | bytes, **kwargs: Any) -> Any:
    """Deserialize an incoming Socket.IO packet, recording its size when telemetry is on.

    Args:
        data: The JSON string.
        **kwargs: Options forwarded to the JSON decoder.

    Returns:
        The decoded payload.
    """
    if otel.enabled:
        otel.record_message_size(
            _utf8_size(data) if isinstance(data, str) else len(data), "receive"
        )
    return json.loads(data, **kwargs)


def _decode_asgi_headers(headers: Iterable[tuple[bytes, bytes]]) -> dict[str, str]:
    """Decode raw ASGI scope header pairs into a str-keyed dict.

    ASGI keeps a repeated header as separate pairs, so their values are combined in
    order: cookies with "; " (RFC 9113 section 8.2.3), any other field with ", "
    (RFC 9110 section 5.3). Header values that are not valid UTF-8 are decoded as
    Latin-1.

    Args:
        headers: Raw (name, value) byte pairs from the ASGI scope.

    Returns:
        A dict mapping decoded header names to decoded values.
    """
    decoded: dict[str, str] = {}
    for raw_name, raw_value in headers:
        name = raw_name.decode()
        try:
            value = raw_value.decode()
        except UnicodeDecodeError:
            value = raw_value.decode("latin-1")
        if name in decoded:
            decoded[name] += ("; " if name == "cookie" else ", ") + value
        else:
            decoded[name] = value
    return decoded


@dataclasses.dataclass(slots=True)
class _SocketSession:
    """The browser session of one socket connection.

    Attributes:
        session: The session that authorizes the socket's events.
        refresh_at: When to ask the client to renew its credential.
        from_cookie: Whether the socket connected with a valid session cookie.
    """

    session: SessionToken
    refresh_at: float
    from_cookie: bool


class EventNamespace(AsyncNamespace):
    """The event namespace."""

    # The application object.
    app: App

    # Maximum error-level log entries a single session may produce via the
    # client_error event before further reports from it are dropped.
    _MAX_CLIENT_ERRORS_PER_SID = 5

    # Process-wide bound on error-level client_error log entries per time
    # window; per-SID budgets alone reset on reconnect, so scripted
    # reconnects could otherwise flood the logs.
    _CLIENT_ERROR_WINDOW_SECONDS = 60.0
    _MAX_CLIENT_ERRORS_PER_WINDOW = 20

    # Longest request id accepted on an event; the frontend's are far shorter.
    _MAX_REQUEST_ID_LENGTH = 64

    def __init__(self, namespace: str, app: App):
        """Initialize the event namespace.

        Args:
            namespace: The namespace.
            app: The application object.
        """
        super().__init__(namespace)
        self.app = app

        # Use TokenManager for distributed duplicate tab prevention
        self._token_manager = TokenManager.create()

        # Number of client_error reports logged per SID, for rate limiting.
        self._client_error_counts: dict[str, int] = {}

        # Connection-scoped router_data entries per SID, computed once at
        # connect time instead of for every event on the connection.
        self._static_router_data: dict[str, dict[str, Any]] = {}

        # The page load each SID connected from, dropped as soon as the socket
        # disconnects: a script a backend task awaits stops with its page.
        self._sid_pages: dict[str, PageId] = {}
        self._sessions: dict[str, _SocketSession] = {}

        # Start time and count of the current process-wide client_error window.
        self._client_error_window_start = 0.0
        self._client_error_window_count = 0

        # In dev, warn about values that handlers triggered from the frontend
        # return, which nothing receives. Read once: on_event is the hot path.
        self._warn_dropped_results = not is_prod_mode()
        # The handlers already warned about, so each warns once.
        self._warned_dropped_results: set[str] = set()

    @property
    def token_to_sid(self) -> Mapping[str, str]:
        """Token to SID mapping for backward compatibility.

        Note: this mapping is read-only.

        Returns:
            The token to SID mapping.
        """
        # For backward compatibility, expose the underlying dict
        return self._token_manager.token_to_sid

    @property
    def sid_to_token(self) -> dict[str, str]:
        """SID to token mapping for backward compatibility.

        Returns:
            The SID to token mapping dict.
        """
        # For backward compatibility, expose the underlying dict
        return self._token_manager.sid_to_token

    async def on_connect(self, sid: str, environ: dict, auth: Any = None):
        """Event for when the websocket is connected.

        Args:
            sid: The Socket.IO session id.
            environ: The request information, including HTTP headers.
            auth: The payload of the socket.io CONNECT packet. The frontend
                puts its client token and hydrate event here, so the token
                stays out of the socket URL and the event is processed without
                waiting for the connect acknowledgement round trip.
        """
        if isinstance(self._token_manager, RedisTokenManager):
            # Make sure this instance is watching for updates from other instances.
            await self._token_manager.ensure_lost_and_found_subscribed(self.emit_update)
        boot_event = frontend_schema = None
        token = backend_url = ""
        page = PageId("")
        if isinstance(auth, dict):
            boot_event = auth.get(constants.CompileVars.CONNECT_AUTH_EVENT)
            frontend_schema = auth.get(constants.CompileVars.CONNECT_AUTH_STATE_SCHEMA)
            if isinstance(
                client_token := auth.get(constants.CompileVars.CONNECT_AUTH_TOKEN), str
            ):
                token = client_token
            page = PageId(auth.get(constants.CompileVars.CONNECT_AUTH_PAGE, ""))
            backend_url = format.reported_backend_url(
                auth.get(constants.CompileVars.CONNECT_AUTH_BACKEND_URL)
            )
        # A frontend compiled for another state tree is told so before it
        # hydrates; an older frontend sends no hash and is left alone. The
        # backend hash is cached on the state class, so this is one lookup.
        if (
            frontend_schema is not None
            and self.app._state is not None
            and frontend_schema
            != (backend_schema := self.app._state._to_frontend_schema())
        ):
            logger.warning(
                "Frontend state schema "
                f"{format.sanitize_client_log_value(frontend_schema, max_length=64)} "
                f"for session {sid} does not match the backend state schema "
                f"{backend_schema}: the frontend was built for another version of "
                "the app and is told to reload."
            )
            await self.emit(
                str(constants.SocketEvent.STATE_MISMATCH),
                {
                    "backend": backend_schema,
                    "reload_cooldown_ms": auto_reload_cooldown()
                    // timedelta(milliseconds=1),
                },
                to=sid,
            )
        issued_session = None
        if environment.REFLEX_SESSION_TOKEN_MODE.get() == "off":
            # A token in the namespace of shared states would open one.
            if not token or token.startswith(SHARED_TOKEN_PREFIX):
                token = str(uuid.uuid4())
                await self.emit("new_token", token, to=sid)
        else:
            manager = self.app._session_token_manager
            session = environ.get("asgi.scope", {}).get("reflex.session")
            from_cookie = session is not None
            if session is None:
                session = issued_session = manager.create()
            self._sessions[sid] = _SocketSession(
                session, session.issued_at + manager.refresh_interval, from_cookie
            )
            if (bound_token := manager.client_token_for(session, token)) != token:
                token = bound_token
                await self.emit("new_token", token, to=sid)
        try:
            if token:
                # The boot event records the new sid and token under its state lock.
                new_token = await self.link_token_to_sid(
                    sid, token, update_state=boot_event is None
                )
                if (processor := self.app._event_processor) is not None:
                    # A tab that reloaded or left the page stopped its scripts;
                    # one given a new token takes them along.
                    processor._browser_calls.connecting(
                        ClientToken(token),
                        page,
                        None if new_token is None else ClientToken(new_token),
                    )
            else:
                logger.warning(f"No token provided in connection for session {sid}")
            if issued_session is not None:
                await self.emit(
                    "session_token",
                    self.app._session_token_manager.encode(
                        issued_session, exchange=True
                    ),
                    to=sid,
                )

            subprotocol = environ.get("HTTP_SEC_WEBSOCKET_PROTOCOL")
            if subprotocol and subprotocol != constants.Reflex.VERSION:
                logger.warning(
                    f"Frontend version {subprotocol} for session {sid} does not match the backend version {constants.Reflex.VERSION}."
                )
            if otel.enabled:
                otel.record_connection(1)

            # Headers, client IP, session id and backend url cannot change for the
            # lifetime of the connection; compute them once instead of on every
            # event.
            self._static_router_data[sid] = self._build_static_router_data(
                sid, environ, backend_url
            )
            self._sid_pages[sid] = page

            if boot_event is not None:
                await self.on_event(sid, boot_event)
        except Exception:
            await self._drop_refused_connect(sid)
            raise
        self._resume_browser_calls(sid)

    def _resume_browser_calls(self, sid: str) -> None:
        """End the grace period of the browser calls of a socket's token, its connect accepted.

        Args:
            sid: The Socket.IO session id.
        """
        if (processor := self.app._event_processor) is not None and (
            token := self.sid_to_token.get(sid)
        ) is not None:
            processor._browser_calls.connected(ClientToken(token))

    async def _drop_refused_connect(self, sid: str) -> None:
        """Undo the token link and connection data on_connect made for a refused connect.

        A refused connect never reaches on_disconnect, so this runs before the
        error refuses it.

        Args:
            sid: The Socket.IO session id.
        """
        self._static_router_data.pop(sid, None)
        self._sid_pages.pop(sid, None)
        self._sessions.pop(sid, None)
        if (token := self.sid_to_token.get(sid)) is None:
            return
        if (processor := self.app._event_processor) is not None:
            # The tab's browser calls, some maybe started by the boot event,
            # wait for it as after a disconnect.
            processor._browser_calls.disconnect(
                ClientToken(token), processor.browser_call_grace_period
            )
        await self._token_manager.disconnect_token(token, sid)

    async def on_session_refresh(self, sid: str) -> None:
        """Renew credentials for the session already authenticated by this socket.

        A socket that connected with a cookie renews that HttpOnly cookie at the
        session endpoint, so page scripts cannot read a credential from the
        socket. The endpoint renews a valid cookie and issues a new session for
        an expired one, also after the maximum session age. A socket that
        connected without a cookie gets a credential for one exchange.

        Args:
            sid: The Socket.IO session id requesting renewal.
        """
        if (socket_session := self._sessions.get(sid)) is None:
            return
        manager = self.app._session_token_manager
        session = socket_session.session
        if (
            socket_session.from_cookie
            or time.time() >= session.created_at + manager.max_age
        ):
            await self.emit("session_token", None, to=sid)
            return
        renewed = socket_session.session = manager.refresh(session)
        socket_session.refresh_at = renewed.issued_at + manager.refresh_interval
        await self.emit("session_token", manager.encode(renewed, exchange=True), to=sid)

    def _build_static_router_data(
        self, sid: str, environ: dict, backend_url: str = ""
    ) -> dict[str, Any]:
        """Build the connection-scoped router_data entries for a socket.

        Args:
            sid: The Socket.IO session id.
            environ: The request information, including HTTP headers.
            backend_url: The validated backend url the browser reported at
                connect, or "" for none.

        Returns:
            The router_data entries that are constant for the connection.
        """
        asgi_scope = environ.get("asgi.scope", {})

        # Get the client headers.
        headers = _decode_asgi_headers(asgi_scope.get("headers", []))

        # Get the client IP
        try:
            client_ip: str = asgi_scope["client"][0]
            headers["asgi-scope-client"] = client_ip
        except (KeyError, IndexError):
            client_ip = environ.get("REMOTE_ADDR", "0.0.0.0")

        # X-Forwarded-For is client-controlled unless the request arrived through
        # a configured chain of trusted reverse proxies.
        forwarded_ip = _trusted_forwarded_value(
            headers.get("x-forwarded-for", ""), get_config().trusted_proxy_hops
        )
        if forwarded_ip is not None:
            if (normalized_ip := _forwarded_client_ip(forwarded_ip)) is not None:
                client_ip = normalized_ip
            else:
                logger.debug(
                    f"Ignoring X-Forwarded-For entry {_clip(forwarded_ip)}: "
                    "not an IP address."
                )
        return {
            constants.RouteVar.SESSION_ID: sid,
            constants.RouteVar.HEADERS: headers,
            constants.RouteVar.CLIENT_IP: client_ip,
            constants.RouteVar.BACKEND_URL: backend_url,
        }

    def on_disconnect(self, sid: str) -> asyncio.Task | None:
        """Event for when the websocket disconnects.

        Args:
            sid: The Socket.IO session id.

        Returns:
            An asyncio Task for cleaning up the token, or None.
        """
        if otel.enabled:
            otel.record_connection(-1)
        self._client_error_counts.pop(sid, None)
        self._static_router_data.pop(sid, None)
        self._sid_pages.pop(sid, None)
        self._sessions.pop(sid, None)
        # Get token before cleaning up
        disconnect_token = self.sid_to_token.get(sid)
        if disconnect_token:
            socket_record = self._token_manager.token_to_socket.get(disconnect_token)
            if (
                socket_record is not None
                and socket_record.sid == sid
                and socket_record.instance_id == self._token_manager.instance_id
                and (processor := self.app._event_processor) is not None
            ):
                processor._on_disconnect(disconnect_token)
            # Use async cleanup through token manager
            task = asyncio.create_task(
                self._token_manager.disconnect_token(disconnect_token, sid),
                name=f"reflex_disconnect_token|{disconnect_token}|{time.time()}",
            )
            # Don't await to avoid blocking disconnect, but handle potential errors
            task.add_done_callback(
                lambda t: (
                    t.exception()
                    and logger.error(f"Token cleanup error: {t.exception()}")
                )
            )
            return task
        return None

    def _page_of(self, token: ClientToken) -> PageId | None:
        """Get the page load of a client's tab, while it is connected to this worker.

        Args:
            token: The client token.

        Returns:
            The page id the tab connected with, or None when the token has no
            socket on this worker. A socket loses its page as it disconnects,
            before the token's link to it is cleaned up.
        """
        socket_record = self._token_manager.token_to_socket.get(token)
        return None if socket_record is None else self._sid_pages.get(socket_record.sid)

    async def emit_update(
        self, update: StateUpdate, token: str, suppress_warnings: bool = False
    ) -> None:
        """Emit an update to the client.

        Args:
            update: The state update to send.
            token: The client token (tab) associated with the event.
            suppress_warnings: Whether to skip the warning when no client is
                connected with the token.
        """
        socket_record = self._token_manager.token_to_socket.get(token)
        if (
            socket_record is None
            or socket_record.instance_id != self._token_manager.instance_id
        ):
            if isinstance(self._token_manager, RedisTokenManager):
                # The socket belongs to another instance of the app, send it to the lost and found.
                await self._token_manager.emit_lost_and_found(token, update)
            elif not suppress_warnings:
                # If the socket record is None, we are not connected to a client. Prevent sending
                # updates to all clients.
                logger.warning(
                    f"Attempting to send delta to disconnected client {token!r}"
                )
            return
        # Await the emit directly: wrapping it in a task does not unblock the
        # caller (awaiting the task blocks just the same) and only adds task
        # creation/scheduling overhead on every update.
        await self.emit(str(constants.SocketEvent.EVENT), update, to=socket_record.sid)
        # The emit may complete without suspending (the packet is queued, not
        # sent). Yield one loop tick so the websocket writer can flush the
        # packet before the caller potentially blocks the event loop (e.g. a
        # sync event handler resuming after a yield).
        await asyncio.sleep(0)

    async def on_event(self, sid: str, data: Any):
        """Event for receiving front-end websocket events.

        Args:
            sid: The Socket.IO session id.
            data: The event data.

        Raises:
            RuntimeError: If the Socket.IO is badly initialized.
            EventDeserializationError: If the event data is not a dictionary.
        """
        # Determine the token for this SID
        if (token := self.sid_to_token.get(sid)) is None:
            logger.warning(
                f"Received event from session {sid} with no associated token. This may indicate a bug. Event data: {data}"
            )
            return

        session = None
        if (socket_session := self._sessions.get(sid)) is not None:
            session = socket_session.session
            if time.time() >= socket_session.refresh_at:
                socket_session.refresh_at = (
                    time.time() + self.app._session_token_manager.refresh_interval
                )
                await self.emit("session_refresh", to=sid)

        fields = data

        if isinstance(fields, str):
            logger.warning(
                "Received event data as a string. This generally should not happen and may indicate a bug."
                f" Event data: {fields}"
            )
            try:
                fields = json.loads(fields)
            except json.JSONDecodeError as ex:
                msg = f"Failed to deserialize event data: {fields}."
                raise exceptions.EventDeserializationError(msg) from ex

        if not isinstance(fields, dict):
            msg = f"Event data must be a dictionary, but received {fields} of type {type(fields)}."
            raise exceptions.EventDeserializationError(msg)

        try:
            # Get the event.
            event = Event(**{k: v for k, v in fields.items() if k in _EVENT_FIELDS})
        except (TypeError, ValueError) as ex:
            msg = f"Failed to deserialize event data: {fields}."
            raise exceptions.EventDeserializationError(msg) from ex

        # The id the frontend gave this dispatch, to route the handler's
        # results back to it. A wire field, not part of the Event: events the
        # backend creates never carry one.
        request_id = fields.get("id")
        if request_id is not None and (
            not isinstance(request_id, str)
            or not 0 < len(request_id) <= self._MAX_REQUEST_ID_LENGTH
        ):
            msg = f"Event request id must be a non-empty string of at most {self._MAX_REQUEST_ID_LENGTH} characters, got {request_id!r}."
            raise exceptions.EventDeserializationError(msg)

        static_router_data = self._static_router_data.get(sid)
        if static_router_data is None:
            # The connection was not seen by on_connect (e.g. namespace created
            # after the socket connected); fall back to the connection environ.
            if self.app.sio is None:
                msg = "Socket.IO is not initialized."
                raise RuntimeError(msg)
            environ = self.app.sio.get_environ(sid, self.namespace)
            if environ is None:
                msg = "Socket.IO environ is not initialized."
                raise RuntimeError(msg)
            static_router_data = self._static_router_data[sid] = (
                self._build_static_router_data(sid, environ)
            )
        router_data = event.router_data
        router_data.update(static_router_data)
        # The cached headers reach the event, and from there `state.router_data`,
        # which is a plain mutable dict: sharing the mapping would let a handler
        # mutating `self.router_data["headers"]` corrupt the connection cache for
        # every later event on this socket. The shallow copy is ~17x cheaper than
        # the per-event header decode it replaced, so the cache still pays off.
        router_data[constants.RouteVar.HEADERS] = static_router_data[
            constants.RouteVar.HEADERS
        ].copy()
        router_data.update({
            constants.RouteVar.QUERY: format.format_query_params(event.router_data),
            constants.RouteVar.CLIENT_TOKEN: token,
        })
        router_data[constants.RouteVar.PATH] = "/" + (
            self.app.router(path) or "404"
            if (path := router_data.get(constants.RouteVar.PATH))
            else "404"
        ).removeprefix("/")
        # Server-side extraction of dynamic route params as a fallback.
        # When the SPA shell is served for a direct page visit, the client
        # may not have route params yet (React Router lazy route discovery
        # hasn't completed), so extract them from the pathname to ensure
        # on_load handlers receive correct params like slug, id, etc.
        if path:
            server_params = extract_route_params(
                path, router_data[constants.RouteVar.PATH]
            )
            if server_params:
                query = router_data.get(constants.RouteVar.QUERY, {})
                for key, value in server_params.items():
                    if not query.get(key):
                        query[key] = value
                router_data[constants.RouteVar.QUERY] = query
        if not otel.enabled:
            future = await self.app.event_processor.enqueue(
                token, event, request_id=request_id, session_token=session
            )
        else:
            with otel.remote_context(fields):
                future = await self.app.event_processor.enqueue(
                    token, event, request_id=request_id, session_token=session
                )
        # With a request id the value goes back to the frontend caller. An event
        # the frontend sends on its own, such as on_load, has none and drops it.
        if request_id is None and self._warn_dropped_results:
            future.add_done_callback(
                functools.partial(self._warn_dropped_result, event.name)
            )

    def _warn_dropped_result(self, name: str, future: asyncio.Future) -> None:
        """Warn once per handler that a frontend event's return value is dropped.

        The frontend event discards its future, so only backend code awaiting
        the handler receives what it returns.

        Args:
            name: The name of the event the frontend sent.
            future: The event's future, done.
        """
        if future.cancelled() or future.exception() is not None:
            return
        result = future.result()
        # An empty list is how a handler said "no events" before return
        # values were results.
        if result is None or (is_non_string_sequence(result) and not result):
            return
        if name in self._warned_dropped_results:
            return
        self._warned_dropped_results.add(name)
        registered = self.app._registration_context.event_handlers.get(name)
        label = registered.handler.fn.__qualname__ if registered else name
        logger.warning(
            f"Event handler {label} returned a value, but it was "
            "triggered from the frontend, so the value is dropped: only backend "
            "code that awaits the handler receives its return value. Return None "
            "or events to chain from a handler used as an event trigger."
        )

    async def on_ping(self, sid: str):
        """Event for testing the API endpoint.

        Args:
            sid: The Socket.IO session id.
        """
        # Emit the test event.
        await self.emit(str(constants.SocketEvent.PING), "pong", to=sid)

    async def on_client_error(self, sid: str, data: Any = None):
        """Handle errors reported by the frontend.

        This is a dedicated socket event rather than a state event
        (``FrontendEventExceptionState.handle_frontend_exception``) because a
        state event is addressed by a handler name the frontend derives from
        its own state definitions. When those definitions are what disagree
        with the backend -- the case this handler exists to report -- the name
        may not resolve and the report is lost. A fixed socket event name
        cannot drift, and it still gets through after the frontend has stopped
        sending events on detecting the mismatch.

        Reports are routed through the app's ``frontend_exception_handler``,
        so frontend errors (especially state update processing errors) are
        visible in backend logs and reach custom exception handlers.

        Args:
            sid: The Socket.IO session id.
            data: The error data from the client. Defaults to None because
                python-socketio dispatches a payload-less emit as
                ``on_client_error(sid)``; the malformed-payload guard below
                then drops it without raising.
        """
        if not isinstance(data, dict):
            logger.debug(f"Ignoring malformed client_error payload from SID {sid}.")
            return

        # Check the sender and the rate limits before sanitizing: sanitizing is
        # linear in the size of the client-supplied values, and reports that are
        # dropped here must not cost more than the check itself.
        if sid not in self.sid_to_token:
            # Sockets without a linked token are not known clients; don't let
            # them write error-level entries into the backend logs.
            logger.debug(f"Ignoring client_error report from unknown SID {sid}.")
            return

        # Rate limit per session so a client cannot flood the backend logs.
        error_count = self._client_error_counts.get(sid, 0)
        if error_count >= self._MAX_CLIENT_ERRORS_PER_SID:
            return

        # Also bound total entries per time window: per-SID budgets reset on
        # reconnect, so they alone do not stop scripted reconnect loops.
        now = time.monotonic()
        if now - self._client_error_window_start > self._CLIENT_ERROR_WINDOW_SECONDS:
            self._client_error_window_start = now
            self._client_error_window_count = 0
        if self._client_error_window_count >= self._MAX_CLIENT_ERRORS_PER_WINDOW:
            if self._client_error_window_count == self._MAX_CLIENT_ERRORS_PER_WINDOW:
                # Warn once per window so suppression is visible in the logs
                # and a flooding client cannot silently starve reports from
                # other sessions.
                self._client_error_window_count += 1
                logger.warning(
                    f"Received more than {self._MAX_CLIENT_ERRORS_PER_WINDOW} "
                    f"client_error reports in {self._CLIENT_ERROR_WINDOW_SECONDS:.0f}s; "
                    "suppressing further reports for this window."
                )
            return
        self._client_error_window_count += 1
        self._client_error_counts[sid] = error_count + 1

        error_type = format.sanitize_client_log_value(data.get("error_type", "unknown"))
        if error_type == constants.ClientErrorType.DISPATCH_MISSING:
            substate = format.sanitize_client_log_value(data.get("substate", ""))
            report = (
                f"[SID: {sid}] Skipped state update for unknown substate(s) "
                f"'{substate}': no dispatch function registered. "
                "This indicates a frontend/backend state mismatch. "
                "Rebuild the frontend or check that api_url points to the matching backend."
            )
        else:
            message = format.sanitize_client_log_value(
                data.get("message", "No error message provided")
            )
            report = f"[SID: {sid}] {error_type}: {message}"
        # Route through the app's frontend exception handler so custom
        # handlers (e.g. error trackers) receive client errors too.
        self.app.frontend_exception_handler(Exception(report))

    async def on_result(self, sid: str, data: Any = None):
        """Settle a browser call the backend awaits with the result the browser sent.

        Args:
            sid: The Socket.IO session id.
            data: ``{"rid": <request id>, "json": <the result as UTF-8 JSON
                bytes>}``, or ``{"rid": <request id>, "error": {...}}`` when
                the script failed.
        """
        if not isinstance(data, dict) or not isinstance(rid := data.get(RID_KEY), str):
            logger.debug(f"Ignoring malformed result payload from SID {sid}.")
            return
        self.app.event_processor._browser_calls.resolve(RequestId(rid), data)

    async def link_token_to_sid(
        self, sid: str, token: str, *, update_state: bool = True
    ) -> str | None:
        """Link a token to a session id.

        Args:
            sid: The Socket.IO session id.
            token: The client token.
            update_state: Whether to record the new sid and token on the state
                now. The connect skips it when the CONNECT packet carries the
                boot event, which records them as the connection's first event
                without an extra load and save of the whole state tree.

        Returns:
            The new token the tab was given when its token is a duplicate, or None.
        """
        # Use TokenManager for duplicate detection and Redis support
        socket_session = self._sessions.get(sid)
        session = socket_session.session if socket_session is not None else None
        if session is not None:
            # Validate before linking or loading any client state.
            try:
                context = dataclasses.replace(
                    EventContext.get(), token=token, session_token=session
                )
            except LookupError:
                # No request scope, for example a harness that connects directly.
                authorize(session, token)
                context = contextlib.nullcontext()
            with context:
                new_token = await self._token_manager.link_token_to_sid(
                    token,
                    sid,
                    token_factory=functools.partial(
                        self.app._session_token_manager.create_client_token, session
                    ),
                )
        else:
            new_token = await self._token_manager.link_token_to_sid(token, sid)

        if new_token:
            # Duplicate detected, emit new token to client
            await self.emit("new_token", new_token, to=sid)

        # Update client state to apply new sid/token for running background tasks.
        if update_state and self.app._state is not None:
            ident = new_token or token
            state_token = BaseStateToken(ident=ident, cls=self.app._state)
            with self.app.set_contexts():
                try:
                    ctx = EventContext.get().fork(token=ident, session_token=session)
                except LookupError:
                    # No request scope and no event processor, for example a
                    # harness that connects directly: no event holds the state.
                    modify_state = self.app.state_manager.modify_state(state_token)
                else:
                    modify_state = ctx.modify_state(state_token, with_links=False)
            async with modify_state as state:
                state.router_data[constants.RouteVar.SESSION_ID] = sid
                # Record the identity the state was loaded under; duplicate-token
                # handling can hand back a fresh one here.
                state.router_data[constants.RouteVar.CLIENT_TOKEN] = ident
                # Rebuild from router_data to keep the session var in step with it.
                if (
                    router_session := SessionData.from_router_data(state.router_data)
                ) != state.rx_router_session:
                    state.rx_router_session = router_session
        return new_token
