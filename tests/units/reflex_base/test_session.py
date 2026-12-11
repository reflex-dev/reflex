"""Tests for signed session credentials and client bindings."""

import base64
import hashlib
import hmac
import json
import os
from dataclasses import FrozenInstanceError
from unittest.mock import patch

import pytest
from reflex_base.config import Config
from reflex_base.environment import environment
from reflex_base.session import (
    _AUTH_CACHE_SIZE,
    SHARED_TOKEN_PREFIX,
    SessionToken,
    SessionTokenManager,
    _load_secrets,
    authorize,
    ensure_secret_key,
)
from reflex_base.utils.exceptions import (
    EnvironmentVarValueError,
    SessionAuthorizationError,
)

GENERATED_KEY = environment.REFLEX_GENERATED_SECRET_KEY.name
SECRET = b"a" * 32
OTHER_SECRET = b"b" * 32


@pytest.fixture
def manager(monkeypatch):
    """Create an isolated codec with a fixed clock.

    Returns:
        A codec with a 100-second session lifetime.
    """
    monkeypatch.setattr("reflex_base.session.time.time", lambda: 1000)
    return SessionTokenManager("test", ttl=100, secrets=(SECRET,))


def _signed_token(header, claims, secret=SECRET):
    """Construct independently signed inputs to exercise strict decoding.

    Returns:
        A signed JWT containing the supplied header and claims.
    """
    segments = [
        base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=")
        for value in (header, claims)
    ]
    message = b".".join(segments)
    signature = base64.urlsafe_b64encode(hmac.digest(secret, message, "sha256")).rstrip(
        b"="
    )
    return (message + b"." + signature).decode()


def test_round_trip_and_public_session(manager):
    """Round-trip immutable sessions without exposing private identifiers or keys.

    Args:
        manager: The session codec fixture.
    """
    session = manager.create()
    encoded = manager.encode(session)
    decoded = manager.decode(encoded)
    assert decoded == session
    assert session.issued_at == 1000
    assert session.expires_at == 1100
    assert session.id == hashlib.sha256(session._sid.encode()).hexdigest()
    assert len(session._sid) == 32
    assert session._sid not in repr(session)
    assert SECRET.decode() not in repr(session)
    with pytest.raises(FrozenInstanceError):
        session.issued_at = 0
    assert manager.create().id != session.id
    header = json.loads(base64.urlsafe_b64decode(encoded.split(".")[0] + "=="))
    assert header == {
        "alg": "HS256",
        "typ": "JWT",
        "kid": hashlib.sha256(SECRET).hexdigest()[:16],
    }


@pytest.mark.parametrize(
    "token", ["", "x", "x.y", "x.y.z.w", "x.y.z", "!.e30.AA", "e30.é.AA", "a" * 4097]
)
def test_decode_malformed(manager, token):
    """Reject malformed session credentials.

    Args:
        manager: The session codec fixture.
        token: The malformed credential.
    """
    assert manager.decode(token) is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("v", 2),
        ("v", True),
        ("v", None),
        ("sid", ""),
        ("sid", "g" * 32),
        ("sid", 123),
        ("sid", "a" * 31),
        ("iat", 1061),
        ("iat", "1000"),
        ("iat", True),
        ("iat", None),
        ("exp", 1000),
        ("exp", 999),
        ("exp", "1100"),
        ("exp", True),
    ],
)
def test_decode_rejects_invalid_claims(manager, field, value):
    """Reject signed credentials with invalid claim values.

    Args:
        manager: The session codec fixture.
        field: The claim to replace.
        value: The invalid claim value.
    """
    claims = {
        "v": 1,
        "aud": "test",
        "sid": "a" * 32,
        "iat": 1000,
        "exp": 1100,
        "oat": 1000,
    }
    header = {"alg": "HS256", "kid": next(iter(manager._keys))}
    assert manager.decode(_signed_token(header, claims)) is not None
    claims[field] = value
    header = {"alg": "HS256", "kid": next(iter(manager._keys))}
    assert manager.decode(_signed_token(header, claims)) is None


