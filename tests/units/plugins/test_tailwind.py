from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal

import pytest
import reflex_base.config as config_module
from reflex_base import constants
from reflex_base.config import Config
from reflex_base.plugins import tailwind_v3, tailwind_v4


@pytest.mark.parametrize("module", [tailwind_v3, tailwind_v4])
def test_compile_root_style_omits_radix_when_disabled(module):
    """Tailwind root styles should omit the Radix import when disabled."""
    _, code = module.compile_root_style(include_radix_themes=False)

    assert "@radix-ui/themes/styles.css" not in code


@pytest.mark.parametrize("module", [tailwind_v3, tailwind_v4])
def test_add_tailwind_to_css_file_inserts_import_without_radix(module):
    """Tailwind should still be added when the root stylesheet has no Radix import."""
    css = (
        "@layer __reflex_base;\n"
        "@import url('./__reflex_style_reset.css');\n"
        "@import url('./style.css');"
    )

    updated_css = module.add_tailwind_to_css_file(
        css,
        include_radix_themes=False,
    )

    assert updated_css.splitlines() == [
        "@layer __reflex_base;",
        "@import url('./__reflex_style_reset.css');",
        "@import url('./tailwind.css');",
        "@import url('./style.css');",
    ]


def test_v3_compile_root_style_keeps_expected_output_path():
    """Tailwind v3 should continue writing to the shared tailwind.css path."""
    output_path, _ = tailwind_v3.compile_root_style(include_radix_themes=False)

    assert output_path == str(Path("styles") / "tailwind.css")


def test_v4_add_tailwind_to_postcss_config_optimize_option():
    """Tailwind v4 postcss config disables Lightning CSS optimization when requested."""
    template_postcss = (
        constants.Templates.Dirs.WEB_TEMPLATE / constants.Dirs.POSTCSS_JS
    ).read_text()
    expected_default = (
        "const noVendorPrefix = /^(1|true|y|yes)$/i.test(\n"
        '  process.env.REFLEX_NO_AUTOPREFIXER ?? "",\n'
        ");\n"
        "\n"
        "export default {\n"
        "  plugins: {\n"
        '  "@tailwindcss/postcss": {},\n'
        "  },\n"
        "};"
    )
    expected_unoptimized = expected_default.replace(
        '"@tailwindcss/postcss": {},',
        '"@tailwindcss/postcss": { optimize: false },',
    )

    default_output = tailwind_v4.add_tailwind_to_postcss_config(template_postcss)
    assert default_output == expected_default

    esbuild_output = tailwind_v4.add_tailwind_to_postcss_config(
        template_postcss,
        optimize=False,
    )
    assert esbuild_output == expected_unoptimized

    # Toggling options on an already-rewritten postcss.config.js updates it in place.
    assert (
        tailwind_v4.add_tailwind_to_postcss_config(default_output, optimize=False)
        == expected_unoptimized
    )
    assert (
        tailwind_v4.add_tailwind_to_postcss_config(esbuild_output, optimize=True)
        == expected_default
    )


@pytest.mark.parametrize(
    ("frontend_css_minifier", "expected_plugin_options"),
    [
        ("lightningcss", "{}"),
        ("esbuild", "{ optimize: false }"),
    ],
)
def test_v4_pre_compile_configures_postcss_for_css_minifier(
    monkeypatch: pytest.MonkeyPatch,
    frontend_css_minifier: Literal["lightningcss", "esbuild"],
    expected_plugin_options: str,
):
    """TailwindV4Plugin disables @tailwindcss/postcss Lightning CSS pass for esbuild."""
    config = Config(
        app_name="test",
        frontend_css_minifier=frontend_css_minifier,
        _skip_plugins_checks=True,
    )
    monkeypatch.setattr(config_module, "get_config", lambda: config)

    def add_save_task(task: Callable[..., Any], /, *args: Any, **kwargs: Any) -> None:
        pass

    modify_tasks: dict[str, Callable[[str], str]] = {}
    tailwind_v4.TailwindV4Plugin().pre_compile(
        add_save_task=add_save_task,
        add_modify_task=lambda path, fn: modify_tasks.__setitem__(path, fn),
        radix_themes_plugin=SimpleNamespace(enabled=False),
        unevaluated_pages=[],
    )

    postcss_modifier = modify_tasks[constants.Dirs.POSTCSS_JS]
    template_postcss = (
        constants.Templates.Dirs.WEB_TEMPLATE / constants.Dirs.POSTCSS_JS
    ).read_text()
    expected = (
        "const noVendorPrefix = /^(1|true|y|yes)$/i.test(\n"
        '  process.env.REFLEX_NO_AUTOPREFIXER ?? "",\n'
        ");\n"
        "\n"
        "export default {\n"
        "  plugins: {\n"
        f'  "@tailwindcss/postcss": {expected_plugin_options},\n'
        "  },\n"
        "};"
    )
    assert postcss_modifier(template_postcss) == expected
