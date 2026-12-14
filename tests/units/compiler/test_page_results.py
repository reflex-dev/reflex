"""Check early cutoff at the boundary between page evaluation and JSX."""

import hashlib

import pytest
from reflex_base.plugins import PageContext
from reflex_base.utils.imports import ImportVar

import reflex as rx
from reflex.compiler import compiler, templates, utils


@pytest.mark.parametrize(
    "edit",
    ["hooks", "code", "imports", "dynamic", "client", "tree", "modified", "corrupt"],
)
def test_jsx_reuse_checks_every_template_argument(tmp_path, monkeypatch, mocker, edit):
    """Reuse only matching pre-plugin JSX with identical ordered template inputs."""
    monkeypatch.setenv("REFLEX_WEB_WORKDIR", str(tmp_path))
    page = PageContext(
        name="index",
        route="index",
        root_component=rx.el.div("same"),
        hooks={"useFirst()": None, "useSecond()": None},
        module_code={"first()": None, "second()": None},
    )
    path, original = compiler.compile_page_from_context(page, previous={})
    assert page.render_digest
    destination = utils.resolve_path_of_web_dir(path)
    destination.parent.mkdir(parents=True)
    destination.write_text(original + "/* modifier */")
    sources = {str(destination): original}
    previous = {
        "queries": {
            "nodes": {
                "tree:index": {"digest": page.render_digest},
                "jsx:index": {"digest": hashlib.sha256(original.encode()).hexdigest()},
            }
        },
        "outputs": {str(destination): "published"},
        "plugin_sources": sources,
    }
    render = mocker.spy(templates, "page_template")
    if edit == "hooks":
        page.hooks = dict(reversed(page.hooks.items()))
    elif edit == "code":
        page.module_code = dict(reversed(page.module_code.items()))
    elif edit == "imports":
        page.frontend_imports["external"] = [ImportVar("Other")]
    elif edit == "dynamic":
        page.dynamic_imports.add("import('dependency')")
    elif edit == "client":
        page.client_state_names.add("count")
    elif edit == "tree":
        page.root_component = rx.el.div("different")
    elif edit == "corrupt":
        sources[str(destination)] = "wrong source"
    _, rendered = compiler.compile_page_from_context(page, previous=previous)
    if edit == "modified":
        render.assert_not_called()
        assert rendered == original
    else:
        render.assert_called_once()
        assert rendered == compiler.compile_page_from_context(page)[1]
        assert (rendered == original) is (edit == "corrupt")


def test_install_projection_matches_live_imports(mocker):
    """Cache only libraries with installable symbols, retaining paths and versions."""
    install = mocker.patch("reflex.app.js_runtimes.install_frontend_packages")
    mocker.patch("reflex.app.get_config", return_value=rx.Config(app_name="testing"))
    app = rx.App(theme=None)
    imports = {
        "@scope/pkg@1.2.3/path": [
            ImportVar("Widget", install=False),
            ImportVar("Icon"),
        ],
        "ignored": [ImportVar("Internal", install=False)],
        "ignored-null": [ImportVar("Internal", install=None)],
        "ignored-empty": [],
        "react": [ImportVar("useEffect")],
        "library/view": [ImportVar("A"), ImportVar("B")],
    }
    app._get_frontend_packages(imports)
    live, _ = install.call_args.args
    libraries = utils.installable_libraries(imports)
    assert libraries == {"@scope/pkg@1.2.3/path", "library/view", "react"}
    app._get_frontend_packages(libraries)
    cached, _ = install.call_args.args
    assert cached == live == {"@scope/pkg@1.2.3", "library"}
