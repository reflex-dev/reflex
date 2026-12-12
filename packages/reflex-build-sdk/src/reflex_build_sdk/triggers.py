"""Receive the platform's trigger deliveries: verify them, parse them, answer them.

A trigger in a Reflex Build project feeds events to entry points that an app
declares. The platform POSTs them in batches to the app's ``/_triggers`` route,
signed in the Standard Webhooks format, and reads one result per event from the
reply. It signs with an Ed25519 key of the app's own (``v1a``) and ships the app
only the public half, in ``REFLEX_TRIGGER_PUBLIC_KEY``, so nothing the app holds
can sign a delivery. It also signs with an ML-DSA-65 key (FIPS 204, ``v1m65``),
designed to resist quantum attacks, and ships that public half in
``REFLEX_TRIGGER_MLDSA_PUBLIC_KEY``. Each kind of key the app holds must match:
with both variables set, a delivery must carry both signatures::

    entry_points = triggers.EntryPoints()


    @entry_points.add(event=NewUser, start=Onboarding.welcome)
    def onboard_new_user(event: NewUser) -> Onboarding | None:
        return Onboarding(user_id=event.user_id, email=event.email)


    async def receive_triggers(request):
        try:
            delivery = triggers.parse_delivery(await request.body(), request.headers)
        except triggers.InvalidSignature:
            return Response(status_code=401)
        except triggers.InvalidDelivery:
            return Response(status_code=400)
        results = {event.id: await start_event(event) for event in delivery.events}
        return Response(delivery.reply(results), media_type="application/json")

``start_event`` answers ``Invalid(reason)`` for an event whose entry point
``entry_points.get`` doesn't find, or ``Invalid(error.reason)`` for one whose
payload raises ``InvalidPayload``. ``delivery.reply`` sends that reason to a
platform that asked for reasons, and a bare ``INVALID`` to one that did not.

Signing and verifying need ``cryptography`` (48 or later for ML-DSA-65), which
the ``triggers`` extra installs; it is imported when a key is first used, so declaring entry points and
answering a delivery need nothing beyond the standard library. ``event=`` takes
any class with pydantic's ``model_validate`` and ``model_json_schema``, and
``start`` is kept as given, so neither pydantic nor reflex-workflow is imported
here.
"""

from __future__ import annotations

import base64
import dataclasses
import enum
import json
import os
import time
import types
import typing
from collections.abc import Callable, Iterable, Iterator, Mapping
from typing import TYPE_CHECKING, Any, Generic, Protocol, TypeVar

if TYPE_CHECKING:
    from cryptography.exceptions import InvalidSignature as BadSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
        Ed25519PublicKey,
    )
    from cryptography.hazmat.primitives.asymmetric.mldsa import (
        MLDSA65PrivateKey,
        MLDSA65PublicKey,
    )

__all__ = [
    "MLDSA_PUBLIC_KEY_ENV",
    "PUBLIC_KEY_ENV",
    "TOLERANCE_SECONDS",
    "WIRE_VERSION",
    "Delivery",
    "EntryPoint",
    "EntryPoints",
    "Event",
    "EventModel",
    "Invalid",
    "InvalidDelivery",
    "InvalidPayload",
    "InvalidSignature",
    "Result",
    "parse_delivery",
    "public_key",
    "reply",
    "sign",
    "verify",
]

PUBLIC_KEY_ENV = "REFLEX_TRIGGER_PUBLIC_KEY"
"""The environment variable the platform ships the app's public key in."""

MLDSA_PUBLIC_KEY_ENV = "REFLEX_TRIGGER_MLDSA_PUBLIC_KEY"
"""The environment variable the platform ships the app's ML-DSA-65 public key in."""

TOLERANCE_SECONDS = 300
"""How far a delivery's timestamp may be from the app's clock, either way."""

WIRE_VERSION = 1
"""The version of the request and manifest bodies this module reads and writes."""

