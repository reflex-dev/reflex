"""Tests for reflex.utils.build."""

from __future__ import annotations

import gzip
import json
import zipfile
from pathlib import Path

import pytest
from pytest_mock import MockerFixture
from reflex_base import constants

from reflex.plugins import EmbedPlugin, Plugin
from reflex.utils import build, path_ops


@pytest.mark.parametrize("suffix", [".gz", ".br", ".zst"])
@pytest.mark.parametrize("component_name", list(constants.ComponentName))
def test_zip_precompressed_sidecars(
    tmp_path: Path, suffix: str, component_name: constants.ComponentName
):
    """Skip recompression for frontend sidecars and preserve backend compression."""
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    source = b"export const greeting = 'hello';\n" * 100
    sidecar = gzip.compress(source)
    (static_dir / "app.js").write_bytes(source)
    (static_dir / f"app.js{suffix}").write_bytes(sidecar)
    target = tmp_path / "frontend.zip"

    build._zip(
        component_name=component_name,
        target=target,
        root_directory=static_dir,
        exclude_venv_directories=False,
    )

    with zipfile.ZipFile(target) as archive:
        assert archive.read("app.js") == source
        assert archive.read(f"app.js{suffix}") == sidecar
        assert archive.getinfo("app.js").compress_type == zipfile.ZIP_DEFLATED
        assert archive.getinfo(f"app.js{suffix}").compress_type == (
            zipfile.ZIP_STORED
            if component_name == constants.ComponentName.FRONTEND
            else zipfile.ZIP_DEFLATED
        )


def test_zip_excludes_files_and_hardlink_aliases(tmp_path: Path):
    """Archive exclusions must match file identity, including hard-linked aliases."""
    root = tmp_path / "app"
    root.mkdir()
    (root / "app.py").write_text("print('app')")
    excluded_file = root / "secret.txt"
    excluded_file.write_text("secret")
    (root / "alias.txt").hardlink_to(excluded_file)
    excluded_dir = root / "excluded"
    excluded_dir.mkdir()
    (excluded_dir / "private.txt").write_text("private")
    target = tmp_path / "backend.zip"

    build._zip(
        component_name=constants.ComponentName.BACKEND,
        target=target,
        root_directory=root,
        exclude_venv_directories=True,
        files_to_exclude={excluded_file, excluded_dir, root / "missing"},
    )

    with zipfile.ZipFile(target) as archive:
        assert archive.namelist() == ["app.py"]
        assert archive.read("app.py") == b"print('app')"


@pytest.mark.skipif(constants.IS_WINDOWS, reason="Requires directory symlinks")
def test_zip_excludes_directory_symlink_aliases(tmp_path: Path):
    """An excluded directory must also be skipped through a symbolic link."""
    root = tmp_path / "app"
    root.mkdir()
    excluded_dir = root / "excluded"
    excluded_dir.mkdir()
    (excluded_dir / "private.txt").write_text("private")
    (root / "alias").symlink_to(excluded_dir, target_is_directory=True)
    target = tmp_path / "backend.zip"

    build._zip(
        component_name=constants.ComponentName.BACKEND,
        target=target,
        root_directory=root,
        exclude_venv_directories=True,
        files_to_exclude={excluded_dir},
    )

    with zipfile.ZipFile(target) as archive:
        assert archive.namelist() == []


@pytest.mark.skipif(constants.IS_WINDOWS, reason="Requires directory symlinks")
def test_zip_archives_external_directory_symlink_under_link_path(tmp_path: Path):
    """Files below a directory symlink pointing outside the app are archived under the link."""
    root = tmp_path / "app"
    root.mkdir()
    (root / "app.py").write_text("print('app')")
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "mod.py").write_text("X = 1")
    (root / "shared").symlink_to(shared, target_is_directory=True)
    target = tmp_path / "backend.zip"

    build._zip(
        component_name=constants.ComponentName.BACKEND,
        target=target,
        root_directory=root,
        exclude_venv_directories=True,
    )

    with zipfile.ZipFile(target) as archive:
        assert sorted(archive.namelist()) == ["app.py", "shared/mod.py"]
        assert archive.read("shared/mod.py") == b"X = 1"


