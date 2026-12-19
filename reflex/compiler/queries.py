"""Persistent dependency edges and revision validation for compiler queries."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from collections.abc import Iterable


def fingerprint(value: object) -> str:
    """Hash an ordered JSON projection, preserving wrapper and import order.

    Args:
        value: JSON-compatible query result.

    Returns:
        Stable result digest.
    """
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()


class Node(TypedDict):
    """A result can be verified many times without changing its revision."""

    digest: str
    verified_at: int
    changed_at: int
    inputs: list[str]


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
        if not (
            isinstance(history, dict)
            and type(revision := history.get("revision")) is int
            and revision > 0
            and isinstance(nodes := history.get("nodes"), dict)
        ):
            return False

        # Walk the existing input lists directly. A vertex on the current
        # path is gray (False), a fully checked one is black (True). Avoid
        # allocating a reverse graph and avoid recursion on untrusted JSON.
        checked: dict[str, bool] = {}
        for root in nodes:
            if root in checked:
                continue
            stack = [(root, False)]
            while stack:
                key, leaving = stack.pop()
                if leaving:
                    checked[key] = True
                    continue
                if key in checked:
                    if not checked[key]:
                        return False
                    continue
                node = nodes.get(key)
                if not (
                    isinstance(node, dict)
                    and isinstance(node.get("digest"), str)
                    and isinstance(inputs := node.get("inputs"), list)
                    and type(changed := node.get("changed_at")) is int
                    and type(verified := node.get("verified_at")) is int
                    and 0 < changed <= verified <= revision
                ):
                    return False
                checked[key] = False
                stack.append((key, True))
                for dep in inputs:
                    if not isinstance(dep, str):
                        return False
                    if not checked.get(dep):
                        stack.append((dep, False))
        return True

    def check_previous(self, key: str, digest: str) -> None:
        """Discard a memo whose cached value and revision record disagree.

        Args:
            key: Query being checked.
            digest: Digest of its persisted result.
        """
        old = self.nodes.get(key)
        if old and old["digest"] != digest:
            del self.nodes[key]

    def record(self, key: str, digest: str, inputs: Iterable[str] = ()) -> bool:
        """Record the result of a query that ran this revision.

        Args:
            key: Stable query identity.
            digest: Fingerprint of the result consumed downstream.
            inputs: Direct dependencies in consumption order.

        Returns:
            Whether the value changed, independently of changes to the edges.
        """
        old = self.nodes.get(key)
        self.nodes[key] = Node(
            digest=digest,
            inputs=list(inputs),
            verified_at=self.revision,
            changed_at=old["changed_at"]
            if old and old["digest"] == digest
            else self.revision,
        )

        return self.nodes[key]["changed_at"] == self.revision

    def reuse(self, key: str, inputs: Iterable[str]) -> bool:
        """Revalidate a consumer after visiting its dependencies bottom up.

        Args:
            key: Consumer to verify.
            inputs: All current inputs, including any newly added edges.

        Returns:
            Whether the cached value can be carried into this revision.
        """
        old = self.nodes.get(key)
        if old is None or old["inputs"] != (
            inputs if isinstance(inputs, list) else list(inputs)
        ):
            return False
        for dep in old["inputs"]:
            node = self.nodes.get(dep)
            if (
                node is None
                or node["verified_at"] != self.revision
                or node["changed_at"] > old["verified_at"]
                or node["changed_at"] == self.revision
            ):
                return False
        self.nodes[key] = {**old, "verified_at": self.revision}
        return True

    def dump(self) -> History:
        """Prepare this revision for publication.

        Returns:
            JSON-compatible revision and node table.
        """
        return History(revision=self.revision, nodes=self.nodes)
