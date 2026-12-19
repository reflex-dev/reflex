"""Reconstruct frontend state from live modules and persisted page contributions."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import re
import sys
from operator import itemgetter
from typing import TYPE_CHECKING, Any

from reflex_base.client_state import _compile_declarations
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.plugins import Plugin
from reflex_base.registry import RegistrationContext
from reflex_base.utils.format import json_dumps

from reflex.compiler import page_cache

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Sequence
    from pathlib import Path

    from reflex_base.plugins import CompileContext, PageDefinition

    from reflex.app import App
    from reflex.compiler import utils as compiler_utils
    from reflex.compiler.compile_queries import CompileQueries
    from reflex.compiler.page_results import PageAnalysis


def client_state_defaults() -> dict[str, str]:
    """Fingerprint declarations from every rendered body, including memos.

    Returns:
        Client-state names mapped to digests of their declared defaults.
    """
    declarations = _compile_declarations.get()
    if not declarations:
        return {}
    return {
        name: hashlib.sha256(default.encode()).hexdigest()
        for name, (default, _) in declarations.items()
    }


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


def slice_digest(state_slice: object) -> str:
    """Hash a state slice for cheap equality.

    Args:
        state_slice: A :func:`state_slice` result (or None).

    Returns:
        A stable digest.
    """
    return hashlib.sha256(json_dumps(state_slice).encode()).hexdigest()


def page_state_digest(
    state_slice: dict[str, Any] | None, added_members: dict[str, Any] | None
) -> str:
    """Hash a page's contribution to the contexts file.

    Args:
        state_slice: The states the page defined (see :func:`state_slice`).
        added_members: The members it added to existing states.

    Returns:
        A stable digest.
    """
    return slice_digest(
        state_slice if added_members is None else [state_slice, added_members]
    )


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


#: Members a page added to states registered before it evaluated: for each
#: state, its new vars, its new event handlers, and those of the new vars that
#: ``State._evaluate`` named.
AddedMembers = dict[str, list[list[str]]]


def member_counts() -> dict[str, tuple[int, int]]:
    """Count the members of every registered state before a page evaluates.

    Returns:
        Each state's full name mapped to its numbers of vars and event handlers.
    """
    return {
        name: (len(cls.vars), len(cls.event_handlers))
        for name, cls in RegistrationContext.ensure_context().base_states.items()
    }


def members_added(before: dict[str, tuple[int, int]]) -> AddedMembers:
    """The members a page added to the states registered before it.

    A state's vars and event handlers only grow, in insertion order, so the
    page added those past the counts taken before it. ``State._evaluate``
    takes the first free name of a family, so its names depend on the pages
    evaluated before; it is the only way a page makes a var always dirty.

    Args:
        before: The :func:`member_counts` taken before the page.

    Returns:
        The added members of each state that has any.
    """
    states = RegistrationContext.ensure_context().base_states
    added: AddedMembers = {}
    for name, (n_vars, n_handlers) in before.items():
        cls = states[name]
        if len(cls.vars) == n_vars and len(cls.event_handlers) == n_handlers:
            continue
        new_vars = list(cls.vars)[n_vars:]
        added[name] = [
            new_vars,
            list(cls.event_handlers)[n_handlers:],
            [var for var in new_vars if var in cls._always_dirty_computed_vars],
        ]
    return added


def _take_members(
    snapshot: compiler_utils.ContextsSnapshot, members: AddedMembers
) -> dict[str, Any]:
    """Move a page's added members out of a snapshot into their own slice.

    Args:
        snapshot: Initial state, client storage and schema entries (mutated:
            the entries holding the members are replaced by copies without
            them).
        members: The page's added members.

    Returns:
        The members' initial values, client storage, schema items and the
        ``State._evaluate`` names, keyed by state.
    """
    from reflex.compiler import utils as compiler_utils

    initial, storage, schema = snapshot
    values: dict[str, dict[str, Any]] = {}
    stored: dict[str, dict[str, Any]] = {}
    items: dict[str, list[list[Any]]] = {}
    for state, (var_names, handlers, _) in members.items():
        keys = [name + FIELD_MARKER for name in var_names]
        if state in initial:
            remaining = initial[state] = dict(initial[state])
            if taken := {key: remaining.pop(key) for key in keys if key in remaining}:
                values[state] = taken
        for kind, entries in storage.items():
            for key in (f"{state}.{key}" for key in keys):
                if key in entries:
                    stored.setdefault(kind, {})[key] = entries.pop(key)
        if (entry := schema.get(state)) is not None:
            names = set(var_names).union(handlers)
            schema[state] = [
                entry[0],
                *(
                    [item for item in group if item[0] not in names]
                    for group in entry[1:3]
                ),
                [handler for handler in entry[3] if handler not in names],
            ]
            items[state] = [
                *(
                    [list(item) for item in group if item[0] in names]
                    for group in entry[1:3]
                ),
                [handler for handler in entry[3] if handler in names],
            ]
    return {
        # Serialized as the contexts file holds them (see ``state_slice``).
        "initial_state": json.loads(compiler_utils._serialize_initial_state(values)),
        "client_storage": stored,
        "schema": items,
        "evaluated": {state: m[2] for state, m in members.items() if m[2]},
    }


def split_added_members(
    snapshot: compiler_utils.ContextsSnapshot,
    added: dict[str, AddedMembers],
) -> tuple[compiler_utils.ContextsSnapshot, dict[str, dict[str, Any] | None]]:
    """Separate the members pages added to existing states from those states.

    What remains is each state as its own definition makes it, which is what
    module and page-defined state slices record. A page's additions are its
    own contribution, replayed by :func:`merge_page_states` when the page is
    reused without being evaluated.

    Args:
        snapshot: The contexts snapshot of this process's state tree.
        added: The members each evaluated page added (see :func:`members_added`).

    Returns:
        The snapshot without the added members, and each page's slice of
        them (None for a page that added none).
    """
    initial, storage, schema = snapshot
    rest = (
        dict(initial),
        {kind: dict(entries) for kind, entries in storage.items()},
        dict(schema),
    )
    return rest, {
        route: _take_members(rest, members) if members else None
        for route, members in added.items()
    }


def _put_members(
    snapshot: compiler_utils.ContextsSnapshot, members: dict[str, Any]
) -> None:
    """Add a page's members to a snapshot, keeping those already present.

    A page that adds a member only when it is missing adds nothing after an
    earlier page added it, so in page order the first addition wins.

    Args:
        snapshot: The snapshot being merged (mutated).
        members: A slice from :func:`split_added_members`.
    """
    initial, storage, schema = snapshot
    for state, values in members["initial_state"].items():
        # ``BaseState.dict`` orders a state's values by var name.
        initial[state] = dict(
            sorted(
                {**values, **initial.get(state, {})}.items(),
                key=lambda item: item[0].removesuffix(FIELD_MARKER),
            )
        )
    for kind, entries in members["client_storage"].items():
        merged = storage.setdefault(kind, {})
        for key, value in entries.items():
            merged.setdefault(key, value)
    for state, (base, computed, handlers) in members["schema"].items():
        entry = schema[state]
        schema[state] = [
            entry[0],
            *(
                sorted(
                    {item[0]: item for item in (*added, *group)}.values(),
                    key=itemgetter(0),
                )
                for group, added in ((entry[1], base), (entry[2], computed))
            ),
            sorted({*entry[3], *handlers}),
        ]


def merge_page_states(
    snapshot: compiler_utils.ContextsSnapshot,
    manifest: dict[str, Any],
    added: dict[str, dict[str, Any] | None],
) -> compiler_utils.ContextsSnapshot:
    """Combine live states with the stored contributions of the reused pages.

    In page order, each reused page contributes the states it defined and
    each page the members it added to existing states, as a full compile
    evaluating every page would.

    Args:
        snapshot: This process's states, without the members its evaluated
            pages added (see :func:`split_added_members`).
        manifest: The loaded manifest.
        added: The members each evaluated page added.

    Returns:
        The complete contexts snapshot.
    """
    initial, storage, schema = snapshot
    merged = (
        dict(initial),
        {kind: dict(entries) for kind, entries in storage.items()},
        dict(schema),
    )
    for route, entry in manifest["pages"].items():
        if route in added:
            members = added[route]
        else:
            if state_slice := entry["state_slice"]:
                merged[0].update(state_slice["initial_state"])
                for kind, entries in state_slice["client_storage"].items():
                    merged[1].setdefault(kind, {}).update(entries)
                merged[2].update(state_slice["schema"])
            members = entry["added_members"]
        if members:
            _put_members(merged, members)
    initial, storage, schema = merged
    # A full compile lists each state's own storage, then its substates' in
    # name order, which is the order of the states' full names.
    return (
        dict(sorted(initial.items())),
        {
            kind: dict(
                sorted(entries.items(), key=lambda item: item[0].rpartition(".")[0])
            )
            for kind, entries in storage.items()
        },
        schema,
    )


def _families(names: Iterable[str]) -> set[str]:
    """The name families ``State._evaluate`` draws names from.

    Args:
        names: Names it chose.

    Returns:
        The names without the underscores it appends to avoid a collision.
    """
    return {name.rstrip("_") for name in names}


def shifted_added_members(
    manifest: dict[str, Any], added: dict[str, AddedMembers]
) -> str | None:
    """Find an evaluated page whose added members other pages' records assumed.

    ``State._evaluate`` names a var after the vars added before it, so an
    evaluated page that draws different names from a family a reused page
    also draws from moves that page's names. A member an evaluated page no
    longer adds may be one a reused page relied on without adding it.

    Args:
        manifest: The loaded manifest.
        added: The members each evaluated page added.

    Returns:
        The first such evaluated route, or None.
    """
    families: dict[str, set[str]] = {}
    reused: dict[str, set[str]] = {}
    for route, entry in manifest["pages"].items():
        if route in added or not (members := entry["added_members"]):
            continue
        for state, names in members["evaluated"].items():
            families.setdefault(state, set()).update(_families(names))
        for state, groups in members["schema"].items():
            reused.setdefault(state, set()).update(_schema_names(groups))
    for route, live in added.items():
        recorded = manifest["pages"][route]["added_members"]
        if recorded and (
            _names_moved(recorded["evaluated"], live, families)
            or _members_dropped(recorded["schema"], reused)
        ):
            return route
    return None


def _names_moved(
    recorded: dict[str, list[str]],
    live: AddedMembers,
    families: dict[str, set[str]],
) -> bool:
    """Whether a page's ``State._evaluate`` names changed in a shared family.

    Args:
        recorded: The names the page drew when it was recorded, by state.
        live: The members it added now.
        families: The families the reused pages drew from, by state.

    Returns:
        True when a reused page's names may have moved.
    """
    for state, names in recorded.items():
        live_names = live[state][2] if state in live else []
        if names != live_names and _families([*names, *live_names]) & families.get(
            state, set()
        ):
            return True
    return False


def _members_dropped(
    recorded: dict[str, Sequence[list[Any]]], reused: dict[str, set[str]]
) -> bool:
    """Whether a member a page added is now missing from the state tree.

    Args:
        recorded: The schema slice the page added when it was recorded.
        reused: The members the reused pages add, by state.

    Returns:
        True when neither a reused page nor the live state has the member.
    """
    states = RegistrationContext.ensure_context().base_states
    for state, groups in recorded.items():
        cls = states.get(state)
        for name in _schema_names(groups):
            if name not in reused.get(state, ()) and (
                cls is None or (name not in cls.vars and name not in cls.event_handlers)
            ):
                return True
    return False


def _schema_names(groups: Sequence[list[Any]]) -> Iterator[str]:
    """The member names of an added-members schema slice.

    Args:
        groups: Base var items, computed var items and handler names.

    Yields:
        Each var and handler name.
    """
    base, computed, handlers = groups
    for item in (*base, *computed):
        yield item[0]
    yield from handlers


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


def hit_page_members(
    manifest: dict[str, Any], miss_routes: set[str]
) -> dict[str, set[str]]:
    """The members the manifest records as added by stateful pages that hit.

    A page that is not stateful may still record members: those it added in
    a process that did not evaluate the page that adds them first.

    Args:
        manifest: The loaded manifest.
        miss_routes: The recompiled routes.

    Returns:
        The names of the vars and event handlers the hit pages added, by state.
    """
    owned: dict[str, set[str]] = {}
    for route, entry in manifest["pages"].items():
        if (
            route not in miss_routes
            and entry["is_stateful"]
            and (added := entry["added_members"])
        ):
            for state, groups in added["schema"].items():
                owned.setdefault(state, set()).update(_schema_names(groups))
    return owned


def _adds_unowned_members(added: AddedMembers, owned: dict[str, set[str]]) -> bool:
    """Whether a page added a member that no hit page records.

    Args:
        added: The members the page added (see :func:`members_added`).
        owned: The members the hit pages added (see :func:`hit_page_members`).

    Returns:
        True when the page added a member of its own.
    """
    states = RegistrationContext.ensure_context().base_states
    for state, (var_names, handlers, _) in added.items():
        parent = states[state].get_parent_state()
        for name in (*var_names, *handlers):
            # A var added to a state is also added to the vars of its substates.
            if name not in owned.get(state, ()) and (
                parent is None or name not in parent.vars
            ):
                return True
    return False


def disown_hit_page_states(
    miss_ctx: CompileContext, manifest: dict[str, Any], miss_routes: set[str]
) -> None:
    """Leave a hit page's states and members to it when a recompiled page registers them.

    A module state is recorded by the page whose evaluation first imported
    its module, a member a page adds only if it is missing by the first page
    adding it. In a process that evaluates only the recompiled pages, one of
    them can do either first and would otherwise claim the state or member,
    marking itself stateful where a full compile would not.

    Args:
        miss_ctx: The compile context of the recompiled pages (mutated).
        manifest: The loaded manifest.
        miss_routes: The recompiled routes.
    """
    owned = hit_page_states(manifest, miss_routes)
    owned_members = hit_page_members(manifest, miss_routes)
    for route, names in list(miss_ctx.stateful_routes.items()):
        kept = [name for name in names if name not in owned]
        reads = miss_ctx.compiled_pages[route].source_files
        if kept or (
            isinstance(reads, page_cache.SourceReads)
            and _adds_unowned_members(reads.added_members, owned_members)
        ):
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


#: Whether this compile predicts the ``reflex.istate.dynamic`` state names of
#: the pages it does not re-evaluate, instead of re-evaluating every page that
#: defines such states (see :func:`rebuild._expand_miss_pages`). Only a caller
#: that can discard this process and compile again sets it; None means no
#: caller chose, and a cold compile tries it in a forked child (see
#: ``compile_daemon.compiled_in_predicting_child``).
predict_dynamic_names: bool | None = None


def set_dynamic_name_prediction(enabled: bool) -> None:
    """Predict dynamic state names in this process's compiles.

    A failed prediction raises :class:`DynamicStatePredictionError`; the
    caller then compiles again in a fresh process without prediction.

    Args:
        enabled: Whether to predict.
    """
    global predict_dynamic_names
    predict_dynamic_names = enabled


class DynamicStatePredictionError(Exception):
    """A predicted rebuild cannot finish correctly in this process.

    Either a re-evaluated page claimed other ``reflex.istate.dynamic`` names
    than recorded, which shifts the names of pages that were not
    re-evaluated, or a fallback would evaluate further pages out of page
    order. Compile again in a fresh process without prediction.
    """


def _module_state_files(state_names: Iterable[str], root: Path | None) -> set[str]:
    """Find the source files that define the given states, with their imports.

    Args:
        state_names: Full names of registered states.
        root: Project root for dependency discovery.

    Returns:
        First-party source files the states' definitions depend on.
    """
    roots = page_cache.first_party_roots(root)
    base_states = RegistrationContext.ensure_context().base_states
    sources = {
        str(path)
        for name in state_names
        if (path := page_cache._class_module_file(base_states[name], roots)) is not None
    }
    if not sources:
        return set()
    return page_cache._walk_import_closure(page_cache.build_import_graph(root), sources)


def changed_module_states(
    manifest: dict[str, Any],
    validator: page_cache.FileValidator,
    changed_hint: set[str] | None,
    graph: CompileQueries,
) -> list[str] | None:
    """Check import-time states before page evaluation registers additional ones.

    Args:
        manifest: Previous build.
        validator: Validator of recorded state modules.
        changed_hint: Paths reported by the watcher, if known.
        graph: Queries being verified this revision.

    Returns:
        Sorted live names if their membership or a source changed, else None.
    """
    owned = hit_page_states(manifest, set())
    live = sorted(
        name
        for name in RegistrationContext.ensure_context().base_states
        if name not in owned
    )
    recorded = manifest["module_states"]
    paths = recorded["files"]
    if (
        live == recorded["names"]
        and (
            (changed_hint is not None and changed_hint.isdisjoint(paths))
            or validator.unchanged(paths)
        )
        and graph.reuse("module", graph.sources(paths, manifest["files"]))
    ):
        return None
    return live


def dynamic_module_states(names: Iterable[str]) -> list[str]:
    """Find import-time dynamic states that can shift every page's names.

    Args:
        names: Sorted full state names.

    Returns:
        The names in the dynamic state module.
    """
    import reflex.istate.dynamic as istate_dynamic

    base_states = RegistrationContext.ensure_context().base_states
    return [
        name
        for name in names
        if base_states[name].__module__ == istate_dynamic.__name__
    ]


def record_module_states(
    state_names: Iterable[str],
    hasher: Callable[[str], page_cache.FileEntry | None],
    files: dict[str, page_cache.FileEntry],
    root: Path | None,
) -> dict[str, list[str]]:
    """Record the states importing the app registers, and their source files.

    They belong to no page, so the contexts file depends on them directly.

    Args:
        state_names: Full names of the import-time states.
        hasher: A memoized path -> file-entry function.
        files: The manifest file table, extended with the source files.
        root: Project root for dependency discovery.

    Returns:
        ``{"names": [...], "files": [...], "dynamic": [...]}``.
    """
    names = sorted(state_names)
    recorded = []
    for path in sorted(_module_state_files(names, root)):
        if (entry := hasher(path)) is not None:
            files[path] = entry
            recorded.append(path)
    return {"names": names, "files": recorded, "dynamic": dynamic_module_states(names)}


_NAME_SUFFIX = re.compile(r"_\d+$")


def _claims_by_family(claims: Iterable[Sequence[str]]) -> dict[str, list[list[str]]]:
    """Group dynamic state name claims by the name family they draw from.

    A local state takes the first free name among its class name and its
    ``_<n>`` suffixes, so it competes with every claim whose name or request
    has the same stem. A ``ComponentState`` instance draws from its class's
    counter; its request is the dotted class path, which no class name has.

    Args:
        claims: ``[name, requested]`` pairs (see :func:`dynamic_claims`).

    Returns:
        The claims of each family, in order.
    """
    families: dict[str, list[list[str]]] = {}
    for name, requested in claims:
        for family in {_NAME_SUFFIX.sub("", name), _NAME_SUFFIX.sub("", requested)}:
            families.setdefault(family, []).append([name, requested])
    return families


def shifting_dynamic_claims(
    manifest: dict[str, Any], analyses: dict[str, PageAnalysis]
) -> str | None:
    """Find a re-evaluated page whose claims could shift other pages' names.

    Names in a family are handed out in evaluation order, so a re-evaluated
    page changing its claims in a family moves the names of later pages in
    that family. Pages that were not re-evaluated keep their recorded names,
    which is exact only when no family they use changed.

    Args:
        manifest: The loaded manifest.
        analyses: Current results from the re-evaluated pages.

    Returns:
        The first re-evaluated route that changed a shared family, or None.
    """
    shared = {
        family
        for route, entry in manifest["pages"].items()
        if route not in analyses
        for family in _claims_by_family(entry["dynamic_claims"])
    }
    for route in analyses:
        recorded = _claims_by_family(manifest["pages"][route]["dynamic_claims"])
        live = _claims_by_family(analyses[route].dynamic_claims)
        if any(
            live.get(family) != recorded.get(family)
            for family in (live.keys() | recorded.keys()) & shared
        ):
            return route
    return None


_INSTANCE_NUMBER = re.compile(r"_n(\d+)$")


def numbers_before_miss_pages(
    pages: Sequence[PageDefinition], manifest: dict[str, Any], miss_routes: set[str]
) -> dict[str, dict[str, int]]:
    """The highest ``ComponentState`` numbers kept pages drew before each miss.

    Args:
        pages: All current page definitions (in compile order).
        manifest: The loaded manifest.
        miss_routes: Routes re-evaluated in this rebuild.

    Returns:
        For each re-evaluated route, the dotted ``ComponentState`` class path
        mapped to the highest instance number drawn by an earlier kept page.
    """
    numbers: dict[str, int] = {}
    before: dict[str, dict[str, int]] = {}
    for page in pages:
        if page.route in miss_routes:
            if numbers:
                before[page.route] = dict(numbers)
            continue
        # A ComponentState claim requests its dotted class path; a local
        # state's request is a bare class name.
        for name, requested in manifest["pages"][page.route]["dynamic_claims"]:
            if "." in requested and (match := _INSTANCE_NUMBER.search(name)):
                numbers[requested] = max(numbers.get(requested, 0), int(match[1]))
    return before


def _resolve_class_path(path: str) -> Any:
    """Look up a loaded class by its dotted ``module.qualname`` path.

    Args:
        path: The dotted path.

    Returns:
        The object at the path, or None.
    """
    parts = path.split(".")
    for split in range(len(parts) - 1, 0, -1):
        if (obj := sys.modules.get(".".join(parts[:split]))) is not None:
            for part in parts[split:]:
                obj = getattr(obj, part, None)
            return obj
    return None


@dataclasses.dataclass(frozen=True, slots=True)
class ComponentStateNumbersPlugin(Plugin):
    """Advance ``ComponentState`` counters before each re-evaluated page.

    Instance numbers are handed out in page order and only grow. Before a
    re-evaluated page, a full compile's counter is past every number drawn
    by the earlier pages: the kept ones (recorded) and the re-evaluated ones
    (drawn live in this rebuild).
    """

    numbers_before: dict[str, dict[str, int]]

    def eval_page(
        self, page_fn: Any, /, *, page: PageDefinition, **kwargs: Any
    ) -> None:
        """Advance the counters to the numbers kept pages drew before this page.

        Args:
            page_fn: The page function (unused).
            page: The page about to be evaluated.
            kwargs: Other hook arguments (unused).
        """
        from reflex.state import ComponentState

        for path, number in self.numbers_before.get(page.route, {}).items():
            cls = _resolve_class_path(path)
            if (
                isinstance(cls, type)
                and issubclass(cls, ComponentState)
                and cls._per_component_state_instance_count < number
            ):
                cls._per_component_state_instance_count = number


def route_dropping_a_shared_state(
    manifest: dict[str, Any], miss_routes: Iterable[str]
) -> str | None:
    """Find a recompiled page whose recorded module state is gone.

    A page records the states its evaluation registered first. Another page
    using the same module state recorded none, so when the first page stops
    registering it, only a full compile keeps it. A local state belongs to
    its page alone.

    Args:
        manifest: The loaded manifest.
        miss_routes: The recompiled routes.

    Returns:
        The first such route, or None.
    """
    import reflex.istate.dynamic as istate_dynamic

    local_prefix = istate_dynamic.__name__.replace(".", "___") + "___"
    live = RegistrationContext.ensure_context().base_states
    for route in miss_routes:
        entry = manifest["pages"][route]
        if not entry["state_slice"]:
            continue
        for name in entry["state_slice"]["schema"]:
            if name not in live and not name.rpartition(".")[2].startswith(
                local_prefix
            ):
                return route
    return None


def claim_recorded_dynamic_names(
    manifest: dict[str, Any], miss_routes: set[str]
) -> None:
    """Reserve the dynamic state names of the pages that are not re-evaluated.

    A local state takes the first free name for its class name, so with these
    reserved a re-evaluated page takes the suffix it has in a full compile
    whenever its own claims are unchanged.

    Args:
        manifest: The loaded manifest.
        miss_routes: Routes re-evaluated in this rebuild.
    """
    import reflex.istate.dynamic as istate_dynamic

    for route, entry in manifest["pages"].items():
        if route in miss_routes:
            continue
        for name, _ in entry["dynamic_claims"]:
            if not hasattr(istate_dynamic, name):
                setattr(istate_dynamic, name, None)
