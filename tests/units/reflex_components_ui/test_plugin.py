"""Tests for reflex_components_ui.plugin."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from reflex_base.components.component import Component
from reflex_base.plugins import (
    CompileContext,
    CompilerHooks,
    PageContext,
    VitePluginEntry,
)
from reflex_components_ui.constants import JS_SRC
from reflex_components_ui.plugin import UIPlugin, add_base_stylesheet
from reflex_components_ui.style import VAR_MODULES
from reflex_components_ui.themes import Theme, ThemeError

import reflex as rx
from reflex.compiler.plugins import default_page_plugins


def test_plugin_installs_the_style_compiler_for_the_build_only():
    plugin = UIPlugin()
    assert plugin.get_frontend_development_dependencies() == [
        "@stylexjs/stylex@0.19.2",
        "@stylexjs/unplugin@0.19.2",
        "lightningcss@1.33.0",
    ]
    assert plugin.get_frontend_dependencies() == []


def test_plugin_adds_the_wrapped_stylex_plugin_to_vite():
    assert UIPlugin().get_vite_plugins() == [
        VitePluginEntry(
            imports=(
                'import reflexUIStylex from "./reflex-ui/vite-plugin-stylex.js"',
                'import { Features as lightningcssFeatures } from "lightningcss"',
            ),
            call="""reflexUIStylex("__reflex_global_styles", {
      useCSSLayers: { prefix: "reflex-ui" },
      styleResolution: "application-order",
      lightningcssOptions: { minify: true, exclude: lightningcssFeatures.LightDark },
    })""",
        )
    ]


def test_plugin_writes_every_file_of_the_javascript_package(
    primitive_files: dict[str, Any],
):
    """The assets are the files under js/src, each where the app imports it.

    Args:
        primitive_files: The primitives made so far: none.
    """
    shipped = {
        path.relative_to(JS_SRC).as_posix(): path.read_text()
        for path in JS_SRC.rglob("*")
        if path.is_file()
    }
    # The files this plugin itself relies on; others come with the components.
    assert {"README.md", "base.css", "vite-plugin-stylex.js"} <= shipped.keys()
    assets = UIPlugin().get_static_assets()
    assert [path for path, _ in assets] == [
        Path("reflex-ui") / name for name in sorted(shipped)
    ]
    assert {
        path.relative_to("reflex-ui").as_posix(): content for path, content in assets
    } == shipped


def test_plugin_imports_the_base_stylesheet_before_compile():
    """The root stylesheet imports the base one first, and UI SDK's under its look."""

    def add_save_task(task: Callable[..., Any], /, *args: Any, **kwargs: Any) -> None:
        pytest.fail("the plugin writes no file of its own before a compile")

    root = "@layer __reflex_base;\n@import url('./tailwind.css');"
    for look, imports in (
        ("radix", ["@import url('../reflex-ui/base.css');"]),
        (
            "ui-sdk",
            [
                "@import url('../reflex-ui/base.css');",
                '@import "@ui-sdk/core/web.css" layer(ui-sdk-look);',
            ],
        ),
        ("none", ["@import url('../reflex-ui/base.css');"]),
    ):
        modified = {}
        UIPlugin(theme=Theme(look=look)).pre_compile(  # pyright: ignore[reportArgumentType]
            add_save_task=add_save_task,
            add_modify_task=modified.__setitem__,
            radix_themes_plugin=None,
            unevaluated_pages=[],
        )
        # Named as the system names a path, like the stylesheet a compile saves.
        path = str(Path("styles") / "__reflex_global_styles.css")
        assert list(modified) == [path]
        assert modified[path](root) == "\n".join([
            "@layer __reflex_base;",
            *imports,
            "@import url('./tailwind.css');",
        ])
        # A second compile adds nothing.
        assert modified[path](modified[path](root)) == modified[path](root)


def test_plugin_installs_ui_sdk_for_its_look_alone():
    """UI SDK's core, whose stylesheet is that look, is installed under it alone."""
    assert [
        UIPlugin(theme=Theme(look=look)).get_frontend_dependencies()  # pyright: ignore[reportArgumentType]
        for look in ("radix", "ui-sdk", "none")
    ] == [[], ["@ui-sdk/core@0.1.0-beta.17"], []]