@pytest.mark.skipif(constants.IS_WINDOWS, reason="Requires symlinks")
def test_zip_skips_dangling_symlink_with_warning(tmp_path: Path, mocker: MockerFixture):
    """A dangling symlink is skipped with a warning instead of aborting the archive."""
    root = tmp_path / "app"
    root.mkdir()
    (root / "app.py").write_text("print('app')")
    (root / "gone").symlink_to(tmp_path / "does-not-exist")
    target = tmp_path / "backend.zip"
    warn = mocker.patch("reflex.utils.build.console.warn")

    build._zip(
        component_name=constants.ComponentName.BACKEND,
        target=target,
        root_directory=root.resolve(),
        exclude_venv_directories=True,
    )

    with zipfile.ZipFile(target) as archive:
        assert archive.namelist() == ["app.py"]
    warn.assert_called_once_with("Skipping dangling symlink gone")


@pytest.mark.skipif(constants.IS_WINDOWS, reason="Requires directory symlinks")
def test_zip_archives_each_file_once_through_internal_directory_symlink(
    tmp_path: Path,
):
    """A directory symlink to another directory of the app must not duplicate entries."""
    root = tmp_path / "app"
    root.mkdir()
    (root / "a.py").write_text("A = 1")
    real = root / "real"
    real.mkdir()
    (real / "b.py").write_text("B = 2")
    (root / "link").symlink_to(real, target_is_directory=True)
    target = tmp_path / "backend.zip"

    build._zip(
        component_name=constants.ComponentName.BACKEND,
        target=target,
        root_directory=root,
        exclude_venv_directories=True,
    )

    with zipfile.ZipFile(target) as archive:
        names = archive.namelist()
    assert sorted(names) == ["a.py", "real/b.py"]


@pytest.mark.skipif(constants.IS_WINDOWS, reason="Requires directory symlinks")
def test_zip_keeps_real_path_for_internal_symlink_to_nested_directory(
    tmp_path: Path,
):
    """A symlink sorting before its nested target must not replace the real path."""
    root = tmp_path / "app"
    nested = root / "pkg" / "sub"
    nested.mkdir(parents=True)
    (nested / "c.py").write_text("C = 3")
    (root / "sub").symlink_to(nested, target_is_directory=True)
    target = tmp_path / "backend.zip"

    build._zip(
        component_name=constants.ComponentName.BACKEND,
        target=target,
        root_directory=root,
        exclude_venv_directories=True,
    )

    with zipfile.ZipFile(target) as archive:
        assert archive.namelist() == ["pkg/sub/c.py"]


@pytest.mark.skipif(constants.IS_WINDOWS, reason="Requires directory symlinks")
def test_zip_walks_external_directory_symlink_loop_once(tmp_path: Path):
    """An outside directory linking back to itself is walked once, not repeatedly."""
    root = tmp_path / "app"
    root.mkdir()
    (root / "a.py").write_text("A = 1")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "b.py").write_text("B = 1")
    (outside / "back").symlink_to(outside, target_is_directory=True)
    (root / "ext").symlink_to(outside, target_is_directory=True)
    target = tmp_path / "backend.zip"

    build._zip(
        component_name=constants.ComponentName.BACKEND,
        target=target,
        root_directory=root.resolve(),
        exclude_venv_directories=True,
    )

    with zipfile.ZipFile(target) as archive:
        assert sorted(archive.namelist()) == ["a.py", "ext/b.py"]


@pytest.mark.skipif(constants.IS_WINDOWS, reason="Requires directory symlinks")
def test_zip_warns_when_second_symlink_reaches_archived_directory(
    tmp_path: Path, mocker: MockerFixture
):
    """A second symlink to an already archived outside directory is skipped with a warning."""
    root = tmp_path / "app"
    root.mkdir()
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "mod.py").write_text("X = 1")
    (root / "a_shared").symlink_to(shared, target_is_directory=True)
    (root / "b_shared").symlink_to(shared, target_is_directory=True)
    target = tmp_path / "backend.zip"
    warn = mocker.patch("reflex.utils.build.console.warn")

    build._zip(
        component_name=constants.ComponentName.BACKEND,
        target=target,
        root_directory=root.resolve(),
        exclude_venv_directories=True,
    )

    with zipfile.ZipFile(target) as archive:
        (archived_name,) = archive.namelist()
    archived_link = archived_name.split("/")[0]
    skipped_link = "b_shared" if archived_link == "a_shared" else "a_shared"
    warn.assert_called_once_with(
        f"Skipping directory {skipped_link}, already archived as {archived_link}"
    )


