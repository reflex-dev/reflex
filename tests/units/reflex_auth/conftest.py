"""Shared fixtures for the secure-by-default auth tests.

These cover the new ``AuthPlugin`` layer (``reflex_auth.field/var/event/page``, the
``AuthUserState`` accessors, the gate, and the compile-time sweep). They are intentionally
independent of the live-IdP machinery exercised by ``test_oidc_state.py`` — the
identity is set up in a real per-token state tree (``authed_state`` /
``mock_event_context`` + ``set_event_auth_user``), exactly the path production
resolves, so no network/JWKS is needed.
"""

from __future__ import annotations

import contextlib
import dataclasses
import importlib
from collections.abc import AsyncGenerator, Generator, Iterator
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import AsyncMock, Mock

import pytest
import pytest_asyncio
from reflex_auth.app import App
from reflex_base.event.context import EventContext
from reflex_base.registry import RegistrationContext
from reflex_base.session import SessionToken, SessionTokenManager

from reflex.istate.manager.memory import StateManagerMemory
from reflex.istate.manager.token import BaseStateToken
from reflex.state import State

if TYPE_CHECKING:
    from reflex_auth.oidc.types import OIDCUserInfo

ISSUER = "https://test-issuer.example.com"
CLIENT_ID = "test-client-id"


_TEST_TOKEN = "test-token"

_RootTracking = tuple[dict[str, set[tuple[str, str]]], set[str], set[str]]


def _root_tracking() -> _RootTracking:
    """Get the dependency tracking that ``rx.State`` holds on its class.

    Returns:
        The var dependencies, the potentially dirty states and the always
        dirty substates.
    """
    return (
        State._var_dependencies,
        State._potentially_dirty_states,
        State._always_dirty_substates,
    )


def _set_root_tracking(tracking: _RootTracking) -> None:
    """Replace the dependency tracking that ``rx.State`` holds on its class.

    Args:
        tracking: The var dependencies, the potentially dirty states and the
            always dirty substates.
    """
    (
        State._var_dependencies,
        State._potentially_dirty_states,
        State._always_dirty_substates,
    ) = tracking


def _copy_tracking(tracking: _RootTracking) -> _RootTracking:
    """Copy dependency tracking, so that changes to the copy stay in it.

    Args:
        tracking: The tracking to copy.

    Returns:
        The copy.
    """
    var_dependencies, potentially_dirty, always_dirty = tracking
    return (
        {var: set(deps) for var, deps in var_dependencies.items()},
        set(potentially_dirty),
        set(always_dirty),
    )


# The auth test modules define their states in this context, a fork of the one
# that every unit test shares. In the shared one, a test elsewhere that renders
# or compiles every registered state would find the auth states among them.
_auth_context = RegistrationContext.ensure_context().fork()
# The dependency tracking of ``rx.State`` with the auth states in it. An auth
# state reads the router, which records it on the ``rx.State`` class as a state
# to refresh when the router changes; a state tree built without the auth state
# would then fail to look it up, so the record is kept here instead.
_auth_tracking: list[_RootTracking] = [_copy_tracking(_root_tracking())]


@contextlib.contextmanager
def _defining_auth_states() -> Iterator[None]:
    """Attach the auth context, and its tracking, while auth states are defined.

    Yields:
        None, while a state that is defined joins the auth context.
    """
    shared_tracking = _root_tracking()
    _set_root_tracking(_auth_tracking[0])
    try:
        with _auth_context:
            yield
    finally:
        _auth_tracking[0] = _root_tracking()
        _set_root_tracking(shared_tracking)


# reflex_auth imports the modules that define its states only when they are
# needed. A first import inside a test would register the states in that test's
# fork alone, and the tests after it would find the module already imported.
with _defining_auth_states():
    for _module in (
        "reflex_auth.oidc.databricks",
        "reflex_auth.oidc.snowflake",
        "reflex_auth.oidc.state",
        "reflex_auth.page_guard",
        "reflex_auth.replay",
        "reflex_auth.routes",
        "reflex_auth.user_state",
    ):
        importlib.import_module(_module)


