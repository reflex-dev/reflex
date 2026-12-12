"""Shared conftest for all integration tests."""

import logging
import os
from collections.abc import Generator

import pytest
from oidc_provider_mock import User as IdpUser
from oidc_provider_mock import run_server_in_thread

from reflex.testing import AppHarness, AppHarnessProd
from reflex.utils.js_runtimes import install_bun
from tests.integration.auth_harness import ALICE_CLAIMS, BOB_CLAIMS


def pytest_configure(config: pytest.Config):
    """Install bun once, before any pytest-xdist worker starts.

    Every app a test builds installs bun when it is missing, and workers doing
    that at the same time on a fresh machine break each other's download.

    Args:
        config: The pytest config.
    """
    if not hasattr(config, "workerinput"):
        install_bun()


@pytest.fixture(
    scope="session", params=[AppHarness, AppHarnessProd], ids=["dev", "prod"]
)
def app_harness_env(request):
    """Parametrize the AppHarness class to use for the test, either dev or prod.

    Args:
        request: The pytest fixture request object.

    Returns:
        The AppHarness class to use for the test.
    """
    return request.param


@pytest.fixture(autouse=True)
def raise_console_error(request):
    """Capture error-level log records emitted by the framework.

    Help catch spurious error conditions that might otherwise go unnoticed.

    If a test is marked with `ignore_console_error`, captured errors are
    ignored after the test.

    Args:
        request: The pytest request object.

    Yields:
        control to the test function.
    """

    class _ErrorCapture(logging.Handler):
        def __init__(self):
            super().__init__(level=logging.ERROR)
            self.records: list[logging.LogRecord] = []

        def emit(self, record: logging.LogRecord):
            self.records.append(record)

    capture = _ErrorCapture()
    # Handlers on a logger fire regardless of its propagate flag, and every
    # package logger chains through "reflex", so one attachment covers all.
    reflex_logger = logging.getLogger("reflex")
    reflex_logger.addHandler(capture)
    yield
    reflex_logger.removeHandler(capture)
    if "ignore_console_error" not in request.keywords:
        assert not capture.records, "\n".join(
            record.getMessage() for record in capture.records
        )


@pytest.fixture(scope="session")
def mock_idp() -> Generator[str, None, None]:
    """Run a mock OIDC identity provider and point the ``OIDC_*`` env vars at it.

    The provider (``oidc-provider-mock``) runs on a background thread, so the
    whole authorization-code + PKCE flow (token exchange, JWKS validation,
    userinfo) runs with no cloud IdP. The backend under test runs in this
    process, so it reads the env vars set here. ``AUTHLIB_INSECURE_TRANSPORT``
    lets the provider accept plain-http localhost.

    Yields:
        The issuer URI of the running mock IdP.
    """
    env = {
        "AUTHLIB_INSECURE_TRANSPORT": "1",
        "OIDC_CLIENT_ID": "reflex-integration-test",
        "OIDC_CLIENT_SECRET": "reflex-integration-test-secret",
    }
    saved = {key: os.environ.get(key) for key in [*env, "OIDC_ISSUER_URI"]}
    os.environ.update(env)
    users = [
        IdpUser(sub="alice", claims=ALICE_CLAIMS),
        IdpUser(sub="bob", claims=BOB_CLAIMS),
    ]
    try:
        with run_server_in_thread(user_claims=users) as server:
            os.environ["OIDC_ISSUER_URI"] = issuer = (
                f"http://localhost:{server.server_port}"
            )
            yield issuer
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
