"""Unit tests for the ``AuthPlugin`` configuration and wiring.

The constructor stores configuration, ``register_route`` adds the friendly
``/login`` / ``/logout`` / ``/callback`` / ``/forbidden`` routes, and
``pre_compile`` / ``post_compile`` wire the registries, scope forwarding,
protection sweep, and the per-event ``AuthMiddleware`` gate.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest
import reflex_auth
from reflex_auth.app import App
from reflex_auth.enforcement import get_auth_providers, get_default_auth, is_protected
from reflex_auth.oidc.state import GenericOIDCAuthState, OIDCAuthState
from reflex_auth.plugin import AuthPlugin

import reflex as rx
from reflex.plugins.base import Plugin


def register_routes(plugin: AuthPlugin, app, app_type: type[rx.App] = App) -> None:
    """Run the plugin's ``register_route`` hook, adding its pages to ``app``.

    Args:
        plugin: The plugin whose routes to register.
        app: The app (or mock) whose ``add_page`` receives the pages.
        app_type: The app class the hook is told is being compiled.
    """
    plugin.register_route(
        app_type=app_type, add_page=app.add_page, has_app_page=lambda route: False
    )


def test_auth_plugin_is_a_reflex_plugin() -> None:
    """``AuthPlugin`` registers as a reflex ``Plugin`` subclass."""
    assert issubclass(AuthPlugin, Plugin)


def test_default_auth_providers_is_generic_oidc(auth_plugin: AuthPlugin) -> None:
    """With no providers given, the default is ``[GenericOIDCAuthState]``."""
    assert auth_plugin.auth_providers == [GenericOIDCAuthState]


def test_default_extra_scopes_is_empty_list(auth_plugin: AuthPlugin) -> None:
    """``extra_scopes`` defaults to an empty list."""
    assert auth_plugin.extra_scopes == []


def test_default_auth_is_true(auth_plugin: AuthPlugin) -> None:
    """The secure-by-default ``auth`` value defaults to ``True`` (back-compat)."""
    assert auth_plugin.auth is True


def test_custom_auth_value_is_stored() -> None:
    """A custom ``auth`` default (bool or callable) is preserved on the plugin."""

    def check(ctx: object) -> bool:
        return True

    assert AuthPlugin(auth=False).auth is False
    assert AuthPlugin(auth=check).auth is check


@pytest.mark.parametrize(
    ("attr", "expected"),
    [
        ("login_endpoint", "/login"),
        ("logout_endpoint", "/logout"),
        ("auth_callback_endpoint", "/callback"),
        ("forbidden_endpoint", "/forbidden"),
    ],
)
def test_default_endpoints(auth_plugin: AuthPlugin, attr: str, expected: str) -> None:
    """The friendly endpoints default to the standard auth routes."""
    assert getattr(auth_plugin, attr) == expected


def test_custom_config_is_stored() -> None:
    """Custom configuration is preserved verbatim on the plugin instance."""
    plugin = AuthPlugin(
        auth_providers=[GenericOIDCAuthState],
        extra_scopes=["groups"],
        login_endpoint="/signin",
        logout_endpoint="/signout",
        auth_callback_endpoint="/oauth/callback",
        forbidden_endpoint="/access-denied",
    )

    assert plugin.auth_providers == [GenericOIDCAuthState]
    assert plugin.extra_scopes == ["groups"]
    assert plugin.login_endpoint == "/signin"
    assert plugin.logout_endpoint == "/signout"
    assert plugin.auth_callback_endpoint == "/oauth/callback"
    assert plugin.forbidden_endpoint == "/access-denied"


def test_auth_providers_accepts_import_path_strings() -> None:
    """Providers may be given as ``module.ClassName`` strings, resolved lazily.

    Provider classes transitively import modules that call ``get_config()`` at
    import time, so importing them inside ``rxconfig.py`` deadlocks the config
    load; strings let rxconfig stay import-free.
    """
    plugin = AuthPlugin(auth_providers=["reflex_auth.oidc.state.GenericOIDCAuthState"])

    assert plugin.auth_providers == [GenericOIDCAuthState]


def test_auth_providers_mixes_classes_and_strings() -> None:
    """Class and string entries may be mixed; order is preserved."""

    class MixedOIDCProvider(GenericOIDCAuthState):
        __provider__ = "mixed_test"

    plugin = AuthPlugin(
        auth_providers=[
            MixedOIDCProvider,
            "reflex_auth.oidc.state.GenericOIDCAuthState",
        ]
    )

    assert plugin.auth_providers == [MixedOIDCProvider, GenericOIDCAuthState]


def test_extra_scopes_is_copied_not_aliased() -> None:
    """``extra_scopes`` is stored as an independent list, not the passed object."""
    scopes = ["groups"]
    plugin = AuthPlugin(extra_scopes=scopes)
    scopes.append("offline_access")

    assert plugin.extra_scopes == ["groups"]


def _route_of(call) -> str | None:
    """Extract the route from an ``add_page`` call.

    Accepts the route from either the ``route`` keyword or the second positional
    argument, matching ``App.add_page``'s signature.

    Args:
        call: One recorded ``Mock`` call.

    Returns:
        The route string, or ``None`` when the call passed no route.
    """
    return call.kwargs.get("route", call.args[1] if len(call.args) >= 2 else None)


def _registered_routes(add_page_mock) -> list[str]:
    """Collect the route values passed to every ``add_page`` call.

    Args:
        add_page_mock: The ``Mock`` recording ``add_page`` calls.

    Returns:
        The route strings seen across all calls.
    """
    return [
        route
        for call in add_page_mock.call_args_list
        if (route := _route_of(call)) is not None
    ]


def test_register_routes_adds_friendly_routes(auth_plugin, mock_app) -> None:
    """``register_route`` adds the login, logout, callback, and forbidden routes."""
    register_routes(auth_plugin, mock_app)

    assert mock_app.add_page.called
    routes = _registered_routes(mock_app.add_page)
    assert "/login" in routes
    assert "/logout" in routes
    assert "/callback" in routes
    assert "/forbidden" in routes


def test_register_routes_forbidden_is_public(auth_plugin, mock_app) -> None:
    """The ``/forbidden`` route is registered with ``auth=False`` (always accessible)."""
    register_routes(auth_plugin, mock_app)

    kwargs = _page_call_for_route(mock_app.add_page, "/forbidden")
    assert kwargs.get("auth") is False


def test_register_routes_uses_custom_endpoints(mock_app) -> None:
    """Custom endpoints flow through to the registered routes."""
    plugin = AuthPlugin(
        login_endpoint="/signin",
        logout_endpoint="/signout",
        auth_callback_endpoint="/oauth/callback",
        forbidden_endpoint="/access-denied",
    )

    register_routes(plugin, mock_app)

    routes = _registered_routes(mock_app.add_page)
    assert "/signin" in routes
    assert "/signout" in routes
    assert "/oauth/callback" in routes
    assert "/access-denied" in routes


def _page_call_for_route(add_page_mock, route: str):
    """Return the ``add_page`` call kwargs for a given route.

    Args:
        add_page_mock: The ``Mock`` recording ``add_page`` calls.
        route: The route to look up.

    Returns:
        The keyword arguments of the matching ``add_page`` call.

    Raises:
        AssertionError: If no call registered the route.
    """
    for call in add_page_mock.call_args_list:
        if _route_of(call) == route:
            return call.kwargs
    msg = f"no add_page call for route {route!r}"
    raise AssertionError(msg)


def test_register_routes_single_provider_login_renders_palette(
    auth_plugin, mock_app
) -> None:
    """Even with one provider, ``/login`` renders the palette (no auto-redirect).

    The visitor lands on an app page and clicks to start the flow instead of
    being bounced to a third-party login automatically.
    """
    register_routes(auth_plugin, mock_app)

    kwargs = _page_call_for_route(mock_app.add_page, "/login")
    assert kwargs.get("on_load") is None


def test_register_routes_multi_provider_login_palette(mock_app) -> None:
    """With several providers, ``/login`` renders the palette (no auto-redirect)."""

    class PaletteOIDCProvider(GenericOIDCAuthState):
        __provider__ = "palette_test"

    plugin = AuthPlugin(auth_providers=[GenericOIDCAuthState, PaletteOIDCProvider])
    register_routes(plugin, mock_app)

    kwargs = _page_call_for_route(mock_app.add_page, "/login")
    assert kwargs.get("on_load") is None


def test_register_routes_chains_dispatcher_for_callback_and_logout(
    auth_plugin, mock_app
) -> None:
    """``/callback`` and ``/logout`` chain the multi-provider dispatcher events."""
    from reflex_auth.routes import AuthRouteState

    register_routes(auth_plugin, mock_app)

    callback_kwargs = _page_call_for_route(mock_app.add_page, "/callback")
    logout_kwargs = _page_call_for_route(mock_app.add_page, "/logout")
    assert callback_kwargs.get("on_load") is AuthRouteState.do_callback
    assert logout_kwargs.get("on_load") is AuthRouteState.do_logout


def test_register_routes_points_provider_redirect_uri_at_friendly_callback(
    auth_plugin, mock_app
) -> None:
    """The provider's OAuth redirect URI path becomes the friendly callback route.

    Without this, the IdP redirects to the provider-prefixed path and the
    plugin's ``/callback`` never receives the authorization response.
    """
    register_routes(auth_plugin, mock_app)

    assert GenericOIDCAuthState._authorization_code_endpoint() == "/callback"


def test_register_routes_registers_provider_popup_endpoints(
    auth_plugin, mock_app
) -> None:
    """The provider's popup login/logout endpoints are registered for iframe flows."""
    register_routes(auth_plugin, mock_app)

    routes = _registered_routes(mock_app.add_page)
    assert GenericOIDCAuthState._popup_login_endpoint() in routes
    assert GenericOIDCAuthState._popup_logout_endpoint() in routes


