"""OIDC helpers: metadata, JWKS, and JWT verification."""

import asyncio
import base64
import binascii
import hashlib
import json
import logging
import time
from collections.abc import Awaitable
from typing import Any

import httpx2
from joserfc import jwk, jwt
from joserfc.errors import InvalidKeyIdError

from reflex_auth.oidc.types import (
    AsyncHTTPClientProtocol,
    AsyncHTTPResponse,
    AsyncHTTPResponseContext,
    is_ok,
)

# Simple cached OIDC metadata + JWKS loader
_OIDC_CACHE: dict[str, dict] = {}
# When each JWKS was last fetched, so an unknown kid re-fetches at most this often.
_JWKS_FETCHED_AT: dict[str, float] = {}
_JWKS_REFETCH_LOCKS: dict[tuple[int, str], asyncio.Lock] = {}
_JWKS_REFETCH_FLOOR_SECONDS = 60.0

ML_DSA_65 = "ML-DSA-65"
# The token request parameter naming the id token algorithm, and the metadata
# flag an issuer sets when it honours it.
ALG_PARAMETER = "id_token_signed_response_alg"
ALG_PARAMETER_SUPPORTED = "id_token_signed_response_alg_parameter_supported"


# Default HTTP client for OIDC operations, can be overridden by ConfigMixin or passed in for testing
class HTTPXResponseWrapper(AsyncHTTPResponse):
    """Wrapper for httpx2.Response to conform to AsyncHTTPResponse protocol."""

    def __init__(self, response: httpx2.Response):
        """Initialize the wrapper with an httpx2.Response."""
        self._response = response
        self.status = response.status_code

    async def json(self) -> Any:
        """Parse and return the JSON content of the HTTP response.

        Returns:
            The decoded JSON body.
        """
        return self._response.json()

    async def text(self) -> str:
        """Return the text content of the HTTP response."""
        return self._response.text


class HTTPXResponseContext(AsyncHTTPResponseContext):
    """Async context manager for httpx2.Response to conform to AsyncHTTPResponseContext protocol."""

    def __init__(self, response_coro: Awaitable[httpx2.Response]):
        """Initialize the context manager with a coroutine that yields an httpx2.Response."""
        self._response_coro = response_coro
        self._response = None

    async def __aenter__(self) -> HTTPXResponseWrapper:
        """Enter the asynchronous context manager.

        Returns:
            The wrapped response.
        """
        self._response = await self._response_coro
        return HTTPXResponseWrapper(self._response)

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: Any,
    ) -> None:
        """Exit the asynchronous context manager."""
        if self._response is not None:
            await self._response.aclose()


class AsyncHTTPXClient(AsyncHTTPClientProtocol):
    """AsyncHTTPClientProtocol implementation using httpx2."""

    def __init__(self, client: httpx2.AsyncClient):
        """Initialize the AsyncHTTPXClient."""
        self._client = client

    def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> AsyncHTTPResponseContext:
        """Perform an asynchronous HTTP GET request.

        Returns:
            A context manager yielding the response.
        """
        return HTTPXResponseContext(self._client.get(url, headers=headers))

    def post(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        data: Any = None,
    ) -> AsyncHTTPResponseContext:
        """Perform an asynchronous HTTP POST request.

        Returns:
            A context manager yielding the response.
        """
        if isinstance(data, (str, bytes)):
            # A raw body (e.g. a JSON document): httpx2 deprecates it as data=.
            return HTTPXResponseContext(
                self._client.post(url, headers=headers, content=data)
            )
        return HTTPXResponseContext(self._client.post(url, headers=headers, data=data))


DEFAULT_HTTP_CLIENT = AsyncHTTPXClient(httpx2.AsyncClient())


logger = logging.getLogger(__name__)


class ValidationError(ValueError):
    """Raised when token validation fails."""


