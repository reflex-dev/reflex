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
    file_path: Path, mode: Literal["w", "wb"] = "w"
) -> Generator[IO, None, None]:
    """Atomically replace a file with the contents written in the body.

    A symlinked destination keeps its link; the file it points to is replaced.

    Args:
        file_path: The destination file.
        mode: ``"w"`` for UTF-8 text or ``"wb"`` for bytes.

    Yields:
        The staging file. The target keeps its old contents until the body exits.
    """
    file_path = file_path.resolve()
    open_flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    temp_path = file_path.with_name(f".{file_path.name}.{secrets.token_hex(8)}.tmp")
    # Preserve the old Path.touch behavior by letting umask set new-file mode.
    temp_fd = os.open(temp_path, open_flags, 0o666)

    try:
        if file_path.exists():
            shutil.copymode(file_path, temp_path)
        temp_file = os.fdopen(temp_fd, mode, encoding=None if "b" in mode else "utf-8")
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
