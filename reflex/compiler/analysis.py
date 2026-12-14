"""Index a Python module once for import discovery and frontend function queries."""

from __future__ import annotations

import ast
import hashlib
import importlib.util
from collections import deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path


def _is_page_registration(statement: ast.stmt) -> bool:
    """Whether a top-level statement is an ``<app>.add_page(...)`` call.

    Args:
        statement: A module-level statement.

    Returns:
        True for an ``add_page`` call statement.
    """
    return (
        isinstance(statement, ast.Expr)
        and isinstance(statement.value, ast.Call)
        and isinstance(statement.value.func, ast.Attribute)
        and statement.value.func.attr == "add_page"
    )


def _loaded_names(nodes: Iterable[ast.AST]) -> set[str]:
    """Collect the names the given syntax trees read.

    Args:
        nodes: The syntax trees.

    Returns:
        Every name loaded anywhere within them.
    """
    return {
        node.id
        for tree in nodes
        for node in ast.walk(tree)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    }


#: Names through which code reaches module globals, or the module's own
#: source text or line numbers, that no syntax tree names: a slice reading
#: any of them depends on the whole module file.
_DYNAMIC_GLOBAL_NAMES = frozenset({
    "globals",
    "vars",
    "locals",
    "eval",
    "exec",
    "__import__",
    "sys",
    "inspect",
    "linecache",
    "tokenize",
    "getsource",
    "getsourcelines",
    "getsourcefile",
})

#: Decorators (``<module>.<name>``) that keep the function they wrap to
#: themselves at import time.
_INERT_DECORATORS = frozenset({
    ("rx", "page"),
    ("rx", "memo"),
    ("reflex", "page"),
    ("reflex", "memo"),
    ("functools", "cache"),
    ("functools", "lru_cache"),
})


def _is_inert_decorator(decorator: ast.expr) -> bool:
    """Whether a decorator keeps the function it wraps to itself.

    Args:
        decorator: The decorator expression.

    Returns:
        True for a known decorator such as ``rx.page`` or ``functools.cache``.
    """
    if isinstance(decorator, ast.Call):
        decorator = decorator.func
    if (
        isinstance(decorator, ast.Attribute)
        and decorator.attr == "compile_dependencies"
    ):
        namespace = decorator.value
        return (
            isinstance(namespace, ast.Attribute)
            and namespace.attr == "_x"
            and isinstance(namespace.value, ast.Name)
            and namespace.value.id in {"rx", "reflex"}
        )
    return (
        isinstance(decorator, ast.Attribute)
        and isinstance(decorator.value, ast.Name)
        and (decorator.value.id, decorator.attr) in _INERT_DECORATORS
    )


def _project_event_handlers(tree: ast.Module, loads: dict[ast.stmt, set[str]]) -> None:
    """Remove runtime-only event statements from a freshly parsed frontend AST.

    Restrict this to direct State subclasses and plain Reflex event decorators.
    Keep signatures, defaults, decorators and async/generator semantics. A
    module accessing raw handler functions still requires their full bodies.

    Args:
        tree: Parsed module used exclusively for frontend slicing.
        loads: Names read by each statement, updated for projected classes.
    """
    aliases = {
        alias.asname or alias.name
        for statement in tree.body
        if isinstance(statement, ast.Import)
        for alias in statement.names
        if alias.name == "reflex"
    }
    if not aliases:
        return
    for cls in tree.body:
        if not isinstance(cls, ast.ClassDef) or cls.decorator_list or cls.keywords:
            continue
        match cls.bases:
            case [ast.Attribute(value=ast.Name(id=module), attr="State")] if (
                module in aliases
            ):
                pass
            case _:
                continue
        projected = False
        for method in cls.body:
            if not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            match method.decorator_list:
                case [ast.Attribute(value=ast.Name(id=owner), attr="event")] if (
                    owner == module
                ):
                    if not any(
                        isinstance(n, (ast.Yield, ast.YieldFrom))
                        for n in ast.walk(method)
                    ):
                        method.body = [ast.Pass()]
                        projected = True
        if projected:
            loads[cls] = _loaded_names([cls])