async def _fetch_oidc_metadata(
    issuer: str, client: AsyncHTTPClientProtocol = DEFAULT_HTTP_CLIENT
) -> dict:
    """Fetch the issuer's OIDC metadata, cached per issuer.

    Args:
        issuer: The issuer URI.
        client: The HTTP client to fetch with.

    Returns:
        The metadata document.

    Raises:
        RuntimeError: If the issuer does not answer with success.
    """
    key = f"metadata:{issuer}"
    if key in _OIDC_CACHE:
        return _OIDC_CACHE[key]
    url = issuer.rstrip("/") + "/.well-known/openid-configuration"
    async with client.get(url) as resp:
        if not is_ok(resp):
            msg = f"Failed to fetch OIDC metadata: {resp.status}: {await resp.text()}"
            raise RuntimeError(msg)
        md = await resp.json()
    _OIDC_CACHE[key] = md
    return md


async def _fetch_jwks(
    jwks_uri: str,
    client: AsyncHTTPClientProtocol = DEFAULT_HTTP_CLIENT,
    *,
    refresh: bool = False,
) -> dict:
    """Fetch the issuer's signing keys, cached per URI.

    Args:
        jwks_uri: The URI of the key set.
        client: The HTTP client to fetch with.
        refresh: Whether to fetch even when the key set is cached.

    Returns:
        The key set.

    Raises:
        RuntimeError: If the issuer does not answer with success.
    """
    key = f"jwks:{jwks_uri}"
    if key in _OIDC_CACHE and not refresh:
        return _OIDC_CACHE[key]
    async with client.get(jwks_uri) as resp:
        if not is_ok(resp):
            msg = f"Failed to fetch JWKS: {resp.status}: {await resp.text()}"
            raise RuntimeError(msg)
        jwks = await resp.json()
    _OIDC_CACHE[key] = jwks
    _JWKS_FETCHED_AT[jwks_uri] = time.monotonic()
    return jwks


async def _refetch_jwks(
    jwks_uri: str, client: AsyncHTTPClientProtocol = DEFAULT_HTTP_CLIENT
) -> dict | None:
    """The key set fetched afresh, or as last fetched inside the floor.

    A token naming a key the cached set lacks is usually signed by a key the
    issuer published after the cache was filled, so the set is fetched once
    more. Refreshes of one set are serialized and the attempt is stamped before
    the request goes out, so neither concurrent tokens nor a failing issuer
    turn made-up key ids into more than one request a minute.

    Returns:
        The key set, or None when it could not be fetched.
    """
    lock = _JWKS_REFETCH_LOCKS.setdefault(
        (id(asyncio.get_running_loop()), jwks_uri), asyncio.Lock()
    )
    async with lock:
        fetched = _JWKS_FETCHED_AT.get(jwks_uri)
        if (
            fetched is not None
            and time.monotonic() - fetched < _JWKS_REFETCH_FLOOR_SECONDS
        ):
            return _OIDC_CACHE.get(f"jwks:{jwks_uri}")
        _JWKS_FETCHED_AT[jwks_uri] = time.monotonic()
        return await _fetch_jwks(jwks_uri, client=client, refresh=True)


def _mldsa65_public_key(raw: bytes) -> Any:
    """Load an ML-DSA-65 public key.

    Args:
        raw: The raw public key bytes.

    Returns:
        The public key.
    """
    from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PublicKey

    return MLDSA65PublicKey.from_public_bytes(raw)


def mldsa_supported() -> bool:
    """Whether the installed ``cryptography`` can verify ML-DSA-65 signatures.

    Returns:
        True when ML-DSA-65 verification is available.
    """
    try:
        from cryptography.hazmat.primitives.asymmetric import mldsa  # noqa: F401
    except ImportError:
        return False
    return True


async def requested_id_token_alg(
    issuer: str, client: AsyncHTTPClientProtocol = DEFAULT_HTTP_CLIENT
) -> str | None:
    """The id token algorithm to ask *issuer* for, or None to take its default.

    ML-DSA-65 when the issuer advertises both the algorithm and the
    ``id_token_signed_response_alg`` request parameter, and this process can
    verify it; a token from that issuer must then be signed with it. Not asked
    for by the auth state yet: an ML-DSA-65 id token is about 5 KB, larger than
    the one cookie it is kept in can hold.

    Returns:
        The algorithm name, or None to accept the issuer's default.
    """
    if not mldsa_supported():
        return None
    try:
        md = await _fetch_oidc_metadata(issuer, client=client)
    except Exception:
        return None
    if md.get(ALG_PARAMETER_SUPPORTED) is not True:
        return None
    if ML_DSA_65 not in (md.get("id_token_signing_alg_values_supported") or []):
        return None
    return ML_DSA_65


