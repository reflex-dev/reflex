"""Send feedback to the app's owner on Reflex Build.

The plugin sends feedback here when it is given no handler in an app Reflex
Build deploys or previews, which has ``REFLEX_APP_ID`` and the app's own
``REFLEX_ACCESS_TOKEN`` set. Each recording names the signed-in user who sent
it, in an app with ``reflex_enterprise``'s ``AuthPlugin``. Reflex Build refuses
feedback while the app's owner has it turned off, and feedback with no sender
when the app takes it from signed-in users only.

The plugin imports this module only when it uses the handler, so an app that
sends its feedback elsewhere does not get its state.
"""

from __future__ import annotations

import dataclasses
import os
from collections.abc import Sequence
from typing import Any

from reflex_base.config import get_config
from reflex_build_sdk import AsyncReflexBuild

import reflex as rx

from .metadata import FeedbackArtifact, FeedbackMetadata
from .plugin import APP_ID_ENV_VAR

# The claims of the signed-in user that name them, as Reflex Build keeps them.
_SENDER_CLAIMS = ("sub", "email", "name")
# The longest claim Reflex Build keeps: an email address's longest form.
_MAX_CLAIM = 320


async def _sender() -> dict[str, str] | None:
    """Get the signed-in user sending the current event's feedback.

    Returns:
        Their claims, or None for a user who is not signed in, or an app
        without sign-in.
    """
    try:
        # reflex-enterprise is optional: only an app with sign-in has it.
        from reflex_enterprise.auth import (  # pyright: ignore[reportMissingImports]
            AuthPlugin,
            AuthUserState,
        )
    except ImportError:
        return None
    if not any(isinstance(plugin, AuthPlugin) for plugin in get_config().plugins):
        return None
    claims = await AuthUserState.current() or {}
    if not claims.get("sub"):
        return None
    return {
        claim: str(value)[:_MAX_CLAIM]
        for claim in _SENDER_CLAIMS
        if (value := claims.get(claim))
    }


def _submission(
    metadata: FeedbackMetadata, sender: dict[str, str] | None
) -> dict[str, Any]:
    """Build the JSON Reflex Build takes for a recording.

    Args:
        metadata: The recording.
        sender: The signed-in user who sent it, or None.

    Returns:
        The submission.
    """
    return {
        **dataclasses.asdict(metadata),
        "started_at": metadata.started_at.isoformat(),
        "received_at": metadata.received_at.isoformat(),
        "sender": sender,
    }


class ReflexBuildFeedback(rx.State):
    """Sends the app's feedback to its owner on Reflex Build."""

    @rx.event(background=True)
    async def receive(
        self,
        metadata: FeedbackMetadata,
        artifacts: Sequence[FeedbackArtifact],
    ):
        """Send a recording to Reflex Build with the app's own access token.

        Args:
            metadata: The recording.
            artifacts: Its files.
        """
        submission = _submission(metadata, await _sender())
        async with AsyncReflexBuild() as client:
            await client.apps.feedback.send(
                os.environ[APP_ID_ENV_VAR],
                submission,
                {artifact.filename: artifact.file for artifact in artifacts},
            )
