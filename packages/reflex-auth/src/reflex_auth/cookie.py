"""Secure cookie implementation for use with authentication secrets."""

import asyncio
import contextlib
import itertools
import logging
from collections.abc import Callable, Mapping
from functools import lru_cache, partial
from inspect import getattr_static
from typing import Any, ClassVar, Literal, overload

from starlette.requests import Request, cookie_parser
from starlette.responses import Response
from starlette.routing import Route

import reflex as rx
from reflex.constants.state import FIELD_MARKER
from reflex.event import EventSpec, IndividualEventType, fix_events
from reflex.state import BaseState, State, StateUpdate
from reflex.utils.prerequisites import get_app
from reflex_auth._js import PromiseVar, fetch, get_backend_url

logger = logging.getLogger(__name__)

SameSite = Literal["lax", "strict", "none"]
"""The ``SameSite`` values a cookie can carry, as Starlette's ``set_cookie`` takes them."""

# Used to replace the cookie options without replacing the value.
_NotSet = object()

# Separates the chunk count from the first chunk of a value split across
# cookies. Cookie-safe, and never in a JWT or an opaque base64url token.
_CHUNK_COUNT_SEPARATOR = "~"

# The most cookies one value is split into, and so the most a reader looks up:
# the count comes from the browser.
MAX_COOKIE_CHUNKS = 8


def _chunk_cookie_name(name: str, index: int) -> str:
    """The browser name of chunk *index* (from 1) of the chunked cookie *name*.

    Returns:
        The cookie name the browser stores that chunk under.
    """
    return f"{name}.{index}"


def _init_cookie_dependencies(
    cls: type[BaseState], *, original: Callable[[type[BaseState]], None]
) -> None:
    """Route inherited cookie dependencies to the state storing the cookie.

    Args:
        cls: The state whose computed dependencies are being initialized.
        original: The state's original dependency initialization hook.
    """
    original(cls)
    # Reflex recognizes custom data descriptors as dependencies, but only
    # routes Field/ComputedVar dependencies to their descriptor's owner.
    for computed in cls.computed_vars.values():
        if not computed._cache:
            continue
        for state_name, names in computed._deps(objclass=cls).items():
            state_cls = cls.get_root_state().get_class_substate(state_name)
            for name in names:
                cookie = getattr_static(state_cls, name, None)
                if not isinstance(cookie, HTTPCookie) or cookie.state is state_cls:
                    continue
                dependencies = state_cls._var_dependencies.pop(name, set())
                cookie.state._var_dependencies.setdefault(name, set()).update(
                    dependencies
                )
                cookie.state._potentially_dirty_states.update(
                    dependent_state for dependent_state, _ in dependencies
                )


