"""Regression coverage for opt-in reuse of production frontend builds."""

from __future__ import annotations

import json
import logging
import multiprocessing
import os
import signal
from pathlib import Path

import pytest
from pytest_mock import MockerFixture
from reflex_base import constants

from reflex.compiler import disk_cache
from reflex.compiler import utils as compiler_utils
from reflex.plugins import Plugin, SitemapPlugin
from reflex.utils import build, build_cache
from reflex.utils import export as export_utils

# The cache is disabled on Windows, where these builds would pass without
# exercising it; test_windows_never_caches covers that path on every platform.
pytestmark = pytest.mark.skipif(
    os.name == "nt", reason="Frontend build cache is disabled on Windows"
)


@pytest.fixture
def cached_build(
    tmp_path: Path, mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """Create a frontend whose simulated build reads real source files.

    Returns:
        The frontend directory, mutable config, and build subprocess mock.
    """
    monkeypatch.setenv("REFLEX_FRONTEND_BUILD_CACHE", "true")
    # Forked builds inherit this and share the lock directory.
    monkeypatch.setenv("REFLEX_DIR", str(tmp_path / "reflex-data"))
    web = tmp_path / ".web"
    (web / "app").mkdir(parents=True)
    (web / "app/page.js").write_text("original")
    (web / "public").mkdir()
    (web / "public/style.css").write_text("body{color:red}")
    (web / "node_modules/package").mkdir(parents=True)
    (web / "node_modules/package/index.js").write_text("old")
    (web / "package.json").write_text('{"scripts":{"export":"react-router build"}}')
    (web / "bun.lock").write_text("lock")
    (web / "env.json").write_text('{"EVENT":"https://first.example/_event"}')
    (web / "reflex.json").write_text('{"version":"1.0.0","project_hash":42}')
    runtime = tmp_path / "runtime"
    runtime.write_text("runtime")
    config = mocker.Mock()
    config.plugins = []
    config.frontend_compression_formats = ["gzip"]
    config.frontend_path = ""
    mocker.patch.object(build.prerequisites, "get_web_dir", return_value=web)
    mocker.patch.object(build, "get_config", return_value=config)
    mocker.patch.object(build.path_ops, "get_node_path", return_value=str(runtime))
    mocker.patch.object(
        build.js_runtimes,
        "get_js_package_executor",
        return_value=([str(runtime)], None),
    )

    def compile_frontend(*args, **kwargs):
        output = web / "build/client"
        output.mkdir(parents=True)
        if config.frontend_path:
            (output / config.frontend_path.strip("/")).mkdir(parents=True)
        (output / "index.html").write_text((web / "app/page.js").read_text())
        (output / "bundle.js").write_text("compiled")
        return mocker.Mock(returncode=0)

    process = mocker.patch.object(
        build.processes, "new_process", side_effect=compile_frontend
    )
    mocker.patch.object(build.processes, "show_progress")
    mocker.patch.object(build, "_compress_static_output")
    return web, config, process


def test_unchanged_build_reuses_pristine_output(cached_build, mocker: MockerFixture):
    """Reuse Vite output while executing post-build work on every invocation."""
    web, config, process = cached_build
    compress = mocker.patch.object(build, "_compress_static_output")
    calls = []

    class AppendPlugin(Plugin):
        def post_build(self, **context):
            calls.append(len(calls) + 1)
            index = context["static_dir"] / "index.html"
            index.write_text(index.read_text() + f" hook{calls[-1]}")

    config.plugins = [AppendPlugin()]
    config.frontend_path = "/site"
    build.build()
    build.build()
    assert process.call_count == 1
    assert calls == [1, 2]
    assert (web / "build/client/site/index.html").read_text() == "original hook2"
    assert not (web / "build/client/site/site").exists()
    assert compress.call_count == 2


def test_telemetry_timestamps_do_not_invalidate_build(cached_build):
    """Private run and per-package version timestamps do not affect build output."""
    web, _, process = cached_build
    build.build()
    metadata = web / "reflex.json"
    data = json.loads(metadata.read_text())
    data.update(
        last_reflex_run_datetime="later",
        last_version_check_datetime="later",
        last_version_check_attempt_datetime="later",
        last_version_check_datetime_reflex_hosting_cli="later",
        last_version_check_attempt_datetime_reflex_hosting_cli="later",
    )
    metadata.write_text(json.dumps(data))
    build.build()
    assert process.call_count == 1
    data["version"] = "2.0.0"
    metadata.write_text(json.dumps(data))
    build.build()
    assert process.call_count == 2


@pytest.mark.parametrize(
    "name", ["app/page.js", "public/style.css", "env.json", "bun.lock", "package.json"]
)
def test_changed_build_inputs_rebuild(cached_build, name: str):
    """Changes to code, assets, URLs, locks, or package scripts invalidate output."""
    web, _, process = cached_build
    build.build()
    target = web / name
    target.write_text(target.read_text() + " ")
    build.build()
    assert process.call_count == 2


def test_windows_never_caches(cached_build, monkeypatch):
    """Windows runs a fresh build every time and keeps no snapshot."""
    web, _, process = cached_build
    monkeypatch.setattr(build_cache.constants, "IS_WINDOWS", True)
    build.build()
    build.build()
    assert process.call_count == 2
    assert not (web / "reflex.build-cache").exists()


def test_dependency_edit_with_restored_mtime_rebuilds(cached_build):
    """POSIX ctime detects same-length dependency edits even if mtime is restored."""
    web, _, process = cached_build
    build.build()
    dependency = web / "node_modules/package/index.js"
    before = dependency.stat()
    dependency.write_text("new")
    os.utime(dependency, ns=(before.st_atime_ns, before.st_mtime_ns))
    build.build()
    assert process.call_count == 2


def test_unavailable_lock_bypasses_cache(
    cached_build, monkeypatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    """Without the workspace lock, no snapshot is restored, captured, or published."""
    web, _, process = cached_build
    build.build()
    assert (web / "reflex.build-cache/current").is_dir()
    published = sorted(path.name for path in (web / "reflex.build-cache").iterdir())
    # A regular file cannot contain the lock directory, so the lock falls back.
    monkeypatch.setenv("REFLEX_DIR", str(tmp_path / "runtime"))
    (web / "app/page.js").write_text("changed")
    with caplog.at_level(logging.WARNING, logger=build_cache.logger.name):
        build.build()
        build.build()
    assert process.call_count == 3
    assert [record.getMessage() for record in caplog.records] == [
        "Frontend build cache skipped: the workspace lock is unavailable."
    ] * 2
    assert (web / "build/client/index.html").read_text() == "changed"
    assert (
        sorted(path.name for path in (web / "reflex.build-cache").iterdir())
        == published
    )


def test_disabled_cache_discards_snapshot_without_lock(
    cached_build, monkeypatch, tmp_path: Path
):
    """Disabling the cache discards the snapshot even when the lock is unavailable."""
    web, _, process = cached_build
    build.build()
    assert (web / "reflex.build-cache/current").is_dir()
    monkeypatch.setenv("REFLEX_FRONTEND_BUILD_CACHE", "false")
    monkeypatch.setenv("REFLEX_DIR", str(tmp_path / "runtime"))
    build.build()
    assert process.call_count == 2
    assert not (web / "reflex.build-cache").exists()


def test_disabled_cache_forces_and_refreshes_build(cached_build, monkeypatch):
    """Disabling the cache prevents an older snapshot from being reused later."""
    _, _, process = cached_build
    build.build()
    monkeypatch.setenv("REFLEX_FRONTEND_BUILD_CACHE", "false")
    build.build()
    monkeypatch.setenv("REFLEX_FRONTEND_BUILD_CACHE", "true")
    build.build()
    assert process.call_count == 3


def test_build_environment_change_rebuilds(cached_build, monkeypatch):
    """A Vite environment value invalidates the build cache."""
    _, _, process = cached_build
    build.build()
    monkeypatch.setenv("VITE_CUSTOM_BUILD_VALUE", "new")
    build.build()
    assert process.call_count == 2


@pytest.mark.parametrize("name", ["APP_RELEASE", "CI", "npm_config_custom"])
def test_custom_build_environment_changes_refresh_output(
    cached_build, monkeypatch, name
):
    """Custom export scripts see added, changed, and removed environment inputs."""
    web, _, process = cached_build
    compile_frontend = process.side_effect

    def compile_release(*args, **kwargs):
        """Write an artifact from the environment passed to the build subprocess.

        Returns:
            The simulated build process.
        """
        result = compile_frontend(*args, **kwargs)
        (web / "build/client/release.txt").write_text(kwargs["env"].get(name, "unset"))
        return result

    process.side_effect = compile_release
    monkeypatch.delenv(name, raising=False)
    build.build()
    for value in ("first", "second", None):
        if value is None:
            monkeypatch.delenv(name)
        else:
            monkeypatch.setenv(name, value)
        build.build()
        assert (web / "build/client/release.txt").read_text() == (value or "unset")
    assert process.call_count == 4


def test_effective_frontend_environment_is_fingerprinted(cached_build, monkeypatch):
    """Track effective allocator overrides while ignoring overridden color values."""
    _, _, process = cached_build
    monkeypatch.delenv("MIMALLOC_ARENA_EAGER_COMMIT", raising=False)
    monkeypatch.setenv("NO_COLOR", "0")
    before = build_cache._build_environment()
    build.build()
    monkeypatch.setenv("NO_COLOR", "2")
    monkeypatch.setenv("MIMALLOC_ARENA_EAGER_COMMIT", "0")
    assert build_cache._build_environment() == before
    monkeypatch.setenv("MIMALLOC_ARENA_EAGER_COMMIT", "1")
    build.build()
    assert process.call_count == 2


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("SHLVL", "999"),
        ("REFLEX_LOGLEVEL", "debug"),
        ("REFLEX_SECRET_KEY", "b" * 64),
        ("__REFLEX_GENERATED_SECRET_KEY", "c" * 64),
        ("REFLEX_FRONTEND_BUILD_CACHE", "1"),
        ("SSH_CLIENT", "198.51.100.7 51234 22"),
        ("TERM_SESSION_ID", "w0t1p0"),
        ("HOSTNAME", "build-container"),
        ("GITHUB_RUN_ID", "123456789"),
    ],
)
def test_non_build_environment_change_reuses_cache(
    cached_build, monkeypatch, name, value
):
    """Reflex switches, secrets and session identity do not invalidate a build."""
    _, _, process = cached_build
    build.build()
    monkeypatch.setenv(name, value)
    build.build()
    assert process.call_count == 1