@pytest.mark.parametrize(
    "header",
    [
        {"alg": "none"},
        {"alg": "HS384"},
        {"alg": "HS256", "kid": "unknown"},
        {"alg": "HS256", "kid": []},
        [],
        None,
    ],
)
def test_decode_rejects_wrong_algorithm_or_key(manager, header):
    """Reject unsupported algorithms, unknown keys, and malformed headers.

    Args:
        manager: The session codec fixture.
        header: The invalid JWT header.
    """
    claims = {
        "v": 1,
        "aud": "test",
        "sid": "a" * 32,
        "iat": 1000,
        "exp": 1100,
        "oat": 1000,
    }
    assert manager.decode(_signed_token(header, claims)) is None


def test_decode_rejects_bad_signature_and_nonobject_claims(manager):
    """Reject incorrect signatures and claims that are not objects.

    Args:
        manager: The session codec fixture.
    """
    header = {"alg": "HS256", "kid": next(iter(manager._keys))}
    claims = {
        "v": 1,
        "aud": "test",
        "sid": "a" * 32,
        "iat": 1000,
        "exp": 1100,
        "oat": 1000,
    }
    assert manager.decode(_signed_token(header, claims, OTHER_SECRET)) is None
    assert manager.decode(_signed_token(header, [])) is None


def test_refresh_keeps_existing_client_bindings(manager, monkeypatch):
    """Refresh a session without changing client token ownership.

    Args:
        manager: The session codec fixture.
        monkeypatch: The clock override fixture.
    """
    session = manager.create()
    client_token = manager.create_client_token(session)
    monkeypatch.setattr("reflex_base.session.time.time", lambda: 1050)
    refreshed = manager.refresh(session)
    assert refreshed.id == session.id
    assert refreshed.issued_at == 1050
    assert refreshed.expires_at == 1150
    assert refreshed.authorizes(client_token)
    monkeypatch.setattr("reflex_base.session.time.time", lambda: 1100)
    assert manager.decode(manager.encode(session)) is None
    assert manager.decode(manager.encode(refreshed)) == refreshed


def test_client_token_binding_and_format(manager):
    """Verify client token formatting, session ownership, and trusted access.

    Args:
        manager: The session codec fixture.
    """
    session, other_session = manager.create(), manager.create()
    token = manager.create_client_token(session)
    nonce, signature = token.split(".")
    assert len(nonce) == len(signature) == 32
    assert "_" not in token
    assert session.authorizes(token)
    assert not other_session.authorizes(token)
    assert not session.authorizes(nonce + "." + "0" * 32)
    assert SessionToken.SYSTEM.authorizes("trusted-internal-token")


@pytest.mark.parametrize(
    "token",
    ["", "abc", "legacy_uuid", "a" * 32 + "." + "b" * 31, "é" * 65, "a" * 10_000],
)
def test_invalid_client_tokens_are_not_cached(manager, token):
    """Keep invalid client tokens out of the authorization cache.

    Args:
        manager: The session codec fixture.
        token: The invalid client token.
    """
    session = manager.create()
    assert not session.authorizes(token)
    assert not session._authorized


def test_authorization_cache_is_bounded_and_skips_hmac(manager):
    """Bound successful authorization caching and reuse verified signatures.

    Args:
        manager: The session codec fixture.
    """
    session = manager.create()
    token = manager.create_client_token(session)
    assert session.authorizes(token)
    with patch(
        "reflex_base.session._client_signature", side_effect=AssertionError("cached")
    ):
        assert session.authorizes(token)
    for _ in range(_AUTH_CACHE_SIZE + 1):
        assert session.authorizes(manager.create_client_token(session))
    assert len(session._authorized) <= _AUTH_CACHE_SIZE
    assert session.authorizes(token)


def test_key_rotation(manager):
    """Rotate signing keys while retaining verified client token bindings.

    Args:
        manager: The session codec fixture using the original key.
    """
    session = manager.create()
    old_cookie = manager.encode(session)
    old_client = manager.create_client_token(session)
    rotated = SessionTokenManager("test", secrets=(OTHER_SECRET, SECRET))
    rotated_session = rotated.decode(old_cookie)
    assert rotated_session is not None
    assert rotated_session.authorizes(old_client)
    assert rotated_session.authorizes(rotated.create_client_token(rotated_session))
    new_cookie = rotated.encode(rotated_session)
    assert manager.decode(new_cookie) is None
    new_only = SessionTokenManager("test", secrets=(OTHER_SECRET,))
    assert new_only.decode(old_cookie) is None
    renewed = new_only.decode(new_cookie)
    assert renewed is not None
    assert renewed.authorizes(old_client)


