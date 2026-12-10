"""Tests for reflex_build_sdk.triggers, the app side of trigger deliveries."""

from __future__ import annotations

import base64
import dataclasses
import functools
import hashlib
import hmac
import json
import sys
from typing import Any

import pytest
from reflex_build_sdk import triggers

NOW = 1_700_000_000

# The platform signs with the app's Ed25519 key; the app holds only the public
# half.
SIGNING_KEY = "whsk_AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8="
PUBLIC_KEY = "whpk_A6EHv/POEL4dcN0Y50vAmWfk1jCbpQ1fHdyGZBJVMbg="
OLD_SIGNING_KEY = "whsk_ICEiIyQlJicoKSorLC0uLzAxMjM0NTY3ODk6Ozw9Pj8="
OLD_PUBLIC_KEY = "whpk_Kay64UG8yvCyLhqU000LxzYeUm0L/hLIl5S8kyKWbdc="

# The wire format, pinned. flexgen's delivery code builds this exact body and
# these exact headers for the same inputs (tests/unit/services/triggers/
# test_wire.py there), so a change on either side fails one of the two. Ed25519
# signatures are deterministic, so the signature is pinned too.
WIRE_BODY = (
    b'{"version":1,"reply_reasons":true,"events":['
    b'{"id":"7b1f0c1e-4b5e-4a59-9a43-3f1d2f0b7c11",'
    b'"trigger_id":"0d9c2a44-1c1b-4f0e-8c43-2a0d5b8e9f10",'
    b'"entry_point":"onboard_new_user","key":"0d9c2a44-1c1b-4f0e-8c43-2a0d5b8e9f10:'
    b'7b1f0c1e-4b5e-4a59-9a43-3f1d2f0b7c11","type":"user.created",'
    b'"environment":"production","received_at":"2023-11-14T22:13:20+00:00",'
    b'"payload":{"user_id":"u_1","email":"a@example.com"}}]}'
)
WIRE_HEADERS = {
    "webhook-id": "dlv_7b1f0c1e",
    "webhook-timestamp": "1700000000",
    "webhook-signature": (
        "v1a,Z6hufMBYehWcqyKjXCYJTYqfIy6QIA2XT5sDZyR58Ui1wgSWCoZzPinJEokGTjZLyG9QvQ7m"
        "7R4JhSl7PFULCQ=="
    ),
}
# The same delivery signed with a shared HMAC secret (v1), which reflex-build-sdk
# 0.1.2 accepted.
HMAC_HEADERS = {
    **WIRE_HEADERS,
    "webhook-signature": "v1,hnYn2REsu5V8335updd/lhvOiKFOVHO3UhCB++A9z6M=",
}


@dataclasses.dataclass(frozen=True)
class NewUser:
    """What a sender posts, with the two methods the SDK asks of an event class."""

    user_id: str
    email: str

    @classmethod
    def model_validate(cls, obj: Any) -> NewUser:
        """Build one from a payload, as pydantic does.

        Args:
            obj: The payload.

        Returns:
            The event.

        Raises:
            ValueError: If the payload is not an object with both fields.
        """
        try:
            return cls(user_id=obj["user_id"], email=obj["email"])
        except (KeyError, TypeError) as error:
            msg = f"not a NewUser: {obj!r}"
            raise ValueError(msg) from error

    @classmethod
    def model_json_schema(cls) -> dict[str, Any]:
        """Describe the payload.

        Returns:
            A JSON schema.
        """
        return {
            "type": "object",
            "properties": {"user_id": {"type": "string"}, "email": {"type": "string"}},
            "required": ["user_id", "email"],
        }


class FakeStep:
    """Stands in for a reflex-workflow step, which the SDK never imports."""

    def __init__(self, fn) -> None:  # noqa: D107
        self.fn = fn
        self.name = fn.__name__


class Onboarding:
    """Stands in for a workflow row."""

    def __init__(self, user_id: str, email: str) -> None:  # noqa: D107
        self.user_id = user_id
        self.email = email

    def welcome(self) -> None:
        """Stands in for a step."""


WELCOME = FakeStep(Onboarding.welcome)


def test_the_pinned_wire_format_parses():
    delivery = triggers.parse_delivery(
        WIRE_BODY, WIRE_HEADERS, public_keys=PUBLIC_KEY, now=NOW
    )
    assert delivery == triggers.Delivery(
        id="dlv_7b1f0c1e",
        timestamp=NOW,
        events=(
            triggers.Event(
                id="7b1f0c1e-4b5e-4a59-9a43-3f1d2f0b7c11",
                trigger_id="0d9c2a44-1c1b-4f0e-8c43-2a0d5b8e9f10",
                entry_point="onboard_new_user",
                payload={"user_id": "u_1", "email": "a@example.com"},
                type="user.created",
                environment="production",
                received_at="2023-11-14T22:13:20+00:00",
            ),
        ),
        reply_reasons=True,
    )
    assert delivery.events[0].key == (
        "0d9c2a44-1c1b-4f0e-8c43-2a0d5b8e9f10:7b1f0c1e-4b5e-4a59-9a43-3f1d2f0b7c11"
    )