@pytest.hookimpl(wrapper=True)
def pytest_make_collect_report() -> Generator[None, Any, Any]:
    """Import each auth test module with the auth context attached.

    Returns:
        The collection report.

    Yields:
        To the collection of one file or directory below this one.
    """
    with _defining_auth_states():
        return (yield)


@pytest.fixture(autouse=True)
def auth_registration_context() -> Iterator[RegistrationContext]:
    """Attach a fork of the auth context for the length of one test.

    The states, pages and dependency records that the test adds are forgotten
    with it.

    Yields:
        The test's own registration context.
    """
    shared_tracking = _root_tracking()
    _set_root_tracking(_copy_tracking(_auth_tracking[0]))
    with _auth_context.fork() as context:
        yield context
    _set_root_tracking(shared_tracking)


@pytest.fixture
def auth_states_only(auth_registration_context: RegistrationContext) -> None:
    """Drop the states of the other unit test modules from this test's state tree.

    The auth context starts as a fork of the one that the unit tests share, so
    it holds the states of the modules collected before these, and some of
    those cannot be rendered outside their own tests. A test that renders the
    whole tree asks for this.

    Args:
        auth_registration_context: The test's own registration context.
    """
    substates = auth_registration_context.get_substates(State)
    substates -= {
        substate
        for substate in substates
        if substate.__module__.startswith("tests.")
        and not substate.__module__.startswith("tests.units.reflex_auth.")
    }


@dataclasses.dataclass(frozen=True)
class BrowserTab:
    """A browser tab: its client token and the session its cookie carries."""

    #: The tab's client token, bound to ``session``.
    token: str
    #: The ``SessionToken`` that owns ``token``.
    session: SessionToken

    @contextlib.contextmanager
    def request(self, app: Any) -> Iterator[None]:
        """Run the block as an HTTP request that this tab sends.

        Reflex's session middleware scopes a request to the app's root
        ``EventContext`` with the session that the request's cookie decodes
        to, so the request reaches this tab's state and no other.

        Args:
            app: The app serving the request.

        Yields:
            None, while the request's context is set.
        """
        with app.set_contexts():
            try:
                root = EventContext.get()
            except LookupError:
                # No event processor: a bare context over the app's state.
                root = EventContext(
                    token="", state_manager=app.state_manager, enqueue_impl=AsyncMock()
                )
            with dataclasses.replace(root, token="", session_token=self.session):
                yield


@pytest.fixture
def browser_tab() -> BrowserTab:
    """A browser tab with a new session and a client token that the session owns."""
    manager = SessionTokenManager("auth_test_app")
    session = manager.create()
    return BrowserTab(manager.create_client_token(session), session)


async def _stamp_auth_user(
    root: Any,
    *,
    userinfo: OIDCUserInfo | None,
    provider_name: str,
) -> Any:
    """Load the ``AuthUserState`` off ``root`` and record the given identity.

    The shared core of ``authed_state`` / ``set_event_auth_user``: it pokes the
    backend vars login persists, so EventContext- and tree-resolved readers see
    the user — the real per-token resolution path, not an injected ContextVar.

    Args:
        root: The root state of a per-token tree.
        userinfo: The claims to record (empty/anonymous when ``None``).
        provider_name: The provider that authenticated the user.

    Returns:
        The populated ``AuthUserState``.
    """
    from reflex_auth.user_state import AuthUserState

    auth_user = await root.get_state(AuthUserState)
    auth_user._userinfo = userinfo or {}  # type: ignore[assignment]
    auth_user._provider_name = provider_name
    return auth_user


