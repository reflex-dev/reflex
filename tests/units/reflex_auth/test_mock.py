"""Mock sign-in: the signed cookie and where it may be honored."""

import datetime
import time

import pytest
from reflex_auth.mock import (
    MOCK_AUTH_SECRET_ENV,
    MockAuthError,
    MockIdentity,
    check_mock_auth_allowed,
    mock_auth_enabled,
    read_mock_identity,
    sign_mock_identity,
)

SECRET = "s" * 32
CLAIMS = {"sub": "alice", "email": "alice@example.com", "groups": ["admins"]}


@pytest.fixture
def prod_mode(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("reflex.utils.exec.is_prod_mode", lambda: True)


@pytest.fixture
def dev_mode(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("reflex.utils.exec.is_prod_mode", lambda: False)


def test_a_signed_identity_reads_back():
    value = sign_mock_identity(CLAIMS, provider="okta", secret=SECRET)

    assert read_mock_identity(value, secret=SECRET) == MockIdentity(
        claims=CLAIMS, provider="okta"
    )


def test_an_identity_naming_no_provider_reads_back_without_one():
    value = sign_mock_identity(CLAIMS, secret=SECRET)

    identity = read_mock_identity(value, secret=SECRET)

    assert identity is not None
    assert identity.provider is None


def test_another_secret_cannot_read_it():
    value = sign_mock_identity(CLAIMS, secret=SECRET)

    assert read_mock_identity(value, secret="t" * 32) is None


def test_edited_claims_are_refused():
    version, payload, signature = sign_mock_identity(CLAIMS, secret=SECRET).split(".")
    forged = sign_mock_identity({"sub": "mallory"}, secret="t" * 32).split(".")[1]

    assert read_mock_identity(f"{version}.{forged}.{signature}", secret=SECRET) is None
    assert read_mock_identity(f"{version}.{payload}.", secret=SECRET) is None


def test_an_expired_identity_is_refused():
    value = sign_mock_identity(
        CLAIMS, lifetime=datetime.timedelta(seconds=10), secret=SECRET
    )

    assert read_mock_identity(value, secret=SECRET, now=time.time() + 11) is None


@pytest.mark.parametrize("value", ["", "v1", "v1..", "v2.abc.def", "garbage"])
def test_malformed_values_are_refused(value):
    assert read_mock_identity(value, secret=SECRET) is None


@pytest.mark.parametrize("claims", [{}, {"sub": ""}, {"sub": 3}])
def test_an_identity_needs_a_subject(claims):
    with pytest.raises(MockAuthError, match="sub"):
        sign_mock_identity(claims, secret=SECRET)


def test_signing_needs_a_long_enough_secret():
    with pytest.raises(MockAuthError, match="at least"):
        sign_mock_identity(CLAIMS, secret="short")


@pytest.mark.usefixtures("prod_mode")
def test_prod_mode_refuses_to_start_with_the_secret_set(monkeypatch):
    monkeypatch.setenv(MOCK_AUTH_SECRET_ENV, SECRET)

    with pytest.raises(MockAuthError, match="prod mode"):
        check_mock_auth_allowed()
    assert not mock_auth_enabled()


@pytest.mark.usefixtures("prod_mode")
def test_prod_mode_without_the_secret_starts(monkeypatch):
    monkeypatch.delenv(MOCK_AUTH_SECRET_ENV, raising=False)

    check_mock_auth_allowed()
    assert not mock_auth_enabled()


@pytest.mark.usefixtures("dev_mode")
def test_a_short_secret_refuses_to_start(monkeypatch):
    monkeypatch.setenv(MOCK_AUTH_SECRET_ENV, "short")

    with pytest.raises(MockAuthError, match="at least"):
        check_mock_auth_allowed()
    assert not mock_auth_enabled()


@pytest.mark.usefixtures("dev_mode")
def test_dev_mode_with_the_secret_is_on(monkeypatch, caplog):
    monkeypatch.setattr("reflex_auth.mock._warned", False)
    monkeypatch.setenv(MOCK_AUTH_SECRET_ENV, SECRET)

    check_mock_auth_allowed()

    assert mock_auth_enabled()
    assert "Mock sign-in is on" in caplog.text


def test_a_non_ascii_value_is_refused_not_raised():
    assert read_mock_identity("v1.abc.é", secret=SECRET) is None


@pytest.mark.usefixtures("dev_mode")
def test_the_startup_warning_is_logged_once(monkeypatch, caplog):
    monkeypatch.setattr("reflex_auth.mock._warned", False)
    monkeypatch.setenv(MOCK_AUTH_SECRET_ENV, SECRET)

    check_mock_auth_allowed()
    check_mock_auth_allowed()

    assert caplog.text.count("Mock sign-in is on") == 1
