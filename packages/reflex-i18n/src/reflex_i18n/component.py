"""The client components backing i18n (provider, per-route locale, hreflang)."""

from __future__ import annotations

import functools
import re
from collections.abc import Callable
from typing import Any

from reflex_base.components.component import Component
from reflex_base.components.memo import memo
from reflex_base.constants import CompileVars
from reflex_base.constants.compiler import MemoizationDisposition, MemoizationMode
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.plugins.base import get_plugin
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import LiteralVar, Var, VarData
from reflex_base.vars.function import FunctionStringVar, FunctionVar
from reflex_base.vars.number import ternary_operation
from reflex_components_core.base.fragment import Fragment

from .catalog import open_catalog_files
from .config import configured_locales, get_active_i18n_config, source_locale
from .runtime import current_locale, use_locale

# Outside the ErrorBoundary (55) so error fallback UI can translate too.
_PROVIDER_PRIORITY = 58


class I18nProvider(Component):
    """Provides the active locale and message catalog via React context.

    Implemented in the static web template ``utils/i18n.js``; pulled into the
    app shell automatically (via ``VarData.app_wraps``) whenever ``rx.t`` is
    used.
    """

    library = "$/utils/i18n"

    tag = "I18nProvider"

    # Fires with the locale a user picks through the provider (cookie mode only).
    on_locale_change: EventHandler[passthrough_event_spec(str)]

    # The locale the server resolved for this client, empty until the page has
    # hydrated (cookie mode only). The provider switches to it, so static text
    # follows whatever the server translates in.
    server_locale: Var[str]


@functools.cache
def _provider() -> I18nProvider:
    """The provider app wrap shared by every feature that needs it.

    In cookie mode it reports a client-side switch to ``I18nState`` so the
    server's locale follows, and follows a locale the server chose itself; the
    URL owns the locale otherwise.

    Returns:
        The provider for the configured plugin.
    """
    # Inline: the plugin module imports this one, and the state module
    # registers I18nState on import.
    from .plugin import I18nPlugin

    plugin = get_plugin(I18nPlugin)
    if plugin is None or plugin.routing is not None:
        return I18nProvider.create()

    from reflex.state import State

    from .state import I18nState

    return I18nProvider.create(
        on_locale_change=I18nState.set_locale,
        # The compiled initial state carries a placeholder until hydration.
        server_locale=ternary_operation(
            State.vars[CompileVars.IS_HYDRATED], I18nState.locale, LiteralVar.create("")
        ),
    )


@functools.cache
def hook_var_data(hook: str, target: str) -> VarData:
    """VarData calling a client runtime hook, with the provider in the app shell.

    Args:
        hook: The ``$/utils/i18n`` hook, e.g. ``useFormat``.
        target: What the hook's result is bound to: a name or a destructuring
            pattern such as ``[ t_, tp_ ]``.

    Returns:
        The VarData of a var reading what the hook binds.
    """
    return VarData(
        imports={"$/utils/i18n": [ImportVar(tag=hook)]},
        hooks={f"const {target} = {hook}()": None},
        app_wraps=((_PROVIDER_PRIORITY, _provider()),),
    )


def hook_value(name: str, hook: str, target: str) -> Var:
    """A value a client runtime hook binds, as a var.

    Args:
        name: The name ``target`` binds it to.
        hook: The ``$/utils/i18n`` hook.
        target: What the hook's result is bound to.

    Returns:
        The value as an untyped var, for the caller to cast.
    """
    return Var(_js_expr=name, _var_data=hook_var_data(hook, target))


def hook_function(name: str, var_type: Any, hook: str, target: str) -> FunctionVar:
    """A function a client runtime hook binds, as a callable var.

    Args:
        name: The name ``target`` binds it to.
        var_type: Its ``ReflexCallable`` type.
        hook: The ``$/utils/i18n`` hook.
        target: What the hook's result is bound to.

    Returns:
        The function as a callable var.
    """
    return FunctionStringVar.create(
        name, _var_type=var_type, _var_data=hook_var_data(hook, target)
    )


def runtime_or_source(
    name: str, var_type: Any, hook: str, target: str, source: FunctionVar
) -> FunctionVar:
    """The client runtime's function with an I18nPlugin, else its inline stand-in.

    Without an I18nPlugin there is no client runtime: ``source`` does the same in
    the locale the server uses then.

    Args:
        name: The name ``target`` binds the runtime's function to.
        var_type: Its ``ReflexCallable`` type.
        hook: The ``$/utils/i18n`` hook.
        target: What the hook's result is bound to.
        source: The inline function for an app without an I18nPlugin.

    Returns:
        The function as a callable var.
    """
    if get_active_i18n_config() is None:
        return source
    return hook_function(name, var_type, hook, target)


