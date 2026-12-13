"""Compare each incremental build in an edit sequence with an empty-directory build."""

import os
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest
from pytest_mock import MockerFixture
from reflex_base.registry import RegistrationContext
from reflex_components_core.core.upload import Upload

import reflex as rx
from reflex.compiler import compiler, disk_cache, page_cache
from reflex.utils import compile_daemon

_APP = """\
import os
from pathlib import Path
import reflex as rx

calls = []

class PageState(rx.State):
    counter: int = 7

@rx.compile_dependencies(files=["posts/*.md"], env=["PAGE_LOCALE"])
def index():
    calls.append("index")
    posts = sorted(p.name for p in Path("posts").glob("*.md"))
    return rx.el.p(Path("message.md").read_text(), str(posts), os.getenv("PAGE_LOCALE", "en"))

def about():
    calls.append("about")
    return rx.el.p("About", PageState.counter)

app = rx.App()
app.add_page(index, route="/")
app.add_page(about, route="/about")
"""


def _outputs(web: Path) -> dict[Path, bytes]:
    """Return every generated artifact except the incremental cache itself.

    Args:
        web: Build output directory.

    Returns:
        Relative paths mapped to their exact file contents.
    """
    return {
        path.relative_to(web): path.read_bytes()
        for path in web.rglob("*")
        if path.is_file() and path.name != disk_cache._MANIFEST_FILE
    }


@pytest.mark.parametrize("declared", [True, False])
@pytest.mark.parametrize("hinted", [False, True])
def test_incremental_matches_clean_after_each_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mocker: MockerFixture,
    hinted: bool,
    declared: bool,
):
    """Replay a sequence through both the CLI and daemon validation paths.

    Args:
        tmp_path: Isolated app project.
        monkeypatch: Fixture controlling module imports and build options.
        mocker: Fixture isolating external operations.
        hinted: Whether the daemon supplies the edited paths.
        declared: Whether the page declares its environment and glob inputs.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PAGE_LOCALE", raising=False)
    config = rx.Config(app_name="differential", plugins=[])
    mocker.patch("reflex_base.config._get_config", return_value=config)
    mocker.patch.object(rx.App, "_should_compile", return_value=True)
    mocker.patch.object(rx.App, "_get_frontend_packages")
    mocker.patch.object(
        compile_daemon, "compiled_in_predicting_child", return_value=False
    )
    source = tmp_path / "differential.py"
    message = tmp_path / "message.md"
    base = (
        _APP
        if declared
        else _APP.replace(
            '@rx.compile_dependencies(files=["posts/*.md"], env=["PAGE_LOCALE"])', ""
        )
    )
    source.write_text(base)
    message.write_text("one")
    cached = tmp_path / ".web"

    def build(web: Path, *, cache: bool) -> list[str]:
        """Create a fresh app without depending on Python's bytecode freshness.

        Args:
            web: Frontend build directory.
            cache: Whether to attempt incremental compilation.

        Returns:
            Routes evaluated during this build.
        """
        web.mkdir(exist_ok=True)
        monkeypatch.setattr(Upload, "is_used", False)
        monkeypatch.setenv("REFLEX_WEB_WORKDIR", str(web))
        monkeypatch.setenv("REFLEX_COMPILE_CACHE", "1" if cache else "0")
        page_cache.clear_import_graph()
        page_cache.forget_module_reads()
        with RegistrationContext():
            module = ModuleType(config.module)
            module.__file__ = str(source)
            monkeypatch.setitem(sys.modules, config.module, module)
            code = compile(source.read_bytes(), str(source), "exec")
            if cache:
                page_cache.enable_read_tracking()
                with page_cache.record_app_import():
                    exec(code, vars(module))
            else:
                exec(code, vars(module))
            assert compiler.compile_app(module.app, use_rich=False)
            return module.calls

    def edits() -> Iterator[tuple[Path | None, list[str] | None]]:
        """Edit one input or damage one output between builds.

        Yields:
            Input reported by the watcher and any expected page evaluations.
        """
        yield None, ["index", "about"]
        yield None, []
        message.write_text("two")
        yield message, None
        renamed = base.replace('route="/about"', 'route="/about", title="Team"')
        for version in (
            renamed,
            renamed + 'app.add_page(about, route="/team")\n',
            base,
        ):
            source.write_text(version)
            yield source, None
        source.write_text(base.replace('"About"', '"Who we are"'))
        yield source, ["about"]
        source.write_text(base)
        yield source, ["about"]
        source.write_text(base.replace("counter: int = 7", "counter: int = 8"))
        yield source, None
        (cached / "app/routes/_index.jsx").unlink()
        yield None, None
        (cached / "utils/context.jsx").write_bytes(b"damaged")
        yield None, None
        stat = message.stat()
        replacement = tmp_path / "new.md"
        replacement.write_text("one")
        os.utime(replacement, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        replacement.replace(message)
        yield message, None
        monkeypatch.setenv("PAGE_LOCALE", "fr")
        yield None, ["index"]
        post = tmp_path / "posts/first.md"
        post.parent.mkdir()
        post.write_text("hello")
        yield post, ["index"]
        post.unlink()
        yield post, ["index"]
        yield None, []

        # A fresh compiler process must preserve the backend upload marker on
        # a hit, and drop it when the last page using uploads changes.
        previous = source.read_text()
        source.write_text(
            previous.replace('"About"', 'rx.get_upload_url("avatar.png")')
        )
        yield source, None
        yield None, []
        source.write_text(previous)
        yield source, None

    for step, (file, calls) in enumerate(edits()):
        disk_cache.set_changed_hint(({file} if file else set()) if hinted else None)
        try:
            evaluated = build(cached, cache=True)
            assert disk_cache.load_manifest() is not None
        finally:
            disk_cache.set_changed_hint(None)
        clean = tmp_path / f"clean-{step}"
        build(clean, cache=False)
        assert _outputs(cached) == _outputs(clean), step
        if calls is not None:
            assert evaluated == calls, step
