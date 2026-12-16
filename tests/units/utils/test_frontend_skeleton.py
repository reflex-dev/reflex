"""Tests for frontend package manifest synchronization."""

import json
import os
from pathlib import Path

import pytest
from reflex_base import constants

from reflex.utils import frontend_skeleton


@pytest.fixture
def package_json_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create isolated persisted and rendered package manifests.

    Args:
        tmp_path: Temporary app directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        The rendered package.json path.
    """
    monkeypatch.chdir(tmp_path)
    web_dir = tmp_path / constants.Dirs.WEB
    web_dir.mkdir()
    monkeypatch.setattr(frontend_skeleton, "get_web_dir", lambda: web_dir)
    root_package = frontend_skeleton.get_root_lockfile_path(constants.PackageJson.PATH)
    root_package.parent.mkdir()
    root_package.write_text(
        json.dumps({"dependencies": {"test-pkg": "1.0.0"}, "description": "Test app"})
    )
    package_path = web_dir / constants.PackageJson.PATH
    package_path.write_text(frontend_skeleton._compile_package_json())
    return package_path


@pytest.mark.parametrize(
    ("indent", "sort_keys", "newline"),
    [(None, False, ""), (2, False, "\n"), (None, True, ""), (2, True, "\n")],
)
def test_sync_root_package_json_ignores_formatting(
    package_json_path: Path, indent: int | None, sort_keys: bool, newline: str
):
    """Formatting and key order changes preserve the existing file.

    Args:
        package_json_path: The rendered package.json path.
        indent: JSON indentation used by the package manager.
        sort_keys: Whether to reorder JSON object keys.
        newline: Trailing whitespace added by the package manager.
    """
    formatted = (
        json.dumps(
            json.loads(package_json_path.read_text()),
            indent=indent,
            sort_keys=sort_keys,
        )
        + newline
    )
    package_json_path.write_text(formatted)
    frontend_skeleton.sync_web_lockfiles_to_root()
    original_mtime = package_json_path.stat().st_mtime_ns

    for _ in range(2):
        assert frontend_skeleton.sync_root_package_json_to_web() is False
        assert package_json_path.read_text() == formatted
        assert package_json_path.stat().st_mtime_ns == original_mtime


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("dependencies", {"test-pkg": "2.0.0"}),
        ("devDependencies", {"test-dev-pkg": "1.0.0"}),
        ("overrides", {"test-pkg": "2.0.0"}),
        ("scripts", {}),
        ("description", "Changed app"),
    ],
)
def test_sync_root_package_json_restores_content(package_json_path: Path, field, value):
    """Content differences still restore the persisted manifest and required scripts.

    Args:
        package_json_path: The rendered package.json path.
        field: Manifest field to change.
        value: Changed field value.
    """
    original = json.loads(package_json_path.read_text())
    package_json_path.write_text(json.dumps({**original, field: value}, indent=2))

    assert frontend_skeleton.sync_root_package_json_to_web() is True
    assert json.loads(package_json_path.read_text()) == original


@pytest.mark.parametrize("content", [None, "", "{invalid", "[]", "null", b"\xff{}"])
def test_sync_root_package_json_repairs_unusable_file(
    package_json_path: Path, content: str | bytes | None
):
    """Missing or invalid rendered manifests are replaced with the compiled object.

    Args:
        package_json_path: The rendered package.json path.
        content: Invalid file content (bytes that are not UTF-8), or None to
            remove the file.
    """
    original = json.loads(package_json_path.read_text())
    if content is None:
        package_json_path.unlink()
    elif isinstance(content, bytes):
        package_json_path.write_bytes(content)
    else:
        package_json_path.write_text(content)

    assert frontend_skeleton.sync_root_package_json_to_web() is (content is not None)
    assert json.loads(package_json_path.read_text()) == original


def _assert_bun_format(package_json_path: Path):
    """Assert a package.json is laid out the way bun rewrites it: UTF-8, LF only.

    Args:
        package_json_path: The package.json file to check.
    """
    raw = package_json_path.read_bytes()
    assert b"\r" not in raw
    content = raw.decode("utf-8")
    assert (
        content == json.dumps(json.loads(content), indent=2, ensure_ascii=False) + "\n"
    )


@pytest.mark.usefixtures("windows_text_io")
def test_rendered_package_json_matches_bun_format(package_json_path: Path):
    """Reflex renders package.json in bun's format, so bun rewrites leave no diff.

    Args:
        package_json_path: The rendered package.json path.
    """
    root_package = frontend_skeleton.get_root_lockfile_path(constants.PackageJson.PATH)
    root_package.write_text(
        json.dumps({"description": "Café ☃", "files": ["a", "b"]}), encoding="utf-8"
    )
    frontend_skeleton.initialize_package_json()
    _assert_bun_format(package_json_path)
    assert "Café ☃" in package_json_path.read_text(encoding="utf-8")

    package_json_path.write_text("{}")
    assert frontend_skeleton.sync_root_package_json_to_web() is True
    _assert_bun_format(package_json_path)


@pytest.mark.usefixtures("windows_text_io")
def test_update_package_json_overrides_matches_bun_format(
    package_json_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Merging the framework overrides writes package.json in bun's format.

    Args:
        package_json_path: The rendered package.json path.
        monkeypatch: Pytest monkeypatch fixture.
    """
    monkeypatch.setattr(constants.PackageJson, "OVERRIDES", {"test-pkg": "1.0.1"})
    package_json_path.write_text(json.dumps(json.loads(package_json_path.read_text())))

    assert frontend_skeleton.update_package_json_overrides() is True
    _assert_bun_format(package_json_path)


