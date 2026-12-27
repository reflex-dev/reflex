import asyncio
import importlib
import importlib.metadata
import json
import shutil
import subprocess
import sys
import tempfile
import uuid
from collections.abc import AsyncGenerator, Callable, Generator
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Protocol
from unittest import mock

import pytest
from click.testing import CliRunner
from pytest_mock import MockerFixture
from redis import Redis as RedisSync
from redis.asyncio import Redis
from reflex_base import constants
from reflex_base.compiler.templates import vite_config_template
from reflex_base.config import Config
from reflex_base.environment import environment
from reflex_base.plugins.sitemap import SitemapPlugin
from reflex_base.registry import RegistrationContext
from reflex_base.utils import log
from reflex_base.utils.decorator import cached_procedure
from reflex_base.utils.exceptions import EnvironmentVarValueError

import reflex as rx
from reflex.app import App
from reflex.compiler import compiler
from reflex.reflex import cli
from reflex.testing import chdir
from reflex.utils import frontend_skeleton, js_runtimes, prerequisites
from reflex.utils.frontend_skeleton import (
    _compile_vite_config,
    _update_react_router_config,
)
from reflex.utils.rename import process_directory, rename_imports_and_app_name

runner = CliRunner()


@pytest.fixture
def version_check_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create an isolated reflex.json for latest-version checks.

    Args:
        tmp_path: Temporary test directory.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        The path to the isolated reflex.json file.
    """
    web_dir = tmp_path / constants.Dirs.WEB
    web_dir.mkdir()
    reflex_json_file = web_dir / constants.Reflex.JSON
    reflex_json_file.write_text("{}")
    monkeypatch.setattr(prerequisites, "get_web_dir", lambda: web_dir)
    monkeypatch.delenv(environment.REFLEX_CHECK_LATEST_VERSION.name, raising=False)
    return reflex_json_file


def _mock_pypi_versions(
    mocker,
    current_version: str = "1.0.0",
    latest_version: str = "2.0.0",
):
    """Mock installed and latest package versions.

    Args:
        mocker: Pytest mocker fixture.
        current_version: Installed package version.
        latest_version: Latest package version returned by PyPI.

    Returns:
        The installed-version and network request mocks.
    """
    installed_version = mocker.Mock(return_value=current_version)
    # Keep lazy dependency imports on real metadata, outside this consumer's mock.
    mocker.patch.object(
        prerequisites,
        "importlib",
        mocker.Mock(metadata=mocker.Mock(version=installed_version)),
    )
    response = mocker.Mock()
    response.json.return_value = {"info": {"version": latest_version}}
    request = mocker.patch.object(prerequisites.net, "get", return_value=response)
    return installed_version, request


def test_check_latest_package_version_skips_fresh_check(
    version_check_file: Path,
    mocker,
):
    """A fresh timestamp avoids package metadata and network work."""
    last_check = datetime.now() - timedelta(hours=12)
    version_check_file.write_text(
        json.dumps({"last_version_check_datetime": str(last_check)})
    )
    installed_version, request = _mock_pypi_versions(mocker)

    prerequisites.check_latest_package_version("reflex")

    installed_version.assert_not_called()
    request.assert_not_called()
    assert json.loads(version_check_file.read_text())[
        "last_version_check_datetime"
    ] == str(last_check)


def test_check_latest_package_version_tracks_packages_independently(
    version_check_file: Path,
    mocker,
):
    """A Reflex check does not suppress a hosting CLI version check."""
    version_check_file.write_text(
        json.dumps({"last_version_check_datetime": str(datetime.now())})
    )
    installed_version, request = _mock_pypi_versions(mocker)

    prerequisites.check_latest_package_version("reflex-hosting-cli")

    installed_version.assert_called_once_with("reflex-hosting-cli")
    request.assert_called_once_with(
        "https://pypi.org/pypi/reflex-hosting-cli/json", timeout=2
    )
    stored = json.loads(version_check_file.read_text())
    assert "last_version_check_datetime_reflex_hosting_cli" in stored


def test_version_check_mock_keeps_dependency_metadata_real(mocker):
    """Lazy dependency imports must not see the version check's fixture value."""
    original_version = importlib.metadata.version
    installed_version, _ = _mock_pypi_versions(mocker)
    assert importlib.metadata.version is original_version
    assert prerequisites.importlib.metadata.version is installed_version


def test_check_latest_package_version_refreshes_expired_check(
    version_check_file: Path,
    mocker,
    caplog: pytest.LogCaptureFixture,
):
    """An expired timestamp triggers a request, refresh, and update warning."""
    version_check_file.write_text(
        json.dumps({
            "last_version_check_datetime": str(
                datetime.now() - timedelta(days=1, seconds=1)
            )
        })
    )
    installed_version, request = _mock_pypi_versions(mocker)
    before_check = datetime.now()

    with caplog.at_level("WARNING"):
        prerequisites.check_latest_package_version("reflex")

    checked_at = datetime.fromisoformat(
        json.loads(version_check_file.read_text())["last_version_check_datetime"]
    )
    installed_version.assert_called_once_with("reflex")
    request.assert_called_once_with("https://pypi.org/pypi/reflex/json", timeout=2)
    assert before_check <= checked_at <= datetime.now()
    assert caplog.messages == [
        (
            "Your version (1.0.0) of reflex is out of date. Upgrade to 2.0.0 "
            "with 'pip install reflex --upgrade'"
        )
    ]


def test_check_latest_package_version_records_current_version(
    version_check_file: Path,
    mocker,
    caplog: pytest.LogCaptureFixture,
):
    """A successful first check is recorded without an unnecessary warning."""
    installed_version, request = _mock_pypi_versions(
        mocker,
        current_version="2.0.0",
        latest_version="2.0.0",
    )

    with caplog.at_level("WARNING"):
        prerequisites.check_latest_package_version("reflex")

    installed_version.assert_called_once_with("reflex")
    request.assert_called_once()
    assert datetime.fromisoformat(
        json.loads(version_check_file.read_text())["last_version_check_datetime"]
    )
    assert caplog.messages == []


@pytest.mark.parametrize(
    "stored_timestamp",
    [
        "not-a-datetime",
        str(datetime.now() + timedelta(days=1)),
    ],
    # A timestamp id differs between pytest-xdist workers, which it rejects.
    ids=["not-a-datetime", "future"],
)
def test_check_latest_package_version_repairs_invalid_timestamp(
    version_check_file: Path,
    mocker,
    stored_timestamp: str,
):
    """Malformed and future timestamps do not suppress version checks."""
    version_check_file.write_text(
        json.dumps({"last_version_check_datetime": stored_timestamp})
    )
    _, request = _mock_pypi_versions(mocker)

    prerequisites.check_latest_package_version("reflex")

    request.assert_called_once()
    refreshed_timestamp = json.loads(version_check_file.read_text())[
        "last_version_check_datetime"
    ]
    assert refreshed_timestamp != stored_timestamp
    assert datetime.fromisoformat(refreshed_timestamp) <= datetime.now()


def test_check_latest_package_version_throttles_failed_request(
    version_check_file: Path,
    mocker,
):
    """A failed request is not retried by every command within the TTL."""
    mocker.patch.object(
        prerequisites.importlib.metadata,
        "version",
        return_value="1.0.0",
    )
    request = mocker.patch.object(
        prerequisites.net,
        "get",
        side_effect=RuntimeError("offline"),
    )

    prerequisites.check_latest_package_version("reflex")
    prerequisites.check_latest_package_version("reflex")

    request.assert_called_once()
    stored = json.loads(version_check_file.read_text())
    assert "last_version_check_datetime" not in stored
    assert datetime.fromisoformat(stored["last_version_check_attempt_datetime"])


def test_check_latest_package_version_retries_after_failure_cooldown(
    version_check_file: Path,
    mocker,
):
    """A failed check retries sooner than the successful-check TTL."""
    last_attempt = (
        datetime.now()
        - prerequisites._LATEST_VERSION_CHECK_FAILURE_INTERVAL
        - timedelta(seconds=1)
    )
    version_check_file.write_text(
        json.dumps({"last_version_check_attempt_datetime": str(last_attempt)})
    )
    _, request = _mock_pypi_versions(mocker)

    prerequisites.check_latest_package_version("reflex")

    request.assert_called_once()
    stored = json.loads(version_check_file.read_text())
    assert datetime.fromisoformat(stored["last_version_check_datetime"])


def test_check_latest_package_version_preserves_concurrent_json_updates(
    version_check_file: Path,
    mocker,
    monkeypatch: pytest.MonkeyPatch,
):
    """Recording a check does not write back a stale reflex.json snapshot."""
    version_check_file.write_text(json.dumps({"last_reflex_run_datetime": "old"}))
    _mock_pypi_versions(mocker, current_version="2.0.0", latest_version="2.0.0")
    update_json_file = prerequisites.path_ops.update_json_file

    def update_after_concurrent_write(file_path: Path, update: dict[str, object]):
        update_json_file(file_path, {"last_reflex_run_datetime": "new"})
        update_json_file(file_path, update)

    monkeypatch.setattr(
        prerequisites.path_ops,
        "update_json_file",
        update_after_concurrent_write,
    )

    prerequisites.check_latest_package_version("reflex")

    assert (
        json.loads(version_check_file.read_text())["last_reflex_run_datetime"] == "new"
    )


def test_check_latest_package_version_can_be_disabled(
    version_check_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    mocker,
):
    """Disabling latest-version checks avoids both I/O and timestamp updates."""
    monkeypatch.setenv(environment.REFLEX_CHECK_LATEST_VERSION.name, "false")
    installed_version, request = _mock_pypi_versions(mocker)

    prerequisites.check_latest_package_version("reflex")

    installed_version.assert_not_called()
    request.assert_not_called()
    assert json.loads(version_check_file.read_text()) == {}


def test_prerequisites_does_not_import_database_stack() -> None:
    """Importing general prerequisites must not load optional database support."""
    script = """
import sys

from reflex.utils import prerequisites  # noqa: F401

loaded = [name for name in ("reflex.model", "alembic", "sqlmodel") if name in sys.modules]
assert not loaded, f"database modules imported eagerly: {loaded}"
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("dry_run", [False, True])
def test_get_compiled_app_ignores_stale_nocompile_marker(
    tmp_working_dir: Path,
    clean_registration_context: RegistrationContext,
    monkeypatch: pytest.MonkeyPatch,
    mocker: MockerFixture,
    dry_run: bool,
) -> None:
    """A compile-skip marker left by an interrupted dev run skips no CLI compile.

    A dev run touches the marker for its backend worker, which removes it when
    it first loads the app. A run stopped before then leaves the marker behind,
    and `reflex run`, `reflex export` and `reflex compile` all compile through
    `get_compiled_app`.
    """
    clean_registration_context._set_config(
        Config(app_name="stale_marker_app", plugins=[SitemapPlugin()])
    )
    app = App(theme=None)
    app.add_page(lambda: rx.text("index"), route="/")
    mocker.patch.object(prerequisites, "get_app", return_value=SimpleNamespace(app=app))
    web_dir = tmp_working_dir / constants.Dirs.WEB
    web_dir.mkdir()
    (web_dir / constants.PackageJson.PATH).touch()
    marker = web_dir / constants.NOCOMPILE_FILE
    marker.touch()
    monkeypatch.delenv(environment.REFLEX_SKIP_COMPILE.name, raising=False)
    monkeypatch.setattr(App, "_get_frontend_packages", lambda self, imports: None)
    compile_app = mocker.spy(compiler, "compile_app")

    prerequisites.get_compiled_app(dry_run=dry_run)

    # True is a real compile; False is the path that only evaluates the pages.
    assert compile_app.spy_return is True
    assert not marker.exists()
    # A real compile writes the page unless it is a dry run.
    index_page = web_dir / constants.Dirs.PAGES / constants.Dirs.ROUTES / "_index.jsx"
    assert index_page.exists() is not dry_run


def _patch_web_dir(monkeypatch: pytest.MonkeyPatch, web_dir: Path):
    monkeypatch.setattr(frontend_skeleton, "get_web_dir", lambda: web_dir)
    monkeypatch.setattr(js_runtimes, "get_web_dir", lambda: web_dir)


def _patch_frontend_package_manager(
    monkeypatch: pytest.MonkeyPatch,
    package_managers: list[str],
    run_package_manager,
):
    """Stub package-manager execution and its Node-version prerequisite.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        package_managers: The package-manager paths to return from discovery.
        run_package_manager: The replacement package-manager runner.
    """
    monkeypatch.setattr(js_runtimes, "check_node_version", lambda: True)
    monkeypatch.setattr(
        js_runtimes,
        "get_nodejs_compatible_package_managers",
        lambda raise_on_none=True: package_managers,
    )
    monkeypatch.setattr(
        js_runtimes.processes,
        "run_process_with_fallbacks",
        run_package_manager,
    )

    # Forward the initial-install helper through the same stub so tests can
    # inspect the install args without mocking subprocess primitives.
    def _stub_initial_install(primary_pm, env, frozen_lockfile):
        args = [primary_pm, "install", "--legacy-peer-deps"]
        if frozen_lockfile and js_runtimes._is_bun_package_manager(primary_pm):
            args.append("--frozen-lockfile")
        run_package_manager(
            args,
            show_status_message="Installing base frontend packages",
        )

    monkeypatch.setattr(js_runtimes, "_run_initial_install", _stub_initial_install)


class _InstallFn(Protocol):
    def __call__(self, packages: set[str] | None = ...) -> None: ...


@dataclass
class InstallPackagesEnv:
    """Test environment for install_frontend_packages tests."""

    tmp_path: Path
    web_dir: Path
    root_lock: Path
    web_lock: Path
    root_package_json: Path
    web_package_json: Path
    config: Config
    patch_pm: Callable[[list[str], Callable], None]
    install: _InstallFn


def _stub_framework_packages(monkeypatch: pytest.MonkeyPatch) -> None:
    """Empty out framework deps and overrides so install call counts are predictable."""
    monkeypatch.setattr(constants.PackageJson, "DEPENDENCIES", {})
    monkeypatch.setattr(constants.PackageJson, "DEV_DEPENDENCIES", {})
    monkeypatch.setattr(constants.PackageJson, "OVERRIDES", {})


@pytest.fixture
def install_packages_env(
    tmp_path, monkeypatch
) -> Generator[InstallPackagesEnv, None, None]:
    """Isolated environment for install_frontend_packages tests.

    Creates the web dir, patches get_web_dir, chdirs into tmp_path, and
    exposes the bun lock and package.json paths, a Config, a
    package-manager patch helper, and a runner that invokes
    install_frontend_packages. Framework dep constants are emptied so
    tests can reason about exactly the calls they trigger.

    Yields:
        An InstallPackagesEnv with paths, config, and patch_pm/install helpers.
    """
    web_dir = tmp_path / constants.Dirs.WEB
    web_dir.mkdir()
    _patch_web_dir(monkeypatch, web_dir)
    _stub_framework_packages(monkeypatch)
    (web_dir / "node_modules").mkdir()
    config = Config(app_name="test")

    def patch_pm(package_managers: list[str], run_package_manager: Callable) -> None:
        _patch_frontend_package_manager(
            monkeypatch, package_managers, run_package_manager
        )

    def install(packages: set[str] | None = None) -> None:
        js_runtimes.install_frontend_packages(packages or set(), config)

    root_lock_dir = tmp_path / constants.Bun.ROOT_LOCKFILE_DIR
    root_lock_dir.mkdir(parents=True, exist_ok=True)
    env = InstallPackagesEnv(
        tmp_path=tmp_path,
        web_dir=web_dir,
        root_lock=root_lock_dir / constants.Bun.LOCKFILE_PATH,
        web_lock=web_dir / constants.Bun.LOCKFILE_PATH,
        root_package_json=root_lock_dir / constants.PackageJson.PATH,
        web_package_json=web_dir / constants.PackageJson.PATH,
        config=config,
        patch_pm=patch_pm,
        install=install,
    )
    with chdir(tmp_path):
        yield env


_SKELETON_INITIALIZERS = (
    "initialize_package_json",
    "initialize_bun_config",
    "initialize_npmrc",
    "update_react_router_config",
    "initialize_vite_config",
)


def _stub_skeleton_initializers_except(
    monkeypatch: pytest.MonkeyPatch, keep: tuple[str, ...] = ()
):
    """Stub the frontend_skeleton initialize_* helpers to no-ops, except ``keep``.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        keep: Initializer names to leave running for real.
    """
    for name in _SKELETON_INITIALIZERS:
        if name not in keep:
            monkeypatch.setattr(frontend_skeleton, name, lambda: None)
    monkeypatch.setattr(frontend_skeleton, "get_project_hash", lambda: None)
    monkeypatch.setattr(
        frontend_skeleton, "init_reflex_json", lambda project_hash: None
    )


@pytest.fixture
def _stub_skeleton_initializers(monkeypatch):
    """Stub the frontend_skeleton initialize_* helpers to no-ops."""
    _stub_skeleton_initializers_except(monkeypatch)


@pytest.mark.parametrize(
    ("config", "export", "expected_output"),
    [
        (
            Config(
                app_name="test",
            ),
            False,
            'export default {"basename": "/", "future": {"unstable_optimizeDeps": true}, "ssr": false};',
        ),
        (
            Config(
                app_name="test",
                static_page_generation_timeout=30,
            ),
            False,
            'export default {"basename": "/", "future": {"unstable_optimizeDeps": true}, "ssr": false};',
        ),
        (
            Config(
                app_name="test",
                frontend_path="/test",
            ),
            False,
            'export default {"basename": "/test/", "future": {"unstable_optimizeDeps": true}, "ssr": false};',
        ),
        (
            Config(
                app_name="test",
            ),
            True,
            'export default {"basename": "/", "future": {"unstable_optimizeDeps": true}, "ssr": false, "prerender": true, "build": "build"};',
        ),
    ],
)
def test_update_react_router_config(config, export, expected_output):
    output = _update_react_router_config(config, prerender_routes=export)
    assert output == expected_output


@pytest.mark.parametrize(
    ("config", "expected_output"),
    [
        (
            Config(
                app_name="test",
                frontend_path="",
            ),
            'base: "/",',
        ),
        (
            Config(
                app_name="test",
                frontend_path="/test",
            ),
            'base: "/test/",',
        ),
        (
            Config(
                app_name="test",
                frontend_path="/test/",
            ),
            'base: "/test/",',
        ),
    ],
)
def test_initialise_vite_config(config, expected_output):
    output = _compile_vite_config(config)
    assert expected_output in output


def test_css_minifier_vite_config():
    """The build's CSS goes through esbuild only when selected, and only when minifying."""
    default_output = _compile_vite_config(Config(app_name="test"))
    esbuild_output = _compile_vite_config(
        Config(app_name="test", frontend_css_minifier="esbuild")
    )
    kwargs = {
        "base": "/",
        "hmr": True,
        "force_full_reload": False,
        "experimental_hmr": False,
        "sourcemap": False,
        "css_minifier": "esbuild",
    }

    assert [line for line in default_output.splitlines() if "cssMinify" in line] == [
        "    cssMinify: true,"
    ]
    assert esbuild_output == default_output.replace(
        "    cssMinify: true,", '    cssMinify: "esbuild",'
    )
    assert vite_config_template(**kwargs, minify=False) == vite_config_template(
        **kwargs
    ).replace(
        '    minify: true,\n    cssMinify: "esbuild",',
        "    minify: false,\n    cssMinify: false,",
    )