def _import_from_targets(
    node: ast.ImportFrom, modname: str, *, is_package: bool = False
) -> list[str]:
    """Resolve a ``from ... import ...`` node to candidate module names.

    Handles relative imports via the importing module's package. Returns the
    base module and each ``base.name``. A name may be a submodule or an
    attribute; both candidates are resolved against ``sys.modules`` by the
    caller.

    Args:
        node: An ``ast.ImportFrom`` node.
        modname: The dotted name of the module containing the import.
        is_package: Whether the importing module is a package initializer.

    Returns:
        Candidate dotted module names to resolve.
    """
    if node.level:  # relative import: walk up from the importing package
        package = modname if is_package else modname.rpartition(".")[0]
        try:
            base = importlib.util.resolve_name(
                "." * node.level + (node.module or ""), package
            )
        except (ImportError, ValueError):
            return []
    else:
        base = node.module or ""
    if not base:
        return []
    return [base, *(f"{base}.{a.name}" for a in node.names)]


def _groups(edges: dict[str, set[str]]) -> Iterator[list[str]]:
    """Visit mutually recursive definitions together, dependencies first.

    Kosaraju's algorithm keeps long call chains off the interpreter stack.
    Walk the reverse graph first so the second pass emits callees before callers.

    Args:
        edges: Referenced module definitions for each function.

    Yields:
        Each strongly connected component in stable member order.
    """
    callers: dict[str, list[str]] = {key: [] for key in edges}
    for name, deps in edges.items():
        for dep in deps:
            callers[dep].append(name)
    seen: set[str] = set()
    finished = []
    for name in edges:
        if name in seen:
            continue
        stack = [(name, False)]
        while stack:
            current, leaving = stack.pop()
            if leaving:
                finished.append(current)
            elif current not in seen:
                seen.add(current)
                stack.append((current, True))
                stack.extend((caller, False) for caller in callers[current])

    for name in reversed(finished):
        if name not in seen:
            continue
        group = []
        pending = [name]
        while pending:
            current = pending.pop()
            if current in seen:
                seen.remove(current)
                group.append(current)
                pending.extend(edges[current])
        yield sorted(group)


def _definition_digests(
    bodies: dict[str, list[bytes]], loads: dict[str, set[str]]
) -> dict[str, bytes | None]:
    """Combine the body and direct callee hashes once per definition.

    Args:
        bodies: Ordered fingerprints of each name's definitions.
        loads: Names read by those definitions.

    Returns:
        Transitive result hashes, or None for dynamic global access.
    """
    edges = {name: names & bodies.keys() for name, names in loads.items()}
    digests: dict[str, bytes | None] = {}
    for group in _groups(edges):
        external = {dep for name in group for dep in edges[name]}.difference(group)
        if any(not loads[name].isdisjoint(_DYNAMIC_GLOBAL_NAMES) for name in group):
            digest = None
        else:
            digest = _combine(
                (body for name in group for body in bodies[name]), external, digests
            )
        for name in group:
            digests[name] = digest
    return digests


def _combine(
    parts: Iterable[bytes], dependencies: set[str], digests: dict[str, bytes | None]
) -> bytes | None:
    """Hash ordered statements followed by their referenced definitions.

    Args:
        parts: Fixed-width statement hashes in source order.
        dependencies: Direct references to other definitions.
        digests: Already computed definition digests.

    Returns:
        Combined hash, propagating a whole-file fallback from any input.
    """
    result = hashlib.sha256()
    for part in parts:
        result.update(part)
    for dep in sorted(dependencies):
        digest = digests[dep]
        if digest is None:
            return None
        result.update(digest)
    return result.digest()


@dataclass(frozen=True, slots=True)
class Slices:
    """Import-time fingerprint and constant-time lookup of named frontend results."""

    entrypoint: str | None
    functions: dict[str, str | None]


