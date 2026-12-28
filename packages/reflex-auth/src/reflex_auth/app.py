"""The app class whose pages can require a signed-in user."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

import reflex as rx
from reflex import constants
from reflex.plugins.base import get_plugin
from reflex_auth.plugin import AuthPlugin
from reflex_auth.types import _UNSET, AUTH_ATTR

if TYPE_CHECKING:
    from reflex.app import ComponentCallable, _PreparedPage
    from reflex.components.component import Component
    from reflex.event import EventType
    from reflex.vars import Var


class App(rx.App):
    """A Reflex app that guards its pages for the ``AuthPlugin``.

    With an ``AuthPlugin`` configured every page follows the plugin's
    secure-by-default ``auth`` unless the page says otherwise.
    """

    def __post_init__(self):
        """Record whether an ``AuthPlugin`` is configured, then initialize."""
        # Fixed at construction; read by every page registration.
        self._has_auth_plugin = get_plugin(AuthPlugin) is not None
        super().__post_init__()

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
        *,
        auth: bool | None = None,
    ):
        """Add a page to the app, optionally requiring a logged-in user.

        A page-level ``auth`` always takes precedence over the
        ``AuthPlugin(auth=...)`` default. Pages already wrapped by
        ``reflex_auth.page`` carry their own guard and are left untouched.

        Args:
            component: The component to display at the page.
            route: The route to display the component at.
            title: The title of the page.
            description: The description of the page.
            image: The URL of the page's og:image preview, none if empty.
            on_load: The event handler(s) that will be called each time the page load.
            meta: The metadata of the page.
            context: Values passed to page for custom page-specific logic.
            auth: ``True`` to require login (regardless of the configured
                default), ``False`` for a public page, or ``None`` (the default)
                to follow the configured ``AuthPlugin`` default, which applies
                only when an ``AuthPlugin`` is configured.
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
                auth=auth,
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
        auth: bool | None = None,
    ) -> _PreparedPage:
        """Validate and normalize a page, prepending the guard its ``auth`` implies.

        Args:
            component: The component to display at the page.
            route: The route to display the component at.
            title: The title of the page.
            description: The description of the page.
            image: The URL of the page's og:image preview, none if empty.
            on_load: The event handler(s) called each time the page loads.
            meta: The metadata of the page.
            context: Values passed to page for custom page-specific logic.
            auth: The page-level auth value, as for ``add_page``.

        Returns:
            The validated page descriptor and its dynamic route arguments.
        """
        # A page wrapped by ``reflex_auth.page`` already carries its guard (and
        # tags the component with ``_auth``, possibly ``None``); skip so the
        # compiler's replay through ``add_page`` does not prepend a second guard.
        already_guarded = getattr(component, AUTH_ATTR, _UNSET) is not _UNSET
        # Explicit ``auth=True`` always guards (even with no plugin); the
        # unspecified default (``auth=None``) only guards under a plugin.
        if not already_guarded and (auth is True or self._has_auth_plugin):
            # Lazy: importing page_guard defines PageGuardState, which must not
            # join the state tree of apps that never enable auth.
            from reflex_auth.page_guard import prepend_page_guard

            page_kwargs: dict[str, Any] = {"on_load": on_load}
            prepend_page_guard(page_kwargs, auth)
            on_load = page_kwargs["on_load"]
        return super()._prepare_page(
            component, route, title, description, image, on_load, meta, context
        )