def test_register_routes_sets_provider_registry(mock_app) -> None:
    """``register_route`` wires the provider registry before pages are evaluated.

    The compiler evaluates page builders before plugin ``pre_compile`` hooks
    run, so compile-time surfaces (``AuthUserState.name`` and friends) resolve
    ``get_auth_providers()`` during page evaluation. If the registry were first
    populated in ``pre_compile``, those vars would silently bind to the default
    ``GenericOIDCAuthState`` instead of the configured provider and render
    empty for logged-in users.
    """

    class _RegistryProvider(OIDCAuthState, rx.State):
        __provider__ = "registry"

    plugin = AuthPlugin(auth_providers=[_RegistryProvider])

    register_routes(plugin, mock_app)

    assert get_auth_providers() == [_RegistryProvider]


def test_register_routes_does_not_duplicate_friendly_callback(
    auth_plugin, mock_app
) -> None:
    """The friendly callback route is registered exactly once.

    The provider endpoint registration must skip its own authorization-code
    callback page when the plugin owns that route.
    """
    register_routes(auth_plugin, mock_app)

    routes = _registered_routes(mock_app.add_page)
    assert routes.count("/callback") == 1


def _page_component_for_route(add_page_mock, route: str):
    """Return the component passed to ``add_page`` for a given route.

    Args:
        add_page_mock: The ``Mock`` recording ``add_page`` calls.
        route: The route to look up.

    Returns:
        The component (first positional argument) of the matching call.

    Raises:
        AssertionError: If no call registered the route.
    """
    for call in add_page_mock.call_args_list:
        if _route_of(call) == route:
            return call.args[0]
    msg = f"no add_page call for route {route!r}"
    raise AssertionError(msg)


def test_custom_login_page_receives_accepted_context(mock_app) -> None:
    """A custom ``login_page`` builder gets the context kwargs it accepts.

    A ``**kwargs`` builder receives the full context: the plugin instance and
    the resolved provider classes.
    """
    received: dict = {}
    sentinel = rx.text("custom login")

    def my_login(**context):
        received.update(context)
        return sentinel

    plugin = AuthPlugin(login_page=my_login)
    register_routes(plugin, mock_app)

    component = _page_component_for_route(mock_app.add_page, "/login")()
    assert component is sentinel
    assert received["plugin"] is plugin
    assert received["providers"] == [GenericOIDCAuthState]


def test_custom_login_page_may_ignore_context(mock_app) -> None:
    """A builder may accept the context and ignore it (absorb via ``**context``)."""
    sentinel = rx.text("plain login")

    plugin = AuthPlugin(login_page=lambda **_context: sentinel)
    register_routes(plugin, mock_app)

    assert _page_component_for_route(mock_app.add_page, "/login")() is sentinel


def test_custom_login_page_names_subset_of_context(mock_app) -> None:
    """A builder may name only the context entries it needs, absorbing the rest."""
    received: dict = {}

    def my_login(*, providers, **_context):
        received["providers"] = providers
        return rx.text("subset login")

    plugin = AuthPlugin(login_page=my_login)
    register_routes(plugin, mock_app)

    _page_component_for_route(mock_app.add_page, "/login")()
    assert received == {"providers": [GenericOIDCAuthState]}


