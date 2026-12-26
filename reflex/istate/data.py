"""This module contains the dataclasses representing the router object."""

import dataclasses
from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, ClassVar, Final, NoReturn, cast
from urllib.parse import _NetlocResultMixinStr, parse_qsl, urlsplit

from reflex_base import constants
from reflex_base.config import get_config
from reflex_base.utils import console, format
from reflex_base.utils.serializers import serializer
from reflex_base.vars.base import (
    CachedVarOperation,
    Var,
    VarData,
    VarSubclassEntry,
    _register_var_subclass_entry,
    cached_property_no_lock,
)
from reflex_base.vars.object import ObjectItemOperation, ObjectVar
from reflex_base.vars.sequence import LiteralStringVar, StringVar


@dataclasses.dataclass(frozen=True, init=False)
class _FrozenDictStrStr(Mapping[str, str]):
    _data: MappingProxyType[str, str]

    def __init__(self, /, **kwargs):
        object.__setattr__(
            self, "_data", MappingProxyType(dict(sorted(kwargs.items())))
        )

    def __getitem__(self, key: str) -> str:
        return self._data[key]

    def __iter__(self):
        return iter(self._data)

    def __len__(self):
        return len(self._data)

    def __hash__(self) -> int:
        return hash(frozenset(self._data.items()))

    def __getstate__(self) -> object:
        return dict(self._data)

    def __setstate__(self, state: object) -> None:
        if not isinstance(state, dict):
            msg = "Invalid state for _FrozenDictStrStr"
            raise TypeError(msg)
        object.__setattr__(self, "_data", MappingProxyType(state))


@dataclasses.dataclass(frozen=True)
class _HeaderData:
    host: str = ""
    origin: str = ""
    upgrade: str = ""
    connection: str = ""
    cookie: str = ""
    pragma: str = ""
    cache_control: str = ""
    user_agent: str = ""
    sec_websocket_version: str = ""
    sec_websocket_key: str = ""
    sec_websocket_extensions: str = ""
    accept_encoding: str = ""
    accept_language: str = ""
    raw_headers: Mapping[str, str] = dataclasses.field(
        default_factory=_FrozenDictStrStr
    )


_HEADER_DATA_FIELDS = frozenset([
    field.name for field in dataclasses.fields(_HeaderData)
])

_PRIVATE_HEADERS = frozenset({
    "cookie",
    "authorization",
    "proxy-authorization",
    "cf-access-jwt-assertion",
    "x-auth-request-access-token",
    "x-forwarded-access-token",
    "x-amzn-oidc-accesstoken",
    "x-amzn-oidc-data",
    "x-goog-iap-jwt-assertion",
})


@dataclasses.dataclass(frozen=True)
class HeaderData(_HeaderData):
    """An object containing headers data."""

    @classmethod
    def from_router_data(cls, router_data: dict) -> "HeaderData":
        """Create a HeaderData object from the given router_data.

        Args:
            router_data: the router_data dict.

        Returns:
            A HeaderData object initialized with the provided router_data.
        """
        return cls(
            **{
                snake_case_key: v
                for k, v in router_data.get(constants.RouteVar.HEADERS, {}).items()
                if v
                and (snake_case_key := format.to_snake_case(k)) in _HEADER_DATA_FIELDS
            },
            raw_headers=_FrozenDictStrStr(**{
                k: v
                for k, v in router_data.get(constants.RouteVar.HEADERS, {}).items()
                if v
            }),
        )


@serializer(to=dict)
def _serialize_header_data(obj: HeaderData) -> dict:
    """Serialize request headers without exposing credentials to the frontend.

    Args:
        obj: The headers to serialize.

    Returns:
        The headers with credentials omitted from both representations.
    """
    headers = {
        field.name: getattr(obj, field.name)
        for field in dataclasses.fields(obj)
        if field.name != "cookie"
    }
    headers["raw_headers"] = {
        key: value
        for key, value in obj.raw_headers.items()
        if key.lower() not in _PRIVATE_HEADERS
    }
    return headers


