from __future__ import annotations

import asyncio
import itertools
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextvars import ContextVar
from copy import deepcopy
from pathlib import Path
from typing import Annotated, Literal, TypedDict

import pytest
from reflex_base import constants
from reflex_base.components.memo import create_passthrough_component_memo
from reflex_base.registry import RegistrationContext
from reflex_components_core.base.fragment import Fragment
from reflex_components_core.base.script import Script
from reflex_components_core.el.elements.metadata import Link
from reflex_components_core.el.elements.typography import Div

import reflex as rx
from reflex.assets import _unlinked_shared_assets
from reflex.compiler import utils
from reflex.compiler.utils import compile_state, create_document_root
from reflex.compiler.utils import write_file as compiler_write_file
from reflex.constants.state import FIELD_MARKER
from reflex.state import (
    BaseState,
    State,
    is_building_initial_state,
    state_snapshot_hashes,
)
from reflex.utils.exceptions import VarTypeError
from reflex.utils.path_ops import write_file
from reflex.vars.base import computed_var


@pytest.fixture(params=["relative", "absolute"])
def asset_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request):
    """Prepare an app with a relative or custom absolute frontend directory.

    Args:
        tmp_path: The temporary application directory.
        monkeypatch: Fixture for configuring paths.
        request: The frontend directory variant.

    Returns:
        The source assets and public output directories.
    """
    monkeypatch.chdir(tmp_path)
    web_dir = Path(".web") if request.param == "relative" else tmp_path / "custom-web"
    monkeypatch.setattr(utils, "get_web_dir", lambda: web_dir)
    assets = tmp_path / "assets"
    assets.mkdir()
    public = web_dir / "public"
    public.mkdir(parents=True)
    return assets, public


def test_sync_app_assets_renames_and_prunes_empty_directories(asset_project):
    """Renamed files replace old copies without deleting unrelated public files.

    Args:
        asset_project: The source and destination directories.
    """
    assets, public = asset_project
    (assets / "nested" / "empty").mkdir(parents=True)
    old = assets / "nested" / "empty" / "old.txt"
    old.write_text("asset")
    (public / "untracked.txt").write_text("generated before the first compile")
    utils._sync_app_assets()
    old.rename(assets / "new.txt")
    shutil.rmtree(assets / "nested")

    utils._sync_app_assets()

    assert not (public / "nested").exists()
    assert (public / "new.txt").read_text() == "asset"
    assert (
        public / "untracked.txt"
    ).read_text() == "generated before the first compile"
    assert list(
        json.loads((public.parent / utils._ASSET_MANIFEST_FILENAME).read_text())
    ) == ["new.txt"]
    assert not (public / utils._ASSET_MANIFEST_FILENAME).exists()


def test_sync_app_assets_preserves_incremental_copies(asset_project):
    """Unchanged assets and their manifest keep timestamps across compiles.

    Args:
        asset_project: The source and destination directories.
    """
    assets, public = asset_project
    source = assets / "keep.txt"
    source.write_text("original")
    utils._sync_app_assets()
    destination = public / source.name
    manifest = public.parent / utils._ASSET_MANIFEST_FILENAME
    old_time = source.stat().st_mtime_ns - 10_000_000_000
    os.utime(source, ns=(old_time, old_time))
    before = destination.stat(), manifest.stat()

    utils._sync_app_assets()

    assert destination.stat().st_mtime_ns == before[0].st_mtime_ns
    assert manifest.stat().st_mtime_ns == before[1].st_mtime_ns
    source.write_text("changed")
    new_time = before[0].st_mtime_ns + 10_000_000_000
    os.utime(source, ns=(new_time, new_time))
    utils._sync_app_assets()
    assert destination.read_text() == "changed"


def test_sync_app_assets_scan_failure_preserves_copies(
    asset_project, monkeypatch: pytest.MonkeyPatch
):
    """Unreadable source directories must not be treated as deleted assets.

    Args:
        asset_project: The source and destination directories.
        monkeypatch: Fixture for simulating an unreadable directory.
    """
    assets, public = asset_project
    nested = assets / "nested"
    nested.mkdir()
    (nested / "asset.txt").write_text("keep")
    utils._sync_app_assets()
    manifest = public.parent / utils._ASSET_MANIFEST_FILENAME
    previous_manifest = manifest.read_bytes()
    scandir = os.scandir

    def unreadable_scandir(path):
        """Fail when listing the nested source directory.

        Args:
            path: The directory being listed.

        Returns:
            The directory iterator for readable directories.

        Raises:
            PermissionError: When listing the nested source directory.
        """
        if Path(path).resolve() == nested:
            msg = "unreadable assets"
            raise PermissionError(msg)
        return scandir(path)

    monkeypatch.setattr(os, "scandir", unreadable_scandir)
    with pytest.raises(PermissionError) as error:
        utils._sync_app_assets()

    assert str(error.value) == "unreadable assets"
    assert (public / "nested" / "asset.txt").read_text() == "keep"
    assert manifest.read_bytes() == previous_manifest