def test_custom_forbidden_page_receives_accepted_context(mock_app) -> None:
    """A custom ``forbidden_page`` builder gets the same context as other pages."""
    received: dict = {}
    sentinel = rx.text("custom forbidden")

    def my_forbidden(**context):
        received.update(context)
        return sentinel

    plugin = AuthPlugin(forbidden_page=my_forbidden)
    register_routes(plugin, mock_app)

    component = _page_component_for_route(mock_app.add_page, "/forbidden")()
    assert component is sentinel
    assert received["plugin"] is plugin
    assert received["providers"] == [GenericOIDCAuthState]


def test_custom_page_builder_is_called_lazily(mock_app) -> None:
    """The builder runs at page evaluation (compile), not at route registration."""
    calls: list[None] = []

    def my_login(**_context):
        calls.append(None)
        return rx.text("lazy login")

    register_routes(AuthPlugin(login_page=my_login), mock_app)

    assert calls == []
    _page_component_for_route(mock_app.add_page, "/login")()
    assert len(calls) == 1


def test_custom_page_accepts_import_path_string(mock_app) -> None:
    """Page builders may be ``module.function`` strings, resolved at compile.

    Like provider strings, this lets ``rxconfig.py`` reference builders living
    in modules that cannot be imported while the config is loading.
    """
    from reflex_auth.pages import default_login_page
    from reflex_auth.plugin import _resolve_import_path

    assert (
        _resolve_import_path("reflex_auth.pages.default_login_page")
        is default_login_page
    )

    plugin = AuthPlugin(login_page="reflex_auth.pages.default_login_page")
    register_routes(plugin, mock_app)

    component = _page_component_for_route(mock_app.add_page, "/login")()
    assert isinstance(component, rx.Component)


def test_custom_logout_and_callback_pages_keep_dispatcher_on_load(mock_app) -> None:
    """Custom builders swap only the component; ``on_load`` stays plugin-owned."""
    from reflex_auth.routes import AuthRouteState

    logout_sentinel = rx.text("custom logout")
    callback_sentinel = rx.text("custom callback")

    plugin = AuthPlugin(
        logout_page=lambda **_context: logout_sentinel,
        callback_page=lambda **_context: callback_sentinel,
    )
    register_routes(plugin, mock_app)

    assert _page_component_for_route(mock_app.add_page, "/logout")() is logout_sentinel
    assert (
        _page_component_for_route(mock_app.add_page, "/callback")() is callback_sentinel
    )
    logout_kwargs = _page_call_for_route(mock_app.add_page, "/logout")
    callback_kwargs = _page_call_for_route(mock_app.add_page, "/callback")
    assert logout_kwargs.get("on_load") is AuthRouteState.do_logout
    assert callback_kwargs.get("on_load") is AuthRouteState.do_callback


def test_default_pages_render_components(auth_plugin, mock_app) -> None:
    """With no custom builders, every friendly route renders a default component."""
    register_routes(auth_plugin, mock_app)

    for route in ("/login", "/logout", "/callback", "/forbidden"):
        component = _page_component_for_route(mock_app.add_page, route)()
        assert isinstance(component, rx.Component)


def test_default_page_builders_exported_from_auth_package() -> None:
    """The default builders are importable from ``reflex_auth``."""
    import reflex_auth as auth
    from reflex_auth import pages

    assert auth.default_login_page is pages.default_login_page
    assert auth.default_logout_page is pages.default_logout_page
    assert auth.default_callback_page is pages.default_callback_page
    assert auth.default_forbidden_page is pages.default_forbidden_page


async def test_pre_compile_runs_protection_sweep(auth_plugin, mock_app) -> None:
    """``pre_compile`` runs the sweep: plain vars protected, explicit opt-outs public.

    A plain field is protected by default regardless, so this asserts on an
    ``reflex_auth.var(auth=False)`` override — which only the sweep (reading the getter's
    recorded auth) can flip to public.
    """

    class SweepState(rx.State):
        secret: str = "s"

        @reflex_auth.var(auth=False, initial_value="")
        def label(self) -> str:
            return self.secret

    auth_plugin.pre_compile(app=mock_app, unevaluated_pages=[])

    assert await is_protected(SweepState, "secret", userinfo=None) is True
    assert await is_protected(SweepState, "label", userinfo=None) is False


def test_sweep_is_scoped_to_active_registration_context(auth_plugin, mock_app) -> None:
    """The sweep protects only states in the active ``RegistrationContext``.

    Walking ``rx.State.__subclasses__()`` would protect every state in the
    interpreter, including states from other apps loaded in the same process.
    Reading the active registry's ``base_states`` instead keeps the sweep scoped
    to this app's states.
    """
    from reflex_auth import enforcement
    from reflex_base.registry import RegistrationContext

    # Registered into the ambient context — stands in for a different app.
    class OtherAppState(rx.State):
        other_secret: str = "o"

    fresh_context = RegistrationContext()
    token = RegistrationContext.set(fresh_context)
    try:

        class ThisAppState(rx.State):
            secret: str = "s"

        auth_plugin.pre_compile(app=mock_app, unevaluated_pages=[])
    finally:
        RegistrationContext.reset(token)

    assert ThisAppState in enforcement._PROTECTION
    assert OtherAppState not in enforcement._PROTECTION


def test_pre_compile_sets_login_endpoint(mock_app) -> None:
    """``pre_compile`` publishes the configured login endpoint for the page guard."""
    from reflex_auth.enforcement import get_login_endpoint

    AuthPlugin(login_endpoint="/signin").pre_compile(app=mock_app, unevaluated_pages=[])

    assert get_login_endpoint() == "/signin"


def test_pre_compile_sets_forbidden_endpoint(mock_app) -> None:
    """``pre_compile`` publishes the configured forbidden endpoint for the page guard."""
    from reflex_auth.enforcement import get_forbidden_endpoint

    AuthPlugin(forbidden_endpoint="/access-denied").pre_compile(
        app=mock_app, unevaluated_pages=[]
    )

    assert get_forbidden_endpoint() == "/access-denied"


def test_pre_compile_publishes_default_auth(mock_app) -> None:
    """``pre_compile`` publishes the configured ``auth`` default for the enforcement layer."""
    AuthPlugin(auth=False).pre_compile(app=mock_app, unevaluated_pages=[])

    assert get_default_auth() is False