def test_sign_produces_the_pinned_headers():
    assert triggers.public_key(SIGNING_KEY) == PUBLIC_KEY
    assert (
        triggers.sign(WIRE_BODY, SIGNING_KEY, msg_id="dlv_7b1f0c1e", timestamp=NOW)
        == WIRE_HEADERS
    )


def test_headers_are_matched_without_case():
    headers = {name.upper(): value for name, value in WIRE_HEADERS.items()}
    assert triggers.verify(WIRE_BODY, headers, public_keys=PUBLIC_KEY, now=NOW) == (
        "dlv_7b1f0c1e",
        NOW,
    )


def test_a_delivery_signed_by_old_and_new_keys_verifies_with_either():
    headers = triggers.sign(
        WIRE_BODY, f"{OLD_SIGNING_KEY} {SIGNING_KEY}", msg_id="dlv_1", timestamp=NOW
    )
    assert len(headers["webhook-signature"].split(" ")) == 2
    for public_keys in (OLD_PUBLIC_KEY, PUBLIC_KEY, [OLD_PUBLIC_KEY, PUBLIC_KEY]):
        assert triggers.verify(
            WIRE_BODY, headers, public_keys=public_keys, now=NOW
        ) == (
            "dlv_1",
            NOW,
        )


def test_the_public_key_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv(triggers.PUBLIC_KEY_ENV, PUBLIC_KEY)
    assert triggers.verify(WIRE_BODY, WIRE_HEADERS, now=NOW) == ("dlv_7b1f0c1e", NOW)
    monkeypatch.delenv(triggers.PUBLIC_KEY_ENV)
    assert _refusal(WIRE_BODY, WIRE_HEADERS) == (
        "InvalidSignature: no trigger key: REFLEX_TRIGGER_PUBLIC_KEY is not set"
    )


def test_the_environment_holds_several_public_keys_while_one_rotates(monkeypatch):
    monkeypatch.setenv(triggers.PUBLIC_KEY_ENV, f"{OLD_PUBLIC_KEY} {PUBLIC_KEY}")
    assert triggers.verify(WIRE_BODY, WIRE_HEADERS, now=NOW) == ("dlv_7b1f0c1e", NOW)


@pytest.mark.parametrize("version", ["v1", "v1a"])
@pytest.mark.parametrize(
    "hmac_key",
    [PUBLIC_KEY.encode(), base64.b64decode(PUBLIC_KEY.removeprefix("whpk_"))],
)
def test_nothing_the_app_holds_signs_a_delivery_it_accepts(
    monkeypatch, version, hmac_key
):
    monkeypatch.setenv(triggers.PUBLIC_KEY_ENV, PUBLIC_KEY)
    body = b'{"version":1,"events":[]}'
    content = f"x.{NOW}.".encode() + body
    digest = hmac.new(hmac_key, content, hashlib.sha256).digest()
    forged = {
        "webhook-id": "x",
        "webhook-timestamp": str(NOW),
        "webhook-signature": f"{version},{base64.b64encode(digest).decode()}",
    }
    assert _refusal(body, forged) == "InvalidSignature: no signature matches"