@pytest.mark.skipif(constants.IS_WINDOWS, reason="Requires symlinks")
def test_zip_skips_looping_file_symlink_with_warning(
    tmp_path: Path, mocker: MockerFixture
):
    """A symlink that resolves to itself is skipped with a warning."""
    root = tmp_path / "app"
    root.mkdir()
    (root / "a.py").write_text("A = 1")
    (root / "self").symlink_to(root / "self")
    target = tmp_path / "backend.zip"
    warn = mocker.patch("reflex.utils.build.console.warn")

    build._zip(
        component_name=constants.ComponentName.BACKEND,
        target=target,
        root_directory=root.resolve(),
        exclude_venv_directories=True,
    )

    with zipfile.ZipFile(target) as archive:
        assert archive.namelist() == ["a.py"]
    warn.assert_called_once_with("Skipping looping symlink self")


def test_compress_static_output_overwrites_stale_sidecars(
    tmp_path: Path, mocker: MockerFixture
):
    """Compression must rewrite sidecars whose source file has changed since the prior pass."""
    if path_ops.get_node_path() is None and path_ops.get_bun_path() is None:
        pytest.skip("Node.js or Bun is required for compression test")

    web_dir = tmp_path / ".web"
    web_dir.mkdir()
    compress_script = constants.Templates.Dirs.WEB_TEMPLATE / "compress-static.js"
    (web_dir / "compress-static.js").write_text(compress_script.read_text())

    static_dir = tmp_path / "static"
    static_dir.mkdir()
    bundle = static_dir / "app.js"
    bundle.write_text("// fresh content " + "x" * 512)
    (static_dir / "app.js.gz").write_bytes(gzip.compress(b"// stale content"))

    mocker.patch("reflex.utils.build.prerequisites.get_web_dir", return_value=web_dir)

    build._compress_static_output(static_dir, ("gzip",))

    decompressed = gzip.decompress((static_dir / "app.js.gz").read_bytes())
    assert decompressed == bundle.read_bytes()


def test_compress_static_output_compresses_wasm(tmp_path: Path, mocker: MockerFixture):
    """WebAssembly modules get sidecars like the text assets."""
    if path_ops.get_node_path() is None and path_ops.get_bun_path() is None:
        pytest.skip("Node.js or Bun is required for compression test")

    web_dir = tmp_path / ".web"
    web_dir.mkdir()
    compress_script = constants.Templates.Dirs.WEB_TEMPLATE / "compress-static.js"
    (web_dir / "compress-static.js").write_text(compress_script.read_text())

    static_dir = tmp_path / "static"
    module = static_dir / "assets" / "module-AbCd1234.wasm"
    module.parent.mkdir(parents=True)
    module.write_bytes(b"\x00asm\x01\x00\x00\x00" + bytes(1024))

    mocker.patch("reflex.utils.build.prerequisites.get_web_dir", return_value=web_dir)

    build._compress_static_output(static_dir, ("gzip",))

    sidecar = module.with_name(module.name + ".gz")
    assert gzip.decompress(sidecar.read_bytes()) == module.read_bytes()


