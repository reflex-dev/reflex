"""Determine which source dependencies require page or memo evaluation."""

from __future__ import annotations

import logging
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from reflex.compiler import page_cache
from reflex.compiler.dependencies import declarations_changed

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from reflex_base.plugins import PageDefinition

    from reflex.compiler.compile_queries import CompileQueries


logger = logging.getLogger(__name__)


def with_hinted_slices(
    changed_hint: set[str] | None, manifest: dict[str, Any]
) -> set[str] | None:
    """Add the recorded function slices of the files the watcher reported.

    Args:
        changed_hint: Resolved paths the watcher saw change, or None if unknown.
        manifest: The loaded manifest.

    Returns:
        The hint with affected function slices and all unverified inputs.
    """
    if changed_hint is None:
        return None
    # The previous process saw an input change mid-build. It needs another
    # evaluation even when the current watcher batch mentions other files.
    return changed_hint | {
        dep
        for dep, entry in manifest["files"].items()
        if entry == page_cache.RACY_ENTRY
        or (
            page_cache.SLICE_SEPARATOR in dep
            and page_cache.dep_file(dep) in changed_hint
        )
    }


def partition_pages(
    pages: Sequence[PageDefinition],
    manifest: dict[str, Any],
    validator: page_cache.FileValidator,
    changed_hint: set[str] | None,
    graph: CompileQueries | None = None,
) -> list[PageDefinition]:
    """Return the pages whose recorded dependencies changed.

    Globals and the page set are assumed already matched (see
    :func:`globals_mismatch` and :func:`_pages_mismatch`), so a page is a
    hit if every file in its recorded dependency set is unchanged. When the
    watcher reported the changed paths, a page depending on none of them
    skips the filesystem.

    Args:
        pages: The current page definitions.
        manifest: The loaded manifest.
        validator: The file validator bound to the manifest's file table.
        changed_hint: Resolved paths the watcher saw change, or None if unknown.
        graph: Active revision for validating persisted page projections.

    Returns:
        The list of miss pages, in ``pages`` order.
    """
    manifest_pages = manifest["pages"]
    root = Path(manifest.get("root", "."))
    observation = cache(page_cache.observation)
    misses: list[PageDefinition] = []
    for page in pages:
        entry = manifest_pages[page.route]
        if declarations_changed(page.component, entry.get("declared"), root) or any(
            observation(key) != digest
            for key, digest in entry.get("observed", {}).items()
        ):
            logger.debug(
                "Compile cache: observed or declared inputs changed for %s", page.route
            )
            misses.append(page)
            continue
        deps = entry["deps"]
        hinted_hit = (
            changed_hint is not None
            and changed_hint.isdisjoint(deps)
            and page_cache.VOLATILE_DEP not in deps
        )
        if (not hinted_hit and not validator.unchanged(deps)) or (
            graph is not None and not graph.hit(page.route, entry, manifest["files"])
        ):
            misses.append(page)
    return misses


def changed_dependency_files(
    manifest: dict[str, Any],
    validator: page_cache.FileValidator,
    changed_hint: set[str] | None = None,
) -> set[str]:
    """Return every recorded dependency file whose content changed.

    Args:
        manifest: The loaded manifest.
        validator: The file validator bound to the manifest's file table.
        changed_hint: Resolved paths the watcher saw change, or None if unknown.

    Returns:
        The set of changed dependency file paths (a changed function slice
        as its file).
    """
    candidates: Iterable[str] = {
        path for entry in manifest["pages"].values() for path in entry["deps"]
    }
    if changed_hint is not None:
        candidates = changed_hint.intersection(candidates)
    return {page_cache.dep_file(path) for path in candidates if validator.changed(path)}


def memo_deps_changed(
    deps: Sequence[str],
    validator: page_cache.FileValidator,
    changed_hint: set[str] | None,
) -> bool:
    """Whether any file in a memo record's import closure changed.

    Args:
        deps: The record's dependency paths.
        validator: The file validator bound to the manifest's file table.
        changed_hint: Resolved paths the watcher saw change, or None if unknown.

    Returns:
        True if a dependency's content changed since it was recorded.
    """
    if changed_hint is not None and changed_hint.isdisjoint(deps):
        return False
    return not validator.unchanged(deps)


def dirty_memo_paths(
    state: dict[str, dict[str, Any]],
    stored: dict[str, dict[str, Any]],
    validator: page_cache.FileValidator,
    changed_hint: set[str] | None,
) -> set[str]:
    """Return the demanded memo output files whose stored record is stale.

    A record is stale when the registry's demand differs from what was stored
    (a new or removed memo module, or a moved definition) or when a file in
    its import closure changed (an edited memo body or helper).

    Args:
        state: The memo records the current registry demands.
        stored: The manifest's memo records.
        validator: The file validator bound to the manifest's file table.
        changed_hint: Resolved paths the watcher saw change, or None if unknown.

    Returns:
        The output paths to rewrite.
    """
    return {
        path
        for path, entry in state.items()
        if stored.get(path) != entry
        or memo_deps_changed(entry["deps"], validator, changed_hint)
    }
