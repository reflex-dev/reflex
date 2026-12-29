"""Plan and execute a partial frontend rebuild from a validated manifest."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from reflex_base import constants
from reflex_base.config import get_config
from reflex_base.plugins import CompileContext, CompilerHooks, Plugin
from reflex_base.registry import RegistrationContext
from reflex_base.utils import log
from reflex_components_core.core.upload import Upload

from reflex.compiler import (
    compiler,
    disk_cache,
    invalidation,
    page_cache,
    publication,
    reconciliation,
    state_cache,
)
from reflex.compiler import utils as compiler_utils
from reflex.compiler.compile_queries import CompileQueries
from reflex.compiler.fingerprint import Registrations, registration_digests
from reflex.compiler.page_results import PageAnalysis, record_page_reads
from reflex.compiler.plugins import default_page_plugins
from reflex.compiler.queries import fingerprint
from reflex.compiler.utils import installable_libraries
from reflex.utils import console, frontend_skeleton

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from reflex_base.plugins import PageDefinition
    from reflex_base.utils.imports import ParsedImportDict

    from reflex.app import App

logger = logging.getLogger(__name__)

#: Paths the watcher reported as changed for the current compile, resolved.
#: None when unknown (a cold start or a cache-less compile), in which case
#: every recorded dependency is validated.
_changed_hint: set[str] | None = None


def set_changed_hint(paths: Iterable[Path | str] | None) -> None:
    """Tell the next incremental rebuild which paths the watcher saw change.

    Args:
        paths: The changed paths, or None when unknown.
    """
    global _changed_hint
    _changed_hint = None if paths is None else page_cache.changed_paths(paths)


def _log_fallback(reason: str) -> None:
    """Report why the incremental rebuild fell back to a full compile.

    Args:
        reason: The human-readable fallback reason.
    """
    logger.info(f"Compile cache: falling back to a full compile — {reason}")


def _fall_back_after_evaluation(
    reason: str, ctx: CompileContext | None = None
) -> CompileContext | bool:
    """Fall back after pages were evaluated, or fail a prediction.

    Args:
        reason: Why the rebuild falls back.
        ctx: Evaluated pages that a full compile can adopt.

    Returns:
        The reusable pages, or False when the full compile must start over.

    Raises:
        state_cache.DynamicStatePredictionError: While predicting dynamic state names,
            where the fallback would evaluate pages out of page order.
    """
    if state_cache.predict_dynamic_names:
        raise state_cache.DynamicStatePredictionError(reason)
    _log_fallback(reason)
    return ctx if ctx is not None else False


def _expand_miss_pages(
    miss_pages: list[PageDefinition],
    pages: Sequence[PageDefinition],
    manifest: dict[str, Any],
    stale_owner_routes: set[str],
) -> list[PageDefinition]:
    """Add the pages a rebuild of ``miss_pages`` must evaluate too.

    A route-owned memo entry whose dependency files changed needs its owner
    page re-evaluated: only that page's evaluation re-registers the memo
    definitions the rewrite compiles from.

    Args:
        miss_pages: The dependency-changed pages.
        pages: All current page definitions (in compile order).
        manifest: The loaded manifest.
        stale_owner_routes: Owners of route-owned memo records that changed.

    Returns:
        The expanded miss list, in ``pages`` order.
    """
    routes = {page.route for page in miss_pages} | stale_owner_routes
    if not routes:
        return []
    # Without a disposable worker we cannot retry a bad prediction. Preserve
    # the full compile's ordering of dynamically allocated state names.
    if not state_cache.predict_dynamic_names:
        routes.update(
            route
            for route, entry in manifest["pages"].items()
            if entry["dynamic_claims"]
        )
    reconciliation.include_memo_owners(routes, manifest["memo_files"].values())
    return [page for page in pages if page.route in routes]


def _app_root_change(
    manifest: dict[str, Any],
    pages: Sequence[PageDefinition],
    analyses: dict[str, PageAnalysis],
) -> str | None:
    """Explain how the recompiled pages changed the app root, or None.

    The app root is a function of the pages' merged app wraps (positioned by
    the first page requiring each, valued by the last, like the full
    compile's ``dict.update``). Rebuilding it from stored wraps would need
    every wrap component to survive a round trip through the manifest, so
    a changed root is left to a full compile instead; a page first gaining a
    provider is rare.

    Args:
        manifest: The loaded manifest.
        pages: All current page definitions (in compile order).
        analyses: The recompiled pages' results, by route.

    Returns:
        A human-readable reason, or None when the root on disk still matches.
    """
    merged: dict[str, str] = {}
    providers: dict[str, str] = {}
    for page in pages:
        if (result := analyses.get(page.route)) is not None:
            wraps = result.app_wraps
        else:
            wraps = manifest["pages"][page.route]["app_wraps"]
        for key, digest in wraps.items():
            merged[key] = digest
            providers[key] = page.route
    stored = manifest["app_root"]["wraps"]
    # Wraps of one priority nest in insertion order, so the order counts.
    if list(merged.items()) == list(stored.items()):
        return None
    for key in sorted(merged.keys() | stored.keys()):
        if merged.get(key) != stored.get(key):
            return f"page {providers.get(key)!r} changed the app wrap {key!r}"
    return "the app wraps changed their order"


def _new_bundled_libraries(manifest: dict[str, Any]) -> set[str]:
    """The libraries this compile bundled that the recorded app root lacks.

    The bundled-library file lists the registry of a full compile, which the
    recompiled pages' requests are only a part of; a library none of them
    needs can stay listed, a new one needs the file rewritten.

    Args:
        manifest: The loaded manifest.

    Returns:
        The libraries missing from the recorded registry.
    """
    live = RegistrationContext.ensure_context().bundled_libraries
    return set(live) - set(manifest["app_root"]["libraries"])


def _enable_radix_for_hit_pages(
    compiler_plugins: Sequence[Plugin], manifest: dict[str, Any], miss_routes: set[str]
) -> None:
    """Enable the implicit Radix Themes plugin when a reused page needs it.

    The implicit plugin enables itself while compiling a Radix component; a
    page reused from disk is not compiled, so without this the stylesheet,
    the theme and the package would drop out of a rebuild that re-evaluates
    no Radix page.

    Args:
        compiler_plugins: The resolved compiler plugins for this compile.
        manifest: The loaded manifest.
        miss_routes: The recompiled routes (compiled, so they enable it
            themselves).
    """
    from reflex_components_radix.plugin import RadixThemesPlugin

    for plugin in compiler_plugins:
        if (
            isinstance(plugin, RadixThemesPlugin)
            and not plugin.enabled
            and any(
                entry["radix"]
                for route, entry in manifest["pages"].items()
                if route not in miss_routes
            )
        ):
            plugin.enabled = True


@dataclass(slots=True)
class _Rebuild:
    """One validated generation and the contributions of the routes being replaced."""

    app: App
    plugins: Sequence[Plugin]
    pages: Sequence[PageDefinition]
    root: Path
    manifest: dict[str, Any]
    graph: CompileQueries
    outputs: dict[Path, str]
    libraries: set[str]
    routes: set[str]
    ctx: CompileContext | None = None
    analyses: dict[str, PageAnalysis] = field(default_factory=dict)
    memo_uses: dict[tuple[str, str | None], Any] = field(default_factory=dict)
    # The frontend schema hash of the contexts file, set by ``stage_contexts``.
    state_schema: str | None = None

    def evaluate(self, miss_pages: Sequence[PageDefinition], use_rich: bool) -> bool:
        """Compile changed routes and stage their independent projections.

        Args:
            miss_pages: Pages to evaluate in registration order.
            use_rich: Whether to show rich progress.

        Returns:
            Whether all evaluated pages produced complete outputs.
        """
        plugins = self.plugins
        if state_cache.predict_dynamic_names:
            state_cache.claim_recorded_dynamic_names(self.manifest, self.routes)
            plugins = (
                state_cache.ComponentStateNumbersPlugin(
                    state_cache.numbers_before_miss_pages(
                        self.pages, self.manifest, self.routes
                    )
                ),
                *plugins,
            )
        ctx = CompileContext(
            app=self.app,
            pages=miss_pages,
            separate_page_memos=True,
            hooks=CompilerHooks(
                plugins=default_page_plugins(
                    style=self.app.style,
                    plugins=plugins,
                    auto_memoize=get_config().auto_memoize,
                )
            ),
        )
        progress = console.progress() if use_rich else console.PoorProgress()
        progress.start()
        task = progress.add_task(
            "Recompiling changed pages:", total=len(miss_pages) * 2
        )
        try:
            with ctx:
                ctx.compile(
                    page_source_recorder=record_page_reads,
                    render_page=partial(
                        compiler.compile_page_from_context, previous=self.manifest
                    ),
                    evaluate_progress=lambda: progress.advance(task),
                    render_progress=lambda: progress.advance(task),
                )
        finally:
            progress.stop()
        page_cache.refresh_module_edges(self.root)
        state_cache.disown_hit_page_states(ctx, self.manifest, self.routes)
        self.ctx = ctx
        for page in miss_pages:
            route = page.route
            page_ctx = ctx.compiled_pages.get(route)
            if (
                page_ctx is None
                or page_ctx.output_code is None
                or page_ctx.output_path is None
            ):
                _fall_back_after_evaluation(f"page {route!r} produced no output")
                return False
            result = PageAnalysis(page, page_ctx, ctx.stateful_routes.get(route))
            self.analyses[route] = result
            changes = result.evaluate(self.graph)
            path = compiler_utils.resolve_path_of_web_dir(page_ctx.output_path)
            if "jsx" in changes or str(path) not in self.manifest["outputs"]:
                self.outputs[path] = page_ctx.output_code
            if "memos" in changes:
                self.memo_uses.update(page_ctx.memo_uses)
            if "imports" in changes:
                self.libraries.update(installable_libraries(page_ctx.frontend_imports))
        return True

    def added_members(self) -> dict[str, state_cache.AddedMembers]:
        """The members each evaluated page added to existing states.

        Returns:
            Each evaluated route's additions.
        """
        return {route: result.members for route, result in self.analyses.items()}

    def fallback_reason(self) -> str | None:
        """Detect shared state or wrapper changes that require a full compile.

        Returns:
            An explanation, or None when this generation can reuse the app root.
        """
        if (
            state_cache.predict_dynamic_names
            and self.ctx is not None
            and (
                route := state_cache.shifting_dynamic_claims(
                    self.manifest, self.analyses
                )
            )
        ):
            return f"page {route!r} changed dynamic state names other pages share"
        if route := state_cache.route_dropping_a_shared_state(
            self.manifest, self.routes
        ):
            return f"page {route!r} no longer registers a state other pages may use"
        if route := state_cache.shifted_added_members(
            self.manifest, self.added_members()
        ):
            return f"page {route!r} changed state members other pages may use"
        inputs = ["wraps:" + page.route for page in self.pages]
        digest = fingerprint(self.manifest["app_root"]["wraps"])
        self.graph.check_previous("app-root", digest)
        if not self.graph.reuse("app-root", inputs):
            if reason := _app_root_change(self.manifest, self.pages, self.analyses):
                return reason
            self.graph.record("app-root", digest, inputs)
        return None

    def stage_memos(self, dirty: set[str], changed_files: set[str]) -> list[str]:
        """Render changed user memo modules and new content-addressed auto memos.

        Args:
            dirty: Memo modules with changed inputs or ownership.
            changed_files: Changed page dependencies, including lazy imports.

        Returns:
            Emitted paths for memo ownership reconciliation.
        """
        if self.ctx is None and not dirty:
            return []
        definitions = reconciliation.memo_defs_for_rewrite(
            self.memo_uses, dirty, changed_files
        )
        files, imports = compiler._compile_incremental_memos(
            self.app, self.ctx, definitions
        )
        self.libraries.update(installable_libraries(imports))
        for path, code in files:
            self.outputs[compiler_utils.resolve_path_of_web_dir(path)] = code
        return [path for path, _ in files]

    def register_pages(self) -> None:
        """Restore the complete stateful routes without evaluating hit pages."""
        if self.ctx is not None:
            compiler._register_compiled_pages(self.app, self.ctx.compiled_pages)
        stateful = {
            page.route: None
            for page in self.pages
            if (
                self.analyses[page.route].defined_states is not None
                if page.route in self.analyses
                else self.manifest["pages"][page.route]["is_stateful"]
            )
        }
        # Retire the old generation before touching the first shared artifact.
        disk_cache._manifest_path().unlink(missing_ok=True)
        self.app._stateful_pages.update(stateful)
        self.app._validate_var_dependencies()

    def stage_contexts(self, changed_states: list[str] | None) -> dict[str, list[str]]:
        """Rebuild contexts only when a state contribution has changed.

        Args:
            changed_states: Current module states if import-time inputs changed.

        Returns:
            Refreshed module-state dependency record.
        """
        graph = self.graph
        manifest = self.manifest
        recorded = manifest["module_states"]
        needs_snapshot = changed_states is not None or any(
            result.defined_states is not None
            or result.members
            or manifest["pages"][route]["is_stateful"]
            or manifest["pages"][route]["added_members"]
            for route, result in self.analyses.items()
        )
        snapshot = state_cache.contexts_snapshot(self.app) if needs_snapshot else None
        added: dict[str, dict[str, Any] | None] = {}
        if snapshot is not None:
            snapshot, added = state_cache.split_added_members(
                snapshot, self.added_members()
            )
        for route, result in self.analyses.items():
            entry = manifest["pages"][route]
            # A saved slice is also an input when rebuilding a different page.
            # Never backdate a contribution against inconsistent history.
            graph.check_previous(
                "state:" + route,
                state_cache.page_state_digest(
                    entry["state_slice"], entry["added_members"]
                ),
            )
            result.record_state(graph, snapshot, added.get(route))
        if changed_states is not None:
            recorded = state_cache.record_module_states(
                changed_states,
                page_cache.make_hasher(),
                manifest["files"],
                self.root,
            )
            graph.record_module(
                state_cache.module_digest(recorded["names"], snapshot),
                recorded["files"],
                manifest["files"],
            )
        inputs = ["module", *("state:" + page.route for page in self.pages)]
        if graph.reuse("contexts", inputs):
            if needs_snapshot:
                logger.info(
                    "Compile cache: unchanged frontend state; reusing contexts file"
                )
            # The hit pages are not evaluated, so the live tree lacks their
            # states: keep the schema the last marker recorded for this file.
            if (previous := compiler._read_stateful_pages_marker()) is not None:
                self.state_schema = previous.state_schema
            return recorded
        graph.combine("contexts", inputs)
        logger.info("Compile cache: frontend state changed; rebuilding contexts")
        if not needs_snapshot and (live := state_cache.contexts_snapshot(self.app)):
            snapshot, added = state_cache.split_added_members(
                live, self.added_members()
            )
        from reflex_components_radix.plugin import RadixThemesPlugin

        theme = next(
            (
                plugin.get_theme()
                for plugin in self.plugins
                if isinstance(plugin, RadixThemesPlugin)
            ),
            None,
        )
        merged = (
            None
            if snapshot is None
            else state_cache.merge_page_states(snapshot, manifest, added)
        )
        imports: ParsedImportDict = {}
        self.state_schema = compiler._state_schema(self.app._state, merged)
        path, code = compiler.compile_contexts(
            self.app._state,
            theme,
            contexts_snapshot=merged,
            component_imports=imports,
        )
        self.outputs[compiler_utils.resolve_path_of_web_dir(path)] = code
        self.libraries.update(installable_libraries(imports))
        return recorded

    def stage_frontend(self, prerender_routes: bool) -> None:
        """Refresh shared frontend scaffolding on every build.

        Args:
            prerender_routes: Whether the router should prerender pages.
        """
        compiler_utils._sync_app_assets(self.root)
        with log.timing(logger, "Install Frontend Packages"):
            self.app._get_frontend_packages(self.libraries)
        frontend_skeleton.update_react_router_config(prerender_routes=prerender_routes)
        frontend_skeleton.update_entry_client()
        self.outputs[
            compiler_utils.resolve_path_of_web_dir(
                constants.ReactRouter.VITE_CONFIG_FILE
            )
        ] = frontend_skeleton._compile_vite_config(get_config())
        self.outputs[
            compiler_utils.resolve_path_of_web_dir(constants.Dirs.ROUTES_MANIFEST)
        ] = json.dumps(self.app._page_routes)

    def reconcile_memos(self, emitted: list[str]) -> None:
        """Update shared memo ownership when definitions or outputs changed.

        Args:
            emitted: Memo modules emitted by this rebuild.
        """
        inputs = ["memos:" + page.route for page in self.pages]
        if emitted or not self.graph.reuse("memo-index", inputs):
            reconciliation.reconcile_memo_files(
                self.manifest,
                self.routes,
                {route: result.memo_keys for route, result in self.analyses.items()},
                emitted,
            )
            self.graph.combine("memo-index", inputs)


def try_incremental_rebuild(
    app: App,
    *,
    compiler_plugins: Sequence[Plugin],
    prerender_routes: bool,
    root: Path | None = None,
    use_rich: bool = True,
    pending: disk_cache.PendingBuild,
    registrations: Registrations | None = None,
) -> bool | CompileContext:
    """Validate, evaluate affected pages, then stage a coherent partial build.

    A page evaluated here must never be evaluated again in this process.
    A full compile can adopt those pages with ``CompileContext.absorb`` if
    a changed contribution makes partial compilation unsafe.

    Args:
        app: The app being compiled.
        compiler_plugins: The resolved compiler plugins for this compile.
        prerender_routes: Whether to prerender routes.
        root: Project root for fingerprinting. Defaults to cwd.
        use_rich: Whether to use a rich progress bar (else a plain fallback).
        pending: Accumulate generated files and metadata for plugin processing.
        registrations: App and page inputs captured before evaluation. Direct
            callers that omit this snapshot only register the supplied pages.

    Returns:
        True if the partial rebuild completed (the caller should return), False
        for a full compile, or the context of the pages already compiled here
        for a full compile that adopts them.
    """
    manifest = disk_cache.load_manifest()
    if manifest is None:
        _log_fallback(
            "no reusable manifest (first compile, unreadable, or schema changed)"
        )
        return False

    pages = list(app._unevaluated_pages.values())
    if registrations is None:
        registrations = Registrations(registration_digests(pages))
    validator = page_cache.FileValidator(manifest["files"], changed_hint=_changed_hint)
    changed_hint = invalidation.with_hinted_slices(_changed_hint, manifest)

    if (
        reason := invalidation.globals_mismatch(
            manifest, validator=validator, root=root, app_inputs=registrations.app
        )
    ) or (reason := invalidation.pages_mismatch(pages, manifest, registrations.pages)):
        _log_fallback(reason)
        return False

    if not publication.valid(manifest["outputs"]):
        _log_fallback("generated output missing or changed")
        return False
    pending.plugin_sources = manifest["plugin_sources"]
    graph = CompileQueries(manifest["queries"])
    resolved_root = (root or Path.cwd()).resolve()
    module_states = state_cache.changed_module_states(
        manifest, validator, changed_hint, graph
    )
    if module_states is not None and (
        state_cache.dynamic_module_states(module_states)
        != manifest["module_states"]["dynamic"]
    ):
        _log_fallback("the app's import-time dynamic states changed")
        return False

    memos = reconciliation.MemoChanges(manifest, resolved_root, validator, changed_hint)
    miss_pages = _expand_miss_pages(
        invalidation.partition_pages(pages, manifest, validator, changed_hint, graph),
        pages,
        manifest,
        memos.owners,
    )
    miss_routes = {page.route for page in miss_pages}
    client_state = manifest["client_state"]
    # Local names contain a reserved '$' and a process-wide counter. A
    # partial evaluation would shift later slots, including those in memos.
    if (miss_pages or memos.dirty) and any("$" in name for name in client_state):
        _log_fallback("local client state depends on page evaluation order")
        return False
    build = _Rebuild(
        app=app,
        plugins=compiler_plugins,
        pages=pages,
        root=resolved_root,
        manifest=manifest,
        graph=graph,
        outputs=pending.files,
        libraries=set(manifest["install_libraries"]),
        routes=miss_routes,
    )
    _enable_radix_for_hit_pages(compiler_plugins, manifest, build.routes)
    changed_files: set[str] = set()
    if miss_pages or memos.dirty:
        changed_files = invalidation.changed_dependency_files(
            manifest, validator, changed_hint
        )
        logger.info(
            "Compile cache: recompiling %d/%d pages; changed file(s): %s%s",
            len(miss_pages),
            len(pages),
            invalidation.format_path_list(changed_files, resolved_root),
            f"; rewriting {len(memos.dirty)} memo file(s)" if memos.dirty else "",
        )
        compiler._reset_compile_registries(compiler_plugins)
    else:
        logger.info("Compile cache: reusing all %d pages from disk", len(pages))

    if miss_pages and not build.evaluate(miss_pages, use_rich):
        return False
    # An unchanged page that enabled uploads still needs the endpoint. When
    # usage was unattributed or that page changed, the evaluated pages must
    # have used uploads again; otherwise only a full compile can tell.
    if (
        manifest["uses_upload"]
        and not Upload.is_used
        and (miss_pages or memos.dirty or module_states is not None)
        and not any(
            entry["enabled_upload"]
            for route, entry in manifest["pages"].items()
            if route not in miss_routes
        )
    ):
        return _fall_back_after_evaluation(
            "rechecking upload usage after an input change", build.ctx
        )
    if reason := build.fallback_reason():
        return _fall_back_after_evaluation(reason, build.ctx)

    if not memos.finish(build.routes):
        return _fall_back_after_evaluation("memo file ownership changed", build.ctx)
    emitted = build.stage_memos(memos.dirty, changed_files)
    # A named default can be declared on several pages. Keep the union until
    # the next full build, which can tell a replacement from a conflict.
    if miss_pages or memos.dirty:
        for name, digest in state_cache.client_state_defaults().items():
            if client_state.setdefault(name, digest) != digest:
                return _fall_back_after_evaluation(
                    f"client state {name!r} changed its default", build.ctx
                )
    build.register_pages()
    recorded_states = build.stage_contexts(module_states)
    app._write_stateful_pages_marker(build.state_schema)
    if new_libraries := _new_bundled_libraries(manifest):
        return _fall_back_after_evaluation(
            f"new bundled libraries: {invalidation.format_path_list(new_libraries)}",
            build.ctx,
        )

    if manifest["uses_upload"]:
        Upload.is_used = True
    build.stage_frontend(prerender_routes)
    build.reconcile_memos(emitted)
    try:
        disk_cache.update_manifest_for_misses(
            manifest,
            build.analyses,
            build.libraries,
            resolved_root,
            memo_state=memos.entries,
            memo_file_entries=memos.files,
            registrations=registrations.pages,
            module_states=recorded_states,
            validator=validator,
        )
        for route in build.routes:
            graph.bind(route, manifest["pages"][route], manifest["files"])
        manifest["queries"] = graph.dump()
    except Exception as exc:  # best-effort, like ``write_manifest``
        logger.warning(
            f"Compile cache: could not refresh manifest ({exc!r}). "
            "The next reload may need a full compile."
        )
    else:
        pending.manifest = manifest

    app._cached_component_counts = disk_cache.manifest_component_counts(manifest)
    return True
