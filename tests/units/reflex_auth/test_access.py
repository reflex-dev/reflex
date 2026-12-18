"""Unit tests for access-surface tracking and its AuthContext plumbing."""

import time
from unittest.mock import Mock

from reflex_auth.access import (
    ApiAccessInfo,
    clear_api_access,
    get_api_access,
    record_api_access,
)
from reflex_auth.enforcement import AuthOutcome, _access_for_token, evaluate_auth_async


def test_registry_roundtrip_and_clear():
    info = ApiAccessInfo(surface="mcp", scopes=("a", "b"), subject="s", grant_id="g")
    record_api_access("tok-1", info, expires_at=time.time() + 60)
    assert get_api_access("tok-1") == info
    clear_api_access("tok-1")
    assert get_api_access("tok-1") is None


def test_registry_entry_expires_with_token():
    record_api_access(
        "tok-exp",
        ApiAccessInfo(surface="event_api"),
        expires_at=time.time() - 1,
    )
    assert get_api_access("tok-exp") is None


def test_access_for_token_defaults_to_browser():
    # An unregistered token (every browser session) is browser-surface with no
    # token scopes -- the full-user-authority default.
    assert _access_for_token("some-browser-token") == ("browser", None)
    assert _access_for_token("") == ("browser", None)


def test_access_for_token_reads_registry():
    record_api_access(
        "tok-mcp",
        ApiAccessInfo(surface="mcp", scopes=("orders:read",)),
        expires_at=time.time() + 60,
    )
    try:
        assert _access_for_token("tok-mcp") == ("mcp", ("orders:read",))
    finally:
        clear_api_access("tok-mcp")


async def test_event_auth_context_carries_surface_and_scopes():
    """A callable event check sees the surface + token scopes on its context."""
    seen = {}

    def check(ctx):
        seen["surface"] = ctx.surface
        seen["token_scopes"] = ctx.token_scopes
        return "orders:write" in (ctx.token_scopes or ())

    outcome = await evaluate_auth_async(
        check,
        {"sub": "alice"},
        handler=Mock(),
        auth_user=Mock(),
        payload={},
        surface="mcp",
        token_scopes=("orders:write",),
    )
    assert outcome is AuthOutcome.ALLOW
    assert seen == {"surface": "mcp", "token_scopes": ("orders:write",)}

    # The same check denies a token that lacks the scope.
    outcome = await evaluate_auth_async(
        check,
        {"sub": "alice"},
        handler=Mock(),
        auth_user=Mock(),
        payload={},
        surface="mcp",
        token_scopes=(),
    )
    assert outcome is AuthOutcome.DENY_TOAST


async def test_event_auth_context_defaults_to_browser():
    """Without explicit surface info the context reads as a browser request."""
    seen = {}

    def check(ctx):
        seen["surface"] = ctx.surface
        seen["token_scopes"] = ctx.token_scopes
        return True

    outcome = await evaluate_auth_async(
        check,
        {"sub": "alice"},
        handler=Mock(),
        auth_user=Mock(),
        payload={},
    )
    assert outcome is AuthOutcome.ALLOW
    assert seen == {"surface": "browser", "token_scopes": None}


async def test_scope_restriction_pattern():
    """The documented pattern: browser keeps full authority, tokens need the
    scope.
    """

    def check(ctx):
        return ctx.token_scopes is None or "orders:write" in ctx.token_scopes

    async def run(**kwargs):
        return await evaluate_auth_async(
            check, {"sub": "u"}, handler=Mock(), auth_user=Mock(), **kwargs
        )

    # Browser: allowed (no token mediates the access).
    assert (await run()) is AuthOutcome.ALLOW
    # Granted token with the scope: allowed.
    assert (
        await run(surface="mcp", token_scopes=("orders:write",))
    ) is AuthOutcome.ALLOW
    # Granted token without the scope (e.g. anonymous session): denied.
    assert (await run(surface="mcp", token_scopes=())) is AuthOutcome.DENY_TOAST
    assert (
        await run(surface="event_api", token_scopes=("other",))
    ) is AuthOutcome.DENY_TOAST
