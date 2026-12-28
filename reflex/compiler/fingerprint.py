"""Stable fingerprints of page registrations, including factory arguments."""

from __future__ import annotations

import dataclasses
import functools
import hashlib
import marshal
import secrets
from types import CodeType, FunctionType, MethodType, ModuleType
from typing import TYPE_CHECKING, Any

from reflex_base.components.component import BaseComponent
from reflex_base.event import EventHandler
from reflex_base.utils.format import json_dumps
from reflex_base.vars import Var

if TYPE_CHECKING:
    from collections.abc import Iterable

    from reflex_base.plugins import PageDefinition
    from reflex_components_radix.plugin import RadixThemesPlugin

    from reflex.app import App


def _stable_value(value: Any) -> Any:
    """Describe a registration value without relying on object identity or repr.

    Args:
        value: A page field or captured value.

    Returns:
        A JSON-compatible, type-tagged description.

    Raises:
        TypeError: The registration cannot safely be reused.
    """
    if value is None or type(value) in (str, int, float, bool):
        return value
    if isinstance(value, Var):
        return ["var", str(value)]
    if isinstance(value, BaseComponent):
        return ["component", value.render()]
    if type(value) is EventHandler:
        # A bound event's frontend identity is its owning state and handler.
        # Its cached type hints and state class are process-local objects.
        return [
            "event",
            value.state_full_name,
            _stable_value(value.fn),
            _stable_value(value.event_actions),
        ]
    if type(value) is dict:
        return [
            "dict",
            [(_stable_value(k), _stable_value(v)) for k, v in value.items()],
        ]
    if type(value) in (list, tuple):
        return [type(value).__name__, [_stable_value(item) for item in value]]
    if isinstance(value, ModuleType):
        # Module files are tracked by the import graph.
        return ["module", value.__name__]
    if isinstance(value, functools.partial):
        return [
            "partial",
            _stable_value(value.func),
            _stable_value(value.args),
            _stable_value(value.keywords),
        ]
    if isinstance(value, MethodType):
        return ["method", _stable_value(value.__func__), _stable_value(value.__self__)]
    if isinstance(value, FunctionType):
        # A named page's body is already a per-page dependency. Anonymous
        # functions inside add_page calls are excluded from the entrypoint
        # slice and can have identical names. Include their code explicitly.
        code = value.__code__
        return [
            "function",
            value.__module__,
            value.__qualname__,
            hashlib.sha256(marshal.dumps(code, 2)).hexdigest()
            if code.co_name == "<lambda>" or "<locals>" in code.co_qualname
            else None,
            _stable_value(value.__defaults__),
            _stable_value(value.__kwdefaults__),
            [_stable_value(cell.cell_contents) for cell in value.__closure__ or ()],
        ]
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return [
            "record",
            type(value).__module__,
            type(value).__qualname__,
            [
                (field.name, _stable_value(getattr(value, field.name)))
                for field in dataclasses.fields(value)
            ],
        ]
    msg = "Opaque registration input"
    raise TypeError(msg)


def _registration_digest(page: PageDefinition) -> str:
    """Digest a registration or force a miss if it has no stable representation.

    Args:
        page: Page definition including its metadata and component.

    Returns:
        A SHA-256 digest, or a fresh nonce for opaque or cyclic registrations.
    """
    try:
        return hashlib.sha256(json_dumps(_stable_value(page)).encode()).hexdigest()
    except (TypeError, ValueError, RecursionError, AttributeError):
        # Repr can be identical across unrelated instances, and a constant
        # sentinel would match the previous build on the next reload.
        return secrets.token_hex(32)


def registration_digests(pages: Iterable[PageDefinition]) -> dict[str, str]:
    """Digest each page's registration before evaluating any pages.

    Args:
        pages: The page definitions.

    Returns:
        Each route's registration digest.
    """
    return {page.route: _registration_digest(page) for page in pages}


