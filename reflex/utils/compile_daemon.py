"""Warm compile daemon for ``REFLEX_COMPILE_CACHE`` dev hot reloads.

The daemon imports the app once, then compiles each change in an isolated child.
On POSIX it forks so third-party imports stay warm; otherwise it falls back to a
fresh subprocess. It also owns the watch loop so markdown and external content
dependencies recorded in the compile manifest trigger rebuilds.
"""

from __future__ import annotations

import contextlib
import importlib
import importlib.util
import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple

from reflex_base import constants
from reflex_base.environment import environment
from reflex_base.utils import log

from reflex.compiler import dependencies, page_cache
from reflex.compiler.queries import fingerprint
from reflex.utils import path_ops

logger = logging.getLogger(__name__)

#: Milliseconds a burst of saves (e.g. format-on-save touching many files) is
#: allowed to settle before it is reported as one change set.
_DEBOUNCE_MS = 50
#: How long the OS watcher blocks before yielding control back, so the daemon
#: can notice its parent died even while no file changes.
_WATCH_TIMEOUT_MS = 1000
#: Watchdog: kill a compile child that runs longer than this (a hung/deadlocked
#: child must never wedge the daemon). Generous enough for a real full compile.
_COMPILE_TIMEOUT = 300.0
#: Source suffixes edited under the app roots that should trigger a recompile.
_WATCH_SUFFIXES = (".py", ".md", ".mdx")
#: Directories never worth walking while building the watch snapshot, or
#: reacting to changes in. Tested against the parts below the root a path is
#: under, so a project living in a directory of such a name is still watched.
_SKIP_DIRS = frozenset({
    constants.Dirs.WEB,
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".git",
})
#: Exit code of the daemon asking ``reflex run`` to start it afresh: a change
#: to a global input (rxconfig, a lockfile, a Reflex upgrade) cannot be
#: applied to the warm parent, which imported the old version.
_RESTART_EXIT_CODE = 4
_SUPERVISOR_LOCK_SUFFIX = ".supervisor"


def _kill_children(pid: int) -> None:
    """Kill a process's descendants, freezing it first so it starts no more.

    Args:
        pid: The parent process.
    """
    import psutil

    with contextlib.suppress(psutil.NoSuchProcess):
        parent = psutil.Process(pid)
        parent.suspend()
        for child in parent.children(recursive=True):
            with contextlib.suppress(psutil.NoSuchProcess):
                child.kill()


def _stop(proc: subprocess.Popen) -> None:
    """Stop a daemon process, killing it if it ignores the request.

    Args:
        proc: The daemon process.
    """
    if proc.poll() is None:
        # Windows ends the daemon at once, without the cleanup that stops a
        # compile subprocess it is waiting on.
        if sys.platform == "win32":
            _kill_children(proc.pid)
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


@contextlib.contextmanager
def running(
    prerender_routes: bool = False, initial_compiled: bool = False
) -> Iterator[None]:
    """Run the compile daemon as a subprocess for the duration of the block.

    ``reflex run`` owns the daemon's lifetime: however the block exits (Ctrl-C,
    a signal to ``reflex run`` alone, an error), the daemon is stopped, which
    releases its lock, so backend workers compile again. The daemon is
    its own process so that it stays single-threaded, which keeps its per-edit
    ``fork()`` safe, and its environment stays separate from the backend's. If
    ``reflex run`` is killed outright, the daemon exits on noticing its parent
    is gone (see :func:`_serve`). A daemon that exits asking for a restart
    (see :data:`_RESTART_EXIT_CODE`) is started again, on every OS.

    Args:
        prerender_routes: Whether the daemon should prerender routes when compiling.
        initial_compiled: Whether the parent already produced the initial frontend.

    Yields:
        None, once the daemon owns compilation or has declined it.
    """
    env = {**os.environ}
    # The daemon DOES compile; ensure the cache is on and the skip flag is off.
    env.pop(environment.REFLEX_SKIP_COMPILE.name, None)
    env[environment.REFLEX_COMPILE_CACHE.name] = "1"
    env[environment.REFLEX_COMPILE_DAEMON.name] = "1"
    if prerender_routes:
        env["REFLEX_PRERENDER_ROUTES"] = "1"
    if initial_compiled:
        env["REFLEX_COMPILE_DAEMON_PRECOMPILED"] = "1"

    def spawn() -> subprocess.Popen:
        proc = subprocess.Popen(
            [sys.executable, "-m", "reflex.utils.compile_daemon"], env=env
        )
        # A restarted daemon compiles: the config change it restarts for
        # made the frontend the first daemon produced stale.
        env.pop("REFLEX_COMPILE_DAEMON_PRECOMPILED", None)
        return proc

    lock = threading.Lock()
    stopping = False

    def supervise() -> None:
        nonlocal proc
        try:
            while True:
                current = proc
                current.wait()
                with lock:
                    if stopping or current.returncode != _RESTART_EXIT_CODE:
                        # A daemon that declines ownership explains and exits 0.
                        if not stopping and current.returncode:
                            logger.warning(
                                "Compile daemon exited unexpectedly (exit code "
                                f"{current.returncode}); backend workers compile "
                                "instead."
                            )
                        return
                    logger.info(
                        "Compile daemon: restarting after a global config change."
                    )
                    try:
                        proc = spawn()
                    except OSError:
                        logger.exception("Could not restart the compile daemon.")
                        return
        finally:
            os.close(guard)

    supervisor = threading.Thread(
        target=supervise, name="reflex-compile-daemon", daemon=True
    )

    def stop_supervisor() -> None:
        """Prevent a restart before terminating the current child."""
        nonlocal stopping
        with lock:
            stopping = True
            current = proc
        _stop(current)
        supervisor.join(timeout=3)

    # A reload worker can arrive after the child exits but before the
    # replacement even starts. Keep ownership visible across that interval.
    try:
        descriptor = _acquire_lock(
            _daemon_lock_path().with_suffix(_SUPERVISOR_LOCK_SUFFIX)
        )
    except OSError:
        logger.warning("Cannot lock the compile supervisor. Continuing without it.")
        yield
        return
    if descriptor is None:
        logger.warning(
            "Another reflex run supervises this project's compile daemon; "
            "leaving the compiles to it."
        )
        yield
        return
    guard = descriptor
    with contextlib.ExitStack() as startup:
        startup.callback(os.close, guard)
        proc = spawn()
        startup.callback(_stop, proc)
        supervisor.start()
        startup.pop_all()  # The supervisor now owns the guard and the child.
    try:
        # A skip-compile worker must observe ownership before it checks the
        # previous stateful-pages marker. A child that declines ownership
        # exits, leaving workers in charge. Follow restarts during startup.
        deadline = time.monotonic() + _LOCK_WAIT_TIMEOUT
        while supervisor.is_alive() and not _daemon_claimed():
            if time.monotonic() >= deadline:
                stop_supervisor()
                logger.warning(
                    "Compile daemon startup timed out. Continuing without the daemon."
                )
                break
            supervisor.join(timeout=0.02)
        yield
    finally:
        if not stopping:
            stop_supervisor()


def _reload_roots() -> list[Path]:
    """Resolve the directories/files that hold the user's first-party source.

    Returns:
        The resolved reload roots (the same set the backend reloader watches).
    """
    from reflex.utils import exec as exec_utils

    return [Path(p).resolve() for p in exec_utils.get_reload_paths()]


