"""Tests for the website's pixel trackers."""

from reflex_components_internal.blocks.telemetry import (
    get_ahrefs_trackers,
    get_google_analytics_trackers,
    get_leadpipe_trackers,
    get_posthog_trackers,
    get_unify_trackers,
    gtag_report_conversion,
)
from reflex_site_shared.telemetry.pixels import get_pixel_website_trackers


def test_pixel_trackers_are_exactly_the_supported_vendors() -> None:
    """The website loads these trackers, in order, and nothing else (no Default.com)."""
    expected = [
        *get_google_analytics_trackers(tracking_id="G-4T7C8ZD9TR"),
        gtag_report_conversion(
            conversion_id_and_label="AW-11360851250/ASB4COvpisIbELKqo6kq"
        ),
        get_unify_trackers(),
        get_leadpipe_trackers(),
        get_posthog_trackers(
            project_id="phc_JoMo0fOyi0GQAooY3UyO9k0hebGkMyFJrrCw1Gt5SGb"
        ),
        get_ahrefs_trackers(data_key="jfWzj2SzNXnkj1KsOs5WEg"),
    ]

    assert [str(tracker) for tracker in get_pixel_website_trackers()] == [
        str(tracker) for tracker in expected
    ]
