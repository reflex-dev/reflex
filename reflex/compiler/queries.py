"""Revision tracking for the compile graph's state and memo projections.

The page registry fixes the graph topology for one manifest lifetime. A change
to that registry starts a fresh graph. Files and function slices are validated
by page_cache; only their derived results need revision numbers here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from collections.abc import Iterable


class Node(TypedDict):
    """A result can be verified many times without changing its revision."""

    digest: str
    verified_at: int
    changed_at: int


class History(TypedDict):
    """Persisted query results for one build."""

    revision: int
    nodes: dict[str, Node]


class QueryGraph:
    """Backdate equal results and stop propagating invalidation at that node."""

    def __init__(self, history: History | None = None) -> None:
        """Begin a build.

        Args:
            history: Validated history from the last successful build.
        """
        self.revision = history["revision"] + 1 if history else 1
        self.nodes: dict[str, Node] = history["nodes"].copy() if history else {}

    @staticmethod
    def valid(history: object) -> bool:
        """Validate the persisted revision ordering.

        Args:
            history: Untrusted JSON.

        Returns:
            Whether every node belongs to a committed revision.
        """
        return (
            isinstance(history, dict)
            and type(revision := history.get("revision")) is int
            and revision > 0
            and isinstance(nodes := history.get("nodes"), dict)
            and all(
                isinstance(node, dict)
                and isinstance(node.get("digest"), str)
                and type(changed := node.get("changed_at")) is int
                and type(verified := node.get("verified_at")) is int
                and 0 < changed <= verified <= revision
                for node in nodes.values()
            )
        )

    def check_previous(self, key: str, digest: str) -> None:
        """Discard a memo whose cached value and revision record disagree.

        Args:
            key: Query being checked.
            digest: Digest of its persisted result.
        """
        old = self.nodes.get(key)
        if old and old["digest"] != digest:
            del self.nodes[key]

    def record(self, key: str, digest: str) -> None:
        """Record the result of a query that ran this revision.

        Args:
            key: Stable query identity.
            digest: Fingerprint of the result consumed downstream.
        """
        old = self.nodes.get(key)
        self.nodes[key] = Node(
            digest=digest,
            verified_at=self.revision,
            changed_at=old["changed_at"]
            if old and old["digest"] == digest
            else self.revision,
        )

    def needs_run(self, key: str, inputs: Iterable[str]) -> bool:
        """Determine whether an already validated input changed since a query ran.

        Args:
            key: Consumer query.
            inputs: Its direct dependencies in the fixed graph.

        Returns:
            True on any changed or unknown dependency, or a new consumer.
        """
        old = self.nodes.get(key)
        return old is None or any(
            dep not in self.nodes or self.nodes[dep]["changed_at"] > old["verified_at"]
            for dep in inputs
        )

    def dump(self) -> History:
        """Prepare this revision for publication.

        Returns:
            JSON-compatible revision and node table.
        """
        return History(revision=self.revision, nodes=self.nodes)