def _iter_source_files(
    root: Path,
    directories: set[Path] | None = None,
    *,
    assets: Path | None = None,
    glob_roots: Iterable[Path] = (),
):
    """Yield watchable source files under ``root`` (skipping build/dep dirs).

    Args:
        root: A reload root directory (or file).
        directories: Collect nonrecursive watch targets during the same walk.
        assets: Include every file type under this asset directory.
        glob_roots: Recursive globs also match files in hidden directories.

    Yields:
        Resolved source or asset file paths.
    """
    if root.is_file():
        if root.suffix in _WATCH_SUFFIXES:
            yield root.resolve()
        return
    for dirpath, dirnames, filenames in os.walk(root):
        base = Path(dirpath)
        in_assets = assets is not None and base.is_relative_to(assets)
        dirnames[:] = [
            name
            for name in dirnames
            if name not in _SKIP_DIRS
            and (
                not name.startswith(".")
                or in_assets
                or page_cache.under_roots(base, glob_roots)
            )
        ]
        if directories is not None:
            directories.add(base)
        for name in filenames:
            path = base / name
            if in_assets or path.suffix in _WATCH_SUFFIXES:
                yield path.resolve()


def _manifest_watch_inputs() -> tuple[
    set[Path], set[str], dependencies.DirectoryInputs
]:
    """Collect both inferred and declared dependencies from one manifest.

    Returns:
        Known files, declared patterns and literal directory listings.
    """
    from reflex.compiler import disk_cache

    manifest = disk_cache.load_manifest()
    if not manifest:
        return set(), set(), {}
    files, globs, directories = dependencies.watch_inputs(manifest)
    files.update(map(Path, disk_cache.manifest_dependency_files(manifest)))
    return files, globs, directories


def _global_files(root: Path) -> set[Path]:
    """Genuinely-global files whose change forces a full rebuild / daemon restart.

    Args:
        root: The project root.

    Returns:
        Config and lockfile paths, including those that could appear later.
    """
    return {
        p
        for name in page_cache._GLOBAL_FILES
        for p in (root / name, (root / name).resolve())
    }


class _DirectoryStamp(NamedTuple):
    """Directory identity and the ordered membership a page observes."""

    inode: int
    listing: dependencies.Listing


_Snapshot = dict[Path, page_cache.StatKey | _DirectoryStamp | None]


@dataclass
class _WatchState:
    """What the daemon watches; refreshed after every compile."""

    roots: list[Path]
    root: Path
    #: Every dependency the last compile recorded (any suffix), so an edit to a
    #: JSON/CSV/etc. file a page reads triggers a rebuild too.
    known: set[Path] = field(default_factory=set)
    globals_: set[Path] = field(default_factory=set)
    globs: set[str] = field(default_factory=set)
    directories: dependencies.DirectoryInputs = field(default_factory=dict)
    #: Last post-compile snapshot, reconciled once the watcher subscribes again.
    checkpoint: _Snapshot | None = None
    glob_matches: set[Path] = field(default_factory=set)
    _missing_parents: set[Path] = field(default_factory=set, init=False)
    _tree_dirs: set[Path] = field(default_factory=set, init=False)

    @classmethod
    def build(cls, roots: list[Path], root: Path) -> _WatchState:
        """Snapshot the current watch inputs from the manifest and roots.

        Args:
            roots: The resolved reload roots.
            root: The project root.

        Returns:
            The populated watch state.
        """
        files, globs, directories = _manifest_watch_inputs()
        return cls(
            roots=roots,
            root=root,
            known=files,
            globs=globs,
            directories=directories,
            globals_=_global_files(root),
        )

    @property
    def assets(self) -> Path | None:
        """The assets directory, when the project has one."""
        assets = self.root / constants.Dirs.APP_ASSETS
        return assets if assets.is_dir() else None

    def targets(self) -> list[Path]:
        """Collect directories for a single nonrecursive OS subscription.

        Watch files through their parents so atomic replacement, deletion and
        recreation keep working. Only source, asset and glob trees need nested
        watches. A file dependency in an external directory needs just its parent.

        Returns:
            Existing directories, excluding build and dependency subtrees.
        """
        if self.checkpoint is None:
            self.watch_paths()
        # Reuse the directory walk already done for the watcher's snapshot.
        targets = self._tree_dirs.copy()
        self._missing_parents.clear()
        parents = {path.parent for path in self.known | self.globals_}
        parents.update(root.parent for root in self.roots if root not in targets)
        for path in {self.root, *parents} - targets:
            if _in_skipped_dir(path, [self.root, *self.roots]):
                continue
            # A rename can create a whole missing subtree in one event.
            while path != path.parent and not path.is_dir():
                self._missing_parents.add(path)
                path = path.parent
            targets.add(path)
        return list(targets)

    def tree_changed(self, path: Path) -> bool:
        """Whether a directory was moved into or out of a watched tree.

        Args:
            path: An added or deleted path.

        Returns:
            Whether the nonrecursive subscription needs to be refreshed.
        """
        return path in self._tree_dirs or (
            (path.parent in self._tree_dirs or path in self.roots)
            and path.name not in _SKIP_DIRS
            and path.is_dir()
        )

    def accepts(self, path: Path, *, include_listings: bool = True) -> bool:
        """Whether a changed path is a compile input worth reacting to.

        Args:
            path: The changed path, as reported by the watcher.
            include_listings: Accept events that only warrant checking a listing.

        Returns:
            True for watched-suffix sources, recorded dependencies, global
            inputs and assets; False for build output and unrelated files.
        """
        if _in_skipped_dir(path, [self.root, *self.roots]):
            return False
        if path in self.globals_ or path in self.known or path in self._missing_parents:
            return True
        # A listing includes subdirectories and names with arbitrary suffixes.
        # Deleted paths need not exist by the time an event reaches us.
        if (
            include_listings
            and self.directories
            and (path.parent in self.directories or path in self.directories)
        ):
            return True
        if self.globs and dependencies.matches_glob(path, self.globs):
            return True
        if (assets := self.assets) is not None and page_cache.under_roots(
            path, [assets]
        ):
            return True
        return path.suffix in _WATCH_SUFFIXES and (
            path.parent == self.root or page_cache.under_roots(path, self.roots)
        )

    def reconcile(self, changed: set[Path]) -> set[Path]:
        """Reconcile native file events with the last dependency snapshot.

        Args:
            changed: Accepted paths from the current batch.

        Returns:
            Direct file edits, changes in listing membership and missed edits.
        """
        previous = self.checkpoint
        self.checkpoint = _dependency_snapshot(self)
        if previous is None:
            return changed
        if self.directories:
            # An unread child's content can change without altering a listing.
            # Keep direct file events even when their metadata did not change.
            changed = {
                path for path in changed if self.accepts(path, include_listings=False)
            }
        changed.update(_missed_changes(previous, self.checkpoint))
        return changed

    def _tree_files(self, roots: list[Path], patterns: set[str]) -> Iterator[Path]:
        """Collect watches for source, asset and glob trees in the same walk.

        Args:
            roots: Project and reload roots for excluding build directories.
            patterns: Glob patterns outside skipped directories.

        Yields:
            Source and asset files for the dependency snapshot.
        """
        recursive = {
            base
            for pattern in patterns
            if (base := dependencies._glob_root(pattern)) != Path(pattern).parent
        }
        sources = {root for root in self.roots if not _in_skipped_dir(root, roots)}
        if assets := self.assets:
            sources.add(assets)
        self._tree_dirs = set()
        for root in sorted(sources):
            if root not in self._tree_dirs:
                yield from _iter_source_files(
                    root, self._tree_dirs, assets=assets, glob_roots=recursive
                )
        # A glob can reach outside the source trees. Only walk uncovered
        # directories, including empty ones that can gain their first match.
        for root in sorted(recursive - self._tree_dirs):
            for current, children, _ in os.walk(root):
                base = Path(current)
                children[:] = [
                    name
                    for name in children
                    if name not in _SKIP_DIRS and base / name not in self._tree_dirs
                ]
                self._tree_dirs.add(base)

    def watch_paths(self) -> set[Path]:
        """Collect inputs for watch-subscription catch-up snapshots.

        Returns:
            The set of paths to stat.
        """
        roots = [self.root, *self.roots]
        patterns = {p for p in self.globs if not _in_skipped_dir(Path(p), roots)}
        self.glob_matches = dependencies.glob_files(patterns)
        paths = {
            path
            for path in self.known | self.directories.keys() | self.glob_matches
            if not _in_skipped_dir(path, roots)
        }
        paths.update(self._tree_files(roots, patterns))
        # An absent glob base or listing is watched through its nearest
        # existing ancestor. Re-arm as soon as the next directory appears.
        self._tree_dirs.update(
            path
            for path in dependencies.glob_roots(patterns, self.directories)
            if not _in_skipped_dir(path, roots)
        )
        paths.update(
            p
            for p in self.root.iterdir()
            if p.is_file() and p.suffix in _WATCH_SUFFIXES
        )
        paths.update(self.globals_)
        return paths


