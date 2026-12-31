"""Tests for explicit UTF-8 encoding in build_cache and compile_daemon JSON I/O."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from reflex.utils import build_cache, compile_daemon


def test_digest_frontend_metadata_reads_utf8(tmp_path: Path, monkeypatch) -> None:
    """_digest_frontend_metadata should read UTF-8 metadata even under non-UTF-8 defaults."""
    meta_path = tmp_path / "metadata.json"
    meta_path.write_text(
        json.dumps({"project": "café_日本語"}, ensure_ascii=False),
        encoding="utf-8",
    )

    real_open = Path.open

    def open_with_ascii_default(self, mode="r", *args, **kwargs):
        if self == meta_path and "b" not in mode and kwargs.get("encoding") is None:
            kwargs["encoding"] = "ascii"
        return real_open(self, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", open_with_ascii_default)

    digest = hashlib.sha256()
    build_cache._digest_frontend_metadata(digest, meta_path)
    assert digest.hexdigest()


def test_compile_result_uses_utf8(tmp_path: Path, monkeypatch) -> None:
    """_write_compile_result and _built_inputs_current should explicitly use UTF-8."""
    inputs_path = tmp_path / "built_inputs.json"
    monkeypatch.setattr(compile_daemon, "_built_inputs_path", lambda: inputs_path)

    real_open = Path.open
    write_encodings: list[str | None] = []

    def tracking_open(self, mode="r", *args, **kwargs):
        path_str = os.fspath(self)
        if path_str.startswith(os.fspath(inputs_path)) and "w" in mode:
            write_encodings.append(kwargs.get("encoding"))
        elif (
            path_str == os.fspath(inputs_path)
            and "r" in mode
            and kwargs.get("encoding") is None
        ):
            kwargs["encoding"] = "ascii"
        return real_open(self, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", tracking_open)

    compile_daemon._write_compile_result(
        {
            "success": True,
            "roots": [str(tmp_path / "café")],
            "root": str(tmp_path),
            "known": [],
            "globals": [],
            "globs": [],
            "directories": {},
        }
    )

    assert write_encodings == ["utf-8"]
    # Overwrite with raw non-ASCII JSON to ensure the read path also forces UTF-8.
    inputs_path.write_text(
        json.dumps({"success": "café"}, ensure_ascii=False),
        encoding="utf-8",
    )
    assert compile_daemon._built_inputs_current() is None
