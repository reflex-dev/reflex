"""Determine which source dependencies require page or memo evaluation."""

from __future__ import annotations

import contextlib
import logging
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from reflex_base.environment import environment

from reflex.compiler import page_cache
from reflex.compiler.dependencies import declarations_changed

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from reflex_base.plugins import PageDefinition

    from reflex.compiler.compile_queries import CompileQueries
    from reflex.compiler.manifest import MemoRecord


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
    :func:`globals_mismatch` and :func:`pages_mismatch`), so a page is a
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
    state: dict[str, MemoRecord],
    stored: dict[str, MemoRecord],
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


def format_path_list(
    items: Iterable[str], root: Path | None = None, limit: int = 5
) -> str:
    """Render a bounded, root-relative summary of a path/label collection.

    Args:
        items: The paths (or labels) to render.
        root: When given, paths under it are shown relative to it.
        limit: Maximum number of entries to show before truncating.

    Returns:
        A comma-separated summary string, truncated with ``(+N more)``.
    """

    def rel(item: str) -> str:
        if root is not None:
            with contextlib.suppress(ValueError):
                return str(Path(item).relative_to(root))
        return item

    shown = sorted(rel(item) for item in items)
    extra = len(shown) - limit
    return ", ".join(shown[:limit]) + (f" (+{extra} more)" if extra > 0 else "")


def compile_mode() -> str:
    """The compile mode the rendered output is specific to (``dev``/``prod``).

    Returns:
        The current ``REFLEX_ENV_MODE`` value.
    """
    return environment.REFLEX_ENV_MODE.get().value


def _settings_mismatch(
    manifest: dict[str, Any], app_inputs: dict[str, str] | None
) -> str | None:
    """Identify an observed configuration or resolved app input that changed.

    Args:
        manifest: Stored compile inputs.
        app_inputs: App option digests, when the caller has an app.

    Returns:
        A reason for recompiling, or None when the settings match.
    """
    for key, digest in manifest["settings"].items():
        if page_cache.observation(key) != digest:
            return f"setting {key.partition(':')[2]} changed"
    root = manifest["app_root"]
    for key, digest in root["observed"].items():
        if not digest or page_cache.observation(key) != digest:
            return f"app input {key} changed"
    if app_inputs is None:
        return None
    stored = root["inputs"]
    for name in sorted(app_inputs.keys() | stored.keys()):
        if app_inputs.get(name) != stored.get(name):
            return f"app {name} changed"
    return None


def globals_mismatch(
    manifest: dict[str, Any],
    *,
    validator: page_cache.FileValidator,
    root: Path | None = None,
    app_inputs: dict[str, str] | None = None,
) -> str | None:
    """Explain why the manifest's global inputs don't match, or None if they do.

    The fast rebuild needs the global inputs unchanged: installed packages,
    config/lockfiles and the app-level config files (the entrypoint and the
    theme/app-wrap/stylesheet modules it imports, which configure the app-wide
    files). An entrypoint that only changed its page registrations still
    matches; the routes and registrations are then compared page by page.
    Everything else is decided per page via its dependency set, so a
    shared-component or markdown edit no longer blocks the fast path.

    Global inputs are validated against the manifest's *stored* input set,
    never by recomputing the set in this process — set membership is only
    decided when a full compile writes the manifest.

    Args:
        manifest: The loaded manifest.
        validator: The file validator bound to the manifest's file table.
        root: Project root the manifest must describe; also shortens paths in
            the reason. Defaults to cwd.
        app_inputs: Resolved app inputs shared by all pages.

    Returns:
        A human-readable mismatch reason, or None when the global inputs match.
    """
    root = (root or Path.cwd()).resolve()
    current_root = str(root)
    if manifest["root"] != current_root:
        return f"project root changed ({manifest['root']} -> {current_root})"
    if manifest["packages"] != page_cache.installed_packages():
        return "installed packages changed"
    if reason := _settings_mismatch(manifest, app_inputs):
        return reason
    old_mode = manifest.get("mode")
    if old_mode != (mode := compile_mode()):
        return f"compile mode changed ({old_mode} -> {mode})"
    entry = manifest["entry"]
    stale = {
        label.removeprefix("app:")
        for label, path in manifest.get("globals", {}).items()
        if validator.changed(path)
        # An entry module that only changed its page registrations is compared
        # page by page (see ``pages_mismatch``).
        and not (
            path == entry["path"]
            and entry["digest"] is not None
            and page_cache.entrypoint_digest(path) == entry["digest"]
        )
    }
    stale.update(
        path for path in manifest.get("globals_absent", ()) if Path(path).is_file()
    )
    if stale:
        return f"global input(s) changed: {format_path_list(stale, root)}"
    return None


def pages_mismatch(
    pages: Sequence[PageDefinition],
    manifest: dict[str, Any],
    registrations: dict[str, str],
) -> str | None:
    """Explain why the manifest's page set no longer matches, or None if it does.

    The page registry is an input of every page (a navigation built from the
    registered pages is common), so a page added, removed, reordered or
    registered differently (its title, say) is a change to every page.

    Args:
        pages: The current page definitions, in compile order.
        manifest: The loaded manifest.
        registrations: Each route's registration digest.

    Returns:
        A human-readable mismatch reason, or None when the pages match.
    """
    recorded = manifest["pages"]
    routes = [page.route for page in pages]
    if routes != list(recorded):
        changes = [
            f"{label} {format_path_list(items)}"
            for label, items in (
                ("added", set(routes) - set(recorded)),
                ("removed", set(recorded) - set(routes)),
            )
            if items
        ]
        if not changes:
            return "the page order changed"
        return f"the page set changed ({'; '.join(changes)})"
    for route in routes:
        if recorded[route]["registration"] != registrations[route]:
            return f"page {route!r} was registered differently"
    return None