def _watch_key(path: Path) -> page_cache.StatKey | None:
    """Keep dangling links visible across gaps between watch subscriptions.

    Args:
        path: A watched input.

    Returns:
        The target metadata, the link metadata if dangling, or None if absent.
    """
    if (key := page_cache._stat_key(path)) is not None:
        return key
    try:
        return page_cache._metadata(path.lstat())
    except OSError:
        return None


def _snapshot(
    paths: set[Path], directories: dependencies.DirectoryInputs | None = None
) -> _Snapshot:
    """Snapshot file metadata and observed directory contents.

    Args:
        paths: The files to stat.
        directories: Listing observations to compare across watcher gaps.

    Returns:
        Metadata or listing identity for each readable input.
    """
    snapshot: _Snapshot = {}
    for path in paths:
        if (stat := _watch_key(path)) is None:
            continue
        if directories and (listing := directories.get(path)):
            # A rename within one clock tick can preserve every stat field.
            snapshot[path] = _DirectoryStamp(
                stat[3],
                dependencies.Listing(listing.key, page_cache.observation(listing.key)),
            )
        else:
            snapshot[path] = stat
    return snapshot


def _watch_batches(state: _WatchState):
    """Re-arm the watcher when a source tree gains or loses directories.

    Args:
        state: The live watch state.

    Yields:
        Whether to reconcile the file snapshot, and the events.
    """
    import watchfiles

    while True:
        events = watchfiles.watch(
            *state.targets(),
            recursive=False,
            # Filtering inside watchfiles can starve timeouts during an install.
            watch_filter=None,
            debounce=_DEBOUNCE_MS,
            step=25,
            rust_timeout=_WATCH_TIMEOUT_MS,
            yield_on_timeout=True,
            raise_interrupt=False,
        )
        subscribed = state._tree_dirs
        with contextlib.closing(events):
            for index, batch in enumerate(events):
                reconcile = index == 0 or any(
                    state.tree_changed(Path(raw_path))
                    for change, raw_path in batch
                    if change != watchfiles.Change.modified
                )
                yield reconcile, batch
                # The first snapshot can also discover a directory created
                # between collecting the targets and arming the native watcher.
                if reconcile and subscribed != state._tree_dirs:
                    break
            else:
                return


def _next_changes(
    state: _WatchState, alive: Callable[[], bool], packages: str | None = None
) -> set[Path] | None:
    """Block until compile inputs change; return the changed paths.

    Subscribes to filesystem notifications (``watchfiles``: inotify, FSEvents,
    ReadDirectoryChangesW) over ``state.targets()``, filtered by
    ``state.accepts``.

    The watcher is torn down before returning: it runs a native thread, and
    the compile that follows forks the (otherwise single-threaded) daemon.
    Edits made while the watcher is down are caught up by
    :func:`_missed_changes` after the compile.

    Args:
        state: The live watch state.
        alive: Returns False when the watcher should stop.
        packages: Installed packages loaded by the warm parent.

    Returns:
        Changed paths, an empty set for a package change, or None on shutdown.
    """
    events = _watch_batches(state)
    next_check = time.monotonic() + _WATCH_TIMEOUT_MS / 1000
    try:
        for reconcile, batch in events:
            if not alive():
                return None
            changed = {
                path for _, raw_path in batch if state.accepts(path := Path(raw_path))
            }
            if changed or reconcile:
                changed = state.reconcile(changed)
            if changed:
                return changed
            # Package installs outside the project produce no watched events.
            if packages is not None and (not batch or time.monotonic() >= next_check):
                if page_cache.installed_packages() != packages:
                    return set()
                next_check = time.monotonic() + _WATCH_TIMEOUT_MS / 1000
    finally:
        events.close()  # stops the native watcher thread before any fork
    return None


def _in_skipped_dir(path: Path, roots: Iterable[Path]) -> bool:
    """Whether ``path`` lies in a build or dependency directory.

    Args:
        path: The path to test.
        roots: The roots the path may be under; only the parts below the
            containing root count.

    Returns:
        True when a directory on the way names a skipped directory.
    """
    parts = path.parts
    for root in roots:
        if page_cache.under_roots(path, [root]):
            parts = parts[len(root.parts) :]
            break
    return not _SKIP_DIRS.isdisjoint(parts)


def _dependency_snapshot(state: _WatchState) -> _Snapshot:
    """Snapshot all watchable inputs while the OS watcher is stopped.

    Taken once per compile (around the watcher's teardown), never per idle
    watcher batch.

    Args:
        state: The watch state whose known dependencies to stat.

    Returns:
        File metadata, ordered listings and explicit absences for restart inputs.
    """
    snapshot = _snapshot(state.watch_paths(), state.directories)
    # Workers must notice a lockfile created after the snapshot.
    for path in state.globals_:
        snapshot.setdefault(path, None)
    return snapshot


def _snapshot_digest(snapshot: _Snapshot) -> str:
    """Fingerprint file metadata, directory observations and explicit absences.

    Args:
        snapshot: The dependency snapshot to compare across processes.

    Returns:
        A stable digest independent of set and dictionary iteration order.
    """
    return fingerprint(sorted((str(p), stamp) for p, stamp in snapshot.items()))


def _record_compile_result(
    state: _WatchState, *, success: bool, pending: set[Path]
) -> None:
    """Publish the outcome only for the inputs this attempt processed.

    Args:
        state: The watch state after compilation.
        success: Whether the frontend build succeeded.
        pending: Edits that still need a follow-up compile.
    """
    if pending or state.checkpoint is None:
        _write_compile_result(None)
        return
    # Save the daemon's actual watch scope. Re-discovering roots in the
    # worker can include a new top-level tree the daemon does not watch yet.
    _write_compile_result({
        "success": success,
        "snapshot": _snapshot_digest(state.checkpoint),
        "root": str(state.root),
        "roots": list(map(str, state.roots)),
        "known": list(map(str, state.known)),
        "globals": list(map(str, state.globals_)),
        "globs": list(state.globs),
        "directories": {
            str(path): listing for path, listing in state.directories.items()
        },
    })


def _recorded_inputs(
    manifest: dict[str, Any],
    paths: Iterable[Path],
) -> tuple[page_cache.FileValidator, dict[Path, list[str]]]:
    """Find the manifest entries of input files.

    A file is recorded whole, as function slices (``<file>::<function>``),
    or both. Only the entries the manifest still references count: the file
    table keeps the ones a rebuild dropped.

    Args:
        manifest: Last successful build.
        paths: The input files.

    Returns:
        A validator for the manifest's file table and each recorded file's entries.
    """
    from reflex.compiler import disk_cache

    files = manifest["files"]
    wanted = {str(path): path for path in paths}
    entries: dict[Path, list[str]] = {}
    for key in disk_cache.manifest_dependency_entries(manifest):
        if key in files and (path := wanted.get(page_cache.dep_file(key))) is not None:
            entries.setdefault(path, []).append(key)
    return page_cache.FileValidator(files), entries


