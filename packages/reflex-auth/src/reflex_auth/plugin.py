"""The ``AuthPlugin``: secure-by-default auth wiring.

Registered in ``rx.Config(plugins=[...])``. The work is split across the real
compile lifecycle:

- ``pre_compile`` (no app): set the provider/endpoint registries, forward
  ``extra_scopes``, and run the secure-by-default protection sweep.
- ``post_compile`` (gets the app): install the per-event ``AuthMiddleware`` gate
  and the logout CSRF check.
- ``register_route`` (before any page is evaluated): add the friendly
  ``/login`` / ``/logout`` / ``/callback`` / ``/forbidden`` routes so they are
  compiled, and wire the provider registry so compile-time surfaces
  (``AuthUserState.name`` etc.) bind to the configured providers (page builders
  are evaluated before ``pre_compile`` runs). Each route takes its page
  metadata from its builder's ``reflex_auth.auth_page`` decoration.
"""

from __future__ import annotations

import dataclasses
import importlib
import os
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, cast

from reflex_base.utils.types import is_non_string_sequence

from reflex.plugins.base import Plugin
from reflex.utils.exceptions import ConfigError

if TYPE_CHECKING:
    from typing import Protocol, TypedDict

    from typing_extensions import Unpack

    import reflex as rx
    from reflex.components.component import Component
    from reflex.plugins.base import PostCompileContext, RegisterRouteContext
    from reflex_auth.audit import AuditHook
    from reflex_auth.oidc.state import OIDCAuthState
    from reflex_auth.types import AuthValue

    class PageBuilderContext(TypedDict):
        """The build context passed to an ``AuthPlugin`` page builder."""

        plugin: AuthPlugin
        providers: Sequence[type[OIDCAuthState]]

    class PageBuilder(Protocol):
        """A page-builder callable for an ``AuthPlugin`` friendly route.

        The build context is passed as keyword arguments. Take all of it with
        ``**context: Unpack[PageBuilderContext]``, or name the entries you need
        and add ``**context: Any`` to ignore the rest (as the default builders
        do).
        """

        __name__: str

        def __call__(self, **context: Unpack[PageBuilderContext]) -> Component:
            """Build the page.

            Args:
                **context: The build context.

            Returns:
                The page component.
            """
            ...


__all__ = ["AuthPlugin"]


@dataclasses.dataclass(frozen=True)
class _FriendlyPage:
    """One friendly route and the plugin's defaults for it."""

    # The ``AuthPlugin`` option that configures the builder, e.g. "login_page".
    option: str
    spec: PageBuilder | str | None
    default: PageBuilder
    route: str
    title: str
    # The plugin's own on-load handler for the route, if any.
    on_load: Any = None
    # Whether visitors are normally not signed in yet when they load the page.
    before_sign_in: bool = False


def _resolve_import_path(import_path: str) -> Any:
    """Resolve a ``module.attribute`` import path to the named object.

    Args:
        import_path: The dotted path, e.g. ``"my_app.auth.MyOIDCProvider"``.

    Returns:
        The resolved module attribute.
    """
    module_name, _, attr_name = import_path.rpartition(".")
    return getattr(importlib.import_module(module_name), attr_name)


def _as_list(on_load: Any) -> list[Any]:
    """Normalize an ``on_load`` value to a list, as ``rx.page`` reads it.

    Args:
        on_load: The ``on_load`` value: absent, one event, or a sequence of them.

    Returns:
        The events as a list (empty when ``on_load`` is None).
    """
    if on_load is None:
        return []
    return list(on_load) if is_non_string_sequence(on_load) else [on_load]


def _call_page_builder(
    fn: PageBuilder, **context: Unpack[PageBuilderContext]
) -> Component:
    """Call a page builder with the plugin build context.

    Args:
        fn: The page builder (custom or default).
        **context: The build context — ``plugin`` and ``providers``.

    Returns:
        The built page component.
    """
    return fn(**context)