@pytest.mark.parametrize("start_with_directory", [False, True])
def test_sync_app_assets_changes_file_type(asset_project, start_with_directory: bool):
    """An app asset may change between a file and a directory.

    Args:
        asset_project: The source and destination directories.
        start_with_directory: Whether the original asset is a directory.
    """
    assets, public = asset_project
    source = assets / "asset"
    if start_with_directory:
        source.mkdir()
        (source / "child.txt").write_text("old")
    else:
        source.write_text("old")
    utils._sync_app_assets()
    if start_with_directory:
        shutil.rmtree(source)
        source.write_text("new")
    else:
        source.unlink()
        source.mkdir()
        (source / "child.txt").write_text("new")

    utils._sync_app_assets()

    destination = public / "asset"
    if not start_with_directory:
        destination /= "child.txt"
    assert destination.read_text() == "new"


@pytest.mark.parametrize(
    "contents",
    [
        None,
        "not json",
        "{}",
        '[1, "../outside.txt", "", "."]',
        '["untracked.txt"]',
        '{"untracked.txt": 42}',
    ],
)
def test_sync_app_assets_without_valid_ownership_preserves_public_files(
    asset_project, contents: str | None
):
    """Missing or corrupt ownership data never claims existing public files.

    Args:
        asset_project: The source and destination directories.
        contents: Optional invalid manifest content.
    """
    assets, public = asset_project
    manifest = public.parent / utils._ASSET_MANIFEST_FILENAME
    (public / "untracked.txt").write_text("keep")
    outside = public.parent / "outside.txt"
    outside.write_text("outside")
    if contents is not None:
        manifest.write_text(contents)
    (assets / "tracked.txt").write_text("asset")

    utils._sync_app_assets()
    shutil.rmtree(assets)
    utils._sync_app_assets()

    assert not (public / "tracked.txt").exists()
    assert (public / "untracked.txt").read_text() == "keep"
    assert outside.read_text() == "outside"


def test_sync_app_assets_preserves_directory_replacing_a_copy(asset_project):
    """Removing a tracked file never recursively deletes a generated directory.

    Args:
        asset_project: The source and destination directories.
    """
    assets, public = asset_project
    (assets / "asset").write_text("old")
    utils._sync_app_assets()
    (assets / "asset").unlink()
    destination = public / "asset"
    destination.unlink()
    destination.mkdir()
    (destination / "generated.txt").write_text("keep")

    utils._sync_app_assets()

    assert (destination / "generated.txt").read_text() == "keep"


@pytest.mark.parametrize("intermediate_compiles", [0, 2])
@pytest.mark.parametrize("replacement", ["content", "same_mtime", "same_content"])
def test_sync_app_assets_preserves_replaced_copy(
    asset_project, intermediate_compiles: int, replacement: str
):
    """A plugin replacement must not be deleted or adopted by later compiles.

    Args:
        asset_project: The source and destination directories.
        intermediate_compiles: Compiles while both source and replacement exist.
        replacement: Whether the replacement retains the original mtime or bytes.
    """
    assets, public = asset_project
    source = assets / "shared.txt"
    source.write_bytes(b"app original")
    utils._sync_app_assets()
    destination = public / source.name
    original_stat = destination.stat()
    content = b"app original" if replacement == "same_content" else b"plugin"
    destination.write_bytes(content)
    mtime = original_stat.st_mtime_ns
    if replacement != "same_mtime":
        mtime += 10_000_000_000
    os.utime(destination, ns=(mtime, mtime))
    for _ in range(intermediate_compiles):
        utils._sync_app_assets()
    source.unlink()

    utils._sync_app_assets()

    assert destination.read_bytes() == content


@pytest.mark.parametrize("existing_copy", [False, True])
def test_sync_app_assets_initial_ownership_comes_from_source(
    asset_project, existing_copy: bool
):
    """Adopt existing app copies without claiming skipped plugin output.

    Args:
        asset_project: The source and destination directories.
        existing_copy: Whether public contains a prior app copy or a plugin file.
    """
    assets, public = asset_project
    source = assets / "shared.txt"
    source.write_text("app")
    destination = public / source.name
    shutil.copy2(source, destination)
    if not existing_copy:
        destination.write_text("plugin")
        mtime = source.stat().st_mtime_ns + 10_000_000_000
        os.utime(destination, ns=(mtime, mtime))
    utils._sync_app_assets()
    source.unlink()

    utils._sync_app_assets()

    if existing_copy:
        assert not destination.exists()
    else:
        assert destination.read_text() == "plugin"