_ID_HEADER = "webhook-id"
_TIMESTAMP_HEADER = "webhook-timestamp"
_SIGNATURE_HEADER = "webhook-signature"
_SIGNING_KEY_PREFIX = "whsk_"
_PUBLIC_KEY_PREFIX = "whpk_"
_SIGNATURE_VERSION = "v1a"
_ED25519_KEY_BYTES = 32
_ED25519_SIGNATURE_BYTES = 64
# A Standard Webhooks verifier skips a version it does not know, so a delivery
# signed under both versions still verifies with an SDK that reads only v1a.
_MLDSA_SIGNING_KEY_PREFIX = "whsk_mldsa65_"
_MLDSA_PUBLIC_KEY_PREFIX = "whpk_mldsa65_"
_MLDSA_SIGNATURE_VERSION = "v1m65"
_MLDSA_SEED_BYTES = 32
_MLDSA_PUBLIC_KEY_BYTES = 1952
_MLDSA_SIGNATURE_BYTES = 3309
_REASON_MAX_CHARS = 500
_PAYLOAD_ERRORS_SHOWN = 3
_LOC_PART_MAX_CHARS = 64

E = TypeVar("E")
E_co = TypeVar("E_co", covariant=True)
R = TypeVar("R")


class InvalidDelivery(Exception):  # noqa: N818
    """The request is not a delivery this version of the SDK can read."""


class InvalidSignature(InvalidDelivery):
    """The request was not signed by the platform with this app's key."""


class InvalidPayload(Exception):  # noqa: N818
    """An event's payload does not fit the entry point's event class.

    ``str()`` of it is the validation error as raised, which may quote the
    payload. ``reason`` names only where the payload broke the event class and
    how, never a value from it, so it is what is safe to send to the platform.
    """

    def __init__(self, message: str, reason: str | None = None) -> None:
        """Keep the message and the reason.

        Args:
            message: The validation error's own message.
            reason: Where and how the payload broke the event class.
        """
        super().__init__(message)
        self.reason = reason or "the payload does not fit the event class"


class Result(enum.StrEnum):
    """What became of one event. The platform retries only ``ERROR``."""

    STARTED = "STARTED"
    DUPLICATE = "DUPLICATE"
    SKIPPED = "SKIPPED"
    INVALID = "INVALID"
    ERROR = "ERROR"


@dataclasses.dataclass(frozen=True, slots=True)
class Invalid:
    """An ``INVALID`` result that says why, for ``Delivery.reply``.

    The reason is shown to the project's members in the trigger's event log, so
    it must not quote the payload: the sender may have put secrets in it.
    ``InvalidPayload.reason`` is safe to pass.
    """

    reason: str


class EventModel(Protocol[E_co]):
    """A class that validates a payload and describes it, such as a pydantic model."""

    @classmethod
    def model_validate(cls, obj: Any) -> E_co: ...  # noqa: D102

    @classmethod
    def model_json_schema(cls) -> dict[str, Any]: ...  # noqa: D102


@dataclasses.dataclass(frozen=True, slots=True)
class Event:
    """One event a trigger received, addressed to one of the app's entry points."""

    id: str
    trigger_id: str
    entry_point: str
    payload: Any
    type: str | None = None
    environment: str | None = None
    received_at: str | None = None

    @property
    def key(self) -> str:
        """The event's identity across resends, for the workflow's ``trigger_key``.

        Returns:
            ``"{trigger_id}:{id}"``.
        """
        return f"{self.trigger_id}:{self.id}"


@dataclasses.dataclass(frozen=True, slots=True)
class Delivery:
    """One signed request from the platform, carrying a batch of events."""

    id: str
    timestamp: int
    events: tuple[Event, ...]
    reply_reasons: bool = False
    """Whether the platform reads a reason beside an ``INVALID`` result."""

    def reply(self, results: Mapping[str, Result | str | Invalid]) -> bytes:
        """Format the response body, with each ``Invalid`` reason the platform reads.

        A platform that did not ask for reasons reads only bare results, so it
        is answered as ``reply`` answers.

        Args:
            results: The result per event id.

        Returns:
            The JSON body.
        """
        return _reply_body(results, reasons=self.reply_reasons)


def _keys(value: str | Iterable[str]) -> list[str]:
    """List the keys given as one space-separated string or several.

    Args:
        value: The key or keys.

    Returns:
        The non-empty keys.
    """
    return value.split() if isinstance(value, str) else [v for v in value if v]


@dataclasses.dataclass(frozen=True, slots=True)
class _Ed25519:
    """What signing and verifying use from cryptography."""

    private_key: type[Ed25519PrivateKey]
    public_key: type[Ed25519PublicKey]
    bad_signature: type[BadSignature]