def _style_input(value: Any) -> Any:
    """Retain the target as well as the ordered contents of an app style.

    Args:
        value: A style key, mapping or property value.

    Returns:
        A stable description distinguishing inherited component creators.
    """
    if isinstance(value, type):
        return ["class", value.__module__, value.__qualname__]
    if isinstance(value, MethodType) and isinstance(value.__self__, type):
        # P.create and Div.create can be the same inherited function.
        return [
            "creator",
            _style_input(value.__self__),
            value.__module__,
            value.__qualname__,
        ]
    if isinstance(value, dict):
        # Style and Breakpoints are both dict subclasses.
        return [
            type(value).__module__,
            type(value).__qualname__,
            [(_style_input(k), _style_input(v)) for k, v in value.items()],
        ]
    return _stable_value(value)


def _factory_modules(factory: object) -> dict[str, str] | None:
    """Describe the imports visible to an app factory with only module globals.

    Args:
        factory: A wrapper or hydration fallback callable.

    Returns:
        Local names and module identities for simple factories. For closures,
        indirect data and re-exported helpers, None requests the full source
        dependency graph instead of guessing which import provided the value.
    """
    from reflex.compiler.analysis import _DYNAMIC_GLOBAL_NAMES

    if not isinstance(factory, FunctionType) or factory.__closure__:
        return None
    code = factory.__code__
    if not _DYNAMIC_GLOBAL_NAMES.isdisjoint(code.co_names) or any(
        isinstance(value, CodeType) for value in code.co_consts
    ):
        return None
    modules = {}
    for name in sorted(factory.__globals__.keys() & code.co_names):
        value = factory.__globals__[name]
        if not isinstance(value, ModuleType):
            return None
        modules[name] = value.__name__
    return modules


def _app_digests(app: App, radix: RadixThemesPlugin) -> dict[str, str]:
    """Snapshot resolved inputs that can also come from a page module.

    Args:
        app: The app before any page has been evaluated.
        radix: The resolved theme plugin, including the App(theme=...) override.

    Returns:
        Digests grouped by the output they affect. An opaque input prevents reuse.
    """
    from reflex_base.breakpoints import breakpoints_values

    from reflex.compiler.compiler import DEFAULT_TOASTER, _backend_sends_toast
    from reflex.compiler.page_results import wrap_digest
    from reflex.compiler.queries import fingerprint

    try:
        return {
            "style": fingerprint([_style_input(app.style), breakpoints_values]),
            "document": fingerprint([
                [wrap_digest(component) for component in app.head_components],
                app.html_lang,
                app.html_custom_attrs,
                app.scroll_restoration,
            ]),
            "theme": fingerprint([
                radix.enabled,
                wrap_digest(radix.theme) if radix.theme is not None else None,
                # Theme omits appearance from its render, but both the
                # context and the document use it for the initial color mode.
                _stable_value(getattr(radix.theme, "appearance", None)),
            ]),
            "wrappers": fingerprint([
                wrap_digest(app.toaster) if app.toaster is not None else None,
                # The default toaster is bundled when the backend sends a toast,
                # and plain notices take its place in an app with state: both
                # can change with no page changing.
                app.toaster is DEFAULT_TOASTER and _backend_sends_toast(app),
                app._state is not None,
                _stable_value(app.hydrate_fallback),
                _stable_value(app.app_wraps),
                _stable_value(app.extra_app_wraps),
            ]),
        }
    except (TypeError, ValueError, RecursionError, AttributeError):
        return {"opaque app input": secrets.token_hex(32)}


@dataclasses.dataclass(frozen=True, slots=True)
class Registrations:
    """Page and app inputs captured together before compilation mutates them."""

    pages: dict[str, str]
    app: dict[str, str] = dataclasses.field(default_factory=dict)
    factories: tuple[tuple[object, dict[str, str] | None], ...] = ()

    @classmethod
    def capture(cls, app: App, radix: RadixThemesPlugin) -> Registrations:
        """Fingerprint the effective app and all registered pages.

        Args:
            app: The current app.
            radix: The resolved Radix Themes plugin.

        Returns:
            The snapshot to use for validation and publication.
        """
        from reflex.compiler.queries import fingerprint

        factories = (
            *app.app_wraps.values(),
            *app.extra_app_wraps.values(),
            app.hydrate_fallback,
        )
        bindings = tuple(
            (factory, _factory_modules(factory))
            for factory in factories
            if callable(factory)
        )
        inputs = _app_digests(app, radix)
        inputs["factory imports"] = fingerprint([modules for _, modules in bindings])
        return cls(
            registration_digests(app._unevaluated_pages.values()), inputs, bindings
        )
