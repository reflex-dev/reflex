"""Screenshots of the platform in the docs."""

import struct
from pathlib import Path

import reflex as rx
from reflex_base import constants

_SCREENSHOTS = (
    Path(__file__).resolve().parents[3] / constants.Dirs.APP_ASSETS / "platform-guides"
)


def platform_screenshot(name: str, alt: str, max_width: int = 960) -> rx.Component:
    """Display a local Flexgen screenshot, keeping small dialogs at a readable size.

    Args:
        name: Filename without the .png extension in assets/platform-guides.
        alt: The relevant action and visible controls.
        max_width: Maximum display width in CSS pixels.

    Returns:
        A responsive image with the same border as other Platform illustrations.
    """
    # PNG's IHDR stores the intrinsic dimensions as two big-endian integers.
    with (_SCREENSHOTS / f"{name}.png").open("rb") as image:
        image.seek(16)
        width, height = struct.unpack(">II", image.read(8))
    return rx.el.img(
        src=rx.asset(f"platform-guides/{name}.png"),
        alt=alt,
        loading="lazy",
        width=max_width,
        custom_attrs={"width": width, "height": height},
        class_name="mx-auto mb-4 block h-auto max-w-full rounded-md border border-border",
    )