@pytest.mark.parametrize(
    ("body", "headers", "public_keys", "reason"),
    [
        (WIRE_BODY, WIRE_HEADERS, OLD_PUBLIC_KEY, "no signature matches"),
        (WIRE_BODY + b" ", WIRE_HEADERS, PUBLIC_KEY, "no signature matches"),
        (
            WIRE_BODY,
            {**WIRE_HEADERS, "webhook-id": "dlv_another"},
            PUBLIC_KEY,
            "no signature matches",
        ),
        (WIRE_BODY, HMAC_HEADERS, PUBLIC_KEY, "no signature matches"),
        (
            WIRE_BODY,
            {**WIRE_HEADERS, "webhook-signature": "v1a,!!!!"},
            PUBLIC_KEY,
            "no signature matches",
        ),
        (
            WIRE_BODY,
            {**WIRE_HEADERS, "webhook-signature": "v1a,c2hvcnQ="},
            PUBLIC_KEY,
            "no signature matches",
        ),
        (
            WIRE_BODY,
            {**WIRE_HEADERS, "webhook-signature": "v1a,sîgnature"},
            PUBLIC_KEY,
            "no signature matches",
        ),
        (
            WIRE_BODY,
            {**WIRE_HEADERS, "webhook-signature": "v2,abc"},
            PUBLIC_KEY,
            "no signature matches",
        ),
        (
            WIRE_BODY,
            {**WIRE_HEADERS, "webhook-timestamp": str(NOW + 301)},
            PUBLIC_KEY,
            "webhook-timestamp is outside the allowed tolerance",
        ),
        (
            WIRE_BODY,
            {**WIRE_HEADERS, "webhook-timestamp": str(NOW - 301)},
            PUBLIC_KEY,
            "webhook-timestamp is outside the allowed tolerance",
        ),
        (
            WIRE_BODY,
            {**WIRE_HEADERS, "webhook-timestamp": "9" * 400},
            PUBLIC_KEY,
            "webhook-timestamp is outside the allowed tolerance",
        ),
        (
            WIRE_BODY,
            {**WIRE_HEADERS, "webhook-timestamp": "soon"},
            PUBLIC_KEY,
            "webhook-timestamp is not a number",
        ),
        (
            WIRE_BODY,
            {k: v for k, v in WIRE_HEADERS.items() if k != "webhook-signature"},
            PUBLIC_KEY,
            "missing webhook-id, webhook-timestamp or webhook-signature",
        ),
        (WIRE_BODY, WIRE_HEADERS, "whpk_", "a trigger key is not a valid whpk_ key"),
        (
            WIRE_BODY,
            WIRE_HEADERS,
            "whpk_c2hvcnQ=",
            "a trigger key is not a valid whpk_ key",
        ),
        (
            WIRE_BODY,
            WIRE_HEADERS,
            SIGNING_KEY,
            "a trigger key is not a valid whpk_ key",
        ),
        (
            WIRE_BODY,
            HMAC_HEADERS,
            "whsec_MfKQ9r8GKYqrTwjUPD8ILPZIo2LaLaSw",
            "a trigger key is not a valid whpk_ key",
        ),
        (
            WIRE_BODY,
            WIRE_HEADERS,
            "",
            "no trigger key: REFLEX_TRIGGER_PUBLIC_KEY is not set",
        ),
    ],
)
def test_a_request_the_platforms_key_did_not_sign_is_refused(
    body, headers, public_keys, reason
):
    assert (
        _refusal(body, headers, public_keys=public_keys)
        == f"InvalidSignature: {reason}"
    )


@pytest.mark.parametrize(
    "key",
    [
        "whsk_",
        "whsk_c2hvcnQ=",
        "whsk_!!!!",
        f"{SIGNING_KEY} whsk_!!!!",
        PUBLIC_KEY,
        "whsec_MfKQ9r8GKYqrTwjUPD8ILPZIo2LaLaSw",
    ],
)
def test_a_signing_key_that_is_not_a_key_signs_nothing(key):
    with pytest.raises(ValueError) as raised:
        triggers.sign(WIRE_BODY, key, msg_id="x")
    assert str(raised.value) == "a trigger key is not a valid whsk_ key"
    with pytest.raises(ValueError) as raised:
        triggers.public_key(key)
    assert str(raised.value) == "a trigger key is not a valid whsk_ key"


@pytest.mark.parametrize("key", ["", []])
def test_sign_needs_a_signing_key(key):
    with pytest.raises(ValueError) as raised:
        triggers.sign(b"", key, msg_id="dlv")
    assert str(raised.value) == "sign needs at least one signing key"


def test_without_cryptography_the_error_names_the_extra(monkeypatch):
    monkeypatch.setitem(sys.modules, "cryptography.hazmat.primitives.asymmetric", None)
    extra = (
        "trigger signatures need the cryptography package: install"
        " reflex-build-sdk[triggers]"
    )
    with pytest.raises(ImportError) as raised:
        triggers.verify(WIRE_BODY, WIRE_HEADERS, public_keys=PUBLIC_KEY, now=NOW)
    assert str(raised.value) == extra
    with pytest.raises(ImportError) as raised:
        triggers.sign(WIRE_BODY, SIGNING_KEY, msg_id="x")
    assert str(raised.value) == extra


def _refusal(body: bytes, headers: dict[str, str], **kwargs) -> str:
    with pytest.raises(triggers.InvalidDelivery) as raised:
        triggers.parse_delivery(body, headers, now=NOW, **kwargs)
    return f"{type(raised.value).__name__}: {raised.value}"


@pytest.mark.parametrize("direction", [-1, 1])
def test_the_tolerance_holds_both_ways(direction):
    edge = NOW + direction * triggers.TOLERANCE_SECONDS
    assert triggers.verify(
        WIRE_BODY, WIRE_HEADERS, public_keys=PUBLIC_KEY, now=edge
    ) == ("dlv_7b1f0c1e", NOW)
    with pytest.raises(triggers.InvalidSignature) as raised:
        triggers.verify(
            WIRE_BODY, WIRE_HEADERS, public_keys=PUBLIC_KEY, now=edge + direction
        )
    assert str(raised.value) == "webhook-timestamp is outside the allowed tolerance"


