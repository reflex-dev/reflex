import importlib
import inspect
from functools import partial

import reflex as rx
from reflex.istate.manager import StateManager
from reflex.utils.imports import ImportVar

from reflex_docs.templates.docpage import docpage

from .api_reference_layout import generate_class_reference

# Classes that get a generated reference page. Where each page appears is
# decided by section_order below, not by this list. rx.Model is deliberately
# absent: it is deprecated since 0.9.2 and removed in 1.0.
modules = [
    rx.App,
    rx.Config,
    rx.State,
    StateManager,
    rx.Component,
    rx.ComponentState,
    rx.event.EventHandler,
    rx.event.EventSpec,
    rx.event.Event,
    rx.Var,
    ImportVar,
]

# The single source of truth for the order of the API reference section, by URL
# slug: related symbols are grouped as app setup, state, components, events and
# vars, followed by the standalone topic pages. Drives the docs sidebar, its
# prev/next chain, and the llms.txt index.
section_order = (
    "app",
    "config",
    "environment-variables",
    "state",
    "statemanager",
    "component",
    "componentstate",
    "event-triggers",
    "special-events",
    "eventhandler",
    "eventspec",
    "event",
    "var",
    "importvar",
    "var-system",
    "cli",
    "browser-storage",
    "browser-javascript",
    "plugins",
    "utils",
    "telemetry",
    "observability",
)

# Classes whose fields can be overridden via prefixed environment variables;
# the fields table gets an extra column listing each generated env var name.
env_var_prefixes = {rx.Config: "REFLEX_"}

from .env_vars import env_vars_doc


def public_class_name(cls: type) -> str:
    """Return the name users reach a class by, such as ``rx.State``.

    Search matches the identifier users type, so API reference titles lead
    with it, like component titles do.

    Args:
        cls: A documented class.

    Returns:
        The ``rx`` or ``rx.event`` attribute path, or the bare class name.
    """
    for namespace, prefix in ((rx, "rx"), (rx.event, "rx.event")):
        if getattr(namespace, cls.__name__, None) is cls:
            return f"{prefix}.{cls.__name__}"
    return cls.__name__


def _class_reference(
    module: str, name: str, env_var_prefix: str | None, public_name: str
) -> tuple[tuple[list[tuple[int, str]], str], rx.Component]:
    """Resolve a documented class during evaluation so the compiler tracks its module.

    Args:
        module: The defining module's import name.
        name: The top-level class name.
        env_var_prefix: Prefix for the class's environment variable overrides.
        public_name: The name users reach the class by.

    Returns:
        The table of contents with the class's documentation, and the page body.
    """
    cls = getattr(importlib.import_module(module), name)
    toc, body = generate_class_reference(
        cls, env_var_prefix=env_var_prefix, public_name=public_name
    )
    # Every class has an exported Markdown file, so its page can be copied.
    return (toc, inspect.getdoc(cls) or cls.__name__), body


pages = []
for cls in modules:
    title = cls.__name__
    public_name = public_class_name(cls)
    docs = partial(
        _class_reference,
        cls.__module__,
        title,
        env_var_prefixes.get(cls),
        public_name,
    )
    page_data = docpage(
        f"/api-reference/{title.lower()}/",
        title,
        source_path=inspect.getsourcefile(cls),
    )(docs)
    # Keep the short sidebar/nav label (e.g. "App"), but emit a descriptive HTML
    # <title> that leads with the public name (e.g. "rx.State") for search.
    page_data.title = title
    page_data.seo_title = f"{public_name} API Reference · Reflex Docs"
    pages.append(page_data)

pages.append(env_vars_doc)
