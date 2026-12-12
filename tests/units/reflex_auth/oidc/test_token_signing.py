"""ML-DSA-65 id tokens: asking the issuer for them, verifying them, and refusing others."""

import asyncio
import base64
import json
import time
from typing import Any

import pytest
from joserfc import jwk, jwt
from joserfc.errors import InvalidKeyIdError
from reflex_auth.oidc import utils as oidc_utils
from reflex_auth.oidc.utils import (
    ALG_PARAMETER_SUPPORTED,
    ML_DSA_65,
    ValidationError,
    requested_id_token_alg,
    verify_jwt,
)

mldsa = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.mldsa")
MLDSA65PrivateKey = mldsa.MLDSA65PrivateKey

ISSUER = "https://build.example/oidc"
AUDIENCE = "app-id"
JWKS_URI = ISSUER + "/jwks"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


class _MLDSAKey:
    def __init__(self, kid: str):
        self.kid = kid
        self.private = MLDSA65PrivateKey.generate()

    def jwk(self) -> dict:
        return {
            "kty": "AKP",
            "alg": ML_DSA_65,
            "use": "sig",
            "kid": self.kid,
            "pub": _b64(self.private.public_key().public_bytes_raw()),
        }

    def sign(self, claims: dict, *, kid: str | None = None) -> str:
        header = {"alg": ML_DSA_65, "kid": kid or self.kid, "typ": "JWT"}
        signing_input = (
            _b64(json.dumps(header).encode()) + "." + _b64(json.dumps(claims).encode())
        )
        signature = self.private.sign(signing_input.encode("ascii"))
        return signing_input + "." + _b64(signature)


def _claims(**extra) -> dict:
    now = int(time.time())
    return {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": "user-1",
        "iat": now,
        "exp": now + 600,
        **extra,
    }


class _Client:
    """Serves the issuer's metadata and key set, and counts key set fetches."""

    def __init__(self, metadata: dict, *key_sets: dict):
        self.metadata = {"jwks_uri": JWKS_URI, **metadata}
        self.key_sets = list(key_sets)
        self.jwks_fetches = 0

    def get(self, url, *, headers=None):
        if url.endswith("/.well-known/openid-configuration"):
            return _Ctx(self.metadata)
        if url == JWKS_URI:
            index = min(self.jwks_fetches, len(self.key_sets) - 1)
            self.jwks_fetches += 1
            return _Ctx(self.key_sets[index])
        msg = f"unexpected GET {url}"
        raise AssertionError(msg)

    def post(self, url, *, headers=None, data=None):
        msg = "unexpected POST"
        raise AssertionError(msg)


def _client(metadata: dict, *key_sets: dict) -> Any:
    return _Client(metadata, *key_sets)


class _Response:
    def __init__(self, payload: dict):
        self._payload = payload
        self.status = 200

    async def json(self):
        return self._payload

    async def text(self):
        return ""


class _Ctx:
    def __init__(self, payload: dict):
        self._payload = payload

    async def __aenter__(self):
        # Yield, as a real request does, so concurrent callers interleave.
        await asyncio.sleep(0)
        return _Response(self._payload)

    async def __aexit__(self, *args):
        return None


ADVERTISED = {
    "id_token_signing_alg_values_supported": ["RS256", ML_DSA_65],
    ALG_PARAMETER_SUPPORTED: True,
}


@pytest.fixture(autouse=True)
def _clear_caches():
    oidc_utils._OIDC_CACHE.clear()
    oidc_utils._JWKS_FETCHED_AT.clear()
    oidc_utils._JWKS_REFETCH_LOCKS.clear()
    yield
    oidc_utils._OIDC_CACHE.clear()
    oidc_utils._JWKS_FETCHED_AT.clear()
    oidc_utils._JWKS_REFETCH_LOCKS.clear()


@pytest.mark.parametrize(
    ("metadata", "expected"),
    [
        (ADVERTISED, ML_DSA_65),
        ({"id_token_signing_alg_values_supported": ["RS256", ML_DSA_65]}, None),
        (
            {
                "id_token_signing_alg_values_supported": ["RS256"],
                ALG_PARAMETER_SUPPORTED: True,
            },
            None,
        ),
        ({}, None),
    ],
)
async def test_ml_dsa_is_asked_for_only_when_the_issuer_advertises_both(
    metadata, expected
):
    client = _client(metadata, {"keys": []})
    assert await requested_id_token_alg(ISSUER, client=client) == expected


async def test_an_ml_dsa_token_verifies_against_its_published_key():
    key = _MLDSAKey("k1.ml-dsa-65")
    client = _client(ADVERTISED, {"keys": [key.jwk()]})
    token = await verify_jwt(
        key.sign(_claims()),
        issuer=ISSUER,
        audience=AUDIENCE,
        client=client,
        required_alg=ML_DSA_65,
    )
    assert token.claims["sub"] == "user-1"
    assert token.header["alg"] == ML_DSA_65


async def test_a_token_signed_by_another_ml_dsa_key_is_refused():
    published = _MLDSAKey("k1.ml-dsa-65")
    forger = _MLDSAKey("k1.ml-dsa-65")
    client = _client(ADVERTISED, {"keys": [published.jwk()]})
    with pytest.raises(ValidationError):
        await verify_jwt(
            forger.sign(_claims()),
            issuer=ISSUER,
            audience=AUDIENCE,
            client=client,
            required_alg=ML_DSA_65,
        )