def test_an_empty_body_is_signed_for_the_manifest():
    headers = triggers.sign(b"", SIGNING_KEY, msg_id="manifest", timestamp=NOW)
    assert triggers.verify(b"", headers, public_keys=PUBLIC_KEY, now=NOW) == (
        "manifest",
        NOW,
    )
    with pytest.raises(triggers.InvalidSignature) as raised:
        triggers.verify(b"{}", headers, public_keys=PUBLIC_KEY, now=NOW)
    assert str(raised.value) == "no signature matches"


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (b"not json", "the delivery is not JSON"),
        (
            b'{"version":2,"events":[]}',
            "the delivery is not version 1 of the trigger format",
        ),
        (b'{"version":1}', "the delivery has no events"),
        (b'{"version":1,"events":[{"id":"e"}]}', "an event has no 'trigger_id' string"),
        (
            b'{"version":1,"events":[{"id":1,"trigger_id":"t","entry_point":"p"}]}',
            "an event has no 'id' string",
        ),
        (
            b'{"version":1,"events":[{"id":"e","trigger_id":"t","entry_point":""}]}',
            "an event has no 'entry_point' string",
        ),
        (b'{"version":1,"events":[1]}', "an event is not an object"),
        (
            (
                b'{"version":1,"events":[{"id":"e","trigger_id":"t","entry_point":"p",'
                b'"type":5}]}'
            ),
            "an event's 'type' is not a string",
        ),
        (
            (
                b'{"version":1,"events":[{"id":"e","trigger_id":"t","entry_point":"p",'
                b'"environment":["x"]}]}'
            ),
            "an event's 'environment' is not a string",
        ),
        (
            (
                b'{"version":1,"events":[{"id":"e","trigger_id":"t","entry_point":"p",'
                b'"received_at":{}}]}'
            ),
            "an event's 'received_at' is not a string",
        ),
    ],
)
def test_a_signed_body_this_version_cannot_read_is_refused(body, reason):
    headers = triggers.sign(body, SIGNING_KEY, msg_id="dlv", timestamp=NOW)
    assert (
        _refusal(body, headers, public_keys=PUBLIC_KEY) == f"InvalidDelivery: {reason}"
    )


def test_entry_points_build_rows_and_describe_themselves():
    entry_points = triggers.EntryPoints()

    @entry_points.add(event=NewUser, start=WELCOME)
    def onboard_new_user(event: NewUser) -> Onboarding | None:
        if event.email.endswith("@test.invalid"):
            return None
        return Onboarding(user_id=event.user_id, email=event.email)

    entry = entry_points.get("onboard_new_user")
    assert entry is not None
    assert entry_points.get("nope") is None
    row = entry.build({"user_id": "u_1", "email": "a@example.com"})
    assert isinstance(row, Onboarding)
    assert (row.user_id, row.email) == ("u_1", "a@example.com")
    assert entry.build({"user_id": "u_2", "email": "b@test.invalid"}) is None
    # The decorator hands the function back, so it stays callable in tests.
    direct = onboard_new_user(NewUser(user_id="u", email="c@x"))
    assert direct is not None
    assert direct.user_id == "u"

    with pytest.raises(triggers.InvalidPayload) as raised:
        entry.build({"user_id": "u_3"})
    assert str(raised.value) == "not a NewUser: {'user_id': 'u_3'}"
    assert isinstance(raised.value.__cause__, ValueError)
    # The reason is sent to the platform, so it quotes nothing from the payload.
    assert raised.value.reason == (
        "the payload does not fit the event class (ValueError)"
    )

    assert entry_points.manifest() == {
        "version": 1,
        "entry_points": [
            {
                "name": "onboard_new_user",
                "event_schema": NewUser.model_json_schema(),
                "workflow": "Onboarding",
                "start": "welcome",
            }
        ],
    }


def test_an_entry_point_name_is_declared_once():
    entry_points = triggers.EntryPoints()
    entry_points.add(event=NewUser, start=WELCOME, name="same")(lambda event: None)
    with pytest.raises(ValueError) as raised:
        entry_points.add(event=NewUser, start=WELCOME, name="same")(lambda e: None)
    assert str(raised.value) == "an entry point named 'same' is already declared"


def test_an_entry_point_for_a_callable_without_a_name_needs_one():
    entry_points = triggers.EntryPoints()
    build = functools.partial(lambda event, plan: None, plan="pro")
    with pytest.raises(ValueError) as raised:
        entry_points.add(event=NewUser, start=WELCOME)(build)
    assert str(raised.value) == (
        "an entry point for a callable without a __name__ needs a name"
    )


