"""Tests for the per-page dependency graph used by the incremental compile cache."""

import builtins
import gc
import importlib
import io
import os
import py_compile
import sys
import weakref
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, cast

import pytest

from reflex.compiler import page_cache


@pytest.mark.parametrize(
    "record",
    [
        "widgets-1.0.dist-info/RECORD",
        "widgets-1.0.dist-info/METADATA",
        "widgets.egg-info/PKG-INFO",
        "widgets.egg-info",
    ],
)
def test_installed_packages_track_record_contents(tmp_path, monkeypatch, record):
    """In-place metadata edits matter, but a timestamp change alone does not."""
    path = tmp_path / record
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("first")
    monkeypatch.setattr(sys, "path", [str(tmp_path)])
    original = page_cache.installed_packages()

    path.write_text("second")
    updated = page_cache.installed_packages()
    assert updated != original

    touched = path.stat().st_mtime_ns + 2_000_000_000
    os.utime(path, ns=(touched, touched))
    assert page_cache.installed_packages() == updated


def test_installed_packages_follow_import_precedence(tmp_path, monkeypatch):
    """Changing which copy of the same package wins changes the build."""
    paths = [tmp_path / "first", tmp_path / "second"]
    for site in paths:
        info = site / "widgets-1.0.dist-info"
        info.mkdir(parents=True)
        (info / "RECORD").write_text(f"widgets.py,sha256={site.name},42\n")
    monkeypatch.setattr(sys, "path", [str(path) for path in paths])
    original = page_cache.installed_packages()
    sys.path.reverse()
    assert page_cache.installed_packages() != original


def test_under_roots_matches_only_real_ancestors(tmp_path):
    root = tmp_path / "app"
    roots = [root]
    assert page_cache.under_roots(root, roots)
    assert page_cache.under_roots(root / "pages" / "index.py", roots)
    # A sibling sharing the root's string prefix is NOT under it.
    assert not page_cache.under_roots(tmp_path / "app_extra" / "m.py", roots)
    assert not page_cache.under_roots(tmp_path / "other.py", roots)
    # The root's own parent is not under it either.
    assert not page_cache.under_roots(tmp_path, roots)


def test_class_module_file_respects_each_project_root(tmp_path, monkeypatch):
    """A class excluded in one project can be a dependency in another."""
    module = ModuleType("review_class_roots")
    module.__file__ = str(tmp_path / "component.py")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    cls = type("RootScoped", (), {"__module__": module.__name__})
    assert page_cache._class_module_file(cls, (tmp_path / "other",)) is None
    assert page_cache._class_module_file(cls, (tmp_path,)) == Path(module.__file__)


def test_class_lookup_releases_generated_classes(tmp_path, monkeypatch):
    """A cached module path must not keep a discarded compile's classes alive."""
    module = ModuleType("ephemeral_widgets")
    module.__file__ = str(tmp_path / "widgets.py")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    cls = type("Widget", (), {"__module__": module.__name__})
    reference = weakref.ref(cls)
    assert page_cache._class_module_file(cls, (tmp_path,)) == Path(module.__file__)
    del cls
    gc.collect()
    assert reference() is None


def test_memo_body_class_is_a_page_dependency(tmp_path, monkeypatch):
    """A snapshot wrapper can hide a first-party class from the page tree."""
    module = ModuleType("snapshot_widgets")
    module.__file__ = str(tmp_path / "widgets.py")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    cls = type("Widget", (), {"__module__": module.__name__})
    page = SimpleNamespace(
        root_component=object(),
        memo_uses={("Widget", None): SimpleNamespace(component=cls())},
        source_files=set(),
    )
    assert page_cache.page_dependency_files(
        cast(Any, page), None, {}, root=tmp_path
    ) == {module.__file__}