@pytest.mark.parametrize("copy_update", [False, True])
def test_sync_app_assets_tracks_the_last_actual_copy(asset_project, copy_update: bool):
    """Source changes only replace the ownership fingerprint when copied.

    Args:
        asset_project: The source and destination directories.
        copy_update: Whether the source change is newer than the destination.
    """
    assets, public = asset_project
    source = assets / "asset.txt"
    source.write_text("original")
    utils._sync_app_assets()
    destination = public / source.name
    source.write_text("updated")
    mtime = destination.stat().st_mtime_ns
    mtime += 10_000_000_000 if copy_update else -10_000_000_000
    os.utime(source, ns=(mtime, mtime))
    utils._sync_app_assets()
    assert destination.read_text() == ("updated" if copy_update else "original")
    source.unlink()

    utils._sync_app_assets()

    assert not destination.exists()


def test_sync_app_assets_follows_source_symlinks(asset_project, windows_platform: bool):
    """Shared assets copied through symlinks are removed when their links disappear.

    Args:
        asset_project: The source and destination directories.
        windows_platform: Whether symlinks require Windows privileges.
    """
    if windows_platform:
        pytest.skip("Symlinks require additional privileges on Windows")
    assets, public = asset_project
    shared = assets.parent / "shared"
    shared.mkdir()
    (shared / "file.txt").write_text("shared")
    (assets / "directory").symlink_to(shared, target_is_directory=True)
    (assets / "file.txt").symlink_to(shared / "file.txt")
    utils._sync_app_assets()
    assert (public / "directory" / "file.txt").read_text() == "shared"
    assert (public / "file.txt").read_text() == "shared"
    (assets / "directory").unlink()
    (shared / "file.txt").unlink()

    utils._sync_app_assets()

    assert not (public / "directory").exists()
    assert not (public / "file.txt").exists()
    assert shared.is_dir()


def test_sync_app_assets_copies_unlinked_shared_assets(
    asset_project, monkeypatch: pytest.MonkeyPatch
):
    """Shared assets that could not be linked are copied from their source.

    They are refreshed when the source changes and pruned once no longer
    recorded, without anything being written to the app's assets directory.

    Args:
        asset_project: The source and destination directories.
        monkeypatch: A pytest fixture for patching.
    """
    assets, public = asset_project
    library = assets.parent / "library"
    library.mkdir()
    source = library / "lib.css"
    source.write_text("v1")
    relative = "external/library/lib.css"
    monkeypatch.setitem(_unlinked_shared_assets, relative, str(source))
    manifest = public.parent / utils._ASSET_MANIFEST_FILENAME
    destination = public / relative

    utils._sync_app_assets()

    assert destination.read_text() == "v1"
    assert list(json.loads(manifest.read_text())) == [relative]
    assert list(assets.iterdir()) == []
    source.write_text("v2")
    new_time = destination.stat().st_mtime_ns + 10_000_000_000
    os.utime(source, ns=(new_time, new_time))
    utils._sync_app_assets()
    assert destination.read_text() == "v2"
    monkeypatch.delitem(_unlinked_shared_assets, relative)

    utils._sync_app_assets()

    assert not (public / "external").exists()
    assert json.loads(manifest.read_text()) == {}


def test_sync_app_assets_skips_unlinked_shared_asset_without_source(
    asset_project, monkeypatch: pytest.MonkeyPatch
):
    """A recorded shared asset whose source was deleted is pruned, not copied.

    The record outlives the source when the same process compiles again, as
    an app reloaded in place does.

    Args:
        asset_project: The source and destination directories.
        monkeypatch: A pytest fixture for patching.
    """
    _, public = asset_project
    source = public.parent.parent / "library" / "lib.css"
    source.parent.mkdir()
    source.write_text("v1")
    relative = "external/library/lib.css"
    monkeypatch.setitem(_unlinked_shared_assets, relative, str(source))
    utils._sync_app_assets()
    source.unlink()

    utils._sync_app_assets()

    assert not (public / "external").exists()
    assert (
        json.loads((public.parent / utils._ASSET_MANIFEST_FILENAME).read_text()) == {}
    )


def test_sync_app_assets_preserves_symlink_replacing_a_copy(
    asset_project, windows_platform: bool
):
    """A new symlink is not the owned copy even if its target still matches.

    Args:
        asset_project: The source and destination directories.
        windows_platform: Whether symlinks require Windows privileges.
    """
    if windows_platform:
        pytest.skip("Symlinks require additional privileges on Windows")
    assets, public = asset_project
    source = assets / "asset.txt"
    source.write_text("asset")
    utils._sync_app_assets()
    destination = public / source.name
    target = assets.parent / "generated.txt"
    shutil.copy2(destination, target)
    destination.unlink()
    destination.symlink_to(target)
    source.unlink()

    utils._sync_app_assets()

    assert destination.is_symlink()
    assert target.read_text() == "asset"


