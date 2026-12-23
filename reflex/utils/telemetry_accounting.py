"""Post-compile accounting helpers for the ``compile`` telemetry event."""

from __future__ import annotations

import logging
import sys
from collections.abc import Iterable, Iterator
from typing import TYPE_CHECKING, TypedDict

from reflex_base.config import Config, get_config
from reflex_base.telemetry_context import _KNOWN_FEATURES, TelemetryContext
from reflex_components_core.core.upload import Upload

from reflex.istate.shared import SharedState
from reflex.istate.storage import (
    ClientStorageBase,
    Cookie,
    LocalStorage,
    SessionStorage,
)
from reflex.route import get_route_args
from reflex.utils import telemetry

logger = logging.getLogger(__name__)

__all__ = ["record_compile"]

if TYPE_CHECKING:
    from reflex_base.components.component import BaseComponent
    from reflex_base.telemetry_context import CompileTrigger, FeatureName
    from reflex_base.vars import Field

    from reflex.app import App
    from reflex.state import BaseState


class _StateStats(TypedDict):
    """Per-state structural statistics."""

    event_handlers_count: int
    vars_count: int
    backend_vars_count: int
    computed_vars_count: int
    depth_from_root: int


class _ExceptionInfo(TypedDict):
    """Sanitized exception descriptor (class name only, no message)."""

    type: str


class _CompileEventProperties(TypedDict):
    """Properties payload of the ``compile`` telemetry event."""

    plugins_enabled: list[str]
    plugins_disabled: list[str]
    pages_count: int
    component_counts: dict[str, int]
    states: list[_StateStats]
    features_used: dict[FeatureName, int]
    duration_ms: int
    trigger: CompileTrigger | None
    exception: _ExceptionInfo | None


def record_compile(app: App, ctx: TelemetryContext) -> None:
    """Build the compile-event payload and send it to PostHog.

    Any exception from payload assembly or sending is swallowed and logged
    so telemetry can never break a real compile.

    Args:
        app: The compiled application.
        ctx: The active telemetry context.
    """
    try:
        payload = _collect_compile_event_payload(app, ctx)
        telemetry.send("compile", properties=dict(payload))
    except Exception as exc:
        logger.debug(f"compile telemetry event failed: {exc!r}")


def _collect_compile_event_payload(
    app: App, ctx: TelemetryContext
) -> _CompileEventProperties:
    """Build the properties dict sent with the ``compile`` PostHog event.

    Args:
        app: The compiled application.
        ctx: The active telemetry context.

    Returns:
        The properties dict to send to PostHog.
    """
    config = get_config()
    user_states = list(_walk_states(app._state))
    return {
        "plugins_enabled": [p.__class__.__name__ for p in config.plugins],
        "plugins_disabled": [p.__name__ for p in config.disable_plugins],
        "pages_count": len(app._unevaluated_pages.keys() | app._pages.keys()),
        "component_counts": (
            app._cached_component_counts
            if app._cached_component_counts is not None
            else _count_components(app._pages.values())
        ),
        "states": [_collect_state_stats(s) for s in user_states],
        "features_used": _collect_features_used(app, config, user_states),
        "duration_ms": ctx.elapsed_ms(),
        "trigger": ctx.trigger,
        "exception": _sanitize_exception(ctx.exception),
    }


def _count_components(
    pages: Iterable[BaseComponent], *, classes: set[type] | None = None
) -> dict[str, int]:
    """Count component types across one or more component trees.

    Auto-memoized components live in the tree as dynamic
    ``MemoComponent_<Type>_<tag>_<hash>`` subclasses. Bucketing by
    the raw class name would explode telemetry cardinality (each handler hash
    produces a new key), so wrappers are counted under the user-authored
    component they stand in for, exposed via ``_wrapped_component_type``.

    Args:
        pages: Component-tree roots to walk.
        classes: Collect the component classes for dependency discovery in the same traversal.

    Returns:
        Mapping of component class name to occurrence count.
    """
    counts: dict[str, int] = {}
    stack: list[BaseComponent] = list(pages)
    while stack:
        node = stack.pop()
        node_cls = type(node)
        if classes is not None:
            classes.add(node_cls)
        wrapped = getattr(node_cls, "_wrapped_component_type", None)
        name = wrapped.__name__ if wrapped is not None else node_cls.__name__
        counts[name] = counts.get(name, 0) + 1
        if node.children:
            stack.extend(node.children)
    return counts


def _walk_states(root: type[BaseState] | None) -> Iterator[type[BaseState]]:
    """Yield user-authored state classes reachable from ``root``.

    Framework-internal states (those whose module lives under ``reflex.``) are
    skipped, but their user-defined subclasses are still yielded — ``SharedState``
    user classes hang off ``SharedStateBaseInternal``, so we descend through the
    internal node rather than pruning the subtree.

    Args:
        root: The root state class, or ``None`` when the app has no state.

    Yields:
        Every user-authored state class reachable through ``get_substates()``.
    """
    if root is None:
        return
    if root.is_user_defined():
        yield root
    for sub in root.get_substates():
        yield from _walk_states(sub)


def _collect_state_stats(state_cls: type[BaseState]) -> _StateStats:
    """Collect structural statistics for a single state class.

    Args:
        state_cls: The state class to inspect.

    Returns:
        A dict with field counts and depth-from-root.
    """
    depth = 0
    parent = state_cls.get_parent_state()
    while parent is not None:
        depth += 1
        parent = parent.get_parent_state()
    return {
        "event_handlers_count": len(state_cls.event_handlers),
        "vars_count": len(state_cls.vars),
        "backend_vars_count": sum(
            f._backend and f.is_var for f in state_cls.get_fields().values()
        ),
        "computed_vars_count": len(state_cls.computed_vars),
        "depth_from_root": depth,
    }