async def test_default_auth_is_applied_before_sweep(mock_app) -> None:
    """The configured ``auth`` default reaches the sweep (set before it runs).

    With ``auth=False`` a plain field — which is otherwise protected regardless —
    is recorded public, which only happens if ``bind_auth_plugin`` ran before
    ``_sweep_default_protection`` reads the default.
    """

    class _PublicSweepState(rx.State):
        secret: str = "s"

    AuthPlugin(auth=False).pre_compile(app=mock_app, unevaluated_pages=[])

    assert await is_protected(_PublicSweepState, "secret", userinfo=None) is False


async def test_post_compile_wires_runtime_enforcement(mock_app) -> None:
    """``post_compile`` alone installs the full enforcement wiring.

    ``compile_app`` returns early under ``REFLEX_SKIP_COMPILE`` (production
    backend processes), skipping the compiler's ``pre_compile`` loop —
    ``App.__call__`` always runs ``post_compile``, so the sweep and registries
    must be (re)installed there or the backend would run unprotected.
    """
    from reflex_auth.enforcement import get_forbidden_endpoint, get_login_endpoint

    class BackendOnlyState(rx.State):
        token: str = "t"

    AuthPlugin(
        login_endpoint="/signin", forbidden_endpoint="/access-denied"
    ).post_compile(app=mock_app)

    assert await is_protected(BackendOnlyState, "token", userinfo=None) is True
    assert get_login_endpoint() == "/signin"
    assert get_forbidden_endpoint() == "/access-denied"
    assert mock_app.add_middleware.called


def test_post_compile_installs_auth_middleware(auth_plugin, mock_app) -> None:
    """``post_compile`` installs the per-event gate via ``add_middleware``.

    The gate is installed in ``post_compile`` because ``pre_compile`` does not
    receive the app (and ``get_app()`` is unavailable/fragile there).
    """
    from reflex_auth.enforcement import AuthMiddleware

    auth_plugin.post_compile(app=mock_app)

    assert mock_app.add_middleware.called
    installed = [
        arg
        for call in mock_app.add_middleware.call_args_list
        for arg in (*call.args, *call.kwargs.values())
    ]
    assert any(isinstance(arg, AuthMiddleware) for arg in installed)


def test_register_route_requires_auth_app(auth_plugin, mock_app) -> None:
    """``register_route`` rejects a plain ``rx.App`` with an actionable error.

    The secure-by-default page guards are wired only by ``reflex_auth.App``; a
    plain ``reflex.App`` would leave pages unguarded under the plugin's runtime
    enforcement. The plugin fails before any page is added, naming
    ``reflex_auth.App``.
    """
    from reflex.utils.exceptions import ConfigError

    with pytest.raises(ConfigError) as excinfo:
        register_routes(auth_plugin, mock_app, app_type=rx.App)

    assert str(excinfo.value) == (
        "AuthPlugin requires the app to be a `reflex_auth.App`, but a "
        "plain `reflex.App` was used. Replace `reflex.App(...)` with "
        "`reflex_auth.App(...)`."
    )
    mock_app.add_page.assert_not_called()


def test_plain_app_with_auth_plugin_fails_to_compile(configure_plugins) -> None:
    """Compiling a plain ``rx.App`` under an ``AuthPlugin`` raises, adding no page."""
    from reflex.utils.exceptions import ConfigError

    configure_plugins(AuthPlugin())
    app = rx.App()

    with pytest.raises(ConfigError) as excinfo:
        app._register_plugin_pages(app._lifecycle_plugins())

    assert str(excinfo.value) == (
        "AuthPlugin requires the app to be a `reflex_auth.App`, but a "
        "plain `reflex.App` was used. Replace `reflex.App(...)` with "
        "`reflex_auth.App(...)`."
    )
    assert app._unevaluated_pages == {}


def test_pre_compile_does_not_require_app(auth_plugin) -> None:
    """``pre_compile`` must not touch the app (it isn't passed one in a real compile)."""
    # No app kwarg, no get_app() — must not raise.
    auth_plugin.pre_compile(unevaluated_pages=[])


def test_pre_compile_forwards_extra_scopes_to_each_provider(
    mock_app, monkeypatch
) -> None:
    """Configured ``extra_scopes`` are forwarded to every provider's setter."""
    from unittest.mock import Mock

    set_scopes = Mock()
    monkeypatch.setattr(GenericOIDCAuthState, "_set_extra_scopes", set_scopes)
    plugin = AuthPlugin(extra_scopes=["groups"], auth_providers=[GenericOIDCAuthState])

    plugin.pre_compile(app=mock_app, unevaluated_pages=[])

    set_scopes.assert_called_once_with(["groups"])


def test_pre_compile_does_not_forward_when_no_extra_scopes(
    auth_plugin, mock_app, monkeypatch
) -> None:
    """With no extra scopes, the provider scope setter is not called."""
    from unittest.mock import Mock

    set_scopes = Mock()
    monkeypatch.setattr(GenericOIDCAuthState, "_set_extra_scopes", set_scopes)

    auth_plugin.pre_compile(app=mock_app, unevaluated_pages=[])

    set_scopes.assert_not_called()


def test_app_registers_auth_routes(make_app) -> None:
    """An ``App`` with an ``AuthPlugin`` registers the routes before pages evaluate."""
    app = make_app(with_auth_plugin=True, register_plugin_routes=False)
    assert app._unevaluated_pages == {}

    app._register_plugin_pages(app._lifecycle_plugins())

    # reflex normalizes route keys (no leading slash).
    routes = {route.strip("/") for route in app._unevaluated_pages}
    assert {"login", "logout", "callback", "forbidden"} <= routes


def test_app_rejects_empty_providers(make_app) -> None:
    """Registering routes with an empty ``auth_providers`` list raises cleanly.

    The plugin routes are registered before the compiler evaluates the page
    closures, so the empty-list misconfiguration surfaces as a ``ConfigError``
    rather than an ``IndexError`` raised deep in page compilation.
    """
    from reflex.utils.exceptions import ConfigError

    with pytest.raises(ConfigError) as excinfo:
        make_app(with_auth_plugin=True, plugin=AuthPlugin(auth_providers=[]))

    assert str(excinfo.value) == (
        "AuthPlugin was given an empty auth_providers list, but at least one "
        "provider is required. Omit auth_providers to use the default "
        "GenericOIDCAuthState, or pass one or more provider classes."
    )


def test_app_uses_custom_login_page(make_app) -> None:
    """A custom ``login_page`` flows through the real ``App`` path.

    The builder must not run at route registration (pages evaluate at compile);
    evaluating the snapshotted ``/login`` page yields the custom component.
    """
    calls: list[None] = []
    sentinel = rx.text("real app custom login")

    def my_login(*, plugin, **_context):
        calls.append(None)
        return sentinel

    app = make_app(with_auth_plugin=True, plugin=AuthPlugin(login_page=my_login))

    assert calls == []
    assert app._unevaluated_pages["login"].component() is sentinel
    assert len(calls) == 1


