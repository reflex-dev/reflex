"""Explicit page inputs for the experimental incremental compiler."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from fnmatch import fnmatch
from functools import lru_cache, partial
from pathlib import Path
from stat import S_ISREG
from typing import Any, NamedTuple, TypedDict, TypeVar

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


@lru_cache(maxsize=256)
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


def glob_roots(patterns: Iterable[str], directories: Iterable[Path] = ()) -> set[Path]:
    """Locate watchable ancestors even before a directory or glob match exists.

    Args:
        patterns: Absolute path patterns.
        directories: Literal directories read by the page.

    Returns:
        Closest existing ancestors of glob bases and directory inputs.
    """
    roots = set()
    for root in {*directories, *map(_glob_root, patterns)}:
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


@lru_cache(maxsize=256)
def _glob_parts(pattern: str) -> tuple[str, ...]:
    """Split a declared glob once for all events delivered to the watcher.

    Args:
        pattern: Absolute pattern.

    Returns:
        Pattern segments after the literal directory prefix.
    """
    return Path(pattern).relative_to(_glob_root(pattern)).parts


def _matches_parts(path: tuple[str, ...], pattern: tuple[str, ...]) -> bool:
    """Match path segments using pathlib's recursive wildcard semantics.

    Args:
        path: Parts relative to the literal prefix.
        pattern: Pattern parts after that prefix.

    Returns:
        Whether the entire relative path matches.
    """
    # Python 3.11 and 3.12 have no Path.full_match. Only a complete **
    # segment may consume more than one name. Extend the most recent **
    # one segment at a time if the remaining suffix fails to match.
    i = j = 0
    recursive = None
    consumed = 0
    while i < len(path):
        if j < len(pattern) and pattern[j] == "**":
            recursive = j
            consumed = i
            j += 1
        elif j < len(pattern) and fnmatch(path[i], pattern[j]):
            i += 1
            j += 1
        elif recursive is not None:
            consumed += 1
            i, j = consumed, recursive + 1
        else:
            return False
    return all(part == "**" for part in pattern[j:])


def matches_glob(path: Path, patterns: Iterable[str]) -> bool:
    """Check an event by name, including after deletion, without walking the tree.

    Args:
        path: Watch event path.
        patterns: Absolute path patterns.

    Returns:
        Whether a declared pattern matches the path.
    """
    for pattern in patterns:
        root = _glob_root(pattern)
        if path.is_relative_to(root) and _matches_parts(
            path.parts[len(root.parts) :], _glob_parts(pattern)
        ):
            return True
    return False


class Listing(NamedTuple):
    """A directory observation and the digest of its ordered entries."""

    key: str
    digest: str


DirectoryInputs = dict[Path, Listing | None]


def _input_records(manifest: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Yield all owners of compile-time observations.

    Args:
        manifest: Last successful compile manifest.

    Yields:
        Each page and the app root.
    """
    yield from manifest.get("pages", {}).values()
    yield manifest.get("app_root", {})


def _presence_files(presence: dict[str, bool]) -> set[Path]:
    """Include symlinks and targets that can change a file presence check.

    Args:
        presence: Paths mapped to whether the check follows the final symlink.

    Returns:
        File paths whose events should trigger an existence check.
    """
    files: set[Path] = set()
    # Both probes follow parent links, but only exists follows the final link.
    # Share parent resolution across sibling probes for this snapshot.
    parents: dict[str, str] = {}
    for name, follow in presence.items():
        path = Path(name)
        files.add(path)
        with contextlib.suppress(OSError, RuntimeError):
            parent, leaf = os.path.split(name)
            if parent not in parents:
                parents[parent] = os.path.realpath(parent)
                if parents[parent] != parent:
                    # Retargeting an ancestor can change presence without a child event.
                    files.update(p for p in path.parents if p.is_symlink())
            if parents[parent] != parent:
                files.add(Path(parents[parent], leaf))
            if follow and path.is_symlink():
                files.add(path.resolve())
    return files


def watch_inputs(
    manifest: dict[str, Any],
) -> tuple[set[Path], set[str], DirectoryInputs]:
    """Collect declared inputs and inferred directory watches.

    Args:
        manifest: Last successful compile manifest.

    Returns:
        Files, glob patterns and directories mapped to their observations.
        Resolved symlink targets needed only for event routing have no listing.
    """
    files: set[Path] = set()
    patterns: set[str] = set()
    directories: DirectoryInputs = {}
    presence: dict[str, bool] = {}
    for record in _input_records(manifest):
        for key, digest in record.get("observed", {}).items():
            if key.startswith("exists:"):
                presence[key[7:]] = True
            elif key.startswith("lexists:"):
                presence.setdefault(key[8:], False)
            elif key.startswith("dir:"):
                # A scandir observation covers both names and entry types.
                directories[Path(key[4:])] = Listing(key, digest)
            elif key.startswith("list:"):
                directories.setdefault(Path(key[5:]), Listing(key, digest))
        if declared := record.get("declared"):
            files.update(map(Path, declared["files"]))
            patterns.update(declared["globs"])
    files.update(_presence_files(presence))
    # Native watchers can report a change under the resolved directory even
    # when the page opened a symlink. Keep the link itself for retargeting.
    for directory in tuple(directories):
        with contextlib.suppress(OSError, RuntimeError):
            directories.setdefault(directory.resolve(), None)
    return files, patterns, directories


def changed_membership(
    manifest: dict[str, Any], matches: set[Path], listings: dict[str, str]
) -> set[Path]:
    """Catch edits made before the daemon took its first watcher snapshot.

    Args:
        manifest: Last successful build.
        matches: Files matched when taking the watcher snapshot.
        listings: Directory digests from that snapshot, filled on demand for
            missing paths and secondary observation kinds.

    Returns:
        Changed directory listings and paths added to or removed from a glob.
    """
    changes: set[Path] = set()
    previous: set[Path] = set()
    for record in _input_records(manifest):
        for key, digest in record.get("observed", {}).items():
            if digest and key.startswith(("dir:", "list:", "exists:", "lexists:")):
                if key not in listings:
                    listings[key] = page_cache.observation(key)
                if listings[key] != digest:
                    changes.add(Path(key.partition(":")[2]))
        if (declared := record.get("declared")) and declared["globs"]:
            previous.update(
                path
                for path in map(Path, declared["files"])
                if matches_glob(path, declared["globs"])
            )
    changes.update(previous ^ matches)
    return changes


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