def test_react_compiler_vite_config():
    """Only opt-in apps load React Compiler before the router's transforms."""
    default_output = _compile_vite_config(Config(app_name="test"))
    disabled_output = _compile_vite_config(
        Config(app_name="test", react_compiler=False)
    )
    enabled_output = _compile_vite_config(Config(app_name="test", react_compiler=True))
    compiler_import = 'import reactCompiler from "./vite-plugin-react-compiler.js";\n'
    compiler_call = "    reactCompiler(),\n"

    assert default_output == disabled_output
    assert "reactCompiler" not in disabled_output
    assert "vite-plugin-react-compiler" not in disabled_output
    assert compiler_import in enabled_output
    assert enabled_output.index(compiler_call) < enabled_output.index(
        "    reactRouter(),"
    )
    assert (
        enabled_output.replace(compiler_import, "").replace(compiler_call, "")
        == disabled_output
    )


@pytest.mark.usefixtures("_stub_skeleton_initializers")
def test_initialize_web_directory_restores_root_bun_lock(tmp_path, monkeypatch):
    template_dir = tmp_path / "template"
    template_dir.mkdir()
    (template_dir / ".gitignore").write_text(".web\n")
    monkeypatch.setattr(
        frontend_skeleton.constants.Templates.Dirs, "WEB_TEMPLATE", template_dir
    )

    web_dir = tmp_path / constants.Dirs.WEB
    root_lock = tmp_path / constants.Bun.ROOT_LOCKFILE_DIR / constants.Bun.LOCKFILE_PATH
    root_lock.parent.mkdir(parents=True, exist_ok=True)
    root_lock.write_text("root-lock")
    _patch_web_dir(monkeypatch, web_dir)

    with chdir(tmp_path):
        frontend_skeleton.initialize_web_directory()

    assert (web_dir / constants.Bun.LOCKFILE_PATH).read_text() == "root-lock"


def test_initialize_web_directory_persists_package_json_to_root(tmp_path, monkeypatch):
    """initialize_web_directory persists the compiled package.json back to root."""
    template_dir = tmp_path / "template"
    template_dir.mkdir()
    (template_dir / ".gitignore").write_text(".web\n")
    monkeypatch.setattr(
        frontend_skeleton.constants.Templates.Dirs, "WEB_TEMPLATE", template_dir
    )

    web_dir = tmp_path / constants.Dirs.WEB
    _patch_web_dir(monkeypatch, web_dir)

    # Stub every initializer except package.json so only its round-trip runs.
    _stub_skeleton_initializers_except(monkeypatch, keep=("initialize_package_json",))

    # A user override persisted in reflex.lock/package.json should round-trip.
    root_pkg = tmp_path / constants.Bun.ROOT_LOCKFILE_DIR / constants.PackageJson.PATH
    root_pkg.parent.mkdir(parents=True, exist_ok=True)
    root_pkg.write_text(json.dumps({"overrides": {"user-pkg": "2.0.0"}}))

    with chdir(tmp_path):
        frontend_skeleton.initialize_web_directory()

    web_pkg = web_dir / constants.PackageJson.PATH
    # The compiled .web/package.json is persisted back to reflex.lock verbatim.
    assert root_pkg.read_text() == web_pkg.read_text()
    assert json.loads(root_pkg.read_text())["overrides"]["user-pkg"] == "2.0.0"


@pytest.fixture
def web_template(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[Path, None, None]:
    """Point the web template at a small temporary tree.

    Args:
        tmp_path: Temporary test directory.
        monkeypatch: Pytest monkeypatch fixture.

    Yields:
        The temporary web template directory.
    """
    template_dir = tmp_path / "template"
    (template_dir / "utils" / "helpers").mkdir(parents=True)
    (template_dir / "utils" / "state.js").write_text("export const state = 1;\n")
    (template_dir / "utils" / "helpers" / "range.js").write_text(
        "export const range = 1;\n"
    )
    monkeypatch.setattr(constants.Templates.Dirs, "WEB_TEMPLATE", template_dir)
    prerequisites.get_web_template_hash.cache_clear()
    yield template_dir
    prerequisites.get_web_template_hash.cache_clear()


def _rehash_web_template() -> str:
    """Hash the web template again, as a new process would.

    Returns:
        The fresh web template hash.
    """
    prerequisites.get_web_template_hash.cache_clear()
    return prerequisites.get_web_template_hash()


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(
            lambda t: (t / "utils" / "helpers" / "range.js").write_text(
                "export const range = 2;\n"
            ),
            id="changed",
        ),
        pytest.param(
            lambda t: (t / "utils" / "helpers" / "observer.js").write_text(
                "export const observe = 1;\n"
            ),
            id="added",
        ),
        pytest.param(
            lambda t: (t / "utils" / "helpers" / "range.js").unlink(), id="removed"
        ),
        pytest.param(
            lambda t: (t / "utils" / "helpers" / "range.js").rename(
                t / "utils" / "range.js"
            ),
            id="moved",
        ),
        pytest.param(
            lambda t: (
                (t / "utils" / "state.js").write_text("export const state = 1;"),
                (t / "utils" / "helpers" / "range.js").write_text(
                    "\nexport const range = 1;\n"
                ),
            ),
            id="bytes-moved-between-files",
        ),
    ],
)
def test_web_template_hash_tracks_template(
    web_template: Path, mutate: Callable[[Path], object]
):
    """The hash is stable for an unchanged template and changes with any edit.

    Args:
        web_template: The temporary web template directory.
        mutate: Applies one edit to the template.
    """
    original = prerequisites.get_web_template_hash()
    assert _rehash_web_template() == original

    mutate(web_template)

    assert _rehash_web_template() != original