def _ed25519() -> _Ed25519:
    """Import cryptography's Ed25519 keys and its signature error.

    Every use of cryptography goes through here, so it is imported only when a
    key is first used, and its absence is reported the same way everywhere.

    Returns:
        The key classes and the error a failed verification raises.

    Raises:
        ImportError: If cryptography is not installed.
    """
    try:
        from cryptography.exceptions import InvalidSignature as BadSignature
        from cryptography.hazmat.primitives.asymmetric import ed25519
    except ImportError as error:
        msg = (
            "trigger signatures need the cryptography package: install"
            " reflex-build-sdk[triggers]"
        )
        raise ImportError(msg) from error
    return _Ed25519(ed25519.Ed25519PrivateKey, ed25519.Ed25519PublicKey, BadSignature)


@dataclasses.dataclass(frozen=True, slots=True)
class _MLDSA:
    """What signing and verifying use from cryptography's ML-DSA-65."""

    private_key: type[MLDSA65PrivateKey]
    public_key: type[MLDSA65PublicKey]


def _mldsa() -> _MLDSA:
    """Import cryptography's ML-DSA-65 keys, which only version 48 on has.

    Returns:
        The key classes.

    Raises:
        ImportError: If cryptography is missing, or too old for ML-DSA-65.
    """
    try:
        from cryptography.hazmat.primitives.asymmetric import mldsa
    except ImportError as error:
        raise ImportError(_MLDSA_MISSING) from error
    return _MLDSA(mldsa.MLDSA65PrivateKey, mldsa.MLDSA65PublicKey)


_MLDSA_MISSING = (
    "ML-DSA-65 trigger signatures need cryptography 48 or later: install"
    " reflex-build-sdk[triggers]"
)


def _decoded_key(value: str, prefix: str, size: int) -> bytes:
    """Decode a prefixed base64 key into its raw bytes.

    Args:
        value: The key.
        prefix: The prefix it must carry.
        size: How many bytes it must decode to.

    Returns:
        The raw key.

    Raises:
        ValueError: If it lacks the prefix, is not base64, or is the wrong size.
    """
    raw = b""
    if value.startswith(prefix):
        try:
            raw = base64.b64decode(value.removeprefix(prefix), validate=True)
        except ValueError:
            raw = b""
    if len(raw) != size:
        msg = f"a trigger key is not a valid {prefix} key"
        raise ValueError(msg)
    return raw


def _ed25519_key(value: str, prefix: str) -> bytes:
    """Decode a ``whsk_`` or ``whpk_`` key into its 32 raw bytes.

    Args:
        value: The key.
        prefix: The prefix it must carry.

    Returns:
        The raw key.
    """
    return _decoded_key(value, prefix, _ED25519_KEY_BYTES)


def _mldsa_loaded(load: Callable[[], R]) -> R:
    """Load an ML-DSA-65 key, reporting a cryptography that cannot as too old.

    cryptography 47 has the module but no backend for ML-DSA-65, which it
    reports when a key is loaded.

    Args:
        load: Loads the key.

    Returns:
        The key.

    Raises:
        ImportError: If cryptography cannot use ML-DSA-65.
    """
    from cryptography.exceptions import UnsupportedAlgorithm

    try:
        return load()
    except UnsupportedAlgorithm as error:
        raise ImportError(_MLDSA_MISSING) from error


def _mldsa_private_key(signing_key: str) -> MLDSA65PrivateKey:
    """Load a ``whsk_mldsa65_`` signing key: its 32-byte seed.

    Args:
        signing_key: The key.

    Returns:
        The ``MLDSA65PrivateKey``.
    """
    seed = _decoded_key(signing_key, _MLDSA_SIGNING_KEY_PREFIX, _MLDSA_SEED_BYTES)
    private_key = _mldsa().private_key
    return _mldsa_loaded(lambda: private_key.from_seed_bytes(seed))


def _mldsa_public_key(value: str) -> MLDSA65PublicKey:
    """Load a ``whpk_mldsa65_`` public key.

    Args:
        value: The key.

    Returns:
        The ``MLDSA65PublicKey``.
    """
    raw = _decoded_key(value, _MLDSA_PUBLIC_KEY_PREFIX, _MLDSA_PUBLIC_KEY_BYTES)
    public_key = _mldsa().public_key
    return _mldsa_loaded(lambda: public_key.from_public_bytes(raw))


