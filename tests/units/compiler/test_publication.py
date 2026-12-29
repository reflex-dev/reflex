"""Publication invariants for cached compiler outputs."""

import os
from pathlib import Path

import pytest
from reflex_base import constants

from reflex.compiler import compiler, disk_cache, publication
from reflex.compiler import rebuild as incremental


def test_modifier_removal_restores_reused_source(tmp_path, monkeypatch):
    """A modifier disappearing must not leave its previous transformation."""
    monkeypatch.setenv("REFLEX_WEB_WORKDIR", str(tmp_path))
    page = tmp_path / "route.jsx"
    fresh = tmp_path / "fresh.jsx"
    page.write_text("old!")
    outputs = {fresh: "new"}
    assert (
        compiler._apply_plugin_outputs(
            outputs, [], [], {str(page): "old", str(fresh): "old"}
        )
        == {}
    )
    assert outputs == {
        page: "old",
        fresh: "new",
        tmp_path / constants.Dirs.POSTCSS_JS: (
            constants.Templates.Dirs.WEB_TEMPLATE / constants.Dirs.POSTCSS_JS
        ).read_text(encoding="utf-8"),
    }


@pytest.mark.parametrize("change", ["delete", "replace", "edit"])
def test_inventory_rejects_lost_artifacts(tmp_path, change):
    """A lost route or modified shared output prevents reuse."""
    inventory = {}
    page, shared = tmp_path / "route.jsx", tmp_path / "context.jsx"
    publication.publish({page: "abc", shared: "xyz"}, inventory)
    assert publication.valid(inventory)
    if change == "delete":
        page.unlink()
    elif change == "replace":
        previous = shared.stat()
        replacement = tmp_path / "other.jsx"
        replacement.write_text("123")
        os.utime(replacement, ns=(previous.st_atime_ns, previous.st_mtime_ns))
        replacement.replace(shared)
    else:
        shared.write_text("not the same")
    assert not publication.valid(inventory)


def test_publish_skips_equal_artifact(tmp_path, mocker):
    """A re-evaluated page yielding identical code stops at the output."""
    inventory = {}
    page = tmp_path / "page.jsx"
    publication.publish({page: "old"}, inventory)
    writer = mocker.spy(compiler.utils, "write_file")
    publication.publish({page: "old"}, inventory)
    writer.assert_not_called()
    publication.publish({page: "new"}, inventory)
    writer.assert_called_once_with(page, "new")
    assert publication.valid(inventory)


def test_manifest_rename_failure_leaves_no_partial_record(
    tmp_path, monkeypatch, mocker
):
    """A failed replacement cannot expose incomplete JSON or leak staging files."""
    manifest = tmp_path / "manifest.json"
    monkeypatch.setattr(disk_cache, "_manifest_path", lambda: manifest)
    mocker.patch.object(Path, "replace", side_effect=OSError("disk full"))
    with pytest.raises(OSError, match="disk full"):
        disk_cache._write({"schema": 1})
    assert not list(tmp_path.iterdir())


def test_rebuild_repairs_non_utf8_output(tmp_path):
    """A damaged generated file can be overwritten by the recovery build."""
    output = tmp_path / "root.jsx"
    output.write_bytes(b"\xff")
    inventory = {}
    publication.publish({output: "repaired"}, inventory)
    assert output.read_text() == "repaired"
    assert publication.valid(inventory)


def test_touched_output_revalidated_without_rebuild(tmp_path):
    """A changed timestamp alone updates the inventory without a cache miss."""
    output = tmp_path / "root.jsx"
    inventory = {}
    publication.publish({output: "same"}, inventory)
    previous = inventory.copy()
    os.utime(output, (0, 0))
    assert publication.valid(inventory)
    assert inventory != previous


def test_fallback_retires_manifest_before_mutation(tmp_path, monkeypatch, mocker):
    """A failed full fallback may never leave the previous generation active."""
    from reflex_base.registry import RegistrationContext

    import reflex as rx
    from reflex.utils import compile_daemon

    monkeypatch.setenv("REFLEX_COMPILE_CACHE", "1")
    monkeypatch.setenv("REFLEX_WEB_WORKDIR", str(tmp_path))
    mocker.patch.object(
        compile_daemon, "compiled_in_predicting_child", return_value=False
    )
    mocker.patch.object(incremental, "try_incremental_rebuild", return_value=False)
    with RegistrationContext():
        app = rx.App()
        app.add_page(lambda: rx.el.div("new"), route="/")
        mocker.patch.object(
            compiler,
            "get_config",
            return_value=rx.Config(app_name="testing", plugins=[]),
        )
        mocker.patch.object(app, "_should_compile", return_value=True)
        mocker.patch.object(
            app, "_write_stateful_pages_marker", side_effect=OSError("disk full")
        )
        manifest = disk_cache._manifest_path()
        manifest.write_text("{}")
        with pytest.raises(OSError, match="disk full"):
            compiler.compile_app(app, use_rich=False)
        assert not manifest.exists()


def test_inventory_rejects_damaged_record(tmp_path):
    """Broken output names and hashes fail closed like missing artifacts."""
    inventory = {}
    output = tmp_path / "root.jsx"
    publication.publish({output: "valid"}, inventory)
    record = inventory[str(output)]
    assert not publication.valid({str(output): record[1:]})
    assert not publication.valid({str(tmp_path / "broken\0path"): record})


def test_existing_page_inventory_checks_bytes_before_trusting_metadata(
    tmp_path, monkeypatch
):
    """Importing a page from disk must not bless a stale artifact with a new digest."""
    from reflex_base.plugins import CompileContext, PageContext

    import reflex as rx

    monkeypatch.setenv("REFLEX_WEB_WORKDIR", str(tmp_path))
    page = tmp_path / "route.jsx"
    page.write_text("stale")
    ctx = PageContext(
        name="page",
        route="/page",
        root_component=rx.el.div(),
        output_path=str(page),
        output_code="fresh",
    )
    build = CompileContext(pages=[], compiled_pages={ctx.route: ctx})
    inventory = publication.existing_pages(build)
    assert not publication.valid(inventory)
    page.write_text("fresh")
    assert publication.valid(inventory)