class _HeaderDataVar(ObjectVar[HeaderData], python_types=HeaderData):
    """Frontend headers with deprecated cookie access."""

    def __getitem__(self, key: Var | Any) -> Var:
        """Resolve indexed cookie access through the deprecated fallback.

        Args:
            key: The requested header field.

        Returns:
            The cookie fallback or the requested frontend header field.
        """
        if (isinstance(key, str) and key == "cookie") or (
            isinstance(key, LiteralStringVar) and key._var_value == "cookie"
        ):
            return self.cookie
        return ObjectVar.__getitem__(cast(ObjectVar[Any], self), key)

    @property
    def cookie(self) -> StringVar:
        """Keep deprecated frontend cookie access safe to render.

        Returns:
            An empty string; request cookies are available only on the server.
        """
        console.deprecate(
            feature_name="State.router.headers.cookie",
            reason="Request cookies are no longer sent to the frontend. Use rx.Cookie for client-side cookies instead.",
            deprecation_version="0.10.0",
            removal_version="1.0",
        )
        return LiteralStringVar.create("")


@serializer(to=dict)
def serialize_frozen_dict_str_str(obj: _FrozenDictStrStr) -> dict:
    """Serialize a _FrozenDictStrStr object to a dict.

    Args:
        obj: the _FrozenDictStrStr object.

    Returns:
        A dict representation of the _FrozenDictStrStr object.
    """
    return dict(obj._data)


class ReflexURL(str, _NetlocResultMixinStr):
    """A class representing a URL split result."""

    if TYPE_CHECKING:
        scheme: str
        netloc: str
        origin: str
        path: str
        query: str
        query_parameters: Mapping[str, str]
        fragment: str

    def __new__(cls, url: str):
        """Create a new ReflexURL instance.

        Args:
            url: the URL to split.

        Returns:
            A new ReflexURL instance.
        """
        (scheme, netloc, path, query, fragment) = urlsplit(url)
        obj = super().__new__(cls, url)
        object.__setattr__(obj, "scheme", scheme)
        object.__setattr__(obj, "netloc", netloc)
        object.__setattr__(obj, "path", path)
        object.__setattr__(obj, "query", query)
        object.__setattr__(obj, "origin", f"{scheme}://{netloc}")
        object.__setattr__(
            obj,
            "query_parameters",
            _FrozenDictStrStr(**dict(parse_qsl(query, keep_blank_values=True))),
        )
        object.__setattr__(obj, "fragment", fragment)
        return obj

    def __setattr__(self, name: str, value: Any) -> NoReturn:
        """Reject attribute assignment.

        A `ReflexURL` is a parsed view of an immutable `str`, and the empty
        one is the class-level default of `URLData.href`, so it is shared by
        every state that has not navigated yet. Letting a component assign to
        a parsed component would rewrite that shared object for every state.
        `__new__` fills the components with `object.__setattr__`.

        Args:
            name: The attribute being assigned.
            value: The value it would take.

        Raises:
            AttributeError: Always.
        """
        msg = f"cannot assign to {name!r}: ReflexURL is immutable"
        raise AttributeError(msg)

    def __delattr__(self, name: str) -> NoReturn:
        """Reject attribute deletion.

        Args:
            name: The attribute being deleted.

        Raises:
            AttributeError: Always.
        """
        msg = f"cannot delete {name!r}: ReflexURL is immutable"
        raise AttributeError(msg)

    def __reduce__(self) -> tuple[type["ReflexURL"], tuple[str]]:
        """Persist only the URL itself, re-splitting it on the way back in.

        Every parsed component is derived from the string by ``__new__``, so
        pickling them as well writes the URL into the state store several times
        over. Reconstructing costs one ``urlsplit`` and is cheaper than reading
        the components back.

        Returns:
            The callable and argument that rebuild this URL.
        """
        return (type(self), (str.__str__(self),))


@serializer(to=dict)
def _serialize_reflex_url(obj: ReflexURL) -> dict:
    """Serialize a ReflexURL to an object with its parsed components.

    The full URL is exposed under the ``href`` key so the frontend can read
    either the whole URL or any individual component without re-parsing.

    Args:
        obj: the ReflexURL to serialize.

    Returns:
        A dict with scheme, netloc, origin, path, query, query_parameters,
        fragment, and href.
    """
    return {
        "scheme": obj.scheme,
        "netloc": obj.netloc,
        "origin": obj.origin,
        "path": obj.path,
        "query": obj.query,
        "query_parameters": dict(obj.query_parameters),
        "fragment": obj.fragment,
        "href": str.__str__(obj),
    }