def _sanitize_exception(exc: BaseException | None) -> _ExceptionInfo | None:
    """Return a sanitized dict describing an exception, or ``None``.

    Only the exception class name is included. No message, no traceback,
    no cause/context chain, no file paths.

    Args:
        exc: The exception to sanitize, or ``None``.

    Returns:
        ``None`` when ``exc`` is ``None``, else ``{"type": <class name>}``.
    """
    if exc is None:
        return None
    return {"type": type(exc).__name__}


def _collect_features_used(
    app: App,
    config: Config,
    user_states: list[type[BaseState]],
) -> dict[FeatureName, int]:
    """Build the ``features_used`` snapshot for the compile event.

    Every known key ships with a count (zero by default) derived from a fresh
    walk of the live app, its states, the config, and class-level usage
    markers maintained by feature call sites (e.g. ``Upload.is_used``).

    Args:
        app: The compiled application.
        config: The active Reflex config.
        user_states: Pre-walked user state classes (shared with state stats).

    Returns:
        Dict of feature key -> invocation count.
    """
    features: dict[FeatureName, int] = dict.fromkeys(_KNOWN_FEATURES, 0)
    _walk_state_features(features, user_states)
    _walk_app_features(features, app)
    features["upload_count"] = int(Upload.is_used)
    features["db_model_count"] = _get_db_model_count()
    _record_config_attestations(features, config)
    return features


def _get_db_model_count() -> int:
    """Count nonempty model bases without importing the optional database stack.

    Returns:
        The number of nonempty registered model bases, including the shared
        SQLModel base for apps that have not loaded Reflex's model integration.
    """
    model_module = sys.modules.get("reflex.model")
    registry = getattr(model_module, "ModelRegistry", None)
    get_models = getattr(registry, "get_models", None)
    if get_models is not None:
        return len(get_models())

    # Reflex's default model shares SQLModel's metadata, counting as one base
    # regardless of how many tables an app has defined directly with SQLModel.
    sqlmodel_module = sys.modules.get("sqlmodel")
    sqlmodel_base = getattr(sqlmodel_module, "SQLModel", None)
    metadata = getattr(sqlmodel_base, "metadata", None)
    return int(metadata is not None and bool(metadata.tables))


_STATE_MANAGER_FEATURE: dict[str, FeatureName] = {
    "disk": "state_manager_disk",
    "memory": "state_manager_memory",
    "redis": "state_manager_redis",
}

_STORAGE_FEATURE: dict[type[ClientStorageBase], FeatureName] = {
    Cookie: "cookie_count",
    LocalStorage: "local_storage_count",
    SessionStorage: "session_storage_count",
}


def _walk_state_features(
    features: dict[FeatureName, int], user_states: list[type[BaseState]]
) -> None:
    """Derive per-state feature counts in one pass over user states.

    Args:
        features: The snapshot to populate.
        user_states: Pre-walked user state classes.
    """
    shared = background = 0
    for state_cls in user_states:
        if issubclass(state_cls, SharedState):
            shared += 1
        for handler in state_cls.event_handlers.values():
            if handler.is_background:
                background += 1
        fields = state_cls.get_fields()
        for name in state_cls.base_vars:
            key = _storage_feature_for_field(fields[name])
            if key is not None:
                features[key] += 1
    features["shared_state_count"] = shared
    features["background_event_handlers_count"] = background


def _walk_app_features(features: dict[FeatureName, int], app: App) -> None:
    """Derive per-app feature counts (dynamic routes, lifespan tasks).

    Args:
        features: The snapshot to populate.
        app: The compiled application.
    """
    features["dynamic_routes_count"] = sum(
        1 for route in app._unevaluated_pages if get_route_args(route)
    )
    user_tasks = 0
    for task in app.get_lifespan_tasks():
        module = getattr(task, "__module__", None) or ""
        if module != "reflex" and not module.startswith("reflex."):
            user_tasks += 1
    features["lifespan_tasks_count"] = user_tasks


def _record_config_attestations(
    features: dict[FeatureName, int], config: Config
) -> None:
    """Write config-derived feature counts (state-manager mode, CORS).

    Args:
        features: The snapshot to populate.
        config: The active Reflex config.
    """
    key = _STATE_MANAGER_FEATURE.get(config.state_manager_mode.value)
    if key is not None:
        features[key] = 1
    if tuple(config.cors_allowed_origins) != ("*",):
        features["cors_customized"] = 1


def _storage_feature_for_field(field: Field) -> FeatureName | None:
    """Return the feature key for a client-storage state field, or None.

    Mirrors ``BaseState._is_client_storage``: detected by an instance default
    or by a ``ClientStorageBase`` subclass annotation. User subclasses of
    ``Cookie`` / ``LocalStorage`` / ``SessionStorage`` are bucketed under
    their parent via an MRO walk.

    Args:
        field: A ``Field`` from ``state_cls.get_fields()``.

    Returns:
        The feature key, or ``None`` if the field isn't a client-storage var.
    """
    default = field.default
    if isinstance(default, ClientStorageBase):
        cls: type = type(default)
    elif isinstance(field.type_, type) and issubclass(field.type_, ClientStorageBase):
        cls = field.type_
    else:
        return None
    direct = _STORAGE_FEATURE.get(cls)
    if direct is not None:
        return direct
    for ancestor in cls.__mro__:
        feature = _STORAGE_FEATURE.get(ancestor)
        if feature is not None:
            return feature
    return None
