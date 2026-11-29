"""The plugin an app opts in to UI SDK with."""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from reflex_base.constants import Dirs, Ext, PageNames
from reflex_base.plugins import Plugin

from reflex_components_ui_sdk.constants import CSS_LAYER

if TYPE_CHECKING:
    from reflex_components_ui_sdk.primitive import Primitive

# The cascade order of rx.ui (`base.css` of reflex-components-ui) with the
# layer of UI SDK under the components, so that a style of rx.ui beats the
# little CSS a behaviour of UI SDK writes. The first statement that names a
# layer places it.
LAYER_ORDER = (
    f"@layer __reflex_base, theme, base, {CSS_LAYER}, reflex-ui, components, utilities;"
)

# The primitives defined in Python, by name: the plugin writes their modules.
PRIMITIVES: dict[str, Primitive] = {}


def add_layer_order(content: str) -> str:
    """Place the layer of UI SDK in the root stylesheet, ahead of its imports.

    Args:
        content: The root stylesheet.

    Returns:
        The stylesheet with the order, unchanged when it has it already.
    """
    if LAYER_ORDER in content:
        return content
    lines = content.splitlines()
    first_import = next(
        (index for index, line in enumerate(lines) if line.startswith("@import")),
        len(lines),
    )
    lines.insert(first_import, LAYER_ORDER)
    return "\n".join(lines)


@dataclasses.dataclass
class UISDKPlugin(Plugin):
    """Opt an app in to UI SDK: its parts, and primitives defined in Python.

    Experimental. An app installs and bundles UI SDK only for the parts its
    pages render: the plugin itself adds no package.
    """

    def get_static_assets(self, **context) -> Sequence[tuple[Path, str | bytes]]:
        """Get the module of each primitive defined in Python.

        Args:
            **context: The context for the plugin.

        Returns:
            The modules and where they are written.
        """
        return [
            (Path(PRIMITIVES[name].path), PRIMITIVES[name].module_code())
            for name in sorted(PRIMITIVES)
        ]

    def pre_compile(self, **context: Any) -> None:
        """Place the cascade layer of UI SDK in the root stylesheet.

        Args:
            **context: The context for the plugin.
        """
        context["add_modify_task"](
            str(Path(Dirs.STYLES) / (PageNames.STYLESHEET_ROOT + Ext.CSS)),
            add_layer_order,
        )