def test_user_page_cannot_override_plugin_route(make_app) -> None:
    """A page the app defines on a plugin-owned route fails route registration.

    The page builders are the only supported customization path, so the plugin
    does not yield its routes to an app-defined page.
    """
    from reflex.utils.exceptions import RouteValueError

    app = make_app(with_auth_plugin=True, register_plugin_routes=False)
    app.add_page(lambda: rx.text("my own login"), route="/login")

    with pytest.raises(RouteValueError) as excinfo:
        app._register_plugin_pages(app._lifecycle_plugins())

    assert str(excinfo.value) == (
        "Plugin AuthPlugin tried to register route `login`, but that route is "
        "already defined by the app; use has_app_page(route) to keep the "
        "app-defined page."
    )
    assert list(app._unevaluated_pages) == ["login"]


def test_user_page_cannot_replace_registered_plugin_route(make_app) -> None:
    """A page added after the plugin registered its routes hits the duplicate-route error."""
    from reflex.utils.exceptions import RouteValueError

    app = make_app(with_auth_plugin=True)

    def my_login() -> rx.Component:
        return rx.text("my own login")

    with pytest.raises(RouteValueError) as excinfo:
        app.add_page(my_login, route="/login")

    assert str(excinfo.value) == (
        "Tried to add page tests.units.reflex_auth.test_plugin.my_login with "
        "route `login` but page reflex_auth.plugin.default_login_page with the "
        "same route already exists. Make sure you do not have two pages with the "
        "same route."
    )


def test_auth_page_records_metadata_and_returns_builder() -> None:
    """``auth_page`` tags the builder with its metadata and returns it unchanged."""
    from reflex_auth.pages import auth_page, get_auth_page_kwargs

    def my_login(**_context):
        return rx.text("login")

    decorated = auth_page(title="Sign in", description="SSO", image="/logo.png")(
        my_login
    )

    assert decorated is my_login
    assert get_auth_page_kwargs(my_login) == {
        "title": "Sign in",
        "description": "SSO",
        "image": "/logo.png",
    }
    assert get_auth_page_kwargs(lambda **_context: None) == {}


def test_auth_page_metadata_flows_to_add_page(mock_app) -> None:
    """A decorated builder's metadata replaces the plugin's page defaults."""
    meta = [{"name": "robots", "content": "noindex"}]

    @reflex_auth.auth_page(
        title="Sign in to Acme", description="Acme SSO", image="/acme.png", meta=meta
    )
    def my_login(**_context):
        return rx.text("login")

    register_routes(AuthPlugin(login_page=my_login), mock_app)

    assert _page_call_for_route(mock_app.add_page, "/login") == {
        "route": "/login",
        "auth": False,
        "title": "Sign in to Acme",
        "description": "Acme SSO",
        "image": "/acme.png",
        "meta": meta,
    }


def test_undecorated_builder_keeps_plugin_page_defaults(mock_app) -> None:
    """Without the decorator the routes keep their plugin-provided metadata."""
    from reflex_auth.routes import AuthRouteState

    register_routes(
        AuthPlugin(login_page=lambda **_context: rx.text("login")), mock_app
    )

    assert {
        route: _page_call_for_route(mock_app.add_page, route)
        for route in ("/login", "/callback", "/logout", "/forbidden")
    } == {
        "/login": {"route": "/login", "auth": False, "title": "Login"},
        "/callback": {
            "route": "/callback",
            "auth": False,
            "title": "Auth Callback",
            "on_load": AuthRouteState.do_callback,
        },
        "/logout": {
            "route": "/logout",
            "auth": False,
            "title": "Logout",
            "on_load": AuthRouteState.do_logout,
        },
        "/forbidden": {"route": "/forbidden", "auth": False, "title": "Forbidden"},
    }


def test_auth_page_partial_metadata_keeps_default_title(mock_app) -> None:
    """Only the given entries override; the rest fall back to the plugin defaults."""

    @reflex_auth.auth_page(description="You cannot view this page")
    def my_forbidden(**_context):
        return rx.text("forbidden")

    register_routes(AuthPlugin(forbidden_page=my_forbidden), mock_app)

    assert _page_call_for_route(mock_app.add_page, "/forbidden") == {
        "route": "/forbidden",
        "auth": False,
        "title": "Forbidden",
        "description": "You cannot view this page",
    }


def test_auth_page_on_load_runs_after_plugin_dispatcher(mock_app) -> None:
    """A decorated ``on_load`` is appended after the plugin's own route handler."""
    from reflex_auth.routes import AuthRouteState

    extra = rx.console_log("callback loaded")

    @reflex_auth.auth_page(on_load=extra)
    def my_callback(**_context):
        return rx.text("callback")

    register_routes(AuthPlugin(callback_page=my_callback), mock_app)

    assert _page_call_for_route(mock_app.add_page, "/callback") == {
        "route": "/callback",
        "auth": False,
        "title": "Auth Callback",
        "on_load": [AuthRouteState.do_callback, extra],
    }


def test_auth_page_on_load_list_on_route_without_plugin_handler(mock_app) -> None:
    """An ``on_load`` list on a route with no plugin handler is used as-is."""
    first, second = rx.console_log("a"), rx.console_log("b")

    @reflex_auth.auth_page(on_load=[first, second])
    def my_login(**_context):
        return rx.text("login")

    register_routes(AuthPlugin(login_page=my_login), mock_app)

    assert _page_call_for_route(mock_app.add_page, "/login")["on_load"] == [
        first,
        second,
    ]


def test_auth_page_on_load_tuple_is_spread_like_a_list(mock_app) -> None:
    """``rx.page`` takes any sequence of events, so a tuple is not one event."""
    from reflex_auth.routes import AuthRouteState

    first, second = rx.console_log("a"), rx.console_log("b")

    @reflex_auth.auth_page(on_load=(first, second))
    def my_callback(**_context):
        return rx.text("callback")

    register_routes(AuthPlugin(callback_page=my_callback), mock_app)

    assert _page_call_for_route(mock_app.add_page, "/callback")["on_load"] == [
        AuthRouteState.do_callback,
        first,
        second,
    ]