def _b64url_decode(segment: str) -> bytes:
    """Decode one unpadded base64url segment of a token.

    Args:
        segment: The encoded segment.

    Returns:
        The decoded bytes.

    Raises:
        ValidationError: If the segment is not base64url.
    """
    try:
        return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))
    except (binascii.Error, ValueError) as error:
        msg = "token segment is not base64url"
        raise ValidationError(msg) from error


def _token_header(token_json: str) -> dict[str, Any]:
    """Read the header of a compact JWS without verifying it.

    Args:
        token_json: The token.

    Returns:
        The header.

    Raises:
        ValidationError: If the header is not a JSON object.
    """
    segment = token_json.split(".", 1)[0]
    try:
        header = json.loads(_b64url_decode(segment))
    except ValueError as error:
        msg = "token header is not JSON"
        raise ValidationError(msg) from error
    if not isinstance(header, dict):
        msg = "token header is not an object"
        raise ValidationError(msg)
    return header


def _mldsa_key(jwks: dict, kid: Any) -> dict | None:
    """Find the ML-DSA-65 key with the given key ID in a key set.

    Args:
        jwks: The key set.
        kid: The key ID to look for.

    Returns:
        The key, or None if the set has no such key.
    """
    for key in jwks.get("keys") or []:
        if (
            isinstance(key, dict)
            and key.get("kty") == "AKP"
            and key.get("alg") == ML_DSA_65
            and key.get("kid") == kid
        ):
            return key
    return None


def _verify_mldsa(token_json: str, key: dict) -> jwt.Token:
    """Verify a token's ML-DSA-65 signature and decode its claims.

    Args:
        token_json: The token, as a compact JWS.
        key: The ML-DSA-65 public key, as a JWK.

    Returns:
        The verified token.

    Raises:
        ValidationError: If the token is malformed or its signature does
            not verify.
    """
    from cryptography.exceptions import InvalidSignature

    parts = token_json.split(".")
    if len(parts) != 3:
        msg = "token is not a compact JWS"
        raise ValidationError(msg)
    header_segment, payload_segment, signature_segment = parts
    public = _mldsa65_public_key(_b64url_decode(key["pub"]))
    try:
        public.verify(
            _b64url_decode(signature_segment),
            f"{header_segment}.{payload_segment}".encode("ascii"),
        )
    except InvalidSignature as error:
        msg = "ML-DSA-65 signature does not verify"
        raise ValidationError(msg) from error
    try:
        claims = json.loads(_b64url_decode(payload_segment))
    except ValueError as error:
        msg = "token claims are not JSON"
        raise ValidationError(msg) from error
    if not isinstance(claims, dict):
        msg = "token claims are not an object"
        raise ValidationError(msg)
    return jwt.Token(_token_header(token_json), claims)


async def _decode(
    token_json: str,
    jwks_uri: str,
    client: AsyncHTTPClientProtocol,
    required_alg: str | None,
) -> jwt.Token:
    """The token with its signature checked, re-fetching the keys once for a new kid.

    Returns:
        The decoded token.
    """
    header = _token_header(token_json)
    alg = header.get("alg")
    if required_alg is not None and alg != required_alg:
        msg = f"id token is signed with {alg!r}, not {required_alg!r}"
        raise ValidationError(msg)
    jwks = await _fetch_jwks(jwks_uri, client=client)
    if alg == ML_DSA_65:
        if not mldsa_supported():
            msg = "ML-DSA-65 is not supported by this cryptography"
            raise ValidationError(msg)
        key = _mldsa_key(jwks, header.get("kid"))
        if key is None and (fresh := await _refetch_jwks(jwks_uri, client)) is not None:
            key = _mldsa_key(fresh, header.get("kid"))
        if key is None:
            msg = f"no ML-DSA-65 key for kid {header.get('kid')!r}"
            raise ValidationError(msg)
        return _verify_mldsa(token_json, key)
    try:
        return jwt.decode(token_json, jwk.KeySet.import_key_set(jwks))  # pyright: ignore[reportArgumentType]
    except InvalidKeyIdError:
        fresh = await _refetch_jwks(jwks_uri, client)
        if fresh is None:
            raise
        return jwt.decode(token_json, jwk.KeySet.import_key_set(fresh))  # pyright: ignore[reportArgumentType]