def test_secrets_load_lazily_and_cookies_are_app_specific(monkeypatch):
    """Isolate cookie names by app without eagerly reading signing secrets.

    Args:
        monkeypatch: The test environment fixture.
    """
    with patch(
        "reflex_base.session._load_secrets",
        side_effect=AssertionError("eager secret read"),
    ):
        first = SessionTokenManager("first")
        second = SessionTokenManager("second")
        assert first.cookie_name != second.cookie_name
        assert first.cookie_name == SessionTokenManager("first").cookie_name


def test_sessions_cannot_cross_apps_sharing_signing_keys(manager):
    """A valid signature must not authorize credentials issued for another app."""
    other = SessionTokenManager("other", secrets=(SECRET,))
    credential = manager.encode(manager.create())
    assert manager.decode(credential) is not None
    assert other.decode(credential) is None


@pytest.mark.parametrize("audience", [None, "other", ["test"], 1])
def test_decode_rejects_missing_or_invalid_audience(manager, audience):
    """Require the issuing app's exact signed audience, including its type."""
    claims = {
        "v": 1,
        "aud": "test",
        "sid": "a" * 32,
        "iat": 1000,
        "exp": 1100,
        "oat": 1000,
    }
    if audience is None:
        del claims["aud"]
    else:
        claims["aud"] = audience
    header = {"alg": "HS256", "kid": next(iter(manager._keys))}
    assert manager.decode(_signed_token(header, claims)) is None


def test_unknown_signing_key_warns_once(manager, caplog):
    """Different instance secrets produce one diagnostic without credentials.

    Args:
        manager: The session codec fixture.
        caplog: The captured log records.
    """
    other = SessionTokenManager("test", secrets=(OTHER_SECRET,))
    credential = other.encode(other.create())
    for _ in range(2):
        assert manager.decode(credential) is None
    assert caplog.messages == [
        (
            "Unrecognized session signing key. Backend instances may be using "
            "different REFLEX_SECRET_KEY values."
        )
    ]


def test_credentials_from_a_backend_with_a_faster_clock(manager, caplog):
    """A credential issued up to a minute ahead of this clock is accepted.

    Replicas whose clocks differ by up to a minute accept each other's cookies
    and exchange credentials, and renewing such a session keeps its time of
    issue. Past that minute the credential is rejected and the cause is logged
    once.

    Args:
        manager: The session codec fixture.
        caplog: The captured log records.
    """
    ahead = SessionTokenManager("test", ttl=100, secrets=(SECRET,))
    with patch("reflex_base.session.time.time", lambda: 1060):
        session = ahead.create()
        cookie = ahead.encode(session)
        exchange = ahead.encode(session, exchange=True)
    assert manager.decode(cookie) == session
    exchanged = manager.decode(exchange, exchange=True)
    assert exchanged is not None
    assert (exchanged.id, exchanged.issued_at, exchanged.expires_at) == (
        session.id,
        1060,
        1120,
    )
    refreshed = manager.refresh(session)
    assert (refreshed.issued_at, refreshed.expires_at, refreshed.created_at) == (
        1060,
        1160,
        1060,
    )
    assert refreshed.id == session.id
    assert manager.decode(manager.encode(refreshed)) == refreshed
    assert caplog.messages == []

    # Within the leeway, a credential still must not expire when it is issued.
    claims = {"v": 1, "aud": "test", "sid": "a" * 32, "iat": 1050, "exp": 1050}
    header = {"alg": "HS256", "kid": next(iter(manager._keys))}
    assert manager.decode(_signed_token(header, {**claims, "oat": 1050})) is None
    assert caplog.messages == []

    with patch("reflex_base.session.time.time", lambda: 1061):
        too_far = ahead.encode(ahead.create())
    for _ in range(2):
        assert manager.decode(too_far) is None
    assert caplog.messages == [
        (
            "Rejected a session credential issued 61 seconds ahead of this "
            "backend's clock, so browser sessions are lost. Backend clocks may "
            "be out of sync: synchronize them, for example with NTP. This "
            "warning is logged once per worker."
        )
    ]