def test_a_start_that_is_not_a_step_is_described_by_its_repr():
    entry_points = triggers.EntryPoints()
    entry_points.add(event=NewUser, start="welcome", name="plain")(lambda e: None)
    (described,) = entry_points.manifest()["entry_points"]
    assert described == {
        "name": "plain",
        "event_schema": NewUser.model_json_schema(),
        "workflow": None,
        "start": "'welcome'",
    }


class FakeCall:
    """Stands in for a reflex-workflow step bound to its arguments."""

    def __init__(self, step: FakeStep, *args: Any) -> None:  # noqa: D107
        self.step = step
        self.args = args

    def __repr__(self) -> str:  # noqa: D105
        return f"Call(step={self.step!r}, args={self.args!r})"


def test_a_start_bound_to_arguments_is_described_by_its_step():
    entry_points = triggers.EntryPoints()
    start = FakeCall(WELCOME, "pro")
    entry_points.add(event=NewUser, start=start, name="pro")(lambda e: None)
    (described,) = entry_points.manifest()["entry_points"]
    assert described == {
        "name": "pro",
        "event_schema": NewUser.model_json_schema(),
        "workflow": "Onboarding",
        "start": "welcome",
    }
    entry = entry_points.get("pro")
    assert entry is not None
    assert entry.start is start


def test_reply_refuses_a_result_that_is_not_one_of_the_five():
    with pytest.raises(ValueError) as raised:
        triggers.reply({"e1": "DONE"})
    assert str(raised.value) == "'DONE' is not a valid Result"


def test_reply_maps_each_event_to_its_result():
    body = triggers.reply({
        "e1": triggers.Result.STARTED,
        "e2": "DUPLICATE",
        "e3": triggers.Result.ERROR,
    })
    assert body == b'{"e1":"STARTED","e2":"DUPLICATE","e3":"ERROR"}'
    assert json.loads(body) == {"e1": "STARTED", "e2": "DUPLICATE", "e3": "ERROR"}


def test_a_huge_timestamp_is_out_of_tolerance_on_the_real_clock():
    headers = {**WIRE_HEADERS, "webhook-timestamp": "9" * 400}
    with pytest.raises(triggers.InvalidSignature) as raised:
        triggers.verify(WIRE_BODY, headers, public_keys=PUBLIC_KEY)
    assert str(raised.value) == "webhook-timestamp is outside the allowed tolerance"


def test_a_delivery_from_a_platform_that_reads_no_reasons_is_answered_bare():
    body = WIRE_BODY.replace(b'"reply_reasons":true,', b"")
    headers = triggers.sign(body, SIGNING_KEY, msg_id="dlv_old", timestamp=NOW)
    delivery = triggers.parse_delivery(body, headers, public_keys=PUBLIC_KEY, now=NOW)
    assert delivery.reply_reasons is False
    assert (
        delivery.reply({
            "e1": triggers.Invalid("email: missing"),
            "e2": triggers.Result.STARTED,
        })
        == b'{"e1":"INVALID","e2":"STARTED"}'
    )


def test_a_delivery_that_reads_reasons_is_answered_with_them():
    delivery = triggers.parse_delivery(
        WIRE_BODY, WIRE_HEADERS, public_keys=PUBLIC_KEY, now=NOW
    )
    body = delivery.reply({
        "e1": triggers.Invalid("email: missing"),
        "e2": "STARTED",
        "e3": triggers.Result.INVALID,
        "e4": triggers.Invalid("x" * 600),
    })
    assert json.loads(body) == {
        "e1": {"result": "INVALID", "reason": "email: missing"},
        "e2": "STARTED",
        "e3": "INVALID",
        "e4": {"result": "INVALID", "reason": "x" * 500},
    }


def test_reply_answers_an_invalid_with_a_reason_as_a_bare_invalid():
    assert triggers.reply({"e1": triggers.Invalid("why")}) == b'{"e1":"INVALID"}'


def test_a_pydantic_payload_error_names_where_and_how_but_no_value():
    pydantic = pytest.importorskip("pydantic")

    class Signup(pydantic.BaseModel):
        email: str
        age: int
        plan: str

        @pydantic.field_validator("plan")
        @classmethod
        def _known(cls, value: str) -> str:
            msg = f"unknown plan {value}"
            raise ValueError(msg)

    entry_points = triggers.EntryPoints()
    entry_points.add(event=Signup, start=WELCOME, name="signup")(lambda e: None)
    entry = entry_points.get("signup")
    assert entry is not None

    with pytest.raises(triggers.InvalidPayload) as raised:
        entry.build({"age": "sk_live_secret", "plan": "hunter2"})
    assert raised.value.reason == (
        "email: missing; age: int_parsing; plan: value_error"
    )

    class Many(pydantic.BaseModel):
        values: list[int]

    entry_points.add(event=Many, start=WELCOME, name="many")(lambda e: None)
    many = entry_points.get("many")
    assert many is not None
    with pytest.raises(triggers.InvalidPayload) as raised:
        many.build({"values": ["secret-a", "secret-b", "secret-c", "secret-d", 5]})
    assert raised.value.reason == (
        "values.0: int_parsing; values.1: int_parsing; values.2: int_parsing;"
        " and 1 more"
    )


