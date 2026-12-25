"""Color theme controls for the docs header and its phone menu."""

import reflex as rx
import reflex_components_internal as ui
from reflex.style import color_mode, set_color_mode

_SUN = "M12 8A4 4 0 1 1 12 16A4 4 0 1 1 12 8ZM12 2.5V4.5M12 19.5V21.5M2.5 12H4.5M19.5 12H21.5M5.3 5.3L6.7 6.7M17.3 17.3L18.7 18.7M5.3 18.7L6.7 17.3M17.3 6.7L18.7 5.3"
_MOON = "M20 14.5A8.5 8.5 0 1 1 9.5 4A7 7 0 0 0 20 14.5Z"
_DISPLAY = "M3 5H21V16H3ZM9 20H15M12 16V20"
_CHECK = "M5 12.5L10 17.5L19.5 7"

_THEMES = (
    ("light", "Light", _SUN),
    ("dark", "Dark", _MOON),
    ("system", "System", _DISPLAY),
)


def stroke_icon(path: str, class_name: str = "") -> rx.Component:
    """Render a decorative line icon in the current text color.

    Args:
        path: SVG path data on a 24px grid.
        class_name: Classes setting the icon's size and visibility.

    Returns:
        The icon, hidden from assistive technology.
    """
    return rx.el.svg(
        rx.el.path(d=path),
        view_box="0 0 24 24",
        fill="none",
        stroke="currentColor",
        stroke_width="1.6",
        stroke_linecap="round",
        stroke_linejoin="round",
        aria_hidden=True,
        class_name=ui.cn("shrink-0", class_name),
    )


def theme_menu() -> rx.Component:
    """Render the header button that opens the Light, Dark and System menu.

    CSS picks the button's icon from the page theme, so prerendered HTML shows
    the right one before hydration.

    Returns:
        A keyboard-accessible menu of theme choices.
    """
    return ui.menu.root(
        ui.menu.trigger(
            stroke_icon(_SUN, "size-4 dark:hidden"),
            stroke_icon(_MOON, "hidden size-4 dark:block"),
            aria_label="Color theme",
            unstyled=True,
            class_name="docs-navbar-theme",
        ),
        ui.menu.portal(
            ui.menu.positioner(
                ui.menu.popup(
                    ui.menu.radio_group(
                        *(
                            ui.menu.radio_item(
                                stroke_icon(path, "size-[17px]"),
                                rx.el.span(label, class_name="flex-1"),
                                ui.menu.radio_item_indicator(
                                    stroke_icon(_CHECK, "size-[15px]"),
                                    unstyled=True,
                                ),
                                value=mode,
                                label=label,
                                close_on_click=True,
                                on_click=set_color_mode(mode),
                                unstyled=True,
                                class_name="docs-theme-option",
                            )
                            for mode, label, path in _THEMES
                        ),
                        value=color_mode,
                        aria_label="Color theme",
                    ),
                    unstyled=True,
                    class_name="docs-theme-menu",
                ),
                align="end",
                side_offset=8,
                unstyled=True,
                class_name="z-[10000] outline-none",
            ),
        ),
        modal=False,
    )


def theme_row() -> rx.Component:
    """Render the full-width theme switch of the phone menu.

    Returns:
        A labelled group with one toggle button per theme.
    """
    return rx.el.div(
        *(
            rx.el.button(
                stroke_icon(path, "size-[17px]"),
                label,
                type="button",
                aria_pressed=color_mode == mode,
                on_click=set_color_mode(mode),
            )
            for mode, label, path in _THEMES
        ),
        role="group",
        aria_label="Color theme",
        class_name="docs-theme-row",
    )