def _unbuilt_changes(state: _WatchState) -> set[Path]:
    """Recorded compile inputs that differ from the manifest on disk.

    Args:
        state: The current watch state.

    Returns:
        The inputs edited since the last build wrote its manifest.
    """
    from reflex.compiler import disk_cache

    if (manifest := disk_cache.load_manifest()) is None:
        return set()
    validator, entries = _recorded_inputs(manifest, state.known)
    checkpoint = state.checkpoint or {}
    listings = {
        stamp.listing.key: stamp.listing.digest
        for path in state.directories
        if isinstance(stamp := checkpoint.get(path), _DirectoryStamp)
    }
    changes = dependencies.changed_membership(manifest, state.glob_matches, listings)
    # An absent global has no entry for the file validator to check.
    changes.update(
        path
        for name in manifest.get("globals_absent", ())
        if checkpoint.get(path := Path(name)) is not None
        and page_cache.file_entry(name) is not None
    )
    changes.update(
        path for path, keys in entries.items() if not validator.unchanged(keys)
    )
    return changes


def _built_inputs(paths: set[Path]) -> set[Path]:
    """Inputs the manifest records with their current content.

    Args:
        paths: The input files.

    Returns:
        The paths that have entries, all unchanged.
    """
    from reflex.compiler import disk_cache

    if (manifest := disk_cache.load_manifest()) is None:
        return set()
    validator, entries = _recorded_inputs(manifest, paths)
    return {path for path, keys in entries.items() if validator.unchanged(keys)}


def _missed_changes(before: _Snapshot, after: _Snapshot) -> set[Path]:
    """Inputs that changed between two dependency snapshots.

    Args:
        before: Snapshot taken before the watcher was torn down.
        after: Snapshot taken once it is about to be re-armed.

    Returns:
        The paths whose metadata differs (or that appeared/disappeared).
    """
    return {p for p in before.keys() | after.keys() if before.get(p) != after.get(p)}


def _edits_during_compile(
    before: _Snapshot,
    previous_directories: dependencies.DirectoryInputs,
    state: _WatchState,
) -> set[Path]:
    """Distinguish missed edits from changes to the manifest's dependency set.

    Args:
        before: Input snapshot taken before compilation.
        previous_directories: Listing observations used for the earlier snapshot.
        state: The newly compiled manifest's watch state.

    Returns:
        Paths that still need to be compiled.
    """
    after = (
        state.checkpoint
        if state.checkpoint is not None
        else _dependency_snapshot(state)
    )
    pending = _missed_changes(before, after)

    # A cached import can drop a source file from the manifest. Recheck
    # dropped paths without keeping them in the new watch set.
    dropped = pending - after.keys()
    for path, stamp in _snapshot(dropped, previous_directories).items():
        if stamp == before[path]:
            pending.remove(path)

    # A newly recorded input needs another build only when its current
    # contents no longer match the manifest.
    appeared = pending - before.keys()
    for path in appeared & state.directories.keys():
        stamp = after[path]
        if (
            isinstance(stamp, _DirectoryStamp)
            and stamp.listing == state.directories[path]
        ):
            pending.remove(path)
    if files := appeared & state.known:
        pending -= _built_inputs(files)
    return pending


def _first_party_module_names(roots: list[Path]) -> set[str]:
    """Names of all loaded modules belonging to the user's first-party packages.

    First-party top-level package names are inferred from the *regular* modules
    whose ``__file__`` resolves under a reload root (a plain attribute read, no
    namespace-package ``__path__`` recalculation, which is lazy and would break
    while ``sys.modules`` is being mutated). Every loaded module sharing one of
    those top-level names is then first-party, which captures namespace packages
    (they have no ``__file__``) purely by name string.

    Args:
        roots: The resolved reload roots.

    Returns:
        The set of ``sys.modules`` keys to purge.
    """
    top_level = {
        name.partition(".")[0] for name in page_cache.first_party_modules(tuple(roots))
    }
    if not top_level:
        return set()
    return {name for name in sys.modules if name.partition(".")[0] in top_level}


def _reset_first_party(roots: list[Path]) -> None:
    """Make this interpreter clean w.r.t. first-party code before re-importing.

    Purges the user's first-party modules from ``sys.modules`` and resets the
    cross-module registries/caches that would otherwise pin old class objects.
    Third-party modules are left imported and warm.

    The state registry is reset surgically, not blanket-cleared: a class body
    in a module that survives the purge (framework internals, installed or
    workspace packages) never re-executes in this process, so clearing its
    registration would lose the state from the app's state tree — and from the
    compiled contexts file — permanently. Those registrations are kept; states
    from purged modules re-register on re-import, and the runtime-created
    states in ``reflex.istate.dynamic`` re-register when the code that
    created them runs again: a page re-evaluating, or a purged module
    re-importing. One a surviving module created at import is kept too.

    Args:
        roots: The resolved reload roots whose modules are first-party.
    """
    purged = _first_party_module_names(roots)
    for name in purged:
        sys.modules.pop(name, None)
    # The import-system finder caches were inherited from the warm parent via
    # fork and are now stale (they reference the purged modules); without this a
    # re-import can resolve a stale spec for a since-changed module.
    importlib.invalidate_caches()

    from reflex_base.components.memo import MEMOS
    from reflex_base.registry import RegistrationContext
    from reflex_base.vars.base import reset_unique_variable_names

    import reflex.istate.dynamic as istate_dynamic
    from reflex.state import BaseState, _frontend_schema, all_base_state_classes

    # A purged module re-registers its memos when it re-imports; a renamed or
    # deleted memo must not survive from the parent (a name collision with the
    # old registration, or a memo file the app no longer defines).
    for key in [key for key in MEMOS if key[1] in purged]:
        del MEMOS[key]
    # The re-imported modules draw the names a cold process draws at import.
    reset_unique_variable_names()
    ctx = RegistrationContext.ensure_context()
    page_states = _page_defined_states()
    kept = [
        cls
        for name, cls in ctx.base_states.items()
        if (page_states is None or name not in page_states)
        and _survives_purge(cls, page_states is not None)
    ]
    ctx.base_states.clear()
    ctx.base_state_substates.clear()
    ctx.event_handlers.clear()
    all_base_state_classes.clear()
    # Kept classes' per-class caches stay valid; these caches span the tree.
    BaseState.get_class_substate.cache_clear()
    _frontend_schema.cache_clear()
    # Locally-defined states are attached to ``reflex.istate.dynamic`` under
    # collision-suffixed names; with the warm parent's attributes in place,
    # every re-created state would drift to a new suffix and diverge from the
    # names the (cold) backend computes. Reset the module so re-created states
    # get their fresh-process names, keeping the names of the kept ones.
    kept_dynamic = {
        cls.__name__ for cls in kept if cls.__module__ == istate_dynamic.__name__
    }
    for attr in [
        name
        for name in vars(istate_dynamic)
        if not name.startswith("__") and name not in kept_dynamic
    ]:
        delattr(istate_dynamic, attr)
    # Original registration order, so parents always precede their children.
    for cls in kept:
        ctx._register_base_state(cls)
        all_base_state_classes[cls.get_full_name()] = None
    ctx.decorated_pages.clear()
    object.__setattr__(ctx, "_app", None)
    # The import graph caches each module's parsed import edges; a changed file
    # may import differently now, so drop it to force a re-parse. Cross-compile
    # page reuse comes from the on-disk manifest. The reads attributed to the
    # purged modules are re-recorded as they re-execute.
    page_cache.clear_import_graph()
    page_cache.forget_module_reads()
    _reset_model_metadata()


