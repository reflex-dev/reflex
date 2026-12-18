"""Tests for the deprecated Default.com telemetry shim."""

from unittest.mock import patch

from reflex_components_internal.blocks.telemetry import get_default_telemetry_script
from reflex_components_internal.blocks.telemetry.default import DEFAULT_TELEMETRY_SCRIPT

import reflex as rx


def test_default_telemetry_loads_nothing_and_warns() -> None:
    """The retired loader is gone, and the public shim warns that it is deprecated."""
    with patch("reflex_base.utils.console.deprecate") as deprecate:
        rendered = str(get_default_telemetry_script())

    assert DEFAULT_TELEMETRY_SCRIPT == ""
    assert rendered == str(rx.fragment())
    deprecate.assert_called_once_with(
        feature_name="get_default_telemetry_script",
        reason="Default.com is no longer used; remove the call.",
        deprecation_version="0.12.2",
        removal_version="1.0",
    )
