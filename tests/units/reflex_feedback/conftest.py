"""Fixtures of the feedback plugin's tests."""

import pytest
from pytest_mock import MockerFixture
from reflex_base.config import Config
from reflex_feedback import FeedbackPlugin


@pytest.fixture(autouse=True)
def recorder_config(mocker: MockerFixture) -> Config:
    """Enable the plugin in the config that ``recorder`` checks.

    Args:
        mocker: The pytest-mock fixture.

    Returns:
        The config.
    """
    config = Config(app_name="app", plugins=[FeedbackPlugin()])
    mocker.patch("reflex_feedback.recorder.get_config", return_value=config)
    return config