def test_a_payload_error_location_never_quotes_a_dict_key():
    pydantic = pytest.importorskip("pydantic")

    class Item(pydantic.BaseModel):
        sku: str

    class Order(pydantic.BaseModel):
        model_config = pydantic.ConfigDict(populate_by_name=True)

        totals: dict[str, int]
        items: list[Item]
        by_region: dict[str, Item]
        note: Item | None = None
        customer_id: str = pydantic.Field(alias="customerId")

    entry_points = triggers.EntryPoints()
    entry_points.add(event=Order, start=WELCOME, name="order")(lambda e: None)
    entry = entry_points.get("order")
    assert entry is not None

    payload = {
        "totals": {"sk_live_secret": "x"},
        "items": [{"sku": "a"}, {}],
        "by_region": {"hunter2": {}},
        "note": {},
    }
    with pytest.raises(triggers.InvalidPayload) as raised:
        entry.build(payload)
    assert raised.value.reason == (
        "totals.*: int_parsing; items.1.sku: missing; by_region.*.sku: missing;"
        " and 2 more"
    )
    assert triggers._location(Order, ("customerId",)) == "customerId"
    assert triggers._location(Order, ("note", "sku")) == "note.sku"


# The platform also signs with the app's ML-DSA-65 key. ML-DSA signatures are
# randomized, so the public key derived from the seed is what is pinned, whole.
MLDSA_SIGNING_KEY = "whsk_mldsa65_AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8="
MLDSA_PUBLIC_KEY = (
    "whpk_mldsa65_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"
    "dmxhfefnEcZak6BshBLxGCgUeAvLoRE8="
)
OTHER_MLDSA_SIGNING_KEY = "whsk_mldsa65_ICEiIyQlJicoKSorLC0uLzAxMjM0NTY3ODk6Ozw9Pj8="


def _mldsa_public_key(signing_key: str = MLDSA_SIGNING_KEY) -> str:
    return triggers.public_key(signing_key)


def _versions(headers: dict[str, str]) -> list[str]:
    return [part.split(",", 1)[0] for part in headers["webhook-signature"].split(" ")]


def test_an_mldsa_signing_key_has_its_pinned_public_key():
    assert _mldsa_public_key() == MLDSA_PUBLIC_KEY
    raw = base64.b64decode(MLDSA_PUBLIC_KEY.removeprefix("whpk_mldsa65_"))
    assert len(raw) == 1952


def test_a_delivery_signed_with_both_kinds_verifies_against_either_or_both():
    headers = triggers.sign(
        WIRE_BODY, [SIGNING_KEY, MLDSA_SIGNING_KEY], msg_id="dlv_1", timestamp=NOW
    )
    assert _versions(headers) == ["v1a", "v1m65"]
    # The Ed25519 signature is the one an SDK that reads only v1a pins.
    assert (
        headers["webhook-signature"].split(" ")[0]
        == (
            triggers.sign(WIRE_BODY, SIGNING_KEY, msg_id="dlv_1", timestamp=NOW)[
                "webhook-signature"
            ]
        )
    )
    for public_keys in (
        PUBLIC_KEY,
        _mldsa_public_key(),
        [PUBLIC_KEY, _mldsa_public_key()],
    ):
        assert triggers.verify(
            WIRE_BODY, headers, public_keys=public_keys, now=NOW
        ) == ("dlv_1", NOW)


def test_once_an_mldsa_key_is_held_an_ed25519_signature_alone_is_refused():
    assert (
        _refusal(WIRE_BODY, WIRE_HEADERS, public_keys=[PUBLIC_KEY, _mldsa_public_key()])
        == "InvalidSignature: no ML-DSA-65 signature matches"
    )


def test_an_mldsa_signature_alone_does_not_answer_for_the_ed25519_key():
    headers = triggers.sign(WIRE_BODY, MLDSA_SIGNING_KEY, msg_id="dlv_1", timestamp=NOW)
    assert (
        _refusal(WIRE_BODY, headers, public_keys=[PUBLIC_KEY, _mldsa_public_key()])
        == "InvalidSignature: no signature matches"
    )


