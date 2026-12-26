"""The ``auth=`` wrappers: ``reflex_auth.field`` / ``reflex_auth.var`` / ``reflex_auth.event`` / ``reflex_auth.page``.

Each wraps the corresponding ``rx`` construct and records the resolved value as
``_auth`` on the wrapped object/instance, so it can be checked at compile, event
dispatch, and ``get_delta`` time.
"""

from __future__ import annotations

import datetime
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, overload

from reflex_base.vars.base import Field
from typing_extensions import TypedDict

import reflex as rx
from reflex.event import EventHandler, EventType
from reflex_auth.types import (
    _UNSET,
    AUTH_ATTR,
    AuthValue,
    EventAuthCheck,
    FieldVarAuthCheck,
)

if TYPE_CHECKING:
    from collections.abc import Coroutine
    from typing import Protocol, TypeVar

    from reflex_base.vars.base import (
        AsyncComputedVar,
        ComputedVar,
        _ComputedVarDecorator,
    )
    from typing_extensions import TypeVarTuple, Unpack

    from reflex.event import EventCallback

    RETURN_TYPE = TypeVar("RETURN_TYPE")
    HANDLER_ARGS = TypeVarTuple("HANDLER_ARGS")

    class _AuthEventDecorator(Protocol):
        """The decorator ``event(auth=...)`` returns when called without ``fn``.

        It tags either a raw handler function or an already-converted
        ``EventHandler`` and preserves that input's surface type, mirroring how
        ``event`` itself is overloaded.
        """

        @overload
        def __call__(self, target: EventHandler) -> EventHandler: ...

        @overload
        def __call__(
            self, target: EventCallback[*HANDLER_ARGS]
        ) -> EventCallback[*HANDLER_ARGS]: ...

        @overload
        def __call__(
            self, target: Callable[[Any, Unpack[HANDLER_ARGS]], Any]
        ) -> EventCallback[*HANDLER_ARGS]: ...


__all__ = ["event", "field", "page", "var"]

# Sentinel for "no value provided" (mirrors rx.field's MISSING).
_MISSING: Any = object()


# TODO(reflex) Add these types to the reflex public api.
class _VarKwargs(TypedDict, total=False):
    """The keyword arguments ``var`` forwards verbatim to ``rx.var``."""

    initial_value: Any
    cache: bool
    deps: list[str | rx.Var] | None
    auto_deps: bool
    interval: datetime.timedelta | int | None
    backend: bool | None


class _EventKwargs(TypedDict, total=False):
    """The keyword arguments ``event`` forwards verbatim to ``rx.event``."""

    background: bool | None
    stop_propagation: bool | None
    prevent_default: bool | None
    throttle: int | None
    debounce: int | None
    temporal: bool | None


class _PageKwargs(TypedDict, total=False):
    """The keyword arguments ``page`` forwards verbatim to ``rx.page``."""

    title: str | None
    image: str | None
    description: str | None
    meta: list[Any] | None
    script_tags: list[Any] | None
    on_load: EventType[()] | None


def _tag_auth(
    obj: Any,
    auth: AuthValue,
    *,
    setter: Callable[[Any, str, Any], None] = setattr,
) -> None:
    """Record ``auth`` on a computed-var getter / event handler under ``_auth``.

    The State metaclass keeps the underlying callable (a computed var's
    ``_fget``, an event handler's ``.fn``) but rebuilds the wrapper around it, so
    the resolved auth value can only ride on that callable. When one function
    backs two surfaces with *different* auth, a single tag cannot represent both:
    the later wrapper would silently win and downgrade the earlier surface (e.g.
    a protected var served as public). Reject that instead of failing open;
    reusing a function with the *same* auth is harmless and stays allowed.

    The conflict is decided by identity (``is``), not equality: bools are
    singletons and a reused check is the same object, so identity already allows
    every legitimate re-tag — while ``!=`` would invoke an arbitrary ``__eq__``
    on the auth value (equating ``True`` with ``1``, or raising on an exotic
    check object) and could miss a real conflict or corrupt the tag.

    Args:
        obj: The getter, handler function, or ``EventHandler`` to tag.
        auth: The resolved auth value to record.
        setter: How to write the attribute — ``setattr`` for a plain function,
            ``object.__setattr__`` for a frozen ``EventHandler``.

    Raises:
        ValueError: If ``obj`` already carries a different auth value.
    """
    existing = getattr(obj, AUTH_ATTR, _MISSING)
    if existing is not _MISSING and existing is not auth:
        name = getattr(obj, "__qualname__", None) or getattr(obj, "__name__", repr(obj))
        msg = (
            f"Cannot wrap {name!r} with auth={auth!r}: it is already wrapped with "
            f"auth={existing!r}. The same function cannot back two auth surfaces "
            "with different auth values; define a separate function for each."
        )
        raise ValueError(msg)
    setter(obj, AUTH_ATTR, auth)
    # The State metaclass copies a mixin getter/handler via FunctionType
    # (BaseState._copy_fn), which drops the tag just set but shares the code
    # object; record auth against it so enforcement can recover it off the copy.
    # TODO: removable once reflex's ``BaseState._copy_fn`` carries the source
    # function's ``__dict__`` onto the copy (see ``enforcement._CALLABLE_AUTH``).
    code = getattr(obj, "__code__", None)
    if code is not None:
        from reflex_auth.enforcement import record_callable_auth

        record_callable_auth(code, auth)