class ReflexURLVar(StringVar[ReflexURL]):
    """Var type marker for ReflexURL.

    Exists only to anchor the type registration for ``ReflexURL``; actual
    instances returned by the Var system are always ``ReflexURLCastedVar``,
    which exposes URL components as typed properties.
    """


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class ReflexURLCastedVar(CachedVarOperation, ReflexURLVar):
    """Cast-to-ReflexURL operation whose default rendering reads ``href``.

    Constructed when ``guess_type`` / ``to(ReflexURLVar)`` is invoked on any
    Var typed as ReflexURL (e.g. ``State.router.url``). Its top-level JS
    expression is ``{original}?.["href"]`` so string-context usage produces
    the full URL; component access via the typed properties below reads the
    matching key on ``{original}`` instead.
    """

    _original: Var = dataclasses.field(
        default_factory=lambda: Var(_js_expr="null", _var_type=None),
    )
    _default_var_type: ClassVar[Any] = ReflexURL

    @cached_property_no_lock
    def _cached_var_name(self) -> str:
        """Render the URL as its ``href`` string in JS.

        Returns:
            The JS expression for the full URL string.
        """
        return f'{self._original!s}?.["href"]'

    def _component(self, name: str) -> Var:
        """Build an indexing operation for a key on the serialized URL object.

        The returned Var is untyped; each property wraps this in a
        ``.to(...)`` call to narrow it to the correct Var subclass.

        Args:
            name: The component key on the serialized URL object.

        Returns:
            A Var reading ``name`` from the URL object.
        """
        return ObjectItemOperation.create(
            self._original.to(ObjectVar, Mapping[str, Any]),
            name,
        )

    @property
    def scheme(self) -> StringVar:
        """The URL scheme (e.g. ``"https"``).

        Returns:
            StringVar accessing ``scheme`` on the serialized URL.
        """
        return self._component("scheme").to(str)

    @property
    def netloc(self) -> StringVar:
        """The network location, including host and optional port.

        Returns:
            StringVar accessing ``netloc`` on the serialized URL.
        """
        return self._component("netloc").to(str)

    @property
    def origin(self) -> StringVar:
        """The scheme and netloc joined (e.g. ``"https://example.com:3000"``).

        Returns:
            StringVar accessing ``origin`` on the serialized URL.
        """
        return self._component("origin").to(str)

    @property
    def path(self) -> StringVar:
        """The URL path as shown in the browser (no query or fragment).

        Returns:
            StringVar accessing ``path`` on the serialized URL.
        """
        return self._component("path").to(str)

    @property
    def query(self) -> StringVar:
        """The raw query string, without a leading ``?``.

        Returns:
            StringVar accessing ``query`` on the serialized URL.
        """
        return self._component("query").to(str)

    @property
    def query_parameters(self) -> ObjectVar[Mapping[str, str]]:
        """The parsed query string as a mapping.

        Returns:
            ObjectVar accessing ``query_parameters`` on the serialized URL.
        """
        return self._component("query_parameters").to(ObjectVar, Mapping[str, str])

    @property
    def fragment(self) -> StringVar:
        """The URL fragment, without a leading ``#``.

        Returns:
            StringVar accessing ``fragment`` on the serialized URL.
        """
        return self._component("fragment").to(str)

    @classmethod
    def create(
        cls,
        value: Var,
        _var_type: Any = None,
        _var_data: VarData | None = None,
    ) -> "ReflexURLCastedVar":
        """Create a ReflexURLCastedVar wrapping another Var.

        Args:
            value: The Var being cast to ReflexURL.
            _var_type: Optional override for the var type.
            _var_data: Additional VarData to merge in.

        Returns:
            The new ReflexURLCastedVar.
        """
        return cls(
            _js_expr="",
            _var_type=_var_type or ReflexURL,
            _var_data=_var_data,
            _original=value,
        )