def _page_defined_states() -> set[str] | None:
    """The states the last compile recorded as defined by a page's evaluation.

    They are re-created when the page re-evaluates, so they never survive a
    reset.

    Returns:
        The full names of the page-defined states, or None without a
        manifest to tell them from the states created at import.
    """
    from reflex.compiler import disk_cache, state_cache

    if (manifest := disk_cache.load_manifest()) is None:
        return None
    return state_cache.hit_page_states(manifest, set())


def _survives_purge(cls: type, page_states_known: bool) -> bool:
    """Whether a registered state stays registered across the first-party purge.

    A state's code re-registers it when it runs again, which only happens
    for a purged module: a module-level state stays iff its module survives
    the purge, and a ``reflex.istate.dynamic`` state (a function-local class,
    a ``ComponentState`` instance) iff the module that created it at import
    survives. A state a page defines is re-created when the page
    re-evaluates (see :func:`_page_defined_states`); without a manifest to
    tell them apart, every dynamic state is dropped.

    Args:
        cls: The registered state class.
        page_states_known: Whether a manifest told the page-defined states
            apart from the ones created at import.

    Returns:
        True when the state is kept.
    """
    import reflex.istate.dynamic as istate_dynamic

    module_name = getattr(cls, "__module__", None)
    if module_name == istate_dynamic.__name__:
        if not page_states_known:
            return False
        # A local state remembers its module; a ComponentState instance is
        # created from a class defined in its creating module.
        module_name = cls.__dict__.get("__original_module__")
        if module_name is None:
            origin = cls.__bases__[0]
            module_name = getattr(origin, "__module__", None)
        if module_name == istate_dynamic.__name__:
            return False
    if module_name is None:
        return False
    module = sys.modules.get(module_name)
    return module is not None and getattr(module, "__file__", None) is not None


def _reset_model_metadata() -> None:
    """Clear the SQLAlchemy/SQLModel table + model registries.

    ``rx.Model`` subclasses (including ones a docs demo ``exec``s) register their
    table in a process-global ``MetaData`` that lives in the framework, which the
    forked child inherits warm and populated. Re-evaluating a page that defines
    such a model would then raise ``Table '...' is already defined``. A fresh
    respawn never hits this (empty registry); resetting here restores that
    fresh-process contract. Only a loaded model layer holds tables; one a page
    imports first starts empty, as in a fresh process.
    """
    if (sqlmodel := sys.modules.get("sqlmodel")) is not None:
        sqlmodel.SQLModel.metadata.clear()
    if (model := sys.modules.get("reflex.model")) is None:
        return
    # Without the DB extras these are stubs that have no registries.
    with contextlib.suppress(AttributeError):
        model.Model.metadata.clear()
    with contextlib.suppress(AttributeError):
        model.ModelRegistry.models.clear()
        model.ModelRegistry._metadata = None


#: Name of the env var carrying the changed-path hint to a cold compile child.
_CHANGED_ENV = "REFLEX_COMPILE_CHANGED"
#: Where the daemon and its children write bytecode caches (under the
#: backend dir). Timestamp-based ``.pyc`` files are keyed by whole-second
#: mtime and size, so a second same-size edit within a second of the compile
#: that cached the first would import stale bytecode; a private cache lets
#: the daemon drop the entries of the files that changed, with no other
#: process writing them back.
_PYCACHE_DIR = ".pycache_daemon"
#: Name of the env var telling a cold compile child to predict dynamic state names.
_PREDICT_ENV = "REFLEX_COMPILE_PREDICT_DYNAMIC_NAMES"
#: Exit code of a compile child whose dynamic state name prediction failed; the
#: daemon compiles again in a fresh child without prediction.
_RETRY_EXIT_CODE = 3
#: Lock whose OS lock the daemon holds while a compile is in progress, so a
#: backend reload worker can wait for the fresh stateful-pages marker. The
#: lock files live in Reflex's per-user data directory, keyed by the backend
#: dir they guard (see ``path_ops._file_lock_path``): a ``rm -rf .web`` while
#: the daemon runs must not unlink the lock it holds.
_COMPILE_LOCK_FILE = ".compile_in_progress"
#: Give up waiting on the lock after this long (a wedged daemon must not hang
#: the backend forever; its own watchdog is ``_COMPILE_TIMEOUT``).
_LOCK_WAIT_TIMEOUT = _COMPILE_TIMEOUT + 10
#: The result and input metadata of the latest compile attempt. A pending
#: attempt is stored as JSON null so workers keep waiting for a result.
_BUILT_INPUTS_FILE = ".compiled_inputs.json"
#: Briefly retry Windows readers that prevent atomically replacing the record.
_BUILT_INPUTS_WRITE_ATTEMPTS = 3
_BUILT_INPUTS_RETRY_DELAY = 0.01
#: Lock whose OS lock the daemon holds for its lifetime. Backend reload
#: workers skip frontend compilation while it is held. A file, not an
#: environment variable: workers may be forked from a ``forkserver`` whose
#: environment predates ``reflex run`` deciding to start the daemon.
_DAEMON_LOCK_FILE = ".compile_daemon"
#: How long a lock holder waits out a worker's momentary probe of the lock.
_LOCK_ACQUIRE_TIMEOUT = 1.0


def _lock_path() -> Path:
    """Return the compile-in-progress lock file.

    Returns:
        The lock file, in the per-user data directory.
    """
    from reflex.utils import prerequisites

    return path_ops._file_lock_path(
        prerequisites.get_backend_dir().resolve() / _COMPILE_LOCK_FILE
    )


def _daemon_lock_path() -> Path:
    """Return the daemon ownership lock file.

    Returns:
        The lock file, in the per-user data directory.
    """
    from reflex.utils import prerequisites

    return path_ops._file_lock_path(
        prerequisites.get_backend_dir().resolve() / _DAEMON_LOCK_FILE
    )


def _acquire_lock(path: Path) -> int | None:
    """Take the OS lock on ``path``, waiting out other processes' probes of it.

    Args:
        path: The lock file.

    Returns:
        The descriptor holding the lock, or None when another process keeps it.
    """
    deadline = time.monotonic() + _LOCK_ACQUIRE_TIMEOUT
    while (descriptor := path_ops.try_lock(path)) is None:
        if time.monotonic() > deadline:
            return None
        time.sleep(0.005)
    return descriptor


def _daemon_claimed() -> bool:
    """Check the child itself before trusting a ready marker.

    Returns:
        True after the child has taken the daemon lock.
    """
    return path_ops.is_locked(_daemon_lock_path())


def daemon_active() -> bool:
    """Whether frontend compilation belongs to a daemon or its supervisor.

    Returns:
        True even between children during a supervised restart.
    """
    lock = _daemon_lock_path()
    return path_ops.is_locked(lock) or path_ops.is_locked(
        lock.with_suffix(_SUPERVISOR_LOCK_SUFFIX)
    )


def owns_compilation() -> bool:
    """Whether this process should produce ``.web`` itself.

    False for a backend reload worker while a compile daemon owns the build;
    the daemon (and its forked compile children) carry
    ``REFLEX_COMPILE_DAEMON`` and always own it, and so does every other
    process (``reflex compile``, ``reflex export``): they asked for a
    compile. Whether a daemon runs is decided from the on-disk lock rather
    than inherited environment, which a ``forkserver`` started before
    ``reflex run`` chose the daemon would not carry.

    Returns:
        True if this process compiles the frontend.
    """
    return (
        environment.REFLEX_COMPILE_DAEMON.get()
        or not environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE.get()
        or not daemon_active()
    )


