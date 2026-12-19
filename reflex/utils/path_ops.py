"""Path operations."""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import stat
import sys
import threading
import unicodedata
from collections.abc import Callable, Iterator
from pathlib import Path

from reflex_base.config import get_config
from reflex_base.environment import environment

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

logger = logging.getLogger(__name__)
_LOCKS_DIR = "locks"
# Resolved paths locked by the current thread, so nested locks reenter.
_held_locks = threading.local()
# Open lock descriptors, closed in forked children that inherit them.
_lock_descriptors: set[int] = set()


def _forget_inherited_locks() -> None:
    """Drop lock ownership inherited through fork; the parent still holds it."""
    for descriptor in _lock_descriptors:
        os.close(descriptor)
    _lock_descriptors.clear()
    _held_locks.paths = set()


if sys.platform != "win32":
    os.register_at_fork(after_in_child=_forget_inherited_locks)

# Shorthand for join.
join = os.linesep.join


def write_file(path: str | Path, code: str):
    """Write the given code to the given path, skipping unchanged contents.

    Args:
        path: The path to write the code to.
        code: The code to write.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == code:
        return
    path.write_text(code, encoding="utf-8")


def _make_writable(path: Path) -> None:
    """Ensure a file or directory has user permissions needed for removal.

    Args:
        path: The file or directory to update.
    """
    with contextlib.suppress(OSError):
        mode = path.stat(follow_symlinks=False).st_mode
        if not stat.S_ISLNK(mode):
            needed = stat.S_IRWXU if stat.S_ISDIR(mode) else stat.S_IWUSR
            if mode & needed != needed:
                path.chmod(mode | needed)


class _AbortRmtree(BaseException):
    """Carry a fatal error out of shutil.rmtree without outer OSError wrapping."""

    def __init__(self, exc: BaseException) -> None:
        """Initialize the abort carrier with the original exception.

        Args:
            exc: Exception to re-raise after ``shutil.rmtree`` unwinds.
        """
        self.exc = exc


def _rmtree_with_chmod(path: Path, root: Path, seen: set[Path]) -> None:
    """Remove a directory tree, restoring user permissions on failure.

    Args:
        path: The directory to remove.
        root: Normalized lexical path of the top-level directory being removed.
        seen: Directories already retried after restoring permissions.
    """

    def on_error(
        func: Callable[..., object], failed_path: str | Path, exc: BaseException
    ) -> None:
        """Restore user permissions for a failed entry and retry removal.

        Args:
            func: Filesystem function that raised during ``shutil.rmtree``.
            failed_path: Path passed to ``func`` when removal failed.
            exc: Exception raised by ``func``.

        Raises:
            _AbortRmtree: Wrapper around the original or retried exception when
                removal cannot continue safely.
        """
        target = Path(failed_path)
        if isinstance(exc, FileNotFoundError) and func is os.rmdir:
            if target.resolve() in seen:
                return
            raise _AbortRmtree(exc) from None
        if not isinstance(exc, PermissionError):
            raise _AbortRmtree(exc) from None
        # Use abspath (not resolve) to avoid following symlinks or lstat inside unsearchable dirs.
        target_abs = Path(os.path.abspath(target))  # noqa: PTH100
        if target_abs != root and target_abs.is_relative_to(root):
            _make_writable(target.parent)
        # os.path.islink returns False on OSError; Path.is_symlink raises PermissionError.
        is_symlink = os.path.islink(failed_path)  # noqa: PTH114
        resolved = target.parent.resolve() if is_symlink else target.resolve()
        _make_writable(target)
        if func in (os.unlink, os.rmdir):
            try:
                func(failed_path)
            except OSError as retry_exc:
                raise _AbortRmtree(retry_exc) from None
            return
        if func in (os.open, os.scandir, os.listdir, os.lstat):
            if not is_symlink and resolved not in seen and target.is_dir():
                seen.add(resolved)
                try:
                    _rmtree_with_chmod(target, root, seen)
                except OSError as retry_exc:
                    raise _AbortRmtree(retry_exc) from None
                return
            if func is os.lstat and (is_symlink or target.is_file()):
                try:
                    target.unlink()
                except OSError as retry_exc:
                    raise _AbortRmtree(retry_exc) from None
                return
        raise _AbortRmtree(exc) from None

    try:
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=on_error)
        else:
            shutil.rmtree(path, onerror=lambda fn, fp, info: on_error(fn, fp, info[1]))
    except _AbortRmtree as abort:
        raise abort.exc from None


def chmod_rm(path: Path):
    """Remove a file or directory with chmod.

    Args:
        path: The path to the file or directory.
    """
    _make_writable(path)
    rm(path)


def rm(path: str | Path):
    """Remove a file or directory.

    Args:
        path: The path to the file or directory.
    """
    path = Path(path)
    if path.is_dir():
        _rmtree_with_chmod(
            path,
            Path(os.path.abspath(path)),  # noqa: PTH100
            set(),
        )
    elif path.is_file():
        try:
            path.unlink()
        except PermissionError:
            _make_writable(path.parent)
            _make_writable(path)
            path.unlink()


def copy_tree(
    src: str | Path,
    dest: str | Path,
    ignore: tuple[str, ...] | None = None,
):
    """Copy a directory tree.

    Args:
        src: The path to the source directory.
        dest: The path to the destination directory.
        ignore: Ignoring files and directories that match one of the glob-style patterns provided
    """
    src = Path(src)
    dest = Path(dest)
    if dest.exists():
        for item in dest.iterdir():
            rm(item)
    shutil.copytree(
        src,
        dest,
        ignore=shutil.ignore_patterns(*ignore) if ignore is not None else ignore,
        dirs_exist_ok=True,
    )


def cp(
    src: str | Path,
    dest: str | Path,
    overwrite: bool = True,
    ignore: tuple[str, ...] | None = None,
) -> bool:
    """Copy a file or directory.

    Args:
        src: The path to the file or directory.
        dest: The path to the destination.
        overwrite: Whether to overwrite the destination.
        ignore: Ignoring files and directories that match one of the glob-style patterns provided

    Returns:
        Whether the copy was successful.
    """
    src, dest = Path(src), Path(dest)
    if src == dest:
        return False
    if not overwrite and dest.exists():
        return False
    if src.is_dir():
        copy_tree(src, dest, ignore)
    else:
        shutil.copyfile(src, dest)
    return True


def mv(src: str | Path, dest: str | Path, overwrite: bool = True) -> bool:
    """Move a file or directory.

    Args:
        src: The path to the file or directory.
        dest: The path to the destination.
        overwrite: Whether to overwrite the destination.

    Returns:
        Whether the move was successful.
    """
    src, dest = Path(src), Path(dest)
    if src == dest:
        return False
    if not overwrite and dest.exists():
        return False
    rm(dest)
    shutil.move(src, dest)
    return True


def mkdir(path: str | Path):
    """Create a directory.

    Args:
        path: The path to the directory.
    """
    Path(path).mkdir(parents=True, exist_ok=True)


def ls(path: str | Path) -> list[Path]:
    """List the contents of a directory.

    Args:
        path: The path to the directory.

    Returns:
        A list of paths to the contents of the directory.
    """
    return list(Path(path).iterdir())


def which(program: str | Path) -> Path | None:
    """Find the path to an executable.

    Args:
        program: The name of the executable.

    Returns:
        The path to the executable.
    """
    which_result = shutil.which(program)
    return Path(which_result) if which_result else None


def use_system_bun() -> bool:
    """Check if the system bun should be used.

    Returns:
        Whether the system bun should be used.
    """
    return environment.REFLEX_USE_SYSTEM_BUN.get()


def get_node_bin_path() -> Path | None:
    """Get the node binary dir path.

    Returns:
        The path to the node bin folder.
    """
    return bin_path.parent.absolute() if (bin_path := get_node_path()) else None


def get_node_path() -> Path | None:
    """Get the node binary path.

    Returns:
        The path to the node binary file.
    """
    return which("node")


def get_npm_path() -> Path | None:
    """Get npm binary path.

    Returns:
        The path to the npm binary file.
    """
    return npm_path.absolute() if (npm_path := which("npm")) else None


def get_bun_path() -> Path | None:
    """Get bun binary path.

    Returns:
        The path to the bun binary file.
    """
    bun_path = get_config().bun_path
    if use_system_bun() or not bun_path.exists():
        bun_path = which("bun")
    return bun_path.absolute() if bun_path else None


def _file_lock_path(file_path: Path) -> Path:
    """Get the stable lock path for a file or directory.

    Args:
        file_path: The normalized path to lock.

    Returns:
        A path in Reflex's per-user data directory keyed by the target path.
    """
    normalized_path = os.path.normcase(os.fspath(file_path))
    if sys.platform == "darwin":
        # posixpath.normcase is a no-op on macOS, even when the underlying APFS
        # volume is case-insensitive and Unicode-normalizing.
        normalized_path = unicodedata.normalize("NFC", normalized_path).casefold()
    target_digest = hashlib.sha256(os.fsencode(normalized_path)).hexdigest()
    lock_directory = environment.REFLEX_DIR.get().expanduser() / _LOCKS_DIR
    return lock_directory / f"{target_digest}.lock"


def _lock_descriptor(descriptor: int) -> None:
    """Take the OS's exclusive lock on a lock file, waiting for other holders.

    Args:
        descriptor: The open lock file descriptor.
    """
    if sys.platform == "win32":
        while True:
            try:
                msvcrt.locking(descriptor, msvcrt.LK_LOCK, 1)
            except OSError as error:
                # LK_LOCK already waits between attempts, but gives up after
                # ten attempts while another writer may own it.
                if error.errno != errno.EDEADLK:
                    raise
            else:
                return
    else:
        fcntl.flock(descriptor, fcntl.LOCK_EX)


#: The errors with which a non-blocking lock reports another holder.
_LOCK_CONTENTION_ERRNOS = frozenset({
    errno.EACCES,
    errno.EAGAIN,
    errno.EWOULDBLOCK,
    errno.EDEADLK,
})


def _try_lock_descriptor(descriptor: int) -> bool:
    """Take the OS's exclusive lock on a lock file without waiting.

    Args:
        descriptor: The open lock file descriptor.

    Returns:
        Whether the lock was taken.

    Raises:
        OSError: When the file system cannot lock files.
    """
    try:
        if sys.platform == "win32":
            msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        if error.errno in _LOCK_CONTENTION_ERRNOS:
            return False
        raise
    return True


def try_lock(path: Path) -> int | None:
    """Take the OS's exclusive lock on ``path`` without waiting.

    The OS releases the lock when its last descriptor closes, including when
    the holder is killed, so a held lock always names a live owner. A pid file
    cannot: its process may be gone, or its pid reused by another process.

    Args:
        path: The lock file, created if missing.

    Returns:
        The descriptor holding the lock (closing it releases the lock), or None
        when another holder has it.

    Raises:
        OSError: When the file system cannot lock files.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        if _try_lock_descriptor(descriptor):
            return descriptor
    except OSError:
        os.close(descriptor)
        raise
    os.close(descriptor)
    return None