def test_user_ignored_environment_variables_reuse_cache(cached_build, monkeypatch):
    """Variables named in REFLEX_FRONTEND_BUILD_CACHE_IGNORE_ENV are not inputs."""
    _, _, process = cached_build
    monkeypatch.setenv(
        "REFLEX_FRONTEND_BUILD_CACHE_IGNORE_ENV", "APP_RELEASE, BUILD_ID"
    )
    monkeypatch.setenv("APP_RELEASE", "first")
    build.build()
    monkeypatch.setenv("APP_RELEASE", "second")
    monkeypatch.setenv("BUILD_ID", "7")
    build.build()
    assert process.call_count == 1
    monkeypatch.setenv("GIT_SHA", "abc123")
    build.build()
    assert process.call_count == 2


def test_miss_names_changed_inputs(
    cached_build, monkeypatch, caplog: pytest.LogCaptureFixture
):
    """A miss against an existing snapshot says which inputs changed."""
    web, _, process = cached_build
    monkeypatch.delenv("APP_CHANNEL", raising=False)
    monkeypatch.setenv("APP_RELEASE", "first")
    build.build()
    monkeypatch.setenv("APP_RELEASE", "second")
    monkeypatch.setenv("APP_CHANNEL", "beta")
    (web / "app/page.js").write_text("changed")
    with caplog.at_level(logging.INFO, logger=build_cache.logger.name):
        build.build()
    assert process.call_count == 2
    assert [record.getMessage() for record in caplog.records] == [
        (
            "Not reusing the cached frontend build: "
            "environment (APP_CHANNEL, APP_RELEASE), sources changed."
        )
    ]