def test_base_stylesheet_is_imported_ahead_of_every_other_stylesheet():
    """Tailwind adds its import after the reset, so base.css goes before it."""
    root = (
        "@layer __reflex_base;\n"
        "@import url('./__reflex_style_reset.css');\n"
        "@import url('./tailwind.css');"
    )
    with_base = (
        "@layer __reflex_base;\n"
        "@import url('../reflex-ui/base.css');\n"
        "@import url('./__reflex_style_reset.css');\n"
        "@import url('./tailwind.css');"
    )
    assert add_base_stylesheet(root) == with_base
    assert add_base_stylesheet(with_base) == with_base
    assert add_base_stylesheet("") == "@import url('../reflex-ui/base.css');"


def test_plugin_has_a_theme():
    assert UIPlugin().theme == Theme()
    assert repr(UIPlugin()) == (
        "UIPlugin(theme=Theme(accent_color='blue', gray_color='auto', "
        "radius='medium', scaling='100%', appearance='inherit', "
        "panel_background='translucent', has_background=True, look='radix', "
        "slots={}, background=None, fonts={}, tokens={}, shadows=None), "
        "agent=False)"
    )


def test_plugin_refuses_a_theme_of_radix_themes():
    """The two themes are easy to take for each other in rxconfig.py."""
    with pytest.raises(ThemeError) as error:
        UIPlugin(theme=rx.theme(accent_color="indigo"))  # pyright: ignore [reportArgumentType]
    assert str(error.value) == (
        "rx.plugins.UIPlugin: theme must be an rx.ui.Theme(...), not Theme. The "
        "theme of Radix Themes, rx.theme(...), goes to "
        "rx.plugins.RadixThemesPlugin."
    )
    with pytest.raises(ThemeError) as error:
        UIPlugin(theme={"accent_color": "indigo"})  # pyright: ignore [reportArgumentType]
    assert str(error.value) == (
        "rx.plugins.UIPlugin: theme must be an rx.ui.Theme(...), not dict. The "
        "theme of Radix Themes, rx.theme(...), goes to "
        "rx.plugins.RadixThemesPlugin."
    )


def _side_effect_imports(root: Component, plugin: UIPlugin) -> list[str]:
    """Compile a page through the page plugins and the rx.ui plugin.

    Args:
        root: The root of the page.
        plugin: The rx.ui plugin, as an app configures it.

    Returns:
        The modules the page imports for what they do, not for a name.
    """
    page_ctx = PageContext(name="page", route="/page", root_component=root)
    hooks = CompilerHooks(plugins=(*default_page_plugins(), plugin))
    compile_ctx = CompileContext(pages=[], hooks=hooks)
    with compile_ctx, page_ctx:
        page_ctx.root_component = hooks.compile_component(
            page_ctx.root_component, page_context=page_ctx, compile_context=compile_ctx
        )
        hooks.compile_page(page_ctx, compile_context=compile_ctx)
    return [
        import_var.tag
        for import_var in page_ctx.merged_imports(collapse=True).get("", [])
        if import_var.tag is not None
    ]


def test_a_color_outside_rx_ui_styles_imports_its_scale(ui_plugin: UIPlugin):
    """A scale named only by rx.color in another component's props is still defined.

    Args:
        ui_plugin: The plugin, as an app configures it.
    """
    chart = rx.recharts.line_chart(
        rx.recharts.line(data_key="value", stroke=rx.color("tomato", 9)),
        data=[{"value": 1}],
    )
    # The chart's own defaults are of the accent, as in rx.recharts.
    assert sorted(_side_effect_imports(chart, ui_plugin)) == sorted([
        VAR_MODULES["--accent-9"],
        VAR_MODULES["--tomato-9"],
    ])


class FormState(rx.State):
    """What the form of a page is bound to."""

    open: bool = False
    tags: list[str] = ["a", "b"]

    @rx.event
    def save(self, data: dict[str, Any]):
        """Take what the form submits.

        Args:
            data: The values of the form.
        """


