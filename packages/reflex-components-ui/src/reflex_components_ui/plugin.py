"""The plugin that compiles the styles of the rx.ui components."""

from __future__ import annotations

import dataclasses
import functools
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from reflex_base.components.component import BaseComponent, Component
from reflex_base.constants import Dirs, Ext, PageNames
from reflex_base.plugins import PageContext, Plugin, VitePluginEntry
from reflex_base.utils.imports import ImportVar

from reflex_components_ui.agent import AGENT_MODULE, Agent, options
from reflex_components_ui.agent import module as agent_module
from reflex_components_ui.constants import (
    JS_SRC,
    LIGHTNINGCSS_VERSION,
    STYLEX_VERSION,
    UI_SDK_CORE,
    WEB_DIR,
)
from reflex_components_ui.js import FILES
from reflex_components_ui.style import StyleError
from reflex_components_ui.style.lower import var_modules
from reflex_components_ui.themes import Theme, ThemeError

# Declares the cascade layers, so it comes before any stylesheet that names one.
BASE_STYLESHEET_IMPORT = f"@import url('../{WEB_DIR}/base.css');"

# UI SDK's own look, which the app imports under that look alone, in a layer
# of its own that the base stylesheet orders after the resets: the `ui-sdk`
# layer it declares is first in the page once UI SDK adds its own styles to
# the head, which would put the look under the resets.
UI_SDK_STYLESHEET_IMPORT = '@import "@ui-sdk/core/web.css" layer(ui-sdk-look);'

# Where the element that carries the theme of the app goes among the elements
# around every page: inside the theme of Radix Themes, which is at 20, so that
# a page with components of both follows this one.
APP_THEME_WRAP = (15, "ReflexUITheme")

# The element around it that carries the class of the appearance of the theme,
# when it has one of its own.
APP_APPEARANCE_WRAP = (16, "ReflexUIAppearance")

# Where the element that makes the root import the agent bridge goes. The
# root evaluates its imports before it renders anything, wherever it is.
AGENT_WRAP = (10, "ReflexUIAgent")

# The cascade layer the styles of the components are compiled into.
CSS_LAYER = "reflex-ui"

_VITE_PLUGIN = VitePluginEntry(
    imports=(
        f'import reflexUIStylex from "./{WEB_DIR}/vite-plugin-stylex.js"',
        'import { Features as lightningcssFeatures } from "lightningcss"',
    ),
    call=f"""reflexUIStylex("{PageNames.STYLESHEET_ROOT}", {{
      useCSSLayers: {{ prefix: "{CSS_LAYER}" }},
      styleResolution: "application-order",
      lightningcssOptions: {{ minify: true, exclude: lightningcssFeatures.LightDark }},
    }})""",
)


def add_base_stylesheet(content: str, look: str = "radix") -> str:
    """Import the base stylesheet ahead of every other one in the root stylesheet.

    Under UI SDK's look, UI SDK's stylesheet is imported after it.

    Args:
        content: The root stylesheet.
        look: The look of the app.

    Returns:
        The root stylesheet with the imports, unchanged when it has them
        already.
    """
    imports = [BASE_STYLESHEET_IMPORT]
    if look == "ui-sdk":
        imports.append(UI_SDK_STYLESHEET_IMPORT)
    imports = [line for line in imports if line not in content]
    if not imports:
        return content
    lines = content.splitlines()
    # After the leading `@layer` statement: one placed between two imports
    # would make the second import invalid.
    first_import = next(
        (index for index, line in enumerate(lines) if line.startswith("@import")),
        len(lines),
    )
    lines[first_import:first_import] = imports
    return "\n".join(lines)


@functools.cache
def _toast_region_placement() -> type:
    """Get the class of a placement of the region of toasts.

    Returns:
        The class, imported once: the toast module imports this one.
    """
    from reflex_components_ui.components.toast import ToastRegionPlacement

    return ToastRegionPlacement