def test_snapshot_metadata_omits_environment_values(cached_build, monkeypatch):
    """The snapshot names tracked variables without recording their values."""
    web, _, _ = cached_build
    monkeypatch.setenv("APP_RELEASE", "release-value-1")
    build.build()
    metadata = (web / "reflex.build-cache/current/metadata.json").read_text()
    assert "release-value-1" not in metadata
    assert "APP_RELEASE" in json.loads(metadata)["inputs"]["environment"]


def test_hit_is_printed_at_every_log_level(cached_build, mocker: MockerFixture):
    """A hit is reported through the console, which the export log level does not hide."""
    _, _, process = cached_build
    printed = mocker.patch.object(build_cache.console, "print")
    build.build()
    assert printed.call_count == 0
    build.build()
    assert process.call_count == 1
    printed.assert_called_once_with("Reusing cached production frontend build.")


@pytest.mark.parametrize(
    "name",
    [
        compiler_utils._ASSET_MANIFEST_FILENAME,
        compiler_utils._SITEMAP_MANIFEST_FILENAME,
        disk_cache._MANIFEST_FILE,
    ],
)
def test_compile_bookkeeping_does_not_invalidate_build(cached_build, name: str):
    """Files the compiler rewrites for its own bookkeeping are not build inputs."""
    web, _, process = cached_build
    (web / name).write_text('{"logo.svg": "1:117"}')
    build.build()
    (web / name).write_text('{"logo.svg": "2:117"}')
    build.build()
    assert process.call_count == 1