@pytest.mark.parametrize("name", ["title", "description", "image"])
def test_auth_page_empty_string_is_unset_as_for_rx_page(mock_app, name: str) -> None:
    """An empty title, description or image keeps the plugin's default."""
    metadata: dict[str, Any] = {name: ""}

    @reflex_auth.auth_page(**metadata)
    def my_login(**_context):
        return rx.text("login")

    register_routes(AuthPlugin(login_page=my_login), mock_app)

    assert _page_call_for_route(mock_app.add_page, "/login") == {
        "route": "/login",
        "auth": False,
        "title": "Login",
    }


class _OnLoadState(rx.State):
    """App state with handlers for ``auth_page(on_load=...)``."""

    @rx.event
    def protected(self):
        """Follow the plugin's secure default."""

    @rx.event
    def with_arg(self, value: int):
        """Follow the plugin's secure default, and take an argument."""

    @reflex_auth.event(auth=False)
    def public(self):
        """Run for anonymous visitors."""


@reflex_auth.auth_page(
    title="Via string", description="SSO", on_load=rx.console_log("hi")
)
def _decorated_callback(**_context):
    """A decorated builder ``AuthPlugin`` is given by import path.

    Returns:
        The page component.
    """
    return rx.text("string callback")


@reflex_auth.auth_page(on_load=_OnLoadState.protected)
def _protected_login(**_context):
    """A builder whose ``on_load`` the gate would block before sign-in.

    Returns:
        The page component.
    """
    return rx.text("login")


_NOT_A_BUILDER = 42


@pytest.mark.parametrize("option", ["login_page", "callback_page"])
@pytest.mark.parametrize(
    ("on_load", "handler"),
    [
        (_OnLoadState.protected, "protected"),
        (_OnLoadState.with_arg(1), "with_arg"),
        ([_OnLoadState.public, _OnLoadState.protected], "protected"),
        ((_OnLoadState.public, _OnLoadState.protected), "protected"),
    ],
)
def test_auth_page_rejects_protected_on_load_before_sign_in(
    mock_app, option: str, on_load, handler: str
) -> None:
    """The gate would redirect these to login, so they fail at registration."""
    from reflex.utils.exceptions import ConfigError

    @reflex_auth.auth_page(on_load=on_load)
    def builder(**_context):
        return rx.text("page")

    options: dict[str, Any] = {option: builder}
    with pytest.raises(ConfigError) as excinfo:
        register_routes(AuthPlugin(**options), mock_app)

    assert str(excinfo.value) == (
        "The reflex_auth.auth_page(on_load=...) event handler "
        f"_OnLoadState.{handler} of the AuthPlugin {option} requires a signed-in "
        "user, but that page loads before the visitor has signed in. Mark the "
        "handler with @reflex_auth.event(auth=False)."
    )


@pytest.mark.parametrize(
    ("option", "on_load", "auth"),
    [
        ("login_page", _OnLoadState.public, True),
        ("login_page", _OnLoadState.protected, False),
        ("logout_page", _OnLoadState.protected, True),
        ("forbidden_page", _OnLoadState.protected, True),
    ],
)
def test_auth_page_accepts_on_load_the_gate_can_run(
    mock_app, option: str, on_load, auth: bool
) -> None:
    """Public handlers, public defaults and pages for signed-in users are fine."""

    @reflex_auth.auth_page(on_load=on_load)
    def builder(**_context):
        return rx.text("page")

    options: dict[str, Any] = {"auth": auth, option: builder}
    register_routes(AuthPlugin(**options), mock_app)

    route = "/" + option.removesuffix("_page")
    registered = _page_call_for_route(mock_app.add_page, route)["on_load"]
    assert registered[-1] == on_load


def test_import_path_builder_metadata_applies(mock_app) -> None:
    """A builder given as a string is resolved at registration, with its metadata."""
    from reflex_auth.routes import AuthRouteState

    plugin = AuthPlugin(callback_page=f"{__name__}._decorated_callback")
    register_routes(plugin, mock_app)

    kwargs = _page_call_for_route(mock_app.add_page, "/callback")
    dispatcher, extra = kwargs.pop("on_load")
    assert kwargs == {
        "route": "/callback",
        "auth": False,
        "title": "Via string",
        "description": "SSO",
    }
    assert dispatcher == AuthRouteState.do_callback
    assert isinstance(extra, rx.event.EventSpec)
    component = _page_component_for_route(mock_app.add_page, "/callback")()
    assert component.render() == rx.text("string callback").render()


def test_import_path_builder_rejects_protected_on_load(mock_app) -> None:
    """A string builder's ``on_load`` is checked like a callable's."""
    from reflex.utils.exceptions import ConfigError

    plugin = AuthPlugin(login_page=f"{__name__}._protected_login")
    with pytest.raises(ConfigError) as excinfo:
        register_routes(plugin, mock_app)

    assert str(excinfo.value) == (
        "The reflex_auth.auth_page(on_load=...) event handler "
        "_OnLoadState.protected of the AuthPlugin login_page requires a "
        "signed-in user, but that page loads before the visitor has signed in. "
        "Mark the handler with @reflex_auth.event(auth=False)."
    )


@pytest.mark.parametrize(
    ("spec", "error", "message"),
    [
        (
            f"{__name__}.typo",
            ValueError,
            (
                f"AuthPlugin(login_page='{__name__}.typo') could not be resolved: "
                f"module '{__name__}' has no attribute 'typo'"
            ),
        ),
        (
            "no_such_mod.x",
            ValueError,
            (
                "AuthPlugin(login_page='no_such_mod.x') could not be resolved: "
                "No module named 'no_such_mod'"
            ),
        ),
        (
            f"{__name__}._NOT_A_BUILDER",
            TypeError,
            (
                "AuthPlugin(login_page=...) must be a callable or a "
                "'module.function' import-path string, got 42."
            ),
        ),
    ],
)
def test_bad_page_import_path_fails_at_registration(
    mock_app, spec: str, error: type[Exception], message: str
) -> None:
    """A bad import path stops the compile with an error naming the option."""
    with pytest.raises(error) as excinfo:
        register_routes(AuthPlugin(login_page=spec), mock_app)

    assert str(excinfo.value) == message


def test_non_callable_page_spec_fails_at_registration(mock_app) -> None:
    """A non-callable page spec is rejected with the option named."""
    plugin = AuthPlugin(forbidden_page=42)  # pyright: ignore[reportArgumentType]
    with pytest.raises(TypeError) as excinfo:
        register_routes(plugin, mock_app)

    assert str(excinfo.value) == (
        "AuthPlugin(forbidden_page=...) must be a callable or a "
        "'module.function' import-path string, got 42."
    )