@pytest_asyncio.fixture
async def mock_event_context() -> AsyncGenerator[EventContext]:
    """A real ``EventContext`` backed by an in-memory state manager.

    Forks a root context with a fixed token and sets it as the current
    ``EventContext`` ContextVar for the test, exactly as the Reflex unit-test
    conftest does. This makes ``state.get_state(SomeSiblingState)`` work in
    unit tests without any patching.
    """
    import reflex as rx

    state_manager = StateManagerMemory()
    root = EventContext(
        token="",
        # Trusted server work, so forks for a plain test token pass Reflex's
        # session check.
        session_token=SessionToken.SYSTEM,
        state_manager=state_manager,
        enqueue_impl=AsyncMock(),
        emit_delta_impl=AsyncMock(),
        emit_event_impl=AsyncMock(),
    )
    # Import all auth states before creating the tree so they are
    # registered as substates of rx.State (they use lazy imports elsewhere).
    import reflex_auth.user_state  # noqa: F401

    # Pre-load the full state tree so get_state can find sibling substates.
    await state_manager.get_state(BaseStateToken(ident=_TEST_TOKEN, cls=rx.State))
    with root.fork(token=_TEST_TOKEN) as ctx:
        yield ctx
    await state_manager.close()


@pytest.fixture
def authed_state():
    """Factory building a state instance in a real per-token tree.

    The returned async callable takes a state class (plus optional ``userinfo`` /
    ``provider_name``), builds a fresh in-memory tree whose ``AuthUserState``
    carries those claims, and returns the requested substate instance. The delta
    filter resolves identity from this tree (the token it belongs to), so tests
    exercise the real resolution path rather than an injected ContextVar.
    """
    import reflex as rx

    async def _make(
        state_cls: type,
        *,
        userinfo: OIDCUserInfo | None = None,
        provider_name: str = "",
    ) -> Any:
        state_manager = StateManagerMemory()
        root = await state_manager.get_state(BaseStateToken(ident="t", cls=rx.State))
        await _stamp_auth_user(root, userinfo=userinfo, provider_name=provider_name)
        inst = await root.get_state(state_cls)
        await state_manager.close()
        return inst

    return _make


@pytest.fixture
async def auth_tree():
    """Factory building per-token state trees, closed on teardown.

    The returned async callable takes optional ``userinfo`` / ``provider_name``,
    builds a fresh in-memory tree whose ``AuthUserState`` carries that identity
    (via ``_stamp_auth_user``, the same path ``authed_state`` uses), and returns
    a ``(root, auth_user)`` pair. Unlike ``authed_state`` the manager stays open
    for the duration of the test, so callers can keep driving the live tree.
    """
    import reflex as rx

    state_managers: list[StateManagerMemory] = []

    async def _make(
        userinfo: OIDCUserInfo | None = None, provider_name: str = ""
    ) -> tuple[Any, Any]:
        state_manager = StateManagerMemory()
        state_managers.append(state_manager)
        root = await state_manager.get_state(BaseStateToken(ident="t", cls=rx.State))
        auth_user = await _stamp_auth_user(
            root, userinfo=userinfo, provider_name=provider_name
        )
        return root, auth_user

    yield _make
    for state_manager in state_managers:
        await state_manager.close()


@pytest.fixture
def event_for():
    """Factory building an ``Event`` targeting ``state_cls.handler_name``."""
    from reflex.event import Event

    def _make(state_cls: type, handler_name: str, payload: dict | None = None) -> Event:
        return Event(
            name=f"{state_cls.get_full_name()}.{handler_name}", payload=payload or {}
        )

    return _make


