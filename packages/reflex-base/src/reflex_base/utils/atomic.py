"""Atomic file replacement shared by cache and frontend writers."""

from __future__ import annotations

import contextlib
import os
import secrets
import shutil
from collections.abc import Generator
from pathlib import Path
from typing import IO, Literal


@contextlib.contextmanager
def atomic_write(
    file_path: Path, mode: Literal["w", "wb"] = "w", *, allow_in_place: bool = False
) -> Generator[IO, None, None]:
    """Atomically replace a file with the contents written in the body.

    A symlinked destination keeps its link; the file it points to is replaced.

    Args:
        file_path: The destination file.
        mode: ``"w"`` for UTF-8 text or ``"wb"`` for bytes.
        allow_in_place: Honor the original file's write permissions and allow
            a direct write when the directory forbids creating a staging file.
            Only use this with fully serialized data.

    Yields:
        The staging file, or the existing file for an in-place write.
    """
    file_path = file_path.resolve()
    open_flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    temp_path = file_path.with_name(f".{file_path.name}.{secrets.token_hex(8)}.tmp")
    existing = file_path.is_file()
    if allow_in_place and existing:
        # A rename only checks the directory. Check the file without truncating it.
        os.close(os.open(file_path, os.O_WRONLY))
    encoding = None if "b" in mode else "utf-8"
    try:
        # Let the umask set new-file permissions. Stage existing files privately.
        temp_fd = os.open(temp_path, open_flags, 0o600 if existing else 0o666)
    except PermissionError:
        if not allow_in_place or not existing:
            raise
        with file_path.open(mode, encoding=encoding) as file:
            yield file
        return

    try:
        if existing:
            shutil.copymode(file_path, temp_path)
        temp_file = os.fdopen(temp_fd, mode, encoding=encoding)
        temp_fd = -1
        with temp_file:
            yield temp_file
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


def write_bytes(file_path: Path, data: bytes) -> None:
    """Replace a writable file atomically when directory permissions allow it.

    Args:
        file_path: Destination that previously supported direct writes.
        data: Complete serialized contents, prepared before any in-place write.
    """
    with atomic_write(file_path, "wb", allow_in_place=True) as file:
        file.write(data)