def is_locked(path: Path) -> bool:
    """Whether another descriptor holds the OS lock on ``path``.

    Args:
        path: The lock file.

    Returns:
        True while a holder has the lock; False when it is free, the file
        does not exist, or the file system cannot lock files (so nothing can
        hold it).
    """
    try:
        descriptor = os.open(path, os.O_RDWR)
    except FileNotFoundError:
        return False
    try:
        try:
            if not _try_lock_descriptor(descriptor):
                return True
        except OSError:
            return False
        if sys.platform == "win32":
            msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
        return False
    finally:
        # Closing releases a POSIX probe's lock.
        os.close(descriptor)


@contextlib.contextmanager
def file_lock(path: str | Path) -> Iterator[Path]:
    """Lock a file or directory across processes, or proceed unlocked if unavailable.

    The lock is a sidecar in Reflex's per-user data directory, so it never
    creates the target and survives the target being replaced. A thread that
    already holds a path's lock reenters it; other threads and processes wait.
    A forked child does not inherit ownership and waits for its parent.

    Args:
        path: The file or directory to lock.

    Yields:
        The resolved target path. Callers must still write atomically because
        read-only lock directories and unsupported locks use an unlocked fallback.
    """
    target = Path(path).resolve()
    held: set[Path] | None = getattr(_held_locks, "paths", None)
    if held is None:
        held = _held_locks.paths = set()
    if target in held:
        yield target
        return
    owner_pid = os.getpid()
    lock_fd = None
    locked = False
    try:
        try:
            lock_path = _file_lock_path(target)
            lock_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
            _lock_descriptors.add(lock_fd)
            _lock_descriptor(lock_fd)
            locked = True
        except OSError as error:
            logger.debug(f"Cannot lock {target}; proceeding unlocked: {error}")
        held.add(target)
        yield target
    finally:
        # A forked child leaving an inherited block owns neither the lock nor
        # the descriptor; its parent releases both.
        if os.getpid() == owner_pid:
            held.discard(target)
            if lock_fd is not None:
                _lock_descriptors.discard(lock_fd)
                if locked and sys.platform == "win32":
                    with contextlib.suppress(OSError):
                        msvcrt.locking(lock_fd, msvcrt.LK_UNLCK, 1)
                # Closing releases the OS lock, including when the body raises.
                # Keep the lock file so waiting writers always use the same inode.
                os.close(lock_fd)