@pytest.fixture(autouse=True)
def _auth_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide the OIDC client id and issuer in these tests."""
    monkeypatch.setenv("OIDC_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("OIDC_ISSUER_URI", ISSUER)


TEST_SECRET_KEY = "test-secret-key-" + "0" * 32


@pytest.fixture(autouse=True)
def signing_key(monkeypatch: pytest.MonkeyPatch):
    """Sign access tokens with a fixed ``REFLEX_SECRET_KEY`` in every test.

    Yields:
        The key.
    """
    from reflex_auth.oidc.token_signing import reset_signing_keys

    monkeypatch.setenv("REFLEX_SECRET_KEY", TEST_SECRET_KEY)
    reset_signing_keys()
    yield TEST_SECRET_KEY
    reset_signing_keys()


@pytest.fixture
def stub_call_event_from_computed_var(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """Stub ``call_event_from_computed_var`` so it does not require a running app."""
    stub = AsyncMock(return_value=None)
    monkeypatch.setattr(
        "reflex_auth.oidc.state.call_event_from_computed_var",
        stub,
    )
    return stub


@pytest.fixture
def stub_chain_event_out_of_band(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """Stub ``chain_event_out_of_band`` so it does not require a running app."""
    stub = AsyncMock(return_value=None)
    monkeypatch.setattr(
        "reflex_auth.oidc.state.chain_event_out_of_band",
        stub,
    )
    return stub


@pytest.fixture
def stub_app_runtime(
    monkeypatch: pytest.MonkeyPatch,
    stub_call_event_from_computed_var: AsyncMock,
    stub_chain_event_out_of_band: AsyncMock,
) -> None:
    """Stub cookie-sync + event chaining so provider states work without an app.

    Request this in any test that instantiates an ``OIDCAuthState`` subclass.
    """
    from reflex_auth.cookie import HTTPCookie

    monkeypatch.setattr(
        HTTPCookie, "ensure_handlers_registered", classmethod(lambda cls: None)
    )


@pytest.fixture
def sample_userinfo() -> OIDCUserInfo:
    """A representative OIDC userinfo (member of the ``moderators`` group)."""
    return cast(
        "OIDCUserInfo",
        {
            "sub": "user-1",
            "name": "Ada Lovelace",
            "email": "ada@example.com",
            "picture": "https://example.com/ada.png",
            "groups": ["moderators"],
        },
    )


@pytest.fixture
def resolving_state(sample_userinfo: OIDCUserInfo) -> Mock:
    """A root state whose first provider resolves to ``sample_userinfo``.

    Mirrors the per-event resolution path: ``resolve_userinfo`` ``get_state``s the
    provider off this mock and awaits its ``userinfo``.
    """

    async def _userinfo():  # noqa: RUF029
        return sample_userinfo

    provider_instance = Mock()
    provider_instance.userinfo = _userinfo()
    state = Mock()
    state.get_state = AsyncMock(return_value=provider_instance)
    return state


@pytest.fixture
def provider_state(make_provider):
    """An instance of the default generic provider."""
    return make_provider()


@pytest.fixture
def make_provider(stub_app_runtime: None):
    """Factory creating fresh generic-provider instances.

    Use it to read registration-time effects (e.g. ``_set_extra_scopes`` updates
    the provider's default scopes, which only newly-created instances reflect).
    """
    from reflex_auth.oidc.state import GenericOIDCAuthState

    def _make():
        return GenericOIDCAuthState()

    return _make


@pytest.fixture
def set_event_auth_user():
    """Factory populating the ``AuthUserState`` for an ``EventContext``'s token.

    Returns an async callable ``(ctx, *, userinfo=None, provider_name="")`` that
    loads the ``AuthUserState`` for ``ctx``'s token and stores the given claims,
    so EventContext-resolved readers (``AuthUserState.current`` / ``is_protected`` / the
    gate) see that user — the real per-event resolution path, not an injected
    ContextVar. Returns the populated ``AuthUserState``.
    """
    import reflex as rx

    async def _set(
        ctx: EventContext,
        *,
        userinfo: OIDCUserInfo | None = None,
        provider_name: str = "",
    ) -> Any:
        root = await ctx.state_manager.get_state(
            BaseStateToken(ident=ctx.token, cls=rx.State)
        )
        return await _stamp_auth_user(
            root, userinfo=userinfo, provider_name=provider_name
        )

    return _set


@pytest.fixture(autouse=True)
def _reset_plugin():
    """Restore the active plugin binding between tests.

    Replaces the four individual ``_reset_login_endpoint`` /
    ``_reset_forbidden_endpoint`` / ``_reset_auth_providers`` /
    ``_reset_default_auth`` fixtures: a single plugin reference covers all four
    values, so one save/restore keeps tests isolated.
    """
    from reflex_auth import enforcement

    saved = enforcement._active_plugin
    yield
    enforcement._active_plugin = saved


def _fake_auth_plugin_configured(monkeypatch) -> None:
    """Answer the ``AuthPlugin`` presence check with ``True`` for one test.

    The provider's plugin-dependent helpers are wrapped in
    ``@requires_plugin(AuthPlugin)``, which reads the configured plugins off
    ``rx.Config``. A unit test has no such config, so those helpers would
    short-circuit; this is the seam ``requires_plugin`` documents, patched so
    only the ``AuthPlugin`` reads as configured — every other plugin keeps its
    real answer.

    Args:
        monkeypatch: The requesting fixture's ``monkeypatch``, which scopes the
            patch to that test.
    """
    from reflex_auth import _guards as guards
    from reflex_auth.plugin import AuthPlugin

    configured = guards.has_plugin

    def _has_plugin(plugin_type: type) -> bool:
        return plugin_type is AuthPlugin or configured(plugin_type)

    monkeypatch.setattr(guards, "has_plugin", _has_plugin)


@pytest.fixture
def stub_has_auth_plugin(monkeypatch):
    """Fake an app that has an ``AuthPlugin`` configured."""
    _fake_auth_plugin_configured(monkeypatch)


@pytest.fixture
def bind_plugin(monkeypatch):
    """Bind a stub plugin with specified auth config for a single test.

    Usage: ``bind_plugin(auth=False)`` / ``bind_plugin(login_endpoint="/signin")``.
    The ``_reset_plugin`` autouse fixture restores the prior binding after the test.

    Binding also fakes the ``@requires_plugin(AuthPlugin)`` presence check (see
    ``stub_has_auth_plugin``): a bound plugin is exactly the configuration that
    check reports at runtime, so the provider's auth/audit paths must not
    short-circuit here.
    """
    from unittest.mock import Mock

    from reflex_auth.enforcement import _default_providers, bind_auth_plugin

    def _bind(
        *,
        auth: Any = True,
        login_endpoint: str = "/login",
        logout_endpoint: str = "/logout",
        auth_callback_endpoint: str = "/callback",
        forbidden_endpoint: str = "/forbidden",
        auth_providers: list[Any] | None = None,
        extra_scopes: tuple = (),
        audit: Any = None,
    ) -> Mock:
        plugin = Mock()
        plugin.auth = auth
        plugin.login_endpoint = login_endpoint
        plugin.logout_endpoint = logout_endpoint
        plugin.auth_callback_endpoint = auth_callback_endpoint
        plugin.forbidden_endpoint = forbidden_endpoint
        plugin.auth_providers = list(auth_providers or _default_providers())
        plugin.extra_scopes = list(extra_scopes)
        # Explicitly None by default: a bare Mock attribute is truthy/callable
        # and would read as a configured audit hook.
        plugin.audit_hook = audit
        bind_auth_plugin(plugin)
        _fake_auth_plugin_configured(monkeypatch)
        return plugin

    return _bind


@pytest.fixture(autouse=True)
def _reset_protection():
    """Isolate recorded field/var protection between tests.

    The sweep records protection in a module-level map and may wrap ``get_delta``
    on app states; clearing the map keeps any leftover wrapper inert (it leaves
    un-recorded states untouched).
    """
    from reflex_auth import enforcement

    enforcement._PROTECTION.clear()
    yield
    enforcement._PROTECTION.clear()


@pytest.fixture(autouse=True)
def _restore_generic_scopes():
    """Restore the generic provider's default scopes after each test.

    ``_set_extra_scopes`` mutates the class-level backend-var default; snapshot
    and restore it so scope tests don't leak into one another.
    """
    from reflex_auth.oidc.state import GenericOIDCAuthState

    field = GenericOIDCAuthState.get_fields()["_requested_scopes"]
    default, default_factory = field.default, field.default_factory
    yield
    field.default, field.default_factory = default, default_factory


@pytest.fixture(autouse=True)
def _reset_provider_routing():
    """Undo class-level routing wiring done by ``AuthPlugin.register_route``.

    ``register_route`` points each provider's redirect-URI path at the friendly
    callback and marks its endpoints registered; restore both on every provider
    the package ships so tests stay independent.
    """
    from reflex_auth.oidc.databricks import DatabricksAuthState
    from reflex_auth.oidc.snowflake import SnowflakeAuthState
    from reflex_auth.oidc.state import GenericOIDCAuthState

    names = ("_auth_callback_route", "_has_registered_endpoints")
    saved = {
        provider: {name: provider.__dict__.get(name) for name in names}
        for provider in (GenericOIDCAuthState, DatabricksAuthState, SnowflakeAuthState)
    }
    yield
    for provider, attrs in saved.items():
        for name, value in attrs.items():
            if value is None:
                if name in provider.__dict__:
                    delattr(provider, name)
            else:
                setattr(provider, name, value)


@pytest.fixture
def audit_recorder(bind_plugin):
    """Factory binding a recording audit hook and returning its event list.

    Usage: ``events = audit_recorder()`` (optionally with ``bind_plugin``
    kwargs, e.g. ``audit_recorder(auth=my_check)``). Each emission appends an
    ``(action, outcome, context)`` triple to the returned list.
    """

    def _bind(**bind_kwargs: Any) -> list:
        events: list = []

        def _hook(action: Any, outcome: Any, context: Any) -> None:
            events.append((action, outcome, context))

        bind_plugin(audit=_hook, **bind_kwargs)
        return events

    return _bind


@pytest.fixture
def auth_plugin():
    """An ``AuthPlugin`` with default configuration."""
    from reflex_auth.plugin import AuthPlugin

    return AuthPlugin()


@pytest.fixture
def redirect_path():
    """Helper extracting the redirect target from a gate/guard result.

    Accepts a ``StateUpdate`` (the gate's blocking update), an event spec (a
    guard/handler return value), or ``None``; returns the redirect path or
    ``None`` when the result contains no redirect.
    """
    from reflex.event import Event
    from reflex.state import StateUpdate

    def _redirect_path(result: Any) -> str | None:
        if result is None:
            return None
        events = (
            result.events
            if isinstance(result, StateUpdate)
            else Event.from_event_type(result)
        )
        for event in events:
            if event.name == "_redirect":
                return event.payload.get("path")
        return None

    return _redirect_path


@pytest.fixture
def configure_plugins():
    """Factory making a config with the given plugins the active one."""
    import reflex as rx

    def _configure_plugins(*plugins: Any) -> None:
        RegistrationContext.ensure_context()._set_config(
            rx.Config(app_name="auth_test_app", plugins=list(plugins))
        )

    return _configure_plugins


@pytest.fixture
def make_app(configure_plugins):
    """Factory constructing an ``App`` with or without an ``AuthPlugin``.

    The plugins' routes are registered as the first compile registers them,
    unless ``register_plugin_routes`` is False.
    """
    from reflex_auth.plugin import AuthPlugin

    def _make_app(
        *,
        with_auth_plugin: bool,
        plugin: AuthPlugin | None = None,
        register_plugin_routes: bool = True,
    ) -> App:
        if plugin is not None:
            plugins = [plugin]
        else:
            plugins = [AuthPlugin()] if with_auth_plugin else []
        configure_plugins(*plugins)
        app = App()
        if register_plugin_routes:
            app._register_plugin_pages(app._lifecycle_plugins())
        return app

    return _make_app


@pytest.fixture
def mock_app() -> Any:
    """A ``Mock(spec=App)`` for route-registration assertions.

    Records the pages and middleware a plugin hook adds.
    """
    app = Mock(spec=App)
    app._unevaluated_pages = {}
    app._load_events = {}
    app.add_page = Mock()
    app.add_middleware = Mock()
    return app
