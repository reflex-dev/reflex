"""Default pages for the ``AuthPlugin`` friendly routes.

These builders render the pages registered at the login, logout, callback, and
forbidden endpoints when no custom builder is configured on the plugin. Custom
builders may call them to wrap the default content in their own layout.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

import reflex as rx
from reflex_auth.consts import FORBIDDEN_MESSAGE

if TYPE_CHECKING:
    from reflex_auth.oidc.state import OIDCAuthState

__all__ = [
    "default_callback_page",
    "default_forbidden_page",
    "default_login_page",
    "default_logout_page",
]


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