def test_exchange_credentials_from_a_backend_with_a_slower_clock(manager, caplog):
    """An exchange credential that expired by this clock logs a likely clock skew.

    A browser exchanges its credential within seconds, so a backend a minute
    ahead of the one that issued the credential points to unsynchronized
    clocks. An expired cookie is only old, so it is not logged.

    Args:
        manager: The session codec fixture.
        caplog: The captured log records.
    """
    behind = SessionTokenManager("test", ttl=100, secrets=(SECRET,))
    with patch("reflex_base.session.time.time", lambda: 941):
        session = behind.create()
        accepted = behind.encode(session, exchange=True)
    with patch("reflex_base.session.time.time", lambda: 940):
        session = behind.create()
        expired = behind.encode(session, exchange=True)
        cookie = behind.encode(session)
    assert manager.decode(accepted, exchange=True) is not None
    with patch("reflex_base.session.time.time", lambda: 1040):
        assert manager.decode(cookie) is None
    # A session that ends sooner than the exchange lifetime shortens the
    # credential, so its expiry is not a sign of clock skew.
    ending = SessionTokenManager("test", ttl=100, max_age=130, secrets=(SECRET,))
    with patch("reflex_base.session.time.time", lambda: 900):
        late = ending.create()
    with patch("reflex_base.session.time.time", lambda: 999):
        cut_short = ending.encode(ending.refresh(late), exchange=True)
    with patch("reflex_base.session.time.time", lambda: 1030):
        assert ending.decode(cut_short, exchange=True) is None
    assert caplog.messages == []
    for _ in range(2):
        assert manager.decode(expired, exchange=True) is None
    assert caplog.messages == [
        (
            "Rejected a session credential for exchange issued 60 seconds "
            "before this backend's clock time, past its 60-second lifetime, so "
            "browser sessions are lost. Backend clocks may be out of sync: "
            "synchronize them, for example with NTP. This warning is logged "
            "once per worker."
        )
    ]


def _session_key(secret: bytes) -> bytes:
    """Derive the session signing key the codec uses for an app secret key.

    Args:
        secret: The app secret key.

    Returns:
        The session signing key.
    """
    return hmac.digest(secret, b"reflex-session", "sha256")


def test_environment_key_ring_derives_session_keys(tmp_path, monkeypatch):
    """Derive one session key per configured secret without writing files.

    Args:
        tmp_path: The isolated working directory.
        monkeypatch: The environment override fixture.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("REFLEX_SECRET_KEY", "a" * 32 + ", " + "b" * 32)
    assert _load_secrets() == (_session_key(SECRET), _session_key(OTHER_SECRET))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("value", ["short", "a" * 32 + ",", "," + "b" * 32])
def test_invalid_secret_never_discloses_its_value(monkeypatch, value):
    """Reject invalid configured secrets without including them in errors.

    Args:
        monkeypatch: The environment override fixture.
        value: The invalid signing key configuration.
    """
    monkeypatch.setenv("REFLEX_SECRET_KEY", value)
    with pytest.raises(ValueError) as error:
        _load_secrets()
    assert str(error.value) == "REFLEX_SECRET_KEY keys must each be at least 32 bytes"
    # `reflex run` calls this before the backend starts, so it fails at startup.
    with pytest.raises(ValueError) as startup_error:
        ensure_secret_key()
    assert str(startup_error.value) == str(error.value)


@pytest.mark.parametrize(
    ("env_mode", "message"),
    [
        (
            "dev",
            (
                "REFLEX_SECRET_KEY is not set, so Reflex generated a temporary key: "
                "browser sessions reset when the backend restarts, and backend "
                "processes that do not share the key reject each other's sessions."
            ),
        ),
        (
            "prod",
            (
                "REFLEX_SECRET_KEY is not set. Reflex generated a temporary key.\n"
                "ALL BROWSER SESSIONS RESET ON EVERY RESTART, and servers that do "
                "not share this key reject each other's sessions.\n"
                "Set REFLEX_SECRET_KEY to a random value of at least 32 bytes, for "
                "example the output of: "
                'python -c "import secrets; print(secrets.token_hex(32))"'
            ),
        ),
    ],
)
def test_missing_secret_key_is_generated_once_and_exported(
    tmp_path, monkeypatch, caplog, env_mode, message
):
    """Generate one key into the environment so later worker processes share it.

    Args:
        tmp_path: The isolated working directory.
        monkeypatch: The environment override fixture.
        caplog: The captured log records.
        env_mode: The Reflex environment mode.
        message: The warning for that mode.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("REFLEX_SECRET_KEY", "unset")
    monkeypatch.delenv("REFLEX_SECRET_KEY")
    monkeypatch.setenv(GENERATED_KEY, "unset")
    monkeypatch.delenv(GENERATED_KEY)
    monkeypatch.setenv("REFLEX_ENV_MODE", env_mode)

    key = ensure_secret_key()

    assert os.environ[GENERATED_KEY] == key
    assert "REFLEX_SECRET_KEY" not in os.environ
    assert len(key.encode()) >= 32
    assert ensure_secret_key() == key
    assert _load_secrets() == (_session_key(key.encode()),)
    assert caplog.messages == [message]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("ttl", "refresh_interval"),
    [(0, None), (-1, None), (100, 0), (100, 100), (100, -1)],
)
def test_invalid_lifetimes(ttl, refresh_interval):
    """Reject session lifetimes and refresh intervals outside their valid ranges.

    Args:
        ttl: The requested session lifetime.
        refresh_interval: The requested refresh interval.
    """
    with pytest.raises(ValueError) as error:
        SessionTokenManager("app", ttl=ttl, refresh_interval=refresh_interval)
    assert (
        str(error.value)
        == "Session TTL must be positive and refresh interval between zero and TTL"
    )


