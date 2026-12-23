"""Persist a validated incremental compile cache under the application's web directory.

The manifest holds source hashes, page contributions, package requirements,
query history and an inventory of generated files. The rebuild planner checks
these records against the current app before reusing any generated output.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from reflex_base.registry import RegistrationContext
from reflex_base.utils.format import json_dumps
from reflex_components_core.core.upload import Upload

from reflex.compiler import (
    invalidation,
    page_cache,
    page_results,
    publication,
    reconciliation,
    state_cache,
)
from reflex.compiler.compile_queries import CompileQueries
from reflex.compiler.fingerprint import Registrations, registration_digests
from reflex.compiler.manifest import validate
from reflex.compiler.page_results import PageAnalysis
from reflex.compiler.queries import fingerprint
from reflex.compiler.utils import installable_libraries
from reflex.utils import prerequisites

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from reflex_base.plugins import CompileContext, PageDefinition
    from reflex_base.utils.imports import ParsedImportDict

    from reflex.compiler import utils as compiler_utils
    from reflex.compiler.manifest import MemoRecord

logger = logging.getLogger(__name__)

#: Bump when the manifest layout changes (old manifests are then ignored).
_SCHEMA = 35
#: Manifest filename under the web directory.
_MANIFEST_FILE = "reflex_compile_cache.json"


@dataclass(slots=True)
class PendingBuild:
    """Keep metadata separate from files exposed to compiler plugins.

    A refresh failure still needs the original plugin sources, but leaves
    manifest unset so no future build reuses this generation.
    """

    files: dict[Path, str] = field(default_factory=dict)
    plugin_sources: dict[str, str] = field(default_factory=dict)
    manifest: dict[str, Any] | None = None

    def publish(self, post_compile: Callable[[], None] | None = None) -> None:
        """Write outputs and run compiler hooks before committing the manifest.

        Args:
            post_compile: Optional callback to run with the new files in place.
        """
        _manifest_path().unlink(missing_ok=True)
        inventory = self.manifest["outputs"] if self.manifest is not None else {}
        publication.publish(self.files, inventory)
        if post_compile is not None:
            post_compile()
        if self.manifest is not None:
            self.manifest["plugin_sources"] = self.plugin_sources
            _write(self.manifest)


def _manifest_path() -> Path:
    """Return the manifest's path in the web directory.

    Returns:
        The manifest path.
    """
    return prerequisites.get_web_dir() / _MANIFEST_FILE


def load_manifest() -> dict[str, Any] | None:
    """Load the persisted compile manifest, or None if absent/unusable.

    Also seeds the import-name parse cache from the manifest, so unchanged
    first-party modules are not re-parsed in this process.

    Returns:
        The parsed manifest dict, or None.
    """
    path = _manifest_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not validate(data, _SCHEMA) or not CompileQueries.valid(data.get("queries")):
        return None
    page_cache.load_import_names_cache(data["import_names"])
    return data


def manifest_dependency_entries(manifest: dict[str, Any]) -> set[str]:
    """Every file-table key the manifest's current entries reference.

    An incremental rebuild extends the file table without pruning it, so a
    dependency a page dropped (a renamed function's slice, say) keeps its
    entry; comparing a file's recorded content must go through these keys.

    Args:
        manifest: The loaded manifest.

    Returns:
        Page dependencies, file-backed global inputs, import-time state files
        and memo source closures (paths or function slices).
    """
    entries: set[str] = set()
    for entry in manifest.get("pages", {}).values():
        entries.update(entry.get("deps", ()))
    entries.update(path for path in manifest.get("globals", {}).values())
    entries.update(manifest.get("module_states", {}).get("files", ()))
    for memo in manifest.get("memo_files", {}).values():
        entries.update(memo.get("deps", ()))
    return entries


def manifest_dependency_files(manifest: dict[str, Any]) -> set[str]:
    """Every file the manifest records as a compile input.

    Args:
        manifest: The loaded manifest.

    Returns:
        The files of :func:`manifest_dependency_entries` plus the global
        inputs recorded as absent.
    """
    files = {
        page_cache.dep_file(dep)
        for dep in manifest_dependency_entries(manifest)
        if dep != page_cache.VOLATILE_DEP
    }
    files.update(manifest.get("globals_absent", ()))
    return files


def _manifest_text(manifest: dict[str, Any]) -> str:
    """Serialize the manifest, including the current import-name parse cache.

    Args:
        manifest: The manifest to serialize.

    Returns:
        The manifest JSON.
    """
    manifest["import_names"] = page_cache.export_import_names_cache()
    manifest["uses_upload"] = Upload.is_used
    return json_dumps(manifest)


def _write(manifest: dict[str, Any]) -> None:
    """Persist the manifest.

    Args:
        manifest: The manifest to write.
    """
    path = _manifest_path()
    publication.atomic_write(path, _manifest_text(manifest))


def _global_entries(
    paths: dict[str, str],
    reads: page_cache.SourceReads | None,
    hasher: Callable[[str], page_cache.FileEntry | None],
    files: dict[str, page_cache.FileEntry],
) -> tuple[dict[str, str], list[str]]:
    """Record app inputs and keep missing paths visible to the watcher.

    Args:
        paths: File-backed app inputs keyed by their diagnostic labels.
        reads: Additional inputs read while building the app root.
        hasher: The current build's memoized file hasher.
        files: Manifest file table to extend.

    Returns:
        Global dependency paths and paths to check for creation.
    """
    if reads:
        paths.update({f"app:{path}": path for path in reads})
    present: dict[str, str] = {}
    absent: list[str] = []
    for label, path in paths.items():
        # As with page dependencies, a volatile input has no file entry.
        if path != page_cache.VOLATILE_DEP:
            entry = hasher(path)
            if entry is None:
                absent.append(path)
                continue
            files[path] = entry
        present[label] = path
    return present, absent


def write_manifest(
    compile_ctx: CompileContext,
    pages: Sequence[PageDefinition],
    install_imports: ParsedImportDict,
    root: Path | None = None,
    *,
    outputs: publication.Inventory | None = None,
    root_memos: set[tuple[str, str | None]] | None = None,
    plugin_sources: dict[str, str] | None = None,
    contexts_snapshot: compiler_utils.ContextsSnapshot | None = None,
    registrations: Registrations | None = None,
    settings: dict[str, str] | None = None,
    root_reads: page_cache.SourceReads | None = None,
) -> None:
    """Persist a manifest of the just-completed full compile.

    Best-effort: any failure leaves no manifest (the next compile is full), it
    never breaks the build.

    Args:
        compile_ctx: The completed compile context (all pages compiled, the
            app root built).
        pages: The full list of page definitions that were compiled.
        install_imports: The **complete** frontend import set the full compile
            installed: page imports merged with the app-root (app-wrap, e.g.
            the Toaster/``sonner`` provider) and memo-component imports. An
            incremental rebuild reuses the on-disk app-wide files, so it must
            install from this complete set, not just the per-page union.
        root: Project root for fingerprinting. Defaults to cwd.
        outputs: Fingerprints of the files published by the compiler.
        root_memos: Definitions registered while building the app root.
        plugin_sources: Unmodified source content for plugin file modifiers.
        contexts_snapshot: The state-tree inputs used for the contexts output.
            When absent, a snapshot is captured for direct callers.
        registrations: App and page inputs captured before evaluation. Direct
            callers that omit this snapshot only register the supplied pages.
        settings: The environment variables and config fields the compile
            read outside the pages (see ``page_cache.record_settings``).
        root_reads: Inputs read while building app wraps and the hydration fallback.
    """
    _manifest_path().unlink(missing_ok=True)
    try:
        state_index = page_cache.state_dependency_index(root)
        hasher = page_cache.make_hasher()
        files: dict[str, page_cache.FileEntry] = {}
        if registrations is None:
            registrations = Registrations(registration_digests(pages))
        analyses: list[PageAnalysis] = []
        for page in pages:
            page_ctx = compile_ctx.compiled_pages.get(page.route)
            if (
                page_ctx is None
                or page_ctx.output_code is None
                or page_ctx.output_path is None
            ):
                logger.warning(
                    f"Compile cache: cannot save manifest because page {page.route!r} "
                    "has incomplete output. The next reload will need a full compile."
                )
                return  # incomplete compile -> do not write a partial manifest
            analyses.append(
                PageAnalysis(
                    page, page_ctx, compile_ctx.stateful_routes.get(page.route)
                )
            )
        added = {result.page.route: result.members for result in analyses}
        if contexts_snapshot is None and (
            compile_ctx.stateful_routes or any(added.values())
        ):
            contexts_snapshot = state_cache.contexts_snapshot(compile_ctx.app)
        added_slices: dict[str, dict[str, Any] | None] = {}
        if contexts_snapshot is not None:
            contexts_snapshot, added_slices = state_cache.split_added_members(
                contexts_snapshot, added
            )

        graph = CompileQueries()
        sources = page_cache.PageSources(root)
        pages_data: dict[str, Any] = {}
        for result in analyses:
            page = result.page
            result.evaluate(graph)
            result.record_state(graph, contexts_snapshot, added_slices.get(page.route))
            record = result.entry(
                sources, state_index, hasher, files, registrations.pages[page.route]
            )
            pages_data[page.route] = record
            graph.bind(page.route, record, files)

        # Post-evaluation and complete: the full compile evaluated every page,
        # so both import-owned and route-owned memos are recorded.
        memo_files = reconciliation.memo_state_entries(
            hasher, files, root, pages_data, root_memos=root_memos
        )

        global_paths = page_cache.global_input_paths(
            root, sources=sources, factories=registrations.factories
        )
        page_states = {
            name for names in compile_ctx.stateful_routes.values() for name in names
        }
        module_states = state_cache.record_module_states(
            (
                name
                for name in RegistrationContext.ensure_context().base_states
                if name not in page_states
            ),
            hasher,
            files,
            root,
        )
        globals_, absent = _global_entries(global_paths, root_reads, hasher, files)

        graph.record_module(
            state_cache.module_digest(module_states["names"], contexts_snapshot),
            module_states["files"],
            files,
        )
        graph.combine("contexts", ["module", *("state:" + r for r in pages_data)])
        graph.combine("memo-index", ("memos:" + r for r in pages_data))
        wraps = {
            page_results.wrap_key_str(key): page_results.wrap_digest(component)
            for key, component in compile_ctx.app_wrap_components.items()
        }
        graph.record("app-root", fingerprint(wraps), ("wraps:" + r for r in pages_data))
        entry_file = page_cache._app_entrypoint_file(root)
        manifest = {
            "schema": _SCHEMA,
            "queries": graph.dump(),
            "outputs": outputs
            if outputs is not None
            else publication.existing_pages(compile_ctx),
            # The app entry module apart from its page registrations (see
            # ``invalidation.globals_mismatch``).
            "entry": {
                "path": None if entry_file is None else str(entry_file),
                "digest": (
                    None
                    if entry_file is None
                    else page_cache.entrypoint_digest(str(entry_file))
                ),
            },
            # File paths below are absolute: the manifest describes this
            # project directory only.
            "root": str((root or Path.cwd()).resolve()),
            "plugin_sources": plugin_sources or {},
            "packages": page_cache.installed_packages(),
            "settings": dict(settings or {}),
            "mode": invalidation.compile_mode(),
            "files": files,
            # Per-input labels (not one combined digest) so a later mismatch
            # can name the exact global input that changed.
            "globals": globals_,
            "globals_absent": sorted(absent),
            "install_libraries": sorted(installable_libraries(install_imports)),
            "pages": pages_data,
            "memo_files": memo_files,
            # The states importing the app registers (see
            # ``state_cache.record_module_states``).
            "module_states": module_states,
            "client_state": state_cache.client_state_defaults(),
            # The app root's inputs: the merged app wraps (by digest, in
            # insertion order) and the bundled libraries (see
            # ``_app_root_change``), plus the memo files the root uses.
            "app_root": {
                "inputs": registrations.app,
                "observed": root_reads.observed if root_reads is not None else {},
                "wraps": wraps,
                "libraries": sorted(
                    RegistrationContext.ensure_context().bundled_libraries
                ),
                "memo_keys": sorted(compile_ctx.app_root_memo_keys),
            },
        }
        _write(manifest)
    except Exception as exc:  # best-effort: never break the build
        logger.warning(
            f"Compile cache: could not save manifest ({exc!r}). "
            "The next reload may need a full compile."
        )


def manifest_component_counts(manifest: dict[str, Any]) -> dict[str, int]:
    """Sum the component counts the manifest records per page.

    The compile telemetry of a process that reused every page from disk, or
    compiled in a child, has no evaluated pages to count.

    Args:
        manifest: The loaded manifest.

    Returns:
        The count of each component class across the pages.
    """
    counts: dict[str, int] = {}
    for entry in manifest["pages"].values():
        for name, count in entry.get("component_counts", {}).items():
            counts[name] = counts.get(name, 0) + count
    return counts


def update_manifest_for_misses(
    manifest: dict[str, Any],
    analyses: dict[str, PageAnalysis],
    libraries: set[str],
    root: Path | None = None,
    *,
    memo_state: dict[str, MemoRecord],
    memo_file_entries: dict[str, page_cache.FileEntry],
    registrations: dict[str, str],
    module_states: dict[str, list[str]],
    validator: page_cache.FileValidator,
) -> None:
    """Update the manifest entries for the recompiled pages.

    Also refreshes the stat keys of files that were touched without changing
    so they are not re-hashed on every later reload.

    Args:
        manifest: The loaded manifest (mutated).
        analyses: Current results of the recompiled pages.
        libraries: Installable frontend libraries after this rebuild.
        root: Project root for dependency discovery. Defaults to cwd.
        memo_state: The current user-memo file record to persist (see
            :func:`reconciliation.memo_state_entries`).
        memo_file_entries: File-table entries for the memo records' closures,
            withheld until validation finished.
        registrations: Each route's registration digest.
        module_states: The import-time states and their source files.
        validator: The validator used for this rebuild, for its refreshed
            entries.
    """
    files = manifest["files"]
    files.update(validator.refreshed)
    # Refresh source fingerprints even when a memo body edit left ownership,
    # exported symbols and dependency paths unchanged.
    files.update(memo_file_entries)
    manifest["memo_files"] = memo_state
    manifest["module_states"] = module_states
    manifest["install_libraries"] = sorted(libraries)
    if (
        (entry_path := manifest["entry"]["path"]) is not None
        and validator.changed(entry_path)
        and (entry := page_cache.file_entry(entry_path)) is not None
    ):
        files[entry_path] = entry
    if analyses:
        sources = page_cache.PageSources(root)
        state_index = page_cache.state_dependency_index(root)
        hasher = page_cache.make_hasher()
        for route, result in analyses.items():
            manifest["pages"][route] = result.entry(
                sources, state_index, hasher, files, registrations[route]
            )
