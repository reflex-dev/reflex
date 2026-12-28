"""Collapsible accordion box used by alert and video blocks."""

from collections.abc import Sequence

from reflex_base.constants.colors import ColorType

import reflex as rx


def collapsible_box(
    trigger_children: Sequence[rx.Component],
    body: rx.Component,
    color: ColorType,
    *,
    item_border_radius: str = "12px",
    background_shade: int = 3,
    background_override: str | None = None,
    border_override: str | None = None,
    foreground_override: str | None = None,
) -> rx.Component:
    """Collapsible accordion wrapper shared by alert and video directives.

    Returns:
        The component.
    """
    bg = background_override or f"{rx.color(color, background_shade)}"
    border_color = border_override or f"{rx.color(color, 4)}"
    foreground = foreground_override or f"{rx.color(color, 11)}"
    return rx.box(
        rx.accordion.root(
            rx.accordion.item(
                rx.accordion.header(
                    # A callout is not a section, so its title stays out of the outline.
                    rx.el.div(
                        rx.accordion.trigger(
                            rx.hstack(
                                *trigger_children,
                                rx.accordion.icon(
                                    color=foreground,
                                    size=16,
                                    flex_shrink="0",
                                    margin_top="4px",
                                ),
                                align_items="start",
                                justify_content="left",
                                text_align="left",
                                spacing="2",
                                width="100%",
                            ),
                            padding="0px",
                            font_size="15px",
                            line_height="1.7",
                            overflow_wrap="anywhere",
                            style={"& code": {"font_size": "0.875em"}},
                            color=f"{foreground} !important",
                            background_color="transparent !important",
                            border_radius="12px",
                            _hover={},
                        ),
                    ),
                    as_child=True,
                ),
                body,
                border_radius=item_border_radius,
                padding=["16px", "24px"],
                background_color=bg,
                border="none",
            ),
            background="transparent !important",
            border_radius="12px",
            box_shadow="none !important",
            collapsible=True,
            width="100%",
        ),
        border=f"1px solid {border_color}",
        border_radius="12px",
        background_color=f"{bg} !important",
        width="100%",
        margin_bottom="16px",
        margin_top="16px",
        overflow="hidden",
        class_name="docs-callout",
    )