def test_config_defaults_and_secret_is_not_config(monkeypatch):
    """Expose session timing configuration while keeping signing secrets separate.

    Args:
        monkeypatch: The environment override fixture.
    """
    monkeypatch.setenv("REFLEX_SECRET_KEY", SECRET.decode())
    monkeypatch.delenv("REFLEX_SESSION_TOKEN_TTL", raising=False)
    monkeypatch.delenv("REFLEX_SESSION_TOKEN_REFRESH_INTERVAL", raising=False)
    config = Config(app_name="test")
    assert config.session_token_ttl == 604800
    assert config.session_token_refresh_interval is None
    assert config.session_token_max_age == 604800
    assert "secret_key" not in config.class_fields()
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_TTL", "100")
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_REFRESH_INTERVAL", "25")
    config = Config(app_name="test")
    assert config.session_token_ttl == 100
    assert config.session_token_refresh_interval == 25


@pytest.mark.parametrize("mode", ["off", "warn", "enforce"])
def test_session_rollout_mode(monkeypatch, mode):
    """Default to enforcement and accept only supported rollout modes.

    Args:
        monkeypatch: The environment override fixture.
        mode: The supported rollout mode to select.
    """
    monkeypatch.delenv("REFLEX_SESSION_TOKEN_MODE", raising=False)
    assert environment.REFLEX_SESSION_TOKEN_MODE.get() == "enforce"
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", mode)
    assert environment.REFLEX_SESSION_TOKEN_MODE.get() == mode
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "invalid")
    with pytest.raises(EnvironmentVarValueError):
        environment.REFLEX_SESSION_TOKEN_MODE.get()


def test_exchange_credential_is_short_lived_and_single_purpose(manager, monkeypatch):
    """An exchange credential expires after a minute and is not a cookie value.

    Args:
        manager: The session codec fixture.
        monkeypatch: The clock override fixture.
    """
    session = manager.create()
    credential = manager.encode(session, exchange=True)
    assert manager.decode(credential) is None
    exchanged = manager.decode(credential, exchange=True)
    assert exchanged is not None
    assert exchanged.id == session.id
    assert manager.decode(manager.encode(session), exchange=True) is None
    monkeypatch.setattr("reflex_base.session.time.time", lambda: 1060)
    assert manager.decode(credential, exchange=True) is None
    assert manager.decode(manager.encode(session)) is not None