def _private_key(signing_key: str) -> Ed25519PrivateKey:
    """Load a ``whsk_`` signing key.

    Args:
        signing_key: A ``whsk_``-prefixed base64 Ed25519 private key (32 bytes).

    Returns:
        The ``Ed25519PrivateKey``.
    """
    return _ed25519().private_key.from_private_bytes(
        _ed25519_key(signing_key, _SIGNING_KEY_PREFIX)
    )


def _signed_content(msg_id: str, timestamp: int, body: bytes) -> bytes:
    """The bytes a Standard Webhooks signature covers.

    Args:
        msg_id: The request's id.
        timestamp: The request's timestamp.
        body: The request body.

    Returns:
        ``{msg_id}.{timestamp}.{body}``.
    """
    return f"{msg_id}.{timestamp}.".encode() + body


def public_key(signing_key: str) -> str:
    """The public key an app verifies a signing key's deliveries with.

    Args:
        signing_key: A ``whsk_``-prefixed base64 Ed25519 private key (32
            bytes), or a ``whsk_mldsa65_``-prefixed base64 ML-DSA-65 seed (32
            bytes).

    Returns:
        The ``whpk_``- or ``whpk_mldsa65_``-prefixed base64 public key.

    Raises:
        ValueError: If the signing key is not a valid key.
        ImportError: If cryptography is not installed, or too old for ML-DSA-65.
    """
    if signing_key.startswith(_MLDSA_SIGNING_KEY_PREFIX):
        raw = _mldsa_private_key(signing_key).public_key().public_bytes_raw()
        return _MLDSA_PUBLIC_KEY_PREFIX + base64.b64encode(raw).decode()
    raw = _private_key(signing_key).public_key().public_bytes_raw()
    return _PUBLIC_KEY_PREFIX + base64.b64encode(raw).decode()


def _signer(signing_key: str) -> tuple[str, Callable[[bytes], bytes]]:
    """A signing key's signature version, and what signs with it.

    Args:
        signing_key: A ``whsk_`` or ``whsk_mldsa65_`` key.

    Returns:
        The version and the signing function.
    """
    if signing_key.startswith(_MLDSA_SIGNING_KEY_PREFIX):
        return _MLDSA_SIGNATURE_VERSION, _mldsa_private_key(signing_key).sign
    return _SIGNATURE_VERSION, _private_key(signing_key).sign


def sign(
    body: bytes,
    signing_key: str | Iterable[str],
    *,
    msg_id: str,
    timestamp: int | None = None,
) -> dict[str, str]:
    """Sign a request the way the platform does, one signature per key.

    A ``whsk_`` key signs ``v1a`` (Ed25519) and a ``whsk_mldsa65_`` key signs
    ``v1m65`` (ML-DSA-65).

    Args:
        body: The request body.
        signing_key: The signing key, or several (both kinds, or old and new
            while one is rotated out), separated by spaces or as an iterable.
        msg_id: The request's id, ``webhook-id``.
        timestamp: Seconds since the epoch; now when omitted.

    Returns:
        The ``webhook-id``, ``webhook-timestamp`` and ``webhook-signature`` headers.

    Raises:
        ValueError: If no key is given, or one is not a valid key.
        ImportError: If cryptography is not installed, or too old for ML-DSA-65.
    """
    keys = [_signer(value) for value in _keys(signing_key)]
    if not keys:
        msg = "sign needs at least one signing key"
        raise ValueError(msg)
    timestamp = int(time.time()) if timestamp is None else timestamp
    content = _signed_content(msg_id, timestamp, body)
    signatures = " ".join(
        f"{version},{base64.b64encode(signing(content)).decode()}"
        for version, signing in keys
    )
    return {
        _ID_HEADER: msg_id,
        _TIMESTAMP_HEADER: str(timestamp),
        _SIGNATURE_HEADER: signatures,
    }


@dataclasses.dataclass(frozen=True, slots=True)
class _Verifier:
    """A public key, and the signature version it checks."""

    version: str
    check: Callable[[bytes, bytes], None]
    signature_bytes: int
    bad_signature: type[Exception]

    def matches(self, content: bytes, offered: str) -> bool:
        """Check one offered signature value against this key.

        Args:
            content: The signed content, from ``_signed_content``.
            offered: The base64 value after the version in ``webhook-signature``.

        Returns:
            Whether the value is this key's signature of the content.
        """
        try:
            signature = base64.b64decode(offered, validate=True)
        except ValueError:
            return False
        if len(signature) != self.signature_bytes:
            return False
        try:
            self.check(signature, content)
        except self.bad_signature:
            return False
        return True


