"""UI SDK's color scheme, kept by Reflex's color mode.

A preference of UI SDK keeps the value people choose in a storage. The color
scheme of rx.ui keeps it in Reflex's color mode, so that the two never
disagree: setting the scheme sets the color mode, and the scheme hears every
change of the color mode, from ``rx.toggle_color_mode`` or any other. See
``js/src/color-scheme.js``.
"""

from __future__ import annotations

from reflex_base.style import color_mode_imports
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import Var, VarData

from reflex_components_ui.constants import UI_SDK_CORE, WEB_DIR

# The module of the scheme, in the app's web directory.
COLOR_SCHEME_MODULE = f"$/{WEB_DIR}/color-scheme.js"

# The scheme, as `Preferences` of UI SDK takes it among its preferences: its
# attribute is `data-color-scheme`, on `<html>`. A component that renders it
# hands it the color mode of the page.
COLOR_SCHEME: Var = Var(
    "reflexUIColorScheme",
    _var_data=VarData(
        imports={
            **color_mode_imports,
            COLOR_SCHEME_MODULE: [
                ImportVar(tag="colorScheme", alias="reflexUIColorScheme"),
                ImportVar(tag="useReflexColorMode"),
            ],
            UI_SDK_CORE: [ImportVar(tag=None, render=False)],
        },
        hooks={"useReflexColorMode(useContext(ColorModeContext));": None},
    ),
)