# ReflexURLCastedVar intentionally uses the CachedVarOperation lineage rather
# than ToOperation so _js_expr can render as {original}?.["href"]. The registry
# entry still accepts it because .to()/guess_type() only call .create(...),
# which has a compatible signature.
_register_var_subclass_entry(
    VarSubclassEntry(ReflexURLVar, ReflexURLCastedVar, (ReflexURL,))  # pyright: ignore[reportArgumentType]
)


@dataclasses.dataclass(frozen=True)
class PageData:
    """An object containing page data."""

    host: str = ""  # repeated with self.headers.origin (remove or keep the duplicate?)
    path: str = ""
    raw_path: str = ""
    full_path: str = ""
    full_raw_path: str = ""
    params: dict = dataclasses.field(default_factory=dict)

    @classmethod
    def from_router_data(cls, router_data: dict) -> "PageData":
        """Create a PageData object from the given router_data.

        Args:
            router_data: the router_data dict.

        Returns:
            A PageData object initialized with the provided router_data.
        """
        host = router_data.get(constants.RouteVar.HEADERS, {}).get("origin", "")
        path = router_data.get(constants.RouteVar.PATH, "")
        # raw_path is the browser-visible URL path, so it includes the configured
        # frontend_path prefix. path remains the matched route pattern, which is
        # defined without the prefix.
        raw_path = get_config().prepend_frontend_path(
            router_data.get(constants.RouteVar.ORIGIN, "")
        )
        return cls(
            host=host,
            path=path,
            raw_path=raw_path,
            full_path=f"{host}{path}",
            full_raw_path=f"{host}{raw_path}",
            params=router_data.get(constants.RouteVar.QUERY, {}),
        )


@serializer(to=dict)
def _serialize_page_data(obj: PageData) -> dict:
    return {key.name: getattr(obj, key.name) for key in dataclasses.fields(obj)}


def _url_from_router_data(router_data: dict) -> ReflexURL:
    """Build the browser URL for the page described by a router_data dict.

    Args:
        router_data: the router_data dict.

    Returns:
        The parsed browser URL (origin header + prefixed path).
    """
    return ReflexURL(
        router_data.get(constants.RouteVar.HEADERS, {}).get("origin", "")
        + get_config().prepend_frontend_path(
            router_data.get(constants.RouteVar.ORIGIN, "")
        )
    )


# The parsed empty URL, shared as every URLData default: it is immutable, so
# one instance can back every state that has not navigated yet.
_EMPTY_URL: Final = ReflexURL("")


@dataclasses.dataclass(frozen=True)
class URLData:
    """The parsed components of the current page URL.

    Storage form of ``RouterData.url`` in the state: unlike ``ReflexURL`` (a
    ``str`` subclass, which ``json.dumps`` would serialize as a bare string),
    a dataclass goes through the registered serializer, so the frontend
    receives the parsed component dict.
    """

    # Read off the empty URL so `URLData()` is exactly
    # `URLData.from_url(ReflexURL(""))` -- note `ReflexURL("").origin` is "://".
    scheme: str = _EMPTY_URL.scheme
    netloc: str = _EMPTY_URL.netloc
    origin: str = _EMPTY_URL.origin
    path: str = _EMPTY_URL.path
    query: str = _EMPTY_URL.query
    query_parameters: Mapping[str, str] = _EMPTY_URL.query_parameters
    fragment: str = _EMPTY_URL.fragment
    # Annotated str so the frontend var for this field renders the raw href
    # string, but always holds a ReflexURL at runtime so the backend keeps
    # parsed-component access without re-splitting the URL.
    href: str = _EMPTY_URL

    @classmethod
    def from_url(cls, url: ReflexURL) -> "URLData":
        """Create a URLData object from an already-parsed ReflexURL.

        Args:
            url: the parsed URL.

        Returns:
            A URLData object mirroring the URL's components.
        """
        return cls(
            scheme=url.scheme,
            netloc=url.netloc,
            origin=url.origin,
            path=url.path,
            query=url.query,
            query_parameters=url.query_parameters,
            fragment=url.fragment,
            href=url,
        )

    @classmethod
    def from_router_data(cls, router_data: dict) -> "URLData":
        """Create a URLData object from the given router_data.

        Args:
            router_data: the router_data dict.

        Returns:
            A URLData object for the page described by the router_data.
        """
        return cls.from_url(_url_from_router_data(router_data))

    def __reduce__(self) -> tuple[Callable[[str], "URLData"], tuple[str]]:
        """Persist only the href, deriving the components again on the way back.

        Every other field is a parsed piece of ``href``, so storing them too
        writes the URL into the state store eight times over. This is the
        storage form of a router var, so it is pickled on every state write.

        Returns:
            The callable and argument that rebuild this URLData.
        """
        return (_url_data_from_href, (str.__str__(self.href),))