async def issuer_endpoint(
    issuer_uri: str, service: str, client: AsyncHTTPClientProtocol = DEFAULT_HTTP_CLIENT
) -> str:
    """Fetch an endpoint URL (authorization/token/userinfo/etc) from OIDC metadata.

    Returns:
        The endpoint URL.
    """
    try:
        return (await _fetch_oidc_metadata(issuer_uri, client=client))[service]
    except KeyError:
        return ""


async def verify_jwt(
    token_json: str,
    issuer: str,
    audience: str | list[str] | None = None,
    nonce: str | None = None,
    at_hash: str | None = None,
    client: AsyncHTTPClientProtocol = DEFAULT_HTTP_CLIENT,
    *,
    valid_issuers: list[str] | None = None,
    required_alg: str | None = None,
) -> jwt.Token:
    """Verify a JWT using OIDC discovery and JWKS per Microsoft docs.

    Args:
        token_json: The JWT as a string.
        issuer: The OIDC issuer URI used to fetch metadata and JWKS.
        audience: The expected audience claim value(s).
        nonce: The expected nonce claim value.
        at_hash: The expected at_hash claim value.
        client: The HTTP client to use for OIDC operations.
        valid_issuers: If provided, override the iss claim check with this
            list of acceptable values. The ``issuer`` arg is still used to
            fetch metadata/JWKS. When ``None``, the iss claim must equal
            ``issuer`` (with or without a trailing slash).
        required_alg: If provided, the only signature algorithm accepted.

    Returns:
        The verified JWT token.
    """
    # Fetch metadata and keys from well-known endpoint.
    md = await _fetch_oidc_metadata(issuer, client=client)
    jwks_uri = md.get("jwks_uri")
    if not jwks_uri:
        msg = "jwks_uri not found in oidc metadata"
        raise RuntimeError(msg)
    # Decode and validate the JWT signature.
    token = await _decode(token_json, jwks_uri, client, required_alg)

    stripped_issuer = issuer.rstrip("/")

    # Validate specific claims, if provided.
    if valid_issuers is not None:
        iss_values = list(valid_issuers)
    else:
        iss_values = [stripped_issuer, stripped_issuer + "/"]
    iss_claim_request: jwt.ClaimsOption = {
        "essential": True,
        "values": iss_values,
    }
    aud_claim_request: jwt.ClaimsOption = {"essential": False}
    if audience is not None:
        aud_claim_request["essential"] = True
        if isinstance(audience, str):
            aud_claim_request["value"] = audience
        else:
            aud_claim_request["values"] = audience

    claims_requests = jwt.JWTClaimsRegistry(
        iss=iss_claim_request,
        aud=aud_claim_request,
    )
    # Only validate at_hash / nonce when they were actually requested. Some
    # providers include these claims set to ``null`` when they are not
    # meaningful for a given grant, and a registered claim option rejects a
    # null value; an unrequested claim is not ours to validate.
    if at_hash is not None:
        claims_requests.options["at_hash"] = {"essential": False, "value": at_hash}
    if nonce is not None:
        claims_requests.options["nonce"] = {"essential": False, "value": nonce}

    logger.debug(f"Verifying JWT claims: {claims_requests.options}")

    claims_requests.validate(token.claims)
    return token


def compute_at_hash(access_token: str, alg: str | None) -> str:
    """Compute at_hash value per OIDC spec for a given access token and alg.

    Returns:
        The base64url-encoded at_hash value.
    """
    if not alg:
        alg = "RS256"
    # map alg to hash
    if alg.endswith("256"):
        h = hashlib.sha256(access_token.encode("utf-8")).digest()
    elif alg.endswith("384"):
        h = hashlib.sha384(access_token.encode("utf-8")).digest()
    elif alg.endswith("512"):
        h = hashlib.sha512(access_token.encode("utf-8")).digest()
    else:
        h = hashlib.sha256(access_token.encode("utf-8")).digest()
    # left-most half
    half = h[: len(h) // 2]
    return base64.urlsafe_b64encode(half).decode("ascii").rstrip("=")