def test_moved_sitemap_rebuilds(cached_build, mocker: MockerFixture):
    """A rewritten sitemap reuses the build, and one written elsewhere rebuilds it."""
    web, _, process = cached_build
    mocker.patch.object(compiler_utils, "get_web_dir", return_value=web)
    stamps = iter(range(1, 4))

    def compile_sitemap(path: str) -> None:
        with compiler_utils.sitemap_outputs([SitemapPlugin(path=path)]):
            sitemap = web / "public" / path
            sitemap.write_text("<urlset/>")
            stamp = next(stamps) * 10**9
            os.utime(sitemap, ns=(stamp, stamp))

    compile_sitemap("sitemap.xml")
    build.build()
    compile_sitemap("sitemap.xml")
    build.build()
    assert process.call_count == 1
    compile_sitemap("sitemap-app.xml")
    build.build()
    assert process.call_count == 2
    assert sorted(path.name for path in (web / "public").iterdir()) == [
        "sitemap-app.xml",
        "style.css",
    ]


def test_web_template_hides_cache_from_source_scanners():
    """Tailwind skips gitignored paths, so the snapshot cannot leak classes into CSS."""
    ignored = (
        (constants.Templates.Dirs.WEB_TEMPLATE / ".gitignore").read_text().splitlines()
    )
    assert f"/{build_cache._CACHE_DIR}" in ignored


def test_failed_build_is_retried(cached_build):
    """A failed Vite run must never populate the cache."""
    _, _, process = cached_build
    compile_frontend = process.side_effect
    process.side_effect = None
    process.return_value.returncode = 1
    with pytest.raises(SystemExit):
        build.build()
    process.side_effect = compile_frontend
    build.build()
    assert process.call_count == 2