def _write_json_file(file_path: Path, value: object) -> None:
    """Atomically replace a JSON file with a complete document.

    Args:
        file_path: The destination JSON file.
        value: The complete JSON value to write.
    """
    open_flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    temp_path = file_path.with_name(f".{file_path.name}.{secrets.token_hex(8)}.tmp")
    # Preserve the old Path.touch behavior by letting umask set new-file mode.
    temp_fd = os.open(temp_path, open_flags, 0o666)

    try:
        if file_path.exists():
            shutil.copymode(file_path, temp_path)
        temp_file = os.fdopen(temp_fd, "w", encoding="utf-8")
        temp_fd = -1
        with temp_file:
            json.dump(value, temp_file, ensure_ascii=False)
            temp_file.flush()
            os.fsync(temp_file.fileno())
        temp_path.replace(file_path)
    except BaseException:
        if temp_fd != -1:
            with contextlib.suppress(OSError):
                os.close(temp_fd)
        with contextlib.suppress(OSError):
            temp_path.unlink(missing_ok=True)
        raise


def update_json_file(file_path: str | Path, update_dict: dict[str, object]) -> None:
    """Update the contents of a json file.

    Args:
        file_path: the path to the JSON file.
        update_dict: object to update json.
    """
    with file_lock(file_path) as fp:
        fp.parent.mkdir(parents=True, exist_ok=True)
        # An absent or empty file represents an empty JSON object.
        json_object: dict[str, object] = {}
        if fp.exists() and fp.stat().st_size:
            with fp.open(encoding="utf-8") as json_file:
                json_object = json.load(json_file)

        json_object.update(update_dict)
        _write_json_file(fp, json_object)