def _patch_build(
    mocker: MockerFixture,
    tmp_path: Path,
    frontend_path: str = "",
    plugins: list[Plugin] | None = None,
) -> Path:
    """Stub the frontend export subprocess so ``build()`` runs against a pre-populated tree.

    Args:
        mocker: The pytest-mock fixture.
        tmp_path: The per-test temporary directory holding the fake ``.web``.
        frontend_path: The ``frontend_path`` to expose on the patched config.
        plugins: The plugins to expose on the patched config.

    Returns:
        The fake static output directory (``.web/build/client``).
    """
    web_dir = tmp_path / ".web"
    static_dir = web_dir / "build" / "client"
    static_dir.mkdir(parents=True)

    config = mocker.Mock()
    config.plugins = plugins or []
    config.frontend_compression_formats = ["gzip"]
    config.frontend_path = frontend_path

    mocker.patch("reflex.utils.build.prerequisites.get_web_dir", return_value=web_dir)
    mocker.patch("reflex.utils.build.get_config", return_value=config)
    mocker.patch(
        "reflex.utils.build.js_runtimes.get_js_package_executor",
        return_value=(["fake-runtime"], None),
    )
    fake_process = mocker.Mock()
    fake_process.returncode = 0
    fake_process.wait.return_value = None
    mocker.patch("reflex.utils.build.processes.new_process", return_value=fake_process)
    mocker.patch("reflex.utils.build.processes.show_progress")
    mocker.patch("reflex.utils.build.path_ops.rm")
    return static_dir


def test_build_compresses_after_post_build(tmp_path: Path, mocker: MockerFixture):
    """Compression must run after plugin.post_build so mutated files get fresh sidecars."""
    calls: list[str] = []

    class TrackingPlugin(Plugin):
        def post_build(self, **context):
            calls.append("post_build")

    static_dir = _patch_build(mocker, tmp_path, plugins=[TrackingPlugin()])
    (static_dir / "index.html").write_text("<html>app</html>")

    def fake_compress(directory: Path, formats: tuple[str, ...]):
        calls.append("compress")

    mocker.patch(
        "reflex.utils.build._compress_static_output", side_effect=fake_compress
    )

    build.build()

    assert calls == ["post_build", "compress"]


def _write_static_output(static_dir: Path) -> dict[str, str]:
    """Populate a fake static output tree as emitted without route prerendering.

    Args:
        static_dir: The fake ``.web/build/client`` directory.

    Returns:
        The relative path and content of every file written.
    """
    files = {
        "index.html": "<html>app</html>",
        "sitemap.xml": "<urlset/>",
        "sitemap.xml.br": "compressed",
        "assets/app.js": "console.log('app')",
    }
    for relative_path, content in files.items():
        path = static_dir / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    return files


@pytest.mark.parametrize("frontend_path", ["/app", "/foo/bar"])
def test_build_relocates_static_output_without_prerendered_prefix_dir(
    tmp_path: Path, mocker: MockerFixture, frontend_path: str
):
    """With prerendering off nothing creates the prefix directory, so build() must."""
    static_dir = _patch_build(mocker, tmp_path, frontend_path=frontend_path)
    files = _write_static_output(static_dir)
    mocker.patch("reflex.utils.build._compress_static_output")

    build.build()

    prefix_parts = frontend_path.strip("/").split("/")
    prefix_dir = static_dir.joinpath(*prefix_parts)
    for relative_path, content in files.items():
        assert (prefix_dir / relative_path).read_text() == content
        assert not (static_dir / relative_path).exists()
    assert (prefix_dir / "404.html").read_text() == files["index.html"]
    assert [child.name for child in static_dir.iterdir()] == prefix_parts[:1]


def test_build_merges_static_output_into_prerendered_prefix_dir(
    tmp_path: Path, mocker: MockerFixture
):
    """Prerendered output already under the prefix must survive the relocation."""
    static_dir = _patch_build(mocker, tmp_path, frontend_path="/app")
    prerendered = static_dir / "app" / "about" / "index.html"
    prerendered.parent.mkdir(parents=True)
    prerendered.write_text("<html>about</html>")
    (static_dir / "assets").mkdir()
    (static_dir / "assets" / "app.js").write_text("console.log('app')")
    mocker.patch("reflex.utils.build._compress_static_output")

    build.build()

    assert prerendered.read_text() == "<html>about</html>"
    assert (static_dir / "app" / "about.html").read_text() == "<html>about</html>"
    assert (static_dir / "app" / "assets" / "app.js").read_text() == (
        "console.log('app')"
    )
    assert not (static_dir / "assets").exists()