@contextlib.contextmanager
def _compile_lock() -> Iterator[bool]:
    """Hold the compile-in-progress lock while a hot-reload compile runs.

    The backend's reload worker reacts to the same file save as the daemon.
    Without this it can restart, read the previous ``stateful_pages`` marker
    and register the old state set before the daemon has rewritten it (see
    :func:`wait_for_compile`).

    Yields:
        Whether this process acquired the lock.
    """
    descriptor = _acquire_lock(_lock_path())
    try:
        yield descriptor is not None
    finally:
        # Closing releases the lock; the file stays so every holder and
        # waiter uses the same inode.
        if descriptor is not None:
            os.close(descriptor)


def _built_inputs_path() -> Path:
    """The built-inputs record under the backend dir.

    Returns:
        The record's path.
    """
    from reflex.utils import prerequisites

    return prerequisites.get_backend_dir() / _BUILT_INPUTS_FILE


def _claim_daemon() -> int | None:
    """Claim daemon ownership without exposing the previous build as ready.

    Returns:
        The ownership descriptor to keep open until shutdown, or None if a
        daemon is already running.

    Raises:
        OSError: When locking or removing the previous snapshot fails.
    """
    # A worker can observe ownership the instant we take the daemon lock.
    # Block readers first, and never clear another daemon's ready marker.
    with _compile_lock() as locked:
        if not locked:
            msg = "timed out waiting for the compile lock"
            raise TimeoutError(msg)
        if (descriptor := _acquire_lock(_daemon_lock_path())) is None:
            return None
        try:
            _built_inputs_path().unlink(missing_ok=True)
        except OSError:
            os.close(descriptor)
            raise
        return descriptor


def _write_compile_result(record: dict[str, object] | None) -> None:
    """Atomically record a pending or completed attempt for reload workers.

    Args:
        record: Build result with its watch inputs, or None while pending.
    """
    path = _built_inputs_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(record))
        for attempt in range(_BUILT_INPUTS_WRITE_ATTEMPTS):
            try:
                tmp.replace(path)
            except PermissionError:
                if (
                    not constants.IS_WINDOWS
                    or attempt == _BUILT_INPUTS_WRITE_ATTEMPTS - 1
                ):
                    raise
                time.sleep(_BUILT_INPUTS_RETRY_DELAY * (attempt + 1))
            else:
                return
    finally:
        tmp.unlink(missing_ok=True)


def _built_inputs_current() -> bool | None:
    """Read the result of the compile attempt for the current inputs.

    Returns:
        True for success, False for failure, or None while waiting on a result.
    """
    try:
        record = json.loads(_built_inputs_path().read_text())
        if not isinstance(record, dict) or not isinstance(record.get("success"), bool):
            return None
        state = _WatchState(
            roots=list(map(Path, record["roots"])),
            root=Path(record["root"]),
            known=set(map(Path, record["known"])),
            globals_=set(map(Path, record["globals"])),
            globs=set(record["globs"]),
            directories={
                Path(p): dependencies.Listing(*entry) if entry else None
                for p, entry in record["directories"].items()
            },
        )
        # Reuse the same filtered discovery as the watcher. Checking only
        # previously known files misses new sources, glob matches and listings.
        if _snapshot_digest(_dependency_snapshot(state)) == record["snapshot"]:
            return record["success"]
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        # A missing, incompatible or unreadable record cannot authorize a marker.
        return None
    return None


def wait_for_compile(timeout: float = _LOCK_WAIT_TIMEOUT) -> bool:
    """Block until the compile daemon has rewritten ``.web`` for the current inputs.

    Backend workers need the stateful-pages marker for the same edit, even
    when the watcher has not started compiling yet.

    Args:
        timeout: Maximum seconds to wait.

    Returns:
        True for a current build. False on failure, daemon exit or timeout.
    """
    lock = _lock_path()
    path = _built_inputs_path()
    deadline = time.monotonic() + timeout
    waited = False
    rejected = None
    retry_at = 0.0
    while (now := time.monotonic()) < deadline:
        if _daemon_claimed():
            # The record is atomically replaced. Avoid re-walking the same
            # stale tree every poll, but allow a reverted edit to settle.
            stamp = page_cache._stat_key(path)
            if (
                stamp is not None
                and (stamp != rejected or now >= retry_at)
                and not path_ops.is_locked(lock)
            ):
                result = _built_inputs_current()
                if (
                    result is not None
                    and page_cache._stat_key(path) == stamp
                    and not path_ops.is_locked(lock)
                ):
                    return result
                rejected = stamp
                retry_at = time.monotonic() + _WATCH_TIMEOUT_MS / 1000
        elif not path_ops.is_locked(
            _daemon_lock_path().with_suffix(_SUPERVISOR_LOCK_SUFFIX)
        ):
            return False
        if not waited:
            logger.debug(
                "Waiting for the compile daemon to finish the current compile."
            )
            waited = True
        time.sleep(0.02)
    return False


def _prepare_fork_parent(roots: list[Path]) -> None:
    """Make the warm parent a good fork base.

    Stops the framework's background threads (so ``_can_fork`` passes) and warms
    the per-process caches every child would otherwise rebuild: the first-party
    module classification and the compile cache's component-module lookups.

    Args:
        roots: The resolved reload roots.
    """
    _quiesce_parent()
    page_cache.first_party_modules(tuple(roots))
    # The graph also tracks app configuration outside the reload roots.
    if (source_roots := page_cache.first_party_roots()) != tuple(roots):
        page_cache.first_party_modules(source_roots)


def _use_private_pycache() -> None:
    """Point this process's bytecode cache at the daemon's private directory."""
    from reflex.utils import prerequisites

    sys.pycache_prefix = str(prerequisites.get_backend_dir().resolve() / _PYCACHE_DIR)


def _forget_bytecode(changed: Iterable[Path]) -> None:
    """Drop the cached bytecode of the changed modules before re-importing them.

    Args:
        changed: The changed paths.
    """
    for path in changed:
        if path.suffix == ".py":
            with contextlib.suppress(OSError):
                Path(importlib.util.cache_from_source(str(path))).unlink(
                    missing_ok=True
                )


def _child_compile(
    roots: list[Path],
    prerender_routes: bool,
    changed: set[Path] | None = None,
    predict: bool = False,
) -> None:
    """Reset first-party state, re-import the app fresh, and compile incrementally.

    Runs in a forked child (POSIX) or a one-shot subprocess (Windows). Must not
    return normally on error; the caller maps the exit code to success/failure.

    Args:
        roots: The resolved reload roots.
        prerender_routes: Whether to prerender routes during compile.
        changed: The paths the watcher reported for this reload, when known.
            Lets the incremental rebuild skip validating pages that depend on
            none of them.
        predict: Whether to predict dynamic state names (see
            ``state_cache.set_dynamic_name_prediction``).
    """
    from reflex.compiler import rebuild, state_cache
    from reflex.utils import prerequisites

    _use_private_pycache()
    if changed:
        _forget_bytecode(changed)
    rebuild.set_changed_hint(changed)
    state_cache.set_dynamic_name_prediction(predict)
    # Timed in three steps so every hot reload reports where it spent its time
    # (resetting state vs re-importing first-party code vs compiling).
    t0 = time.perf_counter()
    _reset_first_party(roots)
    t1 = time.perf_counter()
    app, _ = prerequisites.get_and_validate_app(reload=False)
    t2 = time.perf_counter()
    app._compile(prerender_routes=prerender_routes, use_rich=True, trigger="hot_reload")
    t3 = time.perf_counter()
    logger.info(
        f"Hot reload {t3 - t0:.2f}s (reset {t1 - t0:.2f}s, "
        f"reimport {t2 - t1:.2f}s, compile {t3 - t2:.2f}s)"
    )


