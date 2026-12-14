"""Publish compiler outputs and validate the previous build's artifacts."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path
from stat import S_ISREG
from tempfile import NamedTemporaryFile
from typing import TYPE_CHECKING, Any

from reflex.compiler import utils

if TYPE_CHECKING:
    from collections.abc import Callable

    from reflex_base.plugins import CompileContext

# Absolute path -> sha256:mtime_ns:size:ctime_ns:ino. The digest identifies
# the result, while the remaining fields avoid reading unmodified artifacts.
Inventory = dict[str, str]


@dataclass(slots=True)
class PendingBuild:
    """Keep metadata separate from files exposed to compiler plugins.

    A refresh failure still needs the original plugin sources, but leaves
    manifest unset so no future build reuses this generation.
    """

    files: dict[Path, str] = field(default_factory=dict)
    plugin_sources: dict[str, str] = field(default_factory=dict)
    manifest: dict[str, Any] | None = None

    def publish(self, post_compile: Callable[[], None] | None = None) -> None:
        """Write outputs and run compiler hooks before committing the manifest.

        Args:
            post_compile: Optional callback to run with the new files in place.
        """
        from reflex.compiler import disk_cache

        disk_cache._manifest_path().unlink(missing_ok=True)
        inventory = self.manifest["outputs"] if self.manifest is not None else {}
        publish(self.files, inventory)
        if post_compile is not None:
            post_compile()
        if self.manifest is not None:
            self.manifest["plugin_sources"] = self.plugin_sources
            disk_cache._write(self.manifest)


def atomic_write(path: Path, text: str) -> None:
    """Publish a complete manifest by replacing it on the same filesystem.

    Args:
        path: Destination manifest path.
        text: Serialized manifest.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(text.encode("utf-8"))
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _metadata(path: Path) -> str:
    """Describe a generated file without reading its contents.

    Args:
        path: Artifact to inspect.

    Returns:
        A stat fingerprint.

    Raises:
        OSError: If the artifact is not a regular file.
    """
    stat = path.stat()
    if not S_ISREG(stat.st_mode):
        msg = f"Expected a regular file at {path}"
        raise OSError(msg)
    return f"{stat.st_mtime_ns}:{stat.st_size}:{stat.st_ctime_ns}:{stat.st_ino}"


def _digest(code: str) -> str:
    """Hash the bytes written by the compiler's UTF-8 text writer.

    Args:
        code: The generated code before newline translation.

    Returns:
        The SHA-256 digest.
    """
    if os.linesep != "\n":
        code = code.replace("\n", os.linesep)
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def existing_pages(compile_ctx: CompileContext) -> Inventory:
    """Record already published pages for callers outside the output pipeline.

    Args:
        compile_ctx: Pages evaluated by the caller.

    Returns:
        Inventory of the page files on disk.
    """
    inventory = {}
    for page in compile_ctx.compiled_pages.values():
        if page.output_path is not None and page.output_code is not None:
            path = utils.resolve_path_of_web_dir(page.output_path)
            if path.is_file():
                # Only the publishing writer can vouch for the on-disk bytes.
                # Leave metadata empty to force verification before first reuse.
                inventory[str(path)] = f"{_digest(page.output_code)}:"
    return inventory


def valid(inventory: Inventory) -> bool:
    """Validate all reused outputs and refresh metadata for touched files.

    Args:
        inventory: Previous output fingerprints, updated in place.

    Returns:
        False on missing, unreadable or modified files.
    """
    try:
        for name, record in inventory.items():
            path = Path(name)
            digest, _, previous = record.partition(":")
            if len(digest) != 64 or not path.is_absolute():
                return False
            metadata = _metadata(path)
            # Windows ctime records creation time, not metadata changes.
            if os.name != "nt" and metadata == previous:
                continue
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    return False
            inventory[name] = f"{digest}:{metadata}"
    except (OSError, ValueError):
        return False
    return True


def publish(outputs: dict[Path, str], inventory: Inventory) -> None:
    """Write changed results before the caller commits the manifest.

    The inventory of reused files has already been validated. A page that
    re-evaluated to the same final code needs neither a read nor a write.

    Args:
        outputs: Generated code after plugin processing.
        inventory: Validated output fingerprints, updated in place.
    """
    for path, code in outputs.items():
        name = str(path)
        digest = _digest(code)
        if inventory.get(name, "").startswith(digest + ":"):
            continue
        try:
            utils.write_file(path, code)
        except UnicodeDecodeError:
            # The normal writer reads the previous output to avoid touching
            # identical text. A damaged artifact cannot be identical.
            path.write_text(code, encoding="utf-8")
        inventory[name] = f"{digest}:{_metadata(path)}"
