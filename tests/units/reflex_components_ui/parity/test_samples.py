"""Tests for ui_parity.samples."""

from typing import Any

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from ui_parity.samples import snap_lengths, wait_for_text, wait_for_value


class _Page:
    """A page whose expression has a value at each read, which a wait reaches or not."""

    def __init__(self, *values: Any, reached: bool):
        self.values = list(values)
        self.reached = reached
        self.waited: list[tuple[str, str, float | None]] = []

    def wait_for_function(
        self, expression: str, arg: str, timeout: float | None
    ) -> None:
        self.waited.append((expression, arg, timeout))
        if not self.reached:
            msg = "Timeout exceeded."
            raise PlaywrightTimeoutError(msg)

    def evaluate(self, expression: str) -> Any:
        return self.values.pop(0) if len(self.values) > 1 else self.values[0]


def test_wait_for_value_waits_for_the_value_as_json():
    page = _Page(["One"], ["One", "Two"], reached=True)
    wait_for_value(page, "checked()", ["One", "Two"], timeout=250)
    assert page.waited == [
        (
            "expected => JSON.stringify(checked()) === expected",
            '["One","Two"]',
            250,
        )
    ]


def test_wait_for_value_reads_a_value_already_there_without_waiting():
    # Firefox 159 ends no wait in a page with JavaScript disabled, even for a
    # value the page had from the start.
    page = _Page(["One"], reached=False)
    wait_for_value(page, "checked()", ["One"])
    assert page.waited == []


def test_wait_for_value_waits_for_as_long_as_the_page_does_by_default():
    page = _Page([], ["One"], reached=True)
    wait_for_value(page, "checked()", ["One"], timeout=None)
    assert page.waited == [
        ("expected => JSON.stringify(checked()) === expected", '["One"]', None)
    ]


def test_wait_for_value_says_what_it_found_instead():
    page = _Page(["Three"], reached=False)
    with pytest.raises(AssertionError) as error:
        wait_for_value(page, "checked()", ["One"])
    assert str(error.value) == "checked() is ['Three'], not ['One']"


def test_wait_for_value_takes_a_value_that_arrived_as_the_wait_ended():
    page = _Page([], ["One"], reached=False)
    wait_for_value(page, "checked()", ["One"])
    assert page.waited == [
        ("expected => JSON.stringify(checked()) === expected", '["One"]', 5000)
    ]


def test_wait_for_text_says_what_the_element_held_instead():
    page = _Page('["open","escape"]', reached=False)
    with pytest.raises(AssertionError) as error:
        wait_for_text(page, "seen", '["open","escape","closed"]')
    assert str(error.value) == (
        'document.getElementById("seen").textContent is \'["open","escape"]\', '
        'not \'["open","escape","closed"]\''
    )
    assert page.waited == [
        (
            (
                'expected => JSON.stringify(document.getElementById("seen")'
                ".textContent) === expected"
            ),
            '"[\\"open\\",\\"escape\\",\\"closed\\"]"',
            30000,
        )
    ]


def test_snap_lengths_reads_lengths_as_numbers_and_the_rest_as_written():
    expected = ["rgb(229, 72, 77)", "8.1px", "21.5938px", "rgba(255, 255, 255, 0.7)"]
    # Firefox and WebKit serialise the same length with other digits.
    assert (
        snap_lengths(
            ["rgb(229, 72, 77)", "8.1px", "21.6px", "rgba(255, 255, 255, 0.7)"],
            expected,
        )
        == expected
    )
    assert (
        snap_lengths(
            ["rgb(229, 72, 77)", "8.1px", "21.59375px", "rgba(255, 255, 255, 0.7)"],
            expected,
        )
        == expected
    )
    # A length that differs by more than a tenth of a device pixel stays as read,
    # and so does anything that is not a length.
    assert snap_lengths(
        ["rgb(229, 72, 78)", "8px", "21.7px", "rgba(255, 255, 255, 0.7)"], expected
    ) == ["rgb(229, 72, 78)", "8px", "21.7px", "rgba(255, 255, 255, 0.7)"]
    assert snap_lengths(["21.6px"], ["21.5938px", "4px"]) == ["21.6px"]
