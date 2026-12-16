"""CLI tests start from the default log level, whatever ran before them."""

import logging

from reflex_base.constants import LogLevel
from reflex_base.utils import log


def test_cli_tests_start_at_the_default_log_level():
    """A level left behind by an earlier test does not reach the sinks here.

    Regression test for #8313: ``test_gcp_deploy_dry_run`` lost its
    ``logger.info`` line whenever an earlier test in the process had raised
    the level to WARNING, because the sinks were configured with that level.
    """
    assert log.get_log_level() is LogLevel.INFO
    assert log._console_handler().level == logging.INFO
    assert logging.getLogger("reflex_cli.v2.gcp").isEnabledFor(logging.INFO)
