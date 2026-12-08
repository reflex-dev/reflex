from reflex_components_core.base.fragment import Fragment
from reflex_components_radix.themes.base import RadixThemesColorModeProvider
from reflex_components_radix.themes.components.button import Button
from reflex_components_radix.themes.typography.text import Text

import reflex as rx

KEY = (45, "RadixThemesColorModeProvider")


def test_color_mode_provider_is_shared_in_fresh_mappings():
    """Radix components share one provider but not the mapping that holds it."""
    first = Button.create()._get_app_wrap_components()
    second = Text.create()._get_app_wrap_components()

    assert list(first) == list(second) == [KEY]
    assert type(first[KEY]) is RadixThemesColorModeProvider
    assert first[KEY] is second[KEY]
    assert first is not second


def test_shared_color_mode_provider_is_not_mutated_by_app_root():
    """Nesting wraps and styling the app root must only touch copies."""
    provider = Button.create()._get_app_wrap_components()[KEY]
    expected_render = RadixThemesColorModeProvider.create().render()

    app = rx.App()
    for _ in range(2):
        root = app._app_root({KEY: provider, (1, "Fragment"): Fragment.create()})
        root._add_style_recursive({RadixThemesColorModeProvider: {"color": "red"}})

        assert root is not provider
        assert len(root.children) == 1
        assert provider.children == []
        assert provider.style == {}
        assert provider.render() == expected_render