@pytest.mark.parametrize("frontend_path", ["/docs", "/guide/docs"])
def test_build_preserves_prerendered_pages_when_assets_collide(
    tmp_path: Path, mocker: MockerFixture, frontend_path: str
):
    """Asset relocation must preserve route HTML and compress the final contents."""
    static_dir = _patch_build(mocker, tmp_path, frontend_path=frontend_path)
    prefix = static_dir / frontend_path.strip("/")
    pages = {
        "index.html": "<html><h1>Documentation</h1></html>",
        "assets/overview/index.html": "<html>Assets overview</html>",
        "components/props/index.html": "<html>Component props</html>",
    }
    for relative, content in pages.items():
        page = prefix / relative
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(content)
    _write_static_output(static_dir)
    (static_dir / "components").mkdir()
    (static_dir / "components" / "widget.js").write_text("export default 1")

    def check_final_tree(directory: Path, formats: tuple[str, ...]):
        """Check that compression sees the final route and asset contents."""
        for relative, content in pages.items():
            assert (prefix / relative).read_text() == content
        assert (prefix / "assets/app.js").is_file()
        assert (prefix / "components/widget.js").is_file()
        assert (prefix / "404.html").read_text() == "<html>app</html>"
        assert not (static_dir / "assets").exists()

    compressor = mocker.patch(
        "reflex.utils.build._compress_static_output", side_effect=check_final_tree
    )
    build.build()
    compressor.assert_called_once()
    for relative, content in pages.items():
        assert (prefix / relative).read_text() == content


def _patch_env_json(
    mocker: MockerFixture, tmp_path: Path, plugins: list[Plugin] | None = None
):
    web_dir = tmp_path / ".web"
    web_dir.mkdir()
    mocker.patch("reflex.utils.build.prerequisites.get_web_dir", return_value=web_dir)
    config = mocker.Mock()
    config.transport = "websocket"
    config.plugins = plugins or []
    mocker.patch("reflex.utils.build.get_config", return_value=config)
    mocker.patch("reflex.utils.build.is_in_app_harness", return_value=False)
    return web_dir


def test_set_env_json_merges_plugin_contributions(
    tmp_path: Path, mocker: MockerFixture
):
    """``update_env_json`` returns merge on top of the base env dict."""
    web_dir = _patch_env_json(
        mocker, tmp_path, plugins=[EmbedPlugin(mount_target="#reflex-root")]
    )

    build.set_env_json()

    env = json.loads((web_dir / "env.json").read_text())
    assert env["MOUNT_TARGET"] == "#reflex-root"
    assert env["TRANSPORT"] == "websocket"


def test_set_env_json_omits_plugin_keys_when_plugin_absent(
    tmp_path: Path, mocker: MockerFixture
):
    """Plugin-contributed keys are absent from env.json when no plugin contributes."""
    web_dir = _patch_env_json(mocker, tmp_path, plugins=[])

    build.set_env_json()

    env = json.loads((web_dir / "env.json").read_text())
    assert "MOUNT_TARGET" not in env
    assert env["TRANSPORT"] == "websocket"


def test_set_env_json_holds_the_reflex_version(tmp_path: Path, mocker: MockerFixture):
    """The frontend reads the socket subprotocol from env.json, not reflex.json."""
    web_dir = _patch_env_json(mocker, tmp_path)

    build.set_env_json()

    env = json.loads((web_dir / "env.json").read_text())
    assert env["REFLEX_VERSION"] == constants.Reflex.VERSION


def test_set_env_json_later_plugin_wins(tmp_path: Path, mocker: MockerFixture):
    """Later plugins override earlier ones on conflicting keys."""

    class FirstPlugin(Plugin):
        def update_env_json(self, **context):
            return {"SHARED": "first", "ONLY_FIRST": 1}

    class SecondPlugin(Plugin):
        def update_env_json(self, **context):
            return {"SHARED": "second", "ONLY_SECOND": 2}

    web_dir = _patch_env_json(mocker, tmp_path, plugins=[FirstPlugin(), SecondPlugin()])

    build.set_env_json()

    env = json.loads((web_dir / "env.json").read_text())
    assert env["SHARED"] == "second"
    assert env["ONLY_FIRST"] == 1
    assert env["ONLY_SECOND"] == 2