def _url_data_from_href(href: str) -> URLData:
    """Rebuild a URLData from the raw href alone.

    Args:
        href: the full URL string.

    Returns:
        A URLData with every component re-derived from the URL.
    """
    return URLData.from_url(ReflexURL(href))


@serializer(to=dict)
def _serialize_url_data(obj: URLData) -> dict:
    return {key.name: getattr(obj, key.name) for key in dataclasses.fields(obj)}


@dataclasses.dataclass(frozen=True)
class SessionData:
    """An object containing session data."""

    client_token: str = ""
    client_ip: str = ""
    session_id: str = ""
    # Reported by the browser, so it holds whatever the client sent; it is only
    # ever this connection's own, so use it to answer this client, never to
    # decide what other sessions see.
    backend_url: str = ""

    @classmethod
    def from_router_data(cls, router_data: dict) -> "SessionData":
        """Create a SessionData object from the given router_data.

        Args:
            router_data: the router_data dict.

        Returns:
            A SessionData object initialized with the provided router_data.
        """
        return cls(
            client_token=router_data.get(constants.RouteVar.CLIENT_TOKEN, ""),
            client_ip=router_data.get(constants.RouteVar.CLIENT_IP, ""),
            session_id=router_data.get(constants.RouteVar.SESSION_ID, ""),
            backend_url=router_data.get(constants.RouteVar.BACKEND_URL, ""),
        )


@serializer(to=dict)
def _serialize_session_data(obj: SessionData) -> dict:
    return {key.name: getattr(obj, key.name) for key in dataclasses.fields(obj)}


@dataclasses.dataclass(frozen=True)
class RouterData:
    """An object containing RouterData."""

    session: SessionData = dataclasses.field(default_factory=SessionData)
    headers: HeaderData = dataclasses.field(default_factory=HeaderData)
    _page: PageData = dataclasses.field(default_factory=PageData)
    url: ReflexURL = dataclasses.field(default=ReflexURL(""))
    route_id: str = ""

    @property
    def page(self) -> PageData:
        """The page data.

        Returns:
            The PageData object.
        """
        console.deprecate(
            feature_name="RouterData.page",
            reason="Use RouterData.url instead",
            deprecation_version="0.8.1",
            removal_version="1.0",
        )
        return self._page

    @classmethod
    def from_router_data(cls, router_data: dict) -> "RouterData":
        """Create a RouterData object from the given router_data.

        Args:
            router_data: the router_data dict.

        Returns:
            A RouterData object initialized with the provided router_data.
        """
        return cls(
            session=SessionData.from_router_data(router_data),
            headers=HeaderData.from_router_data(router_data),
            _page=PageData.from_router_data(router_data),
            url=_url_from_router_data(router_data),
            route_id=router_data.get(constants.RouteVar.PATH, ""),
        )


# Keys of the serialized RouterData: the object shape the frontend receives.
# `serialize_router_data` emits it, and `RouterDataVar` composes the same shape
# when the whole router is rendered, so the two must not drift apart.
SESSION_KEY: Final = "session"
HEADERS_KEY: Final = "headers"
PAGE_KEY: Final = "page"
URL_KEY: Final = "url"
ROUTE_ID_KEY: Final = "route_id"


@serializer(to=dict)
def serialize_router_data(obj: RouterData) -> dict:
    """Serialize a RouterData object to a dict.

    Args:
        obj: the RouterData object.

    Returns:
        A dict representation of the RouterData object.
    """
    return {
        SESSION_KEY: obj.session,
        HEADERS_KEY: obj.headers,
        PAGE_KEY: obj._page,
        # ReflexURL is a str subclass, so json.dumps handles it natively and
        # never invokes the `default=serialize` hook. Call the URL serializer
        # eagerly here so the frontend receives the parsed component dict
        # instead of just the raw URL string.
        URL_KEY: _serialize_reflex_url(obj.url),
        ROUTE_ID_KEY: obj.route_id,
    }