@dataclasses.dataclass
class UIPlugin(Plugin):
    """Compile the styles of the rx.ui components into the app's stylesheet.

    Attributes:
        theme: The look of the components across the app.
        agent: Whether the page creates UI SDK's agent bridge, which lets an
            agent in the browser read the components and act on them: True,
            or an ``rx.ui.Agent(...)`` with its options.
    """

    theme: Theme = dataclasses.field(default_factory=Theme)
    agent: bool | Agent = False

    def __post_init__(self):
        """Check that the theme is one of rx.ui.

        Raises:
            ThemeError: If the theme is something else, such as the theme
                component of Radix Themes.
        """
        if not isinstance(self.theme, Theme):
            msg = (
                "rx.plugins.UIPlugin: theme must be an rx.ui.Theme(...), not "
                f"{type(self.theme).__name__}. The theme of Radix Themes, "
                "rx.theme(...), goes to rx.plugins.RadixThemesPlugin."
            )
            raise ThemeError(msg)
        self._agent = options(self.agent)
        # The region of toasts the app places: the compile that found it, the
        # route of its page, and the region.
        self._toast_region: tuple[object, str, Component] | None = None

    def get_frontend_development_dependencies(self, **context) -> list[str]:
        """Get the packages that compile the styles.

        They only run in the build: the compiled pages import none of them.

        Args:
            **context: The context for the plugin.

        Returns:
            The StyleX compiler and its Vite plugin, at their exact versions.
        """
        return [
            f"@stylexjs/stylex@{STYLEX_VERSION}",
            f"@stylexjs/unplugin@{STYLEX_VERSION}",
            f"lightningcss@{LIGHTNINGCSS_VERSION}",
        ]

    def get_frontend_dependencies(self, **context) -> list[str]:
        """Get the packages the pages of the app import.

        Args:
            **context: The context for the plugin.

        Returns:
            UI SDK's core, whose stylesheet is the look of the components
            under UI SDK's look; nothing under another.
        """
        return [UI_SDK_CORE] if self.theme.look == "ui-sdk" else []

    def get_static_assets(self, **context) -> Sequence[tuple[Path, str | bytes]]:
        """Get the javascript package, as files of the web directory.

        Args:
            **context: The context for the plugin.

        Returns:
            Every file of the javascript package and where it is written,
            the module that creates the agent bridge when it is on, and the
            modules of the primitives the app renders.
        """
        assets: list[tuple[Path, str | bytes]] = [
            (WEB_DIR / path.relative_to(JS_SRC), path.read_text(encoding="utf-8"))
            # By name as on any system: Windows orders paths without case.
            for path in sorted(JS_SRC.rglob("*"), key=Path.as_posix)
            if path.is_file()
        ]
        if self._agent is not None:
            assets.append((Path(WEB_DIR, AGENT_MODULE), agent_module(self._agent)))
        # The modules of the primitives whose parts the app made, and of the
        # app's own that they import.
        assets.extend((Path(path), FILES[path]()) for path in sorted(FILES))
        return assets

    def get_vite_plugins(self, **context) -> Sequence[VitePluginEntry]:
        """Get the Vite plugin that compiles the styles.

        Args:
            **context: The context for the plugin.

        Returns:
            The StyleX plugin, wrapped for the React Router build.
        """
        return [_VITE_PLUGIN]

    def pre_compile(self, **context) -> None:
        """Import the base stylesheet into the root stylesheet.

        Args:
            **context: The context for the plugin.
        """
        context["add_modify_task"](
            str(Path(Dirs.STYLES) / (PageNames.STYLESHEET_ROOT + Ext.CSS)),
            functools.partial(add_base_stylesheet, look=self.theme.look),
        )

    def compile_page(self, page_ctx: PageContext, /, **kwargs: Any) -> None:
        """Wrap the app in the elements that carry its theme.

        Args:
            page_ctx: The page being compiled.
            **kwargs: The context for the plugin.
        """
        # The component imports this module for the plugin it needs.
        from reflex_components_ui.components._agent import AgentBridge
        from reflex_components_ui.layout.theme import Appearance, AppTheme

        wraps = page_ctx.app_wrap_components
        if self._agent is not None:
            wraps[AGENT_WRAP] = AgentBridge.create()
        wraps[APP_THEME_WRAP] = AppTheme.create()
        if self.theme.appearance != "inherit":
            wraps[APP_APPEARANCE_WRAP] = Appearance.create(
                class_name=self.theme.appearance
            )

    # The enter hook checks and marks components, and replaces none.
    _compiler_can_replace_enter_component = False

    def enter_component(
        self,
        comp: BaseComponent,
        /,
        *,
        page_context: PageContext,
        compile_context: Any,
        in_prop_tree: bool = False,
    ) -> None:
        """Check the region of toasts, and make the buttons of a form submit it.

        Args:
            comp: The component being compiled.
            page_context: The page being compiled.
            compile_context: The compile the page is part of.
            in_prop_tree: Whether the component is held in a prop.
        """
        self._compiler_bind_enter_component(page_context, compile_context)(
            comp, in_prop_tree
        )

    def _compiler_bind_enter_component(
        self, page_context: PageContext, compile_context: Any
    ) -> Callable[[BaseComponent, bool], None]:
        """Bind the hook that checks the region of toasts and marks the buttons of forms.

        Args:
            page_context: The page being compiled.
            compile_context: The compile the page is part of.

        Returns:
            The hook, for one page.
        """
        # The button module imports this one.
        from reflex_components_core.el.elements.forms import Form

        from reflex_components_ui.components.button import mark_form_buttons

        region_type = _toast_region_placement()
        marked: set[int] = set()

        def enter_component(comp: BaseComponent, in_prop_tree: bool) -> None:
            """Check a region of toasts, and mark a form's buttons the first time.

            Args:
                comp: The component the compiler enters.
                in_prop_tree: Whether it is rendered inside a prop.
            """
            if type(comp) is region_type:
                self._place_toast_region(comp, page_context, compile_context)
            elif isinstance(comp, Form) and id(comp) not in marked:
                mark_form_buttons(comp, marked)

        return enter_component

    def _place_toast_region(
        self, comp: BaseComponent, page_context: PageContext, compile_context: Any
    ) -> None:
        """Check that the app places its region of toasts one way.

        Args:
            comp: The placement of the region.
            page_context: The page being compiled.
            compile_context: The compile the page is part of.

        Raises:
            StyleError: If the region is placed with other props or children
                than where it was placed first: the app has one region.
        """
        region = comp._region  # pyright: ignore[reportAttributeAccessIssue]
        placed = self._toast_region
        if placed is None or placed[0] is not compile_context:
            self._toast_region = (compile_context, page_context.route, region)
            return
        _, route, first = placed
        if region is not first and region != first:
            msg = (
                "rx.ui.toast.region: the app has one region of toasts, and it is "
                f"placed with other props or children on {page_context.route} "
                f"than on {route}. Place it once, or the same everywhere."
            )
            raise StyleError(msg)

    def leave_component(
        self,
        comp: BaseComponent,
        children: tuple[BaseComponent, ...],
        /,
        *,
        page_context: PageContext,
        compile_context: Any,
        in_prop_tree: bool = False,
    ) -> None:
        """Import the color scales a component outside rx.ui names.

        Args:
            comp: The component being compiled.
            children: Its compiled children.
            page_context: The page being compiled.
            compile_context: The compile the page is part of.
            in_prop_tree: Whether the component is held in a prop.
        """
        self._compiler_bind_leave_component(page_context, compile_context)(
            comp, children, in_prop_tree
        )

    def _compiler_bind_leave_component(
        self, page_context: PageContext, compile_context: Any
    ) -> Callable[[BaseComponent, tuple[BaseComponent, ...], bool], None]:
        """Bind the hook that imports the scales of colors outside rx.ui styles.

        An rx.ui element imports the scales its styles use. Another component
        given ``rx.color(...)``, such as a line of a chart, names a scale the
        page would otherwise not define, unlike with Radix Themes, whose
        stylesheet has them all.

        Args:
            page_context: The page being compiled.
            compile_context: The compile the page is part of.

        Returns:
            The hook, for one page.
        """
        # The base module imports this one.
        from reflex_components_ui.base import UIComponent

        imports = page_context.imports

        def leave_component(
            comp: BaseComponent,
            children: tuple[BaseComponent, ...],
            in_prop_tree: bool,
        ) -> None:
            """Import the color scales the vars of a component outside rx.ui name.

            Args:
                comp: The component the compiler leaves.
                children: Its compiled children.
                in_prop_tree: Whether it is rendered inside a prop.
            """
            if not isinstance(comp, Component) or isinstance(comp, UIComponent):
                return
            found: set[str] = set()
            for var in comp._get_vars(include_children=False):
                var_modules(str(var), found)
            if found:
                imports.append({
                    "": [
                        ImportVar(tag=module, install=False) for module in sorted(found)
                    ]
                })

        return leave_component