if sys.platform != "win32":

    def _kill_child(pid: int) -> None:
        """Kill and reap a forked compile child.

        Args:
            pid: The child's pid.
        """
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)
        with contextlib.suppress(OSError):
            os.waitpid(pid, 0)

    def _await_child(pid: int) -> int:
        """Reap a forked compile child, killing it if it exceeds the watchdog timeout.

        The child never outlives the daemon: a daemon stopped while a compile
        runs (SIGTERM from ``reflex run``, Ctrl-C) kills the child on its way
        out, so the child does not keep the locks and write ``.web`` after the
        run ended.

        Args:
            pid: The forked child's pid.

        Returns:
            The child's exit code; 1 on timeout or a signal (a signal-killed
            child, such as Ctrl-C during shutdown, is a quiet failure).
        """
        deadline = time.monotonic() + _COMPILE_TIMEOUT
        try:
            while True:
                done, status = os.waitpid(pid, os.WNOHANG)
                if done == pid:
                    code = os.waitstatus_to_exitcode(status)
                    return code if code >= 0 else 1
                if time.monotonic() > deadline:
                    _kill_child(pid)
                    logger.error(
                        "Compile child timed out; killed it, keeping last build."
                    )
                    return 1
                time.sleep(0.02)
        except BaseException:
            _kill_child(pid)
            raise


def _die_with_parent() -> None:
    """Ask the kernel to kill this forked child when its parent dies (Linux)."""
    if sys.platform != "linux":
        return
    with contextlib.suppress(Exception):
        import ctypes

        pr_set_pdeathsig = 1
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(pr_set_pdeathsig, signal.SIGKILL)


def _quiesce_parent() -> None:
    """Stop the framework's own background threads before forking.

    The telemetry worker (a ``ThreadPoolExecutor`` thread) outlives the
    initial compile's ``compile`` event and would otherwise make every later
    ``_can_fork`` check fail, silently downgrading each hot reload to a cold
    subprocess. Anything the user's app started at import time is out of our
    hands and still forces the fallback.
    """
    from reflex.utils import telemetry

    telemetry._shutdown_executor()


def _os_thread_count() -> int | None:
    """Count this process's OS threads, including native ones Python cannot see.

    Returns:
        The thread count from ``/proc`` (Linux), else None.
    """
    try:
        with Path("/proc/self/status").open() as status:
            for line in status:
                if line.startswith("Threads:"):
                    return int(line.split()[1])
    except (OSError, ValueError):
        return None
    return None


def _can_fork() -> bool:
    """Whether forking is safe right now (POSIX and the process is single-threaded).

    Forking a multi-threaded process and then running Python (not exec) inherits
    locks held by threads that don't exist in the child. The
    user app, imported warm in the parent, may have started a background thread
    at import time, so this is checked per compile.

    Returns:
        True if a per-compile ``fork()`` is safe.
    """
    if not hasattr(os, "fork"):
        return False
    _quiesce_parent()
    if threading.active_count() == 1:
        # A native thread that just finished (the file watcher's, the progress
        # bar's) may still be winding down; give it a moment so the fork is
        # really single-threaded.
        deadline = time.monotonic() + 0.25
        while (count := _os_thread_count()) is not None and count > 1:
            if time.monotonic() > deadline:
                logger.warning(
                    f"Compile daemon: {count} OS threads still alive; "
                    "falling back to a cold subprocess."
                )
                return False
            time.sleep(0.005)
        return True
    others = [
        t.name for t in threading.enumerate() if t is not threading.current_thread()
    ]
    logger.warning(
        "Compile daemon: cannot fork a warm child while other threads are "
        f"alive ({', '.join(others)}); falling back to a cold subprocess."
    )
    return False


def _single_threaded() -> bool:
    """Whether this process runs one thread, so a ``fork()`` is safe.

    Returns:
        True if no other Python or OS thread is alive.
    """
    return threading.active_count() == 1 and (_os_thread_count() or 1) == 1


def compiled_in_predicting_child(attempt: Callable[[], bool]) -> bool:
    """Run a cold incremental compile in a forked child that predicts state names.

    A failed prediction has already registered states under other names, so
    it runs in a copy-on-write child. On any other outcome than a compile,
    the caller compiles exactly in this process (which also reports errors).

    Skipped where a caller already chose the mode, such as the daemon's
    exact retry, and where there is no manifest to compile from.

    Args:
        attempt: Runs the incremental compile; returns True when it compiled.

    Returns:
        True when the child compiled.
    """
    from reflex.compiler import disk_cache, state_cache

    if (
        sys.platform == "win32"
        or not hasattr(os, "fork")
        or state_cache.predict_dynamic_names is not None
        or not _single_threaded()
        or disk_cache.load_manifest() is None
    ):
        return False
    pid = os.fork()
    if pid == 0:  # child
        code = 1
        try:
            _die_with_parent()
            state_cache.set_dynamic_name_prediction(True)
            code = 0 if attempt() else 2
        except state_cache.DynamicStatePredictionError as exc:
            _log_failed_prediction(exc)
        except BaseException:  # the caller's exact compile reports it
            pass
        finally:
            os._exit(code)
    return _await_child(pid) == 0


def _compile_once(
    roots: list[Path], prerender_routes: bool, changed: set[Path] | None = None
) -> bool:
    """Run one incremental compile in an isolated child; report success.

    The first child predicts dynamic state names, re-evaluating only the
    changed pages. When the prediction fails, a fresh child compiles again
    without it, re-evaluating every page that defines such states.

    Args:
        roots: The resolved reload roots.
        prerender_routes: Whether to prerender routes during compile.
        changed: The paths the watcher reported for this reload, when known.

    Returns:
        True if the child compiled successfully, else False.
    """
    code = _run_compile_child(roots, prerender_routes, changed, predict=True)
    if code == _RETRY_EXIT_CODE:
        code = _run_compile_child(roots, prerender_routes, changed, predict=False)
    return code == 0


def _log_failed_prediction(exc: Exception) -> None:
    """Report why a compile child gives up its dynamic state name prediction.

    Args:
        exc: The failed prediction.
    """
    logger.info(
        f"Compile cache: {exc}; compiling again, re-evaluating every page that "
        "defines dynamic states"
    )


def _run_compile_child(
    roots: list[Path],
    prerender_routes: bool,
    changed: set[Path] | None,
    *,
    predict: bool,
) -> int:
    """Compile in an isolated child process and return its exit code.

    Uses a copy-on-write ``fork()`` when safe (warm), else a fresh subprocess
    (Windows, or when the warm parent is no longer single-threaded).

    Args:
        roots: The resolved reload roots.
        prerender_routes: Whether to prerender routes during compile.
        changed: The paths the watcher reported for this reload, when known.
        predict: Whether the child predicts dynamic state names.

    Returns:
        0 on success, ``_RETRY_EXIT_CODE`` when the prediction failed, else
        a failure code.
    """
    from reflex.compiler import state_cache
    from reflex.utils import prerequisites, telemetry

    # The child spools its telemetry (the compile event) for the daemon to
    # send once the child is gone: a forked child must not start the
    # telemetry thread, nor touch macOS's proxy lookup after a fork, and
    # ``os._exit`` would drop what it queued.
    spool = prerequisites.get_backend_dir().resolve() / f".telemetry.{uuid.uuid4().hex}"
    try:
        with environment.REFLEX_TELEMETRY_SPOOL.override(spool):
            if sys.platform != "win32" and _can_fork():
                pid = os.fork()
                if pid == 0:  # child
                    code = 0
                    try:
                        _die_with_parent()
                        _child_compile(roots, prerender_routes, changed, predict)
                    except state_cache.DynamicStatePredictionError as exc:
                        _log_failed_prediction(exc)
                        code = _RETRY_EXIT_CODE
                    except BaseException:  # report any failure, never crash the daemon
                        logger.exception("Hot reload compile failed.")
                        code = 1
                    finally:
                        os._exit(code)
                return _await_child(pid)

            # No fork (Windows) or unsafe to fork: a fresh (cold) subprocess compiles.
            env = {**os.environ}
            if changed is not None:
                env[_CHANGED_ENV] = "\n".join(sorted(str(p) for p in changed))
            if predict:
                env[_PREDICT_ENV] = "1"
            try:
                proc = subprocess.run(
                    [sys.executable, "-m", "reflex.utils.compile_daemon", "--once"],
                    check=False,
                    timeout=_COMPILE_TIMEOUT,
                    env=env,
                )
            except subprocess.TimeoutExpired:
                logger.error(
                    "Compile subprocess timed out; keeping the last good build."
                )
                return 1
            return proc.returncode
    finally:
        # Send the child's events directly, even inside an outer spool.
        with environment.REFLEX_TELEMETRY_SPOOL.override(None):
            telemetry.send_spooled(spool)