class _AuthField(Field):
    """A tagged ``Field`` that records its auth override at class creation.

    The state metaclass rebuilds ``Field`` values (dropping attributes), so the
    tag cannot ride on the field itself; ``__set_name__`` runs on the original
    namespace value and records ``(owner, name) -> auth`` in the enforcement
    registry instead.
    """

    def __set_name__(self, owner: type, name: str) -> None:
        """Record the field's auth override for its owning state class.

        Args:
            owner: The state class being created.
            name: The attribute name of this field.
        """
        # Older Reflex versions do not define this hook on Field.
        if (set_name := getattr(super(), "__set_name__", None)) is not None:
            set_name(owner, name)
        auth = getattr(self, AUTH_ATTR, _UNSET)
        if auth is _UNSET:
            # No explicit auth= provided: the sweep will assign get_default_auth().
            return
        from reflex_auth.enforcement import record_field_auth

        record_field_auth(owner, name, auth)


def field(
    default: Any = _MISSING,
    *,
    auth: bool | FieldVarAuthCheck = _UNSET,
    default_factory: Callable[[], Any] | None = None,
    is_var: bool = True,
) -> Any:
    """Wrap ``rx.field`` and tag the resulting field with ``_auth``.

    Args:
        default: The field default (as for ``rx.field``).
        auth: ``True`` (require auth), ``False`` (public), or a
            ``check(ctx: VarAuthContext) -> bool`` check. When omitted, the
            field inherits whatever ``AuthPlugin(auth=...)`` sets — ``True``
            if nothing is configured, so security is preserved by default.
        default_factory: Zero-arg callable producing the default (as for ``rx.field``).
        is_var: Whether the field is a Var (as for ``rx.field``).

    Returns:
        The ``rx.field`` result with ``_auth`` set when explicitly provided.
    """
    f = (
        rx.field(default_factory=default_factory, is_var=is_var)
        if default is _MISSING
        else rx.field(default, default_factory=default_factory, is_var=is_var)
    )
    # Rebrand to the recording subclass; Field has no __slots__, so the layout
    # is compatible and everything rx.field set up is preserved.
    f.__class__ = _AuthField
    if auth is not _UNSET:
        setattr(f, AUTH_ATTR, auth)
    return f


@overload
def var(
    fget: None = None,
    *,
    auth: bool | FieldVarAuthCheck = ...,
    **var_kwargs: Unpack[_VarKwargs],
) -> _ComputedVarDecorator: ...


@overload
def var(
    fget: Callable[[Any], Coroutine[Any, Any, RETURN_TYPE]],
    *,
    auth: bool | FieldVarAuthCheck = ...,
    **var_kwargs: Unpack[_VarKwargs],
) -> AsyncComputedVar[RETURN_TYPE]: ...


@overload
def var(
    fget: Callable[[Any], RETURN_TYPE],
    *,
    auth: bool | FieldVarAuthCheck = ...,
    **var_kwargs: Unpack[_VarKwargs],
) -> ComputedVar[RETURN_TYPE]: ...


def var(
    fget: Callable[..., Any] | None = None,
    *,
    auth: bool | FieldVarAuthCheck = _UNSET,
    **var_kwargs: Unpack[_VarKwargs],
) -> Any:
    """Wrap ``rx.var`` and tag the resulting computed var with ``_auth``.

    Usable bare (``@reflex_auth.var``) or called (``@reflex_auth.var(auth=..., initial_value=...)``).
    Pair protected vars with ``initial_value`` (forwarded to ``rx.var``) so the
    client has a placeholder while the var is withheld.

    Args:
        fget: The getter, when used as a bare decorator.
        auth: ``True`` (require auth), ``False`` (public), or a
            ``check(ctx: VarAuthContext) -> bool`` check. When omitted, the
            var inherits whatever ``AuthPlugin(auth=...)`` sets — ``True`` if
            nothing is configured, so security is preserved by default.
        **var_kwargs: Forwarded to ``rx.var`` (e.g. ``initial_value``, ``cache``,
            ``deps``).

    Returns:
        A ``ComputedVar`` (or a decorator returning one) with ``_auth`` set when
        explicitly provided.
    """

    def make(getter: Callable[..., Any]) -> Any:
        """Build the computed var and tag its getter with the auth override.

        Args:
            getter: The computed var's getter.

        Returns:
            The computed var.
        """
        computed = rx.var(getter, **var_kwargs)
        if auth is not _UNSET:
            # Tag the getter: the State metaclass keeps the getter as ComputedVar._fget,
            # so the tag survives onto the live state var (the ComputedVar dataclass
            # itself is rebuilt and would drop a non-field attribute).
            _tag_auth(getter, auth)
            object.__setattr__(computed, AUTH_ATTR, auth)
        return computed

    return make(fget) if fget is not None else make