class LocaleRoute(Component):
    """Wraps a per-locale route with a fixed locale + static catalog.

    The static catalog import makes the language available synchronously during
    prerender (unlike the provider's default dynamic import).
    """

    library = "$/utils/i18n"

    tag = "LocaleRoute"

    # The locale this route renders in.
    locale: Var[str]

    # The statically-imported catalog module for ``locale``.
    catalog: Var[Any]


class LocalePage(Fragment):
    """A localized page sealed into a function component inside its ``LocaleRoute``.

    Without auto-memoization the compiler moves the page's Var hooks into the
    page function, which renders above ``LocaleRoute`` and so outside its
    catalog; as a snapshot boundary this keeps them below it.
    """

    _memoization_mode = MemoizationMode(
        disposition=MemoizationDisposition.ALWAYS, recursive=False
    )


class HreflangLinks(Component):
    """App-wrap emitting ``hreflang`` alternates + canonical for the route.

    Reads the current path and its config from ``$/i18n/index.js`` (no props).
    When every locale is prefixed, it also redirects an unprefixed URL to its
    default-locale address.
    """

    library = "$/utils/i18n"

    tag = "HreflangLinks"


class LanguageSwitcher(Component):
    """A language switcher: one ``<a>`` per locale (crawlable with URL routing)."""

    library = "$/utils/i18n"

    tag = "LanguageSwitcher"

    @staticmethod
    def _get_app_wrap_components() -> dict[tuple[int, str], Component]:
        """Pull in the provider so the switcher can read and set the locale.

        Returns:
            The provider app wrap.
        """
        # A page may use the switcher without any rx.t or rx.i18n formatting
        # var, neither of which would then drag the provider in.
        return {(_PROVIDER_PRIORITY, "I18nProvider"): _provider()}


def _memo_in_locale(
    component_fn: Callable[[], Component], locale: str
) -> Callable[[], Component]:
    """An ``rx.memo`` of a component built in a locale.

    Args:
        component_fn: The function building the component.
        locale: The locale to build it in.

    Returns:
        The memo, named after the function and the locale.
    """

    def body() -> Component:
        with use_locale(locale):
            return component_fn()

    suffix = re.sub(r"\W", "_", locale)
    body.__name__ = body.__qualname__ = f"{component_fn.__name__.strip('_')}_{suffix}"
    # The memo is compiled next to the function's own module.
    body.__module__ = component_fn.__module__
    return memo(body)


def memo_per_locale(
    component_fn: Callable[[], Component],
) -> Callable[[], Component]:
    """Compile a component once per locale instead of into every page.

    Each configured locale gets an ``rx.memo`` whose body is built in it, so
    ``gettext`` and ``localized_url`` in it translate and localize as on a page
    of that locale, which the body of a plain ``rx.memo``, built once outside
    any page, cannot. For a part every page of a locale shows the same way,
    such as a footer; it must not depend on the page it is shown on.

    Args:
        component_fn: The function building the component, without parameters.

    Returns:
        A function rendering the memo of the current locale.

    Raises:
        RuntimeError: If no I18nPlugin is configured yet, as the memos are
            created with the decorator, before any page is built.
    """
    name = component_fn.__name__
    if get_active_i18n_config() is None:
        msg = (
            f"memo_per_locale({name}) needs the I18nPlugin configured first; "
            "construct it in rxconfig.py before the module defining "
            f"{name} is imported."
        )
        raise RuntimeError(msg)
    # The compile cache rewrites a memo only with the modules defining it. Read
    # while the app is imported, the catalogs are inputs of the whole app.
    open_catalog_files((*configured_locales(), source_locale()))
    memos = {
        locale: _memo_in_locale(component_fn, locale) for locale in configured_locales()
    }

    def component() -> Component:
        """Render the memo of the locale the page is built in.

        Returns:
            The memo's component.

        Raises:
            RuntimeError: If the locale was configured after the decorator ran.
        """
        locale = current_locale()
        if (locale_memo := memos.get(locale)) is None:
            msg = (
                f"memo_per_locale({name}) has no memo for {locale!r}: the "
                "I18nPlugin's locales changed after it was decorated."
            )
            raise RuntimeError(msg)
        return locale_memo()

    return component
