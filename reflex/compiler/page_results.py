"""Project a compiled page once and reuse its results through publication."""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
from operator import attrgetter
from typing import TYPE_CHECKING, Any

from reflex_base.utils.format import json_dumps
from reflex_base.utils.imports import ImportVar
from reflex_components_core.core.upload import Upload

from reflex.compiler import page_cache, state_cache
from reflex.compiler.dependencies import declared_inputs
from reflex.compiler.queries import fingerprint

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Sequence
    from pathlib import Path

    from reflex_base.plugins import PageContext, PageDefinition
    from reflex_base.utils.imports import ParsedImportDict

    from reflex.compiler import utils as compiler_utils
    from reflex.compiler.compile_queries import CompileQueries
    from reflex.compiler.manifest import PageRecord


@contextlib.contextmanager
def record_page_reads() -> Generator[page_cache.SourceReads, None, None]:
    """Attribute process-wide changes made during evaluation to the page.

    Yields:
        The page's inputs. Only a transition during evaluation proves the
        page needs uploads, including calls without an upload component.
        Members it adds to existing states are its contribution too.
    """
    already_used = Upload.is_used
    counts = state_cache.member_counts()
    with page_cache.record_reads() as reads:
        yield reads
    reads.enabled_upload = not already_used and Upload.is_used
    reads.added_members = state_cache.members_added(counts)


def reuse_jsx(
    previous: dict[str, Any],
    ctx: PageContext,
    output_path: str,
    inputs: list[Any],
) -> str | None:
    """Stop before JSX generation when every template argument is unchanged.

    Args:
        previous: Validated manifest, empty on a cold compile.
        ctx: Evaluated page, updated with the ordered template input digest.
        output_path: Current compiler-selected destination.
        inputs: Render tree and ordered arguments as consumed by the template.

    Returns:
        Verified pre-plugin source or None to render the template.
    """
    from reflex_base.client_state import _check_declarations

    from reflex.compiler import utils

    try:
        ctx.render_digest = fingerprint(inputs)
    except (TypeError, ValueError, RecursionError):
        # Custom component renders can contain objects that are printable
        # but have no lossless JSON representation.
        ctx.render_digest = None
        return None
    if not previous:
        return None
    nodes = previous["queries"]["nodes"]
    tree = nodes.get("tree:" + ctx.route)
    jsx = nodes.get("jsx:" + ctx.route)
    if not tree or not jsx or tree["digest"] != ctx.render_digest:
        return None
    path = utils.resolve_path_of_web_dir(output_path)
    if str(path) not in previous["outputs"]:
        return None
    code = previous["plugin_sources"].get(str(path))
    if code is None:
        try:
            code = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            return None
    if hashlib.sha256(code.encode()).hexdigest() != jsx["digest"]:
        return None
    # The template also checks client state conflicts across rendered bodies.
    _check_declarations(ctx.hooks)
    return code


_import_fields = attrgetter(*(field.name for field in dataclasses.fields(ImportVar)))


def import_values(imports: ParsedImportDict) -> dict[str, list[tuple[Any, ...]]]:
    """Project import metadata in order without repeating field names per symbol.

    Args:
        imports: Parsed imports from one page or wrapper.

    Returns:
        Unique symbols in first-seen order for query fingerprinting.
    """
    return {
        lib: list(map(_import_fields, dict.fromkeys(ivs)))
        for lib, ivs in imports.items()
    }


def wrap_key_str(key: tuple[int, str]) -> str:
    """Format an app-wrap key for the manifest.

    Args:
        key: The ``(priority, name)`` app-wrap key.

    Returns:
        ``"<priority>:<name>"``.
    """
    return f"{key[0]}:{key[1]}"


def wrap_digest(component: Any) -> str:
    """Digest what an app wrap contributes to the compiled app root.

    Args:
        component: The app-wrap component.

    Returns:
        A digest of its render, imports, hooks, custom code, dynamic imports
        and the app wraps its own subtree declares.
    """
    payload = [
        component.render(),
        import_values(component._get_all_imports()),
        list(component._get_all_hooks()),
        list(component._get_all_custom_code()),
        sorted(component._get_all_dynamic_imports()),
        sorted(map(wrap_key_str, component._get_all_app_wrap_components())),
    ]
    return hashlib.sha256(json_dumps(payload).encode()).hexdigest()


def _record_app_wraps(page_ctx: PageContext) -> dict[str, str]:
    """Record a page's app wraps by digest.

    Args:
        page_ctx: The compiled page context.

    Returns:
        The page's app-wrap keys mapped to their digests, in page order.
    """
    return {
        wrap_key_str(key): wrap_digest(component)
        for key, component in page_ctx.app_wrap_components.items()
    }


