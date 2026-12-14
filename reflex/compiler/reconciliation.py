"""Reconcile memo ownership and shared output files across page rebuilds."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from reflex.compiler import invalidation, page_cache

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable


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
    include_owner: Callable[[str | None], bool],
) -> dict[str, dict[str, Any]]:
    """Describe the user-memo output files the current registry demands.

    For each mirrored memo output file: the definitions landing in it, the
    source module's first-party import closure (as file-table paths), and the
    route owning the definitions (see ``registration_owner``) — None for memos
    registered at module import. Import-owned entries are a pure function of
    app import, so any process can compare them pre-evaluation; route-owned
    entries only exist after their owner page evaluates, so they are compared
    post-evaluation for recompiled routes and validated by their owner's
    hit/miss status otherwise. Memos without a resolvable module file (exec'd
    docs demos in synthetic modules) are excluded — they have no file to
    track and are covered by the ``changed_files`` net in
    :func:`memo_defs_for_rewrite`.

    Args:
        hasher: A memoized path -> :func:`page_cache.file_entry` function.
        files: File table extended with the closures' entries. Kept separate
            from the manifest's own table until the rebuild has finished
            validating against it (see :func:`disk_cache.update_manifest_for_misses`).
        root: Project root for the import-graph walk. None defaults to cwd.
        include_owner: Predicate over a definition's ``owner_route`` deciding
            which registry slice to describe.

    Returns:
        A JSON-able mapping of output path ->
        ``def_keys``/``deps``/``owner_route``.
    """
    from reflex_base.components.memo import MEMOS

    state: dict[str, dict[str, Any]] = {}
    for (name, source_module), definition in MEMOS.items():
        if not include_owner(definition.owner_route):
            continue
        path = memo_output_path(source_module)
        if path is None:
            continue
        entry = state.get(path)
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
            entry = state[path] = {
                "def_keys": [],
                "deps": deps,
                "owner_route": definition.owner_route,
            }
        entry["def_keys"].append([name, source_module])
    for entry in state.values():
        entry["def_keys"].sort()
    return state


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
        self._validator = validator
        self._changed_hint = changed_hint
        self._hasher = page_cache.make_hasher()
        self._stored = manifest["memo_files"]
        self.files: dict[str, page_cache.FileEntry] = {}
        self.entries: dict[str, dict[str, Any]] = {}
        self.dirty: set[str] = set()
        self._collect(lambda owner: owner is None)
        self.owners = {
            owner
            for entry in self._stored.values()
            if (owner := entry["owner_route"]) is not None
            and owner in manifest["pages"]
            and invalidation.memo_deps_changed(entry["deps"], validator, changed_hint)
        }

    def _collect(self, include: Callable[[str | None], bool]) -> None:
        """Check newly registered definitions without mutating the old file table.

        Args:
            include: Select owners from the current phase of registration.
        """
        entries = memo_state_entries(self._hasher, self.files, self._root, include)
        self.dirty.update(
            invalidation.dirty_memo_paths(
                entries, self._stored, self._validator, self._changed_hint
            )
        )
        self.entries.update(entries)

    def finish(self, routes: set[str]) -> None:
        """Preserve hit-owned memos and replace entries of evaluated owners.

        Args:
            routes: Routes evaluated in this build.
        """
        for path, entry in self._stored.items():
            if (owner := entry["owner_route"]) is not None and owner not in routes:
                self.entries.setdefault(path, entry)
        if routes:
            self._collect(lambda owner: owner is not None and owner in routes)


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