def test_needs_reinit_tracks_version_and_web_template(
    web_template: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The web dir is reinitialized when the Reflex version or the web template changes.

    Args:
        web_template: The temporary web template directory.
        tmp_path: Temporary test directory.
        monkeypatch: Pytest monkeypatch fixture.
    """
    monkeypatch.setenv("REFLEX_DIR", str(tmp_path))
    web_dir = tmp_path / constants.Dirs.WEB
    web_dir.mkdir()
    monkeypatch.setattr(prerequisites, "get_web_dir", lambda: web_dir)
    reflex_json = web_dir / constants.Reflex.JSON
    up_to_date = {
        "version": constants.Reflex.VERSION,
        "web_template_hash": prerequisites.get_web_template_hash(),
    }

    reflex_json.write_text(json.dumps(up_to_date))
    assert not prerequisites.needs_reinit()

    reflex_json.write_text(json.dumps({**up_to_date, "version": "0.0.0"}))
    assert prerequisites.needs_reinit()

    # Written by a Reflex that did not record the template.
    reflex_json.write_text(json.dumps({"version": constants.Reflex.VERSION}))
    assert prerequisites.needs_reinit()

    reflex_json.write_text(json.dumps(up_to_date))
    (web_template / "utils" / "helpers" / "range.js").write_text(
        "export const range = 2;\n"
    )
    _rehash_web_template()
    assert prerequisites.needs_reinit()


def test_initialize_web_directory_refreshes_changed_web_template(
    web_template: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A template edit that keeps the version still reaches an existing web dir.

    Args:
        web_template: The temporary web template directory.
        tmp_path: Temporary test directory.
        monkeypatch: Pytest monkeypatch fixture.
    """
    monkeypatch.setenv("REFLEX_DIR", str(tmp_path))
    web_dir = tmp_path / constants.Dirs.WEB
    _patch_web_dir(monkeypatch, web_dir)
    monkeypatch.setattr(prerequisites, "get_web_dir", lambda: web_dir)
    for name in _SKELETON_INITIALIZERS:
        monkeypatch.setattr(frontend_skeleton, name, lambda: None)
    reflex_json = web_dir / constants.Reflex.JSON

    with chdir(tmp_path):
        frontend_skeleton.initialize_web_directory()
        project_hash = json.loads(reflex_json.read_text())["project_hash"]
        assert not prerequisites.needs_reinit()

        (web_template / "utils" / "helpers" / "range.js").write_text(
            "export const range = 2;\n"
        )
        (web_template / "utils" / "helpers" / "observer.js").write_text(
            "export const observe = 1;\n"
        )
        template_hash = _rehash_web_template()
        assert prerequisites.needs_reinit()

        frontend_skeleton.initialize_web_directory()

    assert (web_dir / "utils" / "helpers" / "range.js").read_text() == (
        "export const range = 2;\n"
    )
    assert (web_dir / "utils" / "helpers" / "observer.js").read_text() == (
        "export const observe = 1;\n"
    )
    assert json.loads(reflex_json.read_text()) == {
        "version": constants.Reflex.VERSION,
        "web_template_hash": template_hash,
        "project_hash": project_hash,
    }
    assert not prerequisites.needs_reinit()


def test_sync_root_lockfile_to_web_prune_false_preserves_web_copy(
    tmp_path, monkeypatch
):
    """prune=False keeps the .web copy when the root copy is absent; prune=True removes it."""
    web_dir = tmp_path / constants.Dirs.WEB
    web_dir.mkdir()
    _patch_web_dir(monkeypatch, web_dir)
    web_pkg = web_dir / constants.PackageJson.PATH
    web_pkg.write_text('{"name": "reflex"}')

    with chdir(tmp_path):
        # No root copy exists, so prune=False must not delete the .web copy.
        assert (
            frontend_skeleton.sync_root_lockfile_to_web(
                constants.PackageJson.PATH, prune=False
            )
            is False
        )
        assert web_pkg.read_text() == '{"name": "reflex"}'

        # The default (prune=True) removes the orphaned .web copy.
        assert (
            frontend_skeleton.sync_root_lockfile_to_web(constants.PackageJson.PATH)
            is True
        )
        assert not web_pkg.exists()


def test_sync_root_lockfiles_to_web_keeps_web_package_json(tmp_path, monkeypatch):
    """package.json (NO_PRUNE) survives an absent root copy while lockfiles prune."""
    web_dir = tmp_path / constants.Dirs.WEB
    web_dir.mkdir()
    _patch_web_dir(monkeypatch, web_dir)

    # .web has a package.json (e.g. from the template) but no root counterpart.
    web_pkg = web_dir / constants.PackageJson.PATH
    web_pkg.write_text('{"name": "reflex"}')
    # A stale .web lockfile with no root counterpart should be pruned.
    web_lock = web_dir / constants.Bun.LOCKFILE_PATH
    web_lock.write_text("stale-lock")

    with chdir(tmp_path):
        frontend_skeleton.sync_root_lockfiles_to_web()

    assert web_pkg.read_text() == '{"name": "reflex"}'
    assert not web_lock.exists()


def test_sync_root_lockfiles_to_web_processes_package_json(tmp_path, monkeypatch):
    """Persisted package.json is rendered into .web instead of byte-copied."""
    web_dir = tmp_path / constants.Dirs.WEB
    web_dir.mkdir()
    _patch_web_dir(monkeypatch, web_dir)

    root_pkg = tmp_path / constants.Bun.ROOT_LOCKFILE_DIR / constants.PackageJson.PATH
    root_pkg.parent.mkdir(parents=True, exist_ok=True)
    root_pkg.write_text(json.dumps({"dependencies": {"react": "19.2.5"}}))

    with chdir(tmp_path):
        frontend_skeleton.sync_root_lockfiles_to_web()

    web_pkg = json.loads((web_dir / constants.PackageJson.PATH).read_text())
    assert web_pkg["dependencies"] == {"react": "19.2.5"}
    assert web_pkg["scripts"]["dev"] == constants.PackageJson.Commands.DEV
    assert web_pkg["scripts"]["export"] == constants.PackageJson.Commands.EXPORT


def test_install_frontend_packages_syncs_root_bun_lock(
    install_packages_env: InstallPackagesEnv,
):
    env = install_packages_env
    env.root_lock.write_text("root-lock")
    seen_web_lock_contents: list[str] = []

    def run_package_manager(args, **kwargs):
        seen_web_lock_contents.append(env.web_lock.read_text())
        env.web_lock.write_text("updated-lock")

    env.patch_pm(["bun"], run_package_manager)
    env.install()

    assert seen_web_lock_contents == ["root-lock"]
    assert env.root_lock.read_text() == "updated-lock"


def test_install_frontend_packages_creates_root_bun_lock(
    install_packages_env: InstallPackagesEnv,
):
    env = install_packages_env

    def run_package_manager(args, **kwargs):
        env.web_lock.write_text("generated-lock")

    env.patch_pm(["bun"], run_package_manager)
    env.install({"some-pkg@1.0.0"})

    assert env.root_lock.read_text() == "generated-lock"


def test_install_frontend_packages_does_not_persist_partial_bun_lock(
    install_packages_env: InstallPackagesEnv,
):
    env = install_packages_env
    env.root_lock.write_text("root-lock")
    call_count = 0
    error_message = "package installation failed"

    def run_package_manager(args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            assert env.web_lock.read_text() == "root-lock"
            env.web_lock.write_text("partial-lock")
            return
        raise RuntimeError(error_message)

    env.patch_pm(["bun"], run_package_manager)

    with pytest.raises(RuntimeError, match=error_message):
        env.install({"custom-package"})

    assert env.root_lock.read_text() == "root-lock"


def test_install_frontend_packages_cache_respects_root_bun_lock(
    install_packages_env: InstallPackagesEnv,
):
    env = install_packages_env
    env.root_lock.write_text("lock-v1")
    install_runs = 0

    def run_package_manager(args, **kwargs):
        nonlocal install_runs
        # Count distinct cached-procedure invocations by detecting `install`.
        if "install" in args and "add" not in args and "remove" not in args:
            install_runs += 1
        if env.root_lock.exists():
            env.web_lock.write_text(env.root_lock.read_text())
        else:
            env.web_lock.write_text("lock-regenerated")

    env.patch_pm(["bun"], run_package_manager)

    env.install()
    env.install()
    env.root_lock.write_text("lock-v2")
    env.install()
    env.root_lock.unlink()
    env.install()

    # 4 install() calls minus one cache hit = 3 actual runs. The final run
    # sees no root lock so the web copy is removed before the run; the
    # initial `bun install` is then skipped, leaving 2 install invocations.
    assert install_runs == 2


@pytest.mark.parametrize("package_manager", ["bun", "npm"])
def test_install_frontend_packages_cache_ignores_package_json_formatting(
    install_packages_env: InstallPackagesEnv, package_manager: str
):
    """Package manager formatting must not cause installs on subsequent compiles.

    Args:
        install_packages_env: The isolated frontend installation environment.
        package_manager: The package manager used for installation.
    """
    env = install_packages_env
    env.root_package_json.write_text("{}")
    calls: list[list[str]] = []

    def run_package_manager(args, **kwargs):
        """Record the command and simulate a package manager rewriting its manifest.

        Args:
            args: Package manager command arguments.
            **kwargs: Package manager invocation options.
        """
        calls.append(list(args))
        package = env.web_dir / "node_modules" / "some-pkg"
        package.mkdir(parents=True, exist_ok=True)
        (package / "package.json").touch()
        package_json = json.loads(env.web_package_json.read_text())
        package_json["dependencies"] = {"some-pkg": "1.0.0"}
        env.web_package_json.write_text(
            json.dumps(package_json, indent=2, sort_keys=True) + "\n"
        )

    env.patch_pm([package_manager], run_package_manager)
    env.install({"some-pkg@1.0.0"})
    assert len(calls) == 1
    formatted = env.web_package_json.read_text()
    cache_file = js_runtimes._frontend_packages_cache_path()
    cache_mtime = cache_file.stat().st_mtime_ns

    for _ in range(2):
        env.install({"some-pkg@1.0.0"})
        assert len(calls) == 1
        assert env.web_package_json.read_text() == formatted
        assert env.root_package_json.read_text() == formatted
        assert cache_file.stat().st_mtime_ns == cache_mtime

    package_json = json.loads(env.root_package_json.read_text())
    package_json["dependencies"]["some-pkg"] = "2.0.0"
    env.root_package_json.write_text(json.dumps(package_json))
    env.install({"some-pkg@1.0.0"})
    assert len(calls) == 2


def test_install_frontend_packages_npm_does_not_create_bogus_bun_lock(
    install_packages_env: InstallPackagesEnv,
    mocker,
):
    """Mocked npm installs neither probe host Node nor retain stale Bun locks.

    Args:
        install_packages_env: The isolated frontend install environment.
        mocker: The pytest mocker fixture.
    """
    mocker.patch.object(
        js_runtimes,
        "get_node_version",
        side_effect=AssertionError("Mocked npm install probed host Node"),
    )
    env = install_packages_env
    env.web_lock.write_text("stale-lock")
    call_count = 0

    def run_package_manager(args, **kwargs):
        nonlocal call_count
        call_count += 1
        assert not env.web_lock.exists()

    env.patch_pm(["npm"], run_package_manager)
    env.install({"some-pkg@1.0.0"})

    assert call_count >= 1
    assert not env.root_lock.exists()
    assert not env.web_lock.exists()


def test_install_frontend_packages_cache_hit_refreshes_web_bun_lock(
    install_packages_env: InstallPackagesEnv,
):
    env = install_packages_env
    env.root_lock.write_text("root-lock")
    call_count = 0

    def run_package_manager(args, **kwargs):
        nonlocal call_count
        call_count += 1
        env.web_lock.write_text("root-lock")

    env.patch_pm(["bun"], run_package_manager)

    env.install()
    env.web_lock.unlink()
    env.install()

    assert call_count == 1
    assert env.web_lock.read_text() == "root-lock"


def test_install_frontend_packages_cache_ignores_backend_config(
    install_packages_env: InstallPackagesEnv,
):
    """Backend-only config changes do not invalidate frontend dependencies."""
    env = install_packages_env
    calls = _record_calls(env)

    env.install({"some-pkg@1.0.0"})
    first_run_calls = len(calls)
    env.config.backend_port = 8123
    env.config.db_url = "sqlite:///changed.db"
    env.install({"some-pkg@1.0.0"})

    assert len(calls) == first_run_calls


def test_install_frontend_packages_cache_tracks_plugin_dependencies(
    install_packages_env: InstallPackagesEnv,
    monkeypatch: pytest.MonkeyPatch,
):
    """Changing resolved plugin dependencies invalidates the install cache."""
    env = install_packages_env
    dependency_calls = 0

    @dataclass
    class FakePlugin:
        package: str

        def get_frontend_dependencies(self):
            nonlocal dependency_calls
            dependency_calls += 1
            return {self.package}

        def get_frontend_development_dependencies(self):
            return set()

    plugin = FakePlugin("plugin-pkg@1")
    monkeypatch.setattr(env.config, "plugins", [plugin])
    calls = _record_calls(env)

    env.install()
    plugin.package = "plugin-pkg@2"
    env.install()

    assert dependency_calls == 2
    assert any("plugin-pkg@1" in call for call in calls)
    assert any("plugin-pkg@2" in call for call in calls)


def _record_calls(env: InstallPackagesEnv) -> list[list[str]]:
    """Record `bun add`/`bun install` invocations into a list.

    Args:
        env: The install_packages_env fixture instance.

    Returns:
        A list that is appended to (in-place) on each package manager call.
    """
    calls: list[list[str]] = []

    def run_package_manager(args, **kwargs):
        calls.append(list(args))

    env.patch_pm(["bun"], run_package_manager)
    return calls


def test_react_compiler_dependencies_toggle(install_packages_env: InstallPackagesEnv):
    """Toggle compiler packages without stale installs or repeated cache misses.

    Args:
        install_packages_env: The isolated install environment.
    """
    env = install_packages_env
    compiler_deps = constants.PackageJson.REACT_COMPILER_DEV_DEPENDENCIES
    calls = _record_calls(env)
    env.install()
    assert calls == []

    env.config.react_compiler = True
    env.install()
    assert len(calls) == 1
    assert "add" in calls[0]
    assert "-D" in calls[0]
    assert {f"{name}@{version}" for name, version in compiler_deps.items()} <= set(
        calls[0]
    )

    env.install()
    assert len(calls) == 1

    # Model the package.json written by the package manager after enabling.
    env.web_package_json.write_text(json.dumps({"devDependencies": compiler_deps}))
    frontend_skeleton.sync_web_lockfiles_to_root()
    env.config.react_compiler = False
    env.install()
    assert len(calls) == 2
    assert "remove" in calls[1]
    assert set(compiler_deps) <= set(calls[1])

    # Model the manifest after the mocked remove command.
    manifest = json.loads(env.web_package_json.read_text())
    manifest["devDependencies"] = {}
    env.web_package_json.write_text(json.dumps(manifest))
    frontend_skeleton.sync_web_lockfiles_to_root()
    env.install()
    assert len(calls) == 2


def test_esbuild_css_minifier_dependency_toggle(
    install_packages_env: InstallPackagesEnv,
):
    """The esbuild package is installed while it minifies the CSS, and removed after.

    Args:
        install_packages_env: The isolated install environment.
    """
    env = install_packages_env
    esbuild_deps = constants.PackageJson.ESBUILD_CSS_MINIFIER_DEV_DEPENDENCIES
    calls = _record_calls(env)
    env.install()
    assert calls == []

    env.config.frontend_css_minifier = "esbuild"
    env.install()
    assert len(calls) == 1
    assert calls[0][calls[0].index("add") :] == [
        "add",
        "--legacy-peer-deps",
        "-D",
        *(f"{name}@{version}" for name, version in esbuild_deps.items()),
    ]

    env.web_package_json.write_text(json.dumps({"devDependencies": esbuild_deps}))
    frontend_skeleton.sync_web_lockfiles_to_root()
    env.config.frontend_css_minifier = "lightningcss"
    env.install()
    assert len(calls) == 2
    assert calls[1][calls[1].index("remove") :] == [
        "remove",
        "--legacy-peer-deps",
        *esbuild_deps,
    ]


def test_react_compiler_dependency_versions_invalidate_cache(
    install_packages_env: InstallPackagesEnv, monkeypatch: pytest.MonkeyPatch
):
    """Changing an optional compiler pin invalidates the existing install cache.

    Args:
        install_packages_env: The isolated install environment.
        monkeypatch: The pytest monkeypatch fixture.
    """
    env = install_packages_env
    calls = _record_calls(env)
    env.config.react_compiler = True
    env.install()
    monkeypatch.setattr(
        constants.PackageJson,
        "REACT_COMPILER_DEV_DEPENDENCIES",
        {
            **constants.PackageJson.REACT_COMPILER_DEV_DEPENDENCIES,
            "babel-plugin-react-compiler": "0.0.0-test",
        },
    )
    env.install()
    assert len(calls) == 2
    assert "babel-plugin-react-compiler@0.0.0-test" in calls[1]


def test_install_frontend_packages_pinned_packages_single_call(
    install_packages_env: InstallPackagesEnv,
):
    """All-pinned packages produce a single add call without ``--only-missing``."""
    env = install_packages_env
    calls = _record_calls(env)

    env.install({"some-pkg@1.2.3", "@scope/pkg@4.5.6"})

    add_calls = [c for c in calls if "add" in c]
    assert len(add_calls) == 1
    pinned_call = add_calls[0]
    assert "--only-missing" not in pinned_call
    assert "some-pkg@1.2.3" in pinned_call
    assert "@scope/pkg@4.5.6" in pinned_call


def test_install_frontend_packages_unpinned_packages_single_call(
    install_packages_env: InstallPackagesEnv,
):
    """Unpinned packages are added without ``--only-missing`` when not present."""
    env = install_packages_env
    calls = _record_calls(env)

    env.install({"some-pkg", "@scope/pkg"})

    add_calls = [c for c in calls if "add" in c]
    assert len(add_calls) == 1
    unpinned_call = add_calls[0]
    assert "--only-missing" not in unpinned_call
    assert "some-pkg" in unpinned_call
    assert "@scope/pkg" in unpinned_call


def test_install_frontend_packages_combines_pinned_and_unpinned(
    install_packages_env: InstallPackagesEnv,
):
    """Pinned and unpinned packages are batched into one add call."""
    env = install_packages_env
    calls = _record_calls(env)

    env.install({"pinned@1.0.0", "unpinned"})

    add_calls = [c for c in calls if "add" in c]
    assert len(add_calls) == 1
    add_call = add_calls[0]
    assert "--only-missing" not in add_call
    assert "pinned@1.0.0" in add_call
    assert "unpinned" in add_call


def test_install_frontend_packages_skips_unpinned_already_in_package_json(
    install_packages_env: InstallPackagesEnv,
):
    """An unpinned package already in package.json is not re-added."""
    env = install_packages_env
    env.root_package_json.write_text(
        json.dumps({"dependencies": {"already-installed": "2.3.4"}})
    )
    calls = _record_calls(env)

    env.install({"already-installed", "fresh-pkg"})

    add_calls = [c for c in calls if "add" in c]
    assert len(add_calls) == 1
    add_call = add_calls[0]
    assert "fresh-pkg" in add_call
    assert "already-installed" not in add_call


def test_install_frontend_packages_skips_unpinned_dev_dep_already_in_package_json(
    install_packages_env: InstallPackagesEnv,
    monkeypatch,
):
    """An unpinned dev dep already in package.json is not re-added."""
    env = install_packages_env
    env.root_package_json.write_text(
        json.dumps({
            "devDependencies": {
                "already-dev": "1.2.3",
            }
        })
    )

    class FakePlugin:
        def get_frontend_dependencies(self):
            return set()

        def get_frontend_development_dependencies(self):
            return {"already-dev", "fresh-dev"}

    monkeypatch.setattr(env.config, "plugins", [FakePlugin()])
    calls = _record_calls(env)

    env.install()

    dev_add_calls = [c for c in calls if "add" in c and "-D" in c]
    assert len(dev_add_calls) == 1
    dev_call = dev_add_calls[0]
    assert "fresh-dev" in dev_call
    assert "already-dev" not in dev_call


def test_install_frontend_packages_unpinned_already_present_makes_no_add_call(
    install_packages_env: InstallPackagesEnv,
):
    """If every requested unpinned package is already present, no add call runs."""
    env = install_packages_env
    env.root_package_json.write_text(
        json.dumps({"dependencies": {"some-pkg": "1.0.0", "@scope/pkg": "2.0.0"}})
    )
    calls = _record_calls(env)

    env.install({"some-pkg", "@scope/pkg"})

    add_calls = [c for c in calls if "add" in c]
    assert add_calls == []


def test_install_frontend_packages_moves_misplaced_unpinned_dep_to_deps(
    install_packages_env: InstallPackagesEnv,
):
    """A regular dep currently sitting under devDependencies gets relocated."""
    env = install_packages_env
    env.root_package_json.write_text(
        json.dumps({"devDependencies": {"some-pkg": "1.2.3"}})
    )
    calls = _record_calls(env)

    env.install({"some-pkg"})

    remove_calls = [c for c in calls if "remove" in c]
    assert len(remove_calls) == 1
    assert "some-pkg" in remove_calls[0]

    add_calls = [c for c in calls if "add" in c]
    assert len(add_calls) == 1
    add_call = add_calls[0]
    assert "some-pkg" in add_call
    assert "-D" not in add_call


def test_install_frontend_packages_moves_misplaced_unpinned_dev_dep_to_dev(
    install_packages_env: InstallPackagesEnv,
    monkeypatch,
):
    """A dev dep currently sitting under dependencies gets relocated."""
    env = install_packages_env
    env.root_package_json.write_text(
        json.dumps({"dependencies": {"some-dev": "1.2.3"}})
    )

    class FakePlugin:
        def get_frontend_dependencies(self):
            return set()

        def get_frontend_development_dependencies(self):
            return {"some-dev"}

    monkeypatch.setattr(env.config, "plugins", [FakePlugin()])
    calls = _record_calls(env)

    env.install()

    remove_calls = [c for c in calls if "remove" in c]
    assert len(remove_calls) == 1
    assert "some-dev" in remove_calls[0]

    dev_add_calls = [c for c in calls if "add" in c and "-D" in c]
    assert len(dev_add_calls) == 1
    assert "some-dev" in dev_add_calls[0]

    deps_add_calls = [c for c in calls if "add" in c and "-D" not in c]
    assert deps_add_calls == []


def test_install_frontend_packages_moves_misplaced_pinned_framework_dep(
    install_packages_env: InstallPackagesEnv,
    monkeypatch,
):
    """A framework dep listed in the wrong section gets relocated and re-pinned."""
    env = install_packages_env
    monkeypatch.setattr(constants.PackageJson, "DEPENDENCIES", {"react": "19.2.5"})
    env.root_package_json.write_text(
        json.dumps({"devDependencies": {"react": "18.0.0"}})
    )
    calls = _record_calls(env)

    env.install()

    remove_calls = [c for c in calls if "remove" in c]
    assert len(remove_calls) == 1
    assert "react" in remove_calls[0]

    add_calls = [c for c in calls if "add" in c]
    assert len(add_calls) == 1
    add_call = add_calls[0]
    assert "react@19.2.5" in add_call
    assert "-D" not in add_call


def test_install_frontend_packages_conflict_prefers_regular_section(
    install_packages_env: InstallPackagesEnv,
    monkeypatch,
):
    """A package wanted by both deps and dev-deps lands in deps only."""
    env = install_packages_env

    class FakePlugin:
        def get_frontend_dependencies(self):
            return {"shared-pkg"}

        def get_frontend_development_dependencies(self):
            return {"shared-pkg"}

    monkeypatch.setattr(env.config, "plugins", [FakePlugin()])
    calls = _record_calls(env)

    env.install()

    add_calls = [c for c in calls if "add" in c]
    assert len(add_calls) == 1
    add_call = add_calls[0]
    assert "shared-pkg" in add_call
    assert "-D" not in add_call


def test_install_frontend_packages_dev_deps_added_before_regular_deps(
    install_packages_env: InstallPackagesEnv,
    monkeypatch,
):
    """When both sections have additions, the dev-deps add runs first."""
    env = install_packages_env

    class FakePlugin:
        def get_frontend_dependencies(self):
            return set()

        def get_frontend_development_dependencies(self):
            return {"some-dev"}

    monkeypatch.setattr(env.config, "plugins", [FakePlugin()])
    calls = _record_calls(env)

    env.install({"some-pkg"})

    add_calls = [c for c in calls if "add" in c]
    assert len(add_calls) == 2
    assert "-D" in add_calls[0]
    assert "some-dev" in add_calls[0]
    assert "-D" not in add_calls[1]
    assert "some-pkg" in add_calls[1]


def test_install_frontend_packages_conflict_with_misplaced_existing_entry(
    install_packages_env: InstallPackagesEnv,
    monkeypatch,
):
    """A conflicting name currently in devDeps is removed and re-added to deps."""
    env = install_packages_env
    env.root_package_json.write_text(
        json.dumps({"devDependencies": {"shared-pkg": "1.0.0"}})
    )

    class FakePlugin:
        def get_frontend_dependencies(self):
            return {"shared-pkg"}

        def get_frontend_development_dependencies(self):
            return {"shared-pkg"}

    monkeypatch.setattr(env.config, "plugins", [FakePlugin()])
    calls = _record_calls(env)

    env.install()

    remove_calls = [c for c in calls if "remove" in c]
    assert len(remove_calls) == 1
    assert "shared-pkg" in remove_calls[0]

    add_calls = [c for c in calls if "add" in c]
    assert len(add_calls) == 1
    assert "shared-pkg" in add_calls[0]
    assert "-D" not in add_calls[0]


def test_install_frontend_packages_does_not_move_correctly_placed_packages(
    install_packages_env: InstallPackagesEnv,
    monkeypatch,
):
    """Packages already in the right section trigger no remove/add."""
    env = install_packages_env
    env.root_package_json.write_text(
        json.dumps({
            "dependencies": {"regular": "1.0.0"},
            "devDependencies": {"dev-only": "2.0.0"},
        })
    )

    class FakePlugin:
        def get_frontend_dependencies(self):
            return set()

        def get_frontend_development_dependencies(self):
            return {"dev-only"}

    monkeypatch.setattr(env.config, "plugins", [FakePlugin()])
    calls = _record_calls(env)

    env.install({"regular"})

    assert [c for c in calls if "remove" in c] == []
    assert [c for c in calls if "add" in c] == []


def test_install_frontend_packages_pins_framework_dependencies(
    install_packages_env: InstallPackagesEnv,
    monkeypatch,
):
    """Framework dep constants are emitted as pinned ``name@version`` specs."""
    env = install_packages_env
    monkeypatch.setattr(
        constants.PackageJson, "DEPENDENCIES", {"react": "19.2.5", "isbot": "5.1.39"}
    )
    monkeypatch.setattr(constants.PackageJson, "DEV_DEPENDENCIES", {"vite": "8.0.9"})
    calls = _record_calls(env)

    env.install()

    add_calls = [c for c in calls if "add" in c]
    pin_deps_call = next(c for c in add_calls if "react@19.2.5" in c)
    assert "isbot@5.1.39" in pin_deps_call
    assert "-D" not in pin_deps_call
    assert "--only-missing" not in pin_deps_call

    pin_dev_deps_call = next(c for c in add_calls if "vite@8.0.9" in c)
    assert "-D" in pin_dev_deps_call
    assert "--only-missing" not in pin_dev_deps_call


def _record_calls_with_pm(
    env: InstallPackagesEnv, package_manager: str
) -> list[list[str]]:
    """Record package-manager invocations for an arbitrary primary PM.

    Args:
        env: The install_packages_env fixture instance.
        package_manager: The primary package manager path to patch in.

    Returns:
        A list that is appended to (in-place) on each package manager call.
    """
    calls: list[list[str]] = []

    def run_package_manager(args, **kwargs):
        calls.append(list(args))

    env.patch_pm([package_manager], run_package_manager)
    return calls


@pytest.mark.parametrize("package_manager", ["bun", "npm"])
def test_install_frontend_packages_saves_dev_deps_to_dev_section(
    install_packages_env: InstallPackagesEnv,
    monkeypatch,
    package_manager: str,
):
    """Dev deps are added with ``-D``, the save-dev flag of both bun and npm.

    npm reads ``-d`` as ``--loglevel info``, not as save-dev.

    Args:
        install_packages_env: The isolated install environment.
        monkeypatch: The pytest monkeypatch fixture.
        package_manager: The primary package manager path.
    """
    env = install_packages_env
    monkeypatch.setattr(constants.PackageJson, "DEV_DEPENDENCIES", {"vite": "1.0.0"})
    calls = _record_calls_with_pm(env, package_manager)

    env.install()

    assert calls == [[package_manager, "add", "--legacy-peer-deps", "-D", "vite@1.0.0"]]


def test_install_frontend_packages_npm_skips_frozen_lockfile(
    install_packages_env: InstallPackagesEnv,
):
    """``--frozen-lockfile`` is bun-only and must not be passed to npm."""
    env = install_packages_env
    env.root_lock.write_text("npm-lock")
    calls = _record_calls_with_pm(env, "npm")

    env.install({"some-pkg@1.0.0"})

    install_calls = [c for c in calls if "install" in c]
    assert install_calls, "expected an initial `npm install` call"
    for call in install_calls:
        assert "--frozen-lockfile" not in call


def test_install_frontend_packages_bun_keeps_frozen_lockfile(
    install_packages_env: InstallPackagesEnv,
):
    """Bun still receives ``--frozen-lockfile`` on the initial install."""
    env = install_packages_env
    env.root_lock.write_text("bun-lock")
    calls = _record_calls_with_pm(env, "bun")

    env.install({"some-pkg"})

    install_calls = [c for c in calls if "install" in c]
    assert any("--frozen-lockfile" in c for c in install_calls)


def test_install_frontend_packages_bun_skips_frozen_lockfile_when_disabled(
    install_packages_env: InstallPackagesEnv,
):
    """``frozen_lockfile=False`` drops ``--frozen-lockfile`` even for bun."""
    env = install_packages_env
    env.config.frozen_lockfile = False
    env.root_lock.write_text("bun-lock")
    calls = _record_calls_with_pm(env, "bun")

    env.install({"some-pkg"})

    install_calls = [c for c in calls if "install" in c]
    assert install_calls, "expected an initial `bun install` call"
    for call in install_calls:
        assert "--frozen-lockfile" not in call


def _write_restored_package_json(env: InstallPackagesEnv, overrides: dict[str, str]):
    """Persist a package.json as a completed previous run would have left it.

    Dependencies are left empty so no stale-removal call muddies the counts.

    Args:
        env: The install_packages_env fixture instance.
        overrides: The overrides the persisted lockfile was resolved against.
    """
    env.root_package_json.write_text(
        json.dumps({
            "name": "reflex",
            "type": "module",
            "scripts": {
                "dev": constants.PackageJson.Commands.DEV,
                "export": constants.PackageJson.Commands.EXPORT,
            },
            "dependencies": {},
            "devDependencies": {},
            "overrides": overrides,
        })
    )


def test_install_frontend_packages_applies_overrides_after_frozen_install(
    install_packages_env: InstallPackagesEnv,
    monkeypatch,
):
    """A newly introduced framework override lands only after the frozen install.

    Upgrading Reflex can add an override that the persisted lockfile knows
    nothing about. Merging it before the frozen install would desync the pair
    and abort with "lockfile had changes, but lockfile is frozen".
    """
    env = install_packages_env
    monkeypatch.setattr(constants.PackageJson, "OVERRIDES", {"postcss": "8.5.23"})
    env.root_lock.write_text("root-lock")
    _write_restored_package_json(env, {"user-pkg": "2.0.0"})

    seen: list[tuple[list[str], dict]] = []

    def run_package_manager(args, **kwargs):
        seen.append((
            list(args),
            json.loads(env.web_package_json.read_text())["overrides"],
        ))

    env.patch_pm(["bun"], run_package_manager)
    env.install({"some-pkg@1.0.0"})

    # The frozen install must see the persisted overrides untouched.
    frozen_installs = [
        (args, overrides) for args, overrides in seen if "install" in args
    ]
    assert len(frozen_installs) == 1
    assert "--frozen-lockfile" in frozen_installs[0][0]
    assert frozen_installs[0][1] == {"user-pkg": "2.0.0"}

    # Every subsequent add resolves against the merged overrides.
    merged = {"user-pkg": "2.0.0", "postcss": "8.5.23"}
    add_calls = [(args, overrides) for args, overrides in seen if "add" in args]
    assert add_calls
    assert all(overrides == merged for _, overrides in add_calls)

    assert json.loads(env.web_package_json.read_text())["overrides"] == merged
    assert json.loads(env.root_package_json.read_text())["overrides"] == merged


def test_install_frontend_packages_reconciles_lockfile_for_overrides_only_change(
    install_packages_env: InstallPackagesEnv,
    monkeypatch,
):
    """New overrides with nothing to add still refresh the lockfile."""
    env = install_packages_env
    monkeypatch.setattr(constants.PackageJson, "OVERRIDES", {"postcss": "8.5.23"})
    env.root_lock.write_text("root-lock")
    _write_restored_package_json(env, {})
    calls = _record_calls(env)

    env.install()

    assert [c for c in calls if "add" in c] == []
    install_calls = [c for c in calls if "install" in c]
    assert len(install_calls) == 2
    # Frozen first (against the restored pair), then non-frozen to resolve the
    # merged overrides into the lockfile.
    assert "--frozen-lockfile" in install_calls[0]
    assert "--frozen-lockfile" not in install_calls[1]


def test_install_frontend_packages_skips_reconcile_when_overrides_unchanged(
    install_packages_env: InstallPackagesEnv,
    monkeypatch,
):
    """Already-applied overrides do not trigger an extra install."""
    env = install_packages_env
    monkeypatch.setattr(constants.PackageJson, "OVERRIDES", {"postcss": "8.5.23"})
    env.root_lock.write_text("root-lock")
    _write_restored_package_json(env, {"postcss": "8.5.23"})
    calls = _record_calls(env)

    env.install()

    assert len([c for c in calls if "install" in c]) == 1


def test_install_frontend_packages_cache_invalidated_by_new_override(
    install_packages_env: InstallPackagesEnv,
    monkeypatch,
):
    """A changed framework override busts the install cache so it gets applied."""
    env = install_packages_env
    monkeypatch.setattr(constants.PackageJson, "OVERRIDES", {})
    env.root_lock.write_text("root-lock")
    _write_restored_package_json(env, {})
    calls = _record_calls(env)

    env.install()
    env.install()
    assert len(calls) == 1

    monkeypatch.setattr(constants.PackageJson, "OVERRIDES", {"postcss": "8.5.23"})
    env.install()

    assert len(calls) == 3
    assert json.loads(env.web_package_json.read_text())["overrides"] == {
        "postcss": "8.5.23"
    }


def test_install_frontend_packages_persists_package_json_to_root(
    install_packages_env: InstallPackagesEnv,
):
    env = install_packages_env

    def run_package_manager(args, **kwargs):
        env.web_package_json.write_text('{"name": "reflex", "dependencies": {}}')

    env.patch_pm(["bun"], run_package_manager)
    env.install({"some-pkg@1.0.0"})

    assert env.root_package_json.read_text() == (
        '{"name": "reflex", "dependencies": {}}'
    )


def test_install_frontend_packages_repairs_missing_package_json_scripts(
    install_packages_env: InstallPackagesEnv,
):
    """A damaged persisted package.json is repaired before it reaches .web."""
    env = install_packages_env
    env.root_package_json.write_text(json.dumps({}))
    calls = _record_calls(env)

    env.install()

    web_package_json = json.loads(env.web_package_json.read_text())
    root_package_json = json.loads(env.root_package_json.read_text())
    assert web_package_json["scripts"]["dev"] == constants.PackageJson.Commands.DEV
    assert (
        web_package_json["scripts"]["export"] == constants.PackageJson.Commands.EXPORT
    )
    assert root_package_json == web_package_json
    assert calls == []


def test_compile_package_json_recovers_dependencies(tmp_path, monkeypatch):
    """_compile_package_json should restore deps/devDeps from reflex.lock."""
    root_pkg = tmp_path / constants.Bun.ROOT_LOCKFILE_DIR / constants.PackageJson.PATH
    root_pkg.parent.mkdir(parents=True, exist_ok=True)
    root_pkg.write_text(
        '{"name": "reflex", "type": "module", "scripts": {"old": "x"}, '
        '"dependencies": {"react": "19.2.5"}, '
        '"devDependencies": {"vite": "8.0.9"}, '
        '"overrides": {"old-override": "1.0"}}'
    )
    monkeypatch.setattr(
        constants.PackageJson,
        "OVERRIDES",
        {"cookie": "1.1.1"},
    )

    with chdir(tmp_path):
        rendered = json.loads(frontend_skeleton._compile_package_json())

    assert rendered["dependencies"] == {"react": "19.2.5"}
    assert rendered["devDependencies"] == {"vite": "8.0.9"}
    # Framework overrides are merged after the frozen install, not here.
    assert rendered["overrides"] == {"old-override": "1.0"}
    assert rendered["scripts"]["dev"] == constants.PackageJson.Commands.DEV
    assert rendered["scripts"]["export"] == constants.PackageJson.Commands.EXPORT
    assert rendered["scripts"]["old"] == "x"


def test_compile_package_json_no_persisted_starts_empty(tmp_path, monkeypatch):
    """Without a persisted file, deps/devDeps/overrides are empty."""
    monkeypatch.setattr(
        constants.PackageJson,
        "OVERRIDES",
        {"cookie": "1.1.1"},
    )

    with chdir(tmp_path):
        rendered = json.loads(frontend_skeleton._compile_package_json())

    assert rendered["dependencies"] == {}
    assert rendered["devDependencies"] == {}
    assert rendered["overrides"] == {}


def test_compile_package_json_preserves_user_scripts(tmp_path):
    """User-added scripts are preserved; only dev/export are refreshed."""
    root_pkg = tmp_path / constants.Bun.ROOT_LOCKFILE_DIR / constants.PackageJson.PATH
    root_pkg.parent.mkdir(parents=True, exist_ok=True)
    root_pkg.write_text(
        json.dumps({
            "scripts": {
                "dev": "stale-dev",
                "export": "stale-export",
                "lint": "eslint .",
                "custom": "echo hi",
            },
            "dependencies": {},
            "devDependencies": {},
        })
    )

    with chdir(tmp_path):
        rendered = json.loads(frontend_skeleton._compile_package_json())

    assert rendered["scripts"]["lint"] == "eslint ."
    assert rendered["scripts"]["custom"] == "echo hi"
    assert rendered["scripts"]["dev"] == constants.PackageJson.Commands.DEV
    assert rendered["scripts"]["export"] == constants.PackageJson.Commands.EXPORT


def test_compile_package_json_preserves_persisted_overrides_verbatim(
    tmp_path, monkeypatch
):
    """Persisted overrides round-trip untouched so they still pair with the lockfile."""
    root_pkg = tmp_path / constants.Bun.ROOT_LOCKFILE_DIR / constants.PackageJson.PATH
    root_pkg.parent.mkdir(parents=True, exist_ok=True)
    root_pkg.write_text(
        json.dumps({
            "overrides": {
                "user-pkg": "2.0.0",
                "cookie": "0.0.1",
            },
        })
    )
    monkeypatch.setattr(
        constants.PackageJson,
        "OVERRIDES",
        {"cookie": "1.1.1"},
    )

    with chdir(tmp_path):
        rendered = json.loads(frontend_skeleton._compile_package_json())

    assert rendered["overrides"] == {"user-pkg": "2.0.0", "cookie": "0.0.1"}


def test_update_package_json_overrides_merges_framework_entries(tmp_path, monkeypatch):
    """User-added overrides survive the merge; framework overrides win conflicts."""
    web_dir = tmp_path / constants.Dirs.WEB
    web_dir.mkdir()
    _patch_web_dir(monkeypatch, web_dir)
    web_pkg = web_dir / constants.PackageJson.PATH
    web_pkg.write_text(
        json.dumps({
            "name": "reflex",
            "dependencies": {"react": "19.2.5"},
            "overrides": {"user-pkg": "2.0.0", "cookie": "0.0.1"},
        })
    )
    monkeypatch.setattr(constants.PackageJson, "OVERRIDES", {"cookie": "1.1.1"})

    with chdir(tmp_path):
        assert frontend_skeleton.update_package_json_overrides() is True

    updated = json.loads(web_pkg.read_text())
    assert updated["overrides"] == {"user-pkg": "2.0.0", "cookie": "1.1.1"}
    # Untouched fields are preserved as-is.
    assert updated["name"] == "reflex"
    assert updated["dependencies"] == {"react": "19.2.5"}


def test_update_package_json_overrides_adds_missing_section(tmp_path, monkeypatch):
    """A package.json without an overrides section gets one."""
    web_dir = tmp_path / constants.Dirs.WEB
    web_dir.mkdir()
    _patch_web_dir(monkeypatch, web_dir)
    web_pkg = web_dir / constants.PackageJson.PATH
    web_pkg.write_text(json.dumps({"name": "reflex"}))
    monkeypatch.setattr(constants.PackageJson, "OVERRIDES", {"cookie": "1.1.1"})

    with chdir(tmp_path):
        assert frontend_skeleton.update_package_json_overrides() is True

    assert json.loads(web_pkg.read_text())["overrides"] == {"cookie": "1.1.1"}


def test_update_package_json_overrides_noop_when_already_applied(tmp_path, monkeypatch):
    """An up-to-date package.json is left byte-identical so no reinstall is triggered."""
    web_dir = tmp_path / constants.Dirs.WEB
    web_dir.mkdir()
    _patch_web_dir(monkeypatch, web_dir)
    web_pkg = web_dir / constants.PackageJson.PATH
    original = json.dumps({
        "name": "reflex",
        "overrides": {"user-pkg": "2.0.0", "cookie": "1.1.1"},
    })
    web_pkg.write_text(original)
    monkeypatch.setattr(constants.PackageJson, "OVERRIDES", {"cookie": "1.1.1"})

    with chdir(tmp_path):
        assert frontend_skeleton.update_package_json_overrides() is False

    assert web_pkg.read_text() == original


@pytest.mark.parametrize("content", [None, "{not json", "[]"])
def test_update_package_json_overrides_skips_unusable_file(
    tmp_path, monkeypatch, content
):
    """A missing or malformed .web/package.json is left for the dependency adds."""
    web_dir = tmp_path / constants.Dirs.WEB
    web_dir.mkdir()
    _patch_web_dir(monkeypatch, web_dir)
    web_pkg = web_dir / constants.PackageJson.PATH
    if content is not None:
        web_pkg.write_text(content)
    monkeypatch.setattr(constants.PackageJson, "OVERRIDES", {"cookie": "1.1.1"})

    with chdir(tmp_path):
        assert frontend_skeleton.update_package_json_overrides() is False

    if content is None:
        assert not web_pkg.exists()
    else:
        assert web_pkg.read_text() == content


def test_compile_package_json_preserves_additional_fields(tmp_path):
    """Persisted fields beyond the framework-managed ones pass through as-is."""
    root_pkg = tmp_path / constants.Bun.ROOT_LOCKFILE_DIR / constants.PackageJson.PATH
    root_pkg.parent.mkdir(parents=True, exist_ok=True)
    root_pkg.write_text(
        json.dumps({
            "name": "my-app",
            "type": "commonjs",
            "packageManager": "bun@1.2.0",
            "engines": {"node": ">=20"},
            "lint-staged": {"*.js": "eslint"},
            "scripts": {"custom": "echo hi"},
            "dependencies": {"react": "19.2.5"},
        })
    )

    with chdir(tmp_path):
        rendered = json.loads(frontend_skeleton._compile_package_json())

    assert rendered["name"] == "my-app"
    # "type" is framework-owned and always reset to "module".
    assert rendered["type"] == "module"
    assert rendered["packageManager"] == "bun@1.2.0"
    assert rendered["engines"] == {"node": ">=20"}
    assert rendered["lint-staged"] == {"*.js": "eslint"}
    assert rendered["scripts"]["custom"] == "echo hi"
    assert rendered["dependencies"] == {"react": "19.2.5"}


def test_compile_package_json_null_fields(tmp_path):
    """Explicit JSON null values for managed fields fall back to empty dicts."""
    root_pkg = tmp_path / constants.Bun.ROOT_LOCKFILE_DIR / constants.PackageJson.PATH
    root_pkg.parent.mkdir(parents=True, exist_ok=True)
    root_pkg.write_text(
        '{"scripts": null, "dependencies": null, '
        '"devDependencies": null, "overrides": null}'
    )

    with chdir(tmp_path):
        rendered = json.loads(frontend_skeleton._compile_package_json())

    assert rendered["dependencies"] == {}
    assert rendered["devDependencies"] == {}
    assert rendered["overrides"] == {}
    assert rendered["scripts"]["dev"] == constants.PackageJson.Commands.DEV


@pytest.mark.parametrize("content", ["[]", '"not-an-object"', "42"])
def test_compile_package_json_non_object_root(tmp_path, content):
    """A persisted package.json whose root is not an object is ignored."""
    root_pkg = tmp_path / constants.Bun.ROOT_LOCKFILE_DIR / constants.PackageJson.PATH
    root_pkg.parent.mkdir(parents=True, exist_ok=True)
    root_pkg.write_text(content)

    with chdir(tmp_path):
        rendered = json.loads(frontend_skeleton._compile_package_json())

    assert rendered["dependencies"] == {}
    assert rendered["devDependencies"] == {}
    assert rendered["overrides"] == {}


def test_install_frontend_packages_removes_stale_dependencies(
    install_packages_env: InstallPackagesEnv,
):
    env = install_packages_env
    env.root_package_json.write_text(
        json.dumps({
            "dependencies": {
                "still-needed": "1.0.0",
                "stale-dep": "2.0.0",
            },
            "devDependencies": {
                "stale-dev-dep": "3.0.0",
            },
        })
    )
    calls = _record_calls(env)

    env.install({"still-needed"})

    remove_calls = [c for c in calls if "remove" in c]
    assert len(remove_calls) == 1
    remove_call = remove_calls[0]
    assert "stale-dep" in remove_call
    assert "stale-dev-dep" in remove_call
    assert "still-needed" not in remove_call


def test_install_frontend_packages_no_remove_when_all_needed(
    install_packages_env: InstallPackagesEnv,
):
    env = install_packages_env
    env.root_package_json.write_text(
        json.dumps({"dependencies": {"keep-me": "1.0.0"}, "devDependencies": {}})
    )
    calls = _record_calls(env)

    env.install({"keep-me"})

    remove_calls = [c for c in calls if "remove" in c]
    assert remove_calls == []


def test_install_frontend_packages_keeps_framework_deps_during_remove(
    install_packages_env: InstallPackagesEnv,
    monkeypatch,
):
    env = install_packages_env
    monkeypatch.setattr(constants.PackageJson, "DEPENDENCIES", {"react": "19.2.5"})
    monkeypatch.setattr(constants.PackageJson, "DEV_DEPENDENCIES", {"vite": "8.0.9"})
    env.root_package_json.write_text(
        json.dumps({
            "dependencies": {"react": "19.2.5", "stale-dep": "1.0.0"},
            "devDependencies": {"vite": "8.0.9"},
        })
    )
    calls = _record_calls(env)

    env.install()

    remove_calls = [c for c in calls if "remove" in c]
    assert len(remove_calls) == 1
    remove_call = remove_calls[0]
    assert "stale-dep" in remove_call
    assert "react" not in remove_call
    assert "vite" not in remove_call


def test_install_frontend_packages_skips_initial_install_on_fresh_project(
    install_packages_env: InstallPackagesEnv,
):
    """No lockfile yet → skip ``bun install`` (would fail under frozenLockfile)."""
    env = install_packages_env
    calls = _record_calls(env)

    env.install({"some-pkg@1.0.0"})

    install_calls = [c for c in calls if "install" in c and "add" not in c]
    assert install_calls == []
    add_calls = [c for c in calls if "add" in c]
    assert len(add_calls) == 1


def test_install_frontend_packages_runs_initial_install_when_lockfile_present(
    install_packages_env: InstallPackagesEnv,
):
    """Lockfile recovered → initial ``bun install`` runs to honor pins."""
    env = install_packages_env
    env.root_lock.write_text("persisted-lock")
    calls = _record_calls(env)

    env.install({"some-pkg@1.0.0"})

    install_calls = [c for c in calls if "install" in c and "add" not in c]
    assert len(install_calls) == 1


def test_install_frontend_packages_persists_npm_lock(
    install_packages_env: InstallPackagesEnv,
):
    env = install_packages_env
    web_npm_lock = env.web_dir / constants.Node.LOCKFILE_PATH
    root_npm_lock = (
        env.tmp_path / constants.Bun.ROOT_LOCKFILE_DIR / constants.Node.LOCKFILE_PATH
    )

    def run_package_manager(args, **kwargs):
        web_npm_lock.write_text("npm-lock-content")

    env.patch_pm(["npm"], run_package_manager)
    env.install({"some-pkg@1.0.0"})

    assert root_npm_lock.read_text() == "npm-lock-content"


def test_install_frontend_packages_restores_npm_lock(
    install_packages_env: InstallPackagesEnv,
):
    env = install_packages_env
    root_npm_lock = (
        env.tmp_path / constants.Bun.ROOT_LOCKFILE_DIR / constants.Node.LOCKFILE_PATH
    )
    root_npm_lock.write_text("persisted-npm-lock")
    web_npm_lock = env.web_dir / constants.Node.LOCKFILE_PATH
    seen_contents: list[str] = []

    def run_package_manager(args, **kwargs):
        seen_contents.append(web_npm_lock.read_text())

    env.patch_pm(["npm"], run_package_manager)
    env.install()

    assert seen_contents
    assert seen_contents[0] == "persisted-npm-lock"


def test_install_frontend_packages_npm_lock_change_invalidates_cache(
    install_packages_env: InstallPackagesEnv,
):
    env = install_packages_env
    root_npm_lock = (
        env.tmp_path / constants.Bun.ROOT_LOCKFILE_DIR / constants.Node.LOCKFILE_PATH
    )
    root_npm_lock.write_text("npm-lock-v1")
    web_npm_lock = env.web_dir / constants.Node.LOCKFILE_PATH
    call_count = 0

    def run_package_manager(args, **kwargs):
        nonlocal call_count
        call_count += 1
        if root_npm_lock.exists():
            web_npm_lock.write_text(root_npm_lock.read_text())

    env.patch_pm(["npm"], run_package_manager)

    env.install()
    first_run_calls = call_count
    env.install()
    assert call_count == first_run_calls  # cache hit, no extra calls

    root_npm_lock.write_text("npm-lock-v2")
    env.install()
    assert call_count > first_run_calls  # cache invalidated, install ran again


def test_prefer_npm_over_bun_implicit_from_npm_lock(tmp_path, monkeypatch):
    """A persisted package-lock.json with no bun.lock implies npm preference."""
    monkeypatch.delenv("REFLEX_USE_NPM", raising=False)
    monkeypatch.setattr(js_runtimes.constants, "IS_WINDOWS", False)
    root_dir = tmp_path / constants.Bun.ROOT_LOCKFILE_DIR
    root_dir.mkdir(parents=True)
    (root_dir / constants.Node.LOCKFILE_PATH).write_text("{}")

    with chdir(tmp_path):
        assert js_runtimes.prefer_npm_over_bun() is True


def test_prefer_npm_over_bun_implicit_logs_notice_once(
    tmp_path, monkeypatch, caplog: pytest.LogCaptureFixture
):
    """Implicit npm from a persisted lockfile says why and how to switch back."""
    monkeypatch.delenv("REFLEX_USE_NPM", raising=False)
    monkeypatch.setattr(js_runtimes.constants, "IS_WINDOWS", False)
    js_runtimes._log_implicit_npm_notice.cache_clear()
    root_dir = tmp_path / constants.Bun.ROOT_LOCKFILE_DIR
    root_dir.mkdir(parents=True)
    (root_dir / constants.Node.LOCKFILE_PATH).write_text("{}")

    with chdir(tmp_path), caplog.at_level("INFO"):
        assert js_runtimes.prefer_npm_over_bun() is True
        assert js_runtimes.prefer_npm_over_bun() is True

    notices = [m for m in caplog.messages if "REFLEX_USE_NPM=0" in m]
    assert len(notices) == 1
    assert constants.Node.LOCKFILE_PATH in notices[0]
    assert "Preferring npm" in notices[0]


def test_prefer_npm_over_bun_explicit_npm_logs_no_notice(
    tmp_path, monkeypatch, caplog: pytest.LogCaptureFixture
):
    """An explicit REFLEX_USE_NPM=1 needs no lockfile notice."""
    monkeypatch.setenv("REFLEX_USE_NPM", "1")
    monkeypatch.setattr(js_runtimes.constants, "IS_WINDOWS", False)
    js_runtimes._log_implicit_npm_notice.cache_clear()
    root_dir = tmp_path / constants.Bun.ROOT_LOCKFILE_DIR
    root_dir.mkdir(parents=True)
    (root_dir / constants.Node.LOCKFILE_PATH).write_text("{}")

    with chdir(tmp_path), caplog.at_level("INFO"):
        assert js_runtimes.prefer_npm_over_bun() is True

    assert not [m for m in caplog.messages if "REFLEX_USE_NPM=0" in m]


def test_prefer_npm_over_bun_implicit_disabled_when_bun_lock_present(
    tmp_path, monkeypatch
):
    """If both lockfiles are persisted, no implicit npm preference."""
    monkeypatch.delenv("REFLEX_USE_NPM", raising=False)
    monkeypatch.setattr(js_runtimes.constants, "IS_WINDOWS", False)
    root_dir = tmp_path / constants.Bun.ROOT_LOCKFILE_DIR
    root_dir.mkdir(parents=True)
    (root_dir / constants.Node.LOCKFILE_PATH).write_text("{}")
    (root_dir / constants.Bun.LOCKFILE_PATH).write_text("")

    with chdir(tmp_path):
        assert js_runtimes.prefer_npm_over_bun() is False


def test_prefer_npm_over_bun_explicit_false_overrides_implicit(tmp_path, monkeypatch):
    """REFLEX_USE_NPM=0 overrides the implicit npm-lock-only detection."""
    monkeypatch.setenv("REFLEX_USE_NPM", "0")
    monkeypatch.setattr(js_runtimes.constants, "IS_WINDOWS", False)
    root_dir = tmp_path / constants.Bun.ROOT_LOCKFILE_DIR
    root_dir.mkdir(parents=True)
    (root_dir / constants.Node.LOCKFILE_PATH).write_text("{}")

    with chdir(tmp_path):
        assert js_runtimes.prefer_npm_over_bun() is False


def test_prefer_npm_over_bun_explicit_true_wins(tmp_path, monkeypatch):
    """REFLEX_USE_NPM=1 forces npm regardless of persisted state."""
    monkeypatch.setenv("REFLEX_USE_NPM", "1")
    monkeypatch.setattr(js_runtimes.constants, "IS_WINDOWS", False)

    with chdir(tmp_path):
        assert js_runtimes.prefer_npm_over_bun() is True


def test_install_frontend_packages_does_not_fall_back(
    install_packages_env: InstallPackagesEnv,
):
    """A failing primary package manager surfaces the error, no fallback."""
    env = install_packages_env
    env.root_lock.write_text("persisted-lock")
    error_message = "primary failed"

    def run_package_manager(args, **kwargs):
        # If a fallback ever ran the test would not raise.
        assert kwargs.get("fallbacks") is None
        raise RuntimeError(error_message)

    env.patch_pm(["bun"], run_package_manager)

    with pytest.raises(RuntimeError, match=error_message):
        env.install({"some-pkg@1.0.0"})


def test_npm_install_drops_stale_bun_lock_instead_of_persisting_both(
    install_packages_env: InstallPackagesEnv, monkeypatch
):
    """Switching to npm removes stale bun lockfiles.

    Args:
        install_packages_env: The isolated install environment.
        monkeypatch: Pytest monkeypatch fixture.
    """
    env = install_packages_env
    monkeypatch.setattr(js_runtimes.constants, "IS_WINDOWS", False)
    env.root_lock.write_text("exact-spec bun lock from an earlier bun run")
    env.web_package_json.write_text('{"dependencies": {"react": "19.0.0"}}')
    root_npm_lock = env.root_lock.parent / constants.Node.LOCKFILE_PATH
    web_npm_lock = env.web_dir / constants.Node.LOCKFILE_PATH

    def run_npm(args, **kwargs):
        # npm rewrites exact versions to caret ranges.
        web_npm_lock.write_text('{"lockfileVersion": 3}')
        env.web_package_json.write_text('{"dependencies": {"react": "^19.0.0"}}')

    env.patch_pm(["npm"], run_npm)

    with chdir(env.tmp_path):
        env.install()
        implies_npm = js_runtimes._persisted_lockfile_implies_npm()

    assert root_npm_lock.exists()
    assert not env.root_lock.exists(), (
        "stale bun.lock was persisted beside package-lock.json"
    )
    assert not env.web_lock.exists()
    assert implies_npm is True


def test_bun_install_drops_stale_npm_lock_instead_of_persisting_both(
    install_packages_env: InstallPackagesEnv, monkeypatch
):
    """Switching to bun removes stale npm lockfiles.

    Args:
        install_packages_env: The isolated install environment.
        monkeypatch: Pytest monkeypatch fixture.
    """
    env = install_packages_env
    monkeypatch.setattr(js_runtimes.constants, "IS_WINDOWS", False)
    root_npm_lock = env.root_lock.parent / constants.Node.LOCKFILE_PATH
    web_npm_lock = env.web_dir / constants.Node.LOCKFILE_PATH
    root_npm_lock.write_text('{"lockfileVersion": 3}')
    env.web_package_json.write_text('{"dependencies": {"react": "^19.0.0"}}')

    def run_bun(args, **kwargs):
        env.web_lock.write_text("bun lock")
        env.web_package_json.write_text('{"dependencies": {"react": "19.0.0"}}')

    env.patch_pm(["bun"], run_bun)

    with chdir(env.tmp_path):
        env.install()
        implies_npm = js_runtimes._persisted_lockfile_implies_npm()

    assert env.root_lock.exists()
    assert not root_npm_lock.exists(), (
        "stale package-lock.json was persisted beside bun.lock"
    )
    assert not web_npm_lock.exists()
    assert implies_npm is False


@pytest.mark.parametrize("manager", ["bun", "npm"])
@pytest.mark.parametrize("root_content", [None, "committed"])
def test_read_only_install_reuses_generated_lockfiles(
    install_packages_env: InstallPackagesEnv, monkeypatch, manager, root_content
):
    """Reuse generated files until the root inputs or local output change."""
    env = install_packages_env
    monkeypatch.setenv(environment.REFLEX_PERSIST_LOCKFILES.name, "false")
    name = (
        constants.Bun.LOCKFILE_PATH
        if manager == "bun"
        else constants.Node.LOCKFILE_PATH
    )
    root = env.root_lock.parent / name
    web = env.web_dir / name
    if root_content:
        root.write_text(root_content)
        env.root_package_json.write_text('{"dependencies": {}}')
    inputs = []

    def run_manager(args, **kwargs):
        """Record the lock used for resolution and simulate an updated lock."""
        inputs.append((args[1], web.read_text() if web.exists() else None))
        web.write_text("generated")
        manifest = json.loads(env.web_package_json.read_text())
        manifest["dependencies"] = {"pkg": "1.0.0"}
        env.web_package_json.write_text(json.dumps(manifest))
        package = env.web_dir / "node_modules" / "pkg"
        package.mkdir(parents=True, exist_ok=True)
        (package / "package.json").touch()

    env.patch_pm([manager], run_manager)
    packages = {"pkg@1.0.0"}
    env.install(packages)
    assert inputs[0][1] == root_content
    inputs.clear()
    env.install(packages)
    assert inputs == []
    assert web.read_text() == "generated"
    assert (root.read_text() if root.exists() else None) == root_content

    root.write_text("updated")
    env.install(packages)
    assert inputs[0] == ("install", "updated")
    inputs.clear()
    env.install(packages)
    assert inputs == []

    web.unlink()
    env.install(packages)
    assert inputs[0] == ("install", "updated")
    inputs.clear()
    root.unlink()
    env.install(packages)
    assert inputs[0] == ("add", None)
    assert not root.exists()


def test_read_only_install_invalidates_on_manifest_and_dependency_changes(
    install_packages_env: InstallPackagesEnv, monkeypatch
):
    """Reinstall on changed inputs, missing modules, or a damaged local manifest."""
    env = install_packages_env
    monkeypatch.setenv(environment.REFLEX_PERSIST_LOCKFILES.name, "false")
    modules = env.web_dir / "node_modules"
    calls = _record_calls(env)
    packages = {"pkg@1.0.0"}
    env.root_package_json.write_text('{"dependencies": {}}')
    env.install(packages)
    calls.clear()

    env.root_package_json.write_text('{"dependencies": {"pkg": "1.0.0"}}')
    env.install(packages)
    assert len(calls) == 1
    calls.clear()
    env.web_package_json.write_text("{}")
    env.install(packages)
    assert len(calls) == 1
    calls.clear()
    modules.rmdir()
    env.install(packages)
    assert len(calls) == 1
    modules.mkdir()
    calls.clear()
    env.install({"pkg@2.0.0"})
    assert len(calls) == 1

    calls.clear()
    monkeypatch.delenv(environment.REFLEX_PERSIST_LOCKFILES.name)
    env.install({"pkg@2.0.0"})
    assert len(calls) == 1


@pytest.mark.parametrize("persist", ["true", "false"])
@pytest.mark.parametrize("missing", ["react-router/package.json", ".bin/react-router"])
def test_install_repairs_incomplete_modules(
    install_packages_env, monkeypatch, persist, missing
):
    """An existing node_modules directory can be missing a package or CLI."""
    env = install_packages_env
    monkeypatch.setenv(environment.REFLEX_PERSIST_LOCKFILES.name, persist)
    modules = env.web_dir / "node_modules"
    env.root_package_json.write_text(
        json.dumps({
            "dependencies": {"react-router": "1"},
            "devDependencies": {"@react-router/dev": "1"},
        })
    )
    monkeypatch.setattr(
        constants.PackageJson, "DEV_DEPENDENCIES", {"@react-router/dev": "1"}
    )
    calls = _record_calls(env)
    for name in (
        "react-router/package.json",
        "@react-router/dev/package.json",
        ".bin/react-router",
    ):
        path = modules / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    packages = {"react-router@1"}
    env.install(packages)
    calls.clear()
    env.install(packages)
    assert calls == []
    (modules / missing).unlink()
    env.install(packages)
    assert [args[1] for args in calls] == ["add", "add"]


@pytest.mark.parametrize("persist", ["true", "false"])
def test_failed_install_discards_previous_cache(
    install_packages_env, monkeypatch, persist
):
    """An interrupted install must invalidate the old result across mode changes."""
    env = install_packages_env
    env.root_package_json.write_text("{}")
    monkeypatch.setenv(environment.REFLEX_PERSIST_LOCKFILES.name, "false")
    _record_calls(env)
    env.install({"pkg@1"})

    def fail(*args, **kwargs):
        msg = "interrupted"
        raise RuntimeError(msg)

    monkeypatch.setenv(environment.REFLEX_PERSIST_LOCKFILES.name, persist)
    env.patch_pm(["bun"], fail)
    with pytest.raises(RuntimeError, match=r"^interrupted$"):
        env.install({"pkg@2"})
    monkeypatch.setenv(environment.REFLEX_PERSIST_LOCKFILES.name, "false")
    calls = _record_calls(env)
    env.install({"pkg@1"})
    assert len(calls) == 1


@pytest.mark.parametrize("content", [None, "{invalid", '{"dependencies": {}}'])
def test_install_restores_scripts_without_root_manifest(
    install_packages_env, monkeypatch, content
):
    """Recover the framework scripts even without a persisted package.json."""
    env = install_packages_env
    monkeypatch.setenv(environment.REFLEX_PERSIST_LOCKFILES.name, "false")
    if content is not None:
        env.web_package_json.write_text(content)
    _record_calls(env)
    env.install()
    assert json.loads(env.web_package_json.read_text())["scripts"] == {
        "dev": constants.PackageJson.Commands.DEV,
        "export": constants.PackageJson.Commands.EXPORT,
    }
    assert not env.root_package_json.exists()


@pytest.mark.parametrize("command", ["dev", "export"])
def test_install_repairs_stale_scripts(install_packages_env, monkeypatch, command):
    """Repair stale commands on a warm cache and preserve unrelated scripts."""
    env = install_packages_env
    monkeypatch.setenv(environment.REFLEX_PERSIST_LOCKFILES.name, "false")
    env.web_package_json.write_text('{"scripts": {"lint": "eslint ."}}')
    calls = _record_calls(env)
    env.install({"pkg@1"})
    manifest = json.loads(env.web_package_json.read_text())
    manifest["scripts"][command] = "obsolete"
    env.web_package_json.write_text(json.dumps(manifest))
    calls.clear()
    env.install({"pkg@1"})
    assert json.loads(env.web_package_json.read_text())["scripts"] == {
        "dev": constants.PackageJson.Commands.DEV,
        "export": constants.PackageJson.Commands.EXPORT,
        "lint": "eslint .",
    }
    assert calls == []
    assert not env.root_package_json.exists()


@pytest.mark.parametrize("persist", ["true", "false"])
@pytest.mark.parametrize("with_root", [True, False])
def test_install_recovers_invalid_local_dependencies(
    install_packages_env, monkeypatch, persist, with_root
):
    """Restore damaged generated metadata with or without root pins."""
    env = install_packages_env
    monkeypatch.setenv(environment.REFLEX_PERSIST_LOCKFILES.name, persist)
    if with_root:
        env.root_package_json.write_text('{"description":"keep me"}')
    _record_calls(env)
    env.install()
    original = json.loads(env.web_package_json.read_text())
    env.web_package_json.write_text(json.dumps({**original, "dependencies": True}))
    env.install()
    assert json.loads(env.web_package_json.read_text()) == original


def test_install_recovers_truncated_cache(install_packages_env, monkeypatch):
    """An incomplete install cache triggers one fresh install."""
    env = install_packages_env
    monkeypatch.setenv(environment.REFLEX_PERSIST_LOCKFILES.name, "false")
    calls = _record_calls(env)
    env.install({"pkg@1"})
    cache = js_runtimes._frontend_packages_cache_path()
    cache.write_bytes(cache.read_bytes()[:8])
    calls.clear()
    env.install({"pkg@1"})
    env.install({"pkg@1"})
    assert len(calls) == 1


def test_read_only_cache_ignores_manifest_formatting(install_packages_env, monkeypatch):
    """Whitespace and key order in either manifest do not change resolution."""
    env = install_packages_env
    monkeypatch.setenv(environment.REFLEX_PERSIST_LOCKFILES.name, "false")
    env.root_package_json.write_text('{"name":"reflex","dependencies":{}}')
    calls = _record_calls(env)
    env.install({"pkg@1"})
    calls.clear()
    for path in (env.root_package_json, env.web_package_json):
        path.write_text(json.dumps(json.loads(path.read_text()), sort_keys=True))
        env.install({"pkg@1"})
        assert calls == []


def test_install_leaves_root_lockfiles_alone_when_not_persisting(
    install_packages_env: InstallPackagesEnv, monkeypatch
):
    """An install does not write or prune reflex.lock/ when persistence is off.

    Args:
        install_packages_env: The isolated install environment.
        monkeypatch: Pytest monkeypatch fixture.
    """
    env = install_packages_env
    monkeypatch.setattr(js_runtimes.constants, "IS_WINDOWS", False)
    monkeypatch.setenv(environment.REFLEX_PERSIST_LOCKFILES.name, "false")
    env.root_lock.write_text("committed bun lock")
    env.root_package_json.write_text('{"dependencies": {"react": "19.0.0"}}')
    root_npm_lock = env.root_lock.parent / constants.Node.LOCKFILE_PATH
    root_npm_lock.write_text('{"lockfileVersion": 3}')
    root_files = {path: path.read_bytes() for path in env.root_lock.parent.iterdir()}

    def run_bun(args, **kwargs):
        env.web_lock.write_text("pruned bun lock")
        env.web_package_json.write_text('{"dependencies": {}}')

    env.patch_pm(["bun"], run_bun)

    with chdir(env.tmp_path):
        env.install()

    assert env.web_lock.read_text() == "pruned bun lock"
    assert {
        path: path.read_bytes() for path in env.root_lock.parent.iterdir()
    } == root_files


def test_install_keeps_the_running_managers_lockfile_untouched(
    install_packages_env: InstallPackagesEnv, monkeypatch
):
    """Preserve the active manager's lockfile unchanged.

    Args:
        install_packages_env: The isolated install environment.
        monkeypatch: Pytest monkeypatch fixture.
    """
    env = install_packages_env
    monkeypatch.setattr(js_runtimes.constants, "IS_WINDOWS", False)
    env.root_lock.write_text("bun lock")
    env.web_package_json.write_text("{}")

    def run_bun(args, **kwargs):
        env.web_lock.write_text("bun lock")

    env.patch_pm(["bun"], run_bun)

    with chdir(env.tmp_path):
        env.install()

    assert env.root_lock.read_text() == "bun lock"
    assert env.web_lock.read_text() == "bun lock"


def test_install_drops_nothing_for_a_custom_named_bun_binary(
    install_packages_env: InstallPackagesEnv, monkeypatch
):
    """Custom bun executable names leave both lockfiles intact.

    Args:
        install_packages_env: The isolated install environment.
        monkeypatch: Pytest monkeypatch fixture.
    """
    env = install_packages_env
    monkeypatch.setattr(js_runtimes.constants, "IS_WINDOWS", False)
    root_npm_lock = env.root_lock.parent / constants.Node.LOCKFILE_PATH
    root_npm_lock.write_text('{"lockfileVersion": 3}')
    env.web_package_json.write_text("{}")

    def run_custom_bun(args, **kwargs):
        env.web_lock.write_text("fresh bun lock")

    env.patch_pm(["/opt/tools/bun-1.3"], run_custom_bun)

    with chdir(env.tmp_path):
        env.install()

    assert env.root_lock.read_text() == "fresh bun lock"
    assert env.web_lock.read_text() == "fresh bun lock"
    assert root_npm_lock.exists()


@pytest.mark.usefixtures("install_packages_env")
def test_run_initial_install_frozen_lockfile_error_helpful_message(monkeypatch, caplog):
    """A frozen-lockfile mismatch surfaces a markup-free 'delete reflex.lock' hint."""

    class _FakeProcess:
        returncode = 1

    monkeypatch.setattr(
        js_runtimes.processes,
        "new_process",
        lambda *args, **kwargs: _FakeProcess(),
    )
    monkeypatch.setattr(
        js_runtimes.processes,
        "show_status",
        lambda message, process, suppress_errors=False: [
            "error: lockfile had changes, but lockfile is frozen\n",
        ],
    )

    with pytest.raises(SystemExit):
        js_runtimes._run_initial_install("bun", env={}, frozen_lockfile=True)

    message = (
        "The persisted lockfile is out of sync with the recovered package.json. "
        f"Delete the {Path.cwd() / constants.Bun.ROOT_LOCKFILE_DIR} directory "
        "and rerun so Reflex regenerates it from scratch."
    )
    # Plain text: a backend outside the reflex CLI has no handler to render markup.
    assert [
        (record.getMessage(), getattr(record, "rich", False))
        for record in caplog.records
    ] == [(message, False)]


@pytest.mark.usefixtures("install_packages_env")
def test_run_initial_install_other_error_replays_logs(monkeypatch, caplog):
    """Non-frozen-lockfile failures replay the captured logs."""

    class _FakeProcess:
        returncode = 1

    monkeypatch.setattr(
        js_runtimes.processes,
        "new_process",
        lambda *args, **kwargs: _FakeProcess(),
    )
    monkeypatch.setattr(
        js_runtimes.processes,
        "show_status",
        lambda message, process, suppress_errors=False: [
            "error: network unreachable\n",
        ],
    )

    with pytest.raises(SystemExit):
        js_runtimes._run_initial_install("bun", env={}, frozen_lockfile=True)

    assert "network unreachable" in caplog.text


def test_extract_package_name():
    assert js_runtimes._extract_package_name("react") == "react"
    assert js_runtimes._extract_package_name("react@1.2.3") == "react"
    assert js_runtimes._extract_package_name("@scope/pkg") == "@scope/pkg"
    assert js_runtimes._extract_package_name("@scope/pkg@1.2.3") == "@scope/pkg"


def test_cached_procedure(tmp_path: Path):
    call_count = 0

    temp_file = tmp_path / "no_args_cache"

    @cached_procedure(cache_file_path=lambda: temp_file, payload_fn=lambda: "constant")
    def _function_with_no_args():
        nonlocal call_count
        call_count += 1

    _function_with_no_args()
    assert call_count == 1
    _function_with_no_args()
    assert call_count == 1

    call_count = 0

    another_temp_file = tmp_path / "some_args_cache"

    @cached_procedure(
        cache_file_path=lambda: another_temp_file,
        payload_fn=lambda *args, **kwargs: f"{repr(args), repr(kwargs)}",
    )
    def _function_with_some_args(*args, **kwargs):
        nonlocal call_count
        call_count += 1

    _function_with_some_args(1, y=2)
    assert call_count == 1
    _function_with_some_args(1, y=2)
    assert call_count == 1
    _function_with_some_args(100, y=300)
    assert call_count == 2
    _function_with_some_args(100, y=300)
    assert call_count == 2

    call_count = 0

    @cached_procedure(
        cache_file_path=lambda: tmp_path / f"fresh_{uuid.uuid4().hex}",
        payload_fn=lambda: "constant",
    )
    def _function_with_no_args_fn():
        nonlocal call_count
        call_count += 1

    _function_with_no_args_fn()
    assert call_count == 1
    _function_with_no_args_fn()
    assert call_count == 2


@pytest.fixture
def temp_directory():
    temp_dir = tempfile.mkdtemp()
    yield Path(temp_dir)
    shutil.rmtree(temp_dir)


@pytest.mark.parametrize(
    ("config_code", "expected"),
    [
        ("rx.Config(app_name='old_name')", 'rx.Config(app_name="new_name")'),
        ('rx.Config(app_name="old_name")', 'rx.Config(app_name="new_name")'),
        ("rx.Config('old_name')", 'rx.Config("new_name")'),
        ('rx.Config("old_name")', 'rx.Config("new_name")'),
    ],
)
def test_rename_imports_and_app_name(temp_directory, config_code, expected):
    file_path = temp_directory / "rxconfig.py"
    content = f"""
config = {config_code}
"""
    file_path.write_text(content)

    rename_imports_and_app_name(file_path, "old_name", "new_name")

    updated_content = file_path.read_text()
    expected_content = f"""
config = {expected}
"""
    assert updated_content == expected_content


def test_regex_edge_cases(temp_directory):
    file_path = temp_directory / "example.py"
    content = """
from old_name.module import something
import old_name
from old_name import something_else as alias
from old_name
"""
    file_path.write_text(content)

    rename_imports_and_app_name(file_path, "old_name", "new_name")

    updated_content = file_path.read_text()
    expected_content = """
from new_name.module import something
import new_name
from new_name import something_else as alias
from new_name
"""
    assert updated_content == expected_content


def test_rename_imports_and_app_name_preserves_utf8(
    temp_directory, monkeypatch: pytest.MonkeyPatch
):
    """UTF-8 source is preserved even when the platform default encoding is not UTF-8.

    Simulates a Western Windows locale (cp1252) where ``Path.read_text`` /
    ``write_text`` without an explicit ``encoding`` would mis-decode UTF-8 source,
    silently corrupting or aborting on non-ASCII characters (curly quotes, accents).

    Args:
        temp_directory: A temporary directory fixture.
        monkeypatch: The pytest monkeypatch fixture.
    """
    original_open = Path.open

    def open_file(
        self, mode="r", buffering=-1, encoding=None, errors=None, newline=None
    ):
        return original_open(
            self,
            mode=mode,
            buffering=buffering,
            encoding=(encoding if encoding is not None or "b" in mode else "cp1252"),
            errors=errors,
            newline=newline,
        )

    monkeypatch.setattr(Path, "open", open_file)

    source = "import old_name  # \u201cquoted\u201d caf\u00e9 na\u00efve r\u00e9sum\u00e9\n"  # codespell:ignore
    file_path = temp_directory / "example.py"
    file_path.write_bytes(source.encode("utf-8"))

    rename_imports_and_app_name(file_path, "old_name", "new_name")

    expected = "import new_name  # \u201cquoted\u201d caf\u00e9 na\u00efve r\u00e9sum\u00e9\n"  # codespell:ignore
    assert file_path.read_bytes() == expected.encode("utf-8")


def test_rename_imports_and_app_name_preserves_declared_encoding(temp_directory):
    """Python source encoding cookies are honored during rename.

    Args:
        temp_directory: A temporary directory fixture.
    """
    source = (
        "# -*- coding: cp1252 -*-\nimport old_name  # caf\u00e9\n"  # codespell:ignore
    )
    file_path = temp_directory / "example.py"
    file_path.write_bytes(source.encode("cp1252"))

    rename_imports_and_app_name(file_path, "old_name", "new_name")

    expected = (
        "# -*- coding: cp1252 -*-\nimport new_name  # caf\u00e9\n"  # codespell:ignore
    )
    assert file_path.read_bytes() == expected.encode("cp1252")


@pytest.mark.parametrize("line_ending", ["\n", "\r\n"])
def test_rename_imports_and_app_name_preserves_line_endings(
    temp_directory, line_ending
):
    """Source line endings are preserved during rename.

    Args:
        temp_directory: A temporary directory fixture.
        line_ending: The line ending used in the source file.
    """
    source = line_ending.join(("import old_name", "# comment", ""))
    file_path = temp_directory / "example.py"
    file_path.write_bytes(source.encode())

    rename_imports_and_app_name(file_path, "old_name", "new_name")

    expected = line_ending.join(("import new_name", "# comment", ""))
    assert file_path.read_bytes() == expected.encode()


@pytest.mark.parametrize(
    ("main_module", "package", "source", "expected"),
    [
        (
            ("foo", "foo"),
            ("foo",),
            "from .foo.state import S\nfrom foo.foo.state import T\nfrom .foo_state import U\nfrom .foo import *\n",
            "from .bar.state import S\nfrom bar.bar.state import T\nfrom .foo_state import U\nfrom .bar import *\n",
        ),
        (
            ("foo", "foo"),
            ("foo", "sub", "deep"),
            "from ...foo import app\nfrom ..foo import other\n",
            "from ...bar import app\nfrom ..foo import other\n",
        ),
        (
            ("foo", "foo"),
            (),
            "from foo import helper, foo\nfrom other import helper, foo\nimport os, foo.foo\n",
            "from bar import helper, bar as foo\nfrom other import helper, foo\nimport os, bar.bar\n",
        ),
        (
            ("foo", "foo"),
            ("foo",),
            "from . import (\n    helper,\n    foo as main,  # the app\n)\n",
            "from . import (\n    helper,\n    bar as main,  # the app\n)\n",
        ),
        (
            ("foo", "pkg", "foo"),
            ("foo",),
            "from .pkg.foo import app\nfrom .pkg import helper, foo\nfrom .pkg.other import x\n",
            "from .pkg.bar import app\nfrom .pkg import helper, bar as foo\nfrom .pkg.other import x\n",
        ),
        (
            ("foo", "pkg", "foo"),
            ("tests",),
            "from foo.pkg import helper, foo\nfrom foo.pkg.foo import app\n",
            "from bar.pkg import helper, bar as foo\nfrom bar.pkg.bar import app\n",
        ),
        (
            ("foo", "foo"),
            ("foo",),
            "from foo.foo \\\n    import app\nfrom . import helper, \\\r\n    foo \\\n    as main\nimport os, \\\n    foo.foo\n",
            "from bar.bar \\\n    import app\nfrom . import helper, \\\r\n    bar \\\n    as main\nimport os, \\\n    bar.bar\n",
        ),
        (
            ("foo", "foo"),
            ("foo",),
            "from . import (  # pages (and state)\n    helper,\n    foo,\n)\n",
            "from . import (  # pages (and state)\n    helper,\n    bar as foo,\n)\n",
        ),
        (
            ("foo", "foo"),
            ("foo",),
            "from . import (\n    foo  # the app\n    as  # renamed\n    main,\n    foo  # again\n    ,\n)\n",
            "from . import (\n    bar  # the app\n    as  # renamed\n    main,\n    bar as foo  # again\n    ,\n)\n",
        ),
        (
            ("foo", "foo"),
            ("foo",),
            "from .foo import(app)\nfrom.foo import other\nfrom .import foo\nfrom . import(foo)\nfrom .foo import*\n",
            "from .bar import(app)\nfrom.bar import other\nfrom .import bar as foo\nfrom . import(bar as foo)\nfrom .bar import*\n",
        ),
        (
            ("foo", "foo"),
            ("foo",),
            "from .pages import foo\nfrom .foo import foo\nfrom..os import helper, foo\nfrom . import foo\nimport foo\n",
            "from .pages import foo\nfrom .bar import foo\nfrom..os import helper, foo\nfrom . import bar as foo\nimport bar\n",
        ),
        (
            ("foo", "foo"),
            ("foo",),
            '# import (foo.foo)\nrx.text("import (foo)")\n',
            '# import (foo.foo)\nrx.text("import (foo)")\n',
        ),
        (
            ("foo", "foo"),
            ("foo",),
            'A = "from .foo import x"\nB = f"import os, foo.foo{x}"\nC = """\nfrom . import foo\n"""\ns = "é"; from .foo import State\n',
            'A = "from .foo import x"\nB = f"import os, foo.foo{x}"\nC = """\nfrom . import foo\n"""\ns = "é"; from .bar import State\n',
        ),
        (
            ("foo", "foo"),
            ("foo",),
            "from .foo import State\ndef (\n",
            "from .foo import State\ndef (\n",
        ),
        (
            ("foo", "foo"),
            ("foo",),
            "import foo . foo\nfrom foo . foo import app\nfrom . foo import app\n",
            "import foo . foo\nfrom bar . foo import app\nfrom . bar import app\n",
        ),
    ],
)
def test_rename_imports_of_the_app_module(
    temp_directory, main_module, package, source, expected
):
    """Imports of the app module and its submodules follow its rename from any package."""
    file_path = temp_directory / "example.py"
    file_path.write_bytes(source.encode())

    rename_imports_and_app_name(
        file_path, "foo", "bar", package=package, main_module=main_module
    )

    assert file_path.read_bytes() == expected.encode()


def test_rename_imports_in_markdown_code_blocks(temp_directory):
    """The Python samples in a Markdown file follow the app module's rename."""
    file_path = temp_directory / "README.md"
    file_path.write_text(
        "# foo\n\n```python\nfrom foo.foo import app\nimport foo\n```\n\n"
        '```python\nrx.text("from .foo import State")\n```\n'
    )

    rename_imports_and_app_name(
        file_path, "foo", "bar", package=(), main_module=("foo", "foo")
    )

    assert file_path.read_text() == (
        "# foo\n\n```python\nfrom bar.bar import app\nimport bar\n```\n\n"
        '```python\nrx.text("from .foo import State")\n```\n'
    )


def test_rename_app_module_import_in_config(temp_directory):
    """A custom app_module_import in rxconfig.py follows the app module's rename."""
    file_path = temp_directory / "rxconfig.py"
    file_path.write_text(
        'config = rx.Config(app_name="foo", app_module_import="foo.pkg.foo")\n'
    )

    rename_imports_and_app_name(
        file_path, "foo", "bar", main_module=("foo", "pkg", "foo")
    )

    assert file_path.read_text() == (
        'config = rx.Config(app_name="bar", app_module_import="bar.pkg.bar")\n'
    )


def test_process_directory_renames_imports_in_a_linked_file(
    temp_directory, windows_platform: bool
):
    """A file linked from outside the app gets its imports of the app module renamed.

    Args:
        temp_directory: The directory to create the app in.
        windows_platform: Whether symlinks require Windows privileges.
    """
    if windows_platform:
        pytest.skip("Symlinks require additional privileges on Windows")
    app_dir = temp_directory / "app"
    app_dir.mkdir()
    outside = temp_directory / "outside.py"
    outside.write_text("from foo.foo import app\n")
    (app_dir / "linked.py").symlink_to(outside)

    process_directory(app_dir, "foo", "bar", main_module=("foo", "foo"))

    assert outside.read_text() == "from bar.bar import app\n"


def test_cli_rename_command(temp_directory, monkeypatch):
    # The ``cli`` group callback enables managed logging for the process;
    # snapshot the marker so it does not leak into the rest of the session.
    monkeypatch.delenv(log._MANAGED_ENV_VAR, raising=False)
    foo_dir = temp_directory / "foo"
    foo_dir.mkdir()
    (foo_dir / "__init__").touch()
    (foo_dir / ".web").mkdir()
    (foo_dir / "assets").mkdir()
    (foo_dir / "foo").mkdir()
    (foo_dir / "foo" / "__init__.py").touch()
    (foo_dir / "rxconfig.py").touch()
    (foo_dir / "rxconfig.py").write_text(
        """
import reflex as rx

config = rx.Config(
    app_name="foo",
)
"""
    )
    (foo_dir / "foo" / "components").mkdir()
    (foo_dir / "foo" / "components" / "__init__.py").touch()
    (foo_dir / "foo" / "components" / "base.py").touch()
    (foo_dir / "foo" / "components" / "views.py").touch()
    (foo_dir / "foo" / "components" / "base.py").write_text(
        """
import reflex as rx
from foo.components import views
from foo.components.views import *
from .base import *

def random_component():
    return rx.fragment()
"""
    )
    (foo_dir / "foo" / "components" / "views.py").write_text(
        """
from ..foo import State
from ..foo_utils import helper
"""
    )
    (foo_dir / "foo" / "pages.py").write_text(
        """
from . import foo
from .foo import State
from foo.foo import app
import foo.foo as main
"""
    )
    (foo_dir / "tests").mkdir()
    (foo_dir / "tests" / "test_app.py").write_text(
        """
from foo.foo import app
from foo import foo
"""
    )
    (foo_dir / "foo" / "foo.py").touch()
    (foo_dir / "foo" / "foo.py").write_text(
        """
import reflex as rx
import foo.components.base
from foo.components.base import random_component

class State(rx.State):
  pass


def index():
   return rx.text("Hello, World!")

app = rx.App()
app.add_page(index)
"""
    )

    try:
        with chdir(temp_directory / "foo"):
            result = runner.invoke(cli, ["rename", "bar"])
    finally:
        log._reset()

    assert result.exit_code == 0, result.output
    assert (foo_dir / "rxconfig.py").read_text() == (
        """
import reflex as rx

config = rx.Config(
    app_name="bar",
)
"""
    )
    assert (foo_dir / "bar").exists()
    assert not (foo_dir / "foo").exists()
    assert (foo_dir / "bar" / "components" / "base.py").read_text() == (
        """
import reflex as rx
from bar.components import views
from bar.components.views import *
from .base import *

def random_component():
    return rx.fragment()
"""
    )
    assert (foo_dir / "bar" / "components" / "views.py").read_text() == (
        """
from ..bar import State
from ..foo_utils import helper
"""
    )
    assert (foo_dir / "bar" / "pages.py").read_text() == (
        """
from . import bar as foo
from .bar import State
from bar.bar import app
import bar.bar as main
"""
    )
    assert (foo_dir / "tests" / "test_app.py").read_text() == (
        """
from bar.bar import app
from bar import bar as foo
"""
    )
    assert (foo_dir / "bar" / "bar.py").exists()
    assert not (foo_dir / "bar" / "foo.py").exists()
    assert (foo_dir / "bar" / "bar.py").read_text() == (
        """
import reflex as rx
import bar.components.base
from bar.components.base import random_component

class State(rx.State):
  pass


def index():
   return rx.text("Hello, World!")

app = rx.App()
app.add_page(index)
"""
    )


def test_has_uuid_distinct_id_semantics_absent(
    tmp_path, monkeypatch: pytest.MonkeyPatch
):
    """No marker file means the install has not adopted UUID semantics."""
    monkeypatch.setenv("REFLEX_DIR", str(tmp_path))
    assert prerequisites.has_uuid_distinct_id_semantics() is False


def test_mark_uuid_distinct_id_semantics_writes_marker(
    tmp_path, monkeypatch: pytest.MonkeyPatch
):
    """Marking creates the per-install marker file with the semantics version."""
    monkeypatch.setenv("REFLEX_DIR", str(tmp_path))

    prerequisites.mark_uuid_distinct_id_semantics()

    assert prerequisites.has_uuid_distinct_id_semantics() is True
    marker = tmp_path / "installation_id_semantics"
    assert marker.read_text() == prerequisites._DISTINCT_ID_SEMANTICS_VERSION


def test_ensure_installation_id_marks_new_install(
    tmp_path, monkeypatch: pytest.MonkeyPatch
):
    """A brand-new installation id is generated and marked UUID-native."""
    monkeypatch.setenv("REFLEX_DIR", str(tmp_path))
    assert prerequisites.has_uuid_distinct_id_semantics() is False

    install_id = prerequisites.ensure_reflex_installation_id()

    assert install_id is not None
    # The id is a uuid4 persisted as its integer form.
    assert uuid.UUID(int=install_id).version == 4
    assert prerequisites.has_uuid_distinct_id_semantics() is True


def test_ensure_installation_id_keeps_legacy_install_unmarked(
    tmp_path, monkeypatch: pytest.MonkeyPatch
):
    """An existing legacy id is read and left unmarked, so telemetry will alias it."""
    monkeypatch.setenv("REFLEX_DIR", str(tmp_path))
    (tmp_path / "installation_id").write_text("12345")

    install_id = prerequisites.ensure_reflex_installation_id()

    assert install_id == 12345
    assert prerequisites.has_uuid_distinct_id_semantics() is False


@pytest.fixture
def redis_url(monkeypatch: pytest.MonkeyPatch) -> str:
    """Point get_redis at a redis url without a running server.

    Args:
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        The redis url.
    """
    url = "redis://localhost:6379"
    monkeypatch.setattr(prerequisites, "parse_redis_url", lambda: url)
    monkeypatch.delenv("REFLEX_REDIS_MAX_CONNECTIONS", raising=False)
    monkeypatch.delenv("REFLEX_REDIS_POOL_TIMEOUT", raising=False)
    return url


@dataclass
class _FakeRedis:
    """A redis server that answers +OK and fails SET commands with queued faults.

    A fault is an error reply, or None to close the connection unanswered.
    An auth_error, if set, is the reply to every AUTH and HELLO command.
    """

    faults: list[bytes | None]
    port: int = 0
    auth_error: bytes | None = None
    connections: int = 0
    sets: int = 0

    async def serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """Answer the commands of one client connection.

        Args:
            reader: The connection's reader.
            writer: The connection's writer.
        """
        self.connections += 1
        try:
            while header := await reader.readline():
                args = []
                for _ in range(int(header[1:])):
                    length = int((await reader.readline())[1:])
                    args.append((await reader.readexactly(length + 2))[:-2])
                reply = b"+OK\r\n"
                if self.auth_error and args[0].upper() in (b"AUTH", b"HELLO"):
                    reply = self.auth_error
                elif args[0].upper() == b"HELLO":
                    # redis-py 8 opens each connection with HELLO 3.
                    reply = b"%1\r\n+proto\r\n:3\r\n"
                elif args[0].upper() == b"SET":
                    self.sets += 1
                    if self.faults:
                        reply = self.faults.pop(0)
                        if reply is None:
                            return
                writer.write(reply)
                await writer.drain()
        finally:
            writer.close()


@pytest.fixture
async def fake_redis(monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[_FakeRedis]:
    """Point get_redis and get_redis_sync at a fake redis server.

    The clients a test builds must be closed before it ends.

    Args:
        monkeypatch: Pytest monkeypatch fixture.

    Yields:
        The fake server.
    """
    fake = _FakeRedis(faults=[])
    server = await asyncio.start_server(fake.serve, "127.0.0.1", 0)
    fake.port = port = server.sockets[0].getsockname()[1]
    monkeypatch.setattr(
        prerequisites, "parse_redis_url", lambda: f"redis://127.0.0.1:{port}"
    )
    monkeypatch.delenv("REFLEX_REDIS_MAX_CONNECTIONS", raising=False)
    monkeypatch.delenv("REFLEX_REDIS_POOL_TIMEOUT", raising=False)
    async with server:
        yield fake


_FAILOVER_FAULTS = {
    "connection-closed": None,
    "loading": b"-LOADING Redis is loading the dataset in memory\r\n",
    "readonly": b"-READONLY You can't write against a read only replica.\r\n",
}


def test_redis_clients_have_no_socket_timeout(
    redis_url: str, monkeypatch: pytest.MonkeyPatch
):
    """Every client is built without a socket timeout, which loses cancels on 3.11 (#7026)."""
    default = prerequisites.get_redis()
    monkeypatch.setenv("REFLEX_REDIS_MAX_CONNECTIONS", "3")
    capped = prerequisites.get_redis()
    for client in (default, capped, prerequisites.get_redis_sync()):
        assert isinstance(client, (Redis, RedisSync))
        assert client.connection_pool.connection_kwargs["socket_timeout"] is None


@pytest.mark.parametrize(
    "get_client",
    [prerequisites.get_redis, prerequisites.get_redis_sync],
    ids=["async", "sync"],
)
def test_redis_clients_pin_driver_version(
    redis_url: str, monkeypatch: pytest.MonkeyPatch, get_client: Callable
):
    """Creating a redis connection must not look the library version up.

    redis-py 7.2 to 8.1 resolve their version through importlib.metadata for
    every new connection unless it is passed in, which scans sys.path on the
    event loop.

    Args:
        redis_url: The redis url fixture.
        monkeypatch: The pytest monkeypatch fixture.
        get_client: The function that builds the redis client.
    """
    import redis

    def _lookup():
        pytest.fail("redis-py resolved its version while creating a connection")

    monkeypatch.setattr("redis.utils.get_lib_version", _lookup)

    client = get_client()
    assert client is not None
    connection = client.connection_pool.make_connection()
    driver_info = getattr(connection, "driver_info", None)
    lib_version = (
        driver_info.lib_version if driver_info is not None else connection.lib_version  # pyright: ignore[reportAttributeAccessIssue]
    )
    assert lib_version == redis.__version__


def test_redis_driver_version_is_not_pinned_without_driver_info(
    monkeypatch: pytest.MonkeyPatch,
):
    """redis-py before 7.2 has no driver_info module, and needs no pin.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
    """
    import_module = importlib.import_module

    def without_driver_info(name: str, package: str | None = None):
        if name == "redis.driver_info":
            raise ModuleNotFoundError(name=name)
        return import_module(name, package)

    monkeypatch.setattr(importlib, "import_module", without_driver_info)

    assert prerequisites._redis_driver_kwargs() == {}


@pytest.mark.parametrize(
    "error_name",
    ["ConnectionError", "BusyLoadingError", "ReadOnlyError", "TimeoutError"],
)
async def test_redis_client_retries_failover_errors(
    redis_url: str, monkeypatch: pytest.MonkeyPatch, error_name: str
):
    """Errors of a failover or a restarting server are retried with a backoff."""
    import redis.asyncio.retry
    from redis import exceptions

    sleep = mock.AsyncMock()
    monkeypatch.setattr(redis.asyncio.retry, "sleep", sleep)
    monkeypatch.setattr("redis.backoff.random.uniform", lambda *_: 0)
    client = prerequisites.get_redis()
    assert isinstance(client, Redis)
    retry = client.connection_pool.connection_kwargs["retry"]
    error = getattr(exceptions, error_name)
    command = mock.AsyncMock(side_effect=[error, error, error, "OK"])

    assert await retry.call_with_retry(command, mock.AsyncMock()) == "OK"
    assert command.await_count == 4
    delays = [call.args[0] for call in sleep.await_args_list]
    assert delays == [0.1, 0.2, 0.4]


@pytest.mark.parametrize(
    "fault", _FAILOVER_FAULTS.values(), ids=_FAILOVER_FAULTS.keys()
)
async def test_redis_client_command_reconnects_through_a_failover(
    fake_redis: _FakeRedis, monkeypatch: pytest.MonkeyPatch, fault: bytes | None
):
    """A command that hits a failover reconnects after a backoff and succeeds."""
    import redis.asyncio.retry

    sleep = mock.AsyncMock()
    monkeypatch.setattr(redis.asyncio.retry, "sleep", sleep)
    fake_redis.faults = [fault] * 5
    client = prerequisites.get_redis()
    assert client is not None
    try:
        assert await client.set("key", "value")
    finally:
        await client.aclose()

    assert fake_redis.sets == 6
    assert fake_redis.connections == 6
    assert sleep.await_count == 5


@pytest.mark.parametrize(
    "fault", _FAILOVER_FAULTS.values(), ids=_FAILOVER_FAULTS.keys()
)
async def test_redis_sync_client_command_reconnects_through_a_failover(
    fake_redis: _FakeRedis, monkeypatch: pytest.MonkeyPatch, fault: bytes | None
):
    """The sync client rides out a failover the same way."""
    import redis.retry

    sleep = mock.Mock()
    monkeypatch.setattr(redis.retry, "sleep", sleep)
    fake_redis.faults = [fault] * 5
    client = prerequisites.get_redis_sync()
    assert client is not None
    try:
        assert await asyncio.to_thread(client.set, "key", "value")
    finally:
        client.close()

    assert fake_redis.sets == 6
    assert fake_redis.connections == 6
    assert sleep.call_count == 5


async def test_redis_clients_raise_other_errors_at_once(fake_redis: _FakeRedis):
    """A deterministic error such as a ResponseError is raised without a retry."""
    from redis.exceptions import ResponseError

    fake_redis.faults = [b"-ERR unknown command 'SET'\r\n"] * 2
    client = prerequisites.get_redis()
    sync_client = prerequisites.get_redis_sync()
    assert client is not None
    assert sync_client is not None
    try:
        with pytest.raises(ResponseError):
            await client.set("key", "value")
        with pytest.raises(ResponseError):
            await asyncio.to_thread(sync_client.set, "key", "value")
    finally:
        await client.aclose()
        sync_client.close()

    assert fake_redis.sets == 2
    assert fake_redis.connections == 2


async def test_redis_clients_raise_authentication_errors_at_once(
    fake_redis: _FakeRedis, monkeypatch: pytest.MonkeyPatch
):
    """A wrong password is raised on the first connection instead of retried."""
    from redis.exceptions import AuthenticationError

    fake_redis.auth_error = b"-WRONGPASS invalid username-password pair\r\n"
    monkeypatch.setattr(
        prerequisites,
        "parse_redis_url",
        lambda: f"redis://:wrong@127.0.0.1:{fake_redis.port}",
    )
    client = prerequisites.get_redis()
    sync_client = prerequisites.get_redis_sync()
    assert client is not None
    assert sync_client is not None
    try:
        with pytest.raises(AuthenticationError) as excinfo:
            await client.set("key", "value")
        assert str(excinfo.value) == "invalid username-password pair"
        assert fake_redis.connections == 1
        with pytest.raises(AuthenticationError) as excinfo:
            await asyncio.to_thread(sync_client.set, "key", "value")
        assert str(excinfo.value) == "invalid username-password pair"
        assert fake_redis.connections == 2
    finally:
        await client.aclose()
        sync_client.close()

    assert fake_redis.sets == 0


async def test_redis_client_cancel_mid_send_always_ends_task():
    """A task cancelled while sending a command ends, whatever the loop phase (#7026).

    redis-py 8's socket timeout routes sends through asyncio.wait_for, which on
    Python 3.11 loses a cancel that lands as the send completes, so the task
    would run on and anything awaiting it (such as `StateManagerRedis.close`)
    hangs. Needs a real server, so it runs in the redis CI legs.
    """
    from redis.asyncio import RedisCluster

    from reflex.utils.redis_cluster import close_client

    redis = prerequisites.get_redis()
    if redis is None:
        pytest.skip("REFLEX_REDIS_URL is not set.")

    async def ping_forever(connection):
        while True:
            await connection.send_packed_command(connection.pack_command("PING"))
            await connection.read_response()

    async def get_connection():
        if not isinstance(redis, RedisCluster):
            return await redis.connection_pool.get_connection()
        await redis.initialize()
        return redis.get_default_node().acquire_connection()

    async def release(connection):
        if not isinstance(redis, RedisCluster):
            await redis.connection_pool.release(connection)
            return
        # A cluster node hands out a released connection without checking it
        # for the rest of an interrupted reply.
        await connection.disconnect()
        redis.get_default_node().release(connection)

    try:
        for offset in range(40):
            connection = await get_connection()
            task = asyncio.create_task(ping_forever(connection))
            for _ in range(offset):
                await asyncio.sleep(0)
            task.cancel()
            done, _ = await asyncio.wait({task}, timeout=2)
            # Keep cancelling so a lost cancel fails the test instead of hanging it.
            while not task.done():
                task.cancel()
                await asyncio.sleep(0.01)
            await release(connection)
            assert done, f"cancellation lost at loop offset {offset}"
            assert task.cancelled(), (
                f"task failed instead of being cancelled at loop offset {offset}: "
                f"{task.exception()!r}"
            )
    finally:
        await close_client(redis)


def test_get_redis_pool_bounded_and_blocking_by_default(redis_url: str):
    """Without settings, get_redis waits on a bounded pool instead of raising.

    redis-py 8 caps its default pool at 100 connections and raises
    MaxConnectionsError past that, so a burst of events failed.
    """
    from redis.asyncio import BlockingConnectionPool

    redis = prerequisites.get_redis()

    assert isinstance(redis, Redis)
    pool = redis.connection_pool
    assert isinstance(pool, BlockingConnectionPool)
    assert pool.max_connections == 50
    assert pool.timeout == 2


def test_get_redis_default_pool_wait_fits_a_short_state_lock(
    redis_url: str, monkeypatch: pytest.MonkeyPatch
):
    """The default pool wait shrinks under a state lock shorter than it.

    Args:
        redis_url: The redis url fixture.
        monkeypatch: Pytest monkeypatch fixture.
    """
    from redis.asyncio import BlockingConnectionPool

    config = Config(app_name="test", redis_lock_expiration=1000)
    monkeypatch.setattr(prerequisites, "get_config", lambda: config)

    redis = prerequisites.get_redis()

    assert isinstance(redis, Redis)
    pool = redis.connection_pool
    assert isinstance(pool, BlockingConnectionPool)
    assert pool.timeout == pytest.approx(0.5)


def test_get_redis_explicit_pool_timeout_is_not_shrunk(
    redis_url: str, monkeypatch: pytest.MonkeyPatch
):
    """An explicit pool wait is kept as set, if shorter than the state lock.

    Args:
        redis_url: The redis url fixture.
        monkeypatch: Pytest monkeypatch fixture.
    """
    from redis.asyncio import BlockingConnectionPool

    config = Config(app_name="test", redis_lock_expiration=2000)
    monkeypatch.setattr(prerequisites, "get_config", lambda: config)
    monkeypatch.setenv("REFLEX_REDIS_POOL_TIMEOUT", "1.5")

    redis = prerequisites.get_redis()

    assert isinstance(redis, Redis)
    pool = redis.connection_pool
    assert isinstance(pool, BlockingConnectionPool)
    assert pool.timeout == pytest.approx(1.5)


def test_get_redis_max_connections(redis_url: str, monkeypatch: pytest.MonkeyPatch):
    """REFLEX_REDIS_MAX_CONNECTIONS caps the pool and makes it wait instead of raise."""
    from redis.asyncio import BlockingConnectionPool

    monkeypatch.setenv("REFLEX_REDIS_MAX_CONNECTIONS", "3")
    monkeypatch.setenv("REFLEX_REDIS_POOL_TIMEOUT", "5")

    redis = prerequisites.get_redis()

    assert isinstance(redis, Redis)
    pool = redis.connection_pool
    assert isinstance(pool, BlockingConnectionPool)
    assert pool.max_connections == 3
    assert pool.timeout == 5
    assert pool.connection_kwargs["retry"].get_retries() == 8
    assert redis.auto_close_connection_pool


@pytest.mark.parametrize("cap", ["0", "-1", "1", "2"])
def test_get_redis_rejects_cap_without_command_headroom(
    redis_url: str, monkeypatch: pytest.MonkeyPatch, cap: str
):
    """The two token pub/sub listeners cannot occupy every connection."""
    monkeypatch.setenv("REFLEX_REDIS_MAX_CONNECTIONS", cap)
    with pytest.raises(EnvironmentVarValueError, match="at least 3"):
        prerequisites.get_redis()


@pytest.mark.parametrize("timeout", ["0", "10", "20"])
def test_get_redis_rejects_pool_wait_outside_state_lock(
    redis_url: str, monkeypatch: pytest.MonkeyPatch, timeout: str
):
    """A saturated pool must wait, but not past the state-lock lifetime."""
    monkeypatch.setenv("REFLEX_REDIS_MAX_CONNECTIONS", "3")
    monkeypatch.setenv("REFLEX_REDIS_POOL_TIMEOUT", timeout)
    with pytest.raises(EnvironmentVarValueError, match="greater than 0"):
        prerequisites.get_redis()


def test_get_redis_sentinel(monkeypatch: pytest.MonkeyPatch):
    """A Sentinel URL gives clients of its master, built like the others."""
    from redis.sentinel import SentinelConnectionPool as _SyncSentinelConnectionPool

    from reflex.utils._redis_retry import FailFastRetry, FailFastRetrySync
    from reflex.utils.redis_client import _SentinelConnectionPool

    monkeypatch.setattr(
        prerequisites, "parse_redis_url", lambda: "redis+sentinel://s1/mymaster"
    )
    monkeypatch.delenv("REFLEX_REDIS_MAX_CONNECTIONS", raising=False)
    default = prerequisites.get_redis()
    monkeypatch.setenv("REFLEX_REDIS_MAX_CONNECTIONS", "3")
    monkeypatch.setenv("REFLEX_REDIS_POOL_TIMEOUT", "5")
    capped = prerequisites.get_redis()
    sync = prerequisites.get_redis_sync()

    assert isinstance(default, Redis)
    assert isinstance(capped, Redis)
    assert isinstance(sync, RedisSync)
    for client, limits in ((default, (50, 2)), (capped, (3, 5))):
        pool = client.connection_pool
        assert type(pool) is _SentinelConnectionPool
        assert (pool.max_connections, pool.timeout) == limits
    assert type(sync.connection_pool) is _SyncSentinelConnectionPool
    for client, retry_class in (
        (default, FailFastRetry),
        (capped, FailFastRetry),
        (sync, FailFastRetrySync),
    ):
        kwargs = client.connection_pool.connection_kwargs
        assert kwargs["socket_timeout"] is None
        assert type(kwargs["retry"]) is retry_class
        assert kwargs["retry"].get_retries() == 8


def test_get_redis_cluster(monkeypatch: pytest.MonkeyPatch):
    """A cluster URL gives an asynchronous cluster client, built like the others."""
    from redis.asyncio import RedisCluster

    from reflex.utils._redis_retry import FailFastRetry

    monkeypatch.setattr(
        prerequisites, "parse_redis_url", lambda: "redis+cluster://:pw@n1:7000,n2"
    )
    monkeypatch.delenv("REFLEX_REDIS_MAX_CONNECTIONS", raising=False)

    client = prerequisites.get_redis()

    assert isinstance(client, RedisCluster)
    assert sorted(client.nodes_manager.startup_nodes) == ["n1:7000", "n2:6379"]
    kwargs = client.get_connection_kwargs()
    assert kwargs["socket_timeout"] is None
    assert kwargs["password"] == "pw"
    assert type(client.retry) is FailFastRetry
    assert client.retry.get_retries() == 8


def test_health_redis_cluster_does_not_retry(monkeypatch: pytest.MonkeyPatch):
    """A cluster's health probe fails at once instead of riding out a failover."""
    from redis.asyncio import RedisCluster

    monkeypatch.setattr(prerequisites, "parse_redis_url", lambda: "redis+cluster://n1")
    monkeypatch.delenv("REFLEX_REDIS_MAX_CONNECTIONS", raising=False)
    monkeypatch.setattr(prerequisites, "_health_redis", None)

    client = prerequisites._get_health_redis()

    assert isinstance(client, RedisCluster)
    assert client.retry.get_retries() == 0


def test_get_redis_sync_cluster(monkeypatch: pytest.MonkeyPatch):
    """A cluster URL gives a synchronous cluster client, which connects as it is created."""
    from redis.cluster import RedisCluster as SyncRedisCluster

    from reflex.utils._redis_retry import FailFastRetrySync

    monkeypatch.setattr(
        prerequisites, "parse_redis_url", lambda: "redis+cluster://:pw@n1:7000,n2"
    )
    created = mock.Mock(spec=SyncRedisCluster)
    cluster_class = mock.Mock(return_value=created)
    monkeypatch.setattr("reflex.utils.redis_cluster.SyncRedisCluster", cluster_class)

    assert prerequisites.get_redis_sync() is created
    kwargs = cluster_class.call_args.kwargs
    assert [(n.host, n.port) for n in kwargs["startup_nodes"]] == [
        ("n1", 7000),
        ("n2", 6379),
    ]
    assert kwargs["password"] == "pw"
    assert kwargs["socket_timeout"] is None
    assert type(kwargs["retry"]) is FailFastRetrySync


def test_get_redis_cluster_rejects_max_connections(monkeypatch: pytest.MonkeyPatch):
    """A cluster client cannot wait for a free connection, so a cap is refused."""
    monkeypatch.setattr(prerequisites, "parse_redis_url", lambda: "redis+cluster://n1")
    monkeypatch.setenv("REFLEX_REDIS_MAX_CONNECTIONS", "3")

    with pytest.raises(EnvironmentVarValueError) as error:
        prerequisites.get_redis()

    assert str(error.value) == (
        "REFLEX_REDIS_MAX_CONNECTIONS is not supported with a redis+cluster:// "
        "URL: the cluster client fails commands beyond its cap instead of "
        "waiting for a free connection."
    )


@pytest.mark.parametrize(
    "get_client",
    [prerequisites.get_redis, prerequisites.get_redis_sync],
    ids=["async", "sync"],
)
def test_sentinel_clients_pin_driver_version(
    monkeypatch: pytest.MonkeyPatch, get_client: Callable
):
    """Connections to the Sentinels and to their master don't look the library version up."""
    import redis
    from redis.asyncio.sentinel import SentinelConnectionPool
    from redis.sentinel import SentinelConnectionPool as SyncSentinelConnectionPool

    def _lookup():
        pytest.fail("redis-py resolved its version while creating a connection")

    monkeypatch.setattr("redis.utils.get_lib_version", _lookup)
    monkeypatch.setattr(
        prerequisites, "parse_redis_url", lambda: "redis+sentinel://s1,s2/mymaster"
    )

    client = get_client()
    assert client is not None
    pool = client.connection_pool
    assert isinstance(pool, (SentinelConnectionPool, SyncSentinelConnectionPool))
    connections = [
        pool.make_connection(),
        *(
            sentinel.connection_pool.make_connection()
            for sentinel in pool.sentinel_manager.sentinels
        ),
    ]
    versions = [
        driver_info.lib_version
        if (driver_info := getattr(connection, "driver_info", None)) is not None
        else connection.lib_version  # pyright: ignore[reportAttributeAccessIssue]
        for connection in connections
    ]
    assert versions == [redis.__version__] * 3


@pytest.mark.parametrize(
    "url",
    [
        "redis://localhost",
        "rediss://localhost",
        "unix:///tmp/redis.sock",
        "redis+sentinel://s1/mymaster",
        "rediss+sentinel://s1/mymaster",
        "redis+cluster://n1,n2",
        "rediss+cluster://n1,n2",
    ],
)
def test_parse_redis_url_accepts(url: str, monkeypatch: pytest.MonkeyPatch):
    """Single servers, masters monitored by Sentinel and clusters are accepted."""
    monkeypatch.setattr(prerequisites, "get_config", lambda: mock.Mock(redis_url=url))

    assert prerequisites.parse_redis_url() == url


def test_parse_redis_url_rejects_other_schemes(monkeypatch: pytest.MonkeyPatch):
    """An unsupported scheme is rejected with the supported ones."""
    monkeypatch.setattr(
        prerequisites, "get_config", lambda: mock.Mock(redis_url="http://localhost")
    )

    with pytest.raises(ValueError) as error:
        prerequisites.parse_redis_url()

    assert str(error.value) == (
        "REFLEX_REDIS_URL must start with 'redis://', 'rediss://', 'unix://', "
        "'redis+sentinel://', 'rediss+sentinel://', 'redis+cluster://' or "
        "'rediss+cluster://'."
    )


async def test_get_redis_max_connections_waits_for_release(
    redis_url: str, monkeypatch: pytest.MonkeyPatch
):
    """At the cap, a caller waits for a free connection rather than failing."""
    monkeypatch.setenv("REFLEX_REDIS_MAX_CONNECTIONS", "3")
    redis = prerequisites.get_redis()
    assert isinstance(redis, Redis)
    pool = redis.connection_pool
    monkeypatch.setattr(pool, "ensure_connection", mock.AsyncMock())

    connections = [await pool.get_connection() for _ in range(3)]
    waiter = asyncio.create_task(pool.get_connection())
    await asyncio.sleep(0.05)
    assert not waiter.done()

    await pool.release(connections[0])
    assert await asyncio.wait_for(waiter, timeout=1) is connections[0]
    for connection in connections[1:]:
        await pool.release(connection)
    await pool.disconnect()


async def test_health_probe_does_not_retry(
    redis_url: str, monkeypatch: pytest.MonkeyPatch
):
    """A failing probe returns before the failover retry budget elapses."""
    monkeypatch.setattr(prerequisites, "_health_redis", None)
    client = prerequisites._get_health_redis()
    assert isinstance(client, Redis)
    try:
        assert client.connection_pool.connection_kwargs["retry"].get_retries() == 0
    finally:
        await prerequisites.close_health_redis()


def test_process_directory_skips_virtualenvs(temp_directory):
    """Files in a virtualenv inside the app are left untouched."""
    venv = temp_directory / ".venv"
    venv.mkdir()
    (venv / "pyvenv.cfg").touch()
    vendored = venv / "lib" / "site-packages" / "pkg.py"
    vendored.parent.mkdir(parents=True)
    vendored.write_text("from foo import thing\n")
    plain_venv = temp_directory / "env"
    plain_venv.mkdir()
    (plain_venv / "pyvenv.cfg").touch()
    (plain_venv / "other.py").write_text("from foo import thing\n")
    app_file = temp_directory / "foo" / "foo.py"
    app_file.parent.mkdir()
    app_file.write_text("from foo import thing\n")

    process_directory(temp_directory, "foo", "bar", main_module=("foo", "foo"))

    assert vendored.read_text() == "from foo import thing\n"
    assert (plain_venv / "other.py").read_text() == "from foo import thing\n"
    assert app_file.read_text() == "from bar import thing\n"


def test_process_directory_renames_app_at_virtualenv_root(temp_directory):
    """Creating a virtualenv with python -m venv . must not hide the app."""
    (temp_directory / "pyvenv.cfg").touch()
    config = temp_directory / "rxconfig.py"
    config.write_text('config = rx.Config(app_name="foo")\n')
    app_file = temp_directory / "foo" / "foo.py"
    app_file.parent.mkdir()
    app_file.write_text("from foo import thing\n")

    process_directory(temp_directory, "foo", "bar", main_module=("foo", "foo"))

    assert config.read_text() == 'config = rx.Config(app_name="bar")\n'
    assert app_file.read_text() == "from bar import thing\n"