def test_write_package_json_atomic_utf8_lf(
    package_json_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Keep the old manifest until UTF-8/LF content is atomically committed.

    Args:
        package_json_path: The rendered package.json path.
        monkeypatch: Pytest monkeypatch fixture.
    """
    original = package_json_path.read_bytes()
    content = '{\n  "description": "café"\n}\n'
    original_replace = Path.replace
    replacements = []

    def inspect_replace(source: Path, target: Path):
        assert target == package_json_path
        assert target.read_bytes() == original
        assert source.read_bytes() == content.encode("utf-8")
        replacements.append(target)
        return original_replace(source, target)

    monkeypatch.setattr(Path, "replace", inspect_replace)
    frontend_skeleton._write_package_json(package_json_path, content)
    assert replacements == [package_json_path]
    assert package_json_path.read_bytes() == content.encode("utf-8")


def test_write_package_json_failed_replace_keeps_original(
    package_json_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Preserve the previous manifest and clean staging files on failure.

    Args:
        package_json_path: The rendered package.json path.
        monkeypatch: Pytest monkeypatch fixture.
    """
    original = package_json_path.read_bytes()

    def fail_replace(source: Path, target: Path):
        msg = "simulated replace failure"
        raise OSError(msg)

    monkeypatch.setattr(Path, "replace", fail_replace)
    with pytest.raises(OSError) as exc_info:
        frontend_skeleton._write_package_json(package_json_path, "{}\n")
    assert str(exc_info.value) == "simulated replace failure"
    assert package_json_path.read_bytes() == original
    assert list(package_json_path.parent.glob(f".{package_json_path.name}.*.tmp")) == []


@pytest.mark.parametrize("overrides", ["test-pkg@1.0.1", ["test-pkg"], 1])
def test_update_package_json_overrides_leaves_malformed_overrides(
    package_json_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    overrides: object,
):
    """A non-object ``overrides`` is left for the user to fix, with a warning.

    Args:
        package_json_path: The rendered package.json path.
        monkeypatch: Pytest monkeypatch fixture.
        caplog: Pytest log capture fixture.
        overrides: The malformed ``overrides`` value.
    """
    monkeypatch.setattr(constants.PackageJson, "OVERRIDES", {"test-pkg": "1.0.1"})
    content = json.dumps({"name": "app", "overrides": overrides})
    package_json_path.write_text(content)

    assert frontend_skeleton.update_package_json_overrides() is False
    assert package_json_path.read_text() == content
    expected = (
        f"Expected overrides in {package_json_path} to be a JSON object, got "
        f"{type(overrides).__name__}; not applying framework overrides "
        "['test-pkg']."
    )
    assert caplog.messages == [expected]


@pytest.mark.skipif(os.name == "nt", reason="POSIX directory permissions")
def test_write_manifest_in_read_only_directory(tmp_path: Path):
    """A writable manifest can still be updated when staging is forbidden."""
    manifest = tmp_path / "package.json"
    manifest.write_bytes(b"old")
    tmp_path.chmod(0o555)
    try:
        if os.access(tmp_path, os.W_OK):
            pytest.skip("directory permissions are not enforced")
        frontend_skeleton._write_package_json(manifest, "{}\n")
        assert manifest.read_bytes() == b"{}\n"
        with pytest.raises(PermissionError):
            frontend_skeleton._write_package_json(tmp_path / "missing", "{}\n")
    finally:
        tmp_path.chmod(0o700)


def test_write_manifest_respects_read_only_file(tmp_path: Path):
    """A writable parent must not override a read-only manifest."""
    manifest = tmp_path / "package.json"
    manifest.write_bytes(b"old")
    manifest.chmod(0o444)
    try:
        if os.access(manifest, os.W_OK):
            pytest.skip("file permissions are not enforced")
        with pytest.raises(PermissionError):
            frontend_skeleton._write_package_json(manifest, "{}\n")
        assert manifest.read_bytes() == b"old"
        assert list(tmp_path.iterdir()) == [manifest]
    finally:
        manifest.chmod(0o600)
