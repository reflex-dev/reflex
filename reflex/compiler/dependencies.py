"""Explicit page inputs for the experimental incremental compiler."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from stat import S_ISREG
from typing import Any, TypedDict, TypeVar

from reflex.compiler import page_cache

_F = TypeVar("_F", bound=Callable[..., Any])


@dataclass(frozen=True, slots=True)
class _Declaration:
    """Additional inputs attached directly to a page function."""

    files: tuple[str, ...] = ()
    env: tuple[str, ...] = ()
    volatile: bool = False


class DeclaredInputs(TypedDict):
    """Watchable paths and an opaque value digest. None always invalidates."""

    files: list[str]
    globs: list[str]
    digest: str | None


def compile_dependencies(
    *,
    files: Iterable[str | Path] = (),
    env: Iterable[str] = (),
    volatile: bool = False,
) -> Callable[[_F], _F]:
    """Declare additional inputs to a page evaluated by the compile cache.

    Apply to the page function itself, alongside ``@rx.page`` if used.
    Declarations stack and preserve the original callable and its signature.

    Args:
        files: Files and glob patterns relative to the project root or absolute.
            File creation, deletion, contents and glob membership are tracked.
        env: Environment variable names to check on each compilation.
        volatile: Re-evaluate the page every compilation.

    Returns:
        A decorator that records the inputs without wrapping the function.

    Raises:
        TypeError: If a string is supplied instead of a collection.
    """
    if isinstance(files, str) or isinstance(env, str):
        msg = "Pass files and env as collections, e.g. files=['content/*.md']."
        raise TypeError(msg)
    paths = tuple(map(str, files))
    names = tuple(env)

    def decorate(fn: _F) -> _F:
        previous = getattr(fn, "__rx_compile_dependencies__", _Declaration())
        fn.__rx_compile_dependencies__ = _Declaration(  # pyright: ignore[reportFunctionMemberAccess]
            previous.files + paths, previous.env + names, previous.volatile or volatile
        )
        return fn

    return decorate


def _glob_root(pattern: str) -> Path:
    """Return the literal directory prefix of an absolute glob.

    Args:
        pattern: Absolute path pattern.

    Returns:
        Parent of the first wildcard segment.
    """
    root = Path(pattern)
    for parent in root.parents:
        root = parent
        if not any(char in str(root) for char in "*?["):
            break
    return root


def glob_roots(patterns: Iterable[str]) -> set[Path]:
    """Locate watchable directories even before a glob matches.

    Args:
        patterns: Absolute path patterns.

    Returns:
        Closest existing ancestors of the glob bases.
    """
    roots = set()
    for pattern in patterns:
        root = _glob_root(pattern)
        while root != root.parent and not root.is_dir():
            root = root.parent
        if root.is_dir():
            roots.add(root)
    return roots


def glob_files(patterns: Iterable[str]) -> set[Path]:
    """Expand the same patterns for compilation and polling.

    Args:
        patterns: Absolute path patterns.

    Returns:
        Currently matching files, including dotfiles.
    """
    files: set[Path] = set()
    for pattern in patterns:
        root = _glob_root(pattern)
        relative = str(Path(pattern).relative_to(root))
        files.update(path for path in root.glob(relative) if path.is_file())
    return files


def matches_glob(path: Path, patterns: Iterable[str]) -> bool:
    """Check a newly created file against the page declarations.

    Args:
        path: Watch event path. Deletions are handled by the known file set.
        patterns: Absolute path patterns.

    Returns:
        Whether the file currently matches any pattern.
    """
    return any(
        path.is_relative_to(_glob_root(pattern)) and path in glob_files([pattern])
        for pattern in patterns
    )


def watch_inputs(manifest: dict[str, Any]) -> tuple[set[Path], set[str]]:
    """Collect declared watch targets across the application.

    Args:
        manifest: Last successful compile manifest.

    Returns:
        Files and glob patterns to watch.
    """
    files: set[Path] = set()
    patterns: set[str] = set()
    for page in manifest.get("pages", {}).values():
        for key in page.get("observed", {}):
            if key.startswith("dir:"):
                patterns.add(str(Path(key[4:]) / "*"))
        if declared := page.get("declared"):
            files.update(map(Path, declared["files"]))
            patterns.update(declared["globs"])
    return files, patterns


def declared_inputs(
    component: object, root: Path | None = None
) -> DeclaredInputs | None:
    """Fingerprint explicit inputs independently of the file watcher hint.

    Args:
        component: Page callable or component.
        root: Project directory, defaulting to the current directory.

    Returns:
        None for an undeclared page. Unreadable or racy files and volatile
        pages have no reusable digest. Environment values stay out of the manifest.
    """
    declaration = getattr(component, "__rx_compile_dependencies__", None)
    if declaration is None and isinstance(component, partial):
        return declared_inputs(component.func, root)
    if not isinstance(declaration, _Declaration):
        return None
    root = root or Path.cwd()
    paths: set[Path] = set()
    patterns: list[str] = []
    for name in declaration.files:
        path = (root / name).absolute()
        if any(char in name for char in "*?["):
            patterns.append(str(path))
        else:
            paths.add(path)
    paths.update(glob_files(patterns))
    inputs = DeclaredInputs(files=sorted(map(str, paths)), globs=patterns, digest=None)
    if declaration.volatile:
        return inputs
    values = [(name, os.environ.get(name)) for name in declaration.env]
    digest = hashlib.sha256(json.dumps(values).encode())
    watched = set(paths)
    try:
        for path in sorted(paths):
            target = path.resolve()
            watched.add(target)
            digest.update(json.dumps((str(path), str(target))).encode())
            try:
                stat = path.stat()
            except FileNotFoundError:
                digest.update(b"missing")
                continue
            if not S_ISREG(stat.st_mode) or page_cache._is_racy(stat.st_mtime_ns):
                return inputs
            with path.open("rb") as stream:
                digest.update(hashlib.file_digest(stream, "sha256").digest())
            if page_cache._stat_key(path) != page_cache._metadata(stat):
                return inputs
    except (OSError, RuntimeError):
        return inputs
    inputs["files"] = sorted(map(str, watched))
    inputs["digest"] = digest.hexdigest()
    return inputs


def declarations_changed(
    component: object, recorded: DeclaredInputs | None, root: Path | None = None
) -> bool:
    """Check explicit page inputs before applying any watcher shortcut.

    Args:
        component: Current page callable or component.
        recorded: Last successful compile's inputs.
        root: Project directory.

    Returns:
        Whether this page must be evaluated.
    """
    current = declared_inputs(component, root)
    return current != recorded or (current is not None and current["digest"] is None)
