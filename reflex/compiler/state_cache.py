"""Reconstruct frontend state from live modules and persisted page contributions."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Any

from reflex_base.registry import RegistrationContext
from reflex_base.utils.format import json_dumps

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from reflex_base.plugins import CompileContext

    from reflex.app import App
    from reflex.compiler import utils as compiler_utils


def state_slice(
    state_names: Sequence[str],
    initial_state: dict[str, Any],
    client_storage: dict[str, dict[str, Any]],
    schema_entries: dict[str, list[Any]],
) -> dict[str, Any]:
    """Extract some states' contribution to the compiled contexts file.

    A state's contribution is exactly its initial-state entry, its
    client-storage entries and its frontend schema entry (see
    ``templates.context_template``). Persisting the slice, not just a
    fingerprint, lets an incremental rebuild re-emit the contexts file for
    pages it did not evaluate (states only registered while their page
    evaluates, e.g. exec'd docs demos) without evaluating them.

    Args:
        state_names: Full names of the states to slice.
        initial_state: The complete initial-state mapping (full name -> vars).
        client_storage: The compiled client-storage mapping per storage kind.
        schema_entries: The frontend schema entries (full name -> entry).

    Returns:
        ``{"initial_state": {...}, "client_storage": {kind: {...}},
        "schema": {...}}``.
    """
    from reflex.compiler import utils as compiler_utils

    names = sorted(state_names)
    prefixes = tuple(f"{name}." for name in names)
    return {
        # Serialized as the contexts file holds them: a component value's code
        # depends on whether its library is bundled, which serializing does.
        "initial_state": {
            name: json.loads(
                compiler_utils._serialize_initial_state({name: initial_state[name]})
            )[name]
            for name in names
            if name in initial_state
        },
        "client_storage": {
            kind: {k: v for k, v in entries.items() if k.startswith(prefixes)}
            for kind, entries in client_storage.items()
        },
        "schema": {
            name: schema_entries[name] for name in names if name in schema_entries
        },
    }


def slice_digest(state_slice: dict[str, Any] | None) -> str:
    """Hash a state slice for cheap equality.

    Args:
        state_slice: A :func:`state_slice` result (or None).

    Returns:
        A stable digest.
    """
    return hashlib.sha256(json_dumps(state_slice).encode()).hexdigest()


def contexts_snapshot(app: App | None) -> compiler_utils.ContextsSnapshot | None:
    """Capture the state-tree inputs of the contexts file.

    Args:
        app: The app being compiled (absent in bare compile contexts).

    Returns:
        The contexts snapshot of the app's state tree, or None when there is
        no state tree.
    """
    if app is None or app._state is None:
        return None
    from reflex.compiler import utils as compiler_utils

    return compiler_utils.compile_contexts_snapshot(app._state)


def module_digest(
    names: Sequence[str], snapshot: compiler_utils.ContextsSnapshot | None
) -> str:
    """Fingerprint the import-time contribution to the frontend state tree.

    Args:
        names: Import-time state names.
        snapshot: Live frontend state, when the app has one.

    Returns:
        A digest including defaults, storage, and frontend schema.
    """
    return slice_digest(state_slice(names, *snapshot) if snapshot is not None else None)


def with_hit_state_slices(
    snapshot: compiler_utils.ContextsSnapshot,
    manifest: dict[str, Any],
    miss_routes: set[str],
) -> compiler_utils.ContextsSnapshot:
    """Merge the stored contexts contributions of the stateful hit pages.

    Args:
        snapshot: The contexts snapshot of this process's state tree.
        manifest: The loaded manifest.
        miss_routes: Routes recompiled in this rebuild (their states are live).

    Returns:
        The snapshot of the live states plus the hit pages' stored states.
    """
    live_initial, live_storage, live_schema = snapshot
    initial = dict(live_initial)
    storage = {kind: dict(entries) for kind, entries in live_storage.items()}
    schema_entries = dict(live_schema)
    for route, entry in manifest["pages"].items():
        if route in miss_routes or not (state_slice := entry["state_slice"]):
            continue
        initial.update(state_slice["initial_state"])
        for kind, entries in state_slice["client_storage"].items():
            storage.setdefault(kind, {}).update(entries)
        schema_entries.update(state_slice["schema"])
    return dict(sorted(initial.items())), storage, schema_entries


def hit_page_states(manifest: dict[str, Any], miss_routes: set[str]) -> set[str]:
    """The states the manifest records as defined by pages that hit.

    Args:
        manifest: The loaded manifest.
        miss_routes: The recompiled routes.

    Returns:
        The full names of the hit pages' states.
    """
    return {
        name
        for route, entry in manifest["pages"].items()
        if route not in miss_routes and (state_slice := entry["state_slice"])
        for name in state_slice["schema"]
    }


def disown_hit_page_states(
    miss_ctx: CompileContext, manifest: dict[str, Any], miss_routes: set[str]
) -> None:
    """Leave a hit page's states to it when a recompiled page registers them.

    A module state is recorded by the page whose evaluation first imported
    its module. In a process that evaluates only the recompiled pages, one
    of them can import that module first and would otherwise claim the
    state, marking itself stateful where a full compile would not.

    Args:
        miss_ctx: The compile context of the recompiled pages (mutated).
        manifest: The loaded manifest.
        miss_routes: The recompiled routes.
    """
    owned = hit_page_states(manifest, miss_routes)
    for route, names in list(miss_ctx.stateful_routes.items()):
        if kept := [name for name in names if name not in owned]:
            miss_ctx.stateful_routes[route] = kept
        else:
            del miss_ctx.stateful_routes[route]


def dynamic_claims(defined_states: Iterable[str]) -> list[list[str]]:
    """The ``reflex.istate.dynamic`` names a page's states took, in order.

    Each name is paired with what was requested: a local state's class name,
    or the ``ComponentState`` a per-instance state was created from. A page
    making the same claims as recorded took the names a full compile gives it.

    Args:
        defined_states: Full names of the states the page defined.

    Returns:
        ``[name, requested]`` pairs in definition order.
    """
    import reflex.istate.dynamic as istate_dynamic

    base_states = RegistrationContext.ensure_context().base_states
    claims = []
    for full_name in defined_states:
        cls = base_states[full_name]
        if cls.__module__ != istate_dynamic.__name__:
            continue
        requested = cls.__dict__.get("__original_name__")
        if requested is None:
            origin = cls.__bases__[0]
            requested = f"{origin.__module__}.{origin.__qualname__}"
        claims.append([cls.__name__, requested])
    return claims