def _slices(tree: ast.Module, references: dict[ast.stmt, set[str]]) -> Slices:
    """Separate import-time effects from functions only reachable by some pages.

    Args:
        tree: Frontend syntax with backend-only statements removed.
        references: Loaded names indexed during import discovery.

    Returns:
        All entrypoint and function slice digests.
    """
    shared: list[bytes] = []
    required: set[str] = set()
    bodies: dict[str, list[bytes]] = {}
    loads: dict[str, set[str]] = {}
    for statement in tree.body:
        if _is_page_registration(statement):
            continue
        body = hashlib.sha256(ast.dump(statement).encode()).digest()
        names = references[statement]
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)) and all(
            _is_inert_decorator(d) for d in statement.decorator_list
        ):
            # Defaults and decorators run even if no page calls the function.
            header = [
                *statement.decorator_list,
                *statement.args.defaults,
                *(d for d in statement.args.kw_defaults if d is not None),
            ]
            if header:
                required.update(_loaded_names(header))
                shared.extend(
                    hashlib.sha256(ast.dump(h).encode()).digest() for h in header
                )
            # Preserve position relative to import-time effects without making
            # an unrelated page sensitive to added or reordered pure functions.
            position = len(shared).to_bytes(8, "big")
            bodies.setdefault(statement.name, []).append(
                hashlib.sha256(position + body).digest()
            )
            loads.setdefault(statement.name, set()).update(names)
        else:
            shared.append(body)
            required.update(names)
            if isinstance(statement, ast.ClassDef):
                # A top-level class can itself be registered as a page.
                bodies.setdefault(statement.name, [])
                loads.setdefault(statement.name, set())
    if not required.isdisjoint(_DYNAMIC_GLOBAL_NAMES):
        return Slices(None, {})
    definitions = _definition_digests(bodies, loads)
    base = _combine(shared, required & bodies.keys(), definitions)
    if base is None:
        return Slices(None, {})
    return Slices(
        base.hex(),
        {
            name: hashlib.sha256(base + digest).hexdigest()
            if digest is not None
            else None
            for name, digest in definitions.items()
        },
    )


class ModuleAnalysis:
    """Parse once and defer computing slices for import-only modules."""

    def __init__(self, tree: ast.Module):
        """Collect imports before projecting away backend code.

        Args:
            tree: Freshly parsed source owned by this analysis.
        """
        self._tree = tree
        self._imports: list[ast.Import | ast.ImportFrom] = []
        self._raw_handlers = False
        self._references: dict[ast.stmt, set[str]] = {}
        for statement in tree.body:
            names: set[str] = set()
            # Preserve ast.walk's breadth-first import order, without walking
            # expression contexts or allocating child iterators for leaves.
            nodes: deque[ast.AST] = deque([statement])
            while nodes:
                node = nodes.popleft()
                if isinstance(node, ast.Name):
                    if isinstance(node.ctx, ast.Load):
                        names.add(node.id)
                elif isinstance(node, ast.Attribute):
                    if node.attr in {"fn", "__code__", "__wrapped__"}:
                        self._raw_handlers = True
                    nodes.append(node.value)
                elif isinstance(node, (ast.Import, ast.ImportFrom)):
                    self._imports.append(node)
                elif not isinstance(node, ast.Constant):
                    nodes.extend(ast.iter_child_nodes(node))
            self._references[statement] = names

    @classmethod
    def parse(cls, path: str) -> ModuleAnalysis | None:
        """Read a module once.

        Args:
            path: Source file.

        Returns:
            Module analysis, or None for an unreadable or invalid module.
        """
        try:
            return cls(ast.parse(Path(path).read_bytes()))
        except (OSError, SyntaxError, ValueError):
            return None

    @cached_property
    def slices(self) -> Slices:
        """Index the syntax and release the full tree after its last use."""
        tree = self._tree
        if not self._raw_handlers:
            _project_event_handlers(tree, self._references)
        result = _slices(tree, self._references)
        del self._tree, self._references
        return result

    def import_names(self, modname: str, *, is_package: bool) -> list[str]:
        """Resolve relative imports even when the module contains no pages.

        Args:
            modname: Dotted name of the source module.
            is_package: Whether the module is a package initializer.

        Returns:
            Imported dotted-name candidates in traversal order.
        """
        names = []
        for node in self._imports:
            if isinstance(node, ast.Import):
                names.extend(a.name for a in node.names)
            else:
                names.extend(_import_from_targets(node, modname, is_package=is_package))
        return names
