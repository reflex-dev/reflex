"""Reconcile memo ownership and shared output files across page rebuilds."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from reflex.compiler import invalidation, page_cache

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable
    from typing import Literal

    from reflex.compiler.manifest import MemoRecord


def _module_source_file(module_name: str | None) -> str | None:
    """Resolve a loaded module's source file path.

    Args:
        module_name: The dotted module name.

    Returns:
        The resolved file path string, or None.
    """
    file = getattr(sys.modules.get(module_name or ""), "__file__", None)
    if not file:
        return None
    try:
        return str(Path(file).resolve())
    except OSError:
        return None


def memo_output_path(source_module: str | None) -> str | None:
    """Resolve the mirrored output file path for a user memo's source module.

    Args:
        source_module: The dotted module name that defined the memo.

    Returns:
        The absolute output path string, or None when the module can't be
        mirrored (unmirrored memos compile to one file per memo instead).
    """
    from reflex_base.utils import memo_paths

    from reflex.compiler import utils as compiler_utils

    segments = memo_paths.module_to_mirrored_segments(source_module)
    if segments is None:
        return None
    return compiler_utils.get_memo_module_path(segments)


def memo_file(tag: str) -> str:
    """The content-addressed file of an auto memo.

    Args:
        tag: The memo's export name, derived from its rendered body.

    Returns:
        The absolute output path string.
    """
    from reflex.compiler import utils as compiler_utils

    return compiler_utils.get_memo_component_path(tag)


def memo_state_entries(
    hasher: Callable[[str], page_cache.FileEntry | None],
    files: dict[str, page_cache.FileEntry],
    root: Path | None,
    routes: Collection[str],
    *,
    phase: Literal["all", "imports", "pages"] = "all",
    root_memos: set[tuple[str, str | None]] | None = None,
) -> dict[str, MemoRecord]:
    """Describe the user-memo output files the current registry demands.

    A mirrored module can contain definitions registered at import time
    and definitions registered by several pages. Keep the groups separate
    so that an all-hit rebuild need not execute any of those pages.

    Args:
        hasher: A memoized path -> :func:`page_cache.file_entry` function.
        files: File table extended with the closures' entries. Kept separate
            from the manifest's own table until the rebuild has finished
            validating against it (see :func:`disk_cache.update_manifest_for_misses`).
        root: Project root for the import-graph walk. None defaults to cwd.
        routes: Current page routes, or only the re-evaluated routes in the
            pages phase.
        phase: Collect the whole registry, import-time definitions, or only
            definitions registered by the evaluated pages.
        root_memos: Definitions created by the app root during a full build.

    Returns:
        Output paths mapped to source dependencies and definitions by owner.
    """
    from reflex_base.components.memo import MEMOS

    state: dict[str, MemoRecord] = {}
    for (name, source_module), definition in MEMOS.items():
        owner = definition.owner_route
        # A module imported lazily by a removed route can still be in
        # sys.modules and used by other pages. Its definition is available
        # before evaluation, just like an import-time registration.
        if owner is not None and owner not in routes:
            owner = None
        if (phase == "imports" and owner is not None) or (
            phase == "pages" and owner is None
        ):
            continue
        if source_module is None or (path := memo_output_path(source_module)) is None:
            continue
        entry: MemoRecord | None = state.get(path)
        if entry is None:
            module_file = _module_source_file(source_module)
            if module_file is None:
                continue
            deps: list[str] = []
            for dep in sorted(page_cache.module_py_dependencies(module_file, root)):
                dep_entry = hasher(dep)
                if dep_entry is not None:
                    files[dep] = dep_entry
                    deps.append(dep)
            entry = {
                "import_defs": [],
                "root_defs": [],
                "route_defs": {},
                "deps": deps,
            }
            state[path] = entry
        if owner is not None:
            keys = entry["route_defs"].setdefault(owner, [])
        elif root_memos and (name, source_module) in root_memos:
            keys = entry["root_defs"]
        else:
            keys = entry["import_defs"]
        keys.append([name, source_module])
    for entry in state.values():
        entry["import_defs"].sort()
        entry["root_defs"].sort()
        for keys in entry["route_defs"].values():
            keys.sort()
    return state


def include_memo_owners(routes: set[str], records: Iterable[MemoRecord]) -> None:
    """Include all pages needed to regenerate any shared module in full.

    A page may own definitions in several modules. Traverse each group once,
    including owners reached through another module.

    Args:
        routes: Routes to evaluate, extended in place.
        records: The previous build's memo files.
    """
    shared: dict[str, list[set[str]]] = {}
    for record in records:
        if len(record["route_defs"]) > 1:
            owners = set(record["route_defs"])
            for owner in owners:
                shared.setdefault(owner, []).append(owners)
    pending = list(routes)
    while pending:
        for owners in shared.get(pending.pop(), ()):
            if owners:
                pending.extend(owners - routes)
                routes.update(owners)
                # All routes in the group reference this same set. Avoid
                # traversing it again when another member leaves the queue.
                owners.clear()


class MemoChanges:
    """Reconcile import-owned memos first and route-owned memos after evaluation."""

    def __init__(
        self,
        manifest: dict[str, Any],
        root: Path,
        validator: page_cache.FileValidator,
        changed_hint: set[str] | None,
    ) -> None:
        """Check the import-time registry and find routes needed to refresh memos.

        Args:
            manifest: Previously published build.
            root: Project root.
            validator: Validator bound to the previous file table.
            changed_hint: Paths reported by the watcher, if known.
        """
        self._root = root
        self._hasher = page_cache.make_hasher()
        self._stored: dict[str, MemoRecord] = manifest["memo_files"]
        self.files: dict[str, page_cache.FileEntry] = {}
        self.entries = memo_state_entries(
            self._hasher, self.files, root, manifest["pages"], phase="imports"
        )
        # Routes and root factories only register their definitions when
        # evaluated. Keep them until the owner or the module needs rebuilding.
        for path, old in self._stored.items():
            if not (old["root_defs"] or old["route_defs"]):
                continue
            entry = self.entries.setdefault(
                path,
                {
                    "deps": old["deps"],
                    "import_defs": [],
                    "root_defs": [],
                    "route_defs": {},
                },
            )
            entry["route_defs"] = old["route_defs"]
            if root_defs := old["root_defs"]:
                entry["root_defs"] = root_defs
                # A previous in-process build may have left these registered.
                entry["import_defs"] = [
                    key for key in entry["import_defs"] if key not in root_defs
                ]
        self.dirty = invalidation.dirty_memo_paths(
            self.entries, self._stored, validator, changed_hint
        )
        self.owners = {
            route for path in self.dirty for route in self.entries[path]["route_defs"]
        }

    def finish(self, routes: set[str]) -> bool:
        """Replace the registrations of evaluated pages as a group.

        Args:
            routes: Routes evaluated in this build, including known co-owners.

        Returns:
            False if a new co-owner requires a previously skipped page, or
            an entire output disappeared and full-build pruning is needed.
        """
        if routes:
            for path, entry in self.entries.items():
                if not routes.isdisjoint(entry["route_defs"]):
                    # The page may capture new data without changing the key.
                    self.dirty.add(path)
                    entry["route_defs"] = {}
            registered = memo_state_entries(
                self._hasher, self.files, self._root, routes, phase="pages"
            )
            for path, fresh in registered.items():
                if (existing := self.entries.get(path)) is not None:
                    if existing["route_defs"]:
                        return False
                    fresh["import_defs"] = existing["import_defs"]
                self.entries[path] = fresh
                self.dirty.add(path)
        for path, old in self._stored.items():
            if old["root_defs"]:
                # Rewriting even one co-owner requires building the app root.
                if path in self.dirty:
                    return False
            elif path not in self.entries or not (
                self.entries[path]["import_defs"] or self.entries[path]["route_defs"]
            ):
                return False
        return True


def memo_defs_for_rewrite(
    memo_uses: dict[tuple[str, str | None], Any],
    dirty_paths: set[str],
    changed_files: set[str],
) -> list[Any]:
    """Return the definitions of the memo files a rebuild writes.

    User memo output is grouped one file per source module, so a rewrite
    must carry every definition landing in that file: every user ``@rx.memo``
    whose output file is being rewritten because its recorded memo state
    changed (``dirty_paths``, see :func:`invalidation.dirty_memo_paths`), or whose module
    file (a recorded page dependency) changed, which the pre-evaluation state
    can't see for modules imported inside a page function. Auto memos are one
    file each, so the recompiled pages' uses are written as they are.

    Args:
        memo_uses: The auto memos the recompiled pages use.
        dirty_paths: Output paths whose stored memo state no longer matches.
        changed_files: The recorded dependency files whose content changed.

    Returns:
        The memo definitions to compile, user memos first (matching the full
        compile's emit order).
    """
    from reflex_base.components.memo import MEMOS

    user_memos = [
        memo
        for (_, source_module), memo in MEMOS.items()
        if memo_output_path(source_module) in dirty_paths
        or _module_source_file(source_module) in changed_files
    ]
    return [*user_memos, *memo_uses.values()]


def reconcile_memo_files(
    manifest: dict[str, Any],
    miss_routes: set[str],
    miss_memo_keys: dict[str, list[str]],
    emitted: Iterable[str],
) -> None:
    """Update the memo file manifest and drop the auto memo files no page uses.

    Args:
        manifest: The loaded manifest, with the hit pages' entries.
        miss_routes: The recompiled routes.
        miss_memo_keys: The memo keys of each recompiled route, now.
        emitted: The memo files this rebuild wrote.
    """
    from reflex.compiler import utils as compiler_utils

    used = set(manifest["app_root"]["memo_keys"])
    for route, entry in manifest["pages"].items():
        used.update(
            miss_memo_keys[route] if route in miss_routes else entry["memo_keys"]
        )
    dropped = {
        memo_file(tag)
        for route in miss_routes
        for tag in manifest["pages"][route]["memo_keys"]
        if tag not in used
    }
    compiler_utils.reconcile_memo_manifest(emitted, dropped)
    for path in dropped:
        manifest["outputs"].pop(str(compiler_utils.resolve_path_of_web_dir(path)), None)