def test_failed_post_build_is_retried(cached_build):
    """Post-build failure must not publish partially processed output."""
    _, config, process = cached_build

    class FailingPlugin(Plugin):
        def post_build(self, **context):
            msg = "plugin failed"
            raise RuntimeError(msg)

    config.plugins = [FailingPlugin()]
    with pytest.raises(RuntimeError) as error:
        build.build()
    assert str(error.value) == "plugin failed"
    config.plugins = []
    build.build()
    assert process.call_count == 2


def test_snapshot_of_killed_build_is_discarded(cached_build):
    """A build killed before publishing cannot leave its snapshot behind for good."""
    web, config, process = cached_build
    build.build()
    page = web / "app/page.js"
    page.write_text("changed")

    class KillingPlugin(Plugin):
        def post_build(self, **context):
            os.kill(os.getpid(), signal.SIGKILL)

    def killed_build():
        config.plugins = [KillingPlugin()]
        build.build()

    killed = multiprocessing.get_context("fork").Process(target=killed_build)
    killed.start()
    killed.join(10)
    assert killed.exitcode == -signal.SIGKILL
    cache = web / "reflex.build-cache"
    assert len(list(cache.glob("pending-*"))) == 1
    # Reverted inputs hit the cache, which never snapshots the new output.
    page.write_text("original")
    build.build()
    assert process.call_count == 1
    assert [path.name for path in cache.iterdir()] == ["current"]


def test_generated_dependency_caches_do_not_invalidate(cached_build):
    """Vite's transient dependency caches are excluded from tracked inputs."""
    web, _, process = cached_build
    build.build()
    for name in (".vite", ".vite-temp"):
        (web / "node_modules" / name).mkdir()
        (web / "node_modules" / name / "temporary.js").write_text("temporary")
    build.build()
    assert process.call_count == 1


@pytest.mark.parametrize(
    "mutation", ["missing", "content", "extra", "metadata", "mode"]
)
def test_damaged_snapshot_rebuilds(cached_build, mutation: str):
    """A missing, modified, or malformed snapshot cannot bypass a fresh build."""
    web, _, process = cached_build
    build.build()
    current = web / "reflex.build-cache/current"
    bundle = current / "build/client/bundle.js"
    if mutation == "missing":
        bundle.unlink()
    elif mutation == "content":
        bundle.write_text("tampered")
    elif mutation == "extra":
        (current / "build/client/extra.js").write_text("unexpected")
    elif mutation == "metadata":
        (current / "metadata.json").write_text("[]")
    else:
        bundle.chmod(0o600)
    build.build()
    assert process.call_count == 2
    assert (web / "build/client/bundle.js").read_text() == "compiled"


def test_input_changed_during_build_is_not_cached(cached_build):
    """An input change during Vite cannot label old output with a reusable key."""
    web, _, process = cached_build
    compile_frontend = process.side_effect

    def changing_build(*args, **kwargs):
        result = compile_frontend(*args, **kwargs)
        (web / "app/page.js").write_text("changed during build")
        return result

    process.side_effect = changing_build
    build.build()
    assert not (web / "reflex.build-cache/current").exists()
    process.side_effect = compile_frontend
    build.build()
    assert process.call_count == 2
    assert (web / "build/client/index.html").read_text() == "changed during build"


@pytest.mark.parametrize("directory", ["app", "node_modules"])
def test_external_symlink_bypasses_cache(cached_build, tmp_path: Path, directory: str):
    """Untracked external source or dependency targets force normal builds."""
    web, _, process = cached_build
    external = tmp_path / "external.js"
    external.write_text("external")
    (web / directory / "external.js").symlink_to(external)
    build.build()
    build.build()
    assert process.call_count == 2


def test_external_redirect_between_internal_sources_rebuilds(cached_build, tmp_path):
    """Resolve intermediate links again before reusing their internal target's output."""
    web, _, process = cached_build
    first = web / "app/first.js"
    second = web / "app/second.js"
    first.write_text("first")
    second.write_text("second")
    redirect = tmp_path / "redirect.js"
    redirect.symlink_to(first)
    source = web / "app/page.js"
    source.unlink()
    source.symlink_to(redirect)

    build.build()
    build.build()
    assert process.call_count == 1
    assert (web / "build/client/index.html").read_text() == "first"

    redirect.unlink()
    redirect.symlink_to(second)
    build.build()
    assert process.call_count == 2
    assert (web / "build/client/index.html").read_text() == "second"