def _verifier(value: str) -> _Verifier:
    """Load a ``whpk_`` or ``whpk_mldsa65_`` public key to check signatures with.

    Args:
        value: The key.

    Returns:
        The verifier.
    """
    bad_signature = _ed25519().bad_signature
    if value.startswith(_MLDSA_PUBLIC_KEY_PREFIX):
        return _Verifier(
            _MLDSA_SIGNATURE_VERSION,
            _mldsa_public_key(value).verify,
            _MLDSA_SIGNATURE_BYTES,
            bad_signature,
        )
    key = _ed25519().public_key.from_public_bytes(
        _ed25519_key(value, _PUBLIC_KEY_PREFIX)
    )
    return _Verifier(
        _SIGNATURE_VERSION, key.verify, _ED25519_SIGNATURE_BYTES, bad_signature
    )


def _environment_keys() -> list[str]:
    """The public keys the platform shipped the app, Ed25519 and ML-DSA-65.

    Each variable holds keys of its own kind only. The kind of a key is read
    from its prefix, so an Ed25519 key in the ML-DSA-65 variable would
    silently drop the ML-DSA-65 requirement the variable exists to impose.

    Returns:
        The keys from both environment variables.

    Raises:
        ValueError: If a variable holds a key of the other kind.
    """
    ed25519 = _keys(os.environ.get(PUBLIC_KEY_ENV, ""))
    mldsa = _keys(os.environ.get(MLDSA_PUBLIC_KEY_ENV, ""))
    if any(key.startswith(_MLDSA_PUBLIC_KEY_PREFIX) for key in ed25519):
        msg = (
            f"{PUBLIC_KEY_ENV} holds a {_MLDSA_PUBLIC_KEY_PREFIX} key, which belongs"
            f" in {MLDSA_PUBLIC_KEY_ENV}"
        )
        raise ValueError(msg)
    if any(not key.startswith(_MLDSA_PUBLIC_KEY_PREFIX) for key in mldsa):
        msg = f"{MLDSA_PUBLIC_KEY_ENV} holds a key that is not a {_MLDSA_PUBLIC_KEY_PREFIX} key"
        raise ValueError(msg)
    return ed25519 + mldsa


def verify(
    body: bytes,
    headers: Mapping[str, str],
    *,
    public_keys: str | Iterable[str] | None = None,
    tolerance: int = TOLERANCE_SECONDS,
    now: float | None = None,
) -> tuple[str, int]:
    """Check that a request was signed by the platform for this app.

    Only signatures against a public key the app holds are accepted; nothing it
    holds can make one. ``v1a`` is Ed25519 and ``v1m65`` is ML-DSA-65. Each kind
    of key given must match: with an ML-DSA-65 key, a delivery without a
    matching ML-DSA-65 signature is refused however its Ed25519 one checks out,
    so forging it takes breaking both. When no key is given,
    ``REFLEX_TRIGGER_PUBLIC_KEY`` and ``REFLEX_TRIGGER_MLDSA_PUBLIC_KEY`` are
    read.

    A ``GET /_triggers`` is signed over an empty body, so this is what that route
    calls before answering the manifest.

    Args:
        body: The raw request body.
        headers: The request headers; any mapping, matched without case.
        public_keys: The ``whpk_`` or ``whpk_mldsa65_`` public key to check
            against, or several (both kinds, or old and new while one is
            rotated out), separated by spaces or as an iterable.
        tolerance: Seconds the timestamp may be off the clock by, either way.
        now: The clock, for tests.

    Returns:
        The request's id and timestamp.

    Raises:
        InvalidSignature: If no key is set or one is not a valid key, a
            header is missing, the timestamp is out of tolerance, or a kind of
            key given matches no signature.
        ImportError: If cryptography is not installed, or too old for ML-DSA-65.
    """
    try:
        values = _environment_keys() if public_keys is None else _keys(public_keys)
        if not values:
            msg = f"no trigger key: {PUBLIC_KEY_ENV} is not set"
            raise InvalidSignature(msg)
        verifiers = [_verifier(value) for value in values]
    except ValueError as error:
        raise InvalidSignature(str(error)) from None
    lowered = {name.lower(): value for name, value in headers.items()}
    msg_id = lowered.get(_ID_HEADER)
    stamp = lowered.get(_TIMESTAMP_HEADER)
    presented = lowered.get(_SIGNATURE_HEADER)
    if not msg_id or not stamp or not presented:
        msg = "missing webhook-id, webhook-timestamp or webhook-signature"
        raise InvalidSignature(msg)
    try:
        timestamp = int(stamp)
    except ValueError:
        msg = "webhook-timestamp is not a number"
        raise InvalidSignature(msg) from None
    # In integers: a float clock minus a huge timestamp overflows.
    clock = int(time.time() if now is None else now)
    if abs(clock - timestamp) > tolerance:
        msg = "webhook-timestamp is outside the allowed tolerance"
        raise InvalidSignature(msg)
    offered: dict[str, list[str]] = {}
    for given, _, value in (
        part.partition(",") for part in presented.split(" ") if part
    ):
        offered.setdefault(given, []).append(value)
    content = _signed_content(msg_id, timestamp, body)
    for version in dict.fromkeys(verifier.version for verifier in verifiers):
        if not any(
            verifier.matches(content, value)
            for verifier in verifiers
            if verifier.version == version
            for value in offered.get(version, ())
        ):
            msg = (
                "no ML-DSA-65 signature matches"
                if version == _MLDSA_SIGNATURE_VERSION
                else "no signature matches"
            )
            raise InvalidSignature(msg)
    return msg_id, timestamp


