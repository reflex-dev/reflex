"""Fingerprint environment and config reads, path presence and directory listings."""

from __future__ import annotations

import dataclasses
import enum
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from reflex.compiler.queries import fingerprint


def _plain(value: Any) -> Any:
    """Describe a config value by what the environment can change about it.

    Strings from the environment parse to scalars, enums, paths and their
    collections. Any other object comes from Python code in rxconfig.py or
    the app, which are tracked as files, so its type stands for it.

    Args:
        value: A config field's value.

    Returns:
        A JSON-compatible description.
    """
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, enum.Enum):
        return _plain(value.value)
    if isinstance(value, os.PathLike):
        return os.fspath(value)
    if isinstance(value, list | tuple):
        return [_plain(item) for item in value]
    if isinstance(value, set | frozenset):
        return sorted(map(repr, map(_plain, value)))
    if isinstance(value, dict):
        return [[_plain(key), _plain(item)] for key, item in value.items()]
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return [
            type(value).__qualname__,
            [_plain(getattr(value, field.name)) for field in dataclasses.fields(value)],
        ]
    return f"<{type(value).__module__}.{type(value).__qualname__}>"


def setting(value: Any) -> str:
    """Fingerprint a config field's value.

    Args:
        value: The value read.

    Returns:
        A digest of :func:`_plain`.
    """
    return fingerprint(_plain(value))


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
    return fingerprint([os.fsdecode(name) for name in names])


def current(key: str) -> str:
    """Re-read a previously recorded non-file input during validation.

    Args:
        key: Input kind and variable name or directory path.

    Returns:
        Current input fingerprint.
    """
    kind, _, name = key.partition(":")
    if kind == "env":
        return fingerprint(os.environ.get(name))
    if kind == "config":
        from reflex_base.config import get_config

        return setting(getattr(get_config(), name, None))
    try:
        if kind == "exists":
            return "present" if Path(name).exists() else "absent"
        if kind == "lexists":
            return "present" if os.path.lexists(name) else "absent"
        if kind == "list":
            return listing(os.listdir(name))  # noqa: PTH208
        with os.scandir(name) as entries:
            return fingerprint([_entry(entry) for entry in entries])
    except OSError as exc:
        return fingerprint(exc.errno)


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
                result = fingerprint(self._values)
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