def _memo_keys(page_ctx: PageContext) -> list[str]:
    """The export names of the auto memos a page's output imports.

    Args:
        page_ctx: The compiled page context.

    Returns:
        The sorted memo tags.
    """
    return sorted(tag for tag, _ in page_ctx.memo_uses)


def _uses_radix(classes: set[type]) -> bool:
    """Include Radix components hidden behind auto memo wrappers.

    Args:
        classes: Classes collected from the page and its memo bodies.

    Returns:
        Whether this page enables the implicit Radix Themes plugin.
    """
    from reflex_components_radix.themes.base import RadixThemesComponent

    return any(issubclass(cls, RadixThemesComponent) for cls in classes)


@dataclasses.dataclass(slots=True)
class PageAnalysis:
    """One evaluated route, shared by query validation and manifest creation."""

    page: PageDefinition
    ctx: PageContext
    defined_states: Sequence[str] | None
    app_wraps: dict[str, str] = dataclasses.field(init=False)
    memo_keys: list[str] = dataclasses.field(init=False)
    dynamic_claims: list[list[str]] = dataclasses.field(init=False)
    state_slice: dict[str, Any] | None = dataclasses.field(init=False, default=None)
    added_members: dict[str, Any] | None = dataclasses.field(init=False, default=None)

    def __post_init__(self) -> None:
        """Capture frontend contributions after page evaluation."""
        self.app_wraps = _record_app_wraps(self.ctx)
        self.memo_keys = _memo_keys(self.ctx)
        self.dynamic_claims = (
            state_cache.dynamic_claims(self.defined_states)
            if self.defined_states
            else []
        )

    def evaluate(self, graph: CompileQueries) -> set[str]:
        """Record independent frontend projections.

        Args:
            graph: Queries for this build.

        Returns:
            Projections whose results changed.
        """
        return graph.evaluate(
            self.page.route,
            self.ctx.output_code or "",
            import_values(self.ctx.frontend_imports),
            self.app_wraps,
            self.memo_keys,
            tree=self.ctx.render_digest,
        )

    @property
    def members(self) -> state_cache.AddedMembers:
        """The members this page added to states registered before it.

        Returns:
            The names recorded while the page evaluated.
        """
        reads = self.ctx.source_files
        return reads.added_members if isinstance(reads, page_cache.SourceReads) else {}

    def record_state(
        self,
        graph: CompileQueries,
        snapshot: compiler_utils.ContextsSnapshot | None,
        added_members: dict[str, Any] | None,
    ) -> None:
        """Capture the state contribution once the state tree is complete.

        Args:
            graph: Queries for this build.
            snapshot: Shared initial state, client storage and frontend schema,
                without the members pages added to existing states.
            added_members: This page's slice of those members.
        """
        if self.defined_states and snapshot is not None:
            self.state_slice = state_cache.state_slice(self.defined_states, *snapshot)
        self.added_members = added_members
        route = self.page.route
        graph.record(
            "state:" + route,
            state_cache.page_state_digest(self.state_slice, added_members),
            ["page:" + route],
        )

    def entry(
        self,
        sources: page_cache.PageSources,
        state_index: dict[str, Path],
        hasher: Callable[[str], page_cache.FileEntry | None],
        files: dict[str, page_cache.FileEntry],
        registration: str,
    ) -> PageRecord:
        """Attach discovered dependencies to the page's recorded results.

        Args:
            sources: Shared module paths and import graph.
            state_index: Source paths of states used by generated code.
            hasher: Memoized file hasher.
            files: Manifest file table to extend.
            registration: Page registration before evaluation.

        Returns:
            The page's persisted record.
        """
        from reflex.utils.telemetry_accounting import _count_components

        classes: set[type] = set()
        counts = _count_components([self.ctx.root_component], classes=classes)
        deps = page_cache.page_dependency_entries(
            self.ctx,
            self.page.component,
            state_index,
            hasher,
            files,
            sources=sources,
            classes=classes,
        )
        return {
            "declared": declared_inputs(self.page.component, sources.roots[0]),
            "observed": page_cache.observed_inputs(self.ctx.source_files, deps),
            "component_counts": counts,
            "deps": deps,
            "registration": registration,
            "app_wraps": self.app_wraps,
            "is_stateful": self.defined_states is not None,
            "state_slice": self.state_slice,
            "added_members": self.added_members,
            "dynamic_claims": self.dynamic_claims,
            "memo_keys": self.memo_keys,
            "radix": _uses_radix(classes),
            "enabled_upload": isinstance(self.ctx.source_files, page_cache.SourceReads)
            and self.ctx.source_files.enabled_upload,
        }