def test_internal_dependency_symlink_is_tracked(cached_build):
    """Normal package executable links remain cacheable and their targets are tracked."""
    web, _, process = cached_build
    binaries = web / "node_modules/.bin"
    binaries.mkdir()
    (binaries / "package").symlink_to("../package/index.js")
    build.build()
    build.build()
    assert process.call_count == 1
    (web / "node_modules/package/index.js").write_text("new")
    build.build()
    assert process.call_count == 2


@pytest.mark.parametrize("mutation", ["add", "remove"])
def test_source_file_membership_invalidates(cached_build, mutation: str):
    """Added and removed source files both change the input fingerprint."""
    web, _, process = cached_build
    extra = web / "app/extra.js"
    if mutation == "remove":
        extra.write_text("extra")
    build.build()
    if mutation == "add":
        extra.write_text("extra")
    else:
        extra.unlink()
    build.build()
    assert process.call_count == 2


def test_deleted_processed_output_restores_snapshot(cached_build):
    """The pristine snapshot can restore output deleted after a successful build."""
    web, _, process = cached_build
    build.build()
    build.path_ops.rm(web / "build")
    build.build()
    assert process.call_count == 1
    assert (web / "build/client/index.html").read_text() == "original"


def test_link_into_ignored_dependency_cache_bypasses(cached_build):
    """A link cannot turn an excluded transient file into an untracked input."""
    web, _, process = cached_build
    generated = web / "node_modules/.cache"
    generated.mkdir()
    (generated / "style.css").write_text("old")
    (web / "public/linked.css").symlink_to("../node_modules/.cache/style.css")
    build.build()
    (generated / "style.css").write_text("new")
    build.build()
    assert process.call_count == 2
    assert not (web / "reflex.build-cache/current").exists()


@pytest.mark.parametrize("entry", ["directory", "current"])
def test_cache_symlink_never_changes_external_target(
    cached_build, tmp_path, monkeypatch, entry
):
    """Discard cache links without chmod or removal of their external targets."""
    web, _, _ = cached_build
    external = tmp_path / "external-cache"
    external.mkdir(mode=0o700)
    (external / "keep").write_text("keep")
    previous_mode = external.stat().st_mode
    directory = web / "reflex.build-cache"
    if entry == "directory":
        directory.symlink_to(external, target_is_directory=True)
        monkeypatch.setenv("REFLEX_FRONTEND_BUILD_CACHE", "false")
    else:
        directory.mkdir()
        (directory / "current").symlink_to(external, target_is_directory=True)
    build.build()
    assert external.stat().st_mode == previous_mode
    assert (external / "keep").read_text() == "keep"


