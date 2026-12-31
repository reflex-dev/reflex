"""Opt-in local caching of pristine production frontend build output."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import stat
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Protocol

from reflex_base import constants
from reflex_base.constants.base import Javascript
from reflex_base.environment import environment
from reflex_base.utils import console
from typing_extensions import Buffer

from reflex.utils import path_ops
from reflex.utils.exec import frontend_env

logger = logging.getLogger(__name__)

_CACHE_DIR = "reflex.build-cache"
_INPUT_KEY = "input"
_INPUTS_KEY = "inputs"
_OUTPUT_KEY = "output"
_ENVIRONMENT_INPUT = "environment"
_GENERATED_ROOT_ENTRIES = {
    _CACHE_DIR,
    constants.Dirs.BUILD_DIR,
    ".react-router",
    "reflex.install_frontend_packages.cached",
    # Reflex's own compile bookkeeping: asset mtimes and the compile manifest.
    ".asset-manifest.json",
    "reflex_compile_cache.json",
}
_DEPENDENCY_CACHE_ENTRIES = {".vite", ".vite-temp", ".cache"}
_TELEMETRY_FIELDS = {
    "last_reflex_run_datetime",
    "last_version_check_datetime",
    "last_version_check_attempt_datetime",
}
_VERSION_CHECK_PREFIXES = (
    "last_version_check_datetime_",
    "last_version_check_attempt_datetime_",
)
# Variables the stock build never reads, so they identify a session rather than
# a build: Reflex's own switches and the shell, terminal, SSH, service-manager
# and CI-run identity. Values a custom build may embed, such as a commit or
# build number, stay tracked; frontend_env already drops the backend secrets.
_IGNORED_BUILD_ENVIRONMENT_KEYS = frozenset({
    "REFLEX_FRONTEND_BUILD_CACHE",
    "REFLEX_FRONTEND_BUILD_CACHE_IGNORE_ENV",
    "REFLEX_LOGLEVEL",
    "_",
    "OLDPWD",
    "SHLVL",
    "HOSTNAME",
    "WINDOWID",
    "SSH_AGENT_PID",
    "SSH_AUTH_SOCK",
    "SSH_CLIENT",
    "SSH_CONNECTION",
    "SSH_TTY",
    "TERM_SESSION_ID",
    "ITERM_SESSION_ID",
    "TMUX",
    "TMUX_PANE",
    "STY",
    "GPG_TTY",
    "XDG_SESSION_ID",
    "DBUS_SESSION_BUS_ADDRESS",
    "INVOCATION_ID",
    "JOURNAL_STREAM",
    "GITHUB_RUN_ID",
    "GITHUB_RUN_ATTEMPT",
})


class _Digest(Protocol):
    """Protocol for the portion of a hash object used by cache fingerprints."""

    def update(self, data: Buffer, /) -> None:
        """Add data to the digest."""


def _is_generated(relative: str) -> bool:
    """Identify paths omitted from the frontend input fingerprint.

    Args:
        relative: POSIX path relative to the frontend working directory.

    Returns:
        Whether the path belongs to generated output or a transient cache.
    """
    top, _, rest = relative.partition("/")
    return top in _GENERATED_ROOT_ENTRIES or (
        top == Javascript.NODE_MODULES
        and rest.partition("/")[0] in _DEPENDENCY_CACHE_ENTRIES
    )


def _remove_cache_entry(path: Path) -> None:
    """Remove local cache data without following or chmodding a symlink target.

    Args:
        path: Cache entry to discard.
    """
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.exists():
        shutil.rmtree(path)


def _digest_symlink(digest: _Digest, root: Path, path: Path, *, inputs: bool) -> None:
    """Hash a tracked symlink and validate its resolved target.

    Args:
        digest: The digest receiving the symlink identity.
        root: The root of the tracked tree.
        path: The symlink path.
        inputs: Whether this is the frontend input tree.

    Raises:
        ValueError: The link loops, leaves the tree, or reaches generated output.
    """
    try:
        target = path.resolve(strict=True)
    except RuntimeError as error:
        msg = "Build input contains a symlink loop"
        raise ValueError(msg) from error
    if not inputs or not target.is_relative_to(root):
        msg = "Build cache cannot track an external symlink"
        raise ValueError(msg)
    target_relative = target.relative_to(root).as_posix()
    if _is_generated(target_relative):
        msg = "Build input links to an untracked generated directory"
        raise ValueError(msg)
    digest.update(json.dumps([str(path.readlink()), target_relative]).encode())


def _digest_frontend_metadata(digest: _Digest, path: Path) -> None:
    """Hash frontend metadata without private telemetry timestamps.

    Args:
        digest: The digest receiving the frontend metadata.
        path: The frontend metadata file.

    Raises:
        ValueError: Frontend metadata is not a JSON object.
    """
    metadata = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(metadata, dict):
        msg = "Frontend metadata must be an object"
        raise ValueError(msg)
    digest.update(
        json.dumps(
            {
                key: value
                for key, value in metadata.items()
                if key not in _TELEMETRY_FIELDS
                and not key.startswith(_VERSION_CHECK_PREFIXES)
            },
            sort_keys=True,
        ).encode()
    )


def _digest_regular_file(
    digest: _Digest, path: str, relative: str, info: os.stat_result, *, inputs: bool
) -> None:
    """Hash a file's content or installed-dependency metadata.

    Args:
        digest: The digest receiving file metadata.
        path: The file path.
        relative: The POSIX path relative to the tracked tree.
        info: The file status metadata.
        inputs: Whether this is the frontend input tree.

    Raises:
        ValueError: Frontend metadata is not a JSON object.
    """
    if inputs and relative.partition("/")[0] == Javascript.NODE_MODULES:
        digest.update(
            f"{info.st_dev},{info.st_ino},{info.st_size},"
            f"{info.st_mtime_ns},{info.st_ctime_ns}".encode()
        )
        return
    if inputs and relative == constants.Reflex.JSON:
        _digest_frontend_metadata(digest, Path(path))
        return
    with Path(path).open("rb") as source:
        digest.update(hashlib.file_digest(source, "sha256").digest())


def _digest_entry(
    digest: _Digest,
    root: Path,
    path: str,
    relative: str,
    info: os.stat_result,
    *,
    inputs: bool,
) -> str | None:
    """Hash one tree entry and return a directory that should be visited.

    Args:
        digest: The digest receiving entry data.
        root: The root of the tracked tree.
        path: The entry path.
        relative: The POSIX path relative to the tracked tree.
        info: The entry status metadata.
        inputs: Whether this is the frontend input tree.

    Returns:
        A physical child directory to visit, if applicable.

    Raises:
        ValueError: The entry is unsupported or cannot be safely tracked.
    """
    if stat.S_ISLNK(info.st_mode):
        _digest_symlink(digest, root, Path(path), inputs=inputs)
        return None
    if stat.S_ISDIR(info.st_mode):
        return path
    if stat.S_ISREG(info.st_mode):
        _digest_regular_file(digest, path, relative, info, inputs=inputs)
        return None
    msg = "Build cache only supports regular files and directories"
    raise ValueError(msg)


def _tree_digest(root: Path, *, inputs: bool = False) -> str:
    """Hash tracked tree entries, using change metadata for installed dependencies.

    Args:
        root: Directory to inspect without following directory symlinks.
        inputs: Whether this is the frontend input tree rather than a snapshot.

    Returns:
        A digest of names, file types, modes, and file content or dependency metadata.

    Raises:
        OSError: A file cannot be inspected or links outside the tracked tree.
        ValueError: The tree contains unsupported file types or invalid metadata.
    """
    if root.is_symlink():
        msg = "Build cache cannot inspect a symlink as its root"
        raise ValueError(msg)
    digest = hashlib.sha256()

    def visit(directory: str, prefix: str) -> None:
        """Hash entries in one directory and descend into physical directories.

        Args:
            directory: Directory within the tracked tree.
            prefix: The directory's relative POSIX path plus a trailing slash.
        """
        with os.scandir(directory) as entries:
            ordered_entries = sorted(entries, key=lambda entry: entry.name)
        for entry in ordered_entries:
            relative = prefix + entry.name
            if inputs and _is_generated(relative):
                continue
            info = entry.stat(follow_symlinks=False)
            digest.update(
                f"{relative}\0{info.st_mode}".encode(errors="surrogateescape")
            )
            if child_directory := _digest_entry(
                digest, root, entry.path, relative, info, inputs=inputs
            ):
                visit(child_directory, relative + "/")
            digest.update(b"\0")

    visit(str(root), "")
    return digest.hexdigest()


def _build_environment() -> dict[str, str]:
    """Fingerprint the effective build environment, excluding documented non-inputs.

    Returns:
        A digest of each tracked variable's value, by name. The snapshot keeps
        this mapping to name what changed on a miss, so it never holds a value.
    """
    ignored = _IGNORED_BUILD_ENVIRONMENT_KEYS
    if custom := environment.REFLEX_FRONTEND_BUILD_CACHE_IGNORE_ENV.get():
        ignored = ignored.union(name.strip() for name in custom.split(","))
    return {
        key: hashlib.sha256(
            f"{key}={value}".encode(errors="surrogateescape")
        ).hexdigest()[:16]
        for key, value in frontend_env(os.environ).items()
        if key not in ignored
    }


def _input_fingerprint(
    web_dir: Path, command: Sequence[str | Path]
) -> dict[str, object]:
    """Fingerprint local build inputs and the executing runtime, by input.

    Args:
        web_dir: Resolved frontend working directory.
        command: Production export command.

    Returns:
        JSON-compatible fingerprints of the build inputs on this machine.

    Raises:
        OSError: Installed dependencies or a runtime are missing.
        ValueError: An input cannot safely be tracked.
    """
    if not (web_dir / Javascript.NODE_MODULES).is_dir():
        msg = "Installed frontend dependencies are missing"
        raise ValueError(msg)
    runtime_paths = {str(command[0])}
    if node := path_ops.get_node_path():
        runtime_paths.add(str(node))
    runtimes = []
    for runtime in sorted(runtime_paths):
        path = Path(shutil.which(runtime) or runtime).resolve(strict=True)
        info = path.stat()
        # Lists, like the snapshot's JSON, so a reloaded fingerprint compares equal.
        runtimes.append([
            str(path),
            info.st_dev,
            info.st_ino,
            info.st_size,
            info.st_mtime_ns,
            info.st_ctime_ns,
        ])
    return {
        "workspace": str(web_dir),
        "reflex": constants.Reflex.VERSION,
        "command": [str(arg) for arg in command],
        "runtimes": runtimes,
        _ENVIRONMENT_INPUT: _build_environment(),
        "sources": _tree_digest(web_dir, inputs=True),
    }


def _fingerprint_key(fingerprint: dict[str, object]) -> str:
    """Reduce an input fingerprint to the key a snapshot is published under.

    Args:
        fingerprint: The build input fingerprints.

    Returns:
        A digest suitable for comparing builds on this machine.
    """
    return hashlib.sha256(json.dumps(fingerprint, sort_keys=True).encode()).hexdigest()


def _changed_inputs(previous: object, current: dict[str, object]) -> list[str]:
    """Name the inputs that differ between a snapshot and the current build.

    Args:
        previous: The fingerprints recorded with the snapshot.
        current: The current build's fingerprints.

    Returns:
        Changed input names, with the variables behind an environment change.
    """
    if not isinstance(previous, dict):
        return ["snapshot format"]
    changed = []
    for name, value in current.items():
        before = previous.get(name)
        if before == value:
            continue
        if isinstance(before, dict) and isinstance(value, dict):
            variables = sorted(
                key
                for key in before.keys() | value.keys()
                if before.get(key) != value.get(key)
            )
            name = f"{name} ({', '.join(variables)})"
        changed.append(name)
    return changed


class _FrontendBuildCache:
    """A single pending snapshot, published only after a successful full build."""

    def __init__(self, web_dir: Path, command: Sequence[str | Path]):
        """Record the inputs before running Vite.

        Args:
            web_dir: Resolved frontend directory.
            command: Production export command.
        """
        self.web_dir = web_dir
        self.command = command
        self.directory = web_dir / _CACHE_DIR
        # Under the build lock, pending snapshots belong to killed builds.
        for abandoned in self.directory.glob("pending-*"):
            shutil.rmtree(abandoned, ignore_errors=True)
        self.current = self.directory / "current"
        self.inputs = _input_fingerprint(web_dir, command)
        self.key = _fingerprint_key(self.inputs)
        self.pending: Path | None = None

    def restore(self) -> bool:
        """Restore a verified pristine snapshot.

        Returns:
            Whether Vite can be skipped.
        """
        snapshot = self.current / constants.Dirs.BUILD_DIR
        try:
            if self.current.is_symlink() or snapshot.is_symlink():
                return False
            metadata = json.loads(
                (self.current / "metadata.json").read_text(encoding="utf-8")
            )
            if not isinstance(metadata, dict):
                return False
            if metadata.get(_INPUT_KEY) != self.key:
                changed = _changed_inputs(metadata.get(_INPUTS_KEY), self.inputs)
                logger.info(
                    f"Not reusing the cached frontend build: {', '.join(changed)} changed."
                )
                return False
            if metadata.get(_OUTPUT_KEY) != _tree_digest(snapshot):
                logger.info("Not reusing the cached frontend build: it is damaged.")
                return False
            _remove_cache_entry(self.web_dir / constants.Dirs.BUILD_DIR)
            shutil.copytree(snapshot, self.web_dir / constants.Dirs.BUILD_DIR)
        except (OSError, ValueError):
            return False
        # Visible at the CLI's default level, which hides info during an export.
        console.print("Reusing cached production frontend build.")
        return True

    def capture(self) -> None:
        """Copy pristine Vite output before post-build hooks can mutate it."""
        try:
            self.directory.mkdir(exist_ok=True)
            self.pending = Path(tempfile.mkdtemp(prefix="pending-", dir=self.directory))
            source = self.web_dir / constants.Dirs.BUILD_DIR
            output_digest = _tree_digest(source)
            snapshot = self.pending / constants.Dirs.BUILD_DIR
            shutil.copytree(source, snapshot)
            if _tree_digest(snapshot) != output_digest:
                self.close()
                return
            (self.pending / "metadata.json").write_text(
                json.dumps({
                    _INPUT_KEY: self.key,
                    _INPUTS_KEY: self.inputs,
                    _OUTPUT_KEY: output_digest,
                })
            )
        except (OSError, ValueError) as error:
            self.close()
            logger.warning(
                f"Could not snapshot the frontend build; continuing without caching: {error}"
            )

    def commit(self) -> None:
        """Publish only if the complete build succeeded and tracked inputs stayed stable."""
        if self.pending is None:
            return
        try:
            if _input_fingerprint(self.web_dir, self.command) != self.inputs:
                logger.warning(
                    "Not caching the frontend build: its inputs changed while it ran."
                )
                return
            _remove_cache_entry(self.current)
            self.pending.replace(self.current)
            self.pending = None
        except (OSError, ValueError) as error:
            logger.warning(
                f"Could not publish the frontend build cache; continuing without caching: {error}"
            )

    def close(self) -> None:
        """Remove an unpublished snapshot without affecting the build result."""
        if self.pending is not None:
            shutil.rmtree(self.pending, ignore_errors=True)
            self.pending = None


@contextmanager
def frontend_build_cache(
    web_dir: Path, command: Sequence[str | Path]
) -> Iterator[_FrontendBuildCache | None]:
    """Manage the explicitly enabled local frontend build cache.

    Args:
        web_dir: Frontend working directory.
        command: Production export command.

    Yields:
        A cache handle, or None when disabled, when the workspace lock could not
        be taken, or when local inputs cannot be tracked.
    """
    with path_ops.file_lock(web_dir) as web_dir:
        directory = web_dir / _CACHE_DIR
        enabled = (
            environment.REFLEX_FRONTEND_BUILD_CACHE.get() and not constants.IS_WINDOWS
        )
        cache = None
        try:
            if not enabled:
                # A forced fresh build must not leave an older reusable snapshot,
                # with or without the lock: losing one can never reuse bad output.
                _remove_cache_entry(directory)
            elif not path_ops.holds_lock(web_dir):
                # Restore, capture, publication and cleanup all assume that no
                # other build is touching the workspace.
                logger.warning(
                    "Frontend build cache skipped: the workspace lock is unavailable."
                )
            elif not directory.is_symlink():
                cache = _FrontendBuildCache(web_dir, command)
        except (OSError, ValueError) as error:
            logger.warning(
                f"Frontend build cache unavailable; running a fresh production build: {error}"
            )
        try:
            yield cache
        finally:
            if cache is not None:
                cache.close()
