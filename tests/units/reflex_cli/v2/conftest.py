"""Fixtures for the hosting CLI command tests."""

import pytest
from reflex_base.constants import LogLevel
from reflex_base.utils import log


@pytest.fixture(autouse=True)
def _managed_logging(monkeypatch):
    """Run each CLI test with the managed logging sinks attached.

    The commands under test always execute under the ``reflex`` group in
    production, whose callback enables managed logging; invoking them
    directly through CliRunner skips that, so attach the sinks here to keep
    logger output visible in ``result.output``.

    The level is pinned to the CLI default because it is module-global state
    that ``log._reset()`` leaves alone: a level set by an earlier test in the
    same process would otherwise become the sink's level here, and tests that
    stub out ``set_log_level`` (``test_gcp.py``) never reset it themselves.
    """
    monkeypatch.setenv(log._MANAGED_ENV_VAR, "true")
    monkeypatch.setattr(log, "_log_level", LogLevel.INFO)
    log.configure()
    yield
    log._reset()