def _warm_start(roots: list[Path], prerender_routes: bool) -> tuple[str, bool]:
    """Import the app into the warm parent, and compile it unless already done.

    The import keeps the app and its third-party deps resident for
    copy-on-write children. The parent never evaluates a page: evaluation can
    add members to the states it imported, which a child reusing that page
    must not inherit. A failure (e.g. the app is mid-edit and broken) must NOT
    kill the daemon; the watch loop recompiles on the edit that fixes it.

    Args:
        roots: The watched roots.
        prerender_routes: Whether to prerender routes.

    Returns:
        Installed package fingerprint and whether the initial build succeeded.
    """
    from reflex.utils import prerequisites

    precompiled = os.environ.pop("REFLEX_COMPILE_DAEMON_PRECOMPILED", None)
    success = True
    with _compile_lock():
        try:
            prerequisites.get_app()
        except _Terminated:
            raise
        except BaseException:  # tolerate a broken initial state; keep watching
            success = False
            logger.exception("Initial import failed; watching for a fix.")
        _prepare_fork_parent(roots)
        packages = page_cache.installed_packages()
        if not precompiled:
            with log.timing(logger, "Compile daemon: initial compile"):
                success = _compile_once(roots, prerender_routes)
                if not success:
                    logger.error("Initial compile failed; watching for a fix.")
    return packages, success


def _serve() -> int:
    """Run the warm compile daemon: initial compile, then watch-and-recompile.

    Returns:
        The process exit code: :data:`_RESTART_EXIT_CODE` to be started
        afresh after a global config change, else 0.
    """
    root = Path.cwd()
    prerender_routes = bool(os.environ.get("REFLEX_PRERENDER_ROUTES"))
    roots = _reload_roots()
    parent_pid = os.getppid()
    _use_private_pycache()
    packages, ok = _warm_start(roots, prerender_routes)

    state = _WatchState.build(roots, root)
    state.checkpoint = _dependency_snapshot(state)
    logger.info("Compile daemon ready (warm); watching for changes.")
    # The first snapshot is the watch baseline; edits made since the last build
    # wrote the manifest raise no event, so compile them now.
    pending = _unbuilt_changes(state)
    _record_compile_result(state, success=ok, pending=pending)

    def alive() -> bool:
        # Never outlive reflex-run: if our parent died we were reparented.
        return os.getppid() == parent_pid

    # Changes a failed compile never applied. The manifest only moves on a
    # successful compile, so they stay in the changed hint until one succeeds;
    # otherwise the hint's stat-free hit shortcut would reuse their pages.
    unapplied: set[Path] = set()
    while alive():
        changed = pending or _next_changes(state, alive, packages)
        if changed is None:
            break
        if not changed or page_cache.installed_packages() != packages:
            # Workers cannot see package changes in the filesystem snapshot.
            with _compile_lock():
                _write_compile_result(None)
            logger.info("Installed packages changed; restarting compile daemon.")
            return _RESTART_EXIT_CODE
        changed = changed | unapplied
        from reflex.compiler.invalidation import format_path_list

        logger.info(
            f"Compile daemon: change detected in {format_path_list(map(str, changed), root)}"
        )

        # A change to a genuinely-global input (rxconfig/lockfiles, or a reflex
        # upgrade) can't be applied to the warm parent (it imported the old
        # version); exit so ``reflex run`` starts a daemon that loads the new
        # world. (An in-place ``execv`` would leave ``reflex run`` holding a
        # dead handle on Windows, where it starts a new process.)
        if changed & state.globals_:
            logger.info("Global config changed; restarting compile daemon.")
            return _RESTART_EXIT_CODE

        before = (
            state.checkpoint
            if state.checkpoint is not None
            else _dependency_snapshot(state)
        )
        previous_directories = state.directories
        state.roots = roots = _reload_roots()
        with _compile_lock():
            ok = _compile_once(roots, prerender_routes, changed)
            # Refresh what is watched from the new manifest so a newly
            # referenced content file becomes watched.
            state = _WatchState.build(roots, root)
            state.checkpoint = _dependency_snapshot(state)
            pending = _edits_during_compile(before, previous_directories, state)
            # Invalidate even the previous marker before releasing the lock.
            # It cannot tell workers about a newly discovered dependency.
            _record_compile_result(state, success=ok, pending=pending)
        unapplied = set() if ok else changed
        if not ok:
            logger.error("Compile failed; keeping the last good build.")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point for ``python -m reflex.utils.compile_daemon``.

    Args:
        argv: Command-line arguments (defaults to ``sys.argv[1:]``).

    Returns:
        Process exit code.
    """
    argv = sys.argv[1:] if argv is None else argv
    if "--once" in argv:
        changed_env = os.environ.get(_CHANGED_ENV)
        changed = (
            {Path(line) for line in changed_env.splitlines() if line}
            if changed_env is not None
            else None
        )
        from reflex.compiler import state_cache

        try:
            _child_compile(
                _reload_roots(),
                bool(os.environ.get("REFLEX_PRERENDER_ROUTES")),
                changed,
                bool(os.environ.get(_PREDICT_ENV)),
            )
        except state_cache.DynamicStatePredictionError as exc:
            _log_failed_prediction(exc)
            return _RETRY_EXIT_CODE
        except BaseException:  # report any failure, never crash
            logger.exception("Hot reload compile failed.")
            return 1
        return 0
    # Held for the process lifetime, so backend workers defer to this daemon
    # exactly while it lives (see ``daemon_active``). Forked compile children
    # share the lock; a restarted daemon takes it afresh.
    try:
        descriptor = _claim_daemon()
    except OSError as exc:
        logger.warning(
            f"Compile daemon: cannot claim compilation ({exc}); "
            "backend workers compile instead."
        )
        return 0
    if descriptor is None:
        logger.warning(
            "Another compile daemon owns this project's .web; leaving the "
            "compiles to it."
        )
        return 0
    # ``reflex run`` stops the daemon with SIGTERM; raising lets the compile
    # in progress kill its child on the way out (see ``_await_child``).
    try:
        signal.signal(signal.SIGTERM, _exit_on_sigterm)
        return _serve()
    except KeyboardInterrupt:
        return 0  # clean shutdown (Ctrl-C); no traceback
    except SystemExit:
        return 0
    finally:
        os.close(descriptor)


class _Terminated(SystemExit):
    """The ``SystemExit`` SIGTERM raises, which no compile failure handler keeps."""


def _exit_on_sigterm(signum: int, frame: object) -> None:
    """Turn SIGTERM into a ``SystemExit`` that unwinds the daemon.

    Args:
        signum: The signal number.
        frame: The interrupted frame.

    Raises:
        SystemExit: Always.
    """
    raise _Terminated(0)


if __name__ == "__main__":
    # ``python -m`` executes this file as ``__main__``, a second copy of the
    # module. Run the importable module instead, so its logger sits in the
    # ``reflex`` tree and no state is split between two copies.
    from reflex.utils.compile_daemon import main as _main

    sys.exit(_main())
