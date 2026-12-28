"""Unit tests for the plugin-presence guards."""

import dataclasses
from typing import Any

import pytest
from reflex_auth import _guards as guards
from reflex_auth.plugin import AuthPlugin

from reflex.plugins.base import Plugin


class OtherPlugin(Plugin):
    """A configured plugin that is not the one being asked about."""


@dataclasses.dataclass
class FakeConfig:
    """Stand-in for ``rx.Config`` exposing only the configured plugins."""

    plugins: list[Any]


@pytest.fixture
def configure(monkeypatch):
    """Factory setting the plugins the guards see as configured."""

    def _configure(*plugins: Any) -> None:
        monkeypatch.setattr(guards, "get_config", lambda: FakeConfig(list(plugins)))

    return _configure


def test_configured_plugin_finds_the_instance(configure):
    """The configured instance is returned, not just a boolean."""
    plugin = AuthPlugin()
    configure(OtherPlugin(), plugin)

    assert guards.configured_plugin(AuthPlugin) is plugin
    assert guards.has_plugin(AuthPlugin) is True


def test_configured_plugin_is_none_when_another_plugin_is_configured(configure):
    """A different plugin does not answer for the one being asked about."""
    configure(OtherPlugin())

    assert guards.configured_plugin(AuthPlugin) is None
    assert guards.has_plugin(AuthPlugin) is False


def test_unreadable_config_reads_as_absent(monkeypatch):
    """A config that cannot be read answers "absent" instead of raising.

    A plugin-presence check runs inside unrelated flows (an audit emission, a
    logout); it must not turn a config problem into a failure there.
    """

    def _boom() -> Any:
        msg = "no config"
        raise RuntimeError(msg)

    monkeypatch.setattr(guards, "get_config", _boom)

    assert guards.configured_plugin(AuthPlugin) is None
    assert guards.has_plugin(AuthPlugin) is False


def test_requires_plugin_guards_sync_helper(configure):
    """A sync helper runs only under the plugin, else returns ``default``."""

    @guards.requires_plugin(AuthPlugin, default="skipped")
    def helper(value: int) -> str:
        return f"ran {value}"

    configure()
    assert helper(1) == "skipped"

    configure(AuthPlugin())
    assert helper(1) == "ran 1"


async def test_requires_plugin_guards_async_helper(configure):
    """An async helper stays awaitable and resolves to ``default``."""

    @guards.requires_plugin(AuthPlugin)
    async def helper() -> str:  # noqa: RUF029
        return "ran"

    configure()
    assert await helper() is None

    configure(AuthPlugin())
    assert await helper() == "ran"


def test_requires_plugin_preserves_the_helper_identity():
    """The guard wraps the helper without hiding its name or docstring."""

    @guards.requires_plugin(AuthPlugin)
    def helper() -> None:
        """Do the plugin-dependent thing."""

    assert helper.__name__ == "helper"
    assert helper.__doc__ == "Do the plugin-dependent thing."
