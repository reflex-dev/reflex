"""Tests for reflex_components_ui.color_scheme."""

from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import VarData
from reflex_components_ui.color_scheme import COLOR_SCHEME
from reflex_components_ui.constants import UI_SDK_CORE


def test_the_scheme_brings_its_module_and_hands_it_the_color_mode():
    """A component that renders the scheme imports it and installs UI SDK, and its hook passes the color mode in."""
    assert str(COLOR_SCHEME) == "reflexUIColorScheme"
    assert COLOR_SCHEME._get_all_var_data() == VarData(
        imports={
            "$/utils/context": [ImportVar(tag="ColorModeContext")],
            "react": [ImportVar(tag="useContext")],
            "$/reflex-ui/color-scheme.js": [
                ImportVar(tag="colorScheme", alias="reflexUIColorScheme"),
                ImportVar(tag="useReflexColorMode"),
            ],
            UI_SDK_CORE: [ImportVar(tag=None, render=False)],
        },
        hooks={"useReflexColorMode(useContext(ColorModeContext));": None},
    )