class AuthPlugin(Plugin):
    """Secure-by-default OIDC auth plugin."""

    def __init__(
        self,
        *,
        auth: AuthValue = True,
        auth_providers: Sequence[type[OIDCAuthState] | str] | None = None,
        extra_scopes: Sequence[str] = (),
        login_endpoint: str = "/login",
        logout_endpoint: str = "/logout",
        auth_callback_endpoint: str = "/callback",
        forbidden_endpoint: str = "/forbidden",
        login_page: PageBuilder | str | None = None,
        logout_page: PageBuilder | str | None = None,
        callback_page: PageBuilder | str | None = None,
        forbidden_page: PageBuilder | str | None = None,
        audit: AuditHook | str | None = None,
    ) -> None:
        """Configure the plugin.

        Args:
            auth: The secure-by-default value applied to every untagged state
                field, computed var, event handler, and protected page. ``True``
                (the default) requires an authenticated user; ``False`` makes
                everything public; a callable runs as an org-wide authorization
                check (``check(ctx) -> bool | Awaitable[bool]``) after
                authentication succeeds. Explicit per-object ``reflex_auth.*(auth=...)``
                values always override this default. Page-level callable checks
                use this default too (the per-page ``auth=`` argument stays
                bool-only); an authenticated-but-unauthorized page visit is
                redirected to the forbidden endpoint.
            auth_providers: Provider State classes implementing the auth-provider
                Protocol, or ``"module.ClassName"`` import-path strings resolved
                lazily. Defaults to ``[GenericOIDCAuthState]``. The active
                provider is the first with valid ``userinfo``. Use strings in
                ``rxconfig.py``: provider modules cannot be imported there
                (they call ``get_config()`` at import, which loads rxconfig).
            extra_scopes: Forwarded to each provider via ``_set_extra_scopes``.
            login_endpoint: Route that renders the login palette / redirects.
            logout_endpoint: Route that chains the active provider's logout.
            auth_callback_endpoint: Route the IdP redirects back to; chains the
                initiating provider's ``auth_callback``. Register this exact URI
                with your IdP.
            forbidden_endpoint: Route shown when an authenticated user lacks
                permission to view a page.
            login_page: Custom builder for the login page component, or a
                ``"module.function"`` import-path string (use strings in
                ``rxconfig.py``). The builder receives the ``PageBuilderContext`` as
                keyword arguments — ``plugin`` (this plugin instance) and
                ``providers`` (the resolved provider classes); type it as a
                ``PageBuilder`` (take ``**context: Unpack[PageBuilderContext]``,
                or name the entries you need plus ``**context: Any``). Defaults to
                ``reflex_auth.pages.default_login_page``. Decorate the
                builder with ``reflex_auth.auth_page(...)`` to set the route's
                page metadata (``title``, ``description``, ``image``, ``meta``,
                ``on_load``) in place of the plugin's defaults; the route itself
                and the plugin's own ``on_load`` wiring stay plugin-owned. An
                import-path string is resolved when the app compiles, after the
                app module has been imported, so the builder's module may import
                from it.
            logout_page: Custom builder for the logout page component (same
                contract as ``login_page``). Defaults to ``default_logout_page``.
            callback_page: Custom builder for the auth-callback page component
                (same contract as ``login_page``). Defaults to
                ``default_callback_page``.
            forbidden_page: Custom builder for the forbidden page component (same
                contract as ``login_page``). Defaults to
                ``default_forbidden_page``.
            audit: An observe-only audit hook called as
                ``audit(action, outcome, context)`` for every auth lifecycle
                action (login started/completed, logout, token refresh, session
                expiry) and every access decision made by the event gate and
                the page guard (field/computed-var withholding is not audited).
                Sync and async callables are both accepted; the return value is
                ignored (the hook can never veto or alter a decision) and a
                raising hook is logged at ERROR while the auth flow proceeds.
                Hooks are awaited inline at the decision point, so they must be
                fast; heavy sinks (HTTP/DB) should enqueue internally and flush
                out-of-band — and note ``event_handler``/``allowed`` fires once
                per protected handler per event, so a busy app emits a lot of
                allows: filter by action/outcome before any I/O. The context's
                ``payload``/``userinfo`` are forwarded verbatim (may contain
                PII/secrets); redaction is the hook's responsibility. Accepts
                the callable or a ``"module.function"`` import-path string
                (use strings in ``rxconfig.py``, same reason as
                ``auth_providers``); strings resolve at compile time and a bad
                path fails startup rather than the first audited event. See
                ``reflex_auth.audit`` for the hook contract and a
                worked example. Defaults to ``None`` (auditing disabled).
        """
        # Providers resolve lazily: ``__init__`` runs while ``rxconfig`` is
        # still being assigned, and importing a provider here would pull in
        # modules that call ``get_config()`` before the config exists.
        self._auth_providers = (
            list(auth_providers) if auth_providers is not None else None
        )
        self.auth = auth
        self.extra_scopes = list(extra_scopes)
        self.login_endpoint = login_endpoint
        self.logout_endpoint = logout_endpoint
        self.auth_callback_endpoint = auth_callback_endpoint
        self.forbidden_endpoint = forbidden_endpoint
        self.login_page = login_page
        self.logout_page = logout_page
        self.callback_page = callback_page
        self.forbidden_page = forbidden_page
        # Resolved lazily like ``auth_providers``: an import-path string cannot
        # be imported while ``rxconfig.py`` is still being assigned.
        self._audit = audit

    @property
    def audit_hook(self) -> AuditHook | None:
        """The configured audit hook, or ``None`` when auditing is disabled.

        An import-path string is resolved (and cached) on first access, at
        wiring time — never during ``rxconfig.py`` assignment.
        """
        if isinstance(self._audit, str):
            self._audit = _resolve_import_path(self._audit)
        return self._audit

    def _validate_audit_config(self) -> None:
        """Resolve and validate the audit hook eagerly, at wiring time.

        A typo'd import path or a non-callable must fail startup with a clear
        message — resolved lazily it would surface (repeatedly, and fatally in
        ``snapshot_identity``'s pre-reset call) at the first audited action.

        Raises:
            ValueError: The ``audit=`` import path could not be resolved.
            TypeError: The resolved ``audit=`` value is not callable.
        """
        try:
            hook = self.audit_hook
        except Exception as resolve_error:
            msg = (
                f"AuthPlugin(audit={self._audit!r}) could not be resolved: "
                f"{resolve_error}"
            )
            raise ValueError(msg) from resolve_error
        if hook is not None and not callable(hook):
            msg = (
                "AuthPlugin(audit=...) must be a callable or a "
                f"'module.function' import-path string, got {hook!r}."
            )
            raise TypeError(msg)

    @property
    def auth_providers(self) -> list[type[OIDCAuthState]]:
        """The configured providers, defaulting to ``[GenericOIDCAuthState]``."""
        if self._auth_providers is None:
            from reflex_auth.enforcement import _default_providers

            resolved = _default_providers()
        else:
            resolved = [
                _resolve_import_path(p) if isinstance(p, str) else p
                for p in self._auth_providers
            ]
        # Cache so identity is stable across calls (sweeps, routes, registries).
        self._auth_providers = resolved
        return resolved

    def _wire_runtime(self) -> None:
        """Install the runtime enforcement wiring (idempotent).

        Sets the provider/endpoint registries and the secure-by-default
        ``auth`` value, forwards ``extra_scopes``, points the providers' OAuth
        redirect URI at the friendly callback, and runs the protection sweep.
        """
        from reflex_auth.enforcement import bind_auth_plugin
        from reflex_auth.mock import check_mock_auth_allowed

        # Validate before binding, so a misconfig fails without leaving the
        # enforcement layer pointing at a half-configured plugin.
        check_mock_auth_allowed()
        self._validate_provider_config()
        self._validate_audit_config()
        # Bind before the sweep: ``default_protect_state`` reads ``get_default_auth()``
        # and ``resolve_userinfo`` reads ``auth_providers`` through the plugin.
        bind_auth_plugin(self)
        self._point_providers_at_friendly_callback()

        if self.extra_scopes:
            for provider in self.auth_providers:
                provider._set_extra_scopes(self.extra_scopes)

        self._sweep_default_protection()
        self._reregister_auth_states()

    def _reregister_auth_states(self) -> None:
        """Re-register the auth framework states in the active registration context.

        State classes register their event handlers at class-creation time, into
        whatever ``RegistrationContext`` is active then. A context created later
        (a fresh test harness, dev hot reload) only sees states created after it,
        leaving the framework auth handlers (e.g. ``enforce_login``) unresolvable
        at event dispatch. Registration raises on a repeat, so only states the
        context doesn't know yet are added.
        """
        from reflex_base.registry import RegistrationContext

        from reflex_auth.oidc.state import IsIframedState
        from reflex_auth.page_guard import PageGuardState
        from reflex_auth.replay import PendingEventState
        from reflex_auth.routes import AuthRouteState
        from reflex_auth.user_state import AuthUserState

        reg_ctx = RegistrationContext.ensure_context()
        for state_cls in (
            PageGuardState,
            AuthRouteState,
            IsIframedState,
            AuthUserState,
            PendingEventState,
            *self.auth_providers,
        ):
            if state_cls.get_full_name() not in reg_ctx.base_states:
                RegistrationContext.register_base_state(state_cls)

    def pre_compile(self, **context: Any) -> None:
        """App-independent setup: registries, scope forwarding, protection sweep.

        ``pre_compile`` is NOT passed the app (and runs after pages are
        snapshotted), so it does no app-touching work. The gate is installed in
        ``post_compile`` and the routes are registered in ``register_route``.

        Args:
            **context: The reflex ``PreCompileContext`` (ignored here).
        """
        self._wire_runtime()

    def post_compile(self, **context: Unpack[PostCompileContext]) -> None:
        """Wire the runtime enforcement and install the per-event gate.

        ``post_compile`` runs unconditionally when the ASGI app is constructed
        (``App.__call__``), including backend-only processes started with
        ``REFLEX_SKIP_COMPILE``, where the compiler's ``pre_compile`` loop is
        skipped entirely. The full runtime wiring therefore happens here too
        (it is idempotent); relying on ``pre_compile`` alone would leave the
        production backend without field/var protection.

        Args:
            **context: The reflex ``PostCompileContext``.

        Raises:
            ValueError: If the app's API has not been initialized.
        """
        from reflex_auth.enforcement import AuthMiddleware, LogoutCSRFMiddleware

        self._wire_runtime()
        app = context["app"]
        app.add_middleware(AuthMiddleware())
        # Pass the raw route; the middleware applies the frontend-path prefix
        # lazily on first request.
        if (api := app._api) is None:
            msg = "The app has not been initialized."
            raise ValueError(msg)
        api.add_middleware(LogoutCSRFMiddleware, logout_endpoint=self.logout_endpoint)

    @staticmethod
    def _require_auth_app(app_type: type[rx.App]) -> None:
        """Fail fast when the app is a plain ``rx.App`` rather than ``reflex_auth.App``.

        The secure-by-default page guards are wired by ``reflex_auth.App``, and
        the plugin's own routes pass it ``auth=False``. Under a plain
        ``reflex.App`` pages would be left unguarded while the runtime
        enforcement is installed, so raise an actionable error instead.

        Args:
            app_type: The class of the app being compiled.

        Raises:
            ConfigError: When ``app_type`` is not a ``reflex_auth.App``.
        """
        # Imported lazily: ``reflex_auth.app`` imports this module at top level.
        from reflex_auth.app import App

        if not issubclass(app_type, App):
            msg = (
                "AuthPlugin requires the app to be a `reflex_auth.App`, but "
                "a plain `reflex.App` was used. Replace `reflex.App(...)` with "
                "`reflex_auth.App(...)`."
            )
            raise ConfigError(msg)

    def _sweep_default_protection(self) -> None:
        """Default-protect every field/var on each non-exempt state class.

        Records protection for non-exempt states and installs the delta filter so
        protected fields/vars are dropped from the delta for unauthorized callers.

        Iterates the states registered in the active ``RegistrationContext`` rather
        than walking the interpreter-global ``rx.State.__subclasses__()``. The
        registry is per-app, so the sweep stays scoped to this app's states and
        apps sharing an interpreter — including separate test harnesses — don't
        protect each other's states.
        """
        from reflex_base.registry import RegistrationContext

        from reflex_auth.enforcement import default_protect_state, install_delta_filter

        for state_cls in RegistrationContext.get().base_states.values():
            # Both callees no-op for exempt (framework) states.
            default_protect_state(state_cls)
            install_delta_filter(state_cls)

    def _validate_provider_config(self) -> None:
        """Fail when several providers would share the generic ``OIDC_*`` config.

        Each provider reads its issuer URI / client id from ``{PROVIDER}_*`` env
        vars, falling back to the shared ``OIDC_*`` keys (see
        ``ConfigMixin._get_config_value``). That fallback is a single-provider
        convenience: with two or more providers resolving the same required key
        through it, distinct identity providers silently collapse onto one
        issuer/client, and the misconfiguration surfaces far away as an opaque
        ``invalid_client`` error from the IdP. Catch it at wiring time instead,
        naming the offending providers and the exact var to set for each.

        Raises:
            ConfigError: When two or more providers resolve a required key only
                through the shared ``OIDC_*`` fallback.
        """
        providers = self.auth_providers
        if len(providers) < 2:
            return

        problems: list[str] = []
        for key in ("ISSUER_URI", "CLIENT_ID"):
            # Grouped by the shared key each provider falls back to: a provider
            # with no ``OIDC_*`` fallback of its own (Snowflake, Databricks)
            # never reads the generic one, whatever it holds.
            sharing: dict[str, list[tuple[type[OIDCAuthState], str]]] = {}
            for provider in providers:
                own_key, fallback_key = provider._env_keys(key)
                if not os.environ.get(fallback_key):
                    continue
                # A provider relies on the shared fallback when it has no
                # distinct key of its own (``__provider__ == "oidc"`` collapses
                # the two) or that key is unset/empty — matching the truthiness
                # ``_get_config_value`` and ``_issuer_uri`` apply at runtime.
                if own_key == fallback_key or not os.environ.get(own_key):
                    sharing.setdefault(fallback_key, []).append((provider, own_key))
            for fallback_key, group in sharing.items():
                if len(group) > 1:
                    fixes = ", ".join(
                        f"{provider.__name__} → {own_key}"
                        for provider, own_key in group
                    )
                    problems.append(f"{fallback_key}: shared by {fixes}")

        if problems:
            raise ConfigError(
                "Multiple auth providers fall back to the shared OIDC_* config, "
                "so distinct identity providers would use the same value. "
                + "; ".join(problems)
                + ". Set a provider-specific {PROVIDER}_{KEY} env var for each."
            )

    def _point_providers_at_friendly_callback(self) -> None:
        """Make every provider's OAuth redirect URI path the friendly callback.

        The redirect URI sent in the authorization request (and registered with
        the IdP) must be the plugin's ``auth_callback_endpoint``, where the
        dispatcher demuxes the response to the initiating provider.
        """
        for provider in self.auth_providers:
            provider._auth_callback_route = self.auth_callback_endpoint

    def _friendly_pages(self) -> tuple[_FriendlyPage, ...]:
        """Describe the friendly routes as currently configured.

        Returns:
            One entry per friendly route, in registration order.
        """
        from reflex_auth.pages import (
            default_callback_page,
            default_forbidden_page,
            default_login_page,
            default_logout_page,
        )
        from reflex_auth.routes import AuthRouteState

        return (
            _FriendlyPage(
                option="login_page",
                spec=self.login_page,
                default=default_login_page,
                route=self.login_endpoint,
                title="Login",
                before_sign_in=True,
            ),
            _FriendlyPage(
                option="callback_page",
                spec=self.callback_page,
                default=default_callback_page,
                route=self.auth_callback_endpoint,
                title="Auth Callback",
                on_load=AuthRouteState.do_callback,
                before_sign_in=True,
            ),
            _FriendlyPage(
                option="logout_page",
                spec=self.logout_page,
                default=default_logout_page,
                route=self.logout_endpoint,
                title="Logout",
                on_load=AuthRouteState.do_logout,
            ),
            _FriendlyPage(
                option="forbidden_page",
                spec=self.forbidden_page,
                default=default_forbidden_page,
                route=self.forbidden_endpoint,
                title="Forbidden",
            ),
        )

    @staticmethod
    def _resolve_page_builder(page: _FriendlyPage) -> PageBuilder:
        """Resolve a friendly page's configured spec to the builder callable.

        Args:
            page: The friendly page.

        Returns:
            The builder callable.

        Raises:
            ValueError: The import path could not be resolved.
            TypeError: The resolved value is not callable.
        """
        fn: Any = page.default if page.spec is None else page.spec
        if isinstance(fn, str):
            try:
                fn = _resolve_import_path(fn)
            except Exception as resolve_error:
                msg = (
                    f"AuthPlugin({page.option}={page.spec!r}) could not be "
                    f"resolved: {resolve_error}"
                )
                raise ValueError(msg) from resolve_error
        if not callable(fn):
            msg = (
                f"AuthPlugin({page.option}=...) must be a callable or a "
                f"'module.function' import-path string, got {fn!r}."
            )
            raise TypeError(msg)
        return cast("PageBuilder", fn)

    @staticmethod
    def _check_on_load_is_public(page: _FriendlyPage, on_load: Any) -> None:
        """Reject decorator events the auth gate would block before sign-in.

        On the login and callback pages the gate would answer a protected state
        handler with a redirect to the login page: the login page would keep
        redirecting to itself, and the callback page would be left while the
        sign-in is still in progress.

        Args:
            page: The friendly page.
            on_load: The decorator's ``on_load`` value.

        Raises:
            ConfigError: A state event handler is not public.
        """
        from reflex_auth.enforcement import is_exempt, resolve_auth

        if not page.before_sign_in:
            return
        for event in _as_list(on_load):
            handler = getattr(event, "handler", event)
            state = getattr(handler, "state", None)
            if (
                not isinstance(state, type)
                or is_exempt(state)
                or resolve_auth(handler) is False
            ):
                continue
            name = f"{state.__name__}.{handler.fn.__name__}"
            msg = (
                f"The reflex_auth.auth_page(on_load=...) event handler {name} of "
                f"the AuthPlugin {page.option} requires a signed-in user, but "
                "that page loads before the visitor has signed in. Mark the "
                "handler with @reflex_auth.event(auth=False)."
            )
            raise ConfigError(msg)

    def _add_friendly_page(self, add_page: Any, page: _FriendlyPage) -> None:
        """Add a friendly route through the route hook's ``add_page``.

        The builder is resolved now, when the app compiles: the app module has
        been imported by then, so an import-path string may name a module that
        imports from it. It is called lazily, when the page is evaluated.

        Metadata recorded on the builder by ``reflex_auth.auth_page`` replaces
        the plugin's defaults, except ``on_load``, which is appended: the
        plugin's own handler (the callback / logout dispatcher) always runs
        first, so the decoration can extend the route's on-load behavior but
        not replace it.

        Args:
            add_page: The ``add_page`` of the ``register_route`` context.
            page: The friendly page.
        """
        from reflex_auth.pages import get_auth_page_kwargs

        builder = self._resolve_page_builder(page)

        def component() -> Component:
            """Build the page.

            Returns:
                The page component.
            """
            return _call_page_builder(
                builder, plugin=self, providers=self.auth_providers
            )

        # Surface a meaningful name in duplicate-route errors (the signal a
        # user gets when trying to register their own page on a plugin route).
        component.__name__ = component.__qualname__ = page.default.__name__

        metadata = get_auth_page_kwargs(builder)
        extra_on_load = metadata.pop("on_load", None)
        kwargs: dict[str, Any] = {"title": page.title, **metadata}
        if page.on_load is not None:
            kwargs["on_load"] = page.on_load
        if extra_on_load is not None:
            self._check_on_load_is_public(page, extra_on_load)
            kwargs["on_load"] = [*_as_list(page.on_load), *_as_list(extra_on_load)]
        add_page(component, route=page.route, auth=False, **kwargs)

    def register_route(self, **context: Unpack[RegisterRouteContext]) -> None:
        """Register the friendly auth routes.

        ``/login`` renders a palette of login buttons (even with a single
        provider the visitor clicks to start the flow instead of being bounced
        to a third-party login automatically). ``/logout`` and ``/callback``
        chain the dispatcher, which resolves the active / initiating provider.
        ``/forbidden`` renders the denied page for authenticated users. Each
        provider's popup endpoints are registered too (the friendly callback
        replaces only the provider's own callback route). The rendered
        components honor the configured ``login_page`` / ``logout_page`` /
        ``callback_page`` / ``forbidden_page`` builders, and each route takes
        its page metadata from the builder's ``reflex_auth.auth_page``
        decoration when present.

        Args:
            **context: The reflex ``RegisterRouteContext``.

        Raises:
            ConfigError: When the app is not a ``reflex_auth.App``,
                ``auth_providers`` is empty, or a builder's ``on_load`` cannot
                run on its page.
        """
        from reflex_auth.enforcement import bind_auth_plugin

        self._require_auth_app(context["app_type"])
        # Reject an empty provider list before any page is evaluated: the
        # default callback and logout pages index ``providers[0]``.
        providers = self.auth_providers
        if not providers:
            msg = (
                "AuthPlugin was given an empty auth_providers list, but at least "
                "one provider is required. Omit auth_providers to use the default "
                "GenericOIDCAuthState, or pass one or more provider classes."
            )
            raise ConfigError(msg)
        # Bind early: page builders are evaluated before ``pre_compile`` runs, and
        # compile-time surfaces (``AuthUserState.name`` etc.) resolve
        # ``get_auth_providers()`` during page evaluation.
        bind_auth_plugin(self)
        self._point_providers_at_friendly_callback()

        add_page = context["add_page"]
        for page in self._friendly_pages():
            self._add_friendly_page(add_page, page)
        for provider in providers:
            provider._register_auth_endpoints(add_page)