class HTTPCookie(str):
    """Represents a state Var that is stored as a secure cookie in the browser."""

    _sync_tasks: ClassVar[set[asyncio.Task]] = set()
    _has_registered_handlers: ClassVar[bool] = False

    name: str | None
    path: str
    max_age: int | None
    domain: str | None
    secure: bool
    same_site: SameSite
    httponly: bool
    partitioned: bool
    context: dict
    chunk_size: int | None
    _sync_on_set: bool

    def __new__(
        cls,
        object: Any = "",
        encoding: str | None = None,
        errors: str | None = None,
        /,
        name: str | None = None,
        path: str = "/",
        max_age: int | None = None,
        domain: str | None = None,
        secure: bool = True,
        same_site: SameSite = "strict",
        partitioned: bool = False,
        chunk_size: int | None = None,
        _sync_on_set: bool = True,
    ):
        """Create a client-side HTTP-only Cookie (str).

        IMPORTANT: calling `.reset()` on a state does NOT clear cookies on the client.
        You must use `del state.cookie_var` to delete the cookie on the client.

        Args:
            object: The initial object.
            encoding: The encoding to use.
            errors: The error handling scheme to use.
            name: The name of the cookie on the client side.
            path: Cookie path. Use / as the path if the cookie should be accessible on all pages.
            max_age: Relative max age of the cookie in seconds from when the client receives it.
            domain: Domain for the cookie (sub.domain.com or .allsubdomains.com).
            secure: Is the cookie only accessible through HTTPS?
            same_site: Whether the cookie is sent with third party requests.
                One of lax, strict or none.
            partitioned: Whether the cookie is partitioned (python 3.14+ only).
            chunk_size: Split a longer value across several cookies of this
                many characters each, since browsers drop a cookie over about
                4 KB. None keeps every value in one cookie.
            _sync_on_set: Whether to sync the cookie to the client when updated.

        Returns:
            The client-side Cookie object.

        Note: expires (absolute Date) is not supported at this time.
        """
        if encoding or errors:
            inst = super().__new__(cls, object, encoding or "utf-8", errors or "strict")
        else:
            inst = super().__new__(cls, object)
        inst.name = name
        inst.path = path
        inst.max_age = max_age
        inst.domain = domain
        inst.secure = secure
        inst.same_site = same_site
        inst.httponly = True
        inst.partitioned = partitioned
        inst.context = {}
        inst.chunk_size = chunk_size
        inst._sync_on_set = _sync_on_set
        return inst

    def _replace(self, object: Any = _NotSet, /, **kwargs: Any) -> "HTTPCookie":
        """Create a new HTTPCookie with updated value and/or fields.

        Args:
            object: The new cookie value.
            **kwargs: The fields to update.

        Returns:
            A new HTTPCookie with the updated fields.
        """
        params = {
            "name": self.name,
            "path": self.path,
            "max_age": self.max_age,
            "domain": self.domain,
            "secure": self.secure,
            "same_site": self.same_site,
            "partitioned": self.partitioned,
            "chunk_size": self.chunk_size,
            "_sync_on_set": self._sync_on_set,
        }
        params.update(kwargs)
        if object is _NotSet:
            object = str(self)
        return type(self)(object, **params)

    def __set_name__(self, owner: type, name: str):
        """Bind the cookie to the owning state."""
        if not name.startswith("_"):
            msg = f"HTTPCookie name must begin with '_', not {name}"
            raise TypeError(msg)
        self.context["owner"] = owner
        self.context["var_name"] = name
        original = owner._init_var_dependency_dicts.__func__
        if not (
            isinstance(original, partial) and original.func is _init_cookie_dependencies
        ):
            owner._init_var_dependency_dicts = classmethod(
                partial(_init_cookie_dependencies, original=original)
            )

    @property
    def state(self) -> type[BaseState]:
        """The state that owns this cookie.

        Returns:
            The owning state.
        """
        if (owner := self.context.get("owner")) is None:
            msg = "HTTPCookie not bound to a state"
            raise RuntimeError(msg)
        return owner

    @property
    def var_name(self) -> str:
        """The variable name of this cookie in the state.

        Returns:
            The variable name.
        """
        if (var_name := self.context.get("var_name")) is None:
            msg = "HTTPCookie not bound to a state"
            raise RuntimeError(msg)
        return var_name

    @property
    def attribute_name(self) -> str:
        """The attribute name used to store the cookie value on the state instance."""
        return f"_http_cookie_{self.var_name}"

    @property
    def dirty_attribute_name(self) -> str:
        """The attribute name used to store the dirty flag on the state instance."""
        return f"{self.attribute_name}_is_dirty"

    def get_cookie_name(self) -> str:
        """Get the name of the cookie in the browser.

        Returns:
            The name of the cookie.
        """
        if self.name:
            return self.name
        return f"{self.state.get_full_name()}.{self.var_name}" + FIELD_MARKER

    def get_from_router_data(self, instance: BaseState) -> "str | None":
        """Get the cookie value from the router_data cookies.

        Args:
            instance: The state instance.

        Returns:
            The cookie value if found, None otherwise.
        """
        with contextlib.suppress(Exception):
            return self.read_from(cookie_parser(instance.router.headers.cookie))
        return None

    def split_value(self, value: str) -> list[str]:
        """The cookie values that hold *value*, the first under the cookie's own name.

        A value that fits in one chunk is written as it is, so a cookie that
        never needed splitting reads the same as before chunking existed. A
        longer one is split, and its first chunk carries the count, so a
        reader missing any chunk knows the value is incomplete.

        Args:
            value: The value to write.

        Returns:
            The values of the cookie and its chunks, in order.
        """
        size = self.chunk_size
        if not size or len(value) <= size:
            return [value]
        chunks = [value[start : start + size] for start in range(0, len(value), size)]
        if len(chunks) > MAX_COOKIE_CHUNKS:
            msg = (
                f"{self.get_cookie_name()} needs {len(chunks)} cookies, more than "
                f"the {MAX_COOKIE_CHUNKS} a reader accepts"
            )
            raise ValueError(msg)
        chunks[0] = f"{len(chunks)}{_CHUNK_COUNT_SEPARATOR}{chunks[0]}"
        return chunks

    def read_from(self, cookies: Mapping[str, str]) -> str | None:
        """This cookie's value as the browser sent it, its chunks joined.

        Args:
            cookies: The cookies the browser sent, by name.

        Returns:
            The value, or None when the cookie is absent or a chunk is missing.
        """
        name = self.get_cookie_name()
        head = cookies.get(name)
        if head is None or not self.chunk_size:
            return head
        count, separator, first = head.partition(_CHUNK_COUNT_SEPARATOR)
        # Only ASCII digits: str.isdigit also accepts characters int() refuses,
        # such as a superscript two, which a Latin-1 cookie header can carry.
        if not separator or not (count.isascii() and count.isdigit()):
            return head
        # Half a value is never the value: a stale or lost chunk would be
        # verified, and fail, as a different token. The count is the browser's,
        # so it is bounded before anything is looked up.
        if not 2 <= int(count) <= MAX_COOKIE_CHUNKS:
            return None
        parts = [first]
        for index in range(1, int(count)):
            chunk = cookies.get(_chunk_cookie_name(name, index))
            if chunk is None:
                return None
            parts.append(chunk)
        return "".join(parts)

    def get_is_dirty(self, instance: BaseState) -> bool:
        """Check if the cookie is dirty for the given state instance.

        Args:
            instance: The state instance.

        Returns:
            True if the cookie needs to be written to the client, False otherwise.
        """
        with contextlib.suppress(AttributeError):
            return object.__getattribute__(instance, self.dirty_attribute_name)
        return False

    def set_is_dirty(self, instance: BaseState, is_dirty: bool) -> None:
        """Set the dirty flag for the cookie on the given state instance.

        Args:
            instance: The state instance.
            is_dirty: Whether the cookie is dirty.
        """
        object.__setattr__(instance, self.dirty_attribute_name, is_dirty)
        instance._was_touched = True  # persist dirtiness to redis

    def get_defining_state(self, instance: BaseState | None) -> BaseState:
        """Get the state that defines this cookie for the given instance.

        Args:
            instance: The state instance.

        Returns:
            The instance of the state that defines this cookie.

        Raises:
            AttributeError: If the cookie is not defined on any state in the hierarchy.
        """
        original_instance_class_name = type(instance).__name__
        while instance is not None and type(instance) is not self.state:
            instance = instance.parent_state
        if instance is None or type(instance) is not self.state:
            msg = f"HTTPCookie {self.state.__name__}.{self.var_name} accessed on non-owning state {original_instance_class_name}"
            raise AttributeError(msg)
        return instance

    @overload
    def __get__(self, instance: None, owner: type[BaseState]) -> "HTTPCookie": ...

    @overload
    def __get__(self, instance: BaseState, owner: type[BaseState]) -> "HTTPCookie": ...

    def __get__(
        self, instance: BaseState | None, owner: type[BaseState]
    ) -> "HTTPCookie":
        """Get the cookie value from the cache or from router_data cookies.

        Returns:
            The cookie value, or this descriptor when accessed on the class.
        """
        if instance is None:
            return self
        # Make sure we're looking at the owning state.
        instance = self.get_defining_state(instance)
        # Start with the default
        cookie_value = self
        # Lookup value cached on the instance.
        with contextlib.suppress(AttributeError):
            cookie_value = object.__getattribute__(instance, self.attribute_name)
        # If the cookie is default/not set, then try to get it from the router data.
        if (
            cookie_value is self
            and (router_data_value := self.get_from_router_data(instance)) is not None
        ):
            cookie_value = router_data_value
        # Always return an HTTPCookie instance.
        if isinstance(cookie_value, HTTPCookie):
            return cookie_value
        return self._replace(cookie_value)

    def __set__(self, instance: BaseState, value: str) -> None:
        """Descriptor setter for the cookie value (always notifies client)."""
        self.set(instance, value)

    def __delete__(self, instance: BaseState) -> None:
        """Delete the cookie from the client by setting max_age=0."""
        self.set(instance, self._replace(max_age=0))

    def set(self, instance: BaseState, value: str, from_browser: bool = False) -> None:
        """Setter for the cookie value with optional client notification.

        Args:
            instance: The state instance.
            value: The value to set.
            from_browser: True when the value is set via a pull-from-browser request.
        """
        # Happens during initialization of EvenMoreBasicState, before parent_state is set.
        if value is self and not hasattr(instance, self.attribute_name):
            # When a cookie has never been set, do nothing.
            return

        # Make sure we're looking at the owning state.
        instance = self.get_defining_state(instance)
        # The caller is setting the default value explicitly.
        if value is self:
            # Check again, now that we're on the actual owning state.
            if not hasattr(instance, self.attribute_name):
                # When a cookie has never been set, do nothing.
                return
            # Otherwise, we want to delete the cookie on the client (and use the server default).
            value = self._replace(max_age=0)

        object.__setattr__(instance, self.attribute_name, value)

        # Dirty state tracking: write touched values to redis regardless of source.
        instance.dirty_vars.add(self.var_name)
        instance._mark_dirty()
        instance._was_touched = True

        # Avoid resending values that originated from the browser.
        if from_browser:
            return

        # Dirty cookie tracking: only push values explicitly set on the backend.
        self.set_is_dirty(instance, True)
        # Notify task to push the cookie to the client if enabled (requires lost+found).
        if self._sync_on_set and (
            not isinstance(value, HTTPCookie) or value._sync_on_set
        ):
            self.notify_sync(instance)

    def notify_sync(self, instance: BaseState) -> asyncio.Task:
        """Notify the client to make an HTTP request to the backend to receive the updated cookies.

        Returns:
            The task emitting the sync event to the client.
        """
        app = get_app().app
        t = asyncio.create_task(
            app.event_namespace.emit_update(
                update=StateUpdate(
                    events=fix_events(
                        events=[self.sync()],
                        token=instance.router.session.client_token,
                        router_data=instance.router_data,
                    ),
                ),
                token=instance.router.session.client_token,
            )
        )
        type(self)._sync_tasks.add(t)
        t.add_done_callback(type(self)._sync_tasks.discard)
        return t

    @classmethod
    def ensure_handlers_registered(cls):
        """Ensure that the cookie sync handler is registered."""
        if cls._has_registered_handlers:
            return
        app = get_app().app
        # Prepend the route to ensure it takes priority over the proxy middleware.
        app._api.routes.insert(
            0,
            Route("/_reflex/cookies/sync", sync_cookies, methods=["POST"]),
        )
        cls._has_registered_handlers = True

    @classmethod
    @lru_cache(maxsize=8)
    def _get_sync_javascript_code(
        cls, extra_headers: tuple[tuple[str, str], ...] | None = None
    ) -> PromiseVar:
        """Get the JavaScript code to sync cookies on the client.

        The fetch is chained onto a single global promise so that at most one
        cookie sync request is in flight at a time. A single `sync` event can be
        emitted multiple times in quick succession (e.g. one per cookie set on
        the backend); if the resulting requests raced, a later request -- sent
        by the browser before an earlier response's `Set-Cookie` was applied --
        would omit the just-set cookie from its payload, and the server would
        interpret the omission as "reset this cookie to its default". Serializing
        the requests guarantees each one observes the cookies set by the
        previous response (the browser applies `Set-Cookie` before the `fetch`
        promise resolves), so no in-flight update is clobbered.

        Returns:
            A promise var resolving once the browser has fetched the sync endpoint.
        """
        do_fetch = fetch(
            get_backend_url("/_reflex/cookies/sync"),
            {
                "credentials": "include",
                "method": "POST",
                "headers": extra_headers or {},
            },
        )
        # Chain each sync onto the tail of a global promise so only one runs at a
        # time. `catch` keeps a failed sync from breaking the chain, and the
        # assignment expression evaluates to the new tail so the caller's
        # `callback` still fires after *this* request completes.
        return do_fetch._replace(
            _js_expr=(
                "(globalThis.__reflexCookieSyncChain = "
                "Promise.resolve(globalThis.__reflexCookieSyncChain)"
                ".catch(() => {})"
                f".then(() => {do_fetch!s}))"
            ),
        )

    @classmethod
    def sync(
        cls,
        callback: IndividualEventType | list[IndividualEventType] | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> EventSpec:
        """Create an event spec to sync cookies with the client.

        Args:
            callback: An optional event callback to run after sync.
            extra_headers: Optional extra headers to include in the request.

        Returns:
            The event spec.
        """
        cls.ensure_handlers_registered()
        return rx.call_script(
            cls._get_sync_javascript_code(
                tuple(extra_headers.items())
                if extra_headers is not None
                else extra_headers
            ),
            callback=callback,
        )


def get_cookies_from_state_recursive(
    state: type[BaseState] | BaseState,
) -> list[HTTPCookie]:
    """Get all HTTPCookie vars from the given state and its substates.

    Args:
        state: The state to get cookies from.

    Returns:
        A list of HTTPCookie descriptors found in the state.
    """
    # Cookies are descriptors, not fields, in Reflex 0.10. Inspect the class
    # namespace so discovery works with both state implementations and includes
    # each cookie only on the state that stores it.
    state_cls = state if isinstance(state, type) else type(state)
    cookies = [
        value
        for value in vars(state_cls).values()
        if isinstance(value, HTTPCookie) and value.state is state_cls
    ]
    for substate in state_cls.get_substates():
        cookies.extend(get_cookies_from_state_recursive(substate))
    return cookies


def _set_cookie(
    response: Response,
    key: str,
    value: str,
    options: HTTPCookie,
    *,
    max_age: Any = _NotSet,
) -> None:
    """Write one ``Set-Cookie`` header with *options*' attributes.

    Args:
        response: The response to write it on.
        key: The cookie's browser name.
        value: Its value.
        options: The cookie whose attributes it carries.
        max_age: Overrides *options*' max age when given.
    """
    response.set_cookie(
        key=key,
        value=value,
        path=options.path,
        max_age=options.max_age if max_age is _NotSet else max_age,
        domain=options.domain,
        secure=options.secure,
        httponly=options.httponly,
        samesite=options.same_site,
    )
    if options.partitioned:
        # http.cookies only knows the Partitioned attribute on 3.14+,
        # so append it to the just-written header (the last one, which
        # is the value write, never the tombstone) instead of passing
        # partitioned= to set_cookie.
        for i in range(len(response.raw_headers) - 1, -1, -1):
            header, written = response.raw_headers[i]
            if header == b"set-cookie":
                response.raw_headers[i] = (header, written + b"; Partitioned")
                break


async def sync_cookies(request: Request) -> Response:
    """HTTP Request handler to get/set cookies on the client.

    The client sends its known cookies in the request headers, and
    the server will send all modified cookies to the frontend to be set in
    the browser.

    This sync generally occurs on-demand after the backend updated cookies in
    the state.

    Args:
        request: The incoming HTTP request.

    Returns:
        An HTTP response indicating success or failure.
    """
    client_token = request.headers.get("X-Reflex-Client-Token")
    if not client_token:
        logger.warning(
            "Cookie sync rejected (400): request had no X-Reflex-Client-Token "
            "header; cookies (including auth tokens) were NOT synced to the browser."
        )
        return Response("No client token in request", status_code=400)

    response = Response(status_code=200)

    app = get_app().app

    token = rx.BaseStateToken(ident=client_token, cls=State)

    pushed_cookies: list[str] = []
    async with app.modify_state(token, background=True) as state:
        for record in get_cookies_from_state_recursive(state):
            cookie_name = record.get_cookie_name()
            cookie_state = await state.get_state(record.state)
            if not record.get_is_dirty(cookie_state):
                # The backend has NOT modified this cookie, so set the backend value to
                # whatever the browser sent us.
                if (cookie_value := record.read_from(request.cookies)) is None:
                    # Browser did not send the cookie, reset it to default value.
                    cookie_value = record
                if cookie_value != record.__get__(cookie_state, owner=record.state):
                    # Set cookie value on state if different.
                    record.set(cookie_state, cookie_value, from_browser=True)
                continue
            # The backend HAS modified this cookie, so send the updated value to the browser.
            cookie_value = getattr(cookie_state, record.attribute_name)
            cookie_options = (
                cookie_value if isinstance(cookie_value, HTTPCookie) else record
            )
            chunks = (
                [str(cookie_value)]
                if cookie_options.max_age == 0
                else record.split_value(str(cookie_value))
            )
            for index, chunk in enumerate(chunks):
                _set_cookie(
                    response,
                    cookie_name
                    if index == 0
                    else _chunk_cookie_name(cookie_name, index),
                    chunk,
                    cookie_options,
                )
            # Expire the chunks of a longer value the browser still holds, in the
            # same response, so they never join onto this one.
            if record.chunk_size:
                for index in itertools.count(max(len(chunks), 1)):
                    stale = _chunk_cookie_name(cookie_name, index)
                    if stale not in request.cookies:
                        break
                    _set_cookie(response, stale, "", cookie_options, max_age=0)
            # Mark the cookie as clean.
            record.set_is_dirty(cookie_state, False)
            pushed_cookies.append(cookie_name)
    # Debug (names only, never values) so a "returned from callback but not logged
    # in" report can be checked against whether the auth token cookies were
    # actually written back to the browser on this sync.
    logger.debug(
        "%s Cookie sync complete; pushed %d updated cookie(s) to the browser: %s",
        client_token,
        len(pushed_cookies),
        pushed_cookies,
    )
    return response
