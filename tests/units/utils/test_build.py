"""Tests for reflex.utils.build."""

from __future__ import annotations

import gzip
import json
import subprocess
import zipfile
from pathlib import Path

import pytest
from pytest_mock import MockerFixture
from reflex_base import constants
from reflex_base.config import Config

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


def test_zip_app_ssr_excludes_only_top_level_source_dirs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture
):
    """The SSR frontend archive keeps build output named like excluded source dirs."""
    monkeypatch.chdir(tmp_path)
    web_dir = tmp_path / constants.Dirs.WEB
    kept = [
        "ssr-serve.js",
        "package.json",
        "build/server/index.js",
        "build/client/styles/site.css",
        "build/client/components/logo.svg",
        "build/client/public/robots.txt",
    ]
    excluded = [
        "node_modules/express/index.js",
        "app/root.jsx",
        "utils/state.js",
        "styles/styles.css",
        "components/reflex/chakra.js",
        "backend/bundled_libraries.json",
        "public/favicon.ico",
        "reflex.build-cache/current/build/server/index.js",
    ]
    for name in kept + excluded:
        (web_dir / name).parent.mkdir(parents=True, exist_ok=True)
        (web_dir / name).write_text(name)
    mocker.patch.object(build.prerequisites, "get_web_dir", return_value=web_dir)
    mocker.patch.object(
        build,
        "get_config",
        return_value=Config(app_name="test", runtime_ssr=True),
    )

    build.zip_app(backend=False, zip_dest_dir=tmp_path)

    with zipfile.ZipFile(tmp_path / constants.ComponentName.FRONTEND.zip()) as archive:
        assert sorted(archive.namelist()) == sorted(kept)


def _make_exportable_app(root: Path):
    """Create the smallest app directory that zip_app can export.

    Args:
        root: The app directory to populate.
    """
    (root / "app.py").write_text("print('app')")
    static_dir = root / constants.Dirs.WEB / constants.Dirs.STATIC
    static_dir.mkdir(parents=True)
    (static_dir / "index.html").write_text("<html></html>")


@pytest.mark.parametrize("leftover_zips", [False, True])
@pytest.mark.parametrize("zip_dest_dir", ["dist", "dist/nested", ".web/backend"])
def test_zip_app_leaves_its_zips_out_of_backend_zip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    zip_dest_dir: str,
    leftover_zips: bool,
):
    """Zips written to a zip_dest_dir inside the app must not be archived again."""
    monkeypatch.chdir(tmp_path)
    _make_exportable_app(tmp_path)
    dest = tmp_path / zip_dest_dir
    dest.mkdir(parents=True)
    if leftover_zips:
        # From an earlier export to the same directory.
        (dest / "frontend.zip").write_bytes(b"old frontend")
        (dest / "backend.zip").write_bytes(b"old backend")

    build.zip_app(zip_dest_dir=zip_dest_dir)

    with zipfile.ZipFile(dest / "backend.zip") as archive:
        assert archive.namelist() == ["app.py"]
    with zipfile.ZipFile(dest / "frontend.zip") as archive:
        assert archive.namelist() == ["index.html"]


def test_zip_app_leaves_zips_in_app_out_when_exporting_elsewhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Zips from an export to the app directory stay out of an export elsewhere."""
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    monkeypatch.chdir(app_dir)
    _make_exportable_app(app_dir)
    (app_dir / "frontend.zip").write_bytes(b"old frontend")
    (app_dir / "backend.zip").write_bytes(b"old backend")
    dest = tmp_path / "dist"
    dest.mkdir()

    build.zip_app(zip_dest_dir=dest)

    with zipfile.ZipFile(dest / "backend.zip") as archive:
        assert archive.namelist() == ["app.py"]


def test_zip_app_excludes_backend_excluded_files_under_web_backend(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """--exclude-from-backend also applies to files under .web/backend."""
    monkeypatch.chdir(tmp_path)
    _make_exportable_app(tmp_path)
    web_backend = tmp_path / constants.Dirs.WEB / constants.Dirs.BACKEND
    web_backend.mkdir(parents=True)
    (web_backend / "keep.txt").write_text("keep")
    (web_backend / "secret.txt").write_text("secret")

    build.zip_app(
        frontend=False,
        backend_excluded_dirs=((web_backend / "secret.txt").resolve(),),
    )

    with zipfile.ZipFile(tmp_path / "backend.zip") as archive:
        assert sorted(archive.namelist()) == [".web/backend/keep.txt", "app.py"]


def test_zip_app_creates_missing_zip_dest_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A zip_dest_dir that does not exist yet is created instead of crashing."""
    monkeypatch.chdir(tmp_path)
    _make_exportable_app(tmp_path)

    build.zip_app(zip_dest_dir="out/nested")

    with zipfile.ZipFile(tmp_path / "out" / "nested" / "backend.zip") as archive:
        assert archive.namelist() == ["app.py"]
    with zipfile.ZipFile(tmp_path / "out" / "nested" / "frontend.zip") as archive:
        assert archive.namelist() == ["index.html"]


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
    config.runtime_ssr = False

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


@pytest.mark.parametrize(
    ("frontend_path", "expected"),
    [
        (
            "",
            {
                "index.html": "home page",
                "__spa-fallback.html": "shell",
                "404.html": "shell",
            },
        ),
        (
            "/app",
            {
                "app/index.html": "home page",
                "app/app.html": "home page",
                "app/__spa-fallback.html": "shell",
                "app/404.html": "shell",
            },
        ),
    ],
)
def test_build_keeps_the_ssr_shell_apart_from_the_home_page(
    tmp_path: Path, mocker: MockerFixture, frontend_path: str, expected: dict[str, str]
):
    """The shell goes next to the prerendered home page, where ssr-serve.js reads it."""
    static_dir = _patch_build(mocker, tmp_path, frontend_path=frontend_path)
    build.get_config().runtime_ssr = True
    mocker.patch("reflex.utils.build._compress_static_output")
    pages = static_dir / frontend_path.strip("/")
    pages.mkdir(exist_ok=True)
    (pages / "index.html").write_text("home page")
    mocker.patch(
        "reflex.utils.build._generate_ssr_shell",
        side_effect=lambda wdir: (static_dir / "__spa-fallback.html").write_text(
            "shell"
        ),
    )

    build.build()

    assert {
        path.relative_to(static_dir).as_posix(): path.read_text()
        for path in static_dir.rglob("*.html")
    } == expected


def test_generate_ssr_shell_reports_why_it_failed(
    tmp_path: Path, mocker: MockerFixture, caplog: pytest.LogCaptureFixture
):
    """A page error in the shell is shown instead of only its consequence."""
    (tmp_path / "generate-shell.mjs").touch()
    mocker.patch("reflex.utils.js_runtimes.get_js_runtime", return_value="node")
    mocker.patch(
        "reflex.utils.build.processes.new_process",
        return_value=subprocess.CompletedProcess([], 1, stdout="Error: no shell\n"),
    )

    build._generate_ssr_shell(tmp_path)

    assert [r.getMessage() for r in caplog.records if r.levelname == "WARNING"] == [
        "SPA shell generation failed.  Non-bot users will fall back to SSR.\nError: no shell"
    ]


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