def find_replace(directory: str | Path, find: str, replace: str):
    """Recursively find and replace text in files in a directory.

    Args:
        directory: The directory to search.
        find: The text to find.
        replace: The text to replace.
    """
    directory = Path(directory)
    for root, _dirs, files in os.walk(directory):
        for file in files:
            filepath = Path(root, file)
            text = filepath.read_text(encoding="utf-8")
            text = re.sub(find, replace, text)
            filepath.write_text(text, encoding="utf-8")


def samefile(file1: Path, file2: Path) -> bool:
    """Check if two files are the same.

    Args:
        file1: The first file.
        file2: The second file.

    Returns:
        Whether the files are the same. If either file does not exist, returns False.
    """
    if file1.exists() and file2.exists():
        return file1.samefile(file2)

    return False


def update_directory_tree(
    src: Path, dest: Path, *, on_copy: Callable[[Path], None] | None = None
):
    """Recursively copies a directory tree from src to dest.
    Only copies files if the destination file is missing or modified earlier than the source file.

    Args:
        src: Source directory
        dest: Destination directory
        on_copy: Optional callback receiving each destination file after it is copied.

    Raises:
        ValueError: If the source is not a directory
    """
    if not src.is_dir():
        msg = f"Source {src} is not a directory"
        raise ValueError(msg)

    # Ensure the destination directory exists
    dest.mkdir(parents=True, exist_ok=True)

    for item in src.iterdir():
        dest_item = dest / item.name

        if item.is_dir():
            # Recursively copy subdirectories
            update_directory_tree(item, dest_item, on_copy=on_copy)
        elif (
            item.is_file()
            and copy_file_if_newer(item, dest_item)
            and on_copy is not None
        ):
            on_copy(dest_item)


def copy_file_if_newer(src: Path, dest: Path) -> bool:
    """Copy a file unless the destination exists and is not older than the source.

    Args:
        src: The file to copy.
        dest: The destination file.

    Returns:
        Whether the file was copied.
    """
    if dest.exists() and src.stat().st_mtime <= dest.stat().st_mtime:
        return False
    shutil.copy2(src, dest)
    return True
