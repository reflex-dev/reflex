"""Map validated compiler inputs and page projections onto persistent queries."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Any

from reflex.compiler import page_cache
from reflex.compiler.queries import QueryGraph

if TYPE_CHECKING:
    from collections.abc import Iterable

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

    def page_inputs(
        self, route: str, entry: dict[str, Any], files: dict[str, Any]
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
            self.combine(analysis, sources)
        registration = "registration:" + route
        self.record(
            registration, fingerprint([entry["registration"], entry["declared"]])
        )
        return [analysis, registration]

    def hit(self, route: str, entry: dict[str, Any], files: dict[str, Any]) -> bool:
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
    ) -> set[str]:
        """Project evaluated pages using rendered JSX as the observable tree.

        Page evaluation discovers new edges. Bind them after collecting source
        files and state contributions, before committing this revision.

        Args:
            route: Registered route.
            code: Rendered tree before plugin output modifiers.
            imports: Serialized frontend imports.
            wraps: Ordered app wrapper digests.
            memos: Content-addressed memo definitions.

        Returns:
            Projections requiring downstream work.
        """
        page = "page:" + route
        values = {
            "tree": hashlib.sha256(code.encode()).hexdigest(),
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
        if not self.reuse("jsx:" + route, inputs) and self.record(
            "jsx:" + route, values["tree"], inputs
        ):
            changed.add("jsx")
        return changed

    def bind(
        self, route: str, entry: dict[str, Any], files: dict[str, Any], state: str
    ) -> None:
        """Finalize dynamically discovered query inputs.

        Args:
            route: Newly evaluated route.
            entry: Refreshed dependency record.
            files: Refreshed source digests.
            state: Digest of the page's frontend state contribution.
        """
        page = "page:" + route
        self.nodes[page]["inputs"] = self.page_inputs(route, entry, files)
        self.record("state:" + route, state, [page])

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
        if self.revision > 1:
            sources = {
                dep
                for key, node in self.nodes.items()
                if key == "module" or key.startswith("analysis:")
                for dep in node["inputs"]
            }
            self.nodes = {
                key: node
                for key, node in self.nodes.items()
                if not key.startswith(("file:", "slice:", "dir:", "env:"))
                or key in sources
            }
        return super().dump()