def test_app_applies_auth_page_metadata(make_app) -> None:
    """The metadata reaches the real page, with the page guard still first on load."""
    from reflex_auth.page_guard import PageGuardState

    extra = rx.console_log("login loaded")

    @reflex_auth.auth_page(title="Sign in", description="SSO", on_load=extra)
    def my_login(**_context):
        return rx.text("login")

    app = make_app(with_auth_plugin=True, plugin=AuthPlugin(login_page=my_login))

    page = app._unevaluated_pages["login"]
    assert page.title == "Sign in"
    assert page.description == "SSO"
    assert app._load_events["login"] == [PageGuardState.redeliver, extra]


def test_auth_page_exported_from_package_root() -> None:
    """``auth_page`` is reachable as ``reflex_auth.auth_page``."""
    from reflex_auth import pages

    assert reflex_auth.auth_page is pages.auth_page


def test_auth_plugin_exported_from_package_root() -> None:
    """``AuthPlugin`` is importable from the package root."""
    from reflex_auth import AuthPlugin as ExportedAuthPlugin

    assert ExportedAuthPlugin is AuthPlugin


def test_auth_plugin_available_as_package_attribute() -> None:
    """``reflex_auth.AuthPlugin`` resolves to the plugin class."""
    import reflex_auth

    assert reflex_auth.AuthPlugin is AuthPlugin


def test_multi_provider_shared_fallback_raises() -> None:
    """Two providers both on the ``OIDC_*`` fallback fail, naming each provider.

    The ``_auth_env`` fixture sets only ``OIDC_ISSUER_URI`` / ``OIDC_CLIENT_ID``,
    so with no provider-specific vars both providers resolve those required keys
    through the shared fallback — a misconfiguration the plugin must reject.
    """
    from reflex.utils.exceptions import ConfigError

    class AlphaOIDC(GenericOIDCAuthState):
        __provider__ = "alpha"

    class BetaOIDC(GenericOIDCAuthState):
        __provider__ = "beta"

    with pytest.raises(ConfigError) as excinfo:
        AuthPlugin(auth_providers=[AlphaOIDC, BetaOIDC]).pre_compile(
            unevaluated_pages=[]
        )

    message = str(excinfo.value)
    for token in ("ALPHA_ISSUER_URI", "BETA_ISSUER_URI", "ALPHA_CLIENT_ID"):
        assert token in message


def test_multi_provider_namespaced_config_does_not_raise(monkeypatch) -> None:
    """Providers with their own ``{PROVIDER}_*`` vars pass validation."""

    class GammaOIDC(GenericOIDCAuthState):
        __provider__ = "gamma"

    class DeltaOIDC(GenericOIDCAuthState):
        __provider__ = "delta"

    for provider in ("GAMMA", "DELTA"):
        monkeypatch.setenv(f"{provider}_ISSUER_URI", f"https://{provider.lower()}")
        monkeypatch.setenv(f"{provider}_CLIENT_ID", f"{provider.lower()}-client")

    AuthPlugin(auth_providers=[GammaOIDC, DeltaOIDC]).pre_compile(unevaluated_pages=[])


@pytest.mark.parametrize(
    "path",
    [
        "reflex_auth.oidc.snowflake.SnowflakeAuthState",
        "reflex_auth.oidc.databricks.DatabricksAuthState",
    ],
)
def test_a_provider_without_the_shared_fallback_does_not_share_it(path) -> None:
    """The generic provider beside one that never reads ``OIDC_*`` (set here)."""
    AuthPlugin(auth_providers=[GenericOIDCAuthState, path]).pre_compile(
        unevaluated_pages=[]
    )


def test_single_provider_fallback_does_not_raise() -> None:
    """A lone provider on the shared fallback is the supported case — no error."""
    AuthPlugin(auth_providers=[GenericOIDCAuthState]).pre_compile(unevaluated_pages=[])


def test_multi_provider_named_oidc_still_detected() -> None:
    """A provider named ``oidc`` (own key == the fallback key) still counts as sharing.

    Its ``{PROVIDER}_*`` key collapses onto ``OIDC_*``, so a naive ``is set``
    check would treat the fallback as that provider's own var and miss the
    collision; it must still be flagged.
    """
    from reflex.utils.exceptions import ConfigError

    class OidcNamed(GenericOIDCAuthState):
        __provider__ = "oidc"

    class EpsilonOIDC(GenericOIDCAuthState):
        __provider__ = "epsilon"

    with pytest.raises(ConfigError) as excinfo:
        AuthPlugin(auth_providers=[OidcNamed, EpsilonOIDC]).pre_compile(
            unevaluated_pages=[]
        )

    message = str(excinfo.value)
    assert "OidcNamed" in message
    assert "EpsilonOIDC" in message


def test_multi_provider_empty_namespaced_var_raises(monkeypatch) -> None:
    """A set-but-empty ``{PROVIDER}_*`` var counts as unset (runtime truthiness).

    Both providers own their keys here, but empty. The collision is therefore
    driven solely by the empty-var treatment: were empty read as "configured",
    neither would fall back to the shared ``OIDC_*`` and nothing would collide.
    The error must still fire and name both, proving each empty var collapses
    onto the fallback rather than one provider merely being unconfigured.
    """
    from reflex.utils.exceptions import ConfigError

    class ZetaOIDC(GenericOIDCAuthState):
        __provider__ = "zeta"

    class EtaOIDC(GenericOIDCAuthState):
        __provider__ = "eta"

    for provider in ("ZETA", "ETA"):
        monkeypatch.setenv(f"{provider}_ISSUER_URI", "")
        monkeypatch.setenv(f"{provider}_CLIENT_ID", "")

    with pytest.raises(ConfigError) as excinfo:
        AuthPlugin(auth_providers=[ZetaOIDC, EtaOIDC]).pre_compile(unevaluated_pages=[])

    message = str(excinfo.value)
    assert "ZetaOIDC" in message
    assert "EtaOIDC" in message


def test_multi_provider_partial_sharing_names_only_sharers(monkeypatch) -> None:
    """With one provider namespaced, only the fallback sharers are named."""
    from reflex.utils.exceptions import ConfigError

    class ThetaOIDC(GenericOIDCAuthState):
        __provider__ = "theta"

    class IotaOIDC(GenericOIDCAuthState):
        __provider__ = "iota"

    class KappaOIDC(GenericOIDCAuthState):
        __provider__ = "kappa"

    monkeypatch.setenv("KAPPA_ISSUER_URI", "https://kappa")
    monkeypatch.setenv("KAPPA_CLIENT_ID", "kappa-client")

    with pytest.raises(ConfigError) as excinfo:
        AuthPlugin(auth_providers=[ThetaOIDC, IotaOIDC, KappaOIDC]).pre_compile(
            unevaluated_pages=[]
        )

    message = str(excinfo.value)
    assert "ThetaOIDC" in message
    assert "IotaOIDC" in message
    assert "KappaOIDC" not in message


