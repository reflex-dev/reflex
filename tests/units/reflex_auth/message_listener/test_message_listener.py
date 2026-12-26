"""Tests for the ``postMessage`` listener component and its scripts."""

import importlib
import inspect
import sys
from pathlib import Path
from types import SimpleNamespace

import reflex_auth
from reflex_auth.message_listener import MessageListener, message_listener

import reflex as rx
from reflex.testing import chdir

MODULE = "reflex_auth.message_listener"


class ListenerState(rx.State):
    """A state receiving the forwarded messages."""

    @rx.event
    def on_message(self, message: dict):
        """Receive one forwarded window message."""


def test_import_does_not_resolve_asset(monkeypatch):
    """Importing the module must not call rx.asset (and thus get_config).

    Regression: a module-level rx.asset() call ran get_config() at import time.
    When rxconfig.py imported this module (e.g. transitively via an OIDC state
    subclass), that re-entered config loading while rxconfig was still importing
    and surfaced a misleading "cannot import name" ImportError.
    """
    calls = []

    def tracking_asset(*args, **kwargs):
        # Record the call and return a stub so a regression completes the import
        # and fails on the assertion below, not on rx.asset's own file lookup.
        calls.append((args, kwargs))
        return SimpleNamespace(importable_path="$/public/stub.js")

    monkeypatch.setattr(rx, "asset", tracking_asset)

    # Both are replaced by the fresh import, and restored when the test ends.
    monkeypatch.setitem(sys.modules, MODULE, sys.modules[MODULE])
    monkeypatch.setattr(reflex_auth, "message_listener", sys.modules[MODULE])
    del sys.modules[MODULE]

    importlib.import_module(MODULE)

    assert calls == []


def test_create_links_the_packaged_script(tmp_path):
    """create() links the script that ships next to the module."""
    with chdir(tmp_path):
        component = message_listener(
            allowed_origin="https://idp.example",
            on_message=ListenerState.on_message,
        )
        linked = tmp_path / "assets/external/reflex_auth/message_listener"
        assert [path.name for path in linked.iterdir()] == ["messageListener.js"]
        source = Path(inspect.getfile(MessageListener)).parent / "messageListener.js"
        assert (linked / "messageListener.js").read_text() == source.read_text()

    assert isinstance(component, MessageListener)
    assert component.library == (
        "$/public/external/reflex_auth/message_listener/messageListener.js"
    )
    assert component.tag == "MessageListener"


def test_create_keeps_an_explicit_library(tmp_path):
    """A caller-supplied ``library`` is not replaced by the packaged script."""
    with chdir(tmp_path):
        component = MessageListener.create(library="$/public/custom.js")

    assert component.library == "$/public/custom.js"