@pytest.mark.parametrize("mode", ["off", "warn", "enforce"])
def test_client_token_for_replaces_unowned_tokens_only_when_enforced(
    manager, monkeypatch, mode
):
    """One rule decides the token of a tab for the socket and the endpoint.

    Args:
        manager: The session codec fixture.
        monkeypatch: The environment override fixture.
        mode: The session token mode.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", mode)
    session = manager.create()
    owned = manager.create_client_token(session)
    foreign = manager.create_client_token(manager.create())
    assert manager.client_token_for(session, owned) == owned
    assert session.authorizes(manager.client_token_for(session, ""))
    kept = manager.client_token_for(session, foreign)
    assert (kept == foreign) is (mode != "enforce")
    assert session.authorizes(kept) is (mode == "enforce")
    # No mode keeps a token in the namespace of shared states.
    assert session.authorizes(
        manager.client_token_for(session, f"{SHARED_TOKEN_PREFIX}lobby")
    )


@pytest.mark.parametrize("mode", ["off", "warn", "enforce"])
def test_shared_state_tokens_are_never_client_tokens(manager, monkeypatch, mode):
    """Every mode refuses a token in the namespace of shared states, except to SYSTEM.

    Args:
        manager: The session codec fixture.
        monkeypatch: The environment override fixture.
        mode: The session token mode.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", mode)
    shared = f"{SHARED_TOKEN_PREFIX}lobby"
    for session in (None, manager.create()):
        with pytest.raises(SessionAuthorizationError) as error:
            authorize(session, shared)
        assert str(error.value) == "A shared state token is not a client token."
    authorize(SessionToken.SYSTEM, shared)


def test_refresh_stops_at_the_maximum_session_age(monkeypatch):
    """A session cannot be renewed past its maximum age.

    Renewal keeps the time of first issue, so a credential that is renewed
    again and again still ends. A stolen credential cannot stay alive forever.

    Args:
        monkeypatch: The clock override fixture.
    """
    now = 1000
    monkeypatch.setattr("reflex_base.session.time.time", lambda: now)
    manager = SessionTokenManager("test", ttl=100, max_age=250, secrets=(SECRET,))
    session = manager.create()
    assert (session.created_at, session.expires_at) == (1000, 1100)
    for moment, expires_at in ((1090, 1190), (1180, 1250), (1240, 1250)):
        now = moment
        session = manager.decode(manager.encode(manager.refresh(session)))
        assert session is not None
        assert (session.created_at, session.expires_at) == (1000, expires_at)
    credential = manager.encode(session)
    now = 1250
    assert manager.decode(credential) is None

    # A credential cannot claim a lifetime past its first issue plus the maximum.
    now = 1300
    claims = {"v": 1, "aud": "test", "sid": "a" * 32, "iat": 1300, "exp": 1400}
    header = {"alg": "HS256", "typ": "JWT", "kid": next(iter(manager._keys))}
    assert manager.decode(_signed_token(header, {**claims, "oat": 1300})) is not None
    assert manager.decode(_signed_token(header, {**claims, "oat": 1000})) is None
    assert manager.decode(_signed_token(header, claims)) is None


def test_maximum_session_age_defaults_to_seven_days():
    """The default maximum age is seven days."""
    assert SessionTokenManager("test", secrets=(SECRET,)).max_age == 7 * 24 * 60 * 60


@pytest.mark.parametrize("blank", ["", "  "])
def test_blank_secret_key_generates_one_key_for_all_workers(monkeypatch, caplog, blank):
    """A blank key is treated as unset, and every worker gets the generated key.

    An environment file with ``REFLEX_SECRET_KEY=`` restores the blank value
    each time a process loads its config. The generated key is kept apart from
    that variable, so a worker that starts later still finds it.

    Args:
        monkeypatch: The environment override fixture.
        caplog: The captured log records.
        blank: The blank configured value.
    """
    monkeypatch.setenv("REFLEX_SECRET_KEY", blank)
    monkeypatch.setenv(GENERATED_KEY, "unset")
    monkeypatch.delenv(GENERATED_KEY)
    monkeypatch.setenv("REFLEX_ENV_MODE", "dev")

    key = ensure_secret_key()

    assert len(key.encode()) >= 32
    assert caplog.messages == [
        (
            "REFLEX_SECRET_KEY is not set, so Reflex generated a temporary key: "
            "browser sessions reset when the backend restarts, and backend "
            "processes that do not share the key reject each other's sessions."
        )
    ]
    # A worker inherits the environment, then its config load restores the blank.
    monkeypatch.setenv("REFLEX_SECRET_KEY", blank)
    assert ensure_secret_key() == key
    assert _load_secrets() == (_session_key(key.encode()),)
    assert len(caplog.messages) == 1