def test_multi_provider_no_fallback_does_not_raise(monkeypatch) -> None:
    """With no shared ``OIDC_*`` set, there is nothing to share — no error.

    Each provider is simply unconfigured and fails its own ``_issuer_uri`` /
    ``_client_id`` lookup at runtime; that is not a shared-fallback collision.
    """
    monkeypatch.delenv("OIDC_ISSUER_URI", raising=False)
    monkeypatch.delenv("OIDC_CLIENT_ID", raising=False)

    class LambdaOIDC(GenericOIDCAuthState):
        __provider__ = "lambda"

    class MuOIDC(GenericOIDCAuthState):
        __provider__ = "mu"

    AuthPlugin(auth_providers=[LambdaOIDC, MuOIDC]).pre_compile(unevaluated_pages=[])


def test_post_compile_installs_logout_csrf_middleware(
    auth_plugin: AuthPlugin, mock_app
) -> None:
    """``post_compile`` installs CSRF protection on the logout endpoint.

    Without it, a cross-site ``<iframe src="/logout">`` triggers the full logout
    chain (``on_load`` -> ``do_logout`` -> ``redirect_to_logout`` ->
    ``_reset_session``) and clears the victim's tokens.
    """
    from reflex_auth.enforcement import LogoutCSRFMiddleware

    auth_plugin.post_compile(app=mock_app)

    mock_app._api.add_middleware.assert_called_once_with(
        LogoutCSRFMiddleware, logout_endpoint="/logout"
    )


def test_logout_csrf_middleware_uses_custom_endpoint(mock_app) -> None:
    """The CSRF middleware is configured with the plugin's logout endpoint.

    The raw route is passed; the middleware applies the frontend-path prefix
    lazily at request time (calling get_config() here, mid rxconfig import,
    would re-enter that partial import).
    """
    from reflex_auth.enforcement import LogoutCSRFMiddleware

    AuthPlugin(logout_endpoint="/signout").post_compile(app=mock_app)

    mock_app._api.add_middleware.assert_called_once_with(
        LogoutCSRFMiddleware, logout_endpoint="/signout"
    )


@pytest.mark.parametrize("path", ["/logout", "/logout/", "/logout//", "//logout/"])
async def test_logout_csrf_blocks_cross_site(path: str) -> None:
    """A cross-site GET to the logout route is redirected before the SPA boots.

    ``Sec-Fetch-Site: cross-site`` is sent when an attacker's page embeds the
    logout URL in an ``<iframe>``. The middleware intercepts the HTTP request
    and redirects to ``/`` so the SPA never loads and ``do_logout`` never fires.

    The compiled frontend serves the page under every slash variant (``/logout``
    307-redirects to the canonical ``/logout/``; ``/logout//`` and ``//logout/``
    serve it directly), so the attacker's iframe can target any of them --
    matching only the exact ``/logout`` left a trivial slash-variant bypass.
    """
    from reflex_auth.enforcement import LogoutCSRFMiddleware

    inner = AsyncMock()
    middleware = LogoutCSRFMiddleware(inner, logout_endpoint="/logout")
    sent: list[dict] = []

    async def send(message):  # noqa: RUF029
        sent.append(message)

    scope = {
        "type": "http",
        "method": "GET",
        "path": path,
        "headers": [(b"sec-fetch-site", b"cross-site")],
    }
    await middleware(scope, AsyncMock(), send)

    inner.assert_not_called()
    assert sent[0]["type"] == "http.response.start"
    assert sent[0]["status"] == 302


async def test_logout_csrf_honors_frontend_path(monkeypatch) -> None:
    """The frontend-path prefix is resolved lazily and applied to path + target.

    With ``frontend_path="/app"`` the served logout page is ``/app/logout`` and
    the redirect target is ``/app/``; the middleware (given the raw ``/logout``
    route) matches the prefixed path and sets ``Location`` to the prefixed root.
    Resolution happens on first request, not at construction.
    """
    from reflex_auth.enforcement import LogoutCSRFMiddleware

    from reflex.config import get_config

    config = get_config()
    monkeypatch.setattr(config, "frontend_path", "/app")
    monkeypatch.setattr("reflex.config.get_config", lambda *a, **k: config)

    inner = AsyncMock()
    middleware = LogoutCSRFMiddleware(inner, logout_endpoint="/logout")
    sent: list[dict] = []

    async def send(message):  # noqa: RUF029
        sent.append(message)

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/app/logout",
        "headers": [(b"sec-fetch-site", b"cross-site")],
    }
    await middleware(scope, AsyncMock(), send)

    inner.assert_not_called()
    assert sent[0]["status"] == 302
    assert dict(sent[0]["headers"]).get(b"location") == b"/app/"


@pytest.mark.parametrize("site", ["same-origin", "same-site", "none"])
async def test_logout_csrf_allows_non_cross_site(site: str) -> None:
    """Same-origin, same-site, and direct navigations pass through."""
    from reflex_auth.enforcement import LogoutCSRFMiddleware

    inner = AsyncMock()
    middleware = LogoutCSRFMiddleware(inner, logout_endpoint="/logout")

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/logout",
        "headers": [(b"sec-fetch-site", site.encode())],
    }
    await middleware(scope, AsyncMock(), AsyncMock())

    inner.assert_called_once()


async def test_logout_csrf_allows_missing_header() -> None:
    """A request without Sec-Fetch-Site (older browsers) passes through."""
    from reflex_auth.enforcement import LogoutCSRFMiddleware

    inner = AsyncMock()
    middleware = LogoutCSRFMiddleware(inner, logout_endpoint="/logout")

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/logout",
        "headers": [],
    }
    await middleware(scope, AsyncMock(), AsyncMock())

    inner.assert_called_once()


async def test_logout_csrf_ignores_other_paths() -> None:
    """Cross-site requests to paths other than the logout endpoint pass through."""
    from reflex_auth.enforcement import LogoutCSRFMiddleware

    inner = AsyncMock()
    middleware = LogoutCSRFMiddleware(inner, logout_endpoint="/logout")

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/dashboard",
        "headers": [(b"sec-fetch-site", b"cross-site")],
    }
    await middleware(scope, AsyncMock(), AsyncMock())

    inner.assert_called_once()