@pytest.mark.parametrize("cache_modes", [(True, True), (True, False), (False, True)])
def test_overlapping_builds_serialize(cached_build, cache_modes, mocker):
    """Another process cannot replace Vite output before capture and publication."""
    web, _, process = cached_build
    context = multiprocessing.get_context("fork")
    first_ready = context.Event()
    release_first = context.Event()
    second_attempted = context.Event()
    second_built = context.Event()
    executor = build.js_runtimes.get_js_package_executor(raise_on_none=True)[0]
    package_executor = mocker.patch.object(
        build.js_runtimes, "get_js_package_executor", return_value=(executor, None)
    )
    compile_frontend = process.side_effect

    def run_build(label, enabled):
        os.environ["REFLEX_FRONTEND_BUILD_CACHE"] = str(enabled).lower()
        package_executor.return_value = (
            [*executor, label],
            None,
        )

        def compile_labeled_frontend(*args, **kwargs):
            result = compile_frontend(*args, **kwargs)
            (web / "build/client/index.html").write_text(label)
            if label == "first":
                first_ready.set()
                assert release_first.wait(10)
            else:
                second_built.set()
            return result

        process.side_effect = compile_labeled_frontend
        if label == "second":
            second_attempted.set()
        build.build()

    first = context.Process(target=run_build, args=("first", cache_modes[0]))
    second = context.Process(target=run_build, args=("second", cache_modes[1]))
    first.start()
    try:
        assert first_ready.wait(10)
        second.start()
        assert second_attempted.wait(10)
        assert not second_built.wait(0.3), "Second Vite replaced an active build"
    finally:
        release_first.set()
        for worker in (first, second):
            if worker.pid is not None:
                worker.join(10)
                if worker.is_alive():
                    worker.terminate()
                    worker.join(5)
    assert first.exitcode == second.exitcode == 0
    assert second_built.is_set()
    assert (web / "build/client/index.html").read_text() == "second"
    if cache_modes[1]:
        package_executor.return_value = (
            [*executor, "second"],
            None,
        )
        build.build()
        assert process.call_count == 0
        assert (web / "build/client/index.html").read_text() == "second"
    else:
        assert not (web / "reflex.build-cache/current").exists()


@pytest.mark.parametrize("second_cache_enabled", [True, False])
def test_overlapping_exports_preserve_inputs_through_zip(
    cached_build, tmp_path, mocker, second_cache_enabled
):
    """An export waiting to archive cannot lose its inputs/output to another export."""
    web, config, _ = cached_build
    context = multiprocessing.get_context("fork")
    first_zipping = context.Event()
    release_zip = context.Event()
    second_attempted = context.Event()
    second_compiled = context.Event()
    first_url = "https://first.example"
    second_url = "https://second.example"
    mocker.patch.object(export_utils, "get_config", return_value=config)
    mocker.patch.object(export_utils.exec, "output_system_info")
    mocker.patch.object(export_utils.telemetry, "send")

    def set_config(**values):
        for key, value in values.items():
            setattr(config, key, value)

    config._set_persistent.side_effect = set_config

    def compile_app(**kwargs):
        if config.api_url == second_url:
            second_compiled.set()
        (web / "app/page.js").write_text(config.api_url)

    def setup_frontend(root):
        (web / "env.json").write_text(json.dumps({"API_URL": config.api_url}))

    def zip_app(**kwargs):
        if config.api_url == first_url:
            first_zipping.set()
            assert release_zip.wait(10)
        destination = Path(kwargs["zip_dest_dir"])
        destination.mkdir()
        (destination / "frontend.txt").write_text(
            (web / "build/client/index.html").read_text()
        )

    mocker.patch.object(export_utils.prerequisites, "get_compiled_app", compile_app)
    mocker.patch.object(build, "setup_frontend", setup_frontend)
    mocker.patch.object(build, "zip_app", zip_app)

    def run_export(name, url, cache_enabled):
        os.environ["REFLEX_FRONTEND_BUILD_CACHE"] = str(cache_enabled).lower()
        if name == "second":
            second_attempted.set()
        export_utils.export(api_url=url, zip_dest_dir=str(tmp_path / name))

    first = context.Process(target=run_export, args=("first", first_url, True))
    second = context.Process(
        target=run_export, args=("second", second_url, second_cache_enabled)
    )
    first.start()
    try:
        assert first_zipping.wait(10)
        second.start()
        assert second_attempted.wait(10)
        assert not second_compiled.wait(0.3), "Another export changed active inputs"
    finally:
        release_zip.set()
        for worker in (first, second):
            if worker.pid is not None:
                worker.join(10)
                if worker.is_alive():
                    worker.terminate()
                    worker.join(5)
    assert first.exitcode == second.exitcode == 0
    assert (tmp_path / "first/frontend.txt").read_text() == first_url
    assert (tmp_path / "second/frontend.txt").read_text() == second_url