@pytest.mark.parametrize("outside_public", [False, True])
def test_sync_app_assets_does_not_prune_through_symlinks(
    asset_project, windows_platform: bool, outside_public: bool
):
    """Cleanup cannot follow a replaced public directory to another file.

    Args:
        asset_project: The source and destination directories.
        windows_platform: Whether symlinks require Windows privileges.
        outside_public: Whether the symlink points outside the public directory.
    """
    if windows_platform:
        pytest.skip("Symlinks require additional privileges on Windows")
    assets, public = asset_project
    (assets / "nested").mkdir()
    (assets / "nested" / "asset.txt").write_text("old")
    utils._sync_app_assets()
    generated = (assets.parent if outside_public else public) / "generated"
    generated.mkdir()
    shutil.copy2(public / "nested" / "asset.txt", generated / "asset.txt")
    shutil.rmtree(assets)
    shutil.rmtree(public / "nested")
    (public / "nested").symlink_to(generated.resolve(), target_is_directory=True)

    utils._sync_app_assets()

    assert (generated / "asset.txt").read_text() == "old"


def test_memo_root_prop_forwarding_preserves_cached_analysis() -> None:
    """Repeated emission of shared memo bodies must not accumulate prop merges."""
    with RegistrationContext.ensure_context().fork() as context:
        _, first = create_passthrough_component_memo(Div.create("first", id="root"))
        _, second = create_passthrough_component_memo(Div.create("second", id="root"))
        assert first.export_name == second.export_name
        analysis = context._memo_body_analyses[
            first.component.__dict__["_memo_analysis_key"]
        ]
        original_render = deepcopy(analysis.rendered)

        for definition in (first, first, second):
            compiled, _ = utils.compile_experimental_component_memo(definition)
            props = ", ".join(compiled["render"]["props"])
            assert props.count("mergeSlotProps(") == 1
            assert "ref:ref_root" in props
            assert analysis.rendered == original_render


def test_write_file_reexport() -> None:
    """Existing compiler callers retain the shared file-writing helper."""
    assert compiler_write_file is write_file