_EVENT_IDS = ("id", "trigger_id", "entry_point")
_EVENT_OPTIONAL = ("type", "environment", "received_at")


def _event(raw: Any) -> Event:
    """Read one event from a delivery body.

    Args:
        raw: The event as decoded from JSON.

    Returns:
        The event.

    Raises:
        InvalidDelivery: If it is not an object with non-empty string ids, or
            an optional field is neither a string nor null (or absent).
    """
    if not isinstance(raw, dict):
        msg = "an event is not an object"
        raise InvalidDelivery(msg)
    for field in _EVENT_IDS:
        value = raw.get(field)
        if not isinstance(value, str) or not value:
            msg = f"an event has no {field!r} string"
            raise InvalidDelivery(msg)
    for field in _EVENT_OPTIONAL:
        if not isinstance(raw.get(field), str | None):
            msg = f"an event's {field!r} is not a string"
            raise InvalidDelivery(msg)
    return Event(
        id=raw["id"],
        trigger_id=raw["trigger_id"],
        entry_point=raw["entry_point"],
        payload=raw.get("payload"),
        type=raw.get("type"),
        environment=raw.get("environment"),
        received_at=raw.get("received_at"),
    )


def parse_delivery(
    body: bytes,
    headers: Mapping[str, str],
    *,
    public_keys: str | Iterable[str] | None = None,
    tolerance: int = TOLERANCE_SECONDS,
    now: float | None = None,
) -> Delivery:
    """Verify a delivery and read the events it carries.

    A body that is signed but cannot be read raises ``InvalidDelivery``: only the
    platform can produce one, so the two sides disagree on the format, and
    nothing in it can be answered per event.

    Args:
        body: The raw request body.
        headers: The request headers.
        public_keys: The public keys to check against, as ``verify`` takes them.
        tolerance: Seconds the timestamp may be off the clock by, either way.
        now: The clock, for tests.

    Returns:
        The delivery.

    Raises:
        InvalidSignature: If the request is not the platform's.
        InvalidDelivery: If it is, but this version of the SDK cannot read it.
    """
    msg_id, timestamp = verify(
        body,
        headers,
        public_keys=public_keys,
        tolerance=tolerance,
        now=now,
    )
    try:
        parsed = json.loads(body)
    except ValueError:
        msg = "the delivery is not JSON"
        raise InvalidDelivery(msg) from None
    if not isinstance(parsed, dict) or parsed.get("version") != WIRE_VERSION:
        msg = f"the delivery is not version {WIRE_VERSION} of the trigger format"
        raise InvalidDelivery(msg)
    events = parsed.get("events")
    if not isinstance(events, list):
        msg = "the delivery has no events"
        raise InvalidDelivery(msg)
    return Delivery(
        id=msg_id,
        timestamp=timestamp,
        events=tuple(_event(raw) for raw in events),
        reply_reasons=parsed.get("reply_reasons") is True,
    )


