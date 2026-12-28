"""Run real compiler passes in an isolated project without installing packages."""

import os
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest
from reflex_base.components.memo import MEMOS
from reflex_base.registry import DefaultNameResolver, NameResolver, RegistrationContext
from reflex_components_core.core.upload import Upload

import reflex as rx
from reflex.compiler import compiler, page_cache
from reflex.utils import compile_daemon


def write_input(path: Path, text: str) -> None:
    """Write a completed edit with a distinct timestamp before the next build.

    Keep the simulated editor ahead of its previous write and well behind the
    compiler clock, even when the filesystem timestamps both in the same tick.
    Tests of concurrent edits and preserved timestamps set their own times.

    Args:
        path: A source or data file in the test project.
        text: The new contents.
    """
    modified = int(path.stat().st_mtime) + 1 if path.exists() else 1_600_000_000
    path.write_text(text)
    os.utime(path, (modified, modified))


def compiler_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Callable[..., list[str]]:
    """Set up a fresh module, registry and config for every compilation.

    Args:
        tmp_path: Project holding differential.py.
        monkeypatch: Environment and module isolation.

    Returns:
        Build function reporting which user pages ran.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PAGE_LOCALE", raising=False)
    # Each compile loads the config, with the environment's settings, as a
    # fresh process does.
    monkeypatch.setattr(
        "reflex_base.config._get_config",
        lambda *a, **kw: rx.Config(app_name="differential", plugins=[]),
    )
    config = rx.Config(app_name="differential", plugins=[])
    monkeypatch.setattr(rx.App, "_should_compile", lambda *a, **kw: True)
    monkeypatch.setattr(rx.App, "_get_frontend_packages", lambda *a, **kw: None)
    monkeypatch.setattr(
        compile_daemon, "compiled_in_predicting_child", lambda *a, **kw: False
    )
    source = tmp_path / "differential.py"

    def build(
        web: Path, *, cache: bool, name_resolver: NameResolver | None = None
    ) -> list[str]:
        """Create a fresh app without depending on Python's bytecode freshness.

        Args:
            web: Frontend build directory.
            cache: Whether to attempt incremental compilation.
            name_resolver: The resolver naming states and handlers on the wire.

        Returns:
            Routes evaluated during this build.
        """
        web.mkdir(exist_ok=True)
        monkeypatch.setattr(Upload, "is_used", False)
        monkeypatch.setenv("REFLEX_WEB_WORKDIR", str(web))
        monkeypatch.setenv("REFLEX_COMPILE_CACHE", "1" if cache else "0")
        page_cache.clear_import_graph()
        page_cache.forget_module_reads()
        # The daemon drops registrations from modules it is about to reload.
        for key in tuple(MEMOS):
            if key[1] == config.module:
                del MEMOS[key]
        with (
            RegistrationContext(name_resolver=name_resolver or DefaultNameResolver()),
            pytest.MonkeyPatch.context() as modules,
        ):
            module = ModuleType(config.module)
            module.__file__ = str(source)
            modules.setitem(sys.modules, config.module, module)
            code = compile(source.read_bytes(), str(source), "exec")
            if cache:
                page_cache.enable_read_tracking()
                with page_cache.record_app_import():
                    exec(code, vars(module))
            else:
                exec(code, vars(module))
            assert compiler.compile_app(module.app, use_rich=False)
            return module.calls

    return build