async def test_an_rs256_token_is_refused_once_ml_dsa_is_required():
    rsa = jwk.RSAKey.generate_key(2048, parameters={"kid": "k1"})
    client = _client(ADVERTISED, {"keys": [rsa.as_dict(private=False)]})
    token = jwt.encode({"alg": "RS256", "kid": "k1"}, _claims(), rsa)
    with pytest.raises(ValidationError):
        await verify_jwt(
            token,
            issuer=ISSUER,
            audience=AUDIENCE,
            client=client,
            required_alg=ML_DSA_65,
        )


async def test_an_rs256_token_still_verifies_when_nothing_is_required():
    rsa = jwk.RSAKey.generate_key(2048, parameters={"kid": "k1"})
    mldsa = _MLDSAKey("k1.ml-dsa-65")
    client = _client({}, {"keys": [rsa.as_dict(private=False), mldsa.jwk()]})
    token = jwt.encode({"alg": "RS256", "kid": "k1"}, _claims(), rsa)
    result = await verify_jwt(token, issuer=ISSUER, audience=AUDIENCE, client=client)
    assert result.header["alg"] == "RS256"


async def test_a_key_published_after_the_cache_filled_is_found_by_one_refetch():
    old = _MLDSAKey("old.ml-dsa-65")
    new = _MLDSAKey("new.ml-dsa-65")
    client = _client(
        ADVERTISED, {"keys": [old.jwk()]}, {"keys": [old.jwk(), new.jwk()]}
    )
    await verify_jwt(
        old.sign(_claims()), issuer=ISSUER, audience=AUDIENCE, client=client
    )
    oidc_utils._JWKS_FETCHED_AT.clear()
    result = await verify_jwt(
        new.sign(_claims()), issuer=ISSUER, audience=AUDIENCE, client=client
    )
    assert result.header["kid"] == "new.ml-dsa-65"
    assert client.jwks_fetches == 2


async def test_an_unknown_rs256_kid_also_refetches_once():
    old = jwk.RSAKey.generate_key(2048, parameters={"kid": "old"})
    new = jwk.RSAKey.generate_key(2048, parameters={"kid": "new"})
    client = _client(
        {},
        {"keys": [old.as_dict(private=False)]},
        {"keys": [old.as_dict(private=False), new.as_dict(private=False)]},
    )
    await verify_jwt(
        jwt.encode({"alg": "RS256", "kid": "old"}, _claims(), old),
        issuer=ISSUER,
        audience=AUDIENCE,
        client=client,
    )
    oidc_utils._JWKS_FETCHED_AT.clear()
    result = await verify_jwt(
        jwt.encode({"alg": "RS256", "kid": "new"}, _claims(), new),
        issuer=ISSUER,
        audience=AUDIENCE,
        client=client,
    )
    assert result.header["kid"] == "new"
    assert client.jwks_fetches == 2


async def test_made_up_kids_do_not_refetch_more_than_once_a_minute():
    key = _MLDSAKey("k1.ml-dsa-65")
    client = _client(ADVERTISED, {"keys": [key.jwk()]})
    for attempt in range(3):
        with pytest.raises(ValidationError):
            await verify_jwt(
                key.sign(_claims(), kid=f"made-up-{attempt}"),
                issuer=ISSUER,
                audience=AUDIENCE,
                client=client,
            )
    assert client.jwks_fetches == 1


async def test_an_unknown_rs256_kid_inside_the_floor_raises_as_before():
    known = jwk.RSAKey.generate_key(2048, parameters={"kid": "known"})
    other = jwk.RSAKey.generate_key(2048, parameters={"kid": "other"})
    client = _client({}, {"keys": [known.as_dict(private=False)]})
    with pytest.raises(InvalidKeyIdError):
        await verify_jwt(
            jwt.encode({"alg": "RS256", "kid": "other"}, _claims(), other),
            issuer=ISSUER,
            audience=AUDIENCE,
            client=client,
        )
    assert client.jwks_fetches == 1


async def test_concurrent_made_up_kids_make_one_refetch_between_them():
    key = _MLDSAKey("k1.ml-dsa-65")
    client = _client(ADVERTISED, {"keys": [key.jwk()]})
    await verify_jwt(
        key.sign(_claims()), issuer=ISSUER, audience=AUDIENCE, client=client
    )
    oidc_utils._JWKS_FETCHED_AT.clear()

    async def forged(attempt: int) -> None:
        with pytest.raises(ValidationError):
            await verify_jwt(
                key.sign(_claims(), kid=f"made-up-{attempt}"),
                issuer=ISSUER,
                audience=AUDIENCE,
                client=client,
            )

    await asyncio.gather(*(forged(attempt) for attempt in range(20)))
    assert client.jwks_fetches == 2


async def test_a_failing_refetch_still_counts_against_the_floor():
    class _Failing:
        def __init__(self):
            self.jwks_fetches = 0

        def get(self, url, *, headers=None):
            if url.endswith("/.well-known/openid-configuration"):
                return _Ctx({"jwks_uri": JWKS_URI, **ADVERTISED})
            self.jwks_fetches += 1
            msg = "issuer is down"
            raise RuntimeError(msg)

        def post(self, url, *, headers=None, data=None):
            msg = "unexpected POST"
            raise AssertionError(msg)

    key = _MLDSAKey("k1.ml-dsa-65")
    client: Any = _Failing()
    oidc_utils._OIDC_CACHE[f"jwks:{JWKS_URI}"] = {"keys": [key.jwk()]}
    for attempt in range(3):
        with pytest.raises((RuntimeError, ValidationError)):
            await verify_jwt(
                key.sign(_claims(), kid=f"made-up-{attempt}"),
                issuer=ISSUER,
                audience=AUDIENCE,
                client=client,
            )
    assert client.jwks_fetches == 1