def _shape(annotation: Any) -> Any:
    """Unwrap ``Annotated`` and ``Optional`` from an annotation.

    Args:
        annotation: A field's annotation.

    Returns:
        The annotation inside them.
    """
    while True:
        origin = typing.get_origin(annotation)
        args = typing.get_args(annotation)
        if origin is typing.Annotated:
            annotation = args[0]
        elif origin in (typing.Union, types.UnionType):
            members = [arg for arg in args if arg is not type(None)]
            if len(members) != 1:
                return annotation
            annotation = members[0]
        else:
            return annotation


def _declared_field(shape: Any, part: str) -> Any:
    """Find the field of a model named or aliased *part*.

    Args:
        shape: The model class, or anything else.
        part: One part of an error location.

    Returns:
        The field, or None when *shape* declares no such field.
    """
    fields = getattr(shape, "model_fields", None) if isinstance(shape, type) else None
    if not isinstance(fields, Mapping):
        return None
    for name, field in fields.items():
        aliases = (
            name,
            getattr(field, "alias", None),
            getattr(field, "validation_alias", None),
        )
        if part in aliases:
            return field
    return None


def _location(event: Any, loc: Iterable[Any]) -> str:
    """*loc* with every part the event class does not declare replaced by ``*``.

    A field name or alias comes from the app's code and a list index is a
    number, but a dict key, a union member's tag, or anything this cannot place
    may be the payload's own text, so it is never quoted.

    Args:
        event: The event class the payload was validated against.
        loc: A pydantic error location.

    Returns:
        The location, dotted.
    """
    parts = []
    shape: Any = _shape(event)
    for part in loc:
        field = _declared_field(shape, part) if isinstance(part, str) else None
        if field is not None:
            parts.append(part[:_LOC_PART_MAX_CHARS])
            shape = _shape(getattr(field, "annotation", None))
            continue
        args = typing.get_args(shape)
        if isinstance(part, int) and not isinstance(part, bool):
            parts.append(str(part))
            shape = _shape(args[0]) if len(args) >= 1 else None
            continue
        parts.append("*")
        origin = typing.get_origin(shape)
        is_mapping = isinstance(origin, type) and issubclass(origin, Mapping)
        shape = _shape(args[1]) if is_mapping and len(args) == 2 else None
    return ".".join(parts)


def _payload_reason(error: Exception, event: Any = None) -> str:
    """Where and how a payload broke the event class, quoting none of it.

    A pydantic ``ValidationError`` lists each error's location and kind
    (``email: missing``); its messages are left out, since a custom validator's
    can quote the value. A location keeps only what *event* declares (field
    names, aliases and list indices); a dict key is the payload's own text, so
    it reads ``*``. Any other error is named by its type alone.

    Args:
        error: What the event class raised.
        event: The event class the payload was validated against.

    Returns:
        The reason.
    """
    errors = getattr(error, "errors", None)
    try:
        listed = (
            errors(include_url=False, include_input=False) if callable(errors) else None
        )
    except TypeError:
        listed = None
    if not isinstance(listed, list) or not listed:
        return f"the payload does not fit the event class ({type(error).__name__})"
    parts = []
    for item in listed[:_PAYLOAD_ERRORS_SHOWN]:
        loc = _location(event, item.get("loc") or ())
        kind = str(item.get("type") or "invalid")
        parts.append(f"{loc}: {kind}" if loc else kind)
    more = len(listed) - _PAYLOAD_ERRORS_SHOWN
    return "; ".join(parts) + (f"; and {more} more" if more > 0 else "")