@pytest.mark.parametrize(
    ("signing_keys", "body"),
    [
        ([SIGNING_KEY, OTHER_MLDSA_SIGNING_KEY], WIRE_BODY),
        ([SIGNING_KEY, MLDSA_SIGNING_KEY], WIRE_BODY + b" "),
    ],
    ids=["another-mldsa-key", "altered-body"],
)
def test_an_mldsa_signature_of_anything_else_is_refused(signing_keys, body):
    headers = triggers.sign(WIRE_BODY, signing_keys, msg_id="dlv_1", timestamp=NOW)
    if body != WIRE_BODY:
        # Re-sign the Ed25519 half over the altered body, so only ML-DSA fails.
        ed25519 = triggers.sign(body, SIGNING_KEY, msg_id="dlv_1", timestamp=NOW)
        headers["webhook-signature"] = " ".join([
            ed25519["webhook-signature"],
            headers["webhook-signature"].split(" ")[1],
        ])
    assert (
        _refusal(body, headers, public_keys=[PUBLIC_KEY, _mldsa_public_key()])
        == "InvalidSignature: no ML-DSA-65 signature matches"
    )


def test_old_and_new_mldsa_keys_verify_while_one_rotates(monkeypatch):
    headers = triggers.sign(
        WIRE_BODY,
        [SIGNING_KEY, OTHER_MLDSA_SIGNING_KEY, MLDSA_SIGNING_KEY],
        msg_id="dlv_1",
        timestamp=NOW,
    )
    assert _versions(headers) == ["v1a", "v1m65", "v1m65"]
    monkeypatch.setenv(triggers.PUBLIC_KEY_ENV, PUBLIC_KEY)
    for held in (_mldsa_public_key(), _mldsa_public_key(OTHER_MLDSA_SIGNING_KEY)):
        monkeypatch.setenv(triggers.MLDSA_PUBLIC_KEY_ENV, held)
        assert triggers.verify(WIRE_BODY, headers, now=NOW) == ("dlv_1", NOW)


def test_the_mldsa_public_key_comes_from_its_own_variable(monkeypatch):
    monkeypatch.setenv(triggers.PUBLIC_KEY_ENV, PUBLIC_KEY)
    monkeypatch.setenv(triggers.MLDSA_PUBLIC_KEY_ENV, _mldsa_public_key())
    assert (
        _refusal(WIRE_BODY, WIRE_HEADERS)
        == "InvalidSignature: no ML-DSA-65 signature matches"
    )
    headers = triggers.sign(
        WIRE_BODY, [SIGNING_KEY, MLDSA_SIGNING_KEY], msg_id="dlv_1", timestamp=NOW
    )
    assert triggers.parse_delivery(WIRE_BODY, headers, now=NOW).id == "dlv_1"
    # Without the variable, the Ed25519 signature is all that is asked, as before.
    monkeypatch.delenv(triggers.MLDSA_PUBLIC_KEY_ENV)
    assert triggers.verify(WIRE_BODY, WIRE_HEADERS, now=NOW) == ("dlv_7b1f0c1e", NOW)


@pytest.mark.parametrize(
    "key",
    [
        "whsk_mldsa65_",
        "whsk_mldsa65_c2hvcnQ=",
        "whsk_mldsa65_!!!!",
        f"{MLDSA_SIGNING_KEY} whsk_mldsa65_!!!!",
    ],
)
def test_an_mldsa_signing_key_that_is_not_a_key_signs_nothing(key):
    with pytest.raises(ValueError) as raised:
        triggers.sign(WIRE_BODY, key, msg_id="x")
    assert str(raised.value) == "a trigger key is not a valid whsk_mldsa65_ key"


@pytest.mark.parametrize("key", ["whpk_mldsa65_", "whpk_mldsa65_c2hvcnQ="])
def test_an_mldsa_public_key_that_is_not_a_key_verifies_nothing(key):
    assert (
        _refusal(WIRE_BODY, WIRE_HEADERS, public_keys=[PUBLIC_KEY, key])
        == "InvalidSignature: a trigger key is not a valid whpk_mldsa65_ key"
    )


def test_a_cryptography_without_mldsa_says_what_to_install(monkeypatch):
    from cryptography.hazmat.primitives import asymmetric

    monkeypatch.delattr(asymmetric, "mldsa", raising=False)
    monkeypatch.setitem(
        sys.modules, "cryptography.hazmat.primitives.asymmetric.mldsa", None
    )
    needs = (
        "ML-DSA-65 trigger signatures need cryptography 48 or later: install"
        " reflex-build-sdk[triggers]"
    )
    with pytest.raises(ImportError) as raised:
        triggers.sign(WIRE_BODY, MLDSA_SIGNING_KEY, msg_id="x")
    assert str(raised.value) == needs
    with pytest.raises(ImportError) as raised:
        triggers.verify(
            WIRE_BODY,
            WIRE_HEADERS,
            public_keys=[
                PUBLIC_KEY,
                "whpk_mldsa65_" + base64.b64encode(bytes(1952)).decode(),
            ],
            now=NOW,
        )
    assert str(raised.value) == needs
    # An Ed25519-only app does not need ML-DSA at all.
    assert triggers.verify(
        WIRE_BODY, WIRE_HEADERS, public_keys=PUBLIC_KEY, now=NOW
    ) == ("dlv_7b1f0c1e", NOW)