def _null_var() -> Var:
    """Placeholder default for RouterDataVar component fields.

    Returns:
        A null Var.
    """
    return Var(_js_expr="null", _var_type=None)


@dataclasses.dataclass(
    eq=False,
    frozen=True,
    slots=True,
)
class RouterDataVar(CachedVarOperation, ObjectVar[RouterData]):
    """Switchboard Var for ``State.router``.

    Router data is stored in separate per-field base vars on the root state
    (session, headers, page, url, route_id) so that unchanged
    connection-scoped data is not re-sent in the delta on every navigation.
    This var stitches them back together: each attribute resolves directly to
    the underlying per-field base var, and rendering the var itself produces
    an object literal matching the pre-split serialized router shape.
    """

    _url_var: Var = dataclasses.field(default_factory=_null_var)
    _page_var: Var = dataclasses.field(default_factory=_null_var)
    _session_var: Var = dataclasses.field(default_factory=_null_var)
    _headers_var: Var = dataclasses.field(default_factory=_null_var)
    _route_id_var: Var = dataclasses.field(default_factory=_null_var)
    _default_var_type: ClassVar[Any] = RouterData

    @cached_property_no_lock
    def _cached_var_name(self) -> str:
        """Render the router as an object literal over the per-field vars.

        Returns:
            The JS expression for the assembled router object.
        """
        return (
            "({ "
            + ", ".join(f'"{key}": {var!s}' for key, var in self._wire_fields().items())
            + " })"
        )

    def _wire_fields(self) -> dict[str, Var]:
        """Map each serialized RouterData key to the var backing it.

        Returns:
            The keys of the serialized router shape, in order, to their vars.
        """
        return {
            SESSION_KEY: self._session_var,
            HEADERS_KEY: self._headers_var,
            PAGE_KEY: self._page_var,
            URL_KEY: self._url_var,
            ROUTE_ID_KEY: self._route_id_var,
        }

    @property
    def session(self) -> ObjectVar[SessionData]:
        """The per-connection session data.

        Returns:
            ObjectVar for the ``rx_router_session`` base var.
        """
        return self._session_var.to(ObjectVar, SessionData)

    @property
    def headers(self) -> _HeaderDataVar:
        """The headers of the websocket connection request.

        Returns:
            Header Var for the ``rx_router_headers`` base var.
        """
        return cast(_HeaderDataVar, self._headers_var.to(_HeaderDataVar, HeaderData))

    @property
    def page(self) -> ObjectVar[PageData]:
        """The page data for the current page (deprecated, use ``url``).

        Returns:
            ObjectVar for the ``rx_router_page`` base var.
        """
        return self._page_var.to(ObjectVar, PageData)

    # RouterData exposes the page data under both `page` and `_page`.
    _page = page

    @property
    def url(self) -> ReflexURLCastedVar:
        """The parsed URL of the current page.

        Returns:
            ReflexURLCastedVar over the ``rx_router_url`` base var.
        """
        return ReflexURLCastedVar.create(self._url_var)

    @property
    def route_id(self) -> StringVar:
        """The route pattern that matched the current page.

        Returns:
            StringVar for the ``rx_router_route_id`` base var.
        """
        return self._route_id_var.to(str)

    @classmethod
    def create(
        cls,
        *,
        session: Var,
        headers: Var,
        page: Var,
        url: Var,
        route_id: Var,
        _var_data: VarData | None = None,
    ) -> "RouterDataVar":
        """Create a RouterDataVar over the per-field router base vars.

        Args:
            session: The ``rx_router_session`` base var.
            headers: The ``rx_router_headers`` base var.
            page: The ``rx_router_page`` base var.
            url: The ``rx_router_url`` base var.
            route_id: The ``rx_router_route_id`` base var.
            _var_data: Additional VarData to merge in.

        Returns:
            The new RouterDataVar.
        """
        return cls(
            _js_expr="",
            _var_type=RouterData,
            _var_data=_var_data,
            _url_var=url,
            _page_var=page,
            _session_var=session,
            _headers_var=headers,
            _route_id_var=route_id,
        )