@overload
def event(
    fn: None = None,
    *,
    auth: bool | EventAuthCheck = ...,
    **event_kwargs: Unpack[_EventKwargs],
) -> _AuthEventDecorator: ...


@overload
def event(
    fn: EventHandler,
    *,
    auth: bool | EventAuthCheck = ...,
    **event_kwargs: Unpack[_EventKwargs],
) -> EventHandler: ...


@overload
def event(
    fn: EventCallback[*HANDLER_ARGS],
    *,
    auth: bool | EventAuthCheck = ...,
    **event_kwargs: Unpack[_EventKwargs],
) -> EventCallback[*HANDLER_ARGS]: ...


@overload
def event(
    fn: Callable[[Any, Unpack[HANDLER_ARGS]], Any],
    *,
    auth: bool | EventAuthCheck = ...,
    **event_kwargs: Unpack[_EventKwargs],
) -> EventCallback[*HANDLER_ARGS]: ...


def event(
    fn: Callable[..., Any] | EventHandler | None = None,
    *,
    auth: bool | EventAuthCheck = _UNSET,
    **event_kwargs: Unpack[_EventKwargs],
) -> Any:
    """Wrap ``rx.event`` for event handlers and tag with ``_auth``.

    Works whether it wraps a raw function **or** an already-converted
    ``EventHandler`` (e.g. stacked over ``@rx.event``), and whether used bare
    (``@reflex_auth.event``) or called (``@reflex_auth.event(auth=...)``).

    Args:
        fn: A raw handler function or an existing ``EventHandler``.
        auth: ``True`` (require auth), ``False`` (public), or a
            ``check(ctx: EventAuthContext) -> bool`` check. When omitted, the
            handler inherits whatever ``AuthPlugin(auth=...)`` sets — ``True``
            if nothing is configured, so security is preserved by default.
        **event_kwargs: Forwarded to ``rx.event``.

    Returns:
        The handler (or a decorator returning one) with ``_auth`` set on its
        function, and on the ``EventHandler`` itself, when explicitly provided.
    """

    def make(target: Any) -> Any:
        """Register the event handler and tag it with the auth override.

        Args:
            target: The handler function, or an existing ``EventHandler``.

        Returns:
            The event handler.
        """
        # The tag rides on the function: the State metaclass and ``rx.event``
        # keep it as the handler's ``.fn``, which is where enforcement resolves
        # the override.
        func = target.fn if isinstance(target, EventHandler) else target
        if func is not None and auth is not _UNSET:
            _tag_auth(func, auth)
        if not isinstance(target, EventHandler):
            target = (
                rx.event(**event_kwargs)(target) if event_kwargs else rx.event(target)
            )
        # Tag the handler too: it carries the tag when ``fn`` is None (nothing
        # else can), and routing it through ``_tag_auth`` keeps the
        # no-silent-downgrade guard in force for that corner.
        if auth is not _UNSET:
            _tag_auth(target, auth, setter=object.__setattr__)
        return target

    return make(fn) if fn is not None else make


def page(
    route: str | None = None,
    *,
    auth: bool | None = None,
    **page_kwargs: Unpack[_PageKwargs],
) -> Callable[[Callable[..., rx.Component]], Callable[..., rx.Component]]:
    """Wrap ``rx.page`` for pages. ``auth`` is **bool only** in v1.

    A page-level ``auth`` always takes precedence over the ``AuthPlugin(auth=...)``
    default:

    - ``None`` (the default) follows the configured default — login by default,
      or whatever ``AuthPlugin(auth=...)`` sets (public, or a check callable).
    - ``True`` always requires an authenticated user, regardless of the default.
    - ``False`` opts out (public page).

    Args:
        route: The page route (as for ``rx.page``).
        auth: ``True`` to require login, ``False`` for a public page, or ``None``
            (the default) to follow the configured ``AuthPlugin`` default.
        **page_kwargs: Forwarded to ``rx.page``.

    Returns:
        The page decorator.
    """

    def decorator(
        render_fn: Callable[..., rx.Component],
    ) -> Callable[..., rx.Component]:
        """Register ``render_fn`` as a page behind the auth page guard.

        Args:
            render_fn: The function returning the page component.

        Returns:
            The decorated page function.
        """
        kwargs: dict[str, Any] = dict(page_kwargs)
        from reflex_auth.page_guard import prepend_page_guard

        prepend_page_guard(kwargs, auth)
        decorated = (
            rx.page(**kwargs)(render_fn)
            if route is None
            else rx.page(route, **kwargs)(render_fn)
        )
        setattr(decorated, AUTH_ATTR, auth)
        return decorated

    return decorator