def _type(button: Component) -> str | None:
    """Read the type a button renders.

    Args:
        button: The button.

    Returns:
        The rendered ``type`` prop, or None when it renders none.
    """
    return next(
        (prop for prop in button.render()["props"] if prop.startswith("type:")), None
    )


def _compile(root: Component, plugin: UIPlugin) -> None:
    """Walk a page through the page plugins and the rx.ui plugin.

    Args:
        root: The root of the page.
        plugin: The rx.ui plugin, as an app configures it.
    """
    page_ctx = PageContext(name="page", route="/page", root_component=root)
    hooks = CompilerHooks(plugins=(*default_page_plugins(), plugin))
    compile_ctx = CompileContext(pages=[], hooks=hooks)
    with compile_ctx, page_ctx:
        hooks.compile_component(
            root, page_context=page_ctx, compile_context=compile_ctx
        )


def test_a_button_of_a_form_submits_it_unless_a_trigger_renders_it(
    ui_plugin: UIPlugin,
):
    """A button in a form is a submit button, through a condition or a list; one a trigger renders is not.

    A layout element of rx.ui or of Radix Themes with ``as_child`` renders its
    child with its class names and no type, so the button still submits.

    Args:
        ui_plugin: The plugin, as an app configures it.
    """
    plain = rx.ui.button("Save")
    typed = rx.ui.button("Clear", type="button")
    in_radix = rx.ui.button("Pick")
    in_layout, in_themes_layout = rx.ui.button("Send"), rx.ui.button("Keep")
    in_drawer = rx.ui.button("Slide")
    shown, hidden = rx.ui.button("Close"), rx.ui.button("Open")
    listed: list[Component] = []
    outside = rx.ui.button("Elsewhere")

    def item(tag: rx.Var[str]) -> Component:
        button = rx.ui.button(tag)
        listed.append(button)
        return button

    page = rx.fragment(
        rx.ui.form(
            rx.ui.flex(plain, typed),
            rx.ui.flex(in_layout, as_child=True),
            rx.flex(in_themes_layout, as_child=True),
            rx.popover.root(rx.popover.trigger(in_radix)),
            rx.drawer.root(rx.drawer.trigger(in_drawer)),
            rx.ui.dialog.root(
                rx.ui.dialog.trigger(rx.cond(FormState.open, shown, hidden))
            ),
            rx.foreach(FormState.tags, item),
            on_submit=FormState.save,
        ),
        outside,
    )
    _compile(page, ui_plugin)
    assert [
        _type(button) for button in (plain, typed, in_layout, in_themes_layout, *listed)
    ] == [
        'type:"submit"',
        'type:"button"',
        'type:"submit"',
        'type:"submit"',
        'type:"submit"',
    ]
    assert [
        _type(button) for button in (in_radix, in_drawer, shown, hidden, outside)
    ] == [None, None, None, None, None]


@pytest.mark.usefixtures("preserve_memo_registries")
def test_a_button_tied_to_a_form_submits_it_and_a_memo_compiles_alone(
    ui_plugin: UIPlugin,
):
    """A button outside its form, tied to it by ``form``, submits it, as a native one does.

    A button in a memo is compiled once for every place the memo is used, in a
    form or not: it keeps UI SDK's type, and submits with ``type="submit"``.

    Args:
        ui_plugin: The plugin, as an app configures it.
    """

    # Registered globally, so the fixture drops it: every later app compile
    # would otherwise compile it, with no UIPlugin configured.
    @rx.memo
    def _memo_save_button(label: rx.Var[str]) -> rx.Component:
        """A button an app wraps in a memo of its own.

        Args:
            label: The text of the button.

        Returns:
            The button.
        """
        return rx.ui.button(label)

    tied = rx.ui.button("Save", form="profile")
    page = rx.fragment(
        rx.ui.form(_memo_save_button(label="Send"), id="profile"),
        tied,
    )
    _compile(page, ui_plugin)
    body = _memo_save_button._definition.component  # pyright: ignore[reportFunctionMemberAccess]
    assert (_type(tied), _type(body)) == ('type:"submit"', None)
