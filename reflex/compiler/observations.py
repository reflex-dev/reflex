"""Fingerprint environment and directory reads without storing their contents."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterator
from typing import Any


def digest(value: object) -> str:
    """Hash a read result, retaining order and distinguishing missing values.

    Args:
        value: Observed input, or an error number for an unavailable directory.

    Returns:
        An opaque fingerprint.
    """
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()


def _entry(entry: os.DirEntry[Any]) -> tuple[str, bool, bool, bool]:
    """Capture the name and type information exposed by a directory scan.

    Args:
        entry: An entry yielded to the caller.

    Returns:
        Its decoded name and directory, file and symlink flags.
    """
    return os.fsdecode(entry.name), entry.is_dir(), entry.is_file(), entry.is_symlink()


def listing(names: list[Any]) -> str:
    """Hash listdir results identically for bytes and text paths.

    Args:
        names: Names returned by the original listing.

    Returns:
        Ordered name fingerprint.
    """
    return digest([os.fsdecode(name) for name in names])


def current(key: str) -> str:
    """Re-read a previously recorded non-file input during validation.

    Args:
        key: Input kind and variable name or directory path.

    Returns:
        Current input fingerprint.
    """
    kind, _, name = key.partition(":")
    if kind == "env":
        return digest(os.environ.get(name))
    try:
        if kind == "list":
            return listing(os.listdir(name))  # noqa: PTH208
        with os.scandir(name) as entries:
            return digest([_entry(entry) for entry in entries])
    except OSError as exc:
        return digest(exc.errno)


class ObservedScandir(Iterator[os.DirEntry[Any]]):
    """Pass through the native iterator, committing its digest on exhaustion.

    An abandoned or partially consumed scan retains an empty fingerprint that
    can never match a complete listing. No extra scan or eager read is needed.
    """

    def __init__(self, entries: Any, key: str, targets: list[dict[str, str]]) -> None:
        """Watch the iterator without changing when the caller consumes entries.

        Args:
            entries: Original os.scandir iterator.
            key: Directory input key.
            targets: Direct and shared observations awaiting a fingerprint.
        """
        self._entries = entries
        self._key = key
        self._targets = targets
        self._values: list[tuple[str, bool, bool, bool]] = []

    def __enter__(self) -> ObservedScandir:
        """Enter the underlying iterator's context.

        Returns:
            This observing iterator.
        """
        self._entries.__enter__()
        return self

    def __exit__(self, *args: Any) -> None:
        """Close the underlying iterator.

        Args:
            args: Context exit details.
        """
        self.close()

    def close(self) -> None:
        """Stop recording, including when a caller deliberately stops early."""
        self._targets.clear()
        self._entries.close()

    def __next__(self) -> os.DirEntry[Any]:
        """Return the next entry, recording only what was actually encountered.

        Returns:
            The original DirEntry, retaining all native metadata and methods.

        Raises:
            StopIteration: Once the directory is exhausted.
        """
        try:
            entry = next(self._entries)
        except StopIteration:
            if self._targets:
                result = digest(self._values)
                for target in self._targets:
                    target[self._key] = result
                self._targets.clear()
            raise
        if self._targets:
            try:
                self._values.append(_entry(entry))
            except OSError:
                # A type lookup must never turn a successful iteration into
                # a failure. Keep the non-reusable fingerprint for this scan.
                self._targets.clear()
        return entry
