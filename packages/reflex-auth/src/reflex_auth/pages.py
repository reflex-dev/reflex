"""Default pages for the ``AuthPlugin`` friendly routes.

These builders render the pages registered at the login, logout, callback, and
forbidden endpoints when no custom builder is configured on the plugin. Custom
builders may call them to wrap the default content in their own layout, and may
be decorated with ``auth_page`` to set the route's page metadata (``title``,
``description``, ``image``, ``meta``, ``on_load``) the way ``rx.page`` does for
regular pages.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any, TypeVar

import reflex as rx
from reflex.utils.misc import is_page_meta_set
from reflex_auth.consts import FORBIDDEN_MESSAGE

if TYPE_CHECKING:
    from collections.abc import Mapping

    from reflex.event import EventType
    from reflex.vars import Var
    from reflex_auth.oidc.state import OIDCAuthState

__all__ = [
    "auth_page",
    "default_callback_page",
    "default_forbidden_page",
    "default_login_page",
    "default_logout_page",
]

# Attribute under which ``auth_page`` records the page metadata on a builder.
# ``AuthPlugin`` reads it when it adds the builder's route.
AUTH_PAGE_KWARGS_ATTR = "_auth_page_kwargs"

_PageBuilderT = TypeVar("_PageBuilderT", bound=Callable[..., rx.Component])


def auth_page(
    *,
    title: str | Var | None = None,
    description: str | Var | None = None,
    image: str | None = None,
    meta: Sequence[Mapping[str, Any] | rx.Component] | None = None,
    on_load: EventType[()] | None = None,
) -> Callable[[_PageBuilderT], _PageBuilderT]:
    """Set the page metadata of an ``AuthPlugin`` page builder.

    Decorate a custom ``login_page`` / ``logout_page`` / ``callback_page`` /
    ``forbidden_page`` builder to give its route the same page arguments
    ``rx.page`` accepts, instead of the plugin's defaults (``title="Login"``
    etc.). The builder is returned unchanged; the values are recorded on it and
    applied to the route by ``AuthPlugin`` when the app compiles::

        @reflex_auth.auth_page(title="Sign in to Acme", description="Acme SSO")
        def login(**context):
            return acme_layout(reflex_auth.default_login_page(**context))

        AuthPlugin(login_page=login)  # or login_page="my_app.pages.login"

    The route itself is not configurable here — it is the plugin's
    ``*_endpoint`` — and ``on_load`` never replaces the plugin's own on-load
    wiring: the plugin's handler (the callback / logout dispatcher) and the
    page guard run first, then the decorator's ``on_load`` events.

    These pages are open to anonymous visitors, but event handlers follow the
    plugin's ``auth`` default. On the login and callback pages, which load before
    the visitor has signed in, a state handler must be marked
    ``@reflex_auth.event(auth=False)``; a protected one is rejected with a
    ``ConfigError`` (a handler called inside a lambda is not checked). On the
    other two pages the auth gate redirects an anonymous visitor to the login
    page instead of running a protected handler, and after signing in the visitor
    returns to the page: on the logout page, that signs them out again. The
    callback page's events run before the sign-in completes, so they see no
    signed-in user.

    Args:
        title: The title of the page (as for ``rx.page``).
        description: The description of the page (as for ``rx.page``).
        image: The image of the page (as for ``rx.page``).
        meta: Additional meta tags to add to the page (as for ``rx.page``).
        on_load: Event handler(s) run when the page loads, after the plugin's
            own on-load handlers. State handlers need
            ``@reflex_auth.event(auth=False)`` to run for anonymous visitors.

    Returns:
        The decorator that records the metadata on the builder.
    """
    # An empty title, description or image is unset, as it is for rx.page.
    kwargs: dict[str, Any] = {
        name: value
        for name, value in (
            ("title", title),
            ("description", description),
            ("image", image),
        )
        if is_page_meta_set(value)
    }
    if meta is not None:
        kwargs["meta"] = meta
    if on_load is not None:
        kwargs["on_load"] = on_load

    def decorator(builder: _PageBuilderT) -> _PageBuilderT:
        setattr(builder, AUTH_PAGE_KWARGS_ATTR, kwargs)
        return builder

    return decorator


def get_auth_page_kwargs(builder: Callable[..., Any]) -> dict[str, Any]:
    """Return the page metadata an ``auth_page`` decorator recorded on a builder.

    Args:
        builder: A page builder (decorated or not).

    Returns:
        A fresh dict of the recorded ``add_page`` keyword arguments; empty when
        the builder is undecorated.
    """
    return dict(getattr(builder, AUTH_PAGE_KWARGS_ATTR, {}))


def default_forbidden_page(**context: Any) -> rx.Component:
    """Render the default 403 Forbidden page.

    Shown when an authenticated user tries to access a page they do not have
    permission to view.  Custom builders can replace this via
    ``AuthPlugin(forbidden_page=...)``.

    Args:
        **context: The page-builder context (unused; accepted for protocol
            compatibility).

    Returns:
        The forbidden page component.
    """
    return rx.center(
        rx.vstack(
            rx.heading("403", size="8"),
            rx.text(FORBIDDEN_MESSAGE),
            spacing="3",
            align="center",
        ),
        min_height="60vh",
    )


def default_login_page(
    *, providers: Sequence[type[OIDCAuthState]], **context: Any
) -> rx.Component:
    """Render the default login palette: one login button per provider.

    Even with a single provider the visitor lands on this page and clicks to
    start the flow, instead of being bounced to a third-party login
    automatically.

    Args:
        providers: The configured provider state classes.
        **context: The remaining page-builder context (unused).

    Returns:
        The login page component.
    """
    return rx.center(
        rx.vstack(
            rx.heading("Sign in", size="6"),
            *[provider.get_login_button() for provider in providers],
            spacing="5",
            align="center",
        ),
        min_height="60vh",
    )


def default_callback_page(
    *, providers: Sequence[type[OIDCAuthState]], **context: Any
) -> rx.Component:
    """Render the default callback page: a small authentication-loading view.

    Args:
        providers: The configured provider state classes.
        **context: The remaining page-builder context (unused).

    Returns:
        The callback page component.
    """
    return providers[0].get_authentication_loading_page()


def default_logout_page(
    *, providers: Sequence[type[OIDCAuthState]], **context: Any
) -> rx.Component:
    """Render the default logout page: a small authentication-loading view.

    Args:
        providers: The configured provider state classes.
        **context: The remaining page-builder context (unused).

    Returns:
        The logout page component.
    """
    return providers[0].get_authentication_loading_page()