def test_loaded_modules_reuse_resolution_and_discover_new_modules(
    tmp_path, monkeypatch
):
    """Cache stable module paths without missing imports or changes to roots."""
    source = tmp_path / "cached_module.py"
    source.write_text("VALUE = 1\n")
    module = ModuleType("cached_review_module")
    module.__file__ = str(source)
    monkeypatch.setitem(sys.modules, module.__name__, module)
    original = Path.resolve
    resolutions = []

    def resolve(path, *args, **kwargs):
        """Count resolutions of the test module's source file.

        Returns:
            The resolved path.
        """
        if path == source:
            resolutions.append(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", resolve)
    assert page_cache.first_party_modules((tmp_path,)) == {module.__name__: str(source)}
    added = ModuleType("new_review_module")
    added.__file__ = str(tmp_path / "added.py")
    monkeypatch.setitem(sys.modules, added.__name__, added)
    assert page_cache.first_party_modules((tmp_path,)) == {
        module.__name__: str(source),
        added.__name__: added.__file__,
    }
    assert len(resolutions) == 1
    assert page_cache.first_party_modules((tmp_path / "other",)) == {}


def _prepare_runtime_module(root, monkeypatch, module_name, *, import_root=None):
    """Create a temporary module and make it importable.

    Args:
        root: Directory where the module file is written.
        monkeypatch: Pytest monkeypatch fixture.
        module_name: Name of the module to create.
        import_root: Directory added to ``sys.path``. Defaults to ``root``.

    Returns:
        The created module file path.
    """
    module_file = root / f"{module_name}.py"
    module_file.write_text("VALUE = 1\n")
    monkeypatch.syspath_prepend(str(import_root or root))
    sys.modules.pop(module_name, None)
    importlib.invalidate_caches()
    return module_file


def _forget_modules(*module_names):
    """Remove temporary modules imported by a test."""
    for module_name in module_names:
        sys.modules.pop(module_name, None)


def _global_inputs(root: Path, pages: Any = None) -> dict[str, str | None]:
    """Digest every global input as the manifest records it.

    Args:
        root: The project root.
        pages: The page definitions, as barriers.

    Returns:
        Each global input label mapped to its content digest (None if absent).
    """
    import hashlib

    return {
        label: hashlib.sha256(Path(path).read_bytes()).hexdigest()
        if Path(path).is_file()
        else None
        for label, path in page_cache.global_input_paths(root, pages=pages).items()
    }


def test_global_inputs_tracks_global_files(tmp_path):
    (tmp_path / "rxconfig.py").write_text("config = 1\n")
    (tmp_path / "other.py").write_text("x = 1\n")
    epoch = _global_inputs(tmp_path)
    # editing a non-global file does NOT change the epoch
    (tmp_path / "other.py").write_text("x = 2\n")
    assert _global_inputs(tmp_path) == epoch
    # editing a genuinely-global file (rxconfig.py) DOES
    (tmp_path / "rxconfig.py").write_text("config = 2\n")
    assert _global_inputs(tmp_path) != epoch


def test_global_inputs_track_the_minify_config(tmp_path):
    """Its ids are the names every page compiles, read once per process."""
    import hashlib

    assert _global_inputs(tmp_path)["minify.json"] is None
    (tmp_path / "minify.json").write_text('{"version": 1}')
    assert (
        _global_inputs(tmp_path)["minify.json"]
        == hashlib.sha256(b'{"version": 1}').hexdigest()
    )


def test_global_inputs_tracks_app_entrypoint(tmp_path, monkeypatch):
    """Editing the app entrypoint (theme/app_wraps live there) bumps the epoch.

    App-wide config is configured where ``rx.App`` is built, not in any page's
    dependency set, so without this an edit to it would leave every page a hit
    and the reused on-disk app root / contexts / theme stale.
    """
    (tmp_path / "rxconfig.py").write_text("config = 1\n")
    entrypoint = (tmp_path / "myapp.py").resolve()
    entrypoint.write_text("app = rx.App(theme=light)\n")
    monkeypatch.setattr(
        page_cache, "_app_entrypoint_file", lambda root=None: entrypoint
    )
    epoch = _global_inputs(tmp_path)
    # editing the app entrypoint DOES change the epoch
    entrypoint.write_text("app = rx.App(theme=dark)\n")
    assert _global_inputs(tmp_path) != epoch


def test_app_entrypoint_file_resolution(tmp_path, monkeypatch):
    import sys

    monkeypatch.setattr(
        "reflex.config.get_config", lambda: SimpleNamespace(module="fake_entry_mod")
    )
    mod = ModuleType("fake_entry_mod")
    monkeypatch.setitem(sys.modules, "fake_entry_mod", mod)

    # no __file__ on the module -> None
    assert page_cache._app_entrypoint_file(root=tmp_path) is None

    # a file under the project root -> resolved
    entry = tmp_path / "myapp" / "myapp.py"
    entry.parent.mkdir()
    entry.write_text("app = 1\n")
    mod.__file__ = str(entry)
    assert page_cache._app_entrypoint_file(root=tmp_path) == entry.resolve()

    # a file outside the project root -> None (not a project input)
    outside = tmp_path.parent / "elsewhere.py"
    mod.__file__ = str(outside)
    assert page_cache._app_entrypoint_file(root=tmp_path) is None


def test_app_dependency_files_keeps_config_excludes_pages(tmp_path, monkeypatch):
    """The entrypoint's config closure, with page modules as traversal barriers.

    entry imports a config-only ``theme.py`` and a page; the page imports a view
    and (also) theme. The result must keep entry + theme (theme is reached from
    the entrypoint directly, even though a page imports it too) and exclude the
    page module and its view (tracked per page).
    """
    entry = tmp_path / "myapp.py"
    theme = tmp_path / "theme.py"
    page = tmp_path / "pages" / "index.py"
    view = tmp_path / "components" / "hero.py"
    graph = {
        str(entry): {str(theme), str(page)},
        str(page): {str(view), str(theme)},
        str(theme): set(),
        str(view): set(),
    }
    monkeypatch.setattr(page_cache, "_app_entrypoint_file", lambda root=None: entry)
    monkeypatch.setattr(page_cache, "build_import_graph", lambda root: graph)
    monkeypatch.setattr(
        page_cache, "_component_source_files", lambda comp, root: {str(page)}
    )

    result = page_cache.app_dependency_files(
        [SimpleNamespace(component=object())], root=tmp_path
    )
    assert result == {str(entry), str(theme)}


def test_global_inputs_excludes_page_modules(tmp_path, monkeypatch):
    """A page-module edit keeps the epoch (incremental); an app-config edit bumps it."""
    (tmp_path / "rxconfig.py").write_text("c = 1\n")
    entry = tmp_path / "myapp.py"
    entry.write_text("app = 1\n")
    theme = tmp_path / "theme.py"
    theme.write_text("t = 1\n")
    page = tmp_path / "index.py"
    page.write_text("p = 1\n")
    graph = {str(entry): {str(theme), str(page)}, str(page): set(), str(theme): set()}
    monkeypatch.setattr(page_cache, "_app_entrypoint_file", lambda root=None: entry)
    monkeypatch.setattr(page_cache, "build_import_graph", lambda root: graph)
    monkeypatch.setattr(
        page_cache, "_component_source_files", lambda comp, root: {str(page)}
    )
    pages = [SimpleNamespace(component=object())]

    epoch = _global_inputs(tmp_path, pages)
    # editing a page module does NOT change the epoch (tracked per page instead)
    page.write_text("p = 2\n")
    assert _global_inputs(tmp_path, pages) == epoch
    # editing app-level config the entrypoint imports (theme) DOES
    theme.write_text("t = 2\n")
    assert _global_inputs(tmp_path, pages) != epoch


def test_global_inputs_hashes_only_app_dependency_closure(tmp_path, monkeypatch):
    """Unrelated first-party modules do not make the app epoch coarse."""
    entry = tmp_path / "myapp.py"
    theme = tmp_path / "theme.py"
    unrelated = tmp_path / "unrelated.py"
    for path, code in (
        (entry, "import theme\n"),
        (theme, "t = 1\n"),
        (unrelated, "x = 1\n"),
    ):
        path.write_text(code)
    graph = {str(entry): {str(theme)}, str(theme): set(), str(unrelated): set()}
    monkeypatch.setattr(page_cache, "_app_entrypoint_file", lambda root=None: entry)
    monkeypatch.setattr(page_cache, "build_import_graph", lambda root: graph)

    epoch = _global_inputs(tmp_path, [SimpleNamespace(component=object())])
    unrelated.write_text("x = 2\n")
    assert _global_inputs(tmp_path, [SimpleNamespace(component=object())]) == epoch
    theme.write_text("t = 2\n")
    assert _global_inputs(tmp_path, [SimpleNamespace(component=object())]) != epoch


def test_app_dependency_files_skips_graph_without_entrypoint(tmp_path, monkeypatch):
    monkeypatch.setattr(page_cache, "_app_entrypoint_file", lambda root=None: None)

    def fail_first_party_modules(roots):
        msg = "module map should not be built without an entrypoint"
        raise AssertionError(msg)

    monkeypatch.setattr(page_cache, "first_party_modules", fail_first_party_modules)

    assert page_cache.app_dependency_files(root=tmp_path) == set()


def test_app_dependency_files_tracks_dynamic_import_config_read(tmp_path, monkeypatch):

    from reflex.utils import prerequisites

    entry = tmp_path / "myapp.py"
    dynamic = tmp_path / "dynamic_theme.py"
    config_file = tmp_path / "theme.json"
    entry.write_text(
        "import importlib\ntheme = importlib.import_module('dynamic_theme').THEME\n"
    )
    dynamic.write_text(
        "from pathlib import Path\nTHEME = Path('theme.json').read_text()\n"
    )
    config_file.write_text('"light"\n')
    config = SimpleNamespace(
        module="myapp",
        app_module=None,
        _app_name_is_valid=True,
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setenv("REFLEX_COMPILE_CACHE", "1")
    monkeypatch.setattr(prerequisites, "get_config", lambda: config)
    monkeypatch.setattr("reflex.config.get_config", lambda: config)
    _forget_modules("myapp", "dynamic_theme")

    try:
        prerequisites.get_app()
        deps = page_cache.app_dependency_files(root=tmp_path)
        epoch = _global_inputs(tmp_path)

        config_file.write_text('"dark"\n')
    finally:
        _forget_modules("myapp", "dynamic_theme")

    assert str(dynamic.resolve()) in deps
    assert str(config_file.resolve()) in deps
    assert _global_inputs(tmp_path) != epoch


def test_app_dependency_files_subtracts_pages_from_app_import_reads(
    tmp_path, monkeypatch
):

    from reflex.utils import prerequisites

    entry = tmp_path / "myapp.py"
    theme = tmp_path / "theme.py"
    page = tmp_path / "page.py"
    view = tmp_path / "view.py"
    entry.write_text("import theme\nfrom page import index\napp_theme = theme.THEME\n")
    theme.write_text("THEME = 'light'\n")
    page.write_text("from view import render\n\ndef index():\n    return render()\n")
    view.write_text("def render():\n    return 'view'\n")
    config = SimpleNamespace(
        module="myapp",
        app_module=None,
        _app_name_is_valid=True,
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setenv("REFLEX_COMPILE_CACHE", "1")
    monkeypatch.setattr(prerequisites, "get_config", lambda: config)
    monkeypatch.setattr("reflex.config.get_config", lambda: config)
    _forget_modules("myapp", "theme", "page", "view")

    try:
        prerequisites.get_app()
        pages = [SimpleNamespace(component=sys.modules["page"].index)]
        deps = page_cache.app_dependency_files(pages, root=tmp_path)
    finally:
        _forget_modules("myapp", "theme", "page", "view")

    assert deps == {str(entry.resolve()), str(theme.resolve())}


def test_record_reads_tracks_executed_importlib_import(tmp_path, monkeypatch):
    module_name = "runtime_import_dep_for_page_cache"
    module_file = _prepare_runtime_module(tmp_path, monkeypatch, module_name)
    page_cache.enable_read_tracking(root=tmp_path)

    try:
        with page_cache.record_reads() as reads:
            importlib.import_module(module_name)
    finally:
        _forget_modules(module_name)

    assert str(module_file.resolve()) in reads


def test_record_reads_tracks_executed_builtin_import(tmp_path, monkeypatch):
    package = tmp_path / "runtime_import_pkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    child = package / "child.py"
    child.write_text("VALUE = 1\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    _forget_modules("runtime_import_pkg", "runtime_import_pkg.child")
    importlib.invalidate_caches()
    page_cache.enable_read_tracking(root=tmp_path)

    try:
        with page_cache.record_reads() as reads:
            __import__("runtime_import_pkg.child", globals=globals(), locals=locals())
    finally:
        _forget_modules("runtime_import_pkg", "runtime_import_pkg.child")

    assert str(child.resolve()) in reads


def test_read_tracking_root_change_invalidates_module_cache(tmp_path, monkeypatch):
    """Recording a module under one root must not leak into another root.

    The module-file cache is keyed by the raw ``__file__`` value (the hot path
    for every import statement), so switching recorder roots relies on
    ``enable_read_tracking`` clearing it.
    """
    root_a = tmp_path / "app_a"
    root_a.mkdir()
    root_b = tmp_path / "app_b"
    root_b.mkdir()
    module_name = "root_change_runtime_dep"
    module_file = _prepare_runtime_module(root_a, monkeypatch, module_name)
    page_cache.enable_read_tracking(root=root_a)

    try:
        with page_cache.record_reads() as reads_a:
            importlib.import_module(module_name)
        assert str(module_file.resolve()) in reads_a

        page_cache.enable_read_tracking(root=root_b)
        with page_cache.record_reads() as reads_b:
            importlib.import_module(module_name)
        assert str(module_file.resolve()) not in reads_b
    finally:
        _forget_modules(module_name)


def test_read_hooks_are_scoped_to_recording_even_on_failure(tmp_path, mocker):
    """Nested recorders isolate their reads and restore the host's import and I/O hooks."""
    original = (builtins.__import__, builtins.open, io.open, os.scandir, os.listdir)
    had_local_exists = "exists" in vars(Path)
    outer_path = tmp_path / "page.md"
    inner_path = tmp_path / "content.md"
    outer_path.write_text("page")
    inner_path.write_text("content")
    recorded = mocker.spy(page_cache, "_record_read")
    page_cache.enable_read_tracking(tmp_path)
    with pytest.raises(RuntimeError), page_cache.record_reads() as outer:
        with page_cache.record_reads() as inner:
            assert inner_path.read_text() == "content"
        assert inner == {str(inner_path)}
        assert outer_path.read_bytes() == b"page"
        raise RuntimeError
    assert outer == {str(outer_path)}
    assert ("exists" in vars(Path)) == had_local_exists
    assert (
        builtins.__import__,
        builtins.open,
        io.open,
        os.scandir,
        os.listdir,
    ) == original
    assert recorded.call_args_list == [mocker.call(inner_path), mocker.call(outer_path)]


def test_record_reads_tracks_path_open(tmp_path):
    """``Path.open`` calls ``io.open`` directly, bypassing the ``builtins.open``
    patch, so it must be patched itself for data reads to be recorded.
    """
    page_cache.enable_read_tracking(root=tmp_path)
    data = tmp_path / "content.md"
    data.write_text("hello")

    with page_cache.record_reads() as reads, data.open() as f:
        f.read()

    assert str(data.resolve()) in reads


def test_record_reads_ignores_path_open_writes(tmp_path):
    page_cache.enable_read_tracking(root=tmp_path)
    out = tmp_path / "out.md"

    with page_cache.record_reads() as reads, out.open("w") as f:
        f.write("x")

    assert str(out.resolve()) not in reads


def test_record_reads_ignores_unexecuted_import(tmp_path, monkeypatch):
    module_name = "uncalled_runtime_import_dep"
    module_file = _prepare_runtime_module(tmp_path, monkeypatch, module_name)
    page_cache.enable_read_tracking(root=tmp_path)

    def import_if_called():
        return importlib.import_module(module_name)

    with page_cache.record_reads() as reads:
        pass

    assert import_if_called
    assert str(module_file.resolve()) not in reads
    assert module_name not in sys.modules


def test_record_reads_no_recursion_when_recorder_import_triggers_import(
    tmp_path, monkeypatch
):
    """Recorder-internal imports must not re-enter dependency tracking."""
    module_name = "recorder_reentry_dep"
    module_file = _prepare_runtime_module(tmp_path, monkeypatch, module_name)
    page_cache.enable_read_tracking(root=tmp_path)

    real_absolute = Path.absolute

    def absolute_with_lazy_import(self: Path):
        __import__("ntpath")
        return real_absolute(self)

    monkeypatch.setattr(Path, "absolute", absolute_with_lazy_import)

    try:
        with page_cache.record_reads() as reads:
            importlib.import_module(module_name)
    finally:
        _forget_modules(module_name)

    assert str(module_file.resolve()) in reads
    assert not any("ntpath" in read for read in reads)


def test_record_reads_imports_only_project_modules(tmp_path):
    page_cache.enable_read_tracking(root=tmp_path)

    with page_cache.record_reads() as reads:
        importlib.import_module("json")

    assert reads == set()


def test_record_reads_tracks_symlinked_project_import(tmp_path, monkeypatch):
    import pytest

    root = tmp_path / "app"
    root.mkdir()
    module_name = "symlinked_runtime_dep"
    linked_root = tmp_path / "linked_app"
    try:
        linked_root.symlink_to(root, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable: {exc}")
    module_file = _prepare_runtime_module(
        root, monkeypatch, module_name, import_root=linked_root
    )
    page_cache.enable_read_tracking(root=root)

    try:
        with page_cache.record_reads() as reads:
            importlib.import_module(module_name)
    finally:
        _forget_modules(module_name)

    assert str(module_file.resolve()) in reads


def test_used_state_files_from_output_and_memos(tmp_path, mocker):
    """Index shared memo bodies once per build and keep conservative fallbacks."""
    sources = page_cache.PageSources(tmp_path)
    direct = tmp_path / "state.py"
    nested = tmp_path / "memo.py"
    other = tmp_path / "other.py"
    state_index = {
        "reflex___state_s": direct,
        "reflex___state_m": nested,
        "reflex___state_o": other,
    }
    page = cast(Any, SimpleNamespace(output_code="reflex___state_s.x", memo_uses={}))
    assert sources.used_state_files(page, state_index) == {direct}
    memo = mocker.Mock()
    memo.component.render.return_value = {"contents": "reflex___state_m.y"}
    page.memo_uses["shared", None] = memo
    assert sources.used_state_files(page, state_index) == {direct, nested}
    page.output_code = "no state"
    assert sources.used_state_files(page, state_index) == {nested}
    memo.component.render.assert_called_once_with()
    memo.component.render.side_effect = RuntimeError()
    assert page_cache.PageSources(tmp_path).used_state_files(page, state_index) == {
        direct,
        nested,
        other,
    }


def test_used_state_files_finds_a_renamed_state(temp_minify_json, monkeypatch):
    """A state the name resolver renames is still traced to its module.

    The page reads a renamed state's context into ``$rx_<name>``, which no
    longer starts with the default ``reflex___state`` path.
    """
    from reflex.minify import StateEntry
    from tests.units.minify_helpers import install_config, set_minify_modes

    source = temp_minify_json / "renamed_state.py"
    source.write_text(
        "from reflex.state import BaseState\n\n"
        "class RenamedRoot(BaseState):\n"
        "    value: int = 0\n"
    )
    set_minify_modes(monkeypatch, states=True)
    install_config(
        states={"cache_renamed_state.RenamedRoot": StateEntry(id="b", parent=None)}
    )
    module = ModuleType("cache_renamed_state")
    module.__file__ = str(source)
    monkeypatch.setitem(sys.modules, module.__name__, module)
    exec(compile(source.read_text(), str(source), "exec"), module.__dict__)
    value = str(module.RenamedRoot.value)
    assert value == "$rx_b.value_rx_state_"

    state_index = page_cache.state_dependency_index(temp_minify_json)
    page = cast(Any, SimpleNamespace(output_code=f"jsx({value})", memo_uses={}))
    assert page_cache.PageSources(temp_minify_json).used_state_files(
        page, state_index
    ) == {source.resolve()}


def test_windows_stat_and_fstat_agree_on_file_identity(monkeypatch):
    """Windows stat can report creation time where fstat reports change time."""
    monkeypatch.setattr(page_cache, "sys", SimpleNamespace(platform="win32"))
    common = {"st_mtime_ns": 17, "st_size": 9, "st_birthtime_ns": 4, "st_ino": 2}
    opened = SimpleNamespace(**common, st_ctime_ns=15)
    named = SimpleNamespace(**common, st_ctime_ns=4)
    assert page_cache._metadata(cast(os.stat_result, opened)) == (17, 9, 4, 2)
    assert page_cache._metadata(cast(os.stat_result, named)) == (17, 9, 4, 2)


@pytest.mark.parametrize(
    ("platform", "tick_ns"), [("win32", 16_000_000), ("linux", 10_000_000)]
)
def test_racy_edit_within_one_clock_tick(monkeypatch, platform, tick_ns):
    """The filesystem clock can lag the wall clock by one timer tick."""
    monkeypatch.setattr(page_cache, "sys", SimpleNamespace(platform=platform))
    start = 1_750_000_000_123_400_000
    monkeypatch.setattr(page_cache, "_compile_start_ns", start)
    assert page_cache._is_racy(start - tick_ns)
    assert not page_cache._is_racy(start - tick_ns - 1)


def test_windows_checks_content_without_watcher_events(tmp_path, monkeypatch):
    """Windows creation time cannot distinguish two in-place file versions."""
    path = tmp_path / "page.py"
    path.write_text("def page(): return 1")
    name = str(path)
    dep = name + page_cache.SLICE_SEPARATOR + "page"
    files = {}
    for key in (name, dep):
        entry = page_cache.file_entry(key)
        assert entry is not None
        files[key] = entry
    metadata = page_cache._stat_key(path)
    path.write_text("def page(): return 2")
    monkeypatch.setattr(page_cache, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(page_cache, "_stat_key", lambda _: metadata)
    validator = page_cache.FileValidator(files)
    assert validator.changed(name)
    assert validator.changed(dep)


def test_file_validator_is_stat_first(tmp_path, monkeypatch):
    """Unchanged files are recognised from their stat key without being read."""
    f = tmp_path / "dep.py"
    f.write_text("x = 1\n")
    entry = page_cache.file_entry(str(f))
    assert entry is not None
    files = {str(f): entry}

    reads = 0
    original = page_cache.file_entry

    def counting(path):
        nonlocal reads
        reads += 1
        return original(path)

    monkeypatch.setattr(page_cache, "file_entry", counting)
    v = page_cache.FileValidator(files, changed_hint=set())
    assert v.changed(str(f)) is False
    assert reads == 0  # stat matched, never read
    assert v.unchanged([str(f)]) is True  # memoized, still no read
    assert reads == 0

    # Touched with identical content: hashed once, unchanged, entry refreshed.
    bumped = f.stat().st_mtime_ns + 1_000_000_000
    os.utime(f, ns=(bumped, bumped))
    v = page_cache.FileValidator(files)
    assert v.changed(str(f)) is False
    assert reads == 1
    assert v.refreshed[str(f)][1] == bumped

    # Same size, different content, distinct mtime: the hash decides.
    f.write_text("x = 2\n")
    os.utime(f, ns=(bumped, bumped))
    v = page_cache.FileValidator(files)
    assert v.changed(str(f)) is True
    # Unknown or missing files always count as changed.
    assert v.changed(str(tmp_path / "missing.py")) is True
    files[str(tmp_path / "gone.py")] = ["h", 1, 1]
    assert page_cache.FileValidator(files).changed(str(tmp_path / "gone.py")) is True


def test_import_names_parse_cache_skips_unchanged_files(tmp_path, monkeypatch):
    mod = tmp_path / "mod_a.py"
    mod.write_text("import os\nfrom pathlib import Path\n")
    page_cache._import_names_cache.clear()

    parses = 0
    import ast

    original = ast.parse

    def counting(*args, **kwargs):
        nonlocal parses
        parses += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(ast, "parse", counting)
    names = page_cache._module_import_names(str(mod), "mod_a")
    assert names == ["os", "pathlib", "pathlib.Path"]
    assert parses == 1
    assert page_cache._module_import_names(str(mod), "mod_a") == names
    assert parses == 1  # cached by stat key

    # The cache round-trips through its persisted form.
    exported = page_cache.export_import_names_cache()
    page_cache._import_names_cache.clear()
    page_cache.load_import_names_cache(exported)
    assert page_cache._module_import_names(str(mod), "mod_a") == names
    assert parses == 1
    # An edit re-parses.
    mod.write_text("import sys\n")
    assert page_cache._module_import_names(str(mod), "mod_a") == ["sys"]
    assert parses == 2


def test_first_party_roots_include_hot_reload_include_paths(tmp_path, monkeypatch):
    from reflex_base.environment import environment

    sibling = tmp_path / "sibling_pkg"
    sibling.mkdir()
    # Relative to cwd: the env var's ":" delimiter cannot carry a Windows
    # drive-letter path.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(environment.REFLEX_HOT_RELOAD_INCLUDE_PATHS.name, sibling.name)
    roots = page_cache.first_party_roots(tmp_path)
    assert roots == (tmp_path.resolve(), sibling.resolve())

    # A module under the include path is first-party for dependency tracking.
    page_cache.enable_read_tracking(root=tmp_path)
    module_file = sibling / "helper.py"
    module_file.write_text("VALUE = 1\n")
    assert page_cache._recordable_module_file(str(module_file)) == str(
        module_file.resolve()
    )
    assert page_cache._recordable_module_file(str(tmp_path / ".venv" / "x.py")) is None


def test_page_dependency_files_closes_over_dynamic_imports(tmp_path, monkeypatch):
    """A module imported at evaluation time brings its own import closure.

    The helper may already be loaded (an earlier page imported it), so its own
    imports never re-execute under the recorder; the graph supplies them.
    """
    helper = _prepare_runtime_module(tmp_path, monkeypatch, "dyn_helper_for_closure")
    leaf = _prepare_runtime_module(tmp_path, monkeypatch, "dyn_leaf_for_closure")
    helper.write_text("import dyn_leaf_for_closure\n")
    try:
        importlib.import_module("dyn_helper_for_closure")
        page_cache.clear_import_graph()
        page_ctx = SimpleNamespace(
            root_component=SimpleNamespace(children=[]),
            output_code="",
            memo_uses={},
            source_files={str(helper.resolve())},
        )
        deps = page_cache.page_dependency_files(
            cast(Any, page_ctx), lambda: None, {}, tmp_path
        )
    finally:
        _forget_modules("dyn_helper_for_closure", "dyn_leaf_for_closure")
        page_cache.clear_import_graph()

    assert str(helper.resolve()) in deps
    assert str(leaf.resolve()) in deps


def test_dynamic_import_records_parent_packages(tmp_path, monkeypatch):
    """Cached dynamic imports still depend on package initialization."""
    package = tmp_path / "review_dynamic_parent"
    package.mkdir()
    parent = package / "__init__.py"
    parent.write_text("VALUE = 1\n")
    child = package / "child.py"
    child.write_text("from . import VALUE\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    page_cache.enable_read_tracking(tmp_path)
    try:
        importlib.import_module("review_dynamic_parent.child")
        with page_cache.record_reads() as reads:
            importlib.import_module("review_dynamic_parent.child")
        assert {str(parent), str(child)} <= reads
    finally:
        _forget_modules("review_dynamic_parent", "review_dynamic_parent.child")


def test_package_relative_import_names(tmp_path):
    """Relative imports in package initializers resolve from that package."""
    source = tmp_path / "__init__.py"
    source.write_text("from . import helper\nfrom ..common import value\n")
    assert page_cache._module_import_names(str(source), "app.pages") == [
        "app.pages",
        "app.pages.helper",
        "app.common",
        "app.common.value",
    ]


def test_entrypoint_is_not_a_page_barrier(tmp_path, monkeypatch):
    """A page defined beside its App cannot hide app-wide configuration."""
    entry = tmp_path / "app.py"
    entry.write_text("THEME = 'dark'\n")
    monkeypatch.setattr(page_cache, "_app_entrypoint_file", lambda root: entry)
    monkeypatch.setattr(
        page_cache, "build_import_graph", lambda root: {str(entry): set()}
    )
    monkeypatch.setattr(
        page_cache, "_component_source_files", lambda component, root: {str(entry)}
    )
    assert str(entry) in page_cache.app_dependency_files(
        [SimpleNamespace(component=None)], tmp_path
    )


def test_missing_read_remains_a_dependency(tmp_path, monkeypatch):
    """A handled missing read must invalidate when its file later appears."""
    missing = str(tmp_path / "optional.json")
    monkeypatch.setattr(page_cache, "page_dependency_files", lambda *args: {missing})
    files = {}
    deps = page_cache.page_dependency_entries(
        cast(Any, None), None, {}, page_cache.file_entry, files, tmp_path
    )
    assert deps == [missing]
    Path(missing).write_text("{}")
    assert not page_cache.FileValidator(files).unchanged(deps)


@pytest.mark.parametrize("statement", ["import", "import_module"])
def test_import_time_reads_are_recorded_for_every_importer(
    tmp_path, monkeypatch, statement
):
    """A module's import-time reads are deps of each page that imports it.

    Only the first page's import executes the module; a later page gets the
    cached module and must still depend on what its execution read, which
    the read's attribution to the module provides.
    """
    data = tmp_path / "shared_data.json"
    data.write_text('{"title": "v1"}')
    helper = _prepare_runtime_module(tmp_path, monkeypatch, "review_shared_helper")
    helper.write_text(
        "import reflex as rx\nfrom pathlib import Path\n"
        f"TITLE = Path({str(data)!r}).read_text()\nrx._x.mark_volatile()\n"
    )
    page_cache.enable_read_tracking(tmp_path)
    page_reads = []
    try:
        for _ in range(2):
            with page_cache.record_reads() as reads:
                if statement == "import":
                    exec("import review_shared_helper", {})
                else:
                    importlib.import_module("review_shared_helper")
            page_reads.append(reads)
    finally:
        _forget_modules("review_shared_helper")
    helper_file = str(helper.resolve())
    assert [str(data) in reads for reads in page_reads] == [True, False]
    assert [helper_file in reads for reads in page_reads] == [True, True]
    assert page_cache._module_reads[helper_file] == {str(data), page_cache.VOLATILE_DEP}


def test_reads_behind_a_shared_cache_reach_every_dependent_page(tmp_path, monkeypatch):
    """A read a cached helper makes for the first page is a dep of every page.

    ``functools.cache`` (or a module-level loader) reads the file once per
    process, while evaluating the first page that calls it. The read is
    attributed to the helper's module, so a page whose import closure holds
    that module depends on the file even when its own evaluation read nothing.
    """
    posts = tmp_path / "posts.md"
    posts.write_text("v1")
    helper = _prepare_runtime_module(tmp_path, monkeypatch, "cached_posts_loader")
    helper.write_text(
        "import functools\nfrom pathlib import Path\n\n\n"
        "@functools.cache\ndef load_posts():\n"
        f"    return Path({str(posts)!r}).read_text()\n"
    )
    page_cache.enable_read_tracking(tmp_path)
    page_cache.clear_import_graph()
    try:
        module = importlib.import_module("cached_posts_loader")
        page_reads = []
        for _ in range(2):
            with page_cache.record_reads() as reads:
                module.load_posts()
            page_reads.append(reads)
        assert [str(posts) in reads for reads in page_reads] == [True, False]

        def blog_b():
            return module.load_posts()

        page_ctx = SimpleNamespace(
            root_component=SimpleNamespace(children=[]),
            output_code="",
            memo_uses={},
            source_files={str(helper.resolve())},
        )
        deps = page_cache.page_dependency_files(
            cast(Any, page_ctx), blog_b, {}, tmp_path
        )
    finally:
        _forget_modules("cached_posts_loader")
        page_cache.clear_import_graph()
    assert str(posts) in deps


def test_reads_are_attributed_to_the_first_party_caller(tmp_path, monkeypatch):
    """A read a library performs on a page's behalf belongs to the page's module."""
    data = tmp_path / "note.txt"
    data.write_text("hello")
    reader = _prepare_runtime_module(tmp_path, monkeypatch, "first_party_reader")
    reader.write_text(
        "import json\n\n\ndef load(path):\n    return json.load(open(path))\n"
    )
    data.write_text('{"a": 1}')
    page_cache.enable_read_tracking(tmp_path)
    try:
        module = importlib.import_module("first_party_reader")
        with page_cache.record_reads() as reads:
            module.load(str(data))
    finally:
        _forget_modules("first_party_reader")
    assert str(data) in reads
    assert page_cache._module_reads[str(reader.resolve())] == {str(data)}
    page_cache.forget_module_reads()
    assert not page_cache._module_reads


@pytest.mark.parametrize("api", ["io.open", "pkgutil", "getsource"])
def test_record_reads_tracks_stdlib_read_entry_points(tmp_path, monkeypatch, api):
    """Reads through ``io.open``, loaders and ``linecache`` are recorded."""
    import inspect
    import io
    import pkgutil

    package = tmp_path / "read_api_pkg"
    package.mkdir()
    (package / "__init__.py").write_text("def f():\n    return 1\n")
    (package / "data.md").write_text("# data")
    monkeypatch.syspath_prepend(str(tmp_path))
    _forget_modules("read_api_pkg")
    importlib.invalidate_caches()
    page_cache.enable_read_tracking(root=tmp_path)
    try:
        module = importlib.import_module("read_api_pkg")
        with page_cache.record_reads() as reads:
            if api == "io.open":
                with io.open(package / "data.md") as fh:  # noqa: UP020
                    fh.read()
            elif api == "pkgutil":
                pkgutil.get_data("read_api_pkg", "data.md")
            else:
                import linecache

                linecache.clearcache()
                inspect.getsource(module.f)
    finally:
        _forget_modules("read_api_pkg")
    expected = package / ("__init__.py" if api == "getsource" else "data.md")
    assert str(expected.resolve()) in reads


def test_mark_volatile_makes_the_page_miss_every_compile(tmp_path):
    """A volatile page records a dependency no file table can satisfy."""
    page_cache.enable_read_tracking(root=tmp_path)
    with page_cache.record_reads() as reads:
        page_cache.mark_volatile()
    assert reads == {page_cache.VOLATILE_DEP}

    page_ctx = SimpleNamespace(
        root_component=SimpleNamespace(children=[]),
        output_code="",
        memo_uses={},
        source_files=reads,
    )
    files = {}
    deps = page_cache.page_dependency_entries(
        cast(Any, page_ctx), lambda: None, {}, page_cache.file_entry, files, tmp_path
    )
    assert page_cache.VOLATILE_DEP in deps
    assert page_cache.VOLATILE_DEP not in files
    assert not page_cache.FileValidator(files).unchanged(deps)
    page_cache.mark_volatile()  # a no-op outside a recorder


@pytest.mark.parametrize("location", ["assets", "venv_project"])
def test_reads_under_the_project_are_tracked_whatever_the_directory_names(
    tmp_path, location
):
    """Only parts below the project root decide the exclusion of a read."""
    root = tmp_path / ("venv" if location == "venv_project" else "app")
    data_dir = root / ("assets" if location == "assets" else "data")
    data_dir.mkdir(parents=True)
    data = data_dir / "note.txt"
    data.write_text("v1")
    page_cache.enable_read_tracking(root=root)
    with page_cache.record_reads() as reads:
        data.read_text()
    assert str(data.resolve()) in reads
    excluded = root / "node_modules" / "pkg" / "readme.md"
    excluded.parent.mkdir(parents=True)
    excluded.write_text("x")
    with page_cache.record_reads() as reads:
        excluded.read_text()
    assert reads == set()


def test_file_modified_during_the_compile_is_recorded_as_racy(tmp_path):
    """A dependency edited after the compile started always misses next time.

    The compile may have read the earlier content, so the manifest cannot
    vouch for the file (the racy-git rule).
    """
    data = tmp_path / "slow.txt"
    data.write_text("v2")
    with page_cache.record_app_import(tmp_path):
        pass
    data.write_text("v3")
    entry = page_cache.file_entry(str(data))
    assert entry == page_cache.RACY_ENTRY
    files = {str(data): page_cache.RACY_ENTRY}
    assert not page_cache.FileValidator(files).unchanged([str(data)])
    # Unchanged after the compile: a normal entry.
    stat = data.stat()
    start = page_cache._compile_start_ns
    assert start is not None
    os.utime(data, ns=(stat.st_atime_ns, start - 5_000_000_000))
    assert page_cache.file_entry(str(data)) != page_cache.RACY_ENTRY
    # A whole-second timestamp in the compile's first second is racy too.
    os.utime(data, ns=(stat.st_atime_ns, start - start % 1_000_000_000))
    assert page_cache.file_entry(str(data)) == page_cache.RACY_ENTRY


def test_entrypoint_digest_ignores_page_registrations_only(tmp_path):
    """Formatting, comments and top-level add_page calls do not change it."""
    entry = tmp_path / "entry_app.py"

    def digest(source: str) -> str | None:
        entry.write_text(source)
        return page_cache.entrypoint_digest(str(entry))

    base = digest(
        "import reflex as rx\nfrom .pages import a, b\n\napp = rx.App()\n"
        'app.add_page(a, route="/a")\n'
    )
    assert base is not None
    assert (
        digest(
            "import reflex as rx\nfrom .pages import a, b\n\n# pages\napp = rx.App()\n"
            'app.add_page(a, route="/a", title="A")\napp.add_page(b, route="/b")\n'
        )
        == base
    )
    assert (
        digest(
            "import reflex as rx\nfrom .pages import a, b\n\n"
            'app = rx.App(theme=rx.theme(accent_color="red"))\n'
            'app.add_page(a, route="/a")\n'
        )
        != base
    )
    assert digest("this is not python (") is None


def test_entrypoint_digest_counts_every_import(tmp_path):
    """Every import counts, even one used only to register a page."""
    entry = tmp_path / "entry_app.py"

    def digest(source: str) -> str | None:
        entry.write_text(source)
        return page_cache.entrypoint_digest(str(entry))

    base = digest(
        "import reflex as rx\nfrom .themes import dark as theme\n"
        "from .pages.a import a\n\napp = rx.App(theme=theme)\n"
        'app.add_page(a, route="/a")\n'
    )
    # Importing a page runs its module, which can configure the app.
    assert (
        digest(
            "import reflex as rx\nfrom .themes import dark as theme\n"
            "from .pages.a import a\nfrom .pages.b import b\n\n"
            'app = rx.App(theme=theme)\napp.add_page(a, route="/a")\n'
            'app.add_page(b, route="/b")\n'
        )
        != base
    )
    # The same App call with a theme imported from elsewhere is another app.
    assert (
        digest(
            "import reflex as rx\nfrom .themes import light as theme\n"
            "from .pages.a import a\n\napp = rx.App(theme=theme)\n"
            'app.add_page(a, route="/a")\n'
        )
        != base
    )


_SLICED_MODULE = """\
import reflex as rx
from .other import unused

TITLE = "t"


class PageState(rx.State):
    value: int = 0


def helper():
    return rx.text(TITLE)


def page_a():
    return rx.box(helper(), PageState.value)


def page_b():
    return rx.text("b")
"""


def _rewrite_module(path: Path, source: str) -> None:
    """Rewrite a module with a distinct modification time for the stat cache.

    Immediate same-size writes can retain their timestamp on Windows.

    Args:
        path: The existing module file.
        source: The replacement source.
    """
    stat = path.stat()
    path.write_text(source)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))


@pytest.mark.parametrize(
    ("old", "new", "changes"),
    [
        ('rx.text("b")', 'rx.text("b2")', False),
        ("\n\ndef page_b", "\n\n# a comment\ndef page_b", False),
        ("def page_b", "def unrelated():\n    return 1\n\n\ndef page_b", False),
        ("from .other import unused\n", "", True),
        ("rx.box(helper()", "rx.vstack(helper()", True),
        ("rx.text(TITLE)", "rx.heading(TITLE)", True),
        ('TITLE = "t"', 'TITLE = "u"', True),
        ("value: int = 0", "value: int = 1", True),
        ("from .other import unused\n", "from .other import *\n", True),
    ],
)
def test_function_slice_digest_covers_what_the_function_reads(
    tmp_path, old, new, changes
):
    """A page function's slice changes only with the code it can read.

    That is its own body, the module-level functions it calls (transitively),
    every class, and every statement that runs at import.
    """
    module = tmp_path / "sliced.py"
    module.write_text(_SLICED_MODULE)
    before = page_cache.function_slice_digest(str(module), "page_a")
    assert before is not None
    _rewrite_module(module, _SLICED_MODULE.replace(old, new, 1))
    after = page_cache.function_slice_digest(str(module), "page_a")
    assert (after != before) is changes


def test_function_slice_digest_keeps_code_reached_indirectly(tmp_path):
    """Code a decorator hands to import-time code stays in the slice."""
    module = tmp_path / "indirect.py"
    source = (
        "REG = []\n\n\ndef register(f):\n    REG.append(f)\n    return f\n\n\n"
        "@register\ndef widget():\n    return 1\n\n\n"
        "def page_a():\n    return [f() for f in REG]\n"
    )
    module.write_text(source)
    before = page_cache.function_slice_digest(str(module), "page_a")
    _rewrite_module(module, source.replace("return 1", "return 2"))
    assert page_cache.function_slice_digest(str(module), "page_a") != before


@pytest.mark.parametrize(
    "body",
    [
        # Names reached through globals() are invisible to the syntax tree.
        'globals()["widget"]()',
        'getattr(sys.modules[__name__], "widget")()',
        # The module's own source text and line numbers are not in the tree.
        "inspect.getsource(widget)",
        "sys._getframe().f_lineno",
    ],
)
def test_function_slice_falls_back_to_the_whole_file_for_computed_access(
    tmp_path, monkeypatch, body
):
    """A page reaching its module by a computed name depends on the whole file."""
    module = _prepare_runtime_module(tmp_path, monkeypatch, "computed_access_page")
    module.write_text(
        "import inspect\nimport sys\n\n\ndef widget():\n    return 1\n\n\n"
        f"def page_a():\n    return {body}\n"
    )
    assert page_cache.function_slice_digest(str(module), "page_a") is None
    page_cache.clear_import_graph()
    try:
        page_a = importlib.import_module("computed_access_page").page_a
        page_ctx = SimpleNamespace(
            root_component=SimpleNamespace(children=[]),
            output_code="",
            memo_uses={},
            source_files=set(),
        )
        deps = page_cache.page_dependency_files(
            cast(Any, page_ctx), page_a, {}, tmp_path
        )
    finally:
        _forget_modules("computed_access_page")
        page_cache.clear_import_graph()
    assert str(module.resolve()) in deps


def test_function_slice_digest_needs_a_top_level_function(tmp_path):
    """Only a module-level function has a slice."""
    module = tmp_path / "nested.py"
    module.write_text("def outer():\n    def inner():\n        return 1\n")
    assert page_cache.function_slice_digest(str(module), "inner") is None
    assert page_cache.function_slice_digest(str(tmp_path / "gone.py"), "x") is None


def test_entrypoint_digest_ignores_page_function_bodies(tmp_path):
    """A page defined beside its App is compared page by page, not globally."""
    entry = tmp_path / "entry_app.py"

    def digest(source: str) -> str | None:
        entry.write_text(source)
        return page_cache.entrypoint_digest(str(entry))

    source = (
        "import reflex as rx\n\n\ndef make_theme():\n    return rx.theme()\n\n\n"
        'def index():\n    return rx.text("a")\n\n\n'
        "app = rx.App(theme=make_theme())\n"
        'app.add_page(index, route="/")\n'
    )
    base = digest(source)
    assert base is not None
    assert digest(source.replace('rx.text("a")', 'rx.text("b")')) == base
    assert digest(source.replace("rx.theme()", "rx.theme(accent_color='red')")) != base


def test_page_dependency_files_track_the_page_function_slice(tmp_path, monkeypatch):
    """A page depends on its function's slice of its module, not the whole file."""
    module = _prepare_runtime_module(tmp_path, monkeypatch, "sliced_pages_module")
    module.write_text(_SLICED_MODULE.replace("from .other import unused\n", ""))
    try:
        page_a = importlib.import_module("sliced_pages_module").page_a
        page_cache.clear_import_graph()
        page_ctx = SimpleNamespace(
            root_component=SimpleNamespace(children=[]),
            output_code="",
            memo_uses={},
            source_files=set(),
        )
        deps = page_cache.page_dependency_files(
            cast(Any, page_ctx), page_a, {}, tmp_path
        )
    finally:
        _forget_modules("sliced_pages_module")
        page_cache.clear_import_graph()

    file = str(module.resolve())
    assert f"{file}{page_cache.SLICE_SEPARATOR}page_a" in deps
    assert file not in deps


def test_file_validator_compares_function_slices(tmp_path):
    """A slice dependency is stat-first and changes only with its slice."""
    module = tmp_path / "sliced.py"
    module.write_text(_SLICED_MODULE)
    dep = f"{module}{page_cache.SLICE_SEPARATOR}page_a"
    entry = page_cache.file_entry(dep)
    assert entry is not None
    files = {dep: entry}
    assert page_cache.FileValidator(files).unchanged([dep])
    module.write_text(_SLICED_MODULE.replace('rx.text("b")', 'rx.text("b2")'))
    validator = page_cache.FileValidator(files)
    assert validator.unchanged([dep])
    assert dep in validator.refreshed
    module.write_text(_SLICED_MODULE.replace("rx.box(", "rx.vstack("))
    assert not page_cache.FileValidator(files).unchanged([dep])
    assert page_cache.dep_file(dep) == str(module)
    assert page_cache.dep_file(str(module)) == str(module)


def test_read_tracking_root_change_forgets_import_reads(tmp_path, monkeypatch):
    """A cached module's import-time reads from one root never reach another."""
    root_a = tmp_path / "app_a"
    root_a.mkdir()
    data = root_a / "data.json"
    data.write_text("{}")
    module_name = "root_change_import_reads"
    _prepare_runtime_module(root_a, monkeypatch, module_name).write_text(
        f"from pathlib import Path\nDATA = Path({str(data)!r}).read_text()\n"
    )
    page_cache.enable_read_tracking(root=root_a)
    try:
        with page_cache.record_reads() as reads_a:
            importlib.import_module(module_name)
        assert str(data.resolve()) in reads_a
        page_cache.enable_read_tracking(root=tmp_path / "app_b")
        with page_cache.record_reads() as reads_b:
            importlib.import_module(module_name)
    finally:
        _forget_modules(module_name)
    assert str(data.resolve()) not in reads_b


def test_failed_import_keeps_its_reads(tmp_path, monkeypatch):
    """A page that handles a failed import still depends on what it read."""
    missing = tmp_path / "optional.json"
    module_name = "optional_data_helper"
    _prepare_runtime_module(tmp_path, monkeypatch, module_name).write_text(
        f"from pathlib import Path\nDATA = Path({str(missing)!r}).read_text()\n"
    )
    page_cache.enable_read_tracking(root=tmp_path)
    try:
        with page_cache.record_reads() as reads, pytest.raises(FileNotFoundError):
            importlib.import_module(module_name)
    finally:
        _forget_modules(module_name)
    assert str(missing.resolve()) in reads


@pytest.mark.parametrize(
    ("decorator", "inert"),
    [
        ("@rx.page(route='/x')", True),
        ("@rx.memo", True),
        ("@functools.cache", True),
        ("@functools.lru_cache(maxsize=4)", True),
        ("@registry.page", False),
        ("@cache", False),
    ],
)
def test_only_known_decorators_keep_a_function_out_of_other_slices(
    tmp_path, decorator, inert
):
    """A decorator of unknown origin may register the function it wraps."""
    module = tmp_path / "decorated.py"
    source = (
        f"{decorator}\ndef widget():\n    return 1\n\n\ndef page_a():\n    return 2\n"
    )
    module.write_text(source)
    before = page_cache.function_slice_digest(str(module), "page_a")
    _rewrite_module(module, source.replace("return 1", "return 3"))
    after = page_cache.function_slice_digest(str(module), "page_a")
    assert (after == before) is inert


def test_entrypoint_digest_tracks_class_bodies(tmp_path):
    """A class body runs at import, so it can configure the app."""
    entry = tmp_path / "entry_app.py"
    source = (
        "import reflex as rx\n\n\nclass Settings(Base):\n    color = 'red'\n\n\n"
        "app = rx.App()\n"
    )
    entry.write_text(source)
    before = page_cache.entrypoint_digest(str(entry))
    entry.write_text(source.replace("'red'", "'blue'"))
    assert page_cache.entrypoint_digest(str(entry)) != before


def test_function_slice_digest_counts_imports_no_definition_names(tmp_path):
    """An import counts for every slice, whether or not the code names it."""
    module = tmp_path / "unused_import.py"
    source = "from reflex import text as widget\n\n\ndef page_a():\n    return 1\n"
    module.write_text(source)
    before = page_cache.function_slice_digest(str(module), "page_a")
    module.write_text(source.replace("text as widget", "heading as widget"))
    os.utime(module, ns=(1, 1))
    assert page_cache.function_slice_digest(str(module), "page_a") != before


def test_hinted_file_rechecks_digest_and_source_caches(tmp_path, monkeypatch):
    """An OS event overrides even a fully matching stat and warmed AST caches."""
    source = tmp_path / "page.py"
    source.write_text("import one\ndef page(): return 'a'\n")
    file = str(source)
    dep = f"{file}::page"
    key = page_cache._stat_key(file)
    entries = {}
    for path in (file, dep):
        entry = page_cache.file_entry(path)
        assert entry is not None
        entries[path] = entry
    assert page_cache._module_import_names(file, "page") == ["one"]
    source.write_text("import two\ndef page(): return 'b'\n")
    monkeypatch.setattr(page_cache, "_stat_key", lambda path: key)
    validator = page_cache.FileValidator(entries, changed_hint={file})
    assert validator.changed(file)
    assert validator.changed(dep)
    assert page_cache._module_import_names(file, "page") == ["two"]


def test_replaced_file_with_preserved_timestamp(tmp_path):
    """A replacement can have the exact same size and mtime."""
    path = tmp_path / "data.md"
    path.write_text("old")
    entry = page_cache.file_entry(str(path))
    assert entry
    replacement = tmp_path / "new.md"
    replacement.write_text("new")
    os.utime(replacement, ns=(entry[1], entry[1]))
    replacement.replace(path)
    assert page_cache.FileValidator({str(path): entry}).changed(str(path))


def test_retargeted_read_keeps_logical_and_resolved_paths(tmp_path):
    """Retargeting a symlink changes a page even when the old file survives."""
    root = tmp_path.resolve()
    link = root / "content.md"
    first = root / "first"
    second = root / "second"
    first.write_text("old")
    second.write_text("new")
    try:
        link.symlink_to(first)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable: {exc}")
    page_cache.enable_read_tracking(root=root)
    with page_cache.record_reads() as reads:
        link.read_text()
    assert {str(link), str(first)} <= reads
    link.unlink()
    link.symlink_to(second)
    assert {str(link), str(second)} <= page_cache.changed_paths([link])


def test_retargeting_to_identical_content_refreshes_watch_inputs(tmp_path):
    """Follow later edits at the new target even when current contents match."""
    root = tmp_path.resolve()
    first, second, link = root / "first", root / "second", root / "data.csv"
    first.write_text("same")
    second.write_text("same")
    try:
        link.symlink_to(first)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable: {exc}")
    entry = page_cache.file_entry(str(link))
    assert entry
    link.unlink()
    link.symlink_to(second)
    validator = page_cache.FileValidator({str(link): entry})
    assert validator.changed(str(link))


def test_event_body_cutoff_preserves_frontend_contract(tmp_path):
    """Backend logic changes independently of signatures, decorators and defaults."""
    path = tmp_path / "counter.py"
    source = """import reflex as rx
class Counter(rx.State):
    value: int = 0
    @rx.event
    def increment(self, step: int):
        self.value += step

def index():
    return rx.button(Counter.value, on_click=Counter.increment(1))
"""

    def digests(text: str):
        path.write_text(text)
        return (
            page_cache.entrypoint_digest(str(path)),
            page_cache.function_slice_digest(str(path), "index"),
        )

    initial = digests(source)
    assert initial == digests(source.replace("+= step", "-= step"))
    for before, after in [
        ("step: int", "step: float"),
        ("@rx.event", "@custom"),
        ("int = 0", "int = 1"),
    ]:
        assert all(
            a != b
            for a, b in zip(
                initial, digests(source.replace(before, after)), strict=True
            )
        )


@pytest.mark.parametrize("imports_first", [True, False])
def test_one_parse_for_imports_entrypoint_and_page_slices(
    tmp_path, monkeypatch, imports_first
):
    """All consumers share syntax, retaining imports inside projected handlers."""
    import ast

    source = tmp_path / "combined.py"
    source.write_text("""import reflex as rx
class State(rx.State):
    @rx.event
    def change(self):
        from . import backend

def page():
    return rx.text("hello")
""")
    calls = []
    parse = ast.parse

    def track_parse(*args, **kwargs):
        calls.append(args[0])
        return parse(*args, **kwargs)

    monkeypatch.setattr(ast, "parse", track_parse)
    path = str(source)
    if imports_first:
        page_cache._module_import_names(path, "app.combined")
    assert page_cache.entrypoint_digest(path) is not None
    assert page_cache.function_slice_digest(path, "page") is not None
    assert page_cache._module_import_names(path, "app.combined") == [
        "reflex",
        "app",
        "app.backend",
    ]
    assert calls == [source.read_bytes()]


def test_recursive_and_transitive_function_slices(tmp_path):
    """A cycle shares its dependencies but cannot affect an independent route."""
    source = tmp_path / "recursive.py"
    code = """def even(n): return n == 0 or odd(n - 1)
def odd(n): return n > 0 and even(n - 1) and flag()
def flag(): return True
def page(): return even(2)
def other(): return "unrelated"
"""

    def digests():
        return {
            name: page_cache.function_slice_digest(str(source), name)
            for name in ("even", "odd", "page", "flag", "other")
        }

    source.write_text(code)
    before = digests()
    _rewrite_module(source, code.replace("True", "False"))
    after = digests()
    assert {name for name in before if before[name] != after[name]} == {
        "even",
        "odd",
        "flag",
        "page",
    }
    _rewrite_module(source, code.replace("True", "globals()"))
    assert digests() == {
        **dict.fromkeys(("even", "odd", "page", "flag")),
        "other": before["other"],
    }


def test_deep_helper_chain_has_no_recursion_limit(tmp_path):
    """Every upstream function sees an edit at the end of a long dependency chain."""
    path = tmp_path / "chain.py"
    chain = "".join(f"def f{i}(): return f{i + 1}()\n" for i in range(1500))
    path.write_text(chain + "def f1500(): return 0\n")
    initial = page_cache.function_slice_digest(str(path), "f0")
    assert initial is not None
    _rewrite_module(path, chain + "def f1500(): return 1\n")
    assert page_cache.function_slice_digest(str(path), "f0") != initial


@pytest.mark.parametrize("method", ["listdir", "scandir"])
def test_record_listing_uses_the_consumed_enumeration(tmp_path, mocker, method):
    """Observation must not make a second pass that could see different entries."""
    directory = tmp_path / "articles"
    directory.mkdir()
    item = directory / "item.csv"
    item.touch()
    page_cache.enable_read_tracking(tmp_path)
    scans = mocker.spy(os, "scandir")
    with page_cache.record_reads() as reads:
        if method == "scandir":
            with os.scandir(directory) as entries:
                names = [entry.name for entry in entries]
        else:
            names = os.listdir(directory)  # noqa: PTH208
    assert names == ["item.csv"]
    assert scans.call_count == (1 if method == "scandir" else 0)
    [(key, digest)] = reads.observed.items()
    assert page_cache.observation(key) == digest
    item.unlink()
    assert page_cache.observation(key) != digest


@pytest.mark.parametrize("method", ["listdir", "scandir"])
def test_observed_listing_bytes_and_missing_directory(tmp_path, method):
    """Presence and decoded names must revalidate for text and byte paths."""
    page_cache.enable_read_tracking(tmp_path)
    path = tmp_path / "some files"
    raw = os.fsencode(path)
    with page_cache.record_reads() as absent, pytest.raises(FileNotFoundError):
        getattr(os, method)(raw)
    [(key, missing)] = absent.observed.items()
    assert page_cache.observation(key) == missing
    path.mkdir()
    (path / "data.csv").touch()
    assert page_cache.observation(key) != missing
    with page_cache.record_reads() as present:
        if method == "listdir":
            assert os.listdir(raw) == [b"data.csv"]  # noqa: PTH208
        else:
            with os.scandir(raw) as entries:
                assert [entry.name for entry in entries] == [b"data.csv"]
    assert present.observed == {key: page_cache.observation(key)}


def test_abandoned_scandir_is_never_a_false_hit(tmp_path):
    """Closing early preserves native iteration behavior and requires rechecking."""
    page_cache.enable_read_tracking(tmp_path)
    (tmp_path / "one").touch()
    (tmp_path / "two").touch()
    with page_cache.record_reads() as reads:
        entries = os.scandir(tmp_path)
        first = next(entries)
        assert isinstance(first, os.DirEntry)
        entries.close()
        assert list(entries) == []
    [(key, partial)] = reads.observed.items()
    assert partial != page_cache.observation(key)


def test_installed_memo_source_skips_first_party_graph(tmp_path, mocker):
    """A memo outside the reload roots has no edges in the app import graph."""
    source = tmp_path / "external.py"
    source.write_text("VALUE = 1")
    app = tmp_path / "app"
    app.mkdir()
    discover = mocker.spy(page_cache, "first_party_modules")
    assert page_cache.module_py_dependencies(str(source), app) == {str(source)}
    discover.assert_not_called()


@pytest.mark.parametrize("load", ["import", "import_module"])
def test_failed_import_records_the_executed_helper(tmp_path, monkeypatch, load):
    """Code that raises during import can still determine a page's fallback output."""
    name = "rx_review_raising_module"
    helper = _prepare_runtime_module(tmp_path, monkeypatch, name)
    missing = tmp_path / "missing.json"
    helper.write_text(f"from pathlib import Path\nPath({str(missing)!r}).read_text()\n")
    # On a bytecode hit the loader does not read the helper's source.
    py_compile.compile(str(helper), doraise=True)
    page_cache.enable_read_tracking(tmp_path)
    with page_cache.record_reads() as reads, pytest.raises(FileNotFoundError):
        if load == "import":
            __import__(name)
        else:
            importlib.import_module(name)
    assert name not in sys.modules
    assert reads == {str(helper), str(missing)}


def test_first_party_listing_inside_python_prefix(tmp_path, monkeypatch):
    """A project under an interpreter prefix must retain its own directory inputs."""
    project = tmp_path / "app"
    project.mkdir()
    monkeypatch.setattr(page_cache, "_PYTHON_PREFIXES", (tmp_path,))
    page_cache.enable_read_tracking(project)
    with page_cache.record_reads() as reads:
        assert os.listdir(project) == []  # noqa: PTH208
    key = f"list:{project}"
    assert reads.observed == {key: page_cache.observation(key)}


def test_settings_skip_non_framework_environment_reads(tmp_path, monkeypatch, mocker):
    """Progress output must not hash terminal variables on every page."""
    page_cache.enable_read_tracking(tmp_path)
    monkeypatch.setenv("COLUMNS", "81")
    monkeypatch.setenv("REFLEX_COMPILE_CACHE", "1")
    fingerprint = mocker.spy(page_cache, "fingerprint")

    with page_cache.record_settings() as settings:
        assert os.getenv("COLUMNS") == "81"
        assert os.getenv("REFLEX_COMPILE_CACHE") == "1"
        assert os.getenv("REFLEX_COMPILE_CACHE") == "1"
        assert fingerprint.call_count == 1
        with page_cache.record_reads() as page:
            assert os.getenv("COLUMNS") == "81"
        assert os.getenv("COLUMNS") == "81"

    assert settings == {
        "env:REFLEX_COMPILE_CACHE": page_cache.observation("env:REFLEX_COMPILE_CACHE")
    }
    assert page.observed["env:COLUMNS"] == page_cache.observation("env:COLUMNS")


def test_environment_tracking_across_many_recorders(tmp_path, monkeypatch):
    """A specialized mapping lookup must keep seeing each page's recorder."""
    page_cache.enable_read_tracking(tmp_path)
    environ = os.environ
    original_type = type(environ)
    monkeypatch.setenv("PAGE_LOCALE", "first")
    monkeypatch.delenv("MISSING_INPUT", raising=False)
    for index in range(1100):
        environ["PAGE_LOCALE"] = locale = str(index)
        expected = {
            key: page_cache.observation(key)
            for key in ("env:PAGE_LOCALE", "env:MISSING_INPUT")
        }
        with page_cache.record_reads() as reads:
            for _ in range(10):
                assert os.getenv("PAGE_LOCALE") == locale
            assert environ.get("MISSING_INPUT") is None
        assert reads.observed == expected
        assert os.environ is environ
        assert type(environ) is original_type


def test_direct_observation_wins_over_an_earlier_shared_input(tmp_path, monkeypatch):
    """The value the page just read must survive a module-level observation."""
    module = str(tmp_path / "app.py")
    key = "env:PAGE_LOCALE"
    monkeypatch.setenv("PAGE_LOCALE", "first")
    page_cache.enable_read_tracking(tmp_path)
    monkeypatch.setitem(
        page_cache._shared_observations, module, {key: page_cache.observation(key)}
    )
    monkeypatch.setenv("PAGE_LOCALE", "second")
    with page_cache.record_reads() as reads:
        assert os.getenv("PAGE_LOCALE") == "second"
    assert page_cache.observed_inputs(reads, [module]) == {
        key: page_cache.observation(key)
    }


@pytest.mark.parametrize("pattern", ["*.md", "**/*.md"])
def test_pathlib_glob_records_directory_membership(tmp_path, pattern):
    """Pathlib's enumerator must observe the first match, including on Python 3.13."""
    page_cache.enable_read_tracking(tmp_path)
    with page_cache.record_reads() as reads:
        assert list(tmp_path.glob(pattern)) == []
    key = f"dir:{tmp_path}"
    assert reads.observed == {key: page_cache.observation(key)}
    (tmp_path / "post.md").touch()
    assert reads.observed[key] != page_cache.observation(key)


@pytest.mark.parametrize("recursive", [False, True])
def test_glob_of_missing_directory_records_its_creation(tmp_path, recursive):
    """Older pathlib skips scandir when the search root does not exist."""
    page_cache.enable_read_tracking(tmp_path)
    missing = tmp_path / "missing"
    with page_cache.record_reads() as reads:
        matches = missing.rglob("*.md") if recursive else missing.glob("*.md")
        assert list(matches) == []
    key = f"dir:{missing}"
    assert reads.observed == {key: page_cache.observation(key)}
    missing.mkdir()
    (missing / "post.md").touch()
    assert reads.observed[key] != page_cache.observation(key)


@pytest.mark.parametrize("loader", ["importlib.import_module", "__import__"])
def test_cached_helper_shares_runtime_imports(tmp_path, monkeypatch, loader):
    """Consumers of an already loaded helper inherit its nonliteral imports."""
    helper = "rx_cached_runtime_helper"
    shared = _prepare_runtime_module(tmp_path, monkeypatch, helper)
    shared.write_text(
        "import importlib\nfrom functools import cache\n"
        f"@cache\ndef load(name):\n    return {loader}(name).title\n"
    )
    dependency = tmp_path / "rx_cached_choice.py"
    message = tmp_path / "rx_cached_message.py"
    message.write_text("title = 'welcome'")
    dependency.write_text(f"from {message.stem} import title")
    page_cache.enable_read_tracking(root=tmp_path)
    try:
        # Preload both modules. No loader opens either source during recording.
        importlib.import_module(dependency.stem)
        for _ in range(2):
            with page_cache.record_reads() as reads:
                assert (
                    importlib.import_module(helper).load(dependency.stem) == "welcome"
                )
            page = SimpleNamespace(
                root_component=object(), memo_uses={}, source_files=reads
            )
            deps = page_cache.page_dependency_files(
                cast(Any, page), None, {}, root=tmp_path
            )
            assert deps == {str(shared), str(dependency), str(message)}
    finally:
        _forget_modules(helper, dependency.stem, message.stem)


@pytest.mark.parametrize("dynamic", [False, True])
def test_cached_importer_keeps_failed_import_and_its_reads(
    tmp_path, monkeypatch, dynamic
):
    """Every consumer of a cached fallback depends on the failed source and data."""
    helper = "rx_cached_fallback"
    broken = "rx_dynamic_failure"
    shared = _prepare_runtime_module(tmp_path, monkeypatch, helper)
    source = tmp_path / f"{broken}.py"
    dependency = tmp_path / "rx_fallback_dependency.py"
    nested = tmp_path / "rx_fallback_suffix.py"
    nested.write_text("suffix = '!'")
    dependency.write_text(f"from {nested.stem} import suffix")
    data = tmp_path / "message.txt"
    data.write_text("fallback")
    load = (
        f"import importlib\ndep = importlib.import_module({dependency.stem!r})"
        if dynamic
        else f"import {dependency.stem} as dep"
    )
    source.write_text(
        f"from pathlib import Path\n{load}\n"
        f"raise ValueError(Path({str(data)!r}).read_text() + dep.suffix)\n"
    )
    shared.write_text(
        f"import importlib\ntry:\n    importlib.import_module({broken!r})\n"
        "except ValueError as exc:\n    title = str(exc)\n"
    )
    py_compile.compile(str(source), doraise=True)
    py_compile.compile(str(shared), doraise=True)
    page_cache.enable_read_tracking(root=tmp_path)
    try:
        # These modules are already loaded, so the failed import sees no
        # fresh file reads from either module.
        importlib.import_module(dependency.stem)
        for first in (True, False):
            with page_cache.record_reads() as reads:
                if first:
                    importlib.import_module(dependency.stem)
                assert importlib.import_module(helper).title == "fallback!"
            page = SimpleNamespace(
                root_component=object(), memo_uses={}, source_files=reads
            )
            deps = page_cache.page_dependency_files(
                cast(Any, page), None, {}, root=tmp_path
            )
            assert deps == {
                str(shared),
                str(source),
                str(data),
                str(dependency),
                str(nested),
            }
    finally:
        _forget_modules(helper, broken, dependency.stem, nested.stem)


def test_cached_importer_invalidates_when_optional_module_appears(
    tmp_path, monkeypatch
):
    """Installing a missing local module changes every consumer of its fallback."""
    helper = "rx_optional_import_helper"
    missing = "rx_unavailable_page_component"
    shared = _prepare_runtime_module(tmp_path, monkeypatch, helper)
    shared.write_text(
        f"import importlib\ntry:\n    importlib.import_module({missing!r})\n"
        "except ModuleNotFoundError:\n    title = 'missing'\n"
    )
    page_cache.enable_read_tracking(root=tmp_path)
    try:
        with page_cache.record_reads():
            assert importlib.import_module(helper).title == "missing"
        with page_cache.record_reads() as reads:
            assert importlib.import_module(helper).title == "missing"
        page = SimpleNamespace(
            root_component=object(), memo_uses={}, source_files=reads
        )
        files = {}
        deps = page_cache.page_dependency_entries(
            cast(Any, page), None, {}, page_cache.make_hasher(), files, root=tmp_path
        )
        assert page_cache.FileValidator(files).unchanged(deps)
        (tmp_path / f"{missing}.py").write_text("title = 'available'")
        assert not page_cache.FileValidator(files).unchanged(deps)
    finally:
        _forget_modules(helper, missing)


def test_exists_tracks_presence_without_reading_content(tmp_path):
    """A feature flag file's creation or deletion changes the page's inputs."""
    native_exists = Path.exists
    page_cache.enable_read_tracking(tmp_path)
    flag = tmp_path / "flag"
    key = f"exists:{flag}"
    with page_cache.record_reads() as absent:
        assert not flag.exists()
    assert Path.exists is native_exists
    assert absent.observed == {key: page_cache.observation(key)}
    flag.touch()
    assert absent.observed[key] != page_cache.observation(key)
    with page_cache.record_reads() as present:
        assert flag.exists()
    flag.write_text("updated")
    assert present.observed == {key: page_cache.observation(key)}
    flag.unlink()
    assert present.observed[key] != page_cache.observation(key)


def test_presence_validation_handles_permission_error(tmp_path, mocker):
    """Python versions that raise on a failed stat must invalidate the observation."""
    import errno

    from reflex.compiler.queries import fingerprint

    key = f"exists:{tmp_path / 'feature'}"
    mocker.patch.object(
        Path, "exists", side_effect=PermissionError(errno.EACCES, "denied")
    )
    assert page_cache.observation(key) == fingerprint(errno.EACCES)
