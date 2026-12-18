"""Deprecated: Default.com is no longer used, so this loads nothing."""

from reflex_base.utils import console

import reflex as rx

DEFAULT_TELEMETRY_SCRIPT = ""


def get_default_telemetry_script() -> rx.Component:
    """Return an empty component in place of the retired Default.com loader.

    Returns:
        An empty fragment.
    """
    console.deprecate(
        feature_name="get_default_telemetry_script",
        reason="Default.com is no longer used; remove the call.",
        deprecation_version="0.12.2",
        removal_version="1.0",
    )
    return rx.fragment()
