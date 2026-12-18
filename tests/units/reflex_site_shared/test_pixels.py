"""Tests for the website's pixel trackers."""

from reflex_site_shared.telemetry.pixels import get_pixel_website_trackers


def test_pixel_trackers_do_not_load_default_com() -> None:
    """Default.com is retired; its loader must not come back with the trackers."""
    rendered = "\n".join(str(tracker) for tracker in get_pixel_website_trackers())

    assert "G-4T7C8ZD9TR" in rendered
    assert "default.com" not in rendered
    assert "__default__" not in rendered