def test_an_app_holding_old_and_new_mldsa_keys_accepts_either_signature():
    held = [
        PUBLIC_KEY,
        _mldsa_public_key(OTHER_MLDSA_SIGNING_KEY),
        _mldsa_public_key(),
    ]
    for mldsa_signing_key in (OTHER_MLDSA_SIGNING_KEY, MLDSA_SIGNING_KEY):
        headers = triggers.sign(
            WIRE_BODY,
            [SIGNING_KEY, mldsa_signing_key],
            msg_id="dlv_1",
            timestamp=NOW,
        )
        assert _versions(headers) == ["v1a", "v1m65"]
        assert triggers.verify(WIRE_BODY, headers, public_keys=held, now=NOW) == (
            "dlv_1",
            NOW,
        )


def test_with_only_the_mldsa_variable_set_an_mldsa_signature_is_required(
    monkeypatch,
):
    monkeypatch.delenv(triggers.PUBLIC_KEY_ENV, raising=False)
    monkeypatch.setenv(triggers.MLDSA_PUBLIC_KEY_ENV, _mldsa_public_key())
    assert (
        _refusal(WIRE_BODY, WIRE_HEADERS)
        == "InvalidSignature: no ML-DSA-65 signature matches"
    )
    headers = triggers.sign(WIRE_BODY, MLDSA_SIGNING_KEY, msg_id="dlv_1", timestamp=NOW)
    assert triggers.verify(WIRE_BODY, headers, now=NOW) == ("dlv_1", NOW)


def test_an_ed25519_key_in_the_mldsa_variable_is_refused(monkeypatch):
    other_ed25519 = triggers.public_key(OLD_SIGNING_KEY)
    monkeypatch.setenv(triggers.PUBLIC_KEY_ENV, PUBLIC_KEY)
    monkeypatch.setenv(triggers.MLDSA_PUBLIC_KEY_ENV, other_ed25519)
    # Read by its prefix, it would turn the ML-DSA-65 requirement into a
    # second Ed25519 one, and a v1a-only delivery would be accepted.
    assert _refusal(WIRE_BODY, WIRE_HEADERS) == (
        "InvalidSignature: REFLEX_TRIGGER_MLDSA_PUBLIC_KEY holds a key that is"
        " not a whpk_mldsa65_ key"
    )


def test_an_mldsa_key_in_the_ed25519_variable_is_refused(monkeypatch):
    monkeypatch.setenv(triggers.PUBLIC_KEY_ENV, f"{PUBLIC_KEY} {_mldsa_public_key()}")
    monkeypatch.delenv(triggers.MLDSA_PUBLIC_KEY_ENV, raising=False)
    assert _refusal(WIRE_BODY, WIRE_HEADERS) == (
        "InvalidSignature: REFLEX_TRIGGER_PUBLIC_KEY holds a whpk_mldsa65_ key,"
        " which belongs in REFLEX_TRIGGER_MLDSA_PUBLIC_KEY"
    )


def test_a_cryptography_without_an_mldsa_backend_says_what_to_install(monkeypatch):
    from cryptography.exceptions import UnsupportedAlgorithm

    class _NoBackend:
        @classmethod
        def from_seed_bytes(cls, data: bytes):
            msg = "ML-DSA-65 is not supported by this backend."
            raise UnsupportedAlgorithm(msg)

        from_public_bytes = from_seed_bytes

    no_backend: Any = _NoBackend
    monkeypatch.setattr(
        triggers, "_mldsa", lambda: triggers._MLDSA(no_backend, no_backend)
    )
    needs = (
        "ML-DSA-65 trigger signatures need cryptography 48 or later: install"
        " reflex-build-sdk[triggers]"
    )
    with pytest.raises(ImportError) as raised:
        triggers.sign(WIRE_BODY, MLDSA_SIGNING_KEY, msg_id="x")
    assert str(raised.value) == needs
    with pytest.raises(ImportError) as raised:
        triggers.verify(
            WIRE_BODY,
            WIRE_HEADERS,
            public_keys=[PUBLIC_KEY, MLDSA_PUBLIC_KEY],
            now=NOW,
        )
    assert str(raised.value) == needs
