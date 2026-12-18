"""Tests for the deprecated Default.com telemetry shim."""

from reflex_components_internal.blocks.telemetry.default import (
    DEFAULT_TELEMETRY_SCRIPT,
    get_default_telemetry_script,
)

import reflex as rx


def test_default_telemetry_loads_nothing() -> None:
    """The retired loader is gone: the constant is empty and the component renders nothing."""
    assert DEFAULT_TELEMETRY_SCRIPT == ""
    assert str(get_default_telemetry_script()) == str(rx.fragment())