def test_bundled_libraries_artifact_round_trip(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Backend-only workers can restore the registry from the frontend build."""
    monkeypatch.setattr(utils, "get_web_dir", lambda: tmp_path)
    with RegistrationContext() as context:
        context.bundled_libraries.append("@radix-ui/themes")
        output_path, output = utils._compile_bundled_libraries()
        artifact_path = tmp_path / output_path
        artifact_path.parent.mkdir()
        artifact_path.write_text(output, encoding="utf-8")
        context.bundled_libraries[:] = ["react"]

        utils._restore_bundled_libraries()

        assert context.bundled_libraries == [
            "react",
            "@emotion/react",
            "$/utils/context",
            f"$/{constants.Dirs.UTILS}/context-registry",
            "$/utils/state",
            "@radix-ui/themes",
        ]


def test_restore_bundled_libraries_preserves_page_registrations(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Restoring frontend metadata retains libraries discovered by page evaluation."""
    monkeypatch.setattr(utils, "get_web_dir", lambda: tmp_path)
    artifact_path = tmp_path / utils.constants.Dirs.BUNDLED_LIBRARIES
    artifact_path.parent.mkdir()
    artifact_path.write_text('["@radix-ui/themes"]', encoding="utf-8")
    with RegistrationContext() as context:
        context.bundled_libraries.append("page-library")

        utils._restore_bundled_libraries()

        assert "@radix-ui/themes" in context.bundled_libraries
        assert "page-library" in context.bundled_libraries


def test_restore_bundled_libraries_ignores_invalid_utf8(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Malformed registry artifacts do not interrupt backend-only startup."""
    monkeypatch.setattr(utils, "get_web_dir", lambda: tmp_path)
    artifact_path = tmp_path / utils.constants.Dirs.BUNDLED_LIBRARIES
    artifact_path.parent.mkdir()
    artifact_path.write_bytes(b"\xff")

    utils._restore_bundled_libraries()


@pytest.mark.parametrize(
    "contents",
    ["{", '"@radix-ui/themes"', '["@radix-ui/themes", 1]'],
)
def test_restore_bundled_libraries_ignores_invalid_json(
    tmp_path, monkeypatch: pytest.MonkeyPatch, contents: str
) -> None:
    """Malformed registry data does not change backend registrations."""
    monkeypatch.setattr(utils, "get_web_dir", lambda: tmp_path)
    artifact_path = tmp_path / utils.constants.Dirs.BUNDLED_LIBRARIES
    artifact_path.parent.mkdir()
    artifact_path.write_text(contents, encoding="utf-8")
    with RegistrationContext() as context:
        original = list(context.bundled_libraries)

        utils._restore_bundled_libraries()

        assert context.bundled_libraries == original


def test_restore_bundled_libraries_ignores_missing_artifact(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A missing frontend artifact does not interrupt backend-only startup."""
    monkeypatch.setattr(utils, "get_web_dir", lambda: tmp_path)

    utils._restore_bundled_libraries()


def _global_stylesheet_links() -> list[list[str]]:
    """Render the framework link tags of a fresh document head.

    Returns:
        The rendered props of every ``Link`` in the head.
    """
    head = create_document_root().children[0]
    return [
        child.render()["props"] for child in head.children if isinstance(child, Link)
    ]


def test_document_preloads_the_global_stylesheet_in_prod(
    monkeypatch: pytest.MonkeyPatch,
):
    """Production builds hint the render-blocking CSS ahead of the stylesheet link.

    Args:
        monkeypatch: Selects prod mode and restores the previous mode afterwards.
    """
    monkeypatch.setenv("REFLEX_ENV_MODE", constants.Env.PROD.value)
    links = _global_stylesheet_links()
    preload = next(props for props in links if 'rel:"preload"' in props)
    stylesheet = next(props for props in links if 'rel:"stylesheet"' in props)
    assert next(prop for prop in preload if prop.startswith("href:")) == next(
        prop for prop in stylesheet if prop.startswith("href:")
    )
    assert 'as:"style"' in preload


def test_document_does_not_preload_the_global_stylesheet_in_dev(
    monkeypatch: pytest.MonkeyPatch,
):
    """Dev builds link the stylesheet once so Vite's css-update swaps that link.

    Args:
        monkeypatch: Selects dev mode and restores the previous mode afterwards.
    """
    monkeypatch.setenv("REFLEX_ENV_MODE", constants.Env.DEV.value)
    links = _global_stylesheet_links()
    assert not any('rel:"preload"' in props for props in links)
    assert sum('rel:"stylesheet"' in props for props in links) == 1


class CompileStateState(State):
    """State fixture exercising async computed vars during compile_state."""

    a: int = 1
    b: int = 2

    @computed_var
    async def async_value(self) -> str:
        """Return a resolved value after yielding to the event loop.

        Returns:
            The resolved string value.
        """
        await asyncio.sleep(0)
        return "resolved"


def _get_state_values(compiled: dict, state: type[State]) -> dict:
    return compiled[state.get_full_name()]


def test_compile_state_resolves_async_computed_vars_without_event_loop():
    compiled = compile_state(CompileStateState)
    values = _get_state_values(compiled, CompileStateState)
    assert values[f"a{FIELD_MARKER}"] == 1
    assert values[f"b{FIELD_MARKER}"] == 2
    assert values[f"async_value{FIELD_MARKER}"] == "resolved"


@pytest.mark.asyncio
async def test_compile_state_resolves_async_computed_vars_with_running_event_loop():
    assert asyncio.get_running_loop() is not None
    await asyncio.sleep(0)
    compiled = compile_state(CompileStateState)
    values = _get_state_values(compiled, CompileStateState)
    assert values[f"a{FIELD_MARKER}"] == 1
    assert values[f"b{FIELD_MARKER}"] == 2
    assert values[f"async_value{FIELD_MARKER}"] == "resolved"


def test_serialize_initial_state_orders_set_defaults():
    """Set defaults are baked into the frontend in sorted order."""
    initial_state = {
        "state": {
            "tags": {"z", "x", "y", "w"},
            "frozen": frozenset({10, 2, 1}),
            "mixed": {42, "x", "y"},
            "listed": ["z", "a"],
        }
    }
    assert utils._serialize_initial_state(initial_state) == (
        '{"state": {"tags": ["w", "x", "y", "z"], "frozen": [1, 2, 10], '
        '"mixed": ["x", "y", 42], "listed": ["z", "a"]}}'
    )


def test_compile_contexts_with_set_defaults_is_reproducible():
    """Set defaults and their hydration hashes are stable across processes."""
    script = """
from reflex.compiler.compiler import _compile_contexts
from reflex.state import State

class Tags(State):
    tags: set[str] = {"x", "y", "z", "w"}
    frozen: frozenset[str] = frozenset({"a", "b", "c"})
    mixed: set[int | str] = {42, "x", "y", "z"}

print(_compile_contexts(Tags, None))
"""
    first, second = (
        subprocess.check_output(
            [sys.executable, "-c", script],
            env={**os.environ, "PYTHONHASHSEED": seed},
        )
        for seed in ("1", "2")
    )
    assert first == second


def test_write_file_creates_and_updates(tmp_path):
    path = tmp_path / "sub" / "page.jsx"
    write_file(path, "v1")
    assert path.read_text() == "v1"
    write_file(path, "v2")
    assert path.read_text() == "v2"


def test_write_file_atomic_leaves_no_temp_files(tmp_path):
    path = tmp_path / "page.jsx"
    write_file(path, "content")
    # The temp file used for the atomic replace must not linger.
    assert [p.name for p in tmp_path.iterdir()] == ["page.jsx"]


def test_write_file_skips_byte_identical_write(tmp_path):
    """An identical write must not touch the file (so vite isn't told to HMR)."""
    path = tmp_path / "page.jsx"
    write_file(path, "same")
    before = path.stat().st_mtime_ns
    import os

    os.utime(path, ns=(before + 1_000_000_000, before + 1_000_000_000))
    bumped = path.stat().st_mtime_ns
    write_file(path, "same")  # identical -> no rewrite
    assert path.stat().st_mtime_ns == bumped


def test_compile_state_builds_defaults_in_a_context_of_their_own(
    forked_registration_context: RegistrationContext,
):
    """Default factories see the initial state being built, each build afresh.

    A context variable a factory sets while building does not outlive the
    build, so a per-build counter compiles the same state every time.

    Args:
        forked_registration_context: Keeps the test's state out of other tests.
    """
    ids: ContextVar[Iterator[int] | None] = ContextVar("ids", default=None)

    def item_id() -> str:
        if not is_building_initial_state():
            return "fresh"
        if (counter := ids.get()) is None:
            ids.set(counter := itertools.count())
        return f"placeholder-{next(counter)}"

    class PlaceholderState(State):
        first: rx.Field[str] = rx.field(default_factory=item_id)
        second: rx.Field[str] = rx.field(default_factory=item_id)

    expected = {
        f"first{FIELD_MARKER}": "placeholder-0",
        f"second{FIELD_MARKER}": "placeholder-1",
    }
    assert _get_state_values(compile_state(PlaceholderState), PlaceholderState) == (
        expected
    )
    assert _get_state_values(compile_state(PlaceholderState), PlaceholderState) == (
        expected
    )
    assert ids.get() is None
    assert is_building_initial_state() is False
    assert PlaceholderState().first == "fresh"


def test_compile_state_compiles_the_initial_values_of_fields(
    forked_registration_context: RegistrationContext,
):
    """A field's initial value is compiled in place of its default.

    A new state still gets the default, and a computed var reading a field that
    is no var is compiled from that field's initial value.

    Args:
        forked_registration_context: Keeps the test's state out of other tests.
    """

    def fresh() -> str:
        return "fresh"

    class InitialMixin(State, mixin=True):
        mixed: rx.Field[str] = rx.field(default_factory=fresh, initial_value="initial")

    class InitialFieldState(InitialMixin, State):
        made: rx.Field[str] = rx.field(default_factory=fresh, initial_value="initial")
        plain: rx.Field[str] = rx.field(default="plain", initial_value="initial")
        listed: rx.Field[list[str]] = rx.field(
            default=["plain"], initial_value=["initial"]
        )
        hidden: str = rx.field(
            default_factory=fresh, is_var=False, initial_value="initial"
        )

        @computed_var
        def shown(self) -> str:
            return self.hidden

    assert _get_state_values(compile_state(InitialFieldState), InitialFieldState) == {
        f"mixed{FIELD_MARKER}": "initial",
        f"made{FIELD_MARKER}": "initial",
        f"plain{FIELD_MARKER}": "initial",
        f"listed{FIELD_MARKER}": ["initial"],
        f"shown{FIELD_MARKER}": "initial",
    }
    state = InitialFieldState()
    assert (state.mixed, state.made, state.plain, state.listed, state.shown) == (
        "fresh",
        "fresh",
        "plain",
        ["plain"],
        "fresh",
    )


def test_compile_state_resolves_async_computed_vars_while_building(
    forked_registration_context: RegistrationContext,
):
    """An async computed var resolves while the initial state is still being built.

    A field it reads first gets its initial value there, as does a default
    factory checking the flag.

    Args:
        forked_registration_context: Keeps the test's state out of other tests.
    """

    def item_id() -> str:
        return "placeholder" if is_building_initial_state() else "fresh"

    class AsyncInitialState(State):
        _hidden: rx.Field[str] = rx.field(default="plain", initial_value="initial")
        _item: rx.Field[str] = rx.field(default_factory=item_id)

        @computed_var
        async def shown(self) -> str:
            return f"{self._hidden} {self._item}"

    assert _get_state_values(compile_state(AsyncInitialState), AsyncInitialState) == {
        f"shown{FIELD_MARKER}": "initial placeholder",
    }


def test_compile_state_hashes_dict_with_mixed_key_types(
    forked_registration_context: RegistrationContext,
):
    """A dict default mixing int and str keys compiles and hashes without comparing keys.

    Args:
        forked_registration_context: Keeps the test's state out of other tests.
    """

    class MixedKeyState(State):
        mapping: dict[str | int, str] = {1: "one", "two": "two"}

    compiled = compile_state(MixedKeyState)
    assert _get_state_values(compiled, MixedKeyState) == {
        f"mapping{FIELD_MARKER}": {1: "one", "two": "two"}
    }
    assert len(state_snapshot_hashes(compiled)) == len(compiled) + 1


@pytest.mark.parametrize(
    "annotation",
    [rx.Cookie, rx.LocalStorage, rx.SessionStorage],
    ids=lambda t: t.__name__,
)
def test_compile_client_storage_rejects_factory_on_storage_annotation(
    annotation: type,
    forked_registration_context: RegistrationContext,
):
    """A browser storage var annotated with a storage type takes no default_factory.

    Args:
        annotation: The browser storage type the var is annotated with.
        forked_registration_context: Keeps the test's state out of other tests.
    """
    # Built with type() so the annotation is the parametrized storage type.
    StorageState = type(
        "StorageState",
        (State,),
        {
            "__module__": __name__,
            "__qualname__": "test_rejects_factory_on_storage_annotation.<locals>.StorageState",
            "__annotations__": {"value": annotation},
            "value": rx.field(default_factory=lambda: annotation("new", name="key")),
        },
    )

    with pytest.raises(VarTypeError, match=r"\.value' cannot use a default_factory"):
        utils.compile_client_storage(StorageState)


def test_compile_client_storage_rejects_factory_on_set_default(
    forked_registration_context: RegistrationContext,
):
    """set_default with a default_factory is rejected on a browser storage var.

    Args:
        forked_registration_context: Keeps the test's state out of other tests.
    """

    class StorageState(State):
        value: rx.LocalStorage = rx.LocalStorage("declared", name="storage-key")

    StorageState.__fields__["value"].set_default(
        default_factory=lambda: rx.LocalStorage("new", name="storage-key")
    )
    with pytest.raises(VarTypeError, match=r"\.value' cannot use a default_factory"):
        utils.compile_client_storage(StorageState)


def test_compile_client_storage_rejects_factory_producing_storage(
    forked_registration_context: RegistrationContext,
):
    """A plain-annotated var whose default_factory produces browser storage is rejected.

    Args:
        forked_registration_context: Keeps the test's state out of other tests.
    """

    class StorageState(State):
        theme: rx.Field[str] = rx.field(
            default_factory=lambda: rx.LocalStorage("light", name="theme")
        )

    class OptionalStorageState(State):
        theme: rx.Field[str | None] = rx.field(
            default_factory=lambda: rx.LocalStorage("light", name="theme")
        )

    class OptionalAnnotatedStorageState(State):
        theme: rx.Field[rx.LocalStorage | None] = rx.field(
            default_factory=lambda: rx.LocalStorage("light", name="theme")
        )

    class LiteralStorageState(State):
        theme: rx.Field[Literal["light", "dark"]] = rx.field(  # pyright: ignore[reportAssignmentType]
            default_factory=lambda: rx.LocalStorage("light", name="theme")
        )

    class MetadataStorageState(State):
        theme: rx.Field[Annotated[str, "meta"]] = rx.field(
            default_factory=lambda: rx.LocalStorage("light", name="theme")
        )

    for state in (
        StorageState,
        OptionalStorageState,
        OptionalAnnotatedStorageState,
        LiteralStorageState,
        MetadataStorageState,
    ):
        with pytest.raises(
            VarTypeError, match=r"\.theme' cannot use a default_factory"
        ):
            utils.compile_client_storage(state)


class Node(TypedDict):
    """A typed dict default, which issubclass refuses to check."""

    name: str


def test_compile_client_storage_skips_plain_factories(
    forked_registration_context: RegistrationContext,
):
    """A default_factory producing a plain value compiles as an ordinary var.

    Args:
        forked_registration_context: Keeps the test's state out of other tests.
    """
    calls = []

    def make_text() -> str:
        """Record the call and return a plain default.

        Returns:
            The default text.
        """
        calls.append(1)
        return "plain"

    def missing_at_compile() -> str:
        """Fail: a factory that only works at runtime is skipped while compiling.

        Raises:
            RuntimeError: Always.
        """
        msg = "only available at runtime"
        raise RuntimeError(msg)

    class PlainState(State):
        text: rx.Field[str] = rx.field(default_factory=make_text)
        _token: rx.Field[str] = rx.field(default_factory=missing_at_compile)
        runtime_only: rx.Field[str] = rx.field(default_factory=missing_at_compile)
        items: rx.Field[list[str]] = rx.field(default_factory=list)
        # issubclass against a TypedDict raises, so the check must not ask it.
        node: rx.Field[Node] = rx.field(default_factory=lambda: Node(name="root"))
        local: str = rx.LocalStorage("declared", name="local-key")

    compiled = utils.compile_client_storage(PlainState)
    name = PlainState.get_full_name()
    assert compiled[constants.LOCAL_STORAGE] == {
        f"{name}.local{FIELD_MARKER}": {"name": "local-key", "sync": False}
    }
    assert compiled[constants.COOKIES] == compiled[constants.SESSION_STORAGE] == {}
    assert calls == [1]


def test_compile_client_storage_orders_substates_by_name(
    forked_registration_context: RegistrationContext,
    monkeypatch: pytest.MonkeyPatch,
):
    """Substates are compiled in the order of their names, not of their set.

    ``get_substates`` returns a set of classes, which hash by id, so the set's
    order changes between processes and so did the compiled ``context.js``.

    Args:
        forked_registration_context: Keeps the test's states out of other tests.
        monkeypatch: Makes ``get_substates`` return the substates in reverse.
    """

    class StorageRoot(State):
        root: str = rx.LocalStorage(name="root")

    class StorageA(StorageRoot):
        a: str = rx.LocalStorage(name="a")
        a_cookie: str = rx.Cookie(name="a_cookie")

    class StorageAChild(StorageA):
        a_child: str = rx.LocalStorage(name="a_child")

    class StorageB(StorageRoot):
        b: str = rx.LocalStorage(name="b")
        b_cookie: str = rx.Cookie(name="b_cookie")

    def substates_in_reverse(cls: type[BaseState]) -> list[type[BaseState]]:
        """Return the substates of a state in reverse name order.

        Args:
            cls: The state whose substates to return.

        Returns:
            The substates sorted by full name, last name first.
        """
        return sorted(
            forked_registration_context.get_substates(cls),
            key=lambda substate: substate.get_full_name(),
            reverse=True,
        )

    monkeypatch.setattr(State, "get_substates", classmethod(substates_in_reverse))

    compiled = utils.compile_client_storage(StorageRoot)
    assert {kind: list(entries.items()) for kind, entries in compiled.items()} == {
        constants.COOKIES: [
            (
                f"{StorageA.get_full_name()}.a_cookie{FIELD_MARKER}",
                {"name": "a_cookie", "path": "/", "sameSite": "lax"},
            ),
            (
                f"{StorageB.get_full_name()}.b_cookie{FIELD_MARKER}",
                {"name": "b_cookie", "path": "/", "sameSite": "lax"},
            ),
        ],
        constants.LOCAL_STORAGE: [
            (
                f"{StorageRoot.get_full_name()}.root{FIELD_MARKER}",
                {"name": "root", "sync": False},
            ),
            (
                f"{StorageA.get_full_name()}.a{FIELD_MARKER}",
                {"name": "a", "sync": False},
            ),
            (
                f"{StorageAChild.get_full_name()}.a_child{FIELD_MARKER}",
                {"name": "a_child", "sync": False},
            ),
            (
                f"{StorageB.get_full_name()}.b{FIELD_MARKER}",
                {"name": "b", "sync": False},
            ),
        ],
        constants.SESSION_STORAGE: [],
    }


def test_document_root_allows_static_id_on_head_script():
    """A head script's ID should remain an HTML attribute without a hook."""
    head_script = Script.create(src="/probe.js", id="head-probe")
    document_root = create_document_root(head_components=[head_script])

    rendered = str(document_root.render())
    assert not document_root._get_all_hooks()
    assert 'id:"head-probe"' in rendered
    assert "ref_head_probe" not in rendered
    assert head_script._get_all_hooks()
    assert "ref_head_probe" in str(head_script.render())


def test_document_root_literalizes_nested_ids_without_mutating_original():
    """Nested head IDs are literalized on a copy of the user component."""
    nested_script = Script.create(src="/probe.js", id="nested-probe")
    head_component = Fragment.create(nested_script)
    document_root = create_document_root(head_components=[head_component])

    rendered = str(document_root.render())
    assert not document_root._get_all_hooks()
    assert 'id:"nested-probe"' in rendered
    assert "ref_nested_probe" not in rendered
    assert head_component._get_all_hooks()
    assert nested_script._get_all_hooks()


def test_document_root_controls_preserve_no_id_and_page_refs():
    """IDs outside the document root keep their normal ref behavior."""
    document_root = create_document_root(
        head_components=[Script.create(src="/probe.js")]
    )
    page_script = Script.create(src="/probe.js", id="page-probe")

    assert not document_root._get_all_hooks()
    assert page_script._get_all_hooks()


def test_compile_state_default_component_names_do_not_depend_on_state_order(
    monkeypatch,
):
    """A default component's generated names are a function of its state.

    Substates are a set, whose order varies by process; the compile cache
    merges initial values recorded by different processes, which must agree.
    """
    monkeypatch.setenv("REFLEX_COMPILE_CACHE", "1")
    from reflex_base.vars.base import reset_unique_variable_names

    with RegistrationContext():

        class _OrderRoot(rx.State):
            pass

        class _OrderOne(_OrderRoot):
            comp: rx.Field[rx.Component] = rx.field(
                default_factory=lambda: rx.auto_scroll()
            )

        class _OrderTwo(_OrderRoot):
            comp: rx.Field[rx.Component] = rx.field(
                default_factory=lambda: rx.auto_scroll()
            )

        def serialized(substates: list[type[rx.State]]) -> str:
            reset_unique_variable_names()
            _OrderRoot.get_substates = classmethod(  # type: ignore[method-assign]
                lambda cls: substates if cls is _OrderRoot else set()
            )
            try:
                return utils._serialize_initial_state(compile_state(_OrderRoot))
            finally:
                del _OrderRoot.get_substates

        first = serialized([_OrderOne, _OrderTwo])
        second = serialized([_OrderTwo, _OrderOne])
    assert first == second
    one, two = (
        first.index(_OrderOne.get_full_name()),
        first.index(_OrderTwo.get_full_name()),
    )
    assert one != two
