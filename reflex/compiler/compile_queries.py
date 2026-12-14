"""Map validated compiler inputs and page projections onto persistent queries."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Any

from reflex.compiler import page_cache
from reflex.compiler.queries import QueryGraph

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from reflex.compiler.queries import History


def fingerprint(value: object) -> str:
    """Hash an ordered JSON projection, preserving wrapper and import order.

    Args:
        value: JSON-compatible query result.

    Returns:
        Stable result digest.
    """
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()


class CompileQueries(QueryGraph):
    """Schedule page evaluation and independently backdate its projections."""

    def __init__(self, history: History | None = None) -> None:
        """Start a revision with the previous build's dependency edges.

        Args:
            history: Validated record of the last successful build.
        """
        super().__init__(history)
        self._retired: set[str] = set()

    def _retire_inputs(self, key: str, sources: list[str]) -> None:
        """Remember dropped dependencies only for consumers that changed.

        Args:
            key: Consumer with direct source dependencies.
            sources: Current dependencies.
        """
        old = self.nodes.get(key)
        if old and old["inputs"] != sources:
            self._retired.update(set(old["inputs"]).difference(sources))

    def record_module(
        self, digest: str, paths: Iterable[str], files: dict[str, Any]
    ) -> None:
        """Record import-time state and the sources it depends on.

        Args:
            digest: Fingerprint of the frontend state contribution.
            paths: Current module dependencies.
            files: Validated content table.
        """
        sources = self.sources(paths, files)
        self._retire_inputs("module", sources)
        self.record("module", digest, sources)

    def page_inputs(
        self, route: str, entry: Mapping[str, Any], files: dict[str, Any]
    ) -> list[str]:
        """Intern shared sources and analyze the route's import and AST slice closure.

        Args:
            route: Registered route.
            entry: Current dependency record.
            files: Validated file table with content or function slice digests.

        Returns:
            Query keys consumed by the page.
        """
        sources = self.sources(entry["deps"], files)
        for key, digest in entry.get("observed", {}).items():
            self.record(key, digest)
            sources.append(key)
        analysis = "analysis:" + route
        if not self.reuse(analysis, sources):
            self._retire_inputs(analysis, sources)
            self.combine(analysis, sources)
        registration = "registration:" + route
        self.record(
            registration, fingerprint([entry["registration"], entry["declared"]])
        )
        return [analysis, registration]

    def hit(self, route: str, entry: Mapping[str, Any], files: dict[str, Any]) -> bool:
        """Validate all projections before allowing a page hit.

        Args:
            route: Registered route.
            entry: Page whose sources passed filesystem validation.
            files: Validated file table.

        Returns:
            Whether all required query results are available.
        """
        page = "page:" + route
        return (
            self.reuse(page, self.page_inputs(route, entry, files))
            and all(
                self.reuse(stage + route, [page])
                for stage in ("tree:", "imports:", "wraps:", "memos:", "state:")
            )
            and self.reuse("jsx:" + route, ["tree:" + route, "imports:" + route])
        )

    def evaluate(
        self,
        route: str,
        code: str,
        imports: object,
        wraps: dict[str, str],
        memos: list[str],
        *,
        tree: str | None = None,
    ) -> set[str]:
        """Backdate the component tree and resulting JSX independently.

        Page evaluation discovers new edges. Bind them after collecting source
        files and state contributions, before committing this revision.

        Args:
            route: Registered route.
            code: Rendered tree before plugin output modifiers.
            imports: Serialized frontend imports.
            wraps: Ordered app wrapper digests.
            memos: Content-addressed memo definitions.
            tree: Template input digest, or None when only the output is comparable.

        Returns:
            Projections requiring downstream work.
        """
        page = "page:" + route
        jsx = hashlib.sha256(code.encode()).hexdigest()
        values = {
            "tree": tree if tree is not None else "opaque:" + jsx,
            "imports": fingerprint(imports),
            "wraps": fingerprint(wraps),
            "memos": fingerprint(memos),
        }
        self.record(page, fingerprint(values))
        changed = {
            stage
            for stage, digest in values.items()
            if self.record(stage + ":" + route, digest, [page])
        }
        inputs = ["tree:" + route, "imports:" + route]
        if self.record("jsx:" + route, jsx, inputs):
            changed.add("jsx")
        return changed

    def bind(self, route: str, entry: Mapping[str, Any], files: dict[str, Any]) -> None:
        """Finalize dynamically discovered query inputs.

        Args:
            route: Newly evaluated route.
            entry: Refreshed dependency record.
            files: Refreshed source digests.
        """
        page = "page:" + route
        self.nodes[page]["inputs"] = self.page_inputs(route, entry, files)

    def combine(self, key: str, inputs: Iterable[str]) -> None:
        """Fingerprint the ordered inputs consumed by a shared artifact.

        Args:
            key: Aggregate query.
            inputs: Complete list of contributing queries.
        """
        edges = list(inputs)
        self.record(
            key, fingerprint([(dep, self.nodes[dep]["digest"]) for dep in edges]), edges
        )

    def sources(self, paths: Iterable[str], files: dict[str, Any]) -> list[str]:
        """Intern the validated file and AST results shared by consumers.

        Args:
            paths: Paths and slice identifiers.
            files: Validated content table.

        Returns:
            Source query keys.
        """
        sources = []
        for dep in paths:
            key = ("slice:" if page_cache.SLICE_SEPARATOR in dep else "file:") + dep
            if key not in self.nodes or self.nodes[key]["verified_at"] != self.revision:
                self.record(key, files.get(dep, ["volatile"])[0])
            sources.append(key)
        return sources

    def dump(self) -> History:
        """Drop inputs no longer read after a page changed its dependencies.

        Returns:
            This build's history, retaining inputs shared by any live consumer.
        """
        if self._retired:
            for key, node in self.nodes.items():
                if key == "module" or key.startswith("analysis:"):
                    self._retired.difference_update(node["inputs"])
                    if not self._retired:
                        break
            for key in self._retired:
                if key.startswith(("file:", "slice:", "dir:", "list:", "env:")):
                    self.nodes.pop(key, None)
            self._retired.clear()
        return super().dump()
