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
from pathlib import Path
from typing import TYPE_CHECKING, Any, ForwardRef, overload

from reflex_base import constants, otel
from reflex_base.client_state import _collect_declarations
from reflex_base.components.component import Component, ComponentStyle
from reflex_base.config import Config, get_config
from reflex_base.context.base import BaseContext
from reflex_base.environment import auto_reload_cooldown, environment
from reflex_base.event import (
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
from reflex_base.registry import RegistrationContext
from reflex_base.session import SessionToken, SessionTokenManager
from reflex_base.state.token import BaseStateToken
from reflex_base.telemetry_context import CompileTrigger, TelemetryContext
from reflex_base.utils import console, memo_paths
from reflex_base.utils.compat import MISSING_TYPE
from reflex_base.utils.imports import ImportVar
from reflex_base.utils.types import (
    ASGIApp,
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
from starlette.applications import Starlette
from starlette.middleware import cors
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import WebSocketRoute
from typing_extensions import Unpack, evaluate_forward_ref

from reflex._upload import UploadFile as UploadFile
from reflex.app_mixins import AppMixin, LifespanMixin, MiddlewareMixin
from reflex.app_mixins.lifespan import _transformer_lifespans
from reflex.channels import Channel
from reflex.compiler import compiler
from reflex.compiler.compiler import readable_name_from_component
from reflex.compiler.utils import installable_libraries
from reflex.event_namespace import BaseEventNamespace, WebsocketEventNamespace
from reflex.istate.manager import StateManager, StateModificationContext
from reflex.route import (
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
    session_authorization_error,
    session_endpoint,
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

logger = logging.getLogger(__name__)

if sys.version_info < (3, 13):
    from typing_extensions import deprecated
else:
    from warnings import deprecated

if sys.version_info >= (3, 14):
    from annotationlib import Format

if TYPE_CHECKING:
    from reflex_base.plugins import Plugin
    from reflex_base.plugins.base import AddPageProtocol
    from reflex_base.vars import Var
    from socketio import AsyncServer as _SocketIOServer

    # Define custom types.
    ComponentCallable = Callable[[], Component | tuple[Component, ...] | str | Var]
else:
    ComponentCallable = Callable[[], Component | tuple[Component, ...] | str]
    # Lets annotations resolve without the optional python-socketio package;
    # the public name resolves lazily, through __getattr__.
    _SocketIOServer = Any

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
    the origin of ``deploy_url`` so only the configured frontend can reach
    the backend. Without a ``deploy_url`` the backend serves the frontend
    itself, so CORS is left unconfigured and only same-origin requests pass.

    Returns:
        The allowed origins, where ``["*"]`` means any origin, or None to
        leave CORS unconfigured.
    """
    config = get_config()
    if _cors_origins_explicit(config) or not is_prod_mode():
        return list(config.cors_allowed_origins)
    if not config.deploy_url:
        return None
    # Match the browser's Origin serialization: lowercase host, no default port.
    parts = urllib.parse.urlsplit(config.deploy_url)
    host = parts.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    port = parts.port
    if port is None or port == _DEFAULT_PORTS.get(parts.scheme):
        return [f"{parts.scheme}://{host}"]
    return [f"{parts.scheme}://{host}:{port}"]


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


class _SocketOriginCheck:
    """Decide which browser origins may open the event websocket.

    Engine.IO calls it as ``cors_allowed_origins`` with each request's
    ``Origin`` and environ; the plain WebSocket transport calls ``allows``
    with the request's headers. ``X-Forwarded-Host`` and ``X-Forwarded-Proto`` are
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
        """Check one engine.io request's origin.

        Args:
            origin: The request's ``Origin`` header, if any.
            environ: The WSGI-style environ engine.io built for the request.

        Returns:
            Whether the origin may connect.
        """
        return self.allows(
            origin,
            environ.get("HTTP_HOST"),
            environ.get("HTTP_X_FORWARDED_HOST"),
            environ.get("HTTP_X_FORWARDED_PROTO", ""),
        )

    def allows(
        self,
        origin: str | None,
        host: str | None,
        forwarded_host: str | None,
        forwarded_proto: str,
    ) -> bool:
        """Check one request's origin.

        Args:
            origin: The request's ``Origin`` header, if any.
            host: The request's ``Host`` header, if any.
            forwarded_host: The request's ``X-Forwarded-Host`` header, if any.
            forwarded_proto: The request's ``X-Forwarded-Proto`` header, or "".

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
        hosts, trusted_proto = _request_hosts(
            host, forwarded_host, forwarded_proto, hops
        )
        if _origin_matches_request(origin, hosts, trusted_proto):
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
                f"says {trusted_proto}, so fix the reverse proxy's X-Forwarded-Proto "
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
                f"trusted, X-Forwarded-Proto {_clip(trusted_proto)} trusted"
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
    """Resolve which origins may open the event websocket, on either transport.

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
        sio: The Socket.IO AsyncServer that serves events under `transport="socketio"` or `"polling"`; None under the default plain WebSocket transport.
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

    sio: _SocketIOServer | None = None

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
    _event_namespace: BaseEventNamespace | None = None

    # Side channels multiplexed onto the event websocket, by channel name.
    _channels: dict[str, Channel] = dataclasses.field(default_factory=dict)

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
    def event_namespace(self) -> BaseEventNamespace | None:
        """The event namespace.

        Returns:
            The event namespace.
        """
        return self._event_namespace

    def register_channel(self, channel: Channel) -> None:
        """Register a side channel multiplexed onto the event websocket.

        Channels run only over the plain WebSocket transport with state
        enabled; elsewhere the channel is skipped with a warning.

        Args:
            channel: The channel to serve.

        Raises:
            RuntimeError: If the name is taken.
        """
        name = type(channel).name
        # Packages register their channels from a plugin, unaware of how the
        # app is set up; where channels cannot run, the browser-side handle
        # reports it, so the app keeps serving rather than failing to start.
        if self.event_namespace is None:
            # A supplied `_state` is not enough: without enable_state the app
            # never sets up a transport, so the channel would be unreachable.
            logger.warning(
                f"Channel {name!r} is not served: it needs the event websocket, "
                "which exists only when state is enabled (rx.App(enable_state=True), "
                "the default)."
            )
            return
        if not self.event_namespace.supports_channels:
            logger.warning(
                f"Channel {name!r} is not served: it requires the plain WebSocket "
                "transport; remove the transport setting in rxconfig.py or set "
                'transport="websocket".'
            )
            return
        if name in self._channels:
            msg = f"A channel named {name!r} is already registered."
            raise RuntimeError(msg)
        self._channels[name] = channel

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
            RuntimeError: If the socket server is invalid, or the Socket.IO
                transport is requested without python-socketio installed.
        """
        if not self._state:
            return

        config = get_config()

        # Set up the state manager.
        self._state_manager = StateManager.create()

        # Read the auto-reload cooldown now so a deprecated name warns at startup
        # rather than on the first frontend error that consults it.
        auto_reload_cooldown()

        namespace = config.get_event_namespace()
        event_path = config.prepend_backend_path(str(constants.Endpoint.EVENT))

        if self.sio is not None and config.transport == "websocket":
            if "transport" in config._non_default_attributes:
                msg = (
                    "A custom `sio` server requires the Socket.IO transport; "
                    'set transport="socketio" (or "polling") in rxconfig.py.'
                )
                raise RuntimeError(msg)
            # The default transport used to be Socket.IO over a websocket, so
            # an app passing its own server never had to choose one.
            console.deprecate(
                feature_name="A custom `sio` server without a transport setting",
                reason='set transport="socketio" in rxconfig.py; the default '
                "transport is now a plain WebSocket",
                deprecation_version="0.12.1",
                removal_version="1.0",
            )
            # Persisted, so the compiled frontend and the workers use it too.
            config._set_persistent(transport="socketio")

        origins = _socket_cors_allowed_origins()
        if config.transport in ("socketio", "polling"):
            # Legacy Socket.IO transport, kept behind the optional dependency.
            try:
                from reflex import socketio_namespace

                # Through the module, so an app that replaced the class gets
                # its own.
                event_namespace_class = sys.modules[__name__].EventNamespace
            except ImportError as ex:
                msg = f"transport={config.transport!r} requires {_SOCKETIO_PACKAGE}."
                raise RuntimeError(msg) from ex

            if (
                event_namespace_class.on_event
                is not socketio_namespace.EventNamespace.on_event
            ):
                console.deprecate(
                    feature_name="Overriding EventNamespace.on_event",
                    reason="Override handle_event instead; it runs for every "
                    "event, including the hydrate on connect, on both transports",
                    deprecation_version="0.12.1",
                    removal_version="1.0",
                )

            socket_app = socketio_namespace.create_socketio_app(self, config, origins)

            # Create the event namespace and attach the main app. Not related to any paths.
            self._event_namespace = event_namespace_class(namespace, self)

            # Register the event namespace with the socket.
            self.sio.register_namespace(self._event_namespace)  # pyright: ignore[reportOptionalMemberAccess]
            socketio_namespace._guard_packet_dispatch(self.sio, self._event_namespace)  # pyright: ignore[reportArgumentType]
            # Mount the socket app with the API.
            if self._api:
                self._api.mount(event_path, socket_app)
        else:
            # Default transport: plain WebSocket served by the API itself. Read
            # from the module here, so an app that replaced the class gets its own.
            self._event_namespace = WebsocketEventNamespace(
                namespace,
                self,
                # A list allows any origin, or is an explicit empty list, which
                # Socket.IO has always read as no origin check.
                origin_check=None if isinstance(origins, list) else origins,
            )
            if self._api:
                # Also with a trailing slash, the form the client dials: proxy
                # rules written for Socket.IO route "/_event/*".
                for path in (event_path, event_path.rstrip("/") + "/"):
                    self._api.router.routes.append(
                        WebSocketRoute(path, self._event_namespace.handle_websocket)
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

        frontend_packages = get_config().frontend_packages
        filtered_frontend_packages = []
        for package in frontend_packages:
            if package in page_imports:
                logger.warning(
                    f"React packages and their dependencies are inferred from Component.library and Component.lib_dependencies, remove `{package}` from `frontend_packages`"
                )
                continue
            filtered_frontend_packages.append(package)
        page_imports.update(filtered_frontend_packages)
        js_runtimes.install_frontend_packages(page_imports, get_config())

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
                modify_state = self.state_manager.modify_state_with_links
            else:
                reset_token = EventContext.set(forked_context)
                rebind.callback(EventContext.reset, reset_token)
                modify_state = forked_context.modify_state
            # Get exclusive access to the state.
            async with modify_state(
                token, previous_dirty_vars=previous_dirty_vars, **context
            ) as state:
                # No other event handler can modify the state while in this context.
                yield state
                delta = await state._get_resolved_delta()
                state._clean()
                if delta:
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


# What the Socket.IO transport needs installed.
_SOCKETIO_PACKAGE = (
    "the optional python-socketio package; install it with: "
    "pip install 'reflex[socketio]'"
)

# Socket.IO names this module exported before python-socketio became optional:
# name -> (module, attribute).
_SOCKETIO_EXPORTS = {
    "AsyncNamespace": ("socketio", "AsyncNamespace"),
    "AsyncServer": ("socketio", "AsyncServer"),
    "EngineIOApp": ("socketio", "ASGIApp"),
    "EventNamespace": ("reflex.socketio_namespace", "EventNamespace"),
}


def __getattr__(name: str) -> Any:
    """Resolve the optional Socket.IO exports lazily.

    Args:
        name: The attribute name.

    Returns:
        The resolved attribute.

    Raises:
        AttributeError: If the attribute is unknown, or needs python-socketio
            and it is not installed.
    """
    if (target := _SOCKETIO_EXPORTS.get(name)) is None:
        msg = f"module {__name__!r} has no attribute {name!r}"
        raise AttributeError(msg)
    module_name, attribute = target
    try:
        module = importlib.import_module(module_name)
    except ImportError as ex:
        # An AttributeError, so hasattr() and getattr() with a default work.
        msg = f"{__name__}.{name} needs {_SOCKETIO_PACKAGE}."
        raise AttributeError(msg) from ex
    return getattr(module, attribute)