@dataclasses.dataclass(frozen=True, slots=True)
class EntryPoint(Generic[E, R]):
    """A function that turns an event into a workflow row, and the step to start."""

    name: str
    event: type[EventModel[E]]
    start: Any
    function: Callable[[E], R | None]

    def build(self, payload: Any) -> R | None:
        """Validate a payload against the event class, then call the function.

        Args:
            payload: The event's payload, as the sender posted it.

        Returns:
            The row to start, or None to skip the event.

        Raises:
            InvalidPayload: If the payload does not fit the event class.
        """
        try:
            event = self.event.model_validate(payload)
        except (ValueError, TypeError) as error:
            raise InvalidPayload(
                str(error), _payload_reason(error, self.event)
            ) from error
        return self.function(event)

    def describe(self) -> dict[str, Any]:
        """Describe the entry point for the platform's picker.

        Returns:
            The name, the event's JSON schema, and the workflow and step it starts.
        """
        # A step bound to its arguments (``Onboarding.welcome("pro")``) is a Call.
        step = getattr(self.start, "step", self.start)
        fn = getattr(step, "fn", None)
        owner = getattr(fn, "__qualname__", "").rpartition(".")[0] or None
        return {
            "name": self.name,
            "event_schema": self.event.model_json_schema(),
            "workflow": owner,
            "start": getattr(step, "name", None) or repr(self.start),
        }


class EntryPoints:
    """The entry points an app declares, by name."""

    def __init__(self) -> None:
        """Start with none."""
        self._by_name: dict[str, EntryPoint[Any, Any]] = {}

    def add(
        self, *, event: type[EventModel[E]], start: Any, name: str | None = None
    ) -> Callable[[Callable[[E], R | None]], Callable[[E], R | None]]:
        """Declare an entry point, as a decorator on the function that builds the row.

        The function only builds a row: running it again for a resent event must
        be harmless, so side effects belong in the workflow's steps.

        Args:
            event: The event class the payload is validated against.
            start: The workflow step the row starts at, kept as given.
            name: The entry point's name; the function's name by default.

        Returns:
            A decorator that registers the function and returns it unchanged.
        """

        def register(function: Callable[[E], R | None]) -> Callable[[E], R | None]:
            """Register the function as an entry point.

            Args:
                function: Builds the row from the event.

            Returns:
                The function, unchanged.

            Raises:
                ValueError: If no name is given for a callable without a
                    ``__name__``, or an entry point by that name is already
                    declared.
            """
            entry_name = name or getattr(function, "__name__", None)
            if entry_name is None:
                msg = "an entry point for a callable without a __name__ needs a name"
                raise ValueError(msg)
            if entry_name in self._by_name:
                msg = f"an entry point named {entry_name!r} is already declared"
                raise ValueError(msg)
            self._by_name[entry_name] = EntryPoint(
                name=entry_name, event=event, start=start, function=function
            )
            return function

        return register

    def get(self, name: str) -> EntryPoint[Any, Any] | None:
        """Look up an entry point by name.

        Args:
            name: The name an event addresses.

        Returns:
            The entry point, or None if the app declares none by that name.
        """
        return self._by_name.get(name)

    def __iter__(self) -> Iterator[EntryPoint[Any, Any]]:
        """Iterate over the entry points in the order they were declared.

        Returns:
            An iterator over them.
        """
        return iter(self._by_name.values())

    def manifest(self) -> dict[str, Any]:
        """List the entry points for ``GET /_triggers``.

        Returns:
            The manifest the platform reads to offer the entry points to a trigger.
        """
        return {
            "version": WIRE_VERSION,
            "entry_points": [entry.describe() for entry in self],
        }


def _answer(result: Result | str | Invalid, *, reasons: bool) -> Any:
    """One event's answer as JSON.

    Args:
        result: The event's result.
        reasons: Whether the platform reads a reason beside ``INVALID``.

    Returns:
        The bare result, or an ``Invalid``'s result and reason.
    """
    if not isinstance(result, Invalid):
        return Result(result).value
    if not reasons:
        return Result.INVALID.value
    return {"result": Result.INVALID.value, "reason": result.reason[:_REASON_MAX_CHARS]}


def _reply_body(
    results: Mapping[str, Result | str | Invalid], *, reasons: bool
) -> bytes:
    """Format the response body.

    Args:
        results: The result per event id.
        reasons: Whether the platform reads a reason beside ``INVALID``.

    Returns:
        The JSON body.
    """
    return json.dumps(
        {
            event_id: _answer(result, reasons=reasons)
            for event_id, result in results.items()
        },
        separators=(",", ":"),
    ).encode()


def reply(results: Mapping[str, Result | str | Invalid]) -> bytes:
    """Format the response body: each event's id mapped to its result.

    An ``Invalid`` is answered as a bare ``INVALID``; ``Delivery.reply`` also
    sends its reason when the platform reads one.

    Args:
        results: The result per event id.

    Returns:
        The JSON body.
    """
    return _reply_body(results, reasons=False)
