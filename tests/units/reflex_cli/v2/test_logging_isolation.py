"""CLI tests start from the default log level, whatever ran before them."""

import logging

import pytest
from reflex_base.constants import LogLevel
from reflex_base.utils import log

from .conftest import attach_managed_sinks


def test_managed_sinks_ignore_a_leaked_log_level():
    """A level left behind by an earlier test does not reach the sinks.

    Regression test for #8313: ``test_gcp_deploy_dry_run`` lost its
    ``logger.info`` line whenever an earlier test in the process had raised
    the level to WARNING, because the sinks were configured with that level.
    """
    with pytest.MonkeyPatch.context() as leak:
        # What an earlier test leaves behind: _reset() does not restore it.
        leak.setattr(log, "_log_level", LogLevel.WARNING)
        log._reset()

        with pytest.MonkeyPatch.context() as mp:
            attach_managed_sinks(mp)

            assert log.get_log_level() is LogLevel.INFO
            assert log._console_handler().level == logging.INFO
            assert logging.getLogger("reflex_cli.v2.gcp").isEnabledFor(logging.INFO)
