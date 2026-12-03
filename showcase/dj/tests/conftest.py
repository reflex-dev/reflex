"""Playwright settings for the DJ showcase's tests."""

from __future__ import annotations

import os
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args: dict) -> dict:
    """Use a preinstalled Chromium when there is one, as in a cloud container.

    Args:
        browser_type_launch_args: pytest-playwright's launch arguments.

    Returns:
        The arguments, with the Chromium of ``DJ_CHROMIUM`` (or the container's) when it exists.
    """
    path = Path(os.environ.get("DJ_CHROMIUM", "/opt/pw-browsers/chromium"))
    if path.exists():
        return {**browser_type_launch_args, "executable_path": str(path)}
    return browser_type_launch_args
