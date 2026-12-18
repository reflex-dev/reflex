"""Tests for the ``reflex_auth.App`` page registration."""

from typing import Any

import pytest
from reflex_auth.app import App
from reflex_auth.page_guard import PageGuardState
from reflex_auth.plugin import AuthPlugin

import reflex as rx
from reflex.event import EventSpec


class LoadState(rx.State):
    """A state with a page-load handler."""

    @rx.event
    def load(self):
        """Do nothing; only used as an on_load event."""


def _page() -> rx.Component:
    """A page component that carries no ``_auth`` tag."""
    return rx.text("page")


def _on_load(app: App, route: str) -> list:
    """The on_load events registered for a route."""
    on_load = app._unevaluated_pages[route].on_load
    if on_load is None:
        return []
    return on_load if isinstance(on_load, list) else [on_load]


def test_app_records_the_configured_plugin_at_construction(configure_plugins):
    """Whether pages are guarded is decided when the app is constructed."""
    configure_plugins()
    app = App()
    configure_plugins(AuthPlugin())

    app.add_page(_page, route="/late")

    assert app._has_auth_plugin is False
    assert _on_load(app, "late") == []


@pytest.mark.parametrize(
    ("with_auth_plugin", "auth", "guards"),
    [
        (True, None, [PageGuardState.enforce_login]),
        (True, True, [PageGuardState.require_login]),
        (True, False, [PageGuardState.redeliver]),
        (False, None, []),
        (False, True, [PageGuardState.require_login]),
        (False, False, []),
    ],
)
def test_add_page_prepends_the_guard_its_auth_implies(
    make_app, with_auth_plugin, auth, guards
):
    """The guard depends on the page's ``auth`` and on the plugin being configured."""
    app = make_app(with_auth_plugin=with_auth_plugin)

    app.add_page(_page, route="/dash", on_load=LoadState.load, auth=auth)

    assert _on_load(app, "dash") == [*guards, LoadState.load]


def test_add_page_accepts_every_option_positionally(make_app):
    """The ``rx.App.add_page`` positional order still works, guard included."""
    app = make_app(with_auth_plugin=True)
    meta = [{"name": "robots", "content": "noindex"}]

    app.add_page(
        _page,
        "/dash",
        "Dashboard",
        "The dashboard.",
        "preview.png",
        [LoadState.load],
        meta,
        {"sitemap": None},
    )

    page = app._unevaluated_pages["dash"]
    assert (page.route, page.title, page.description, page.image) == (
        "dash",
        "Dashboard",
        "The dashboard.",
        "preview.png",
    )
    assert page.on_load == [PageGuardState.enforce_login, LoadState.load]
    assert list(page.meta) == meta
    assert dict(page.context) == {"sitemap": None}


def test_add_page_guards_a_built_component(make_app):
    """A page given as a component, not a callable, is guarded the same way."""
    app = make_app(with_auth_plugin=True)

    app.add_page(rx.text("built"), route="/built")

    assert _on_load(app, "built") == [PageGuardState.enforce_login]


def test_prepare_page_does_not_register_the_page(make_app):
    """``_prepare_page`` returns the guarded descriptor without registering it."""
    app = make_app(with_auth_plugin=True, register_plugin_routes=False)

    prepared = app._prepare_page(_page, route="/dash", auth=True)

    assert prepared.page.route == "dash"
    assert prepared.page.on_load == [PageGuardState.require_login]
    assert prepared.route_args == {}
    assert app._unevaluated_pages == {}


def _describe(event: Any) -> str:
    """An on_load event as ``Handler.qualname(arg=value, ...)``."""
    if isinstance(event, EventSpec):
        args = ", ".join(f"{name!s}={value!s}" for name, value in event.args)
        return f"{event.handler.fn.__qualname__}({args})"
    return event.fn.__qualname__


def test_plugin_routes_are_public_pages(make_app):
    """The plugin's own pages go through ``_prepare_page`` with ``auth=False``."""
    app = make_app(with_auth_plugin=True)

    assert {
        route: [_describe(event) for event in _on_load(app, route)]
        for route in app._unevaluated_pages
    } == {
        "login": ["PageGuardState.redeliver"],
        "callback": ["PageGuardState.redeliver", "AuthRouteState.do_callback"],
        "logout": ["PageGuardState.redeliver", "AuthRouteState.do_logout"],
        "forbidden": ["PageGuardState.redeliver"],
        "_reflex_oidc_generic/popup-login": [
            "PageGuardState.redeliver",
            "GenericOIDCAuthState.set_from_popup(from_popup=true)",
            "GenericOIDCAuthState.redirect_to_login",
        ],
        "_reflex_oidc_generic/popup-logout": [
            "PageGuardState.redeliver",
            "GenericOIDCAuthState.set_from_popup(from_popup=true)",
            "GenericOIDCAuthState.redirect_to_logout",
        ],
    }
