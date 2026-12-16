"""Screenshots of the platform in the docs."""

import reflex as rx


def platform_screenshot(name: str, alt: str, max_width: int = 960) -> rx.Component:
    """Display a local Flexgen screenshot, keeping small dialogs at a readable size.

    Args:
        name: Filename without the .png extension in assets/platform-guides.
        alt: The relevant action and visible controls.
        max_width: Maximum display width in CSS pixels.

    Returns:
        A responsive image with the same border as other Platform illustrations.
    """
    return rx.el.img(
        src=rx.asset(f"platform-guides/{name}.png"),
        alt=alt,
        loading="lazy",
        width=max_width,
        class_name="mx-auto mb-4 block h-auto max-w-full rounded-md border border-border",
    )
