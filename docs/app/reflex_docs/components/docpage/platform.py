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
    return rx.image(
        src=rx.asset(f"platform-guides/{name}.png"),
        alt=alt,
        loading="lazy",
        width="100%",
        max_width=f"{max_width}px",
        class_name="rounded-md h-auto mb-4 mx-auto",
        border=f"0.81px solid {rx.color('slate', 5)}",
    )
